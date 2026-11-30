"""Consulta: busca os trechos mais relevantes, monta o prompt e chama a LLM."""
from functools import lru_cache

import config
from ingest import embed_query, get_collection

SYSTEM_PROMPT = (
    "Você é um especialista nos livros de O Senhor dos Anéis. "
    "Responda à pergunta usando somente os trechos dos livros fornecidos. "
    "Se a resposta não estiver nos trechos, diga que não encontrou essa informação nos livros, "
    "em vez de inventar. Responda no mesmo idioma da pergunta e, quando fizer sentido, "
    "indique o livro e o capítulo de onde veio a informação."
)
EXCERPT_CHARS = 300


@lru_cache(maxsize=1)
def get_llm():
    missing = [name for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL") if not getattr(config, name)]
    if missing:
        raise RuntimeError("Configure no .env: " + ", ".join(missing))

    from openai import OpenAI

    return OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY)


def retrieve(question: str, k: int | None = None) -> list[dict]:
    """Retorna os k chunks mais parecidos com a pergunta."""
    result = get_collection().query(
        query_embeddings=[embed_query(question)],
        n_results=k or config.TOP_K,
        include=["documents", "metadatas", "distances"],
    )
    return [
        {"text": doc, "distance": dist, **meta}
        for doc, meta, dist in zip(result["documents"][0], result["metadatas"][0], result["distances"][0])
    ]


def build_prompt(question: str, chunks: list[dict]) -> str:
    context = "\n\n".join(
        f"[{i}] {c['book']} — {c['chapter']}\n{c['text']}" for i, c in enumerate(chunks, start=1)
    )
    return f"Trechos dos livros:\n\n{context}\n\nPergunta: {question}"


def answer(question: str) -> dict:
    chunks = retrieve(question)
    response = get_llm().chat.completions.create(
        model=config.LLM_MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": build_prompt(question, chunks)},
        ],
        temperature=0.2,
    )
    return {
        "answer": response.choices[0].message.content,
        "sources": [
            {
                "book": c["book"],
                "chapter": c["chapter"],
                "excerpt": c["text"][:EXCERPT_CHARS] + ("..." if len(c["text"]) > EXCERPT_CHARS else ""),
                "distance": round(c["distance"], 4),
            }
            for c in chunks
        ],
    }
