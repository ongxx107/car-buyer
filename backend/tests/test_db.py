"""Integration tests against a real PostgreSQL server (skipped without TEST_DATABASE_URL)."""

import uuid

import pytest
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from app.agent.graph import build_graph
from app.agent.nodes import AgentDeps
from app.agent.offline import OfflineBrain
from app.agent.schemas import Evidence
from app.api.service import AgentService
from app.api.sessions import PostgresSessionStore
from app.db import run_migrations
from app.listings.filters import SearchFilters
from app.listings.repository import PostgresInventory
from app.research import PostgresResearchCache, Researcher
from app.seed.generator import generate_listings

pytestmark = pytest.mark.db


async def test_migrations_are_idempotent(db_pool):
    assert await run_migrations(db_pool) == []


async def test_facets_describe_the_seeded_inventory(db_pool):
    facets = await PostgresInventory(db_pool).facets()
    seeded = generate_listings(400)

    assert facets.total == 400
    assert set(facets.makes) == {listing.make for listing in seeded}
    assert facets.makes["Volkswagen"] == sorted(
        {listing.model for listing in seeded if listing.make == "Volkswagen"}
    )
    assert facets.price_min_eur == min(listing.price_eur for listing in seeded)


@pytest.mark.parametrize(
    ("filters", "matches"),
    [
        (SearchFilters(makes=["volkswagen"]), lambda c: c.make == "Volkswagen"),
        (SearchFilters(body_types=["suv", "van"]), lambda c: c.body_type in ("suv", "van")),
        (SearchFilters(fuel_types=["electric"], electric_range_min_km=450),
         lambda c: c.fuel_type == "electric" and (c.electric_range_km or 0) >= 450),
        (SearchFilters(price_min_eur=10_000, price_max_eur=20_000),
         lambda c: 10_000 <= c.price_eur <= 20_000),
        (SearchFilters(transmission="manual", year_min=2020, mileage_max_km=60_000),
         lambda c: c.transmission == "manual" and c.year >= 2020 and c.mileage_km <= 60_000),
        (SearchFilters(features=["tow_bar", "heated_seats"]),
         lambda c: {"tow_bar", "heated_seats"} <= set(c.features)),
        (SearchFilters(seats_min=7, accident_free_only=True, owners_max=2),
         lambda c: c.seats >= 7 and c.accident_free and c.owners <= 2),
        (SearchFilters(cities=["munich"], seller_type="dealer", drivetrain="awd", power_min_kw=140),
         lambda c: c.city == "Munich" and c.seller_type == "dealer"
         and c.drivetrain == "awd" and c.power_kw >= 140),
        (SearchFilters(makes=["Ferrari"]), lambda c: False),
    ],
)  # fmt: skip
async def test_sql_filters_match_the_same_listings_as_plain_python(db_pool, filters, matches):
    source = PostgresInventory(db_pool)
    expected = {listing.id for listing in generate_listings(400) if matches(listing)}

    result = await source.search(filters, limit=500)

    assert {listing.id for listing in result.listings} == expected
    assert result.total == len(expected) == await source.count(filters)


async def test_sort_orders_and_limit(db_pool):
    source = PostgresInventory(db_pool)

    cheapest = await source.search(SearchFilters(body_types=["suv"], sort_by="price_asc"), 5)
    prices = [listing.price_eur for listing in cheapest.listings]
    assert prices == sorted(prices) and len(prices) == 5 and cheapest.total > 5

    newest = await source.search(SearchFilters(sort_by="year_desc"), 10)
    years = [listing.year for listing in newest.listings]
    assert years == sorted(years, reverse=True)


def _beats(a, b) -> bool:
    """True when `a` is at least as good as `b` on price, mileage and age, and better on one."""
    no_worse = a.price_eur <= b.price_eur and a.mileage_km <= b.mileage_km and a.year >= b.year
    return no_worse and (a.price_eur, a.mileage_km, a.year) != (b.price_eur, b.mileage_km, b.year)


async def test_best_match_never_ranks_a_car_below_one_it_beats_on_every_count(db_pool):
    # Price, mileage and age pull against each other (new cars cost more), so the blended
    # score has no simple "cheapest first" property. What it must guarantee is this one.
    source = PostgresInventory(db_pool)
    cars = (await source.search(SearchFilters(body_types=["suv"]), limit=500)).listings
    assert len(cars) > 30

    for position, earlier in enumerate(cars):
        for later in cars[position + 1 :]:
            assert not _beats(later, earlier), (earlier.one_line(), later.one_line())


async def test_market_context_compares_same_model_and_fuel_within_two_years(db_pool):
    source = PostgresInventory(db_pool)
    seeded = generate_listings(400)
    car = max(
        seeded,
        key=lambda c: sum((o.model, o.fuel_type) == (c.model, c.fuel_type) for o in seeded),
    )
    peers = [
        other
        for other in seeded
        if (other.make, other.model, other.fuel_type) == (car.make, car.model, car.fuel_type)
        and abs(other.year - car.year) <= 2
        and other.id != car.id
    ]

    market = await source.market_context(car)

    assert market.comparable_count == len(peers) > 0
    assert market.min_price_eur == min(o.price_eur for o in peers)
    assert market.max_price_eur == max(o.price_eur for o in peers)


async def test_research_cache_round_trip(db_pool):
    cache = PostgresResearchCache(db_pool)
    key = f"test|{uuid.uuid4()}"
    evidence = [Evidence(n=1, title="T", url="https://example.org", snippet="S")]

    assert await cache.get(key) is None
    await cache.put(key, evidence)
    await cache.put(key, evidence)  # upsert
    assert await cache.get(key) == evidence
    assert await PostgresResearchCache(db_pool, ttl_days=0).get(key) is None


def _service(pool, checkpointer) -> AgentService:
    source = PostgresInventory(pool)
    deps = AgentDeps(OfflineBrain(source.facets), source, Researcher(None))
    return AgentService(build_graph(deps, checkpointer), PostgresSessionStore(pool))


async def _drain(events) -> list[tuple[str, dict]]:
    return [event async for event in events]


async def test_conversation_survives_a_restart(db_pool):
    checkpointer = AsyncPostgresSaver(db_pool)
    await checkpointer.setup()

    before = _service(db_pool, checkpointer)
    session = await before.create_session()
    events = await _drain(await before.begin_turn(session.id, "automatic SUV under 30k"))
    assert events[-1][0] == "done"

    # A second service with its own graph and checkpointer: nothing shared but the database.
    after = _service(db_pool, AsyncPostgresSaver(db_pool))
    restored = await after.snapshot(session.id)
    assert restored.status == "awaiting_user"
    assert restored.messages[-1].kind == "listings"
    assert "Gearbox: automatic" in restored.needs

    events = await _drain(await after.begin_turn(session.id, "tell me about number 1"))
    assert events[-1][1]["messages"][-1]["kind"] == "report"

    recent = await after.recent_sessions()
    assert (recent[0].id, recent[0].title) == (session.id, "automatic SUV under 30k")
