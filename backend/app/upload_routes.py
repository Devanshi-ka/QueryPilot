"""Accept one bounded multipart CSV upload and return its preview."""

from asyncio import timeout
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, HTTPException, Request, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import ClientDisconnect

from .csv_preview import CSVValidationError, MAX_FILE_BYTES, inspect_csv


router = APIRouter(prefix="/api")
UPLOAD_ROUTE = "/uploads/csv/validate"
CSV_UPLOAD_PATH = router.prefix + UPLOAD_ROUTE
# Allow room for multipart headers and boundaries above the file byte limit.
MAX_REQUEST_BYTES = MAX_FILE_BYTES + 16 * 1024
UPLOAD_READ_SECONDS = 30
TOO_LARGE = "The file exceeds the 5 MB limit."


class CSVFormParser(MultiPartParser):
    # File bytes are counted before the parser writes to the in-memory spool.
    spool_max_size = MAX_FILE_BYTES

    def __init__(self, request: Request):
        self.complete = False
        self.file_bytes = 0
        super().__init__(request.headers, self.bounded_upload(request), max_files=1, max_fields=0)

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        self.file_bytes += end - start
        if self.file_bytes > MAX_FILE_BYTES:
            raise HTTPException(status_code=413, detail=TOO_LARGE)
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True

    async def bounded_upload(self, request: Request) -> AsyncIterator[bytes]:
        received = 0
        async for chunk in request.stream():
            received += len(chunk)
            if received > MAX_REQUEST_BYTES:
                raise HTTPException(status_code=413, detail=TOO_LARGE)
            yield chunk
        if not self.complete:
            raise MultiPartException("Incomplete multipart upload.")


CSV_UPLOAD_SCHEMA = {
    "requestBody": {"required": True, "content": {"multipart/form-data": {"schema": {
        "type": "object", "required": ["file"],
        "properties": {"file": {"type": "string", "format": "binary"}},
    }}}},
}


@asynccontextmanager
async def csv_upload(request: Request) -> AsyncIterator[tuple[UploadFile, str, int]]:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "multipart/form-data":
        raise HTTPException(status_code=415, detail="Send one CSV file using the file upload form.")

    parser = CSVFormParser(request)
    try:
        async with timeout(UPLOAD_READ_SECONDS):
            form = await parser.parse()
    except TimeoutError:
        raise HTTPException(status_code=408, detail="The upload took too long. Please try again.") from None
    except (MultiPartException, ClientDisconnect):
        raise HTTPException(status_code=400, detail="The upload is incomplete or invalid. Send one CSV file.") from None

    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise HTTPException(status_code=400, detail="The upload is incomplete or invalid. Send one CSV file.")
        filename = (upload.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not filename.lower().endswith(".csv"):
            raise HTTPException(status_code=415, detail="Unsupported file format. Choose a .csv file.")
        yield upload, filename, parser.file_bytes
    finally:
        await form.close()


@router.post(UPLOAD_ROUTE, openapi_extra=CSV_UPLOAD_SCHEMA)
async def validate_csv(request: Request, response: Response) -> dict:
    async with csv_upload(request) as (upload, filename, size):
        try:
            preview = await run_in_threadpool(inspect_csv, upload.file, filename, size)
        except CSVValidationError as error:
            raise HTTPException(status_code=400, detail=str(error)) from None
    response.headers["Cache-Control"] = "no-store"
    return preview
