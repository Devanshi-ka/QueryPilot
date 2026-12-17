"""Inspect CSV text without storing rows or touching a database."""

import csv
from collections.abc import Callable
from io import TextIOWrapper
import re
from typing import BinaryIO, TextIO


MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_COLUMNS = 100
MAX_ROWS = 50_000
PREVIEW_ROWS = 10
INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
BAD_STRUCTURE = "Invalid CSV structure or field too long. Check the CSV formatting."


class CSVValidationError(ValueError):
    """An error that can be shown to the person uploading the file."""


def check_record_structure(text: TextIO) -> None:
    """Count fields and check quote placement before csv.reader builds row lists."""
    state = "field start"
    columns = 1
    for chunk in iter(lambda: text.read(8192), ""):
        for character in chunk:
            if state == "quoted":
                if character == '"':
                    state = "after quote"
                continue
            if character == '"':
                if state == "unquoted":
                    raise CSVValidationError("Invalid CSV structure. Quote fields that contain double quotes.")
                # A quote after a closing quote escapes it, reopening the quoted field.
                state = "quoted"
            elif character == ",":
                columns += 1
                if columns > MAX_COLUMNS:
                    raise CSVValidationError("The CSV has more than 100 columns.")
                state = "field start"
            elif character in "\r\n":
                columns = 1
                state = "field start"
            elif state == "after quote":
                raise CSVValidationError(BAD_STRUCTURE)
            else:
                state = "unquoted"
    if state == "quoted":
        raise CSVValidationError(BAD_STRUCTURE)
    text.seek(0)


def inspect_csv(
    file: BinaryIO,
    filename: str,
    size: int,
    *,
    on_header: Callable[[list[str]], None] | None = None,
    on_row: Callable[[list[str]], None] | None = None,
    preview_rows: int = PREVIEW_ROWS,
) -> dict:
    if size == 0:
        raise CSVValidationError("The file is empty.")

    text = TextIOWrapper(file, encoding="utf-8-sig", newline="")
    try:
        check_record_structure(text)
        records = csv.reader(text, strict=True)
        header = next(records, [])
        if not header:
            raise CSVValidationError("Missing header row. Put column names on the first row.")
        columns = [name.strip() for name in header]
        if any(not name for name in columns):
            raise CSVValidationError("The header contains an empty column name.")
        if len({name.casefold() for name in columns}) != len(columns):
            raise CSVValidationError("The header contains duplicate column names.")
        if any(INVALID_TEXT.search(name) for name in header):
            raise CSVValidationError("Unsupported encoding or binary content. Save the file as UTF-8 CSV.")
        if on_header is not None:
            on_header(header)

        preview = []
        non_empty = [0] * len(columns)
        total_rows = 0
        for row in records:
            if len(row) != len(columns):
                raise CSVValidationError(f"Row ending on line {records.line_num} has an unexpected number of columns.")
            total_rows += 1
            if total_rows > MAX_ROWS:
                raise CSVValidationError("The CSV has more than 50,000 data rows.")
            if total_rows <= preview_rows:
                preview.append(row)
            for index, value in enumerate(row):
                if INVALID_TEXT.search(value):
                    raise CSVValidationError("Unsupported encoding or binary content. Save the file as UTF-8 CSV.")
                if value.strip():
                    non_empty[index] += 1
            if on_row is not None:
                on_row(row)
    except UnicodeDecodeError:
        raise CSVValidationError("Unsupported encoding. Save the file as UTF-8 CSV.") from None
    except csv.Error:
        raise CSVValidationError(BAD_STRUCTURE) from None
    finally:
        text.detach()

    return {
        "success": True, "filename": filename, "file_size": size,
        "total_rows": total_rows, "total_columns": len(columns), "columns": columns,
        "non_empty_counts": non_empty, "preview": preview,
    }
