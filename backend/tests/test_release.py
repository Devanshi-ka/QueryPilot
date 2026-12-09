import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient

from backend.app.main import FRONTEND_DIST, create_app
from backend.database.seed import initialize_database


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        self.database = temp / "test.db"
        initialize_database(self.database)
        self.build = temp / "dist"
        assets = self.build / "assets"
        assets.mkdir(parents=True)
        (self.build / "index.html").write_text(
            '<title>QueryPilot</title><link rel="stylesheet" href="/assets/demo.css">'
            '<script type="module" src="/assets/demo.js"></script>',
            encoding="utf-8",
        )
        (assets / "demo.js").write_text("export const dashboard = true;", encoding="utf-8")
        (assets / "demo.css").write_text("body { color: black; }", encoding="utf-8")
        self.client = self.enterContext(TestClient(create_app(self.database, frontend_dist=self.build)))

    def test_default_build_path_is_frontend_dist(self):
        project_root = Path(__file__).resolve().parents[2]
        self.assertEqual(FRONTEND_DIST, project_root / "frontend" / "dist")

    def test_root_serves_dashboard_html(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/html", response.headers["content-type"])
        self.assertIn("<title>QueryPilot</title>", response.text)
        self.assertEqual(response.headers["cache-control"], "no-cache")

    def test_serves_javascript_and_css(self):
        for name, mime, content in (
            ("demo.js", "javascript", "export const dashboard = true;"),
            ("demo.css", "text/css", "body { color: black; }"),
        ):
            with self.subTest(name=name):
                response = self.client.get(f"/assets/{name}")
                self.assertEqual(response.status_code, 200)
                self.assertIn(mime, response.headers["content-type"])
                self.assertEqual(response.text, content)

    def test_existing_api_routes_work_with_frontend_mounted(self):
        for route in ("health", "customers", "products", "orders", "dashboard/stats", "database/info"):
            with self.subTest(route=route):
                response = self.client.get(f"/api/{route}")
                self.assertEqual(response.status_code, 200)
                self.assertIn("application/json", response.headers["content-type"])

        query = self.client.post("/api/query", json={"question": "Calculate total sales."})
        self.assertEqual(query.status_code, 200)
        self.assertEqual(query.json()["rows"], [[240147]])

    def test_swagger_and_openapi_are_preserved(self):
        docs = self.client.get("/docs")
        self.assertEqual(docs.status_code, 200)
        self.assertIn("Swagger UI", docs.text)
        schema = self.client.get("/openapi.json")
        self.assertEqual(schema.status_code, 200)
        self.assertIn("post", schema.json()["paths"]["/api/query"])

    def test_unknown_api_paths_and_assets_return_json_404(self):
        for method, path in (
            ("GET", "/api/unknown"),
            ("POST", "/api/unknown"),
            ("GET", "/assets/missing.css"),
        ):
            with self.subTest(method=method, path=path):
                response = self.client.request(method, path)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json(), {"detail": "Not Found"})

    def test_missing_or_incomplete_build_keeps_api_available(self):
        incomplete = self.build.with_name("incomplete")
        incomplete.mkdir()
        (incomplete / "index.html").write_text("<title>QueryPilot</title>", encoding="utf-8")
        for path in (self.build.with_name("missing"), incomplete):
            with self.subTest(path=path.name), TestClient(create_app(self.database, frontend_dist=path)) as client:
                dashboard = client.get("/")
                self.assertEqual(dashboard.status_code, 503)
                self.assertIn("npm.cmd run build", dashboard.json()["detail"])
                self.assertEqual(client.get("/api/health").json(), {"status": "ok"})
                self.assertEqual(client.get("/docs").status_code, 200)
