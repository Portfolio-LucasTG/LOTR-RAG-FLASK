"""Serviço back: indexa os livros ao subir e responde perguntas com RAG."""
import logging
import threading

from flask import Flask, jsonify, request

import ingest
import rag

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger(__name__)

app = Flask(__name__)
state = {"ready": False, "error": None}


def startup() -> None:
    """Roda a ingestão numa thread, para o servidor já responder /health enquanto indexa."""
    try:
        ingest.run()
        state["ready"] = True
        log.info("Pronto para receber perguntas.")
    except Exception as exc:  # noqa: BLE001 - qualquer falha deve aparecer no /health
        log.exception("Falha na ingestão")
        state["error"] = str(exc)


threading.Thread(target=startup, daemon=True).start()


@app.get("/health")
def health():
    if state["ready"]:
        return jsonify(status="ok")
    if state["error"]:
        return jsonify(status="error", detail=state["error"]), 500
    return jsonify(status="indexing"), 503


@app.post("/chat")
def chat():
    if state["error"]:
        return jsonify(error=f"A ingestão falhou: {state['error']}"), 500
    if not state["ready"]:
        return jsonify(error="Os livros ainda estão sendo indexados. Tente de novo em alguns instantes "
                             "(acompanhe com: docker compose logs -f back)."), 503

    message = ((request.get_json(silent=True) or {}).get("message") or "").strip()
    if not message:
        return jsonify(error="O campo 'message' é obrigatório."), 400

    try:
        return jsonify(rag.answer(message))
    except Exception as exc:  # noqa: BLE001
        log.exception("Erro ao responder")
        return jsonify(error=f"Erro ao consultar a LLM: {exc}"), 502


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)
