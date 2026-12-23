"""Test doubles for the agent's dependencies."""

from collections.abc import Callable
from typing import Any

from app.agent.brain import BrainError
from app.agent.schemas import Evidence
from app.api.dto import SessionSummary
from app.listings.filters import SearchFilters
from app.listings.models import Facets, Listing, MarketContext
from app.listings.repository import ListingSource, SearchResult
from app.research import SearchHit


def facets_of(listings: list[Listing]) -> Facets:
    makes: dict[str, set[str]] = {}
    for listing in listings:
        makes.setdefault(listing.make, set()).add(listing.model)
    return Facets(
        total=len(listings),
        makes={make: sorted(models) for make, models in sorted(makes.items())},
        cities=sorted({listing.city for listing in listings}),
        price_min_eur=min(listing.price_eur for listing in listings),
        price_max_eur=max(listing.price_eur for listing in listings),
        year_min=min(listing.year for listing in listings),
        year_max=max(listing.year for listing in listings),
    )


class FakeSource(ListingSource):
    """Returns whatever `matcher` says matches; records every search it receives."""

    name = "fake"

    def __init__(
        self,
        listings: list[Listing],
        matcher: Callable[[SearchFilters], list[Listing]] | None = None,
    ) -> None:
        self.listings = listings
        self.matcher = matcher or (lambda filters: listings)
        self.searches: list[SearchFilters] = []

    async def facets(self) -> Facets:
        return facets_of(self.listings)

    async def search(self, filters: SearchFilters, limit: int) -> SearchResult:
        self.searches.append(filters)
        found = self.matcher(filters)
        return SearchResult(listings=found[:limit], total=len(found))

    async def count(self, filters: SearchFilters) -> int:
        return len(self.matcher(filters))

    async def get(self, listing_id: str) -> Listing | None:
        return next((item for item in self.listings if item.id == listing_id), None)

    async def market_context(self, listing: Listing) -> MarketContext:
        return MarketContext(comparable_count=0)


class ScriptedBrain:
    """Replays prepared answers; any step named in `fail` raises BrainError."""

    name = "scripted"

    def __init__(
        self,
        *,
        decisions: list | None = None,
        filters: Any = None,
        ranking: Any = None,
        report: Any = None,
        fail: tuple[str, ...] = (),
    ) -> None:
        self.decisions = list(decisions or [])
        self.filters = filters
        self.ranking = ranking
        self.report_value = report
        self.fail = fail
        self.calls: list[tuple[str, Any]] = []

    def _record(self, step: str, ctx: Any) -> None:
        self.calls.append((step, ctx))
        if step in self.fail:
            raise BrainError("scripted failure")

    async def decide(self, ctx):
        self._record("decide", ctx)
        return self.decisions.pop(0)

    async def extract_filters(self, ctx):
        self._record("extract_filters", ctx)
        return self.filters

    async def rank(self, ctx):
        self._record("rank", ctx)
        return self.ranking(ctx) if callable(self.ranking) else self.ranking

    async def report(self, ctx):
        self._record("report", ctx)
        return self.report_value


class FakeSearch:
    def __init__(self, hits: list[SearchHit] | None = None, error: Exception | None = None):
        self.hits = hits or []
        self.error = error
        self.queries: list[str] = []

    async def search(self, query: str, max_results: int) -> list[SearchHit]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return self.hits[:max_results]


class MemoryCache:
    def __init__(self) -> None:
        self.store: dict[str, list[Evidence]] = {}

    async def get(self, key: str) -> list[Evidence] | None:
        return self.store.get(key)

    async def put(self, key: str, evidence: list[Evidence]) -> None:
        self.store[key] = evidence


class MemorySessionStore:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    async def create(self, session_id: str) -> None:
        self.rows[session_id] = {"title": None, "status": "active"}

    async def exists(self, session_id: str) -> bool:
        return session_id in self.rows

    async def touch(self, session_id, *, title=None, status=None) -> None:
        row = self.rows[session_id]
        row["title"] = row["title"] or title
        row["status"] = status or row["status"]

    async def recent(self, limit: int) -> list[SessionSummary]:
        return []
