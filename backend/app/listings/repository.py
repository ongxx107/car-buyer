"""Listing sources.

`ListingSource` plays the role of the original notebook's `WebsiteInterface`: one
adapter per place listings can come from. This project ships a PostgreSQL-backed
inventory; a marketplace API or scraper would be another subclass.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass

from psycopg_pool import AsyncConnectionPool

from app.listings.filters import ORDER_BY, SearchFilters, build_where
from app.listings.models import Facets, Listing, MarketContext


@dataclass(frozen=True)
class SearchResult:
    listings: list[Listing]
    total: int


class ListingSource(ABC):
    name: str

    @abstractmethod
    async def facets(self) -> Facets:
        """Describe what the source contains (brands, models, cities, ranges)."""

    @abstractmethod
    async def search(self, filters: SearchFilters, limit: int) -> SearchResult:
        """Return the best `limit` matches and the total number of matches."""

    @abstractmethod
    async def count(self, filters: SearchFilters) -> int:
        """Number of listings matching the filters."""

    @abstractmethod
    async def get(self, listing_id: str) -> Listing | None:
        """Fetch one listing by id."""

    @abstractmethod
    async def market_context(self, listing: Listing) -> MarketContext:
        """Compare a listing with similar cars (same model and fuel, close in age)."""


# "Best match" ranks by value *within the matching set*: each listing gets its
# percentile for price, mileage and age among the other matches, so the ordering
# adapts to whatever the buyer filtered down to.
_SEARCH_SQL = """
WITH matched AS (
    SELECT * FROM listings WHERE {where}
),
scored AS (
    SELECT *,
           count(*) OVER () AS total_matches,
           0.40 * percent_rank() OVER (ORDER BY price_eur)
         + 0.30 * percent_rank() OVER (ORDER BY mileage_km)
         + 0.30 * percent_rank() OVER (ORDER BY year DESC) AS value_score
    FROM matched
)
SELECT * FROM scored ORDER BY {order_by} LIMIT %(limit)s
"""

_MARKET_SQL = """
SELECT count(*) AS comparable_count,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY price_eur))::int AS median_price_eur,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY mileage_km))::int AS median_mileage_km,
       min(price_eur) AS min_price_eur,
       max(price_eur) AS max_price_eur
FROM listings
WHERE make = %(make)s
  AND model = %(model)s
  AND fuel_type = %(fuel_type)s
  AND year BETWEEN %(year)s - 2 AND %(year)s + 2
  AND id <> %(id)s
"""

_FACETS_SQL = """
SELECT (SELECT count(*) FROM listings) AS total,
       (SELECT coalesce(jsonb_object_agg(make, models), '{}'::jsonb)
          FROM (SELECT make, jsonb_agg(DISTINCT model) AS models
                  FROM listings GROUP BY make) AS per_make) AS makes,
       (SELECT coalesce(array_agg(DISTINCT city ORDER BY city), '{}') FROM listings) AS cities,
       (SELECT coalesce(min(price_eur), 0) FROM listings) AS price_min_eur,
       (SELECT coalesce(max(price_eur), 0) FROM listings) AS price_max_eur,
       (SELECT coalesce(min(year), 0) FROM listings) AS year_min,
       (SELECT coalesce(max(year), 0) FROM listings) AS year_max
"""


class PostgresInventory(ListingSource):
    name = "inventory"

    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool
        self._facets: Facets | None = None

    async def facets(self) -> Facets:
        # The demo inventory only changes when it is re-seeded, so one read is enough.
        if self._facets is None:
            async with self._pool.connection() as conn:
                row = await (await conn.execute(_FACETS_SQL)).fetchone()
            assert row is not None
            row["makes"] = {make: sorted(models) for make, models in sorted(row["makes"].items())}
            self._facets = Facets.model_validate(row)
        return self._facets

    def invalidate_facets(self) -> None:
        self._facets = None

    async def search(self, filters: SearchFilters, limit: int) -> SearchResult:
        where, params = build_where(filters)
        sql = _SEARCH_SQL.format(where=where, order_by=ORDER_BY[filters.sort_by])
        async with self._pool.connection() as conn:
            rows = await (await conn.execute(sql, {**params, "limit": limit})).fetchall()
        total = rows[0]["total_matches"] if rows else 0
        return SearchResult(listings=[Listing.model_validate(r) for r in rows], total=total)

    async def count(self, filters: SearchFilters) -> int:
        where, params = build_where(filters)
        async with self._pool.connection() as conn:
            row = await (
                await conn.execute(f"SELECT count(*) AS n FROM listings WHERE {where}", params)
            ).fetchone()
        return row["n"] if row else 0

    async def get(self, listing_id: str) -> Listing | None:
        async with self._pool.connection() as conn:
            row = await (
                await conn.execute("SELECT * FROM listings WHERE id = %s", (listing_id,))
            ).fetchone()
        return Listing.model_validate(row) if row else None

    async def market_context(self, listing: Listing) -> MarketContext:
        params = {
            "make": listing.make,
            "model": listing.model,
            "fuel_type": listing.fuel_type,
            "year": listing.year,
            "id": listing.id,
        }
        async with self._pool.connection() as conn:
            row = await (await conn.execute(_MARKET_SQL, params)).fetchone()
        return MarketContext.model_validate(row)
