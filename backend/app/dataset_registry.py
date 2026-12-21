"""Keep ownership and storage reservations for one worker's temporary datasets."""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
import logging
from pathlib import Path
from re import fullmatch
from sys import getsizeof
from tempfile import TemporaryDirectory
from threading import Lock
from time import time
from uuid import uuid4

from .csv_preview import MAX_COLUMNS, MAX_FILE_BYTES
from .dataset_import import DatasetColumn, MAX_DATABASE_BYTES
from .dataset_profile import COLUMN_VALUE_BUDGET_BYTES, ColumnProfile


DATASET_SECONDS = 30 * 60
MAX_CONCURRENT_IMPORTS = 2
MAX_DATASETS_PER_OWNER = 3
MAX_OWNER_STORAGE = 96 * 1024 * 1024
MAX_TOTAL_STORAGE = 128 * 1024 * 1024
# Reserve space for SQLite, Unicode labels and the in-progress column profiles.
IMPORT_RESERVATION = (
    MAX_DATABASE_BYTES + 4 * MAX_FILE_BYTES + 256 * 1024
    + MAX_COLUMNS * (COLUMN_VALUE_BUDGET_BYTES + 4096)
)
logger = logging.getLogger(__name__)


class DatasetError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


@dataclass(frozen=True)
class DatasetMetadata:
    id: str
    filename: str
    created_at: datetime
    expires_at: datetime
    row_count: int
    column_count: int
    columns: tuple[DatasetColumn, ...]


@dataclass
class DatasetFile:
    id: str
    owner: str
    path: Path
    storage: int
    readers: int = 0
    retired: bool = False
    metadata: DatasetMetadata | None = None
    non_empty_counts: tuple[int, ...] = ()
    profiles: tuple[ColumnProfile, ...] = ()


class DatasetRegistry:
    def __init__(self, parent: Path | None = None):
        self.parent = parent
        self.directory: TemporaryDirectory | None = None
        self.files: dict[str, DatasetFile] = {}
        self.imports = 0
        self.closing = False
        self.lock = Lock()

    def _cleanup(self) -> None:
        """Run under the registry lock, retaining failed unlinks for later retry."""
        now = time()
        for entry in list(self.files.values()):
            if entry.metadata and entry.metadata.expires_at.timestamp() <= now:
                entry.retired = True
            if entry.retired and entry.readers == 0:
                try:
                    entry.path.unlink(missing_ok=True)
                except OSError:
                    logger.warning("Temporary dataset cleanup will be retried.")
                else:
                    del self.files[entry.id]
        if self.closing and not self.files and self.directory is not None:
            self.directory.cleanup()
            self.directory = None

    def cleanup(self) -> None:
        with self.lock:
            self._cleanup()

    def close(self) -> None:
        with self.lock:
            self.closing = True
            for entry in self.files.values():
                if entry.metadata is not None:
                    entry.retired = True
            self._cleanup()

    @contextmanager
    def reserve(self, owner: str) -> Iterator[DatasetFile]:
        with self.lock:
            self._cleanup()
            if self.closing:
                raise DatasetError(503, "Temporary dataset storage is unavailable.")
            if self.imports >= MAX_CONCURRENT_IMPORTS:
                raise DatasetError(429, "Too many CSV imports are running. Try again shortly.")
            owned = [entry for entry in self.files.values() if entry.owner == owner]
            if len(owned) >= MAX_DATASETS_PER_OWNER:
                raise DatasetError(409, "Remove a dataset before importing another.")
            if (
                sum(entry.storage for entry in owned) + IMPORT_RESERVATION > MAX_OWNER_STORAGE
                or sum(entry.storage for entry in self.files.values()) + IMPORT_RESERVATION > MAX_TOTAL_STORAGE
            ):
                raise DatasetError(507, "Temporary dataset storage is full. Remove a dataset or try again later.")
            if self.directory is None:
                self.directory = TemporaryDirectory(prefix="querypilot-data-", dir=self.parent)
            dataset_id = uuid4().hex
            path = Path(self.directory.name) / f"{dataset_id}.sqlite3"
            entry = DatasetFile(dataset_id, owner, path, IMPORT_RESERVATION)
            self.files[dataset_id] = entry
            self.imports += 1
        try:
            yield entry
        finally:
            with self.lock:
                self.imports -= 1
                if entry.metadata is None:
                    entry.retired = True
                    self._cleanup()

    def publish(
        self, entry: DatasetFile, filename: str, rows: int, columns: tuple[DatasetColumn, ...],
        non_empty_counts: tuple[int, ...], profiles: tuple[ColumnProfile, ...],
    ) -> DatasetMetadata:
        size = entry.path.stat().st_size + getsizeof(filename) + sum(
            getsizeof(column.label) + getsizeof(column.sql_name) + 256 for column in columns
        ) + sum(profile.retained_bytes() for profile in profiles)
        if size > entry.storage:
            raise DatasetError(507, "The dataset exceeds temporary storage capacity.")
        now = time()
        metadata = DatasetMetadata(
            entry.id, filename, datetime.fromtimestamp(now, UTC),
            datetime.fromtimestamp(now + DATASET_SECONDS, UTC), rows, len(columns), columns,
        )
        with self.lock:
            if self.closing:
                raise DatasetError(503, "Temporary dataset storage is unavailable.")
            entry.storage = size
            entry.metadata = metadata
            entry.non_empty_counts = non_empty_counts
            entry.profiles = profiles
        return metadata

    def _owned_file(self, owner: str | None, dataset_id: str) -> DatasetFile:
        entry = self.files.get(dataset_id) if owner and fullmatch(r"[0-9a-f]{32}", dataset_id) else None
        if entry is None or entry.owner != owner or entry.retired or entry.metadata is None:
            raise DatasetError(404, "Dataset not found.")
        return entry

    def list(self, owner: str | None) -> list[DatasetMetadata]:
        with self.lock:
            self._cleanup()
            return [
                entry.metadata for entry in self.files.values()
                if entry.owner == owner and entry.metadata is not None and not entry.retired
            ]

    @contextmanager
    def lease(self, owner: str | None, dataset_id: str) -> Iterator[DatasetFile]:
        with self.lock:
            self._cleanup()
            entry = self._owned_file(owner, dataset_id)
            entry.readers += 1
        try:
            yield entry
        finally:
            with self.lock:
                entry.readers -= 1
                if entry.retired:
                    self._cleanup()

    def delete(self, owner: str | None, dataset_id: str) -> None:
        with self.lock:
            self._cleanup()
            self._owned_file(owner, dataset_id).retired = True
            self._cleanup()
