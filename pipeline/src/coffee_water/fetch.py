"""Source fetchers: the only place in the pipeline that does network I/O.

A fetcher turns a `Request` into the raw bytes of the response. `HttpFetcher` talks to the
Source politely (about one request per second, identifying User-Agent, no personal data).
`RecordingFetcher` wraps it to save every response as a fixture, and `FixtureFetcher` replays
those fixtures in tests. A request that cannot be answered raises `FetchError`.
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol
from urllib.parse import urlencode

USER_AGENT = "coffee-water/1.0 (+https://github.com/swaree/coffee-water)"


class FetchError(Exception):
    """The Source did not give a usable answer (network error, HTTP error, outage page)."""


@dataclass(frozen=True)
class Request:
    url: str
    method: str = "GET"
    data: tuple[tuple[str, str], ...] = field(default_factory=tuple)

    @staticmethod
    def get(url: str, params: dict[str, str] | None = None) -> "Request":
        if params:
            url = f"{url}?{urlencode(list(params.items()))}"
        return Request(url=url)

    @staticmethod
    def post(url: str, data: dict[str, str]) -> "Request":
        return Request(url=url, method="POST", data=tuple(data.items()))

    def key(self) -> str:
        """A stable, human-readable identity, used to name fixtures."""
        if self.method == "GET":
            return f"GET {self.url}"
        return f"POST {self.url} {urlencode(sorted(self.data))}"


class Fetcher(Protocol):
    def fetch(self, request: Request) -> bytes: ...


class HttpFetcher:
    def __init__(self, min_interval: float = 1.0, timeout: float = 90.0, retries: int = 2):
        import requests  # imported lazily so tests never need the network stack

        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._min_interval = min_interval
        self._timeout = timeout
        self._retries = retries
        self._last = 0.0
        self.requests_made = 0

    def fetch(self, request: Request) -> bytes:
        import requests

        last_error: Exception | None = None
        for attempt in range(self._retries + 1):
            wait = self._min_interval * (1 + 4 * attempt) - (time.monotonic() - self._last)
            if wait > 0:
                time.sleep(wait)
            self._last = time.monotonic()
            self.requests_made += 1
            try:
                if request.method == "GET":
                    response = self._session.get(request.url, timeout=self._timeout)
                else:
                    response = self._session.post(request.url, data=list(request.data), timeout=self._timeout)
                if response.status_code >= 400:
                    raise FetchError(f"HTTP {response.status_code} for {request.key()}")
                return response.content
            except (requests.RequestException, FetchError) as error:
                last_error = error
        raise FetchError(str(last_error)) from last_error


def _fixture_name(request: Request) -> str:
    return hashlib.sha1(request.key().encode("utf-8")).hexdigest()[:16] + ".bin"


class RecordingFetcher:
    """Fetches through another fetcher and saves every answer as a fixture."""

    def __init__(self, inner: Fetcher, directory: Path):
        self._inner = inner
        self._dir = Path(directory)
        self._dir.mkdir(parents=True, exist_ok=True)
        self._index_path = self._dir / "index.json"
        self._index: dict[str, str] = (
            json.loads(self._index_path.read_text(encoding="utf-8")) if self._index_path.exists() else {}
        )

    def fetch(self, request: Request) -> bytes:
        key = request.key()
        if key in self._index:
            return (self._dir / self._index[key]).read_bytes()
        body = self._inner.fetch(request)
        name = _fixture_name(request)
        (self._dir / name).write_bytes(body)
        self._index[key] = name
        self._index_path.write_text(json.dumps(self._index, indent=1, sort_keys=True, ensure_ascii=False), encoding="utf-8")
        return body


class FixtureFetcher:
    """Replays saved responses. Any request that was not recorded fails like an outage."""

    def __init__(self, directory: Path, overrides: dict[str, bytes] | None = None):
        self._dir = Path(directory)
        self._index: dict[str, str] = json.loads((self._dir / "index.json").read_text(encoding="utf-8"))
        self._overrides = overrides or {}
        self.requested: list[str] = []

    @property
    def requests_made(self) -> int:
        return len(self.requested)

    def fetch(self, request: Request) -> bytes:
        key = request.key()
        self.requested.append(key)
        if key in self._overrides:
            return self._overrides[key]
        if key not in self._index:
            raise FetchError(f"no fixture for {key}")
        return (self._dir / self._index[key]).read_bytes()

    def keys(self) -> list[str]:
        return sorted(self._index)
