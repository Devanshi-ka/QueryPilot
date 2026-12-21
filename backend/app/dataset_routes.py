"""Import and manage the current browser session's temporary datasets."""

import sqlite3
from dataclasses import dataclass, field

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool

from .csv_preview import CSVValidationError
from .dataset_import import import_csv
from .dataset_profile import ColumnProfile, DataType, DateStatistics, FrequentValue, NumberStatistics
from .dataset_registry import DatasetError, DatasetMetadata
from .upload_routes import CSV_UPLOAD_SCHEMA, csv_upload


DATASETS_PATH = "/api/datasets"
CACHE_HEADERS = {"Cache-Control": "no-store"}
router = APIRouter(prefix=DATASETS_PATH)


@dataclass(frozen=True)
class ColumnSummary:
    label: str
    non_empty_count: int
    record_count: int
    empty_count: int
    data_type: DataType | None = None
    distinct_count: int | None = None
    numbers: NumberStatistics | None = None
    dates: DateStatistics | None = None
    frequent_values: tuple[FrequentValue, ...] | None = None
    unavailable: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class DatasetSummary:
    filename: str
    row_count: int
    column_count: int
    completeness_percent: float | None
    columns: list[ColumnSummary]


def summarize_column(label: str, records: int, filled: int, profile: ColumnProfile | None) -> ColumnSummary:
    if (
        profile is None or profile.label != label
        or profile.record_count != records or profile.non_empty_count != filled
    ):
        return ColumnSummary(
            label, filled, records, records - filled,
            unavailable={"profile": "Column details are unavailable. Import the file again to see them."},
        )

    unavailable = {}
    if profile.distinct_count is None:
        unavailable["distinct_count"] = "The different values could not be counted within the analysis limits."
    if profile.data_type == "Text" and profile.frequent_values is None:
        unavailable["frequent_values"] = "The most common values could not be counted within the analysis limits."
    if profile.data_type == "Numbers" and profile.numbers is None:
        unavailable["numbers"] = "A number summary is unavailable for this column."
    if profile.data_type == "Dates" and profile.dates is None:
        unavailable["dates"] = "A date range is unavailable for this column."

    return ColumnSummary(
        label, filled, records, records - filled,
        data_type=profile.data_type,
        distinct_count=profile.distinct_count,
        numbers=profile.numbers if profile.data_type == "Numbers" else None,
        dates=profile.dates if profile.data_type == "Dates" else None,
        frequent_values=profile.frequent_values if profile.data_type == "Text" else None,
        unavailable=unavailable,
    )


def prevent_caching(response: Response) -> None:
    response.headers.update(CACHE_HEADERS)


@router.post("", status_code=201, openapi_extra=CSV_UPLOAD_SCHEMA)
async def create_dataset(request: Request, response: Response) -> DatasetMetadata:
    sessions = request.app.state.dataset_sessions
    registry = request.app.state.dataset_registry
    sessions.require_origin(request)
    owner = sessions.owner(request) or sessions.new_owner()
    try:
        with registry.reserve(owner) as entry:
            async with csv_upload(request) as (upload, filename, size):
                rows, columns, counts, profiles = await run_in_threadpool(
                    import_csv, upload.file, filename, size, entry.path,
                )
            metadata = registry.publish(entry, filename, rows, columns, counts, profiles)
    except CSVValidationError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    except sqlite3.Error as error:
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            raise DatasetError(507, "The dataset exceeds temporary storage capacity.") from None
        raise DatasetError(503, "Temporary dataset storage is unavailable.") from None
    except OSError:
        raise DatasetError(503, "Temporary dataset storage is unavailable.") from None

    sessions.set_cookie(response, owner)
    prevent_caching(response)
    return metadata


@router.get("")
def list_datasets(request: Request, response: Response) -> list[DatasetMetadata]:
    prevent_caching(response)
    owner = request.app.state.dataset_sessions.owner(request)
    return request.app.state.dataset_registry.list(owner)


@router.get("/{dataset_id}")
def get_dataset(dataset_id: str, request: Request, response: Response) -> DatasetMetadata:
    prevent_caching(response)
    owner = request.app.state.dataset_sessions.owner(request)
    with request.app.state.dataset_registry.lease(owner, dataset_id) as entry:
        assert entry.metadata is not None
        return entry.metadata


@router.get("/{dataset_id}/summary")
def get_dataset_summary(dataset_id: str, request: Request, response: Response) -> DatasetSummary:
    prevent_caching(response)
    owner = request.app.state.dataset_sessions.owner(request)
    with request.app.state.dataset_registry.lease(owner, dataset_id) as entry:
        metadata = entry.metadata
        assert metadata is not None
        total_cells = metadata.row_count * metadata.column_count
        return DatasetSummary(
            metadata.filename,
            metadata.row_count,
            metadata.column_count,
            100 * sum(entry.non_empty_counts) / total_cells if total_cells else None,
            [
                summarize_column(
                    column.label, metadata.row_count, count,
                    entry.profiles[index] if index < len(entry.profiles) else None,
                )
                for index, (column, count) in enumerate(zip(metadata.columns, entry.non_empty_counts, strict=True))
            ],
        )


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: str, request: Request) -> Response:
    sessions = request.app.state.dataset_sessions
    sessions.require_origin(request)
    request.app.state.dataset_registry.delete(sessions.owner(request), dataset_id)
    return Response(status_code=204, headers=CACHE_HEADERS)
