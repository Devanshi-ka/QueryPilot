"""Keep short-lived query descriptors and generate bounded CSV downloads."""

import csv
import re
from dataclasses import dataclass
from io import BytesIO
from math import isfinite
from pathlib import Path
from secrets import token_hex
from threading import Lock
from time import monotonic
from unicodedata import normalize

from backend.database.sql_execution import SQLValue, open_select_cursor


EXPORT_SECONDS = 5 * 60
MAX_EXPORTS = 256
MAX_EXPORT_ROWS = 10_000
MAX_EXPORT_BYTES = 5 * 1024 * 1024
FORMULA_START = re.compile(r"^[\s\ufeff]*[=+\-@−\t\r\n]")


@dataclass(frozen=True)
class QueryExport:
    owner: str
    dataset_id: str | None
    sql: str
    parameters: tuple[SQLValue, ...]
    expires_at: float


class ExportRegistry:
    def __init__(self):
        self._entries: dict[str, QueryExport] = {}
        self._lock = Lock()

    def _expire(self, now: float) -> None:
        for export_id in [key for key, entry in self._entries.items() if entry.expires_at <= now]:
            del self._entries[export_id]

    def cleanup(self) -> None:
        with self._lock:
            self._expire(monotonic())

    def remember(self, owner: str, dataset_id: str | None, sql: str, parameters: tuple[SQLValue, ...]) -> str:
        with self._lock:
            now = monotonic()
            self._expire(now)
            if len(self._entries) >= MAX_EXPORTS:
                del self._entries[next(iter(self._entries))]
            export_id = token_hex(16)
            self._entries[export_id] = QueryExport(owner, dataset_id, sql, parameters, now + EXPORT_SECONDS)
            return export_id

    def find(self, export_id: str, owner: str | None, dataset_id: str | None) -> QueryExport | None:
        with self._lock:
            self._expire(monotonic())
            entry = self._entries.get(export_id)
            if entry is not None and entry.owner == owner and entry.dataset_id == dataset_id:
                return entry
            return None


class CSVExportLimitError(ValueError):
    """The complete CSV would exceed the row or byte budget."""


class CSVExportTimeoutError(TimeoutError):
    """The export exceeded the shared query deadline."""


def _spreadsheet_value(value: SQLValue) -> SQLValue:
    if isinstance(value, str) and FORMULA_START.match(normalize("NFKC", value)):
        return f"Text: {value}"
    if isinstance(value, float) and not isfinite(value):
        return None
    return value


class _CSVBuffer:
    def __init__(self):
        self.data = BytesIO()

    def write(self, record: str) -> int:
        encoded = record.encode("utf-8")
        if self.data.tell() + len(encoded) > MAX_EXPORT_BYTES:
            raise CSVExportLimitError("This export exceeds 5 MiB. Ask for fewer records or columns.")
        self.data.write(encoded)
        return len(record)


def export_csv(
    db_path: Path, query: QueryExport, *, allowed_tables: frozenset[str], labels: dict[str, str],
) -> bytes:
    """Read incrementally and return a file only after the complete query fits."""
    output = _CSVBuffer()
    writer = csv.writer(output, lineterminator="\r\n", quoting=csv.QUOTE_ALL)
    with open_select_cursor(
        db_path, query.sql, query.parameters, allowed_tables=allowed_tables, bound_value_size=True,
    ) as (_, cursor, deadline):
        writer.writerow(_spreadsheet_value(labels.get(name.casefold(), name)) for name, *_ in cursor.description)
        for index, row in enumerate(cursor):
            if monotonic() >= deadline:
                raise CSVExportTimeoutError()
            if index >= MAX_EXPORT_ROWS:
                raise CSVExportLimitError("This export exceeds 10,000 rows. Ask for fewer records.")
            writer.writerow(map(_spreadsheet_value, row))
        if monotonic() >= deadline:
            raise CSVExportTimeoutError()
    return output.data.getvalue()
