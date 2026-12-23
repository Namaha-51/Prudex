"""Web search behind one small interface, with a disk cache.

The only provider is Tavily's official API (PRUDEX_SEARCH_API_KEY in backend/.env). Search engine result
pages are never scraped. To add a provider, write a class with `name` and `search` and return it from
get_provider().
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from typing import Protocol

import requests

from core.settings import BACKEND_DIR, env_value

CACHE_DIR = BACKEND_DIR / "data" / "web_cache"
CACHE_DAYS = 14
TAVILY_URL = "https://api.tavily.com/search"


class SearchFailed(Exception):
    """The search did not run. The message is safe to show and never contains the key."""


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    content: str


class SearchProvider(Protocol):
    name: str

    def search(self, query: str, max_results: int) -> list[SearchResult]: ...


class TavilyProvider:
    name = "tavily"

    def __init__(self, key: str) -> None:
        self._key = key

    def search(self, query: str, max_results: int) -> list[SearchResult]:
        try:
            response = requests.post(
                TAVILY_URL, timeout=(4, 12), headers={"Authorization": f"Bearer {self._key}"},
                json={"query": query, "search_depth": "basic", "max_results": max_results, "topic": "general", "country": "india"},
            )
        except requests.RequestException as error:
            raise SearchFailed("the search service did not answer") from error
        if response.status_code in (401, 403):
            raise SearchFailed("the search key was refused")
        if response.status_code in (429, 432, 433, 434):
            raise SearchFailed("the search limit was reached")
        if response.status_code != 200:
            raise SearchFailed("the search service had an error")
        try:
            rows = response.json()["results"]
            return [SearchResult(str(row.get("title") or ""), str(row["url"]), str(row.get("content") or "")) for row in rows]
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            raise SearchFailed("the search answer could not be read") from error


def get_provider() -> SearchProvider | None:
    key = env_value("PRUDEX_SEARCH_API_KEY").strip()
    return TavilyProvider(key) if key else None


def lookups_allowed() -> bool:
    """PRUDEX_WEB_CHECK=off stops every outside lookup (used by the offline stage check)."""
    return env_value("PRUDEX_WEB_CHECK", "on").strip().lower() not in ("off", "0", "false", "no")


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def cached(kind: str, key: str, load):
    """(value, date it was looked up). A failed load is never stored, and a broken cache never stops a lookup."""
    path = CACHE_DIR / f"{hashlib.sha256(f'{kind}|{key}'.encode()).hexdigest()}.json"
    try:
        saved = json.loads(path.read_text(encoding="utf-8"))
        age = datetime.now(timezone.utc).date() - datetime.fromisoformat(saved["date"]).date()
        if age.days <= CACHE_DAYS:
            return saved["value"], saved["date"]
    except (OSError, ValueError, KeyError, TypeError):
        pass
    value, date = load(), today()
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        part = path.with_suffix(f".{os.getpid()}.{id(value)}.tmp")
        part.write_text(json.dumps({"date": date, "value": value}, ensure_ascii=False), encoding="utf-8")
        os.replace(part, path)
    except OSError as error:
        print(f"web cache not written: {type(error).__name__}")
    return value, date


def search(provider: SearchProvider, query: str, max_results: int = 6) -> tuple[list[SearchResult], str]:
    rows, date = cached(f"search:{provider.name}:{max_results}", query,
                        lambda: [asdict(row) for row in provider.search(query, max_results)])
    return [SearchResult(**row) for row in rows], date
