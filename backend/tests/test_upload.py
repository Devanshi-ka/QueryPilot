import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi import HTTPException, Request, Response
from fastapi.testclient import TestClient

from backend.app.csv_preview import MAX_FILE_BYTES
from backend.app.main import create_app
from backend.app.upload_routes import CSV_UPLOAD_PATH, validate_csv
from backend.database.seed import initialize_database


class CSVUploadTests(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        self.database = folder / "sample.db"
        self.client = self.enterContext(TestClient(create_app(self.database)))

    def upload(self, content, name="sample.csv", content_type="text/csv"):
        return self.client.post(CSV_UPLOAD_PATH, files={"file": (name, content, content_type)})

    def assert_upload_error(self, content, message, status=400, **kwargs):
        response = self.upload(content, **kwargs)
        self.assertEqual(response.status_code, status, response.text)
        self.assertIn(message, response.json()["detail"])

    def test_valid_csv_returns_metadata_and_preview_even_with_generic_mime(self):
        content = b"Employee,Salary\nRahul,50000\nPriya,45000\n"
        response = self.upload(content, name="Employees.CSV", content_type="application/octet-stream")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "success": True, "filename": "Employees.CSV", "file_size": len(content),
            "total_rows": 2, "total_columns": 2, "columns": ["Employee", "Salary"],
            "non_empty_counts": [2, 2], "preview": [["Rahul", "50000"], ["Priya", "45000"]],
        })
        self.assertFalse(self.database.exists())

    def test_utf8_values(self):
        response = self.upload("Name,City\nÉva,東京\n".encode("utf-8"))
        self.assertEqual(response.json()["preview"], [["Éva", "東京"]])

    def test_utf8_bom_is_removed_from_header(self):
        response = self.upload("Name,City\r\nÉva,Pune\r\n".encode("utf-8-sig"))
        self.assertEqual(response.json()["columns"], ["Name", "City"])

    def test_empty_file(self):
        self.assert_upload_error(b"", "file is empty")

    def test_unsupported_extension(self):
        self.assert_upload_error(b"Name\nAda\n", "Unsupported file format", 415, name="sample.txt")

    def test_missing_header(self):
        self.assert_upload_error(b"\nAda,IT\n", "Missing header row")

    def test_header_without_data_is_valid(self):
        response = self.upload(b"Name,Department\n")
        self.assertEqual(response.json()["total_rows"], 0)
        self.assertEqual(response.json()["preview"], [])

    def test_empty_column_name(self):
        self.assert_upload_error(b"Name, \nAda,IT\n", "empty column name")

    def test_duplicate_column_names(self):
        self.assert_upload_error(b"Name,Name\nAda,IT\n", "duplicate column names")

    def test_duplicate_column_names_ignore_case_and_surrounding_spaces(self):
        self.assert_upload_error(b"Name, nAmE \nAda,IT\n", "duplicate column names")

    def test_inconsistent_rows(self):
        for row in (b"Ada\n", b"Ada,IT,Extra\n", b"\n"):
            with self.subTest(row=row):
                self.assert_upload_error(b"Name,Department\n" + row, "unexpected number of columns")

    def test_malformed_quoted_csv(self):
        self.assert_upload_error(b'Name,Department\n"Ada,IT\n', "Invalid CSV structure")

    def test_bare_quote_in_unquoted_field_is_rejected(self):
        self.assert_upload_error(b'Name,Note\nAda,bare"quote\n', "Invalid CSV structure")

    def test_quoted_commas_do_not_count_as_columns(self):
        note = "a," * 120
        response = self.upload(f'Name,Note\nAda,"{note}"\n'.encode("utf-8"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["preview"], [["Ada", note]])

    def test_escaped_double_quote_is_preserved(self):
        response = self.upload(b'Name,Note\nAda,"She said ""hello"""\n')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["preview"], [["Ada", 'She said "hello"']])

    def test_multiline_quoted_field_can_span_the_structure_scan_chunks(self):
        prefix = 'Name,Note\r\nAda,"'
        first_line = "x" * (8191 - len(prefix))
        response = self.upload(f'{prefix}{first_line}""\r\nsecond line"\r\n'.encode("utf-8"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["preview"], [["Ada", first_line + '"\r\nsecond line']])

    def test_column_limit(self):
        names = [f"col{i}".encode() for i in range(101)]
        self.assertEqual(self.upload(b",".join(names[:100])).status_code, 200)
        self.assert_upload_error(b",".join(names), "more than 100 columns")

    def test_extremely_wide_data_record_is_rejected_before_csv_reader(self):
        content = b"Name,Note\n" + b"," * (256 * 1024)
        with patch("backend.app.csv_preview.csv.reader", side_effect=AssertionError("CSV reader was reached")):
            self.assert_upload_error(content, "more than 100 columns")

    def test_row_limit(self):
        content = b"Name\n" + b"Ada\n" * 50_000
        self.assertEqual(self.upload(content).json()["total_rows"], 50_000)
        self.assert_upload_error(content + b"Tess\n", "more than 50,000 data rows")

    def test_file_exceeding_file_limit_within_multipart_allowance(self):
        self.assert_upload_error(b"x" * (MAX_FILE_BYTES + 1), "5 MB limit", 413)

    def test_request_exceeding_multipart_allowance(self):
        self.assert_upload_error(b"x" * (MAX_FILE_BYTES + 20_000), "5 MB limit", 413)

    def test_unsupported_encoding(self):
        for content in ("Name\nJosé\n".encode("latin-1"), "Name\nAda\n".encode("utf-16")):
            with self.subTest(content=content):
                self.assert_upload_error(content, "Unsupported encoding")

    def test_special_characters_and_quoted_multiline_fields(self):
        content = 'Name,Note\r\n"Ada, Jr.","Line 1\r\nLine 2 says ""hello"" 🐱"\r\n'
        response = self.upload(content.encode("utf-8"))
        self.assertEqual(response.json()["preview"], [["Ada, Jr.", 'Line 1\r\nLine 2 says "hello" 🐱']])

    def test_empty_cells_are_preserved(self):
        response = self.upload(b"Name,Note\nAda,\n, \n")
        self.assertEqual(response.json()["preview"], [["Ada", ""], ["", " "]])
        self.assertEqual(response.json()["non_empty_counts"], [1, 0])

    def test_preview_is_limited_to_ten_data_rows(self):
        response = self.upload(b"Name\n" + b"\n".join(f"Person {n}".encode() for n in range(15)))
        self.assertEqual(response.json()["total_rows"], 15)
        self.assertEqual(response.json()["preview"], [[f"Person {n}"] for n in range(10)])

    def test_sql_looking_values_leave_the_seeded_database_unchanged(self):
        initialize_database(self.database)
        before = self.database.read_bytes()
        response = self.upload(b"Note\nDROP TABLE orders;\n")
        self.assertEqual(response.json()["preview"], [["DROP TABLE orders;"]])
        self.assertEqual(self.database.read_bytes(), before)
        self.assertEqual(self.client.get("/api/dashboard/stats").json()["total_orders"], 90)

    def test_filename_is_display_text_and_does_not_create_a_file(self):
        response = self.upload(b"Name\nAda\n", name="../../private.csv")
        self.assertEqual(response.json()["filename"], "private.csv")
        self.assertEqual(list(self.database.parent.iterdir()), [])

    def test_only_one_multipart_file_is_accepted(self):
        invalid = self.client.post(CSV_UPLOAD_PATH, json={})
        self.assertEqual(invalid.status_code, 415)
        for files in (
            {"unexpected": ("sample.csv", b"Name\nAda\n")},
            [("file", ("first.csv", b"Name\nAda\n")), ("file", ("second.csv", b"Name\nLeo\n"))],
        ):
            with self.subTest(files=files):
                self.assertEqual(self.client.post(CSV_UPLOAD_PATH, files=files).status_code, 400)

    def test_truncated_multipart_is_rejected(self):
        body = b'--sample\r\nContent-Disposition: form-data; name="file"; filename="sample.csv"\r\n\r\nName\nAda\n'
        response = self.client.post(
            CSV_UPLOAD_PATH, headers={"Content-Type": "multipart/form-data; boundary=sample"}, content=body,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("incomplete or invalid", response.json()["detail"])

    def test_chunked_request_is_stopped_at_the_byte_limit(self):
        async def run():
            parts = iter((
                b'--sample\r\nContent-Disposition: form-data; name="file"; filename="sample.csv"\r\n\r\n',
                b"x" * MAX_FILE_BYTES,
                b"x" * 20_000,
            ))

            async def receive():
                return {"type": "http.request", "body": next(parts), "more_body": True}

            request = Request(
                {"type": "http", "headers": [(b"content-type", b"multipart/form-data; boundary=sample")]},
                receive,
            )
            with self.assertRaises(HTTPException) as error:
                await validate_csv(request, Response())
            self.assertEqual(error.exception.status_code, 413)

        asyncio.run(run())

    def test_public_upload_quota_is_separate_and_local_uploads_are_unaffected(self):
        with (
            patch("backend.app.query_limits.UPLOADS_PER_MINUTE", 1),
            TestClient(create_app(self.database, public_demo=True)) as public,
        ):
            file = {"file": ("sample.csv", b"Name\nAda\n")}
            self.assertEqual(public.post(CSV_UPLOAD_PATH, files=file).status_code, 200)
            response = public.post(CSV_UPLOAD_PATH + "/", files=file)
            self.assertEqual(response.status_code, 429)
            self.assertGreater(int(response.headers["retry-after"]), 0)
            self.assertEqual(public.post("/api/query", json={"question": ""}).status_code, 422)
            self.assertEqual(public.get("/api/health").status_code, 200)
            for _ in range(2):
                self.assertEqual(self.client.post(CSV_UPLOAD_PATH, files=file).status_code, 200)
