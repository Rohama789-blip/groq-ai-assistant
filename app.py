import os
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from flask_cors import CORS
from groq import Groq

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
KNOWLEDGE_FILE = BASE_DIR / "sample_docs" / "knowledge.txt"
MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")

app = Flask(__name__)


class StripVercelFunctionPrefix:
    """Remove the /app.py function prefix added by the Vercel rewrite."""
    def __init__(self, application):
        self.application = application

    def __call__(self, environ, start_response):
        path = environ.get("PATH_INFO", "")
        if path == "/app.py":
            environ["PATH_INFO"] = "/"
        elif path.startswith("/app.py/"):
            environ["PATH_INFO"] = path[len("/app.py"):]
        return self.application(environ, start_response)


app.wsgi_app = StripVercelFunctionPrefix(app.wsgi_app)

CORS(
    app,
    resources={
        r"/*": {
            "origins": [
                "https://grok-project-rk.web.app",
                "http://localhost:5000",
                "http://127.0.0.1:5000",
            ]
        }
    },
)


def load_knowledge():
    if not KNOWLEDGE_FILE.is_file():
        return ""
    try:
        return KNOWLEDGE_FILE.read_text(encoding="utf-8")
    except OSError:
        app.logger.exception("Could not read the knowledge document")
        return ""


def get_groq_client():
    api_key = os.getenv("GROQ_API_KEY")
    if not api_key:
        return None
    return Groq(api_key=api_key)


@app.get("/")
@app.get("/health")
def health():
    return jsonify({"status": "ok", "service": "Groq AI Assistant API"})


@app.post("/chat")
def chat():
    data = request.get_json(silent=True) or {}
    message = data.get("message", "")
    mode = data.get("mode", "basic")

    if not isinstance(message, str) or not message.strip():
        return jsonify({"error": "Message cannot be empty."}), 400

    if mode not in ("basic", "rag"):
        return jsonify({"error": "Invalid chat mode."}), 400

    client = get_groq_client()
    if client is None:
        return jsonify({"error": "The AI service is not configured yet. Add GROQ_API_KEY to the deployment environment."}), 503

    if mode == "basic":
        messages = [
            {
                "role": "system",
                "content": (
                    "You are a helpful, intelligent and friendly AI assistant. "
                    "Give clear, accurate and useful answers. Explain difficult "
                    "concepts simply and use formatting when useful."
                ),
            },
            {"role": "user", "content": message.strip()},
        ]
    else:
        document = load_knowledge()
        if not document:
            return jsonify({"error": "The knowledge document was not found or is empty."}), 404

        messages = [
            {
                "role": "system",
                "content": (
                    "You are a document-based AI assistant. Answer using only "
                    "the supplied document. Do not invent information. If the "
                    "answer is absent, say it is not available in the document."
                ),
            },
            {
                "role": "user",
                "content": f"DOCUMENT:\n\n{document}\n\nQUESTION:\n{message.strip()}",
            },
        ]

    try:
        response = client.chat.completions.create(
            model=MODEL,
            messages=messages,
            temperature=0.3,
            max_tokens=2048,
        )
        reply = response.choices[0].message.content or ""
        return jsonify({"reply": reply, "mode": mode, "model": MODEL})
    except Exception:
        app.logger.exception("Groq request failed")
        return jsonify({"error": "The AI service could not complete your request. Please try again."}), 502


@app.post("/clear")
def clear():
    return jsonify({"success": True, "message": "Conversation cleared."})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
