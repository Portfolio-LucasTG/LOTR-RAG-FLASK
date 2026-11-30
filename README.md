# LOTR RAG — Chat com O Senhor dos Anéis

Projeto de estudo **simples** para aplicar **RAG (Retrieval-Augmented Generation)** na prática.

A ideia é conversar com uma LLM sobre os livros de *O Senhor dos Anéis*. Antes de responder, o sistema busca os trechos dos livros mais relevantes para a pergunta e os envia junto no prompt. Assim, a resposta se baseia no texto original, e não só no que o modelo "lembra".

O foco é ser o mais simples possível, mas funcional: sem autenticação, sem banco de usuários, sem frontend elaborado. São só dois serviços Flask no Docker Compose.

---

## Arquitetura

```
┌──────────────┐   HTTP    ┌─────────────────────────┐   HTTP   ┌─────────┐
│    front     │ ───────▶  │          back           │ ───────▶ │   LLM   │
│ Flask + chat │           │      Flask + RAG        │          │ (API)   │
└──────────────┘           │  ┌───────────────────┐  │          └─────────┘
   navegador               │  │ ChromaDB embutido │  │
                           │  └─────────┬─────────┘  │
                           └────────────┼────────────┘
                                        ▼
                               volume ./chroma_db
```

O ChromaDB **não é um serviço separado**: ele roda embutido no `back` como biblioteca Python (`chromadb.PersistentClient`), gravando os dados na pasta `chroma_db/`, montada como volume.

### `front`
- Serve uma página com uma janela de chat simples.
- Recebe as mensagens do navegador e repassa para o serviço `back` (`http://back:5000/chat`).
- Sem autenticação, sem histórico persistido: só a janela de chat.

### `back`
- **Ao subir**, procura recursivamente os `.txt` em `datasets/`, divide o texto em chunks, gera os embeddings e salva no ChromaDB.
  - Se o banco vetorial já existir (volume `chroma_db/`), a ingestão é pulada e o serviço sobe rápido.
- Expõe o endpoint `POST /chat`, que:
  1. gera o embedding da pergunta;
  2. busca os trechos mais parecidos nos livros (top-k);
  3. monta o prompt com esses trechos como contexto;
  4. chama a LLM configurada via variáveis de ambiente;
  5. devolve a resposta e os trechos usados como fonte.

---

## Como o RAG funciona aqui

**Ingestão** (uma vez, ao subir o `back`):

```
livros .txt ──▶ divide por capítulo ──▶ agrupa parágrafos em chunks (~300 palavras, overlap ~50)
            ──▶ embeddings ──▶ ChromaDB (com metadados: livro, capítulo, posição)
```

Os três livros somam cerca de 477 mil palavras (~2,5 MB), o que gera aproximadamente 1.900 chunks.

### Por que chunks de ~300 palavras?

- **Limite do modelo de embedding:** o `multilingual-e5-base` lê no máximo 512 tokens (~380 palavras em inglês). Tudo o que passar disso é cortado silenciosamente.
- **Precisão da busca:** um chunk curto, sobre um único assunto, casa melhor com uma pergunta específica do que um capítulo inteiro.
- **Overlap:** cada chunk repete o final do anterior, para que uma ideia não fique dividida entre dois chunks.

**Consulta** (a cada mensagem do chat):

```
pergunta ──▶ embedding ──▶ busca top-k no ChromaDB
         ──▶ prompt = instruções + trechos recuperados + pergunta
         ──▶ LLM ──▶ resposta
```

Os livros estão em inglês. O modelo de embedding padrão (`intfloat/multilingual-e5-base`) é **multilíngue**, então dá para perguntar em português.

---

## Estrutura do projeto

```
.
├── docker-compose.yml
├── .env.example
├── download_lord_of_the_rings_text.py   # baixa os livros do Kaggle
├── datasets/                            # livros .txt baixados do Kaggle (não versionado)
├── front/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── app.py
│   └── templates/
│       └── index.html                   # tela de chat
└── back/
    ├── Dockerfile
    ├── requirements.txt
    ├── app.py                           # endpoints /chat e /health
    ├── config.py                        # variáveis de ambiente
    ├── ingest.py                        # chunking + embeddings
    └── rag.py                           # busca + prompt + chamada à LLM
```

---

## Pré-requisitos

- Docker e Docker Compose
- Python 3.10+ (só para rodar o script de download do dataset)
- Acesso a uma LLM com API compatível com OpenAI (OpenAI, OpenRouter, Groq, Ollama local etc.)

---

## 1. Baixar o dataset

