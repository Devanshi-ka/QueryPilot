"""Exercise dataset-aware query generation and isolation through FastAPI."""

import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
import httpx2

from backend.app.config import OllamaSettings
from backend.app.dataset_import import UPLOADED_TABLES
from backend.app.dataset_registry import DATASET_SECONDS
from backend.app.main import create_app
from backend.app.ollama_service import OllamaService
from backend.database.seed import initialize_database
from backend.database.sql_execution import SQLExecutionError, execute_select


ORIGIN = "http://127.0.0.1:8000"
QUERY = "/api/query"


class DatasetQueryTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.sample = self.root / "sample.db"
        initialize_database(self.sample)
        self.app = create_app(self.sample, dataset_temp_parent=self.root)
        self.client = self.enterContext(TestClient(self.app, base_url=ORIGIN))

    def upload(self, text="Name,産地 #!\n00123,東京\nJia,東京\nAna,Delhi\n"):
        response = self.client.post(
            "/api/datasets", files={"file": ("test.csv", text.encode(), "text/csv")},
            headers={"Origin": ORIGIN},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def ask(self, dataset, question="Show all rows."):
        response = self.client.post(QUERY, json={"dataset_id": dataset, "question": question})
        return response

    def model(self, handler):
        self.app.state.ollama = OllamaService(OllamaSettings(), transport=httpx2.MockTransport(handler))

    def test_isolated_datasets_and_sample_query(self):
        first = self.upload()
        second = self.upload("Name,City\nIsha,Mumbai\n")
        before = self.sample.read_bytes()
        response = self.ask(first)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json()["columns"], ["Name", "産地 #!"])
        self.assertEqual(response.json()["rows"], [["00123", "東京"], ["Jia", "東京"], ["Ana", "Delhi"]])
        self.assertEqual(self.ask(second).json()["rows"], [["Isha", "Mumbai"]])
        sample = self.client.post(QUERY, json={"question": "Calculate total sales."})
        self.assertEqual(sample.json()["rows"], [[240147]])
        self.assertEqual(self.sample.read_bytes(), before)

    def test_foreign_missing_deleted_and_expired_are_indistinguishable_before_generation(self):
        owned = self.upload()
        handler = Mock(side_effect=AssertionError("Model must not be called"))
        self.model(handler)
        guest = TestClient(self.app, base_url=ORIGIN)
        foreign = guest.post(QUERY, json={"dataset_id": owned, "question": "Show all rows."})
        missing = self.ask("0" * 32)
        invalid = self.ask("../sample.db")
        created = self.app.state.dataset_registry.files[owned].metadata.created_at.timestamp()
        with patch("backend.app.dataset_registry.time", return_value=created + DATASET_SECONDS + 1):
            expired = self.ask(owned)
        another = self.upload()
        deleted = self.client.delete(f"/api/datasets/{another}", headers={"Origin": ORIGIN})
        self.assertEqual(deleted.status_code, 204)
        for response in (foreign, missing, invalid, expired, self.ask(another)):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json(), {"detail": "Dataset not found."})
        handler.assert_not_called()

    def test_body_rejects_paths_and_invalid_questions(self):
        owned = self.upload()
        for body in (
            {"dataset_id": 10, "question": "Show all rows."},
            {"dataset_id": owned, "question": "  "},
            {"dataset_id": owned, "question": "Show all rows.", "database_path": "sample.db"},
        ):
            self.assertEqual(self.client.post(QUERY, json=body).status_code, 422)

    def test_csv_templates_limits_and_no_raw_sql(self):
        owned = self.upload("ID,産地 #!\n" + "00123,東京\n" * 105)
        first = self.ask(owned, "SHOW the first 10 rows.").json()
        self.assertEqual(first["row_count"], 10)
        self.assertFalse(first["truncated"])
        self.assertEqual(self.ask(owned, "Count the total rows.").json()["rows"], [[105]])
        group = self.ask(owned, 'Count records grouped by "産地 #!".').json()
        self.assertEqual(group["rows"], [["東京", 105]])
        self.assertEqual(group["columns"], ["産地 #!", "record_count"])
        self.assertIn("GROUP BY col_2", group["sql"])
        all_rows = self.ask(owned).json()
        self.assertEqual(all_rows["row_count"], 100)
        self.assertTrue(all_rows["truncated"])
        for question in ("Show monthly sales.", "SELECT * FROM uploaded_data", "Count records grouped by ID; DROP TABLE uploaded_data"):
            response = self.ask(owned, question)
            self.assertEqual(response.status_code, 400)
            self.assertIn("Count the total rows.", response.json()["error"])
        self.assertEqual(self.ask(owned, "Count the total rows.").json()["rows"], [[105]])

    def test_csv_result_size_and_empty_results(self):
        owned = self.upload("Notes\n" + ("x" * 100_000 + "\n") * 20)
        full = self.ask(owned).json()
        self.assertTrue(full["truncated"])
        self.assertEqual(full["row_count"], 10)
        empty = self.ask(self.upload("City\n")).json()
        self.assertEqual(empty["columns"], ["City"])
        self.assertEqual(empty["rows"], [])
        self.assertFalse(empty["truncated"])

    def test_everyday_question_examples_use_existing_csv_reports(self):
        owned = self.upload("Department\nSales\nSales\nSupport\n")
        for question, rows in (
            ("How many records are there?", [[3]]),
            ("Show the first 10 records.", [["Sales"], ["Sales"], ["Support"]]),
            ("Count records by Department.", [["Sales", 2], ["Support", 1]]),
        ):
            with self.subTest(question=question):
                response = self.ask(owned, question)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["rows"], rows)
        self.assertEqual(self.ask(owned, "Count records by Missing column.").status_code, 400)

    def test_ollama_uses_only_resolved_schema_and_supports_empty_results(self):
        owned = self.upload('"Office #"\nCSV_CELL_PRIVATE\n')

        def handle(request):
            payload = json.loads(request.content)
            self.assertIn('"col_1": "Office #"', payload["system"])
            self.assertIn("uploaded_data", payload["system"])
            self.assertNotIn("CSV_CELL_PRIVATE", request.content.decode())
            self.assertNotIn("CREATE TABLE IF NOT EXISTS customers", payload["system"])
            return self.reply("SELECT col_1 FROM uploaded_data WHERE col_1 = 'none'")

        self.model(handle)
        response = self.ask(owned, "Find an office with no matching location.")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["x-querypilot-engine"], "ollama")
        self.assertEqual(response.json()["columns"], ["Office #"])
        self.assertEqual(response.json()["rows"], [])

    def test_ollama_fallback_uses_only_csv_templates(self):
        owned = self.upload()

        def offline(request):
            raise httpx2.ConnectError("test offline", request=request)

        self.model(offline)
        fallback = self.ask(owned, "Count the total rows.")
        self.assertEqual(fallback.headers["x-querypilot-engine"], "mock-fallback")
        self.assertEqual(fallback.json()["rows"], [[3]])
        unsupported = self.ask(owned, "Calculate total sales.")
        self.assertEqual(unsupported.status_code, 503)
        self.assertIn("CSV template", unsupported.json()["error"])

    def test_ollama_large_schema_uses_fallback_without_http_request(self):
        owned = self.upload(f"{'x' * 8_001}\nvalue\n")
        handler = Mock(side_effect=AssertionError("Oversized prompt must stay local"))
        self.model(handler)
        response = self.ask(owned, "Count rows.")
        self.assertEqual(response.headers["x-querypilot-engine"], "mock-fallback")
        self.assertEqual(response.json()["rows"], [[1]])
        self.assertIn("column labels are too large", self.ask(owned, "Which records match?").json()["error"])
        handler.assert_not_called()

    def test_csv_rejects_a_projection_with_excessive_repeated_label_text(self):
        owned = self.upload(f"{'x' * 6_000}\nvalue\n")
        projection = ", ".join(["col_1"] * 200)
        self.model(lambda request: self.reply(f"SELECT {projection} FROM uploaded_data"))
        response = self.ask(owned)
        self.assertEqual(response.status_code, 400)
        self.assertIn("fewer columns", response.json()["error"])

    def test_rejects_disallowed_generated_sql_before_opening_db(self):
        owned = self.upload()
        path = self.app.state.dataset_registry.files[owned].path
        before = path.read_bytes()
        for sql in (
            "SELECT name FROM customers",
            "SELECT * FROM main.uploaded_data",
            "SELECT * FROM sqlite_schema",
            "WITH hidden AS (SELECT name FROM sqlite_schema) SELECT * FROM hidden",
            "SELECT * FROM uploaded_data; SELECT 1",
            "DELETE FROM uploaded_data",
        ):
            with self.subTest(sql=sql), patch("backend.database.sql_execution.connect_db") as connect:
                self.model(lambda request: self.reply(sql))
                response = self.ask(owned)
                self.assertEqual(response.status_code, 502)
                self.assertIn("rejected by validation", response.json()["error"])
                connect.assert_not_called()
        self.assertEqual(path.read_bytes(), before)

    def test_authorizer_independently_denies_other_tables_and_writes(self):
        owned = self.upload()
        path = self.app.state.dataset_registry.files[owned].path
        allowed = execute_select(path, "SELECT COL_1 FROM UPLOADED_DATA LIMIT 1", allowed_tables=UPLOADED_TABLES)
        self.assertEqual(allowed.rows, [("00123",)])
        for sql in ("SELECT name FROM sqlite_schema", "DELETE FROM uploaded_data"):
            with self.subTest(sql=sql), patch("backend.database.sql_execution.validate_select", return_value=sql):
                with self.assertRaises(SQLExecutionError) as failure:
                    execute_select(path, sql, allowed_tables=UPLOADED_TABLES)
                self.assertEqual(failure.exception.__cause__.sqlite_errorcode, sqlite3.SQLITE_AUTH)

    def test_sqlite_progress_timeout_is_safe(self):
        owned = self.upload("Name\n" + "x\n" * 100)
        self.model(lambda request: self.reply(
            "SELECT COUNT(*) FROM uploaded_data a CROSS JOIN uploaded_data b CROSS JOIN uploaded_data c"
        ))
        with patch("backend.database.sql_execution.MAX_QUERY_SECONDS", 0):
            response = self.ask(owned)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "The database could not complete the query.")
        self.assertIsNone(response.json()["sql"])

    def test_query_holds_lease_through_model_and_execution(self):
        owned = self.upload()
        registry = self.app.state.dataset_registry
        entry = registry.files[owned]

        def handle(request):
            retired = self.client.delete(f"/api/datasets/{owned}", headers={"Origin": ORIGIN})
            self.assertEqual(retired.status_code, 204)
            self.assertTrue(entry.path.exists())
            return self.reply("SELECT COUNT(*) FROM uploaded_data")

        self.model(handle)
        self.assertEqual(self.ask(owned).json()["rows"], [[3]])
        self.assertFalse(entry.path.exists())
        self.assertEqual(self.ask(owned).status_code, 404)

    @staticmethod
    def reply(sql):
        return httpx2.Response(200, json={"done": True, "response": json.dumps({"sql": sql})})
