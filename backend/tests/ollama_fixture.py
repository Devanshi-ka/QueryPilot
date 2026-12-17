"""Small, deterministic Ollama HTTP server for integration and browser tests."""

import json
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from backend.app.config import OllamaSettings


JANUARY_QUESTION = "How many orders were placed in January 2025?"
JANUARY_SQL = (
    "SELECT COUNT(*) AS order_count FROM orders "
    "WHERE order_date >= '2025-01-01' AND order_date < '2025-02-01'"
)
MODEL = "querypilot-test-model"


class OllamaHandler(BaseHTTPRequestHandler):
    def log_message(self, _format, *_args):
        pass

    def send_json(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/api/generate":
            self.send_json(404, {"error": "Unknown fixture endpoint"})
            return

        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        system = payload.get("system", "")
        csv_schema = "Column identifiers and labels:" in system and "uploaded_data" in system
        if (
            payload.get("stream") is not False
            or payload.get("format", {}).get("required") != ["sql"]
            or (not csv_schema and "CREATE TABLE IF NOT EXISTS orders" not in system)
        ):
            self.send_json(400, {"error": "Expected a structured request with the schema"})
            return

        question = payload.get("prompt")
        if csv_schema:
            if question == "Find entries in Tokyo." and '"col_2": "City"' in system:
                sql = "SELECT col_1 FROM uploaded_data WHERE col_2 = 'Tokyo'"
                self.send_json(200, {"done": True, "response": json.dumps({"sql": sql})})
            else:
                self.send_json(404, {"error": "Fixture model is unavailable for this question"})
            return
        if payload.get("model") != MODEL or question == "Calculate total sales.":
            self.send_json(404, {"error": "Fixture model is unavailable"})
            return

        replies = {
            JANUARY_QUESTION: JANUARY_SQL,
            "Try an unsafe statement.": "DELETE FROM orders",
        }
        self.send_json(200, {"done": True, "response": json.dumps({"sql": replies.get(question)})})


@contextmanager
def local_ollama():
    """Run the fixture on an available loopback port and close it after use."""
    with ThreadingHTTPServer(("127.0.0.1", 0), OllamaHandler) as server:
        thread = Thread(target=lambda: server.serve_forever(poll_interval=0.05), daemon=True)
        thread.start()
        try:
            yield OllamaSettings(f"http://127.0.0.1:{server.server_port}", MODEL)
        finally:
            server.shutdown()
            thread.join()
