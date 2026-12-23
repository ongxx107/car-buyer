"""Deterministic generator for the synthetic demo inventory.

The same seed always yields the same listings (ids included), which keeps tests,
evals and screenshots reproducible.
"""

import random
from datetime import UTC, datetime, timedelta

from psycopg_pool import AsyncConnectionPool

from app.listings.models import Listing
from app.seed.catalog import (
    CATALOG,
    CITIES,
    COLORS,
    DEALER_SURNAMES,
    PREMIUM_MAKES,
    TRIMS,
    CarModel,
    Engine,
)

REFERENCE_DATE = datetime(2026, 12, 1, tzinfo=UTC)
REFERENCE_YEAR = REFERENCE_DATE.year

_ANNUAL_KM = {
    "petrol": 12_000,
    "diesel": 19_000,
    "hybrid": 13_000,
    "plug_in_hybrid": 14_000,
    "electric": 11_500,
}
_FUEL_PREMIUM = {
    "petrol": 1.0,
    "diesel": 1.04,
    "hybrid": 1.06,
    "plug_in_hybrid": 1.15,
    "electric": 1.0,
}
_DOORS = {
    "hatchback": 5,
    "sedan": 4,
    "estate": 5,
    "suv": 5,
    "coupe": 2,
    "convertible": 2,
    "van": 5,
}
# Chance that an entry-level car has the feature; each trim step adds 18 points.
_FEATURE_BASE = {
    "isofix": 0.90,
    "parking_sensors": 0.55,
    "carplay": 0.45,
    "led_headlights": 0.40,
    "heated_seats": 0.35,
    "lane_assist": 0.35,
    "navigation": 0.30,
    "rear_camera": 0.25,
    "keyless_entry": 0.20,
    "adaptive_cruise": 0.15,
    "tow_bar": 0.08,
    "leather_seats": 0.05,
    "panoramic_roof": 0.04,
}


def _pick_year(rng: random.Random, model: CarModel) -> int:
    first, last = model.years
    last = min(last, REFERENCE_YEAR)
    # Triangular towards recent years: used-car listings skew young.
    return round(rng.triangular(first, last, last - (last - first) * 0.25))


def _pick_transmission(rng: random.Random, model: CarModel, engine: Engine, year: int) -> str:
    if engine.fuel in ("electric", "hybrid", "plug_in_hybrid") or engine.kw >= 180:
        return "automatic"
    if "DSG" in engine.label:
        return "automatic"
    chance = 0.75 if model.make in PREMIUM_MAKES else 0.35
    if model.base_price < 22_000:
        chance = 0.18
    if year >= 2020:
        chance += 0.10
    return "automatic" if rng.random() < chance else "manual"


def _pick_features(rng: random.Random, model: CarModel, engine: Engine, trim: int) -> list[str]:
    features = []
    for feature, base in _FEATURE_BASE.items():
        chance = base + 0.18 * trim
        if feature == "tow_bar" and model.body in ("estate", "suv", "van"):
            chance += 0.15
        if feature == "isofix" and model.seats < 4:
            chance = 0.0
        if rng.random() < chance:
            features.append(feature)
    if engine.fuel == "electric" and rng.random() < 0.35 + 0.12 * trim:
        features.append("heat_pump")
    return sorted(features)


def _price(
    rng: random.Random,
    model: CarModel,
    engine: Engine,
    *,
    trim: int,
    age: int,
    mileage: int,
    accident_free: bool,
    owners: int,
) -> int:
    weakest = min(e.kw for e in model.engines)
    new_price = (
        model.base_price
        * (1 + 0.35 * (engine.kw / weakest - 1))
        * _FUEL_PREMIUM[engine.fuel]
        * (1 + 0.07 * trim)
    )
    value = new_price * 0.92 * 0.89**age
    expected_km = 3_000 + age * _ANNUAL_KM[engine.fuel]
    mileage_factor = 1 - 0.18 * (mileage / expected_km - 1)
    value *= min(1.15, max(0.75, mileage_factor))
    if not accident_free:
        value *= 0.88
    if owners > 2:
        value *= 0.96
    value *= rng.uniform(0.93, 1.07)
    # Used-car prices cluster just under round hundreds (17,990 rather than 18,000).
    return max(1_490, int(round(value, -2)) - 10)


