"""Execute validated analytics queries over a read-only SQLite connection."""

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic

from .connection import connect_db
from .sql_validation import SAMPLE_TABLES, validate_select


MAX_RESULT_ROWS = 100
MAX_QUERY_SECONDS = 2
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


class SQLExecutionError(RuntimeError):
    """SQLite could not complete the validated query."""


def _authorize_select(action, name, argument, database, _context):
    """Restrict the actions SQLite can take while running an analytics query."""
    if action == sqlite3.SQLITE_SELECT:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_READ and name in SAMPLE_TABLES and database in ("main", None):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and argument in SQLITE_FUNCTIONS:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def execute_select(
    db_path: Path, sql: str, parameters: tuple[SQLValue, ...] = ()
) -> QueryResult:
    """Validate before opening SQLite. Only return the first 100 rows."""
    validated_sql = validate_select(sql)

    try:
        with closing(connect_db(db_path, read_only=True)) as connection:
            connection.execute("PRAGMA query_only = ON")
            connection.set_authorizer(_authorize_select)
            deadline = monotonic() + MAX_QUERY_SECONDS
            connection.set_progress_handler(lambda: int(monotonic() >= deadline), 1_000)

            cursor = connection.execute(validated_sql, parameters)
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchmany(MAX_RESULT_ROWS + 1)
    except sqlite3.Error as error:
        raise SQLExecutionError("The database could not complete the query.") from error

    return QueryResult(validated_sql, columns, rows[:MAX_RESULT_ROWS], len(rows) > MAX_RESULT_ROWS)
