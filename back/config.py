"""Configuração lida das variáveis de ambiente (arquivo .env no docker compose)."""
import os

# Caminhos dentro do container (montados como volumes no docker-compose.yml)
DATASETS_DIR = os.getenv("DATASETS_DIR", "/app/datasets")
CHROMA_PATH = os.getenv("CHROMA_PATH", "/app/chroma_db")
COLLECTION_NAME = "lotr"

# RAG
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "intfloat/multilingual-e5-base")
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "300"))        # em palavras
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "50"))   # em palavras
TOP_K = int(os.getenv("TOP_K", "5"))

# LLM (API compatível com OpenAI)
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "")

if CHUNK_OVERLAP >= CHUNK_SIZE:
    raise ValueError("CHUNK_OVERLAP precisa ser menor que CHUNK_SIZE.")
