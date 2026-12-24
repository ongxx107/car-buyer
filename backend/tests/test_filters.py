import pytest

from app.listings.filters import (
    RELAX_STEPS,
    SearchFilters,
    build_where,
    describe,
    normalize,
    relax,
    without,
)


def test_no_filters_matches_everything():
    assert build_where(SearchFilters()) == ("TRUE", {})


def test_values_are_bound_parameters_never_sql_text():
    hostile = "x'; DROP TABLE listings; --"
    where, params = build_where(SearchFilters(makes=[hostile], cities=[hostile]))

    assert "DROP" not in where
    assert where == "lower(make) = ANY(%(makes)s) AND lower(city) = ANY(%(cities)s)"
    assert params == {"makes": [hostile.lower()], "cities": [hostile.lower()]}


def test_every_filter_field_produces_a_clause():
    filters = SearchFilters(
        makes=["BMW"], models=["X1"], body_types=["suv"], fuel_types=["diesel"],
        transmission="automatic", drivetrain="awd", price_min_eur=1, price_max_eur=2,
        year_min=2018, year_max=2022, mileage_max_km=9, power_min_kw=100, seats_min=5,
        electric_range_min_km=300, features=["tow_bar"], seller_type="dealer",
        accident_free_only=True, owners_max=2, cities=["Munich"],
    )  # fmt: skip
    where, params = build_where(filters)

    constrained = set(SearchFilters.model_fields) - {"sort_by"}
    assert where.count(" AND ") == len(constrained) - 1
    assert "features @> %(features)s::text[]" in where
    assert len(params) == len(constrained) - 1  # accident_free takes no parameter


def test_normalize_maps_spellings_to_the_inventory(facets):
    filters = SearchFilters(makes=["vw", "bmw"], models=["golf"], cities=["München"])
    cleaned, notes = normalize(filters, facets)

    assert cleaned.makes == ["Volkswagen", "BMW"]
    assert cleaned.models == ["Golf"]
    assert cleaned.cities == ["Munich"]
    assert notes == []


def test_normalize_keeps_unknown_brands_so_the_search_stays_honest(facets):
    cleaned, notes = normalize(SearchFilters(makes=["Ferrari"]), facets)

    assert cleaned.makes == ["Ferrari"]
    assert notes == ["Ferrari is not a brand in this inventory"]


def test_normalize_repairs_impossible_ranges(facets):
    filters = SearchFilters(
        price_min_eur=30_000, price_max_eur=10_000, year_min=1492, mileage_max_km=-5, seats_min=40
    )
    cleaned, notes = normalize(filters, facets)

    assert (cleaned.price_min_eur, cleaned.price_max_eur) == (10_000, 30_000)
    assert cleaned.year_min is None
    assert cleaned.mileage_max_km is None
    assert cleaned.seats_min == 9
    assert notes == ["Swapped the minimum and maximum price"]


def test_relaxation_gives_up_location_first_and_budget_late():
    filters = SearchFilters(cities=["Munich"], price_max_eur=20_000, mileage_max_km=50_000)
    order = []
    used: set[str] = set()
    while step := relax(filters, used):
        filters, key, _ = step
        used.add(key)
        order.append(key)

    assert order == ["cities", "mileage_max_km", "price_max_eur"]
    assert filters.price_max_eur == 22_000
    assert filters.mileage_max_km == 65_000


@pytest.mark.parametrize(
    "field",
    ["transmission", "fuel_types", "body_types", "seats_min", "makes", "accident_free_only"],
)
def test_dealbreakers_are_never_relaxed(field):
    assert field not in {step.key for step in RELAX_STEPS}


def test_relaxation_always_terminates():
    filters = SearchFilters(
        makes=["Porsche"], models=["Macan"], cities=["Munich"], features=["tow_bar"],
        seller_type="dealer", owners_max=1, electric_range_min_km=400, power_min_kw=200,
        drivetrain="awd", mileage_max_km=10_000, year_min=2024, price_max_eur=5_000,
    )  # fmt: skip
    used: set[str] = set()
    steps = 0
    while step := relax(filters, used):
        filters, key, note = step
        used.add(key)
        steps += 1
        assert note
    assert steps == len(RELAX_STEPS)


def test_describe_and_without_agree_on_keys():
    filters = SearchFilters(body_types=["suv"], price_max_eur=25_000, features=["tow_bar"])
    chips = describe(filters)

    assert [chip.label for chip in chips] == ["SUV", "up to €25,000", "tow bar"]
    for chip in chips:
        assert describe(without(filters, chip.key)) != chips
    assert describe(SearchFilters()) == []
    assert SearchFilters().is_unconstrained()


def test_without_removes_exactly_what_the_chip_describes():
    filters = SearchFilters(
        makes=["BMW"], models=["X1"], body_types=["suv"], fuel_types=["diesel"],
        transmission="automatic", drivetrain="awd", price_min_eur=10_000, price_max_eur=12_000,
        year_min=2019, year_max=2021, mileage_max_km=90_000, power_min_kw=100, seats_min=5,
        electric_range_min_km=300, features=["tow_bar", "heat_pump"], seller_type="dealer",
        accident_free_only=True, owners_max=2, cities=["Munich"],
    )  # fmt: skip
    chips = describe(filters)
    assert {"€10,000 – €12,000", "built 2019–2021"} <= {chip.label for chip in chips}

    # Removing a chip leaves the other chips as they were and nothing of the removed one.
    for key in {chip.key for chip in chips}:
        assert describe(without(filters, key)) == [chip for chip in chips if chip.key != key]


@pytest.mark.parametrize(
    ("filters", "label"),
    [
        (SearchFilters(price_min_eur=10_000, price_max_eur=12_000), "€10,000 – €12,000"),
        (SearchFilters(price_max_eur=12_000), "up to €12,000"),
        (SearchFilters(price_min_eur=10_000), "from €10,000"),
        (SearchFilters(year_min=2019, year_max=2021), "built 2019–2021"),
        (SearchFilters(year_min=2019), "2019 or newer"),
        (SearchFilters(year_max=2021), "2021 or older"),
    ],
)
def test_without_a_range_chip_removes_both_ends(filters, label):
    (chip,) = describe(filters)

    assert chip.label == label
    assert without(filters, chip.key) == SearchFilters()
