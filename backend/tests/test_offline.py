import pytest

from app.agent.offline import (
    OfflineBrain,
    find_listing_reference,
    merge_preferences,
    needs_from_filters,
    parse_preferences,
)
from app.agent.schemas import TurnContext
from tests.conftest import TODAY


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "A family SUV, automatic, under 25k euros, max 80,000 km",
            {"body_types": ["suv"], "transmission": "automatic",
             "price_max_eur": 25_000, "mileage_max_km": 80_000},
        ),
        (
            "electric car with at least 400 km range, budget 35000",
            {"fuel_types": ["electric"], "electric_range_min_km": 400, "price_max_eur": 35_000},
        ),
        (
            "VW Golf or Polo, manual, from 2019, less than 60k km",
            {"makes": ["Volkswagen"], "models": ["Golf", "Golf Variant", "Polo"],
             "transmission": "manual", "year_min": 2019, "mileage_max_km": 60_000},
        ),
        (
            "diesel estate between 15 and 20k with tow bar and heated seats, 150 hp minimum",
            {"fuel_types": ["diesel"], "body_types": ["estate"], "price_min_eur": 15_000,
             "price_max_eur": 20_000, "features": ["heated_seats", "tow_bar"], "power_min_kw": 110},
        ),
        (
            "no diesel, around €12,000",
            {"fuel_types": ["petrol", "hybrid", "plug_in_hybrid", "electric"],
             "price_max_eur": 13_200},
        ),
        (
            "7-seater van, accident-free, one owner, in Munich",
            {"seats_min": 7, "body_types": ["van"], "accident_free_only": True,
             "owners_max": 1, "cities": ["Munich"]},
        ),
        (
            "BMW 3 series touring with xdrive, 2020 or newer",
            {"makes": ["BMW"], "models": ["3 Series Touring"], "body_types": ["estate"],
             "drivetrain": "awd", "year_min": 2020},
        ),
        (
            "Seat Leon, not automatic, max 5 years old",
            {"makes": ["SEAT"], "models": ["Leon"], "transmission": "manual", "year_min": 2021},
        ),
        (
            "plug-in hybrid SUV 30.000 €, navi and rear camera, from a dealer",
            {"fuel_types": ["plug_in_hybrid"], "body_types": ["suv"], "price_max_eur": 30_000,
             "features": ["navigation", "rear_camera"], "seller_type": "dealer"},
        ),
        ("a 2019 Golf under 20000", {"models": ["Golf", "Golf Variant"], "price_max_eur": 20_000}),
        ("15-20k", {"price_min_eur": 15_000, "price_max_eur": 20_000}),
    ],
)  # fmt: skip
def test_explicit_constraints_are_extracted(facets, text, expected):
    hard, _ = parse_preferences(text, facets, TODAY)
    assert hard == expected


@pytest.mark.parametrize(
    "text",
    [
        "I need space for a child seat and I focus on reliability",  # not SEAT, not Ford Focus
        "heated seats would be nice to sit on",
        "what do you think about leasing?",
    ],
)
def test_everyday_words_are_not_mistaken_for_brands_or_models(facets, text):
    hard, _ = parse_preferences(text, facets, TODAY)
    assert "makes" not in hard and "models" not in hard


def test_family_implies_roomy_body_types_only_until_the_buyer_names_one(facets):
    implied = merge_preferences(["a family car under 20k"], facets, TODAY)
    assert implied.body_types == ["estate", "suv", "van"]

    explicit = merge_preferences(["a family car under 20k", "a hatchback is fine"], facets, TODAY)
    assert explicit.body_types == ["hatchback"]


def test_later_messages_override_earlier_ones_field_by_field(facets):
    merged = merge_preferences(
        ["SUV under 25k, petrol", "actually make it diesel and automatic", "budget is 30k"],
        facets,
        TODAY,
    )
    assert needs_from_filters(merged) == [
        "Body type: SUV",
        "Fuel: diesel",
        "Gearbox: automatic",
        "Budget: up to €30,000",
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("tell me more about number 2", 2),
        ("3", 3),
        ("the second one please", 2),
        ("show me the first", 1),
        ("#5", 5),
        ("what about the last one", 5),
        ("I want a first owner car", None),
        ("listing 9", None),
        ("under 20000", None),
    ],
)
def test_listing_references(listings, text, expected):
    assert find_listing_reference(text, listings[:5]) == expected


def test_a_model_name_refers_to_a_listing_only_when_the_buyer_asks_about_it(listings):
    shown = listings[:5]
    model = shown[3].model
    assert [item.model for item in shown].count(model) == 1

    assert find_listing_reference(f"details on the {model}", shown) == 4
    assert find_listing_reference(f"only {model} please", shown) is None


async def _decide(facets, messages: list[str], shown=()):
    async def get_facets():
        return facets

    ctx = TurnContext(transcript=[], user_messages=messages, needs=[], shown=list(shown))
    return await OfflineBrain(get_facets).decide(ctx)


async def test_decide_searches_once_there_is_a_budget(facets):
    decision = await _decide(facets, ["automatic SUV under 25k"])
    assert decision.action == "search"
    assert "Budget: up to €25,000" in decision.needs


async def test_decide_asks_for_a_budget_when_one_vague_preference_is_all_it_has(facets):
    decision = await _decide(facets, ["something with a diesel engine"])
    assert decision.action == "ask_user"
    assert "budget" in decision.reply.lower()

    decision = await _decide(facets, ["something with a diesel engine", "an estate"])
    assert decision.action == "search"


@pytest.mark.parametrize(
    ("text", "action"),
    [
        ("hello", "ask_user"),
        ("is a diesel still worth buying?", "ask_user"),
        ("write me a poem about the sea", "off_topic"),
        ("END", "end_conversation"),
        ("ok thanks, that's all", "end_conversation"),
        ("thanks", "off_topic"),
    ],
)
async def test_decide_routes_messages_without_search_criteria(facets, text, action):
    assert (await _decide(facets, [text])).action == action
