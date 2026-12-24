"""Execute validated analytics queries over a read-only SQLite connection."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from time import monotonic

from .connection import connect_db
from .sql_validation import SAMPLE_TABLES, validate_select


MAX_RESULT_ROWS = 100
MAX_QUERY_SECONDS = 2
MAX_CSV_RESULT_BYTES = 1024 * 1024
MAX_CSV_SQLITE_VALUE_BYTES = 8 * 1024 * 1024
SQLITE_FUNCTIONS = frozenset({
    "count", "sum", "avg", "min", "max", "coalesce", "substr", "substring",
    "round", "abs", "lower", "upper", "length", "like",
})
SQLValue = str | int | float | None


@dataclass
class QueryResult:
    sql: str
    columns: list[str]
    rows: list[tuple[SQLValue, ...]]
    truncated: bool
    total_matches: int | None = None


class SQLExecutionError(RuntimeError):
    """SQLite could not complete the validated query."""


def _authorize_select(action, name, argument, database, _context, *, allowed_tables):
    """Restrict the actions SQLite can take while running an analytics query."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and name in allowed_tables and database in ("main", None):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and argument in SQLITE_FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


@contextmanager
def open_select_cursor(
    db_path: Path, sql: str, parameters: tuple[SQLValue, ...] = (),
    *, allowed_tables: frozenset[str] = SAMPLE_TABLES, bound_value_size: bool = False,
):
    """Validate SQL and keep the read-only cursor open for its caller."""
    validated_sql = validate_select(sql, allowed_tables=allowed_tables)
    try:
        with closing(connect_db(db_path, read_only=True)) as connection:
            connection.execute("PRAGMA query_only = ON")
            connection.set_authorizer(
                lambda *args: _authorize_select(*args, allowed_tables=allowed_tables)
            )
            if bound_value_size:
                connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_CSV_SQLITE_VALUE_BYTES)
            deadline = monotonic() + MAX_QUERY_SECONDS
            connection.set_progress_handler(lambda: int(monotonic() >= deadline), 1_000)

            with closing(connection.execute(validated_sql, parameters)) as cursor:
                yield validated_sql, cursor, deadline
    except sqlite3.Error as error:
        raise SQLExecutionError("The database could not complete the query.") from error


def execute_select(
    db_path: Path, sql: str, parameters: tuple[SQLValue, ...] = (),
    *, allowed_tables: frozenset[str] = SAMPLE_TABLES, max_result_bytes: int | None = None,
    count_if_truncated: str | None = None,
) -> QueryResult:
    """Validate before opening SQLite. Only return the first 100 rows."""
    count_sql = (
        validate_select(count_if_truncated, allowed_tables=allowed_tables)
        if count_if_truncated is not None else None
    )
    with open_select_cursor(
        db_path, sql, parameters, allowed_tables=allowed_tables, bound_value_size=max_result_bytes is not None,
    ) as (validated_sql, cursor, deadline):
        columns = [column[0] for column in cursor.description]
        if max_result_bytes is None:
            rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
            return QueryResult(validated_sql, columns, rows[:MAX_RESULT_ROWS], len(rows) > MAX_RESULT_ROWS)

        rows, truncated = _read_bounded_rows(cursor, max_result_bytes)
        total_matches = None
        if truncated and count_sql is not None:
            # Use the same read-only connection, parameters, and original deadline.
            if monotonic() >= deadline:
                raise SQLExecutionError("The database could not complete the query.")
            with closing(cursor.connection.execute(count_sql, parameters)) as count_cursor:
                total_matches = count_cursor.fetchone()[0]
        return QueryResult(validated_sql, columns, rows, truncated, total_matches)


def _read_bounded_rows(cursor: sqlite3.Cursor, remaining: int) -> tuple[list[tuple[SQLValue, ...]], bool]:
    """Budget CSV text and per-cell overhead before collecting more results."""
    rows = []
    for row in cursor:
        if len(rows) == MAX_RESULT_ROWS:
            return rows, True
        remaining -= sum(32 + (len(value.encode("utf-8")) if isinstance(value, str) else 0) for value in row)
        if remaining < 0:
            return rows, True
        # SQLite can produce infinity from arithmetic; JSON cannot represent it.
        rows.append(tuple(None if isinstance(value, float) and not isfinite(value) else value for value in row))
    return rows, False
