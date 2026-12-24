"""Search filters: the typed object the agent produces instead of a raw URL or SQL.

The model fills in a filter object; everything that touches the database is built
here from whitelisted fragments and bound parameters.
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date

from pydantic import BaseModel, ConfigDict, Field

from app.listings.models import (
    BODY_LABELS,
    DRIVETRAIN_LABELS,
    FEATURE_LABELS,
    FUEL_LABELS,
    BodyType,
    Drivetrain,
    Facets,
    Feature,
    FuelType,
    SellerType,
    SortBy,
    Transmission,
    eur,
    km,
)


class SearchFilters(BaseModel):
    """Every field is optional; an unset field places no constraint on the search."""

    model_config = ConfigDict(extra="ignore")

    makes: list[str] = Field(default_factory=list)
    models: list[str] = Field(default_factory=list)
    body_types: list[BodyType] = Field(default_factory=list)
    fuel_types: list[FuelType] = Field(default_factory=list)
    transmission: Transmission | None = None
    drivetrain: Drivetrain | None = None
    price_min_eur: int | None = None
    price_max_eur: int | None = None
    year_min: int | None = None
    year_max: int | None = None
    mileage_max_km: int | None = None
    power_min_kw: int | None = None
    seats_min: int | None = None
    electric_range_min_km: int | None = None
    features: list[Feature] = Field(default_factory=list)
    seller_type: SellerType | None = None
    accident_free_only: bool = False
    owners_max: int | None = None
    cities: list[str] = Field(default_factory=list)
    sort_by: SortBy = "best_match"

    def is_unconstrained(self) -> bool:
        return not describe(self)


# --------------------------------------------------------------------------- SQL

ORDER_BY: dict[str, str] = {
    "best_match": "value_score ASC, id",
    "price_asc": "price_eur ASC, id",
    "price_desc": "price_eur DESC, id",
    "mileage_asc": "mileage_km ASC, id",
    "year_desc": "year DESC, mileage_km ASC, id",
    "newest_listed": "listed_at DESC, id",
}


def build_where(f: SearchFilters) -> tuple[str, dict[str, object]]:
    """Compile filters to a WHERE clause with named parameters.

    Only the clause skeletons below ever reach the SQL text; every value the
    model produced is passed as a bound parameter.
    """
    clauses: list[str] = []
    params: dict[str, object] = {}

    def add(clause: str, **values: object) -> None:
        clauses.append(clause)
        params.update(values)

    if f.makes:
        add("lower(make) = ANY(%(makes)s)", makes=[m.lower() for m in f.makes])
    if f.models:
        add("lower(model) = ANY(%(models)s)", models=[m.lower() for m in f.models])
    if f.body_types:
        add("body_type = ANY(%(body_types)s)", body_types=list(f.body_types))
    if f.fuel_types:
        add("fuel_type = ANY(%(fuel_types)s)", fuel_types=list(f.fuel_types))
    if f.transmission:
        add("transmission = %(transmission)s", transmission=f.transmission)
    if f.drivetrain:
        add("drivetrain = %(drivetrain)s", drivetrain=f.drivetrain)
    if f.price_min_eur is not None:
        add("price_eur >= %(price_min)s", price_min=f.price_min_eur)
    if f.price_max_eur is not None:
        add("price_eur <= %(price_max)s", price_max=f.price_max_eur)
    if f.year_min is not None:
        add("year >= %(year_min)s", year_min=f.year_min)
    if f.year_max is not None:
        add("year <= %(year_max)s", year_max=f.year_max)
    if f.mileage_max_km is not None:
        add("mileage_km <= %(mileage_max)s", mileage_max=f.mileage_max_km)
    if f.power_min_kw is not None:
        add("power_kw >= %(power_min)s", power_min=f.power_min_kw)
    if f.seats_min is not None:
        add("seats >= %(seats_min)s", seats_min=f.seats_min)
    if f.electric_range_min_km is not None:
        add("electric_range_km >= %(range_min)s", range_min=f.electric_range_min_km)
    if f.features:
        add("features @> %(features)s::text[]", features=list(f.features))
    if f.seller_type:
        add("seller_type = %(seller_type)s", seller_type=f.seller_type)
    if f.accident_free_only:
        clauses.append("accident_free")
    if f.owners_max is not None:
        add("owners <= %(owners_max)s", owners_max=f.owners_max)
    if f.cities:
        add("lower(city) = ANY(%(cities)s)", cities=[c.lower() for c in f.cities])

    return (" AND ".join(clauses) or "TRUE"), params


# ---------------------------------------------------------------- normalisation

MAKE_ALIASES: dict[str, str] = {
    "vw": "Volkswagen",
    "volkswagon": "Volkswagen",
    "mercedes": "Mercedes-Benz",
    "mercedes benz": "Mercedes-Benz",
    "benz": "Mercedes-Benz",
    "merc": "Mercedes-Benz",
    "škoda": "Skoda",
    "citroen": "Citroën",
    "bmw mini": "MINI",
}
CITY_ALIASES: dict[str, str] = {
    "münchen": "Munich",
    "muenchen": "Munich",
    "köln": "Cologne",
    "koeln": "Cologne",
    "nürnberg": "Nuremberg",
    "nuernberg": "Nuremberg",
    "frankfurt am main": "Frankfurt",
    "hannover": "Hanover",
    "düsseldorf": "Dusseldorf",
    "duesseldorf": "Dusseldorf",
}


def normalize(filters: SearchFilters, facets: Facets) -> tuple[SearchFilters, list[str]]:
    """Reconcile model-produced filters with what the inventory actually contains.

    Known values are mapped to their canonical spelling. Unknown brands and models
    are kept on purpose: silently dropping them would widen the search and show the
    buyer cars they did not ask for. Impossible numeric ranges are repaired.
    Returns the cleaned filters plus human-readable notes about what changed.
    """
    notes: list[str] = []
    known_makes = {make.lower(): make for make in facets.makes}

    makes: list[str] = []
    for raw in filters.makes:
        key = raw.strip().lower()
        canonical = known_makes.get(key) or MAKE_ALIASES.get(key)
        if canonical is None:
            notes.append(f"{raw.strip()} is not a brand in this inventory")
            canonical = raw.strip()
        if canonical not in makes:
            makes.append(canonical)

    # Models are matched within the requested makes when there are any.
    scope = [m for m in makes if m in facets.makes] or list(facets.makes)
    known_models = {model.lower(): model for make in scope for model in facets.makes[make]}
    models: list[str] = []
    for raw in filters.models:
        key = raw.strip().lower()
        if key in known_models:
            matches = [known_models[key]]
        else:
            # "Golf" should also find "Golf Variant" when there is no exact entry.
            matches = [model for low, model in known_models.items() if key and key in low]
        if not matches:
            notes.append(f"{raw.strip()} is not a model in this inventory")
            matches = [raw.strip()]
        models += [m for m in matches if m not in models]

    known_cities = {city.lower(): city for city in facets.cities}
    cities: list[str] = []
    for raw in filters.cities:
        key = raw.strip().lower()
        canonical = known_cities.get(key) or CITY_ALIASES.get(key)
        if canonical is None:
            notes.append(f"No listings are located in {raw.strip()}")
            canonical = raw.strip()
        if canonical not in cities:
            cities.append(canonical)

    def positive(value: int | None) -> int | None:
        return value if value is not None and value > 0 else None

    price_min, price_max = positive(filters.price_min_eur), positive(filters.price_max_eur)
    if price_min and price_max and price_min > price_max:
        price_min, price_max = price_max, price_min
        notes.append("Swapped the minimum and maximum price")

    this_year = date.today().year

    def plausible_year(value: int | None) -> int | None:
        return value if value is not None and 1990 <= value <= this_year + 1 else None

    year_min, year_max = plausible_year(filters.year_min), plausible_year(filters.year_max)
    if year_min and year_max and year_min > year_max:
        year_min, year_max = year_max, year_min

    seats_min = positive(filters.seats_min)
    cleaned = filters.model_copy(
        update={
            "makes": makes,
            "models": models,
            "cities": cities,
            "body_types": list(dict.fromkeys(filters.body_types)),
            "fuel_types": list(dict.fromkeys(filters.fuel_types)),
            "features": list(dict.fromkeys(filters.features)),
            "price_min_eur": price_min,
            "price_max_eur": price_max,
            "year_min": year_min,
            "year_max": year_max,
            "mileage_max_km": positive(filters.mileage_max_km),
            "power_min_kw": positive(filters.power_min_kw),
            "seats_min": min(seats_min, 9) if seats_min else None,
            "electric_range_min_km": positive(filters.electric_range_min_km),
            "owners_max": positive(filters.owners_max),
        }
    )
    return cleaned, notes


# ------------------------------------------------------------------- relaxation


@dataclass(frozen=True)
class RelaxStep:
    key: str
    applies: Callable[[SearchFilters], bool]
    apply: Callable[[SearchFilters], tuple[SearchFilters, str]]


def _drop(field: str, note: Callable[[SearchFilters], str], empty: object = None) -> RelaxStep:
    return RelaxStep(
        key=field,
        applies=lambda f: bool(getattr(f, field)),
        apply=lambda f: (f.model_copy(update={field: empty}), note(f)),
    )


def _widen_mileage(f: SearchFilters) -> tuple[SearchFilters, str]:
    assert f.mileage_max_km is not None
    widened = round(f.mileage_max_km * 1.3, -3)
    return (
        f.model_copy(update={"mileage_max_km": int(widened)}),
        f"raised the mileage limit from {km(f.mileage_max_km)} to {km(widened)}",
    )


def _widen_year(f: SearchFilters) -> tuple[SearchFilters, str]:
    assert f.year_min is not None
    return (
        f.model_copy(update={"year_min": f.year_min - 2}),
        f"allowed cars from {f.year_min - 2} instead of {f.year_min}",
    )


def _widen_budget(f: SearchFilters) -> tuple[SearchFilters, str]:
    assert f.price_max_eur is not None
    widened = int(round(f.price_max_eur * 1.1, -2))
    return (
        f.model_copy(update={"price_max_eur": widened}),
        f"looked up to {eur(widened)}, 10% above your {eur(f.price_max_eur)} budget",
    )


# Ordered from "least painful to give up" to "last resort". Gearbox, fuel, body type,
# seat count, brand and accident history are never relaxed: those are the constraints
# a buyer cannot bend, so an empty result is the honest answer.
RELAX_STEPS: tuple[RelaxStep, ...] = (
    _drop("cities", lambda f: f"searched all of Germany, not only {_join(f.cities)}", []),
    _drop(
        "features",
        lambda f: (
            f"dropped the required equipment ({_join(FEATURE_LABELS[x] for x in f.features)})"
        ),
        [],
    ),
    _drop("seller_type", lambda f: f"included sellers other than {f.seller_type}s"),
    _drop("owners_max", lambda f: "ignored the limit on previous owners"),
    _drop(
        "electric_range_min_km",
        lambda f: f"dropped the minimum range of {km(f.electric_range_min_km or 0)}",
    ),
    _drop("power_min_kw", lambda f: f"dropped the minimum power of {f.power_min_kw} kW"),
    _drop(
        "drivetrain",
        lambda f: (
            f"no longer required {DRIVETRAIN_LABELS.get(f.drivetrain or '', 'that drivetrain')}"
        ),
    ),
    RelaxStep("mileage_max_km", lambda f: f.mileage_max_km is not None, _widen_mileage),
    RelaxStep("year_min", lambda f: f.year_min is not None, _widen_year),
    RelaxStep("price_max_eur", lambda f: f.price_max_eur is not None, _widen_budget),
    _drop("models", lambda f: f"included other models than the {_join(f.models)}", []),
)


def relax(filters: SearchFilters, used: set[str]) -> tuple[SearchFilters, str, str] | None:
    """Loosen one constraint. Returns (filters, step key, note), or None when exhausted.

    Each step runs at most once per search, so the loop in the graph is bounded.
    """
    for step in RELAX_STEPS:
        if step.key not in used and step.applies(filters):
            relaxed, note = step.apply(filters)
            return relaxed, step.key, note
    return None


# The (minimum, maximum) fields of each range. A range is shown as one chip, so both
# ends belong to that chip.
RANGES: tuple[tuple[str, str], ...] = (
    ("price_min_eur", "price_max_eur"),
    ("year_min", "year_max"),
)


def without(filters: SearchFilters, key: str) -> SearchFilters:
    """Copy of the filters without what the chip `key` describes (for "what if" counts).

    The count is shown next to the chip's label, so everything the label names has
    to go: a range chip removes its minimum and its maximum.
    """
    fields = next((ends for ends in RANGES if key in ends), (key,))
    defaults = {
        field: SearchFilters.model_fields[field].get_default(call_default_factory=True)
        for field in fields
    }
    return filters.model_copy(update=defaults)


# ------------------------------------------------------------------ description


class FilterChip(BaseModel):
    key: str
    label: str


def _join(items: Iterable[object], conjunction: str = "or") -> str:
    values = [str(i) for i in items]
    if len(values) <= 1:
        return "".join(values)
    return f"{', '.join(values[:-1])} {conjunction} {values[-1]}"


def describe(f: SearchFilters) -> list[FilterChip]:
    """Human-readable view of the active constraints, one chip per filter field."""
    chips: list[FilterChip] = []

    def chip(key: str, label: str) -> None:
        chips.append(FilterChip(key=key, label=label))

    if f.makes:
        chip("makes", _join(f.makes))
    if f.models:
        chip("models", _join(f.models))
    if f.body_types:
        chip("body_types", _join(BODY_LABELS[b] for b in f.body_types))
    if f.fuel_types:
        chip("fuel_types", _join(FUEL_LABELS[x] for x in f.fuel_types))
    if f.transmission:
        chip("transmission", f"{f.transmission} gearbox")
    if f.drivetrain:
        chip("drivetrain", DRIVETRAIN_LABELS[f.drivetrain])
    if f.price_min_eur is not None and f.price_max_eur is not None:
        chip("price_max_eur", f"{eur(f.price_min_eur)} – {eur(f.price_max_eur)}")
    elif f.price_max_eur is not None:
        chip("price_max_eur", f"up to {eur(f.price_max_eur)}")
    elif f.price_min_eur is not None:
        chip("price_min_eur", f"from {eur(f.price_min_eur)}")
    if f.year_min is not None and f.year_max is not None:
        chip("year_min", f"built {f.year_min}–{f.year_max}")
    elif f.year_min is not None:
        chip("year_min", f"{f.year_min} or newer")
    elif f.year_max is not None:
        chip("year_max", f"{f.year_max} or older")
    if f.mileage_max_km is not None:
        chip("mileage_max_km", f"under {km(f.mileage_max_km)}")
    if f.power_min_kw is not None:
        chip("power_min_kw", f"at least {f.power_min_kw} kW")
    if f.seats_min is not None:
        chip("seats_min", f"{f.seats_min}+ seats")
    if f.electric_range_min_km is not None:
        chip("electric_range_min_km", f"{km(f.electric_range_min_km)}+ range")
    for feature in f.features:
        chip("features", FEATURE_LABELS[feature])
    if f.seller_type:
        chip("seller_type", f"{f.seller_type} seller")
    if f.accident_free_only:
        chip("accident_free_only", "accident-free")
    if f.owners_max is not None:
        chip("owners_max", f"max {f.owners_max} owner{'s' if f.owners_max != 1 else ''}")
    if f.cities:
        chip("cities", f"in {_join(f.cities)}")
    return chips
