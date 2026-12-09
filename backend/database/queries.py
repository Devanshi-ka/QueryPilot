"""Run the API's predefined read queries."""

import sqlite3
from contextlib import closing
from pathlib import Path

from .connection import connect_db


def fetch_rows(db_path: Path, sql: str, parameters: tuple[int, ...] = ()) -> list[dict]:
    with closing(connect_db(db_path, read_only=True)) as connection:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql, parameters)]
