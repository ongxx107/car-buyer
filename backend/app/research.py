"""Web research about a car model: search, de-duplicate, number, cache."""

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Protocol

from psycopg_pool import AsyncConnectionPool

from app.agent.schemas import Evidence
from app.listings.models import Listing

logger = logging.getLogger(__name__)

MAX_SOURCES = 6
SNIPPET_CHARS = 500
TITLE_CHARS = 90


def _shorten(text: str, limit: int) -> str:
    """Collapse whitespace and cut at a word boundary; search titles can be very long."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(" -|:,—") + "…"


@dataclass(frozen=True)
class SearchHit:
    title: str
    url: str
    snippet: str


class WebSearch(Protocol):
    async def search(self, query: str, max_results: int) -> list[SearchHit]: ...


class DuckDuckGoSearch:
    """Keyless web search through the `ddgs` package."""

    def __init__(self, timeout_s: float = 12.0) -> None:
        self._timeout_s = timeout_s

    async def search(self, query: str, max_results: int) -> list[SearchHit]:
        from ddgs import DDGS  # imported lazily: only needed when web search is on

        def run() -> list[dict]:
            return DDGS(timeout=int(self._timeout_s)).text(query, max_results=max_results)

        raw = await asyncio.wait_for(asyncio.to_thread(run), timeout=self._timeout_s + 3)
        return [
            SearchHit(title=r.get("title", ""), url=r.get("href", ""), snippet=r.get("body", ""))
            for r in raw
            if r.get("href")
        ]


class ResearchCache(Protocol):
    async def get(self, key: str) -> list[Evidence] | None: ...
    async def put(self, key: str, evidence: list[Evidence]) -> None: ...


class PostgresResearchCache:
    def __init__(self, pool: AsyncConnectionPool, ttl_days: int = 30) -> None:
        self._pool = pool
        self._ttl_days = ttl_days

    async def get(self, key: str) -> list[Evidence] | None:
        async with self._pool.connection() as conn:
            row = await (
                await conn.execute(
                    "SELECT results FROM research_cache "
                    "WHERE cache_key = %s AND fetched_at > now() - make_interval(days => %s)",
                    (key, self._ttl_days),
                )
            ).fetchone()
        return [Evidence.model_validate(item) for item in row["results"]] if row else None

    async def put(self, key: str, evidence: list[Evidence]) -> None:
        payload = json.dumps([item.model_dump() for item in evidence])
        async with self._pool.connection() as conn:
            await conn.execute(
                "INSERT INTO research_cache (cache_key, results) VALUES (%s, %s::jsonb) "
                "ON CONFLICT (cache_key) DO UPDATE "
                "SET results = EXCLUDED.results, fetched_at = now()",
                (key, payload),
            )


class Researcher:
    """Collects numbered web evidence about a listing's model.

    Failures never propagate: with no search provider, no network or no results
    the report step simply receives an empty evidence list and says so.
    """

    def __init__(self, search: WebSearch | None, cache: ResearchCache | None = None) -> None:
        self._search = search
        self._cache = cache

    @property
    def enabled(self) -> bool:
        return self._search is not None

    async def gather(self, listing: Listing) -> list[Evidence]:
        if self._search is None:
            return []
        key = f"{listing.make}|{listing.model}|{listing.year}".lower()
        if self._cache and (cached := await self._cache.get(key)) is not None:
            return cached

        car = f"{listing.year} {listing.make} {listing.model}"
        queries = [f"{car} common problems", f"{listing.make} {listing.model} reliability review"]
        results = await asyncio.gather(
            *(self._search.search(query, 4) for query in queries), return_exceptions=True
        )

        evidence: list[Evidence] = []
        seen: set[str] = set()
        failures = 0
        # Interleave the two result lists so both questions are represented.
        hit_lists = []
        for result in results:
            if isinstance(result, BaseException):
                failures += 1
                logger.warning("web search failed: %r", result)
            else:
                hit_lists.append(result)
        for rank in range(4):
            for hits in hit_lists:
                if rank < len(hits) and hits[rank].url not in seen and len(evidence) < MAX_SOURCES:
                    hit = hits[rank]
                    seen.add(hit.url)
                    evidence.append(
                        Evidence(
                            n=len(evidence) + 1,
                            title=_shorten(hit.title, TITLE_CHARS),
                            url=hit.url,
                            snippet=hit.snippet.strip()[:SNIPPET_CHARS],
                        )
                    )

        # Do not cache a total failure — the next request should try again.
        if self._cache and failures < len(queries):
            await self._cache.put(key, evidence)
        return evidence
