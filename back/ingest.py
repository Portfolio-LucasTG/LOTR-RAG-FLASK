"""Ingestão: lê os livros, divide em chunks, gera os embeddings e salva no ChromaDB.

Roda automaticamente quando o serviço `back` sobe (ver app.py).
Também pode ser executado sozinho:  python ingest.py
"""
import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path

import config

log = logging.getLogger(__name__)

STATE_FILE = Path(config.CHROMA_PATH) / "ingest_state.json"
CHROMA_BATCH = 500  # o Chroma limita quantos itens cabem em um único add()

NUMBER_WORDS = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
CHAPTER_RE = re.compile(rf"^chapter\s+(\d+|[ivxlc]+|{NUMBER_WORDS})\b", re.IGNORECASE)
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")


# --------------------------------------------------------------------------- #
# Leitura dos livros
# --------------------------------------------------------------------------- #
def find_books() -> list[Path]:
    """Procura os .txt recursivamente (o kagglehub cria várias subpastas)."""
    return sorted(Path(config.DATASETS_DIR).rglob("*.txt"))


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def book_title(path: Path) -> str:
    """'01 - The Fellowship Of The Ring.txt' -> 'The Fellowship Of The Ring'"""
    return re.sub(r"^\d+\s*-\s*", "", path.stem).strip()


# --------------------------------------------------------------------------- #
# Chunking: capítulo -> parágrafos agrupados até CHUNK_SIZE palavras, com overlap
# --------------------------------------------------------------------------- #
def split_chapters(text: str) -> list[tuple[str, str]]:
    """Divide o livro em [(rótulo do capítulo, texto)].

    Heurística: uma linha curta que começa com "Chapter N" abre um capítulo novo.
    Se a linha tiver só "Chapter N", a próxima linha curta é usada como título.
    O que vem antes do primeiro capítulo (prólogo, prefácio) fica como "Início".
    """
    lines = text.splitlines()
    sections: list[tuple[str, str]] = []
    label, buffer = "Início", []
    i = 0
    while i < len(lines):
        line = lines[i].strip().strip("_*# ")  # remove marcações como _Chapter 2_
        if len(line) < 80 and CHAPTER_RE.match(line):
            if any(b.strip() for b in buffer):
                sections.append((label, "\n".join(buffer)))
            label, buffer = line, []
            if CHAPTER_RE.fullmatch(label):  # só "Chapter N": procura o título na próxima linha
                j = i + 1
                while j < len(lines) and not lines[j].strip():
                    j += 1
                if j < len(lines):
                    nxt = lines[j].strip().strip("_*# ")
                    if 0 < len(nxt) < 60 and not nxt.endswith((".", "!", "?", '"')):
                        label = f"{label} - {nxt}"
                        i = j
        else:
            buffer.append(lines[i])
        i += 1
    if any(b.strip() for b in buffer):
        sections.append((label, "\n".join(buffer)))
    return sections


def split_units(text: str, max_words: int) -> list[str]:
    """Quebra o texto em parágrafos; parágrafos grandes demais viram frases."""
    units = []
    for paragraph in re.split(r"\n\s*\n", text):
        paragraph = " ".join(paragraph.split())  # junta as quebras de linha internas
        if not paragraph:
            continue
        if len(paragraph.split()) <= max_words:
            units.append(paragraph)
            continue
        for sentence in SENTENCE_RE.split(paragraph):
            words = sentence.split()
            for k in range(0, len(words), max_words):  # frase gigante: corta em janelas
                units.append(" ".join(words[k:k + max_words]))
    return units


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    """Agrupa parágrafos até ~size palavras. Cada chunk começa com as últimas
    `overlap` palavras do anterior, para nenhuma ideia ficar cortada ao meio."""
    chunks: list[str] = []
    current: list[str] = []
    has_new = False  # o chunk atual tem texto novo além do overlap?
    for unit in split_units(text, size):
        words = unit.split()
        if has_new and len(current) + len(words) > size:
            chunks.append(" ".join(current))
            current = current[-overlap:] if overlap else []
            has_new = False
        current.extend(words)
        has_new = True
    if has_new:
        chunks.append(" ".join(current))
    return chunks


# --------------------------------------------------------------------------- #
# Embeddings e ChromaDB (compartilhados com rag.py)
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def get_model():
    from sentence_transformers import SentenceTransformer

    log.info("Carregando modelo de embedding: %s", config.EMBEDDING_MODEL)
    return SentenceTransformer(config.EMBEDDING_MODEL, device="cpu")