def _description(rng: random.Random, listing: dict) -> str:
    parts = []
    if listing["owners"] == 1:
        parts.append("One-owner car with a complete service history.")
    else:
        parts.append(f"{listing['owners']} previous owners, service book available.")
    if listing["accident_free"]:
        parts.append("Accident-free.")
    else:
        parts.append("Professionally repaired accident damage, documented with invoices.")
    if listing["seller_type"] == "dealer":
        parts.append("Sold by a dealer with a fresh main inspection (HU) on handover.")
    else:
        parts.append("Private sale; the car can be inspected by appointment.")
    extras = [
        "Non-smoker vehicle.",
        "Always garaged.",
        "Winter tyres included.",
        "New brake pads fitted at the last service.",
        "Mostly driven on motorways.",
        "Second key available.",
    ]
    parts += rng.sample(extras, k=2)
    return " ".join(parts)


def generate_listings(count: int, seed: int = 42) -> list[Listing]:
    rng = random.Random(seed)
    colors, color_weights = zip(*COLORS, strict=True)
    listings: list[Listing] = []
    for index in range(1, count + 1):
        model = rng.choice(CATALOG)
        year = _pick_year(rng, model)
        engines = [e for e in model.engines if e.since is None or e.since <= year]
        engine = rng.choice(engines or list(model.engines))
        year = max(year, engine.since or year)
        age = REFERENCE_YEAR - year

        trim = rng.choices(range(4), weights=(30, 35, 22, 13))[0]
        trim_name = TRIMS[model.make][trim]
        transmission = _pick_transmission(rng, model, engine, year)

        if age == 0:
            mileage = rng.randint(10, 12_000)
        else:
            mileage = int(age * _ANNUAL_KM[engine.fuel] * rng.uniform(0.55, 1.5))
            mileage += rng.randint(0, 5_000)
        mileage = int(round(mileage, -2)) if mileage > 1_000 else mileage

        owners = 1 + sum(rng.random() < 0.13 for _ in range(age))
        owners = min(owners, 4)
        accident_free = rng.random() < 0.90
        seller_type = "dealer" if rng.random() < 0.70 else "private"
        city = rng.choice(CITIES)
        seller_name = (
            f"Autohaus {rng.choice(DEALER_SURNAMES)} {city}"
            if seller_type == "dealer"
            else "Private seller"
        )

        row: dict = {
            "id": f"inv-{index:05d}",
            "source": "inventory",
            "make": model.make,
            "model": model.model,
            "variant": f"{engine.label} {trim_name}",
            "year": year,
            "mileage_km": mileage,
            "fuel_type": engine.fuel,
            "transmission": transmission,
            "body_type": model.body,
            "drivetrain": engine.drivetrain,
            "power_kw": engine.kw,
            "seats": model.seats,
            "doors": model.doors or _DOORS[model.body],
            "color": rng.choices(colors, weights=color_weights)[0],
            "features": _pick_features(rng, model, engine, trim),
            "electric_range_km": engine.range_km,
            "owners": owners,
            "accident_free": accident_free,
            "seller_type": seller_type,
            "seller_name": seller_name,
            "city": city,
            "listed_at": REFERENCE_DATE - timedelta(hours=rng.randint(1, 60 * 24)),
        }
        row["price_eur"] = _price(
            rng,
            model,
            engine,
            trim=trim,
            age=age,
            mileage=mileage,
            accident_free=accident_free,
            owners=owners,
        )
        row["description"] = _description(rng, row)
        listings.append(Listing.model_validate(row))
    return listings


_COLUMNS = (
    "id", "source", "make", "model", "variant", "year", "price_eur", "mileage_km",
    "fuel_type", "transmission", "body_type", "drivetrain", "power_kw", "seats", "doors",
    "color", "features", "electric_range_km", "owners", "accident_free", "seller_type",
    "seller_name", "city", "description", "listed_at",
)  # fmt: skip

_INSERT_SQL = (
    f"INSERT INTO listings ({', '.join(_COLUMNS)}) "
    f"VALUES ({', '.join(f'%({c})s' for c in _COLUMNS)}) "
    "ON CONFLICT (id) DO NOTHING"
)


async def insert_listings(pool: AsyncConnectionPool, listings: list[Listing]) -> None:
    rows = [listing.model_dump(include=set(_COLUMNS)) for listing in listings]
    async with pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
        await cur.executemany(_INSERT_SQL, rows)


async def seed_if_empty(pool: AsyncConnectionPool, count: int) -> int:
    """Fill the inventory on first start. Returns how many listings were inserted."""
    async with pool.connection() as conn:
        row = await (await conn.execute("SELECT count(*) AS n FROM listings")).fetchone()
    if row and row["n"] > 0:
        return 0
    await insert_listings(pool, generate_listings(count))
    return count


async def reseed(pool: AsyncConnectionPool, count: int) -> int:
    async with pool.connection() as conn:
        await conn.execute("TRUNCATE listings")
    await insert_listings(pool, generate_listings(count))
    return count
