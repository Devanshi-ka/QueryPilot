"""Ask questions about the sample database or a session-owned CSV."""

import sqlite3
from functools import partial
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.database.sql_execution import MAX_CSV_RESULT_BYTES, SQLExecutionError, SQLValue, execute_select
from backend.database.sql_validation import SQLValidationError

from .config import QUERY_ENGINE_HEADER
from .dataset_import import DatasetColumn, UPLOADED_TABLES
from .dataset_routes import prevent_caching
from .ollama_service import OllamaResponseError, OllamaSchemaTooLargeError, OllamaUnavailableError
from .question_to_sql import CSV_EXAMPLE_QUESTIONS, EXAMPLE_QUESTIONS, generate_csv_sql, generate_sql


router = APIRouter(prefix="/api")


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)
    dataset_id: str | None = None

    @field_validator("question")
    @classmethod
    def require_nonblank_question(cls, question: str) -> str:
        if not question.strip():
            raise ValueError("Enter a question about the selected data.")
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
        404: {"description": "Dataset not found in the current visitor session"},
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
    """Keep one lease for the full uploaded-dataset query, including model generation."""
    if body.dataset_id is None:
        return _answer_question(body.question, request.app.state.database_path, request, response, engine)

    prevent_caching(response)
    owner = request.app.state.dataset_sessions.owner(request)
    with request.app.state.dataset_registry.lease(owner, body.dataset_id) as entry:
        assert entry.metadata is not None
        return _answer_question(body.question, entry.path, request, response, engine, entry.metadata.columns)


def _answer_question(
    question: str, db_path: Path, request: Request, response: Response, engine: str | None,
    columns: tuple[DatasetColumn, ...] | None = None,
) -> QueryResponse:
    def fail(status: int, message: str) -> QueryResponse:
        response.status_code = status
        return QueryResponse(question=question, status="error", error=message)

    ollama = request.app.state.ollama
    examples = " ".join(EXAMPLE_QUESTIONS if columns is None else CSV_EXAMPLE_QUESTIONS)
    match_question = generate_sql if columns is None else partial(generate_csv_sql, columns=columns)
    unsupported = f"This question is currently unsupported. Try: {examples}"
    source = "mock"
    if ollama is None or engine == "mock":
        sql = match_question(question)
    else:
        source = "ollama"
        try:
            sql = ollama.generate(question) if columns is None else ollama.generate(question, columns=columns)
        except (OllamaUnavailableError, OllamaSchemaTooLargeError) as error:
            source = "mock-fallback"
            sql = match_question(question)
            if sql is None:
                if isinstance(error, OllamaSchemaTooLargeError):
                    return fail(503, f"The CSV column labels are too large for Ollama. Try a template: {examples}")
                if columns is not None:
                    return fail(503, f"Ollama is unavailable. Try a CSV template: {examples}")
                return fail(
                    503, "Ollama or its local model is unavailable. Start Ollama or try an example question."
                )
        except OllamaResponseError:
            return fail(502, "Ollama did not return a usable SQL response. Try rephrasing your question.")

    if sql is None:
        return fail(400, unsupported)

    try:
        if columns is None:
            result = execute_select(db_path, sql)
        else:
            result = execute_select(db_path, sql, allowed_tables=UPLOADED_TABLES, max_result_bytes=MAX_CSV_RESULT_BYTES)
    except SQLValidationError:
        if source == "ollama":
            return fail(502, "Ollama's SQL was rejected by validation. Try rephrasing your question.")
        return fail(500, "The generated query was rejected.")
    except SQLExecutionError as error:
        sqlite_code = getattr(error.__cause__, "sqlite_errorcode", None)
        if source == "ollama" and sqlite_code == sqlite3.SQLITE_ERROR:
            data = "the sample data" if columns is None else "the selected CSV"
            return fail(502, f"Ollama's SQL could not run on {data}. Try rephrasing your question.")
        return fail(503, "The database could not complete the query.")

    labels = {} if columns is None else {column.sql_name: column.label for column in columns}
    names = [labels.get(name.casefold(), name) for name in result.columns]
    if columns is not None:
        label_sizes = {name: len(name.encode("utf-8")) for name in set(names)}
        if sum(label_sizes[name] for name in names) > MAX_CSV_RESULT_BYTES:
            return fail(400, "The result has too much column label text. Try asking for fewer columns.")
    response.headers[QUERY_ENGINE_HEADER] = source
    return QueryResponse(
        question=question,
        status="success",
        sql=result.sql,
        columns=names,
        rows=result.rows,
        row_count=len(result.rows),
        truncated=result.truncated,
    )
