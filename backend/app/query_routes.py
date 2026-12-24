"""Ask questions about the sample database or a session-owned CSV."""

import sqlite3
from dataclasses import replace
from functools import partial
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.database.sql_execution import MAX_CSV_RESULT_BYTES, SQLExecutionError, SQLValue, execute_select
from backend.database.sql_validation import SAMPLE_TABLES, SQLValidationError

from .config import QUERY_ENGINE_HEADER
from .dataset_import import DatasetColumn, UPLOADED_TABLES
from .dataset_routes import CACHE_HEADERS, prevent_caching
from .filter_intent import FilterIntent, looks_like_filter, resolve_filter
from .ollama_service import OllamaResponseError, OllamaSchemaTooLargeError, OllamaUnavailableError
from .query_exports import CSVExportLimitError, CSVExportTimeoutError, export_csv
from .question_to_sql import (
    CSV_EXAMPLE_QUESTIONS,
    EXAMPLE_QUESTIONS,
    generate_csv_filter_sql,
    generate_csv_sql,
    generate_sql,
)


router = APIRouter(prefix="/api")


class QuestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=500)
    dataset_id: str | None = None
    clarification_index: int | None = Field(default=None, ge=0, strict=True)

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


class SuccessfulQueryResponse(QueryResponse):
    export_id: str


class ColumnClarification(BaseModel):
    reason: Literal["ambiguous_column"] = "ambiguous_column"
    columns: list[str]


class QueryClarificationResponse(QueryResponse):
    clarification: ColumnClarification


class AppliedFilter(BaseModel):
    column: str
    value: str
    intent: FilterIntent
    match_count: int


class FilteredQueryResponse(SuccessfulQueryResponse):
    applied_filter: AppliedFilter


