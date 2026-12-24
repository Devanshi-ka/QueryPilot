"""FastAPI entry point for QueryPilot."""

import sqlite3
from asyncio import CancelledError, create_task, sleep
from contextlib import asynccontextmanager, suppress
from os import getenv
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.database.connection import DATABASE_PATH

from .config import APP_TITLE, FRONTEND_ORIGINS, QUERY_ENGINE_HEADER, get_ollama_settings
from .dataset_registry import DatasetError, DatasetRegistry
from .dataset_routes import CACHE_HEADERS, router as dataset_router
from .dataset_sessions import DatasetSessions
from .ollama_service import OllamaService
from .query_exports import ExportRegistry
from .query_limits import PublicQueryLimits
from .query_routes import ask_question, download_query, router as query_router
from .routes import router
from .upload_routes import router as upload_router


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
PUBLIC_DATASET_ORIGIN = "https://querypilot-ow0y.onrender.com"


@asynccontextmanager
async def dataset_lifespan(app: FastAPI):
    registry = app.state.dataset_registry

    async def expire_datasets():
        while True:
            await sleep(60)
            registry.cleanup()
            app.state.query_exports.cleanup()

    cleanup = create_task(expire_datasets())
    try:
        yield
    finally:
        cleanup.cancel()
        with suppress(CancelledError):
            await cleanup
        registry.close()


def create_app(
    db_path: Path = DATABASE_PATH,
    *,
    ollama: OllamaService | None = None,
    frontend_dist: Path = FRONTEND_DIST,
    public_demo: bool = False,
    dataset_temp_parent: Path | None = None,
) -> FastAPI:
    """Create the API and serve the frontend build when it is available."""
    app = FastAPI(title=APP_TITLE, lifespan=dataset_lifespan)
    app.state.database_path = db_path
    app.state.ollama = ollama
    app.state.dataset_registry = DatasetRegistry(dataset_temp_parent)
    app.state.query_exports = ExportRegistry()
    local_origins = (*FRONTEND_ORIGINS, "http://localhost:8000", "http://127.0.0.1:8000")
    app.state.dataset_sessions = DatasetSessions(
        (PUBLIC_DATASET_ORIGIN,) if public_demo else local_origins, secure=public_demo,
    )
    if public_demo:
        app.add_middleware(PublicQueryLimits)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=FRONTEND_ORIGINS,
        allow_methods=["GET", "POST", "DELETE"],
        allow_credentials=True,
        expose_headers=[QUERY_ENGINE_HEADER],
    )

    @app.exception_handler(sqlite3.Error)
    async def database_error(_request: Request, _error: sqlite3.Error) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "The sample database is unavailable."},
        )

    @app.exception_handler(DatasetError)
    async def dataset_error(_request: Request, error: DatasetError) -> JSONResponse:
        return JSONResponse(
            {"detail": str(error)}, status_code=error.status_code, headers=CACHE_HEADERS,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
        if request.scope.get("endpoint") in (ask_question, download_query):
            # Echoing the raw input can expose question text and fail to serialize invalid Unicode or numbers.
            known_fields = {"body", "query", "question", "dataset_id", "engine", "clarification_index", "export_id"}
            details = [
                {
                    "type": issue["type"],
                    "msg": issue["msg"],
                    "loc": [part for part in issue["loc"] if isinstance(part, int) or part in known_fields],
                }
                for issue in error.errors()
            ]
            return JSONResponse(
                {"detail": details},
                status_code=422, headers=CACHE_HEADERS,
            )
        return await request_validation_exception_handler(request, error)

    app.include_router(router)
    app.include_router(query_router)
    app.include_router(upload_router)
    app.include_router(dataset_router)

    frontend_index = frontend_dist / "index.html"
    frontend_assets = frontend_dist / "assets"
    frontend_ready = frontend_index.is_file() and frontend_assets.is_dir()
    if frontend_ready:
        app.mount("/assets", StaticFiles(directory=frontend_assets), name="frontend-assets")

    # Navigation uses URL fragments, so every dashboard view starts at "/".
    @app.get("/", include_in_schema=False)
    def dashboard() -> FileResponse:
        if not frontend_ready or not frontend_index.is_file():
            raise HTTPException(
                status_code=503,
                detail="The dashboard build is missing. Run npm.cmd run build in frontend, then restart FastAPI.",
            )
        return FileResponse(frontend_index, headers={"Cache-Control": "no-cache"})

    return app


ollama_settings = get_ollama_settings()
public_demo = getenv("QUERY_PILOT_PUBLIC_DEMO") == "1"
if public_demo and ollama_settings is not None:
    raise ValueError("The public demo requires QUERY_PILOT_AI=mock.")
app = create_app(
    ollama=OllamaService(ollama_settings) if ollama_settings else None,
    public_demo=public_demo,
)
