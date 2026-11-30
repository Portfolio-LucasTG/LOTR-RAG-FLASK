"""Serviço front: serve a tela de chat e repassa as perguntas para o back."""
import os

import requests
from flask import Flask, jsonify, render_template, request

BACK_URL = os.getenv("BACK_URL", "http://back:5000")
BACK_TIMEOUT = 120  # segundos; a LLM pode demorar

app = Flask(__name__)


@app.get("/")
def index():
    return render_template("index.html")


@app.post("/api/chat")
def chat():
    message = (request.get_json(silent=True) or {}).get("message", "")
    try:
        response = requests.post(f"{BACK_URL}/chat", json={"message": message}, timeout=BACK_TIMEOUT)
    except requests.RequestException:
        return jsonify(error="Não foi possível falar com o serviço back. Ele está rodando?"), 502

    try:
        body = response.json()
    except ValueError:
        body = {"error": f"Resposta inválida do back (HTTP {response.status_code})."}
    return jsonify(body), response.status_code


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
