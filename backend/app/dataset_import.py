"""Write a validated CSV to a newly allocated dataset database."""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from backend.database.connection import connect_db

from .csv_preview import inspect_csv
from .dataset_profile import ColumnProfile, ColumnProfiler


MAX_DATABASE_BYTES = 16 * 1024 * 1024
UPLOADED_TABLE = "uploaded_data"
UPLOADED_TABLES = frozenset({UPLOADED_TABLE})


@dataclass(frozen=True)
class DatasetColumn:
    label: str
    sql_name: str


def import_csv(
    file: BinaryIO, filename: str, size: int, path: Path,
) -> tuple[int, tuple[DatasetColumn, ...], tuple[int, ...], tuple[ColumnProfile, ...]]:
    """Commit after every record passes validation, preserving all cells as text."""
    path.touch(exist_ok=False)
    with closing(connect_db(path)) as connection, connection:
        connection.execute("PRAGMA journal_mode = MEMORY")
        page_size = connection.execute("PRAGMA page_size").fetchone()[0]
        connection.execute(f"PRAGMA max_page_count = {MAX_DATABASE_BYTES // page_size}")
        connection.execute("BEGIN")
        columns = ()
        profilers: list[ColumnProfiler] = []
        insert = ""

        def create_table(labels: list[str]) -> None:
            nonlocal columns, insert
            columns = tuple(
                DatasetColumn(label, f"col_{index}") for index, label in enumerate(labels, 1)
            )
            profilers.extend(ColumnProfiler(label) for label in labels)
            definitions = ", ".join(f"{column.sql_name} TEXT NOT NULL" for column in columns)
            placeholders = ", ".join("?" for _ in columns)
            connection.execute(f"CREATE TABLE {UPLOADED_TABLE} ({definitions})")
            insert = f"INSERT INTO {UPLOADED_TABLE} VALUES ({placeholders})"

        def insert_row(row: list[str]) -> None:
            connection.execute(insert, row)
            for profiler, value in zip(profilers, row, strict=True):
                profiler.add(value)

        result = inspect_csv(file, filename, size, on_header=create_table, on_row=insert_row, preview_rows=0)
        rows = result["total_rows"]
        profiles = tuple(profiler.finish(rows) for profiler in profilers)
        return rows, columns, tuple(result["non_empty_counts"]), profiles
