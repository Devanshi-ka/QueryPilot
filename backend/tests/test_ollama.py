import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import httpx2
from fastapi.testclient import TestClient

from backend.app.config import OllamaSettings, get_ollama_settings
from backend.app.main import create_app
from backend.app.ollama_service import OllamaService
from backend.database.seed import initialize_database


NEW_QUESTION = "How many orders were placed in January 2025?"
JANUARY_SQL = (
    "SELECT COUNT(*) AS order_count FROM orders "
    "WHERE order_date >= '2025-01-01' AND order_date < '2025-02-01'"
)


def model_reply(sql):
    return httpx2.Response(200, json={"done": True, "response": json.dumps({"sql": sql})})


class OllamaSettingsTests(unittest.TestCase):
    def test_mock_is_default_and_ollama_settings_come_from_environment(self):
        with patch.dict("os.environ", {}, clear=True):
            self.assertIsNone(get_ollama_settings())
        with patch.dict("os.environ", {
            "QUERY_PILOT_AI": "ollama",
            "OLLAMA_URL": "http://localhost:11435",
            "OLLAMA_MODEL": "qwen2.5-coder:3b",
        }, clear=True):
            self.assertEqual(
                get_ollama_settings(),
                OllamaSettings("http://localhost:11435", "qwen2.5-coder:3b"),
            )

    def test_settings_reject_remote_urls_and_cloud_model_tags(self):
        with self.assertRaisesRegex(ValueError, "loopback"):
            OllamaSettings("https://example.com")
        with self.assertRaisesRegex(ValueError, "local model"):
            OllamaSettings(model="example:large-cloud")


class OllamaQueryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        initialize_database(self.db_path)

    def make_client(self, handler):
        transport = httpx2.MockTransport(handler)
        service = OllamaService(OllamaSettings(), transport=transport)
        return TestClient(create_app(self.db_path, ollama=service))

    def test_model_gets_schema_and_answers_a_question_outside_the_mock_templates(self):
        def handle(request):
            self.assertEqual(str(request.url), "http://127.0.0.1:11434/api/generate")
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], "qwen2.5-coder:1.5b")
            self.assertEqual(payload["prompt"], NEW_QUESTION)
            self.assertFalse(payload["stream"])
            self.assertEqual(payload["format"]["required"], ["sql"])
            for schema_text in ("CREATE TABLE IF NOT EXISTS customers", "total_amount", "REFERENCES products"):
                self.assertIn(schema_text, payload["system"])
            return model_reply(JANUARY_SQL)

        with self.make_client(handle) as client:
            response = client.post(
                "/api/query", json={"question": NEW_QUESTION}, headers={"Origin": "http://127.0.0.1:5173"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-querypilot-engine"], "ollama")
        self.assertIn("x-querypilot-engine", response.headers["access-control-expose-headers"].lower())
        self.assertEqual(response.json()["columns"], ["order_count"])
        self.assertEqual(response.json()["rows"], [[15]])

    def test_dashboard_can_use_deterministic_templates_with_ollama_enabled(self):
        handler = Mock(side_effect=AssertionError("Ollama should not be called"))
        with self.make_client(handler) as client:
            response = client.post("/api/query?engine=mock", json={"question": "Show monthly sales."})
        handler.assert_not_called()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-querypilot-engine"], "mock")
        self.assertEqual(response.json()["columns"], ["month", "revenue"])
        self.assertEqual(response.json()["rows"][0], ["2025-01", 28222])

    def test_connection_failure_uses_mock_or_returns_friendly_unavailable_error(self):
        def offline(request):
            raise httpx2.ConnectError("internal transport details", request=request)

        with self.make_client(offline) as client:
            fallback = client.post("/api/query", json={"question": "Calculate total sales."})
            unavailable = client.post("/api/query", json={"question": NEW_QUESTION})
        self.assertEqual(fallback.status_code, 200)
        self.assertEqual(fallback.headers["x-querypilot-engine"], "mock-fallback")
        self.assertEqual(fallback.json()["rows"], [[240147]])
        self.assertEqual(unavailable.status_code, 503)
        self.assertIn("Ollama or its local model is unavailable", unavailable.json()["error"])
        self.assertNotIn("internal transport details", unavailable.text)

    def test_model_missing_and_read_timeout_use_mock_fallback(self):
        def missing(_request):
            return httpx2.Response(404, json={"error": "model not found"})

        def slow(request):
            raise httpx2.ReadTimeout("test timeout", request=request)

        for handler in (missing, slow):
            with self.subTest(handler=handler.__name__), self.make_client(handler) as client:
                response = client.post("/api/query", json={"question": "Calculate total sales."})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["x-querypilot-engine"], "mock-fallback")

    def test_unexpected_response_returns_clean_error(self):
        bodies = (
            httpx2.Response(200, text="not JSON"),
            httpx2.Response(200, json={"done": False, "response": "{}"}),
            httpx2.Response(200, json={"done": True, "response": "unstructured text"}),
            httpx2.Response(200, json={"done": True, "done_reason": "length", "response": '{"sql":null}'}),
            model_reply(42),
            model_reply("  "),
        )
        for body in bodies:
            with self.subTest(body=body.text), self.make_client(lambda _request: body) as client:
                response = client.post("/api/query", json={"question": NEW_QUESTION})
                self.assertEqual(response.status_code, 502)
                self.assertEqual(response.json()["status"], "error")
                self.assertIsNone(response.json()["sql"])

    def test_null_model_response_is_an_unsupported_question(self):
        with self.make_client(lambda _request: model_reply(None)) as client:
            response = client.post("/api/query", json={"question": NEW_QUESTION})
        self.assertEqual(response.status_code, 400)
        self.assertIn("currently unsupported", response.json()["error"])

    def test_rejected_model_sql_never_opens_the_database(self):
        original_contents = self.db_path.read_bytes()
        for sql in (
            "DELETE FROM orders",
            "UPDATE products SET price = 1",
            "SELECT name FROM customers; SELECT product_name FROM products",
            "SELECT name FROM",
        ):
            with self.subTest(sql=sql), self.make_client(lambda _request: model_reply(sql)) as client:
                with patch("backend.database.sql_execution.connect_db") as connect:
                    response = client.post("/api/query", json={"question": NEW_QUESTION})
                connect.assert_not_called()
                self.assertEqual(response.status_code, 502)
                self.assertIn("rejected by validation", response.json()["error"])
                self.assertIsNone(response.json()["sql"])
        self.assertEqual(self.db_path.read_bytes(), original_contents)

    def test_unknown_column_from_model_has_no_sqlite_details_in_response(self):
        with self.make_client(lambda _request: model_reply("SELECT absent_column FROM orders")) as client:
            response = client.post("/api/query", json={"question": NEW_QUESTION})
        self.assertEqual(response.status_code, 502)
        self.assertIn("could not run on the sample data", response.json()["error"])
        self.assertNotIn("absent_column", response.text)
