"""Settings for the local QueryPilot API."""

from dataclasses import dataclass
from os import getenv
from urllib.parse import urlsplit

APP_TITLE = "QueryPilot API"
FRONTEND_ORIGINS = ("http://localhost:5173", "http://127.0.0.1:5173")
QUERY_ENGINE_HEADER = "X-QueryPilot-Engine"


@dataclass(frozen=True)
class OllamaSettings:
    url: str = "http://127.0.0.1:11434"
    model: str = "qwen2.5-coder:1.5b"

    def __post_init__(self) -> None:
        address = urlsplit(self.url)
        if (
            address.scheme not in {"http", "https"}
            or address.hostname not in {"localhost", "127.0.0.1", "::1"}
            or address.username is not None
            or address.path not in {"", "/"}
            or address.query
            or address.fragment
        ):
            raise ValueError("OLLAMA_URL must be a local loopback HTTP origin.")
        if address.port == 0:
            raise ValueError("OLLAMA_URL must use a valid port.")
        if not self.model or self.model.lower().endswith(("-cloud", ":cloud")):
            raise ValueError("OLLAMA_MODEL must name a downloaded local model.")


def get_ollama_settings() -> OllamaSettings | None:
    engine = getenv("QUERY_PILOT_AI", "mock").strip().lower()
    if engine == "mock":
        return None
    if engine != "ollama":
        raise ValueError("QUERY_PILOT_AI must be mock or ollama.")
    defaults = OllamaSettings()
    return OllamaSettings(
        url=getenv("OLLAMA_URL", defaults.url).strip(),
        model=getenv("OLLAMA_MODEL", defaults.model).strip(),
    )
