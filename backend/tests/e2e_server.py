"""Start FastAPI with disposable test data for the Playwright suite."""

from contextlib import nullcontext
from os import environ
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import uvicorn

from backend.app.main import create_app
from backend.app.ollama_service import OllamaService
from backend.database.seed import initialize_database
from backend.tests.ollama_fixture import local_ollama


def main():
    origin = environ["QUERY_PILOT_TEST_ORIGIN"]
    port = int(environ["QUERY_PILOT_TEST_API_PORT"])
    model = nullcontext(None) if environ.get("QUERY_PILOT_TEST_ENGINE") == "mock" else local_ollama()
    with TemporaryDirectory() as directory, model as settings:
        database = Path(directory) / "test.db"
        initialize_database(database)
        with (
            patch("backend.app.main.FRONTEND_ORIGINS", (origin,)),
            patch("backend.app.main.PUBLIC_DATASET_ORIGIN", origin),
        ):
            app = create_app(
                database,
                ollama=OllamaService(settings) if settings else None,
                public_demo=environ.get("QUERY_PILOT_TEST_PUBLIC_DEMO") == "1",
            )
        uvicorn.run(app, host="127.0.0.1", port=port)


if __name__ == "__main__":
    main()
