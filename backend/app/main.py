"""FastAPI entry point for QueryPilot."""

import sqlite3
from os import getenv
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from backend.database.connection import DATABASE_PATH

from .config import APP_TITLE, FRONTEND_ORIGINS, QUERY_ENGINE_HEADER, get_ollama_settings
from .ollama_service import OllamaService
from .query_limits import PublicQueryLimits
from .query_routes import router as query_router
from .routes import router
from .upload_routes import router as upload_router


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def create_app(
    db_path: Path = DATABASE_PATH,
    *,
    ollama: OllamaService | None = None,
    frontend_dist: Path = FRONTEND_DIST,
    public_demo: bool = False,
) -> FastAPI:
    """Create the API and serve the frontend build when it is available."""
    app = FastAPI(title=APP_TITLE)
    app.state.database_path = db_path
    app.state.ollama = ollama
    if public_demo:
        app.add_middleware(PublicQueryLimits)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=FRONTEND_ORIGINS,
        allow_methods=["GET", "POST"],
        expose_headers=[QUERY_ENGINE_HEADER],
    )

    @app.exception_handler(sqlite3.Error)
    async def database_error(_request: Request, _error: sqlite3.Error) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content={"detail": "The sample database is unavailable."},
        )

    app.include_router(router)
    app.include_router(query_router)
    app.include_router(upload_router)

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
