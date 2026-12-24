"""Exercise CSV downloads with the real query executor and temporary datasets."""

import csv
import sqlite3
from contextlib import contextmanager
from dataclasses import replace
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from backend.app.main import PUBLIC_DATASET_ORIGIN, create_app
from backend.app.query_exports import ExportRegistry
from backend.app.query_limits import MAX_QUERY_BODY_BYTES
from backend.database.seed import initialize_database
from backend.database.sql_execution import open_select_cursor


ORIGIN = "http://127.0.0.1:8000"
QUERY = "/api/query"
EXPORT = f"{QUERY}/export"


class QueryExportTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.sample = self.root / "sample.db"
        initialize_database(self.sample)
        self.app = create_app(self.sample, dataset_temp_parent=self.root)
        self.client = self.enterContext(TestClient(self.app, base_url=ORIGIN))

    def upload(self, rows, *, client=None):
        response = (client or self.client).post(
            "/api/datasets", files={"file": ("test.csv", rows.encode(), "text/csv")}, headers={"Origin": ORIGIN},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def ask(self, question, dataset_id=None, *, client=None):
        response = (client or self.client).post(QUERY, json={"question": question, "dataset_id": dataset_id})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def download(self, export_id, dataset_id=None, *, client=None):
        return (client or self.client).post(EXPORT, json={"export_id": export_id, "dataset_id": dataset_id})

    def rows(self, response):
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "text/csv; charset=utf-8")
        self.assertEqual(response.headers["content-disposition"], 'attachment; filename="querypilot-results.csv"')
        self.assertEqual(response.headers["cache-control"], "no-store")
        return list(csv.reader(StringIO(response.text, newline="")))

    def test_sample_export_establishes_a_visitor_session(self):
        result = self.ask("Calculate total sales.")
        self.assertRegex(result["export_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(self.rows(self.download(result["export_id"])), [["total_sales"], ["240147"]])
        guest = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(guest.close)
        self.ask("Calculate total sales.", client=guest)
        self.assertEqual(self.download(result["export_id"], client=guest).status_code, 404)

    def test_uploaded_export_preserves_bound_text_beyond_the_preview(self):
        data = "Ticket ID,Status\n" + "00123,Open\n" * 105 + "123,Closed\n"
        dataset = self.upload(data)
        result = self.ask("Show records where Ticket ID is 00123.", dataset)
        self.assertEqual(result["row_count"], 100)
        self.assertTrue(result["truncated"])
        self.assertEqual(self.rows(self.download(result["export_id"], dataset)),
                         [["Ticket ID", "Status"]] + [["00123", "Open"]] * 105)

    def test_export_preserves_query_order_and_limit_without_regenerating_model_sql(self):
        dataset = self.upload("Name\nFirst\nSecond\nThird\n")
        self.app.state.ollama = Mock()
        generate = self.app.state.ollama.generate
        generate.return_value = "SELECT col_1 FROM uploaded_data ORDER BY rowid DESC LIMIT 2"
        result = self.ask("List the last two entries.", dataset)
        self.assertEqual(self.rows(self.download(result["export_id"], dataset)), [["Name"], ["Third"], ["Second"]])
        generate.assert_called_once()

    def test_no_matches_export_headers_or_a_zero_count(self):
        dataset = self.upload("Ticket ID,Status\n00123,Open\n")
        for question, expected in (
            ("Show records where Status is Closed.", [["Ticket ID", "Status"]]),
            ("Count records where Status is Closed.", [["record_count"], ["0"]]),
        ):
            with self.subTest(question=question):
                result = self.ask(question, dataset)
                self.assertEqual(self.rows(self.download(result["export_id"], dataset)), expected)

    def test_duplicate_headers_unicode_quotes_newlines_and_blank_fields(self):
        dataset = self.upload('Code café,Notes\n00123,"A ""quote""\r\nnext line"\n00001,\n')
        self.app.state.ollama = Mock()
        self.app.state.ollama.generate.return_value = (
            "SELECT col_1, col_1, col_2, NULL AS missing, -2 AS numeric FROM uploaded_data ORDER BY rowid"
        )
        result = self.ask("Show these fields together.", dataset)
        response = self.download(result["export_id"], dataset)
        self.assertEqual(self.rows(response), [
            ["Code café", "Code café", "Notes", "missing", "numeric"],
            ["00123", "00123", 'A "quote"\r\nnext line', "", "-2"],
            ["00001", "00001", "", "", "-2"],
        ])
        self.assertTrue(response.content.endswith(b"\r\n"))

    def test_formula_like_strings_are_marked_as_text_in_headers_and_rows(self):
        dataset = self.upload("=Label\n=example\n+example\n-example\n@example\n  ＝example\n\texample\nordinary\n")
        result = self.ask("Show all rows.", dataset)
        values = self.rows(self.download(result["export_id"], dataset))
        self.assertEqual(values, [
            ["Text: =Label"], ["Text: =example"], ["Text: +example"], ["Text: -example"],
            ["Text: @example"], ["Text:   ＝example"], ["Text: \texample"], ["ordinary"],
        ])

    def test_failed_and_ambiguous_queries_do_not_issue_export_ids(self):
        dataset = self.upload("Home City,Home_City\nDelhi,Surat\n")
        for question, status in (
            ("Count records where home-city is Delhi.", 409),
            ("Show records where home-city is above 20.", 400),
        ):
            response = self.client.post(QUERY, json={"question": question, "dataset_id": dataset})
            self.assertEqual(response.status_code, status)
            self.assertNotIn("export_id", response.json())

    def test_invalid_expired_foreign_deleted_and_mismatched_exports_are_rejected(self):
        dataset = self.upload("Status\nOpen\n")
        other_dataset = self.upload("Status\nClosed\n")
        result = self.ask("Show all rows.", dataset)
        export_id = result["export_id"]
        guest = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(guest.close)
        self.upload("Status\nOther\n", client=guest)
        self.assertEqual(self.download(export_id, dataset, client=guest).status_code, 404)
        self.assertEqual(self.download(export_id, other_dataset).status_code, 404)
        self.assertEqual(self.download(export_id).status_code, 404)
        self.assertEqual(self.download("0" * 32, dataset).status_code, 404)
        self.assertEqual(self.download("invalid", dataset).status_code, 422)
        expired = self.app.state.query_exports.find(export_id, self.app.state.dataset_registry.files[dataset].owner, dataset)
        with patch("backend.app.query_exports.monotonic", return_value=expired.expires_at):
            self.assertEqual(self.download(export_id, dataset).status_code, 404)
        fresh = self.ask("Show all rows.", dataset)["export_id"]
        self.assertEqual(self.client.delete(f"/api/datasets/{dataset}", headers={"Origin": ORIGIN}).status_code, 204)
        response = self.download(fresh, dataset)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_export_revalidates_the_saved_query_and_rejects_extra_input(self):
        dataset = self.upload("Status\nOpen\n")
        export_id = self.ask("Show all rows.", dataset)["export_id"]
        owner = self.app.state.dataset_registry.files[dataset].owner
        descriptor = self.app.state.query_exports.find(export_id, owner, dataset)
        invalid = replace(descriptor, sql="SELECT name FROM customers")
        with (
            patch.object(self.app.state.query_exports, "find", return_value=invalid),
            patch("backend.database.sql_execution.connect_db") as connect,
        ):
            response = self.download(export_id, dataset)
            self.assertEqual(response.status_code, 500)
            self.assertNotIn("customers", response.text)
            connect.assert_not_called()
        response = self.client.post(EXPORT, json={"export_id": export_id, "sql": "private input"})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("private input", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")

    def test_limit_and_timeout_errors_return_no_partial_file_and_release_resources(self):
        dataset = self.upload("Status\nOpen\nClosed\n")
        export_id = self.ask("Show all rows.", dataset)["export_id"]
        entry = self.app.state.dataset_registry.files[dataset]
        cursors = []

        @contextmanager
        def track_cursor(*args, **kwargs):
            self.assertEqual(entry.readers, 1)
            with open_select_cursor(*args, **kwargs) as execution:
                cursors.append(execution[1])
                yield execution

        for setting, value, status, message in (
            ("backend.app.query_exports.MAX_EXPORT_ROWS", 1, 413, "10,000 rows"),
            ("backend.app.query_exports.MAX_EXPORT_BYTES", 17, 413, "5 MiB"),
            ("backend.database.sql_execution.MAX_QUERY_SECONDS", 0, 503, "timed out"),
        ):
            with (
                self.subTest(setting=setting),
                patch(setting, value),
                patch("backend.app.query_exports.open_select_cursor", side_effect=track_cursor),
            ):
                response = self.download(export_id, dataset)
                self.assertEqual(response.status_code, status)
                self.assertIn(message, response.json()["detail"])
                self.assertNotIn("content-disposition", response.headers)
                self.assertEqual(entry.readers, 0)
                with self.assertRaises(sqlite3.ProgrammingError):
                    cursors[-1].fetchone()
        self.assertEqual(self.rows(self.download(export_id, dataset)), [["Status"], ["Open"], ["Closed"]])

    def test_export_shares_public_quota_and_body_limits(self):
        app = create_app(self.sample, public_demo=True)
        with TestClient(app, base_url=PUBLIC_DATASET_ORIGIN) as browser:
            with patch("backend.app.query_limits.QUERIES_PER_MINUTE", 3):
                result = self.ask("Calculate total sales.", client=browser)
                oversized = browser.post(EXPORT, content=b"x" * (MAX_QUERY_BODY_BYTES + 1))
                self.assertEqual(oversized.status_code, 413)
                self.assertEqual(self.download(result["export_id"], client=browser).status_code, 200)
                denied = self.download(result["export_id"], client=browser)
                self.assertEqual(denied.status_code, 429)
                self.assertIn("retry-after", denied.headers)
                self.assertEqual(browser.get("/api/health").status_code, 200)

    def test_registry_evicts_the_oldest_descriptor_when_full(self):
        registry = ExportRegistry()
        with patch("backend.app.query_exports.MAX_EXPORTS", 2):
            first, second, third = [registry.remember("owner", None, "SELECT 1", ()) for _ in range(3)]
        self.assertIsNone(registry.find(first, "owner", None))
        self.assertIsNotNone(registry.find(second, "owner", None))
        self.assertIsNotNone(registry.find(third, "owner", None))
