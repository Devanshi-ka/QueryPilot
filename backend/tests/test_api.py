import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.database.seed import initialize_database


class ApiTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        initialize_database(self.db_path)
        self.client = self.enterContext(TestClient(create_app(self.db_path)))

    def test_health(self):
        response = self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_customers(self):
        response = self.client.get("/api/customers")
        self.assertEqual(response.status_code, 200)
        page = response.json()
        self.assertEqual((page["limit"], page["offset"]), (20, 0))
        self.assertEqual(len(page["items"]), 20)
        self.assertEqual(
            page["items"][0],
            {
                "customer_id": 1,
                "name": "Aarav Sharma",
                "email": "aarav.sharma@example.com",
                "city": "Delhi",
                "registration_date": "2024-01-27",
            },
        )

    def test_products(self):
        response = self.client.get("/api/products")
        self.assertEqual(response.status_code, 200)
        items = response.json()["items"]
        self.assertEqual(len(items), 18)
        self.assertEqual(
            items[0],
            {
                "product_id": 1,
                "product_name": "Wireless Mouse",
                "category": "Electronics",
                "price": 799,
                "stock_quantity": 42,
            },
        )

    def test_orders(self):
        response = self.client.get("/api/orders", params={"limit": 100})
        self.assertEqual(response.status_code, 200)
        orders = response.json()["items"]
        self.assertEqual(len(orders), 90)
        self.assertEqual([order["order_id"] for order in orders], list(range(1, 91)))
        self.assertEqual(
            set(orders[0]),
            {"order_id", "customer_id", "product_id", "quantity", "order_date", "total_amount"},
        )
        self.assertEqual(sum(order["total_amount"] for order in orders), 240147)

    def test_dashboard_stats(self):
        response = self.client.get("/api/dashboard/stats")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"total_customers": 24, "total_products": 18, "total_orders": 90, "total_revenue": 240147},
        )

    def test_database_info(self):
        response = self.client.get("/api/database/info")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {"engine": "SQLite", "tables": ["customers", "orders", "products"]},
        )

    def test_offset_and_empty_page(self):
        for table, primary_key in (
            ("customers", "customer_id"),
            ("products", "product_id"),
            ("orders", "order_id"),
        ):
            with self.subTest(table=table):
                response = self.client.get(f"/api/{table}", params={"limit": 2, "offset": 1})
                self.assertEqual(response.status_code, 200)
                page = response.json()
                self.assertEqual((page["limit"], page["offset"]), (2, 1))
                self.assertEqual([row[primary_key] for row in page["items"]], [2, 3])

        response = self.client.get("/api/orders", params={"offset": 90})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["items"], [])

    def test_invalid_pagination(self):
        for params in (
            {"limit": 0},
            {"limit": 101},
            {"limit": "invalid"},
            {"offset": -1},
            {"offset": 2**63},
        ):
            with self.subTest(params=params):
                response = self.client.get("/api/customers", params=params)
                self.assertEqual(response.status_code, 422)

    def test_unsupported_routes_and_methods(self):
        self.assertEqual(self.client.post("/api/orders").status_code, 405)
        self.assertEqual(self.client.get("/api/query").status_code, 405)
        self.assertEqual(self.client.get("/api/unknown").status_code, 404)

    def test_missing_and_invalid_database_files(self):
        missing_path = self.db_path.with_name("missing.db")
        invalid_path = self.db_path.with_name("invalid.db")
        invalid_path.write_text("This is not a SQLite database.", encoding="utf-8")

        for path in (missing_path, invalid_path):
            with self.subTest(path=path.name), TestClient(create_app(path)) as client:
                self.assertEqual(client.get("/api/health").status_code, 200)
                for endpoint in ("/api/customers", "/api/database/info"):
                    response = client.get(endpoint)
                    self.assertEqual(response.status_code, 503)
                    self.assertEqual(response.json(), {"detail": "The sample database is unavailable."})

        self.assertFalse(missing_path.exists())

    def test_cors_for_local_frontend(self):
        origin = "http://localhost:5173"
        response = self.client.options(
            "/api/customers",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["access-control-allow-origin"], origin)

        response = self.client.get("/api/customers", headers={"Origin": "https://example.com"})
        self.assertNotIn("access-control-allow-origin", response.headers)

    def test_swagger_ui_and_api_schema(self):
        self.assertEqual(self.client.get("/docs").status_code, 200)
        response = self.client.get("/openapi.json")
        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        self.assertEqual(
            set(paths),
            {
                "/api/health",
                "/api/customers",
                "/api/products",
                "/api/orders",
                "/api/dashboard/stats",
                "/api/dashboard/charts/{chart}",
                "/api/database/info",
                "/api/query",
                "/api/query/export",
                "/api/uploads/csv/validate",
                "/api/datasets",
                "/api/datasets/{dataset_id}",
                "/api/datasets/{dataset_id}/summary",
            },
        )
        self.assertIn("text/csv", paths["/api/query/export"]["post"]["responses"]["200"]["content"])


if __name__ == "__main__":
    unittest.main()