@router.post(
    "/query",
    responses={
        400: {"model": QueryResponse, "description": "Unsupported question"},
        404: {"description": "Dataset not found in the current visitor session"},
        409: {"model": QueryClarificationResponse, "description": "Choose which CSV column to use"},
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
) -> QueryResponse | SuccessfulQueryResponse | QueryClarificationResponse | FilteredQueryResponse:
    """Keep one lease for the full uploaded-dataset query, including model generation."""
    owner = request.app.state.dataset_sessions.owner(request)
    if body.dataset_id is None:
        return _answer_question(
            body.question, request.app.state.database_path, request, response, engine,
            clarification_index=body.clarification_index, owner=owner,
        )

    prevent_caching(response)
    with request.app.state.dataset_registry.lease(owner, body.dataset_id) as entry:
        assert entry.metadata is not None
        return _answer_question(
            body.question, entry.path, request, response, engine, entry.metadata.columns, body.clarification_index,
            owner=owner, dataset_id=body.dataset_id,
        )


def _answer_question(
    question: str, db_path: Path, request: Request, response: Response, engine: str | None,
    columns: tuple[DatasetColumn, ...] | None = None,
    clarification_index: int | None = None,
    *, owner: str | None, dataset_id: str | None = None,
) -> QueryResponse | SuccessfulQueryResponse | QueryClarificationResponse | FilteredQueryResponse:
    def fail(status: int, message: str) -> QueryResponse:
        response.status_code = status
        return QueryResponse(question=question, status="error", error=message)

    ollama = request.app.state.ollama
    examples = " ".join(EXAMPLE_QUESTIONS if columns is None else CSV_EXAMPLE_QUESTIONS)
    match_question = generate_sql if columns is None else partial(generate_csv_sql, columns=columns)
    unsupported = f"This question is currently unsupported. Try: {examples}"
    source = "mock"
    sql = None
    parameters: tuple[SQLValue, ...] = ()
    filter_details = None
    count_if_truncated = None
    invalid_choice = "That column choice is no longer available. Ask the question again."
    if columns is None and clarification_index is not None:
        return fail(400, invalid_choice)
    if columns is not None:
        resolved = resolve_filter(question, columns)
        if clarification_index is not None:
            if resolved.status != "ambiguous_column" or clarification_index >= len(resolved.candidates):
                return fail(400, invalid_choice)
            label = resolved.candidates[clarification_index]
            choices = [(column, value) for column, value in resolved.choices if column.label == label]
            if len(choices) != 1:
                return fail(400, invalid_choice)
            column, value = choices[0]
            resolved = replace(resolved, status="supported", column=column, value=value)
        if resolved.status == "ambiguous_column":
            response.status_code = 409
            return QueryClarificationResponse(
                question=question, status="error",
                error="More than one column matches. Use the exact column name in your question.",
                clarification=ColumnClarification(columns=list(resolved.candidates)),
            )
        if resolved.status == "supported":
            assert resolved.intent is not None and resolved.column is not None and resolved.value is not None
            sql = generate_csv_filter_sql(resolved.intent, resolved.column)
            parameters = (resolved.value,)
            filter_details = (resolved.column.label, resolved.value, resolved.intent)
            if resolved.intent == "list":
                count_if_truncated = generate_csv_filter_sql("count", resolved.column)
        elif looks_like_filter(question):
            # A fixed report can legitimately mention a header containing "where".
            # Explicit filter requests must not be reinterpreted by Ollama.
            sql = match_question(question)
            if sql is None:
                if resolved.reason == "unknown_column":
                    return fail(400, "I couldn't find that column. Use the column name from your CSV.")
                return fail(400, 'Try one exact match, such as "Show records where Status is Open".')

    if sql is None and (ollama is None or engine == "mock"):
        sql = match_question(question)
    elif sql is None:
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
            result = execute_select(
                db_path, sql, parameters, allowed_tables=UPLOADED_TABLES, max_result_bytes=MAX_CSV_RESULT_BYTES,
                count_if_truncated=count_if_truncated,
            )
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

    labels = _dataset_labels(columns)
    names = [labels.get(name.casefold(), name) for name in result.columns]
    if columns is not None:
        label_sizes = {name: len(name.encode("utf-8")) for name in set(names)}
        if sum(label_sizes[name] for name in names) > MAX_CSV_RESULT_BYTES:
            return fail(400, "The result has too much column label text. Try asking for fewer columns.")
    response.headers[QUERY_ENGINE_HEADER] = source
    prevent_caching(response)
    if owner is None:
        sessions = request.app.state.dataset_sessions
        owner = sessions.new_owner()
        sessions.set_cookie(response, owner)
    export_id = request.app.state.query_exports.remember(owner, dataset_id, result.sql, parameters)
    answer = dict(
        question=question,
        status="success",
        sql=result.sql,
        columns=names,
        rows=result.rows,
        row_count=len(result.rows),
        truncated=result.truncated,
        export_id=export_id,
    )
    if filter_details is not None:
        column_label, value, intent = filter_details
        if intent == "count":
            match_count = result.rows[0][0]
        else:
            match_count = len(result.rows) if result.total_matches is None else result.total_matches
        return FilteredQueryResponse(
            **answer, applied_filter=AppliedFilter(
                column=column_label, value=value, intent=intent, match_count=match_count,
            ),
        )
    return SuccessfulQueryResponse(**answer)


def _dataset_labels(columns: tuple[DatasetColumn, ...] | None) -> dict[str, str]:
    return {column.sql_name: column.label for column in columns or ()}


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    export_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    dataset_id: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")


@router.post("/query/export", response_class=Response, responses={
    200: {"content": {"text/csv": {"schema": {"type": "string"}}}, "description": "Complete query results"},
})
def download_query(body: ExportRequest, request: Request) -> Response:
    owner = request.app.state.dataset_sessions.owner(request)
    query = request.app.state.query_exports.find(body.export_id, owner, body.dataset_id)
    if query is None:
        raise HTTPException(404, "This export is no longer available. Run the question again.", headers=CACHE_HEADERS)

    try:
        if query.dataset_id is None:
            content = export_csv(request.app.state.database_path, query, allowed_tables=SAMPLE_TABLES, labels={})
        else:
            with request.app.state.dataset_registry.lease(owner, query.dataset_id) as entry:
                assert entry.metadata is not None
                content = export_csv(
                    entry.path, query, allowed_tables=UPLOADED_TABLES, labels=_dataset_labels(entry.metadata.columns),
                )
    except CSVExportLimitError as error:
        raise HTTPException(413, str(error), headers=CACHE_HEADERS) from error
    except CSVExportTimeoutError as error:
        raise HTTPException(503, "The export timed out. Ask for a smaller result.", headers=CACHE_HEADERS) from error
    except SQLExecutionError as error:
        sqlite_code = getattr(error.__cause__, "sqlite_errorcode", None)
        if sqlite_code == sqlite3.SQLITE_INTERRUPT:
            raise HTTPException(503, "The export timed out. Ask for a smaller result.", headers=CACHE_HEADERS) from error
        if sqlite_code == sqlite3.SQLITE_TOOBIG:
            raise HTTPException(413, "A record is too large to export. Ask for fewer columns.", headers=CACHE_HEADERS) from error
        raise HTTPException(503, "Could not complete the export. Try again.", headers=CACHE_HEADERS) from error
    except SQLValidationError as error:
        raise HTTPException(500, "Could not prepare the export. Run the question again.", headers=CACHE_HEADERS) from error

    return Response(
        content, media_type="text/csv",
        headers={**CACHE_HEADERS, "Content-Disposition": 'attachment; filename="querypilot-results.csv"'},
    )
