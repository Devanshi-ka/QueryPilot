import asyncio
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.query_limits import MAX_QUERY_BODY_BYTES, PublicQueryLimits
from backend.database.seed import initialize_database


class DeploymentTests(unittest.TestCase):
    def test_blueprint_provisions_one_free_mock_service(self):
        root = Path(__file__).resolve().parents[2]
        # The Blueprint uses YAML 1.2's JSON syntax, so no extra parser is needed.
        blueprint = json.loads((root / "render.yaml").read_text(encoding="utf-8"))
        self.assertEqual(set(blueprint), {"services"})
        service, = blueprint["services"]
        self.assertNotIn("disk", service)
        for key, expected in {
            "type": "web",
            "name": "querypilot",
            "runtime": "python",
            "plan": "free",
            "branch": "phase-12-active-dataset",
            "autoDeployTrigger": "off",
            "healthCheckPath": "/api/dashboard/stats",
        }.items():
            self.assertEqual(service[key], expected, key)
        self.assertEqual(
            service["envVars"],
            [
                {"key": "QUERY_PILOT_AI", "value": "mock"},
                {"key": "QUERY_PILOT_PUBLIC_DEMO", "value": "1"},
                {"key": "NODE_VERSION", "value": "24.15.0"},
            ],
        )
        self.assertEqual(
            service["buildCommand"].split(" && "),
            [
                "python -m pip install -r backend/requirements.txt",
                "npm --prefix frontend ci --include=dev",
                "npm --prefix frontend run build",
            ],
        )
        self.assertEqual(
            service["startCommand"].split(" && "),
            [
                "test -s frontend/dist/index.html",
                "test -d frontend/dist/assets",
                "python -m backend.database.seed",
                'exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" --workers 1',
            ],
        )
        self.assertEqual((root / ".python-version").read_text(encoding="utf-8").strip(), "3.12")

    def test_startup_seeding_is_repeatable_and_readiness_checks_the_database(self):
        with TemporaryDirectory() as directory:
            db_path = Path(directory) / "data" / "demo.db"
            app = create_app(db_path, public_demo=True)
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/dashboard/stats").status_code, 503)
                initialize_database(db_path)
                initialize_database(db_path)
                stats = client.get("/api/dashboard/stats")
                self.assertEqual(stats.status_code, 200)
                self.assertEqual(
                    stats.json(),
                    {"total_customers": 24, "total_products": 18, "total_orders": 90, "total_revenue": 240147},
                )


class PublicQueryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.db_path = Path(directory) / "test.db"
        initialize_database(self.db_path)
        self.client = self.enterContext(TestClient(create_app(self.db_path, public_demo=True)))

    def ask(self):
        return self.client.post("/api/query", json={"question": "Calculate total sales."})

    def test_public_body_limit_runs_before_json_parsing(self):
        body = b'{"question":"Calculate total sales."}'
        padded = body.ljust(MAX_QUERY_BODY_BYTES)
        self.assertEqual(
            self.client.post("/api/query", content=padded, headers={"Content-Type": "application/json"}).status_code,
            200,
        )
        response = self.client.post("/api/query", content=padded + b" ")
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json(), {"detail": "The query request is too large."})
        self.assertEqual(self.client.post("/api/query", json={"question": ""}).status_code, 422)

    def test_invalid_query_json_does_not_echo_private_input_or_raise(self):
        for content in (
            br'{"question":"private text \ud800"}',
            br'{"question": "Show all rows.", "dataset_id": "some private identifier", "\ud800": true}',
            b'{"question": "private text", "dataset_id": NaN}',
        ):
            with self.subTest(content=content):
                response = self.client.post(
                    "/api/query", content=content, headers={"Content-Type": "application/json"},
                )
                self.assertEqual(response.status_code, 422)
                self.assertTrue(response.json()["detail"])
                for issue in response.json()["detail"]:
                    self.assertEqual(set(issue), {"type", "msg", "loc"})
                self.assertNotIn("private", response.text)
                self.assertEqual(response.headers["cache-control"], "no-store")

    def test_chunks_over_combined_limit_are_rejected_without_a_content_length(self):
        async def run():
            async def should_not_run(*_args):
                self.fail("An oversized request reached FastAPI")

            messages = iter((
                {"type": "http.request", "body": b"x" * MAX_QUERY_BODY_BYTES, "more_body": True},
                {"type": "http.request", "body": b"x", "more_body": False},
            ))
            sent = []

            async def receive():
                return next(messages)

            async def send(message):
                sent.append(message)

            await PublicQueryLimits(should_not_run)(
                {"type": "http", "method": "POST", "path": "/api/query", "headers": []}, receive, send,
            )
            self.assertEqual(sent[0]["status"], 413)

        asyncio.run(run())

    def test_body_read_timeout_cancels_a_stalled_upload(self):
        async def run():
            chunks_read = 0
            sent = []

            async def receive():
                nonlocal chunks_read
                chunks_read += 1
                if chunks_read == 1:
                    return {"type": "http.request", "body": b"{", "more_body": True}
                await asyncio.Future()

            async def should_not_run(*_args):
                self.fail("A timed-out request reached FastAPI")

            async def send(message):
                sent.append(message)

            with patch("backend.app.query_limits.BODY_READ_SECONDS", 0):
                await PublicQueryLimits(should_not_run)(
                    {"type": "http", "method": "POST", "path": "/api/query"}, receive, send,
                )
            self.assertEqual(chunks_read, 2)
            self.assertEqual(sent[0]["status"], 408)
            self.assertEqual(json.loads(sent[1]["body"]), {"detail": "The query request body took too long to arrive."})

        asyncio.run(run())

    def test_chunked_bodies_are_replayed_once_and_disconnects_stop_processing(self):
        async def run():
            bodies = []

            async def app(_scope, receive, _send):
                bodies.append(await receive())

            async def send(_message):
                self.fail("Middleware sent an unexpected response")

            middleware = PublicQueryLimits(app)
            scope = {"type": "http", "method": "POST", "path": "/api/query"}
            with patch("backend.app.query_limits.timeout", wraps=asyncio.timeout) as deadline:
                for last_chunk in ({"type": "http.disconnect"}, {"type": "http.request", "body": b"}"}):
                    messages = iter((
                        {"type": "http.request", "body": b"{", "more_body": True},
                        last_chunk,
                    ))

                    async def receive():
                        return next(messages)

                    await middleware(scope, receive, send)
                self.assertEqual(deadline.call_count, 2)
            self.assertEqual(bodies, [{"type": "http.request", "body": b"{}", "more_body": False}])

        asyncio.run(run())

    def test_malformed_json_and_redirected_queries_use_the_same_quota(self):
        with patch("backend.app.query_limits.QUERIES_PER_MINUTE", 2):
            invalid = self.client.post(
                "/api/query", content=b"{", headers={"Content-Type": "application/json"},
            )
            self.assertEqual(invalid.status_code, 422)
            question = {"question": "Calculate total sales."}
            redirected = self.client.post("/api/query/", json=question)
            self.assertEqual([response.status_code for response in redirected.history], [307])
            self.assertEqual(redirected.status_code, 200)
            self.assertEqual(self.client.post("/api/query/", json=question).status_code, 429)
            self.assertEqual(self.ask().status_code, 429)

    def test_chart_quota_is_independent_of_interactive_queries(self):
        base = "/api/dashboard/charts"
        with (
            patch("backend.app.query_limits.QUERIES_PER_MINUTE", 1),
            patch("backend.app.query_limits.CHARTS_PER_MINUTE", 3),
        ):
            self.assertEqual(self.ask().status_code, 200)
            self.assertEqual(self.ask().status_code, 429)
            self.assertEqual(self.client.get("/api/health").status_code, 200)
            self.assertEqual(self.client.get("/api/dashboard/stats").status_code, 200)
            for chart, row_count in (("monthly-revenue", 6), ("revenue-by-category", 4), ("top-products", 5)):
                response = self.client.get(f"{base}/{chart}")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(len(response.json()["rows"]), row_count)
            self.assertEqual(self.client.get(f"{base}/monthly-revenue").status_code, 429)

    def test_rate_limit_resets_and_does_not_block_health(self):
        with (
            patch("backend.app.query_limits.QUERIES_PER_MINUTE", 2),
            patch("backend.app.query_limits.monotonic", return_value=100) as clock,
        ):
            for _ in range(2):
                self.assertEqual(self.ask().json()["rows"], [[240147]])
            response = self.ask()
            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["Retry-After"], "60")
            self.assertEqual(self.client.get("/api/dashboard/stats").status_code, 200)
            clock.return_value = 160
            self.assertEqual(self.ask().status_code, 200)

    def test_public_limits_are_opt_in(self):
        with TestClient(create_app(self.db_path)) as local:
            body = b'{"question":"Show monthly sales."}'.ljust(MAX_QUERY_BODY_BYTES + 1)
            self.assertEqual(
                local.post("/api/query", content=body, headers={"Content-Type": "application/json"}).status_code,
                200,
            )
