"""Exercise FastAPI, SQLite, and Ollama's HTTP contract together."""

import socket
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.config import OllamaSettings
from backend.app.main import create_app
from backend.app.ollama_service import OllamaService
from backend.database.seed import initialize_database
from backend.tests.ollama_fixture import JANUARY_QUESTION, local_ollama


class QueryIntegrationTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.database = Path(directory) / "test.db"
        initialize_database(self.database)

    def client(self, settings):
        return self.enterContext(TestClient(create_app(self.database, ollama=OllamaService(settings))))

    def test_model_sql_reaches_sqlite_over_the_complete_query_flow(self):
        client = self.client(self.enterContext(local_ollama()))
        response = client.post("/api/query", json={"question": JANUARY_QUESTION})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-querypilot-engine"], "ollama")
        result = response.json()
        self.assertEqual(result["question"], JANUARY_QUESTION)
        self.assertEqual(result["columns"], ["order_count"])
        self.assertEqual(result["rows"], [[15]])
        self.assertEqual(result["row_count"], 1)

    def test_unsafe_model_sql_is_rejected_and_sample_orders_survive(self):
        client = self.client(self.enterContext(local_ollama()))
        original = self.database.read_bytes()
        response = client.post("/api/query", json={"question": "Try an unsafe statement."})

        self.assertEqual(response.status_code, 502)
        self.assertIsNone(response.json()["sql"])
        self.assertEqual(client.get("/api/dashboard/stats").json()["total_orders"], 90)
        self.assertEqual(self.database.read_bytes(), original)

    def test_missing_model_over_http_uses_mock_and_reports_missing_fallback(self):
        settings = self.enterContext(local_ollama())
        client = self.client(OllamaSettings(settings.url, "missing-test-model"))
        fallback = client.post("/api/query", json={"question": "Calculate total sales."})
        unavailable = client.post("/api/query", json={"question": JANUARY_QUESTION})

        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.headers["x-querypilot-engine"], "mock-fallback")
        self.assertEqual(fallback.json()["rows"], [[240147]])
        self.assertEqual(unavailable.status_code, 503)
        self.assertIn("Ollama or its local model is unavailable", unavailable.json()["error"])
        self.assertNotIn(settings.url, unavailable.text)

    def test_real_connection_failure_uses_mock_fallback(self):
        with socket.socket() as unavailable:
            # Reserve the port without listening so another service cannot answer.
            unavailable.bind(("127.0.0.1", 0))
            url = f"http://127.0.0.1:{unavailable.getsockname()[1]}"
            response = self.client(OllamaSettings(url)).post(
                "/api/query", json={"question": "Show all customers."}
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-querypilot-engine"], "mock-fallback")
        self.assertEqual(response.json()["row_count"], 24)

    def test_malformed_json_returns_fastapi_validation_error(self):
        client = self.client(self.enterContext(local_ollama()))
        response = client.post("/api/query", content="{", headers={"Content-Type": "application/json"})

        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json()["detail"][0]["type"], "json_invalid")
