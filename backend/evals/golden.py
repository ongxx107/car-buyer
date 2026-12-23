"""Golden set: what a buyer says, and the search filters that should come out of it.

Each case lists the fields that must hold a specific value. Every other field has to
stay unset — a constraint the buyer never asked for is the worse kind of mistake,
because it silently hides cars from them. Fields named in `free` are judgement calls
and are not scored either way.

The set is deliberately not tuned to what the rule-based brain can do: the "soft",
"context" and "robustness" groups are there to show where rules stop working.
"""

from dataclasses import dataclass, field
from typing import Any

from app.listings.models import BODY_TYPES, FUEL_TYPES, Facets


@dataclass(frozen=True)
class Case:
    id: str
    group: str
    messages: tuple[str, ...]
    expect: dict[str, Any]
    free: frozenset[str] = field(default_factory=frozenset)


def build_cases(facets: Facets) -> list[Case]:
    def family(make: str, name: str) -> list[str]:
        """Every body style of a model the inventory holds ("Golf" and "Golf Variant")."""
        return [m for m in facets.makes[make] if m == name or m.startswith(f"{name} ")]

    def all_but(values: tuple[str, ...], *excluded: str) -> list[str]:
        return [value for value in values if value not in excluded]

    def case(id: str, group: str, *messages: str, free: tuple[str, ...] = (), **expect) -> Case:
        return Case(id, group, messages, expect, frozenset(free))

    return [
        # ---- explicit constraints -------------------------------------------------
        case("suv-budget", "explicit", "Automatic SUV under 30k",
             body_types=["suv"], transmission="automatic", price_max_eur=30_000),
        case("estate-diesel", "explicit", "diesel estate, manual, max 80,000 km, budget 18000",
             fuel_types=["diesel"], body_types=["estate"], transmission="manual",
             mileage_max_km=80_000, price_max_eur=18_000),
        case("ev-range", "explicit", "electric car with at least 400 km range, up to €35,000",
             fuel_types=["electric"], electric_range_min_km=400, price_max_eur=35_000),
        case("price-band", "explicit",
             "between 15k and 25k, less than 50,000 km, one owner, accident free",
             price_min_eur=15_000, price_max_eur=25_000, mileage_max_km=50_000,
             owners_max=1, accident_free_only=True),
        case("seven-seats", "explicit", "a 7 seater from a dealer for under €35,000",
             seats_min=7, seller_type="dealer", price_max_eur=35_000),
        case("power-awd", "explicit", "at least 150 hp, all-wheel drive, 2020 or newer",
             power_min_kw=110, drivetrain="awd", year_min=2020),
        case("phev-equipment", "explicit", "plug-in hybrid SUV with heated seats and a tow bar",
             fuel_types=["plug_in_hybrid"], body_types=["suv"],
             features=["heated_seats", "tow_bar"]),
        case("two-cities", "explicit", "in Berlin or Hamburg, manual, petrol",
             cities=["Berlin", "Hamburg"], transmission="manual", fuel_types=["petrol"]),
        case("max-age", "explicit", "no more than 5 years old, under 20k",
             year_min=2021, price_max_eur=20_000),

        # ---- brands and models ----------------------------------------------------
        case("golf", "models", "VW Golf, from 2019",
             makes=["Volkswagen"], models=family("Volkswagen", "Golf"), year_min=2019),
        case("octavia", "models", "Skoda Octavia under 20k",
             makes=["Skoda"], models=family("Skoda", "Octavia"), price_max_eur=20_000),
        case("two-models", "models", "BMW 3 Series or Audi A4, diesel, automatic",
             makes=["Audi", "BMW"], models=family("BMW", "3 Series") + family("Audi", "A4"),
             fuel_types=["diesel"], transmission="automatic"),
        case("model-3", "models", "something like a Tesla Model 3",
             makes=["Tesla"], models=["Model 3"], free=("fuel_types",)),
        case("c-class", "models", "Mercedes C-Class, max 60000 km",
             makes=["Mercedes-Benz"], models=family("Mercedes-Benz", "C-Class"),
             mileage_max_km=60_000),
        case("cheapest-corolla", "models", "the cheapest Toyota Corolla you have",
             makes=["Toyota"], models=family("Toyota", "Corolla"), sort_by="price_asc"),
        case("unknown-brand", "models", "a Lada Niva under 10000",
             makes=["Lada"], price_max_eur=10_000, free=("models",)),

        # ---- negation -------------------------------------------------------------
        case("not-diesel", "negation", "not a diesel, max 15.000 €",
             fuel_types=all_but(FUEL_TYPES, "diesel"), price_max_eur=15_000),
        case("no-suv", "negation", "no SUVs please, under 12k",
             body_types=all_but(BODY_TYPES, "suv"), price_max_eur=12_000),
        case("no-automatic", "negation", "I don't want an automatic", transmission="manual"),
        case("anything-but-ev", "negation", "anything but electric, and it has to be automatic",
             fuel_types=all_but(FUEL_TYPES, "electric"), transmission="automatic"),

        # ---- words that look like constraints but are not --------------------------
        case("vague", "traps", "a reliable car for commuting"),
        case("heated-seats", "traps", "it must have heated seats", features=["heated_seats"]),
        case("mini-budget", "traps", "I only have a mini budget of 5000", price_max_eur=5_000),
        case("focus", "traps", "I want to focus on low running costs, max 12000 euros",
             price_max_eur=12_000, free=("fuel_types", "body_types")),
        case("colour", "traps", "SUV under 30k, red would be nice",
             body_types=["suv"], price_max_eur=30_000),

        # ---- context: what was said about other cars is not a wish -----------------
        case("previous-car", "context",
             "my last car was a diesel Passat, this time I want a petrol hatchback under 15k",
             fuel_types=["petrol"], body_types=["hatchback"], price_max_eur=15_000),
        case("neighbour", "context",
             "my neighbour drives a Tesla but I'd rather have a hybrid estate for under 30000",
             fuel_types=["hybrid"], body_types=["estate"], price_max_eur=30_000),

        # ---- soft preferences must not become hard filters -------------------------
        case("ideally-hybrid", "soft", "automatic, under 20000, ideally a hybrid but not a must",
             transmission="automatic", price_max_eur=20_000),
        case("prefer-dealer", "soft", "under 25k, preferably from a dealer but private is fine too",
             price_max_eur=25_000),
        case("nice-to-have", "soft", "estate under 22000, a panoramic roof would be a bonus",
             body_types=["estate"], price_max_eur=22_000),

        # ---- several turns ---------------------------------------------------------
        case("widen-fuel", "multi-turn",
             "petrol hatchback under 15000", "actually diesel is fine too",
             fuel_types=["petrol", "diesel"], body_types=["hatchback"], price_max_eur=15_000),
        case("raise-budget", "multi-turn", "SUV under 30000", "raise the budget to 40000",
             body_types=["suv"], price_max_eur=40_000),
        case("drop-budget", "multi-turn",
             "automatic diesel SUV in Munich under 20000", "forget the budget",
             transmission="automatic", fuel_types=["diesel"], body_types=["suv"],
             cities=["Munich"]),
        case("replace", "multi-turn", "electric SUV", "actually make it a hybrid estate",
             fuel_types=["hybrid"], body_types=["estate"]),
        case("drop-brand", "multi-turn",
             "VW Golf under 15k", "any brand is fine, as long as it is a hatchback",
             price_max_eur=15_000, body_types=["hatchback"]),
        case("add-seats", "multi-turn",
             "family car under 25k", "we have three kids, so we need 7 seats",
             price_max_eur=25_000, seats_min=7, free=("body_types",)),

        # ---- typos, other languages, numbers in words ------------------------------
        case("typo", "robustness", "automtic estate under 20000 euro",
             transmission="automatic", body_types=["estate"], price_max_eur=20_000),
        case("german", "robustness", "Kombi bis 15.000 €, Automatik, höchstens 80.000 km",
             body_types=["estate"], price_max_eur=15_000, transmission="automatic",
             mileage_max_km=80_000),
        case("number-words", "robustness", "I'd spend twenty grand tops, and it must be automatic",
             price_max_eur=20_000, transmission="automatic"),
    ]  # fmt: skip
