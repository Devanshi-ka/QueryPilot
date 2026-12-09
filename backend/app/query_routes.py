"""API endpoint for asking supported questions about the sample data."""

import sqlite3
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.database.sql_execution import SQLExecutionError, SQLValue, execute_select
from backend.database.sql_validation import SQLValidationError

from .config import QUERY_ENGINE_HEADER
from .ollama_service import OllamaResponseError, OllamaUnavailableError
from .question_to_sql import EXAMPLE_QUESTIONS, generate_sql


router = APIRouter(prefix="/api")


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)

    @field_validator("question")
    @classmethod
    def require_nonblank_question(cls, question: str) -> str:
        if not question.strip():
            raise ValueError("Enter a question about the sample data.")
        return question


class QueryResponse(BaseModel):
    question: str
    status: Literal["success", "error"]
    sql: str | None = None
    columns: list[str] = Field(default_factory=list)
    rows: list[tuple[SQLValue, ...]] = Field(default_factory=list)
    row_count: int = 0
    truncated: bool = False
    error: str | None = None


@router.post(
    "/query",
    responses={
        400: {"model": QueryResponse, "description": "Unsupported question"},
        500: {"model": QueryResponse, "description": "Generated SQL rejected"},
        502: {"model": QueryResponse, "description": "Ollama produced an unusable response"},
        503: {"model": QueryResponse, "description": "Ollama or SQLite unavailable"},
    },
)
def ask_question(
    body: QuestionRequest,
    request: Request,
    response: Response,
    engine: Literal["mock"] | None = None,
) -> QueryResponse:
    """Run a question using the configured engine or the fixed report templates."""
    question = body.question

    def fail(status: int, message: str) -> QueryResponse:
        response.status_code = status
        return QueryResponse(question=question, status="error", error=message)

    ollama = request.app.state.ollama
    source = "mock"
    if ollama is None or engine == "mock":
        sql = generate_sql(question)
    else:
        source = "ollama"
        try:
            sql = ollama.generate(question)
        except OllamaUnavailableError:
            source = "mock-fallback"
            sql = generate_sql(question)
            if sql is None:
                return fail(
                    503, "Ollama or its local model is unavailable. Start Ollama or try an example question."
                )
        except OllamaResponseError:
            return fail(502, "Ollama did not return a usable SQL response. Try rephrasing your question.")

    if sql is None:
        return fail(400, f"This question is currently unsupported. Try: {' '.join(EXAMPLE_QUESTIONS)}")

    try:
        result = execute_select(request.app.state.database_path, sql)
    except SQLValidationError:
        if source == "ollama":
            return fail(502, "Ollama's SQL was rejected by validation. Try rephrasing your question.")
        return fail(500, "The generated query was rejected.")
    except SQLExecutionError as error:
        sqlite_code = getattr(error.__cause__, "sqlite_errorcode", None)
        if source == "ollama" and sqlite_code == sqlite3.SQLITE_ERROR:
            return fail(502, "Ollama's SQL could not run on the sample data. Try rephrasing your question.")
        return fail(503, "The database could not complete the query.")

    response.headers[QUERY_ENGINE_HEADER] = source
    return QueryResponse(
        question=question,
        status="success",
        sql=result.sql,
        columns=result.columns,
        rows=result.rows,
        row_count=len(result.rows),
        truncated=result.truncated,
    )