def _is_e5() -> bool:
    # Os modelos E5 foram treinados com os prefixos "query: " e "passage: "
    return "e5" in config.EMBEDDING_MODEL.lower()


def embed_passages(texts: list[str]) -> list[list[float]]:
    if _is_e5():
        texts = [f"passage: {t}" for t in texts]
    vectors = get_model().encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=True)
    return vectors.tolist()


def embed_query(text: str) -> list[float]:
    if _is_e5():
        text = f"query: {text}"
    return get_model().encode([text], normalize_embeddings=True)[0].tolist()


@lru_cache(maxsize=1)
def get_client():
    import chromadb
    from chromadb.config import Settings

    return chromadb.PersistentClient(path=config.CHROMA_PATH, settings=Settings(anonymized_telemetry=False))


def get_collection():
    # embedding_function=None: os embeddings são gerados por nós (sentence-transformers)
    return get_client().get_or_create_collection(
        name=config.COLLECTION_NAME,
        embedding_function=None,
        metadata={"hnsw:space": "cosine"},
    )


# --------------------------------------------------------------------------- #
# Controle para não refazer a ingestão sem necessidade
# --------------------------------------------------------------------------- #
def fingerprint(books: list[Path]) -> str:
    """Hash dos livros + parâmetros. Se nada mudou, a ingestão é pulada."""
    h = hashlib.sha256()
    for path in books:
        h.update(path.name.encode())
        h.update(path.read_bytes())
    h.update(f"{config.EMBEDDING_MODEL}|{config.CHUNK_SIZE}|{config.CHUNK_OVERLAP}".encode())
    return h.hexdigest()


def load_state() -> str | None:
    try:
        return json.loads(STATE_FILE.read_text())["fingerprint"]
    except (FileNotFoundError, KeyError, ValueError):
        return None


def save_state(fp: str) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps({"fingerprint": fp}))


# --------------------------------------------------------------------------- #
# Ingestão
# --------------------------------------------------------------------------- #
def build_chunks(books: list[Path]):
    ids, docs, metas = [], [], []
    for book_number, path in enumerate(books, start=1):
        title = book_title(path)
        chapters = split_chapters(read_text(path))
        if len(chapters) <= 1:
            log.warning("Nenhum capítulo detectado em '%s'; o livro será tratado como um bloco só.", path.name)
        count = 0
        for chapter_index, (chapter, chapter_text) in enumerate(chapters):
            for position, chunk in enumerate(chunk_text(chapter_text, config.CHUNK_SIZE, config.CHUNK_OVERLAP)):
                ids.append(f"b{book_number}-c{chapter_index:03d}-p{position:03d}")
                docs.append(chunk)
                metas.append({
                    "book": title,
                    "book_number": book_number,
                    "chapter": chapter,
                    "chapter_index": chapter_index,
                    "position": position,
                })
                count += 1
        log.info("  %s: %d capítulos, %d chunks", title, len(chapters), count)
    return ids, docs, metas


def run() -> None:
    books = find_books()
    if not books:
        raise RuntimeError(
            f"Nenhum arquivo .txt encontrado em {config.DATASETS_DIR}. "
            "Baixe o dataset antes de subir o projeto (veja o README)."
        )

    fp = fingerprint(books)
    collection = get_collection()
    if load_state() == fp and collection.count() > 0:
        log.info("Livros já indexados (%d chunks). Ingestão pulada.", collection.count())
        get_model()  # carrega o modelo agora para a primeira pergunta não demorar
        return

    log.info("Indexando %d livros (chunk=%d palavras, overlap=%d)...",
             len(books), config.CHUNK_SIZE, config.CHUNK_OVERLAP)
    get_client().delete_collection(config.COLLECTION_NAME)  # recomeça do zero
    collection = get_collection()

    ids, docs, metas = build_chunks(books)
    log.info("Gerando embeddings de %d chunks (pode levar alguns minutos em CPU)...", len(docs))
    embeddings = embed_passages(docs)

    for start in range(0, len(ids), CHROMA_BATCH):
        end = start + CHROMA_BATCH
        collection.add(ids=ids[start:end], documents=docs[start:end],
                       metadatas=metas[start:end], embeddings=embeddings[start:end])

    save_state(fp)
    log.info("Ingestão concluída: %d chunks salvos no ChromaDB.", len(ids))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
