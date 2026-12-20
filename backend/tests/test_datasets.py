"""Exercise dataset imports and ownership with disposable databases."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app.dataset_registry import DATASET_SECONDS, IMPORT_RESERVATION
from backend.app.main import PUBLIC_DATASET_ORIGIN, create_app
from backend.database.seed import initialize_database


ORIGIN = "http://127.0.0.1:8000"
DATASETS = "/api/datasets"


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.sample = self.root / "sample.db"
        self.app = create_app(self.sample, dataset_temp_parent=self.root)
        self.client = self.enterContext(TestClient(self.app, base_url=ORIGIN))
        self.registry = self.app.state.dataset_registry

    def upload(self, data=b"ID,Note\n00123,Hello\n", *, client=None, origin=ORIGIN, name="records.csv"):
        return (client if client is not None else self.client).post(
            DATASETS, files={"file": (name, data, "text/csv")},
            headers={"Origin": origin} if origin is not None else {},
        )

    def imported(self, **kwargs):
        response = self.upload(**kwargs)
        self.assertEqual(response.status_code, 201, response.text)
        return response, response.json()

    def files(self):
        return list(self.root.glob("querypilot-data-*/*"))

    def test_import_preserves_header_labels_zeros_empty_and_mixed_cells(self):
        body = 'select,A B,A-B,名, Amount \r\n00123,"!; DROP TABLE uploaded_data",,é,12\r\n2,plain,,漢,mixed\r\n'
        _, result = self.imported(data=body.encode("utf-8-sig"), name="folder/records.csv")
        self.assertEqual(result["filename"], "records.csv")
        self.assertEqual(result["row_count"], 2)
        self.assertEqual(result["column_count"], 5)
        self.assertEqual([column["label"] for column in result["columns"]], ["select", "A B", "A-B", "名", " Amount "])
        self.assertEqual([column["sql_name"] for column in result["columns"]], [f"col_{i}" for i in range(1, 6)])
        self.assertEqual(len(self.files()), 1)
        with closing(sqlite3.connect(self.files()[0].as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT * FROM uploaded_data ORDER BY rowid").fetchall(), [
                ("00123", "!; DROP TABLE uploaded_data", "", "é", "12"),
                ("2", "plain", "", "漢", "mixed"),
            ])
            self.assertEqual(db.execute("SELECT typeof(col_1), typeof(col_5) FROM uploaded_data LIMIT 1").fetchone(),
                             ("text", "text"))

    def test_utf8_and_header_only_import(self):
        _, result = self.imported(data="Résumé,東京\n".encode())
        self.assertEqual(result["row_count"], 0)
        self.assertEqual(result["column_count"], 2)
        with closing(sqlite3.connect(self.files()[0].as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT * FROM uploaded_data").fetchall(), [])

    def test_full_row_limit_imports_all_records_and_one_more_row_is_rejected(self):
        record = b"00123," + b"x" * 94 + b"\n"
        data = b"ID,Note\n" + record * 50_000
        _, result = self.imported(data=data)
        self.assertEqual(result["row_count"], 50_000)
        with closing(sqlite3.connect(self.files()[0].as_uri() + "?mode=ro", uri=True)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*), MIN(col_1) FROM uploaded_data").fetchone(), (50_000, "00123"))
        self.assertEqual(self.upload(data + record).status_code, 400)
        self.assertEqual(len(self.files()), 1)

    def test_duplicate_headers_and_invalid_csv_leave_no_files(self):
        for body in (b"Name, NAME\nA,B", b'Name\nA"bad', b"Name\n\xff"):
            with self.subTest(body=body):
                self.assertEqual(self.upload(body).status_code, 400)
                self.assertEqual(self.files(), [])
        self.assertEqual(self.client.get(DATASETS).json(), [])
        self.assertFalse(self.client.cookies)

    def test_late_validation_failure_discards_partial_database_and_preserves_prior_import(self):
        _, prior = self.imported()
        original = self.files()[0]
        before = original.read_bytes()
        invalid = self.upload(b"ID,Note\n123,written before failure\n456\n")
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.files(), [original])
        self.assertEqual(original.read_bytes(), before)
        self.assertEqual(self.client.get(DATASETS).json(), [prior])

    def test_list_metadata_delete_and_private_response_shape(self):
        self.assertEqual(self.client.get(DATASETS).json(), [])
        response, data = self.imported()
        self.assertEqual(set(data), {"id", "filename", "created_at", "expires_at", "row_count", "column_count", "columns"})
        self.assertEqual(
            (datetime.fromisoformat(data["expires_at"]) - datetime.fromisoformat(data["created_at"])).total_seconds(),
            DATASET_SECONDS,
        )
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertIn("HttpOnly", response.headers["set-cookie"])
        self.assertIn("SameSite=strict", response.headers["set-cookie"])
        self.assertNotIn("Secure", response.headers["set-cookie"])
        self.assertNotIn("Domain=", response.headers["set-cookie"])
        self.assertEqual(self.client.get(DATASETS).json(), [data])
        url = f"{DATASETS}/{data['id']}"
        self.assertEqual(self.client.get(url).json(), data)
        self.assertEqual(self.client.delete(url, headers={"Origin": ORIGIN}).status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertEqual(self.files(), [])

    def test_summary_counts_nonblank_cells_and_keeps_header_labels(self):
        _, dataset = self.imported(data=b" ID ,Name,Note\n00123,Ada,\n,  ,0\n")
        response = self.client.get(f"{DATASETS}/{dataset['id']}/summary")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), {
            "filename": "records.csv", "row_count": 2, "column_count": 3,
            "completeness_percent": 50.0,
            "columns": [
                {"label": " ID ", "non_empty_count": 1},
                {"label": "Name", "non_empty_count": 1},
                {"label": "Note", "non_empty_count": 1},
            ],
        })

    def test_header_only_summary_has_no_completeness_percentage(self):
        _, dataset = self.imported(data=b"Name,City\n")
        response = self.client.get(f"{DATASETS}/{dataset['id']}/summary")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["completeness_percent"])
        self.assertEqual([column["non_empty_count"] for column in response.json()["columns"]], [0, 0])

    def test_summary_hides_foreign_and_expired_datasets(self):
        _, dataset = self.imported()
        path = f"{DATASETS}/{dataset['id']}/summary"
        other = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(other.close)
        foreign = other.get(path)
        unknown = other.get(f"{DATASETS}/{uuid4().hex}/summary")
        self.assertEqual((foreign.status_code, foreign.json()), (404, unknown.json()))
        self.assertEqual(unknown.status_code, 404)
        with patch("backend.app.dataset_registry.time", return_value=time() + DATASET_SECONDS + 1):
            expired = self.client.get(path)
        self.assertEqual((expired.status_code, expired.json()), (404, unknown.json()))

    def test_independent_visitors_cannot_list_read_or_delete_each_others_datasets(self):
        _, first = self.imported()
        other = TestClient(self.app, base_url=ORIGIN)
        self.addCleanup(other.close)
        _, second = self.imported(client=other, name="second.csv")
        self.assertEqual(self.client.get(DATASETS).json(), [first])
        self.assertEqual(other.get(DATASETS).json(), [second])
        foreign = f"{DATASETS}/{first['id']}"
        unknown = f"{DATASETS}/{uuid4().hex}"
        for method in ("GET", "DELETE"):
            a = other.request(method, foreign, headers={"Origin": ORIGIN})
            b = other.request(method, unknown, headers={"Origin": ORIGIN})
            self.assertEqual((a.status_code, a.json()), (404, b.json()))
            self.assertEqual(b.status_code, 404)
        other.cookies.set(self.app.state.dataset_sessions.cookie_name, first["id"])
        self.assertEqual(other.get(foreign).status_code, 404)
        self.assertEqual(self.client.get(foreign).status_code, 200)

    def test_csrf_rejects_missing_untrusted_and_forged_host_origins(self):
        _, dataset = self.imported()
        path = f"{DATASETS}/{dataset['id']}"
        for origin in (None, "null", "http://127.0.0.1:8000.attacker.test", "https://attacker.test"):
            with self.subTest(origin=origin):
                self.assertEqual(self.upload(origin=origin).status_code, 403)
                headers = {"Host": "attacker.test"}
                if origin is not None:
                    headers["Origin"] = origin
                self.assertEqual(self.client.delete(path, headers=headers).status_code, 403)
        self.assertEqual(self.client.get(path).status_code, 200)
        self.assertEqual(len(self.files()), 1)

    def test_public_cookie_is_host_only_secure_and_origins_are_restricted(self):
        app = create_app(self.sample, dataset_temp_parent=self.root, public_demo=True)
        with TestClient(app, base_url=PUBLIC_DATASET_ORIGIN) as public:
            self.assertEqual(self.upload(client=public).status_code, 403)
            response, data = self.imported(client=public, origin=PUBLIC_DATASET_ORIGIN)
            cookie = response.headers["set-cookie"]
            self.assertTrue(cookie.startswith("__Host-querypilot-dataset="))
            for attribute in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"):
                self.assertIn(attribute, cookie)
            self.assertNotIn("Domain=", cookie)
            self.assertEqual(public.get(DATASETS).json(), [data])

    def test_public_import_uses_the_preview_quota_and_preserves_the_query_quota(self):
        app = create_app(self.sample, dataset_temp_parent=self.root, public_demo=True)
        with patch("backend.app.query_limits.UPLOADS_PER_MINUTE", 1), TestClient(
            app, base_url=PUBLIC_DATASET_ORIGIN,
        ) as public:
            self.imported(client=public, origin=PUBLIC_DATASET_ORIGIN)
            payload = {"file": ("sample.csv", b"Name\nAda\n")}
            preview = public.post("/api/uploads/csv/validate", files=payload)
            self.assertEqual(preview.status_code, 429)
            self.assertGreater(int(preview.headers["retry-after"]), 0)
            self.assertEqual(public.post("/api/query", json={"question": ""}).status_code, 422)

    def test_local_cors_allows_credentialed_delete_preflight(self):
        response = self.client.options(f"{DATASETS}/{uuid4().hex}", headers={
            "Origin": "http://127.0.0.1:5173",
            "Access-Control-Request-Method": "DELETE",
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], "http://127.0.0.1:5173")
        self.assertEqual(response.headers["access-control-allow-credentials"], "true")

    def test_restart_rejects_a_previous_session_and_never_discovers_existing_files(self):
        _, dataset = self.imported()
        restart = create_app(self.sample, dataset_temp_parent=self.root)
        with TestClient(restart, base_url=ORIGIN, cookies=self.client.cookies) as client:
            self.assertEqual(client.get(DATASETS).json(), [])
            self.assertEqual(client.get(f"{DATASETS}/{dataset['id']}").status_code, 404)

    def test_expiry_hides_dataset_but_defers_file_removal_during_reader_lease(self):
        _, data = self.imported()
        request_owner = next(iter(self.registry.files.values())).owner
        with self.registry.lease(request_owner, data["id"]) as entry:
            with patch("backend.app.dataset_registry.time", return_value=time() + DATASET_SECONDS + 1):
                self.assertEqual(self.client.get(DATASETS).json(), [])
                self.assertEqual(self.client.get(f"{DATASETS}/{data['id']}").status_code, 404)
                self.assertTrue(entry.path.exists())
        self.assertEqual(self.files(), [])

    def test_delete_defers_file_removal_during_reader_lease(self):
        _, data = self.imported()
        owner = next(iter(self.registry.files.values())).owner
        with self.registry.lease(owner, data["id"]) as entry:
            self.assertEqual(self.client.delete(f"{DATASETS}/{data['id']}", headers={"Origin": ORIGIN}).status_code, 204)
            self.assertTrue(entry.path.exists())
        self.assertEqual(self.files(), [])

    def test_delete_reports_expired_datasets_as_not_found(self):
        _, data = self.imported()
        path = f"{DATASETS}/{data['id']}"
        with patch("backend.app.dataset_registry.time", return_value=time() + DATASET_SECONDS + 1):
            response = self.client.delete(path, headers={"Origin": ORIGIN})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json(), {"detail": "Dataset not found."})
        self.assertEqual(self.client.get(DATASETS).json(), [])
        self.assertEqual(self.files(), [])

    def test_concurrent_import_reservation_is_enforced_before_file_parsing(self):
        with patch("backend.app.dataset_registry.MAX_CONCURRENT_IMPORTS", 1):
            with self.registry.reserve("owner-in-flight"):
                self.assertEqual(self.upload(b"malformed").status_code, 429)
            self.imported()

    def test_owner_count_and_storage_limits_preserve_existing_data(self):
        _, first = self.imported()
        with patch("backend.app.dataset_registry.MAX_DATASETS_PER_OWNER", 1):
            self.assertEqual(self.upload().status_code, 409)
        with patch("backend.app.dataset_registry.MAX_OWNER_STORAGE", IMPORT_RESERVATION):
            self.assertEqual(self.upload().status_code, 507)
        with patch("backend.app.dataset_registry.MAX_TOTAL_STORAGE", IMPORT_RESERVATION):
            other = TestClient(self.app, base_url=ORIGIN)
            self.addCleanup(other.close)
            self.assertEqual(self.upload(client=other).status_code, 507)
        self.assertEqual(self.client.get(DATASETS).json(), [first])

    def test_sample_database_and_existing_preview_are_preserved(self):
        initialize_database(self.sample)
        before = self.sample.read_bytes()
        preview = self.client.post("/api/uploads/csv/validate", files={"file": ("a.csv", b"Name\nAda\n")})
        self.assertEqual(preview.json()["preview"], [["Ada"]])
        self.imported()
        self.assertEqual(self.client.get("/api/health").status_code, 200)
        self.assertEqual(self.client.get("/api/dashboard/stats").json()["total_revenue"], 240147)
        query = self.client.post("/api/query", json={"question": "Calculate total sales"})
        self.assertEqual(query.json()["rows"], [[240147]])
        self.assertEqual(self.sample.read_bytes(), before)

    def test_shutdown_cleans_temporary_datasets(self):
        app = create_app(self.sample, dataset_temp_parent=self.root)
        with TestClient(app, base_url=ORIGIN) as client:
            self.imported(client=client)
            self.assertEqual(len(self.files()), 1)
        self.assertEqual(self.files(), [])

    def test_registry_close_does_not_unlink_a_leased_file(self):
        _, data = self.imported()
        owner = next(iter(self.registry.files.values())).owner
        with self.registry.lease(owner, data["id"]) as entry:
            self.registry.close()
            self.assertTrue(entry.path.exists())
            self.assertEqual(self.client.get(DATASETS).json(), [])
        self.assertEqual(self.files(), [])