Os livros vêm do dataset público [`ashishsinhaiitr/lord-of-the-rings-text`](https://www.kaggle.com/datasets/ashishsinhaiitr/lord-of-the-rings-text) do Kaggle e são baixados com a biblioteca [`kagglehub`](https://github.com/Kaggle/kagglehub).

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python download_lord_of_the_rings_text.py
```

> Se o `kagglehub` pedir autenticação, crie um token em **kaggle.com → Settings → API → Create New Token** e defina `KAGGLE_USERNAME` e `KAGGLE_KEY` no ambiente (ou salve o `kaggle.json` em `~/.kaggle/`).

Ao final, os três livros ficam dentro de `datasets/`, na estrutura de pastas que o `kagglehub` cria:

```
datasets/
└── datasets/ashishsinhaiitr/lord-of-the-rings-text/versions/1/
    ├── 01 - The Fellowship Of The Ring.txt
    ├── 02 - The Two Towers.txt
    └── 03 - The Return Of The King.txt
```

A ingestão procura os `.txt` recursivamente dentro de `datasets/`, então não importa em qual subpasta eles estejam.

Para conferir os arquivos:

```bash
find datasets -name "*.txt" -exec wc -w {} +
```

> A pasta `datasets/` está no `.gitignore`: os livros têm direitos autorais e não devem ser versionados.

---

## 2. Configurar a LLM

Copie o arquivo de exemplo e preencha com os dados da sua LLM:

```bash
cp .env.example .env
```

| Variável          | Obrigatória | Descrição                                               | Exemplo                                 |
|-------------------|:-----------:|---------------------------------------------------------|-----------------------------------------|
| `LLM_BASE_URL`    | sim         | URL base da API compatível com OpenAI                   | `https://api.openai.com/v1`             |
| `LLM_API_KEY`     | sim         | Token de acesso à API                                   | `sk-...`                                |
| `LLM_MODEL`       | sim         | Nome do modelo                                          | `gpt-4o-mini`                           |
| `EMBEDDING_MODEL` | não         | Modelo do `sentence-transformers` usado nos embeddings  | `intfloat/multilingual-e5-base`         |
| `CHUNK_SIZE`      | não         | Tamanho de cada chunk (palavras)                        | `300`                                   |
| `CHUNK_OVERLAP`   | não         | Sobreposição entre chunks (palavras)                    | `50`                                    |
| `TOP_K`           | não         | Quantos trechos enviar como contexto para a LLM         | `5`                                     |

> Se trocar o `EMBEDDING_MODEL`, confira o limite de tokens do novo modelo. O `CHUNK_SIZE` precisa caber nele, senão o fim de cada chunk é ignorado na busca.

Exemplo de `.env`:

```env
LLM_BASE_URL=https://api.openai.com/v1
LLM_API_KEY=sk-sua-chave-aqui
LLM_MODEL=gpt-4o-mini
```

**Usando Ollama local** (sem custo, roda na sua máquina):

```env
LLM_BASE_URL=http://host.docker.internal:11434/v1
LLM_API_KEY=ollama
LLM_MODEL=llama3.1
```

> O `.env` está no `.gitignore`. Nunca suba sua chave de API para o repositório.

---

## 3. Subir o projeto

```bash
docker compose up --build
```

Na **primeira vez**, o `back` gera os embeddings dos três livros, o que pode levar alguns minutos. Acompanhe pelos logs:

```bash
docker compose logs -f back
```

Quando a ingestão terminar, acesse o chat em:

**http://localhost:5000**

Se você abrir o chat antes disso, ele avisa que os livros ainda estão sendo indexados.

Nas próximas vezes, o banco vetorial já estará salvo em `chroma_db/` e o serviço sobe em segundos.
A ingestão guarda um hash dos livros e dos parâmetros (`EMBEDDING_MODEL`, `CHUNK_SIZE`, `CHUNK_OVERLAP`). Se algum deles mudar, ela é refeita automaticamente na próxima subida. Para forçar do zero, apague a pasta `chroma_db/`.

---

## API do `back`

O `back` fica exposto em **http://localhost:5001** para você testar a API direto, sem passar pelo front:

```bash
curl -X POST http://localhost:5001/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "Como Boromir morre?"}'
```

### `POST /chat`

Requisição:

```json
{ "message": "Como Boromir morre?" }
```

Resposta:

```json
{
  "answer": "Boromir morre defendendo Merry e Pippin de um ataque de orcs...",
  "sources": [
    {
      "book": "The Two Towers",
      "chapter": "Chapter 1 - The Departure of Boromir",
      "excerpt": "...",
      "distance": 0.2134
    }
  ]
}
```

`distance` é a distância de cosseno entre a pergunta e o trecho: quanto menor, mais parecido.

### `GET /health`

- `200`: ingestão concluída, pronto para receber perguntas
- `503`: ainda indexando os livros
- `500`: a ingestão falhou (o motivo vem no campo `detail`)

---

## O que esperar (e o que não esperar)

Funciona bem com **perguntas pontuais**, cuja resposta está em um ou poucos trechos:
- "O que Gandalf descobre sobre o anel?"
- "Quem é Tom Bombadil?"
- "Como a Sociedade atravessa Moria?"

Funciona mal com **perguntas que exigem o livro inteiro**, porque a LLM só vê os top-k trechos recuperados:
- "Resuma a trilogia."
- "Quantas vezes Sam fala de batatas?"

Entender essa limitação faz parte do estudo. Experimente mudar `CHUNK_SIZE`, `CHUNK_OVERLAP` e `TOP_K` e veja como as respostas mudam.

---

## Tecnologias

- **Flask**: front e back
- **sentence-transformers**: geração de embeddings (local, sem custo)
- **ChromaDB**: banco vetorial
- **openai** (SDK): cliente para qualquer API compatível com OpenAI
- **Docker Compose**: orquestração dos serviços
