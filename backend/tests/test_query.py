import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.question_to_sql import SQL_TEMPLATES, generate_sql
from backend.database.seed import initialize_database
from backend.database.sql_execution import MAX_RESULT_ROWS, execute_select
from backend.database.sql_validation import SQLValidationError, validate_select


class QuestionMatcherTests(unittest.TestCase):
    def test_all_supported_wordings_match_fixed_templates(self):
        for patterns, expected_sql in SQL_TEMPLATES.items():
            for pattern in patterns:
                with self.subTest(pattern=pattern):
                    self.assertEqual(generate_sql(pattern), expected_sql)

    def test_case_spacing_punctuation_and_polite_wording(self):
        self.assertEqual(
            generate_sql("  Could YOU please SHOW me   ALL Customers?!  "),
            generate_sql("Show all customers."),
        )
        self.assertEqual(
            generate_sql("top FIVE products by revenue"),
            generate_sql("Show the top 5 products by revenue."),
        )
        self.assertEqual(
            generate_sql("What are the total sales?"), generate_sql("Calculate total sales.")
        )

    def test_unsupported_and_raw_sql_do_not_match(self):
        self.assertIsNone(generate_sql("Which city had the most sales?"))
        self.assertIsNone(generate_sql("SELECT name FROM customers"))


class SQLValidationTests(unittest.TestCase):
    def test_single_select_and_select_based_cte_are_valid(self):
        for sql in (
            "select name from customers;",
            "SELECT COUNT(DISTINCT city) FROM customers",
            "WITH names AS (SELECT name FROM customers) SELECT name FROM names",
            "SELECT name FROM customers WHERE customer_id IN (SELECT customer_id FROM orders)",
        ):
            with self.subTest(sql=sql):
                self.assertTrue(validate_select(sql))

    def test_modifying_and_administrative_statements_are_rejected(self):
        invalid_statements = (
            "INSERT INTO products (product_id) VALUES (1000)",
            "UPDATE products SET stock_quantity = 0",
            "DELETE FROM customers",
            "DROP TABLE products",
            "ALTER TABLE products ADD COLUMN notes TEXT",
            "CREATE TABLE other (id INTEGER)",
            "PRAGMA table_info(customers)",
            "ATTACH DATABASE ':memory:' AS other",
            "BEGIN",
            "WITH names AS (SELECT name FROM customers) DELETE FROM orders",
        )
        for sql in invalid_statements:
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_select(sql)

    def test_multiple_statements_and_invalid_sql_are_rejected(self):
        for sql in (
            "SELECT name FROM customers; SELECT product_name FROM products",
            "SELECT name FROM customers; DELETE FROM customers",
            "SELECT name FROM",
            "SELECT FROM customers",
            "",
        ):
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_select(sql)

    def test_unapproved_tables_and_sql_features_are_rejected(self):
        for sql in (
            "SELECT name FROM sqlite_schema",
            "WITH names AS (SELECT name FROM sqlite_schema) SELECT name FROM names",
            "SELECT custom_function(name) FROM customers",
            "WITH RECURSIVE names AS (SELECT name FROM customers) SELECT name FROM names",
        ):
            with self.subTest(sql=sql), self.assertRaises(SQLValidationError):
                validate_select(sql)


class QueryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        initialize_database(self.db_path)
        self.client = self.enterContext(TestClient(create_app(self.db_path)))

    def test_every_example_question_returns_expected_results(self):
        examples = (
            ("Show all customers.", 24, [1, "Aarav Sharma", "aarav.sharma@example.com", "Delhi", "2024-01-27"]),
            ("Show all products.", 18, [1, "Wireless Mouse", "Electronics", 799, 42]),
            ("Show all orders.", 90, [1, 4, 1, 3, "2025-01-21", 2397]),
            ("Calculate total sales.", 1, [240147]),
            ("Show the top 5 products by revenue.", 5, [3, "Bluetooth Speaker", 44982]),
            ("Show monthly sales.", 6, ["2025-01", 28222]),
            ("Find customers with the most orders.", 5, [3, "Vivaan Rao", 7]),
            ("Show revenue by product category.", 4, ["Electronics", 87941]),
        )
        for question, count, first_row in examples:
            with self.subTest(question=question):
                response = self.client.post("/api/query", json={"question": question})
                self.assertEqual(response.status_code, 200)
                result = response.json()
                self.assertEqual(result["question"], question)
                self.assertEqual(result["status"], "success")
                self.assertIsNone(result["error"])
                self.assertEqual(result["sql"], validate_select(generate_sql(question)))
                self.assertEqual(result["row_count"], count)
                self.assertEqual(len(result["rows"]), count)
                self.assertEqual(result["rows"][0], first_row)
                self.assertEqual(len(result["columns"]), len(first_row))
                self.assertFalse(result["truncated"])

    def test_api_preserves_original_question_and_returns_column_names(self):
        question = "  Please SHOW me total sales?!  "
        response = self.client.post("/api/query", json={"question": question})
        self.assertEqual(response.status_code, 200)
        export_id = response.json()["export_id"]
        self.assertRegex(export_id, r"^[0-9a-f]{32}$")
        self.assertEqual(
            response.json(),
            {
                "question": question,
                "status": "success",
                "sql": "SELECT COALESCE(SUM(total_amount), 0) AS total_sales FROM orders",
                "columns": ["total_sales"],
                "rows": [[240147]],
                "row_count": 1,
                "truncated": False,
                "error": None,
                "export_id": export_id,
            },
        )

    def test_unsupported_questions_and_raw_sql_receive_friendly_error(self):
        for question in ("What was the bestselling product in Delhi?", "SELECT name FROM customers"):
            with self.subTest(question=question):
                response = self.client.post("/api/query", json={"question": question})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json()["status"], "error")
                self.assertIn("currently unsupported", response.json()["error"])
                self.assertIn("Show monthly sales.", response.json()["error"])
                self.assertIsNone(response.json()["sql"])

    def test_invalid_request_bodies(self):
        for body in (
            {},
            {"question": "  "},
            {"question": 100},
            {"question": "a" * 501},
            {"question": "Show all customers.", "sql": "SELECT name FROM customers"},
        ):
            with self.subTest(body=body):
                self.assertEqual(self.client.post("/api/query", json=body).status_code, 422)

    def test_cte_execution_binds_parameters_and_preserves_empty_result_columns(self):
        sql = (
            "WITH names AS (SELECT customer_id, name FROM customers) "
            "SELECT name FROM names WHERE customer_id = ?"
        )
        match = execute_select(self.db_path, sql, (1,))
        self.assertEqual(match.rows, [("Aarav Sharma",)])

        no_match = execute_select(self.db_path, sql, (0,))
        self.assertEqual(no_match.columns, ["name"])
        self.assertEqual(no_match.rows, [])
        self.assertFalse(no_match.truncated)

    def test_api_returns_success_with_columns_when_no_rows_match(self):
        sql = "SELECT name FROM customers WHERE customer_id = 0"
        with patch("backend.app.query_routes.generate_sql", return_value=sql):
            response = self.client.post("/api/query", json={"question": "Show all customers."})

        self.assertEqual(response.status_code, 200)
        result = response.json()
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["columns"], ["name"])
        self.assertEqual(result["rows"], [])
        self.assertEqual(result["row_count"], 0)

    def test_result_limit_is_applied(self):
        sql = (
            "SELECT c.customer_id, p.product_id FROM customers AS c "
            "CROSS JOIN products AS p ORDER BY c.customer_id, p.product_id"
        )
        result = execute_select(self.db_path, sql)
        self.assertEqual(len(result.rows), MAX_RESULT_ROWS)
        self.assertTrue(result.truncated)

    def test_rejected_generated_sql_never_opens_or_changes_database(self):
        original_contents = self.db_path.read_bytes()
        with (
            patch("backend.app.query_routes.generate_sql", return_value="DELETE FROM orders"),
            patch("backend.database.sql_execution.connect_db") as connect,
        ):
            response = self.client.post("/api/query", json={"question": "Show all orders."})

        connect.assert_not_called()
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json()["error"], "The generated query was rejected.")
        self.assertIsNone(response.json()["sql"])
        self.assertEqual(self.db_path.read_bytes(), original_contents)

    def test_database_error_does_not_expose_internals(self):
        missing_path = self.db_path.with_name("missing.db")
        with TestClient(create_app(missing_path)) as client:
            response = client.post("/api/query", json={"question": "Show all orders."})
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "The database could not complete the query.")
        self.assertIsNone(response.json()["sql"])
        self.assertFalse(missing_path.exists())

    def test_sql_execution_error_does_not_expose_sqlite_details(self):
        sql = "SELECT missing_column FROM customers"
        with patch("backend.app.query_routes.generate_sql", return_value=sql):
            response = self.client.post("/api/query", json={"question": "Show all customers."})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"], "The database could not complete the query.")
        self.assertIsNone(response.json()["sql"])

    def test_local_browser_can_post_a_question(self):
        origin = "http://localhost:5173"
        response = self.client.options(
            "/api/query",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], origin)


if __name__ == "__main__":
    unittest.main()
