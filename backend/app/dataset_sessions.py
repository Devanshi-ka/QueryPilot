"""Issue and verify browser credentials for temporary datasets."""

from hashlib import sha256
import hmac
import re
from secrets import token_bytes, token_urlsafe
from time import time

from fastapi import HTTPException, Request, Response


SESSION_SECONDS = 60 * 60
TOKEN = re.compile(r"[0-9]{1,12}\.[A-Za-z0-9_-]{43}\.[a-f0-9]{64}", re.ASCII)


class DatasetSessions:
    def __init__(self, origins: tuple[str, ...], *, secure: bool):
        self.origins = origins
        self.secure = secure
        self.cookie_name = "__Host-querypilot-dataset" if secure else "querypilot-dataset"
        self.key = token_bytes(32)

    def require_origin(self, request: Request) -> None:
        origins = request.headers.getlist("origin")
        if len(origins) != 1 or origins[0] not in self.origins:
            raise HTTPException(status_code=403, detail="Dataset changes require a trusted request origin.")

    def signature(self, value: str) -> str:
        return hmac.new(self.key, value.encode("ascii"), sha256).hexdigest()

    def owner(self, request: Request) -> str | None:
        cookie = request.cookies.get(self.cookie_name, "")
        if not TOKEN.fullmatch(cookie):
            return None
        value, signature = cookie.rsplit(".", 1)
        expires, session = value.split(".", 1)
        if int(expires) <= time() or not hmac.compare_digest(signature, self.signature(value)):
            return None
        return session

    def new_owner(self) -> str:
        return token_urlsafe(32)

    def set_cookie(self, response: Response, owner: str) -> None:
        value = f"{int(time()) + SESSION_SECONDS}.{owner}"
        response.set_cookie(
            self.cookie_name, f"{value}.{self.signature(value)}", max_age=SESSION_SECONDS,
            httponly=True, secure=self.secure, samesite="strict", path="/",
        )
