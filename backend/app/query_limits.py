"""Bound request size and query frequency for the public demo."""

from asyncio import timeout
from collections import deque
from math import ceil
from time import monotonic

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from .dataset_routes import DATASETS_PATH
from .upload_routes import CSV_UPLOAD_PATH


MAX_QUERY_BODY_BYTES = 8 * 1024
QUERIES_PER_MINUTE = 60
CHARTS_PER_MINUTE = 120
UPLOADS_PER_MINUTE = 10
WINDOW_SECONDS = 60
BODY_READ_SECONDS = 5


class PublicQueryLimits:
    def __init__(self, app: ASGIApp):
        self.app = app
        self.requests: deque[float] = deque()
        self.chart_requests: deque[float] = deque()
        self.upload_requests: deque[float] = deque()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_query = scope["method"] == "POST" and scope["path"] in ("/api/query", "/api/query/export")
        is_chart = scope["method"] == "GET" and scope["path"].startswith("/api/dashboard/charts/")
        is_upload = scope["method"] == "POST" and scope["path"] in {CSV_UPLOAD_PATH, DATASETS_PATH}
        if is_query:
            requests, limit = self.requests, QUERIES_PER_MINUTE
        elif is_chart:
            requests, limit = self.chart_requests, CHARTS_PER_MINUTE
        elif is_upload:
            requests, limit = self.upload_requests, UPLOADS_PER_MINUTE
        else:
            await self.app(scope, receive, send)
            return
        now = monotonic()
        while requests and requests[0] <= now - WINDOW_SECONDS:
            requests.popleft()
        if len(requests) >= limit:
            retry_after = ceil(requests[0] + WINDOW_SECONDS - now)
            response = JSONResponse(
                {"detail": "The public demo is busy. Please wait and try again."},
                status_code=429,
                headers={"Retry-After": str(retry_after)},
            )
            await response(scope, receive, send)
            return

        requests.append(now)
        if not is_query:
            await self.app(scope, receive, send)
            return

        body = bytearray()
        try:
            async with timeout(BODY_READ_SECONDS):
                while True:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return
                    chunk = message.get("body", b"")
                    oversized = len(body) + len(chunk) > MAX_QUERY_BODY_BYTES
                    if oversized:
                        break
                    body.extend(chunk)
                    if not message.get("more_body", False):
                        break
        except TimeoutError:
            response = JSONResponse({"detail": "The query request body took too long to arrive."}, status_code=408)
            await response(scope, receive, send)
            return
        if oversized:
            response = JSONResponse({"detail": "The query request is too large."}, status_code=413)
            await response(scope, receive, send)
            return

        # Pass the checked body to FastAPI for its normal JSON validation.
        checked_body = bytes(body)
        delivered = False

        async def receive_checked_body() -> Message:
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": checked_body, "more_body": False}

        await self.app(scope, receive_checked_body, send)
