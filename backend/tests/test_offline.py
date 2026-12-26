import pytest

from app.agent.offline import (
    OfflineBrain,
    find_listing_reference,
    merge_preferences,
    needs_from_filters,
    parse_preferences,
    settle_seats,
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


@pytest.mark.parametrize(
    ("text", "seats"),
    [
        ("we are a family of four", 4),
        ("room for the five of us", 5),
        ("a household of 6", 6),
        ("it has to carry six people", 6),
        ("a family of five, but we need 7 seats", 7),
        ("a family car", None),
        ("we have three kids", None),
    ],
)
def test_the_number_of_people_to_carry_is_a_seat_requirement(facets, text, seats):
    assert merge_preferences([text], facets, TODAY).seats_min == seats


@pytest.mark.parametrize(
    "messages",
    [
        ["we are a family of five", "we need 7 seats"],
        ["we need 7 seats", "we are a family of five"],
    ],
)
def test_a_stated_number_of_seats_beats_the_head_count(facets, messages):
    assert merge_preferences(messages, facets, TODAY).seats_min == 7


@pytest.mark.parametrize(
    "taken_back",
    ["the number of seats doesn't matter", "the seats don't matter", "forget the seats"],
)
def test_the_buyer_can_take_the_seats_back(facets, taken_back):
    assert merge_preferences(["a family of four", taken_back], facets, TODAY).seats_min is None
    assert merge_preferences(["at least 7 seats", taken_back], facets, TODAY).seats_min is None


def test_giving_up_equipment_with_seats_in_its_name_keeps_the_seat_count(facets):
    wanted = merge_preferences(
        ["a family of four", "forget the heated seats, leather seats don't matter"], facets, TODAY
    )
    assert wanted.seats_min == 4


@pytest.mark.parametrize(
    ("messages", "asked", "seats"),
    [
        # A head count stands in when the model leaves the seats out.
        (["an estate for our family of four"], None, 4),
        (["an SUV under 30k", "it is for the five of us"], None, 5),
        (["an estate for our family of four"], 5, 5),
        # Without one, and after a number the buyer stated, the model's answer stands.
        (["a family car"], None, None),
        (["an SUV under 30k"], 4, 4),
        (["a family of five", "we need 7 seats"], None, None),
        (["we need 7 seats", "we are a family of five"], None, None),
        (["we need 7 seats", "we are a family of five"], 7, 7),
    ],
)
def test_settle_seats_lets_a_head_count_stand_in_for_the_model(facets, messages, asked, seats):
    assert settle_seats(asked, messages, facets, TODAY) == seats


@pytest.mark.parametrize(
    "later",
    [
        "the seats are not a priority",
        "seats are not a priority",
        "the seats aren't that important to us",
        "seats really don't matter",
        "the seats don't matter",
        "the number of seats doesn't matter",
        "seats are unimportant",
        "forget the seats",
        "I don't care about the seats",
        "any number of seats is fine",
        "no seat requirement",
        "we no longer need the seats",
        "forget the 7 seats",
        "drop the 7 seats requirement",
    ],
)
def test_seats_that_do_not_matter_stay_out_whatever_the_model_asks_for(facets, later):
    assert settle_seats(6, ["a family of six", later], facets, TODAY) is None
    assert settle_seats(None, ["a family of six", later], facets, TODAY) is None
    assert merge_preferences(["a family of six", later], facets, TODAY).seats_min is None
    assert merge_preferences(["at least 7 seats", later], facets, TODAY).seats_min is None


@pytest.mark.parametrize(
    "later",
    [
        # Fewer than what? Than the head count, or than the seven-seater just shown.
        "we don't need that many seats",
        "we do not need so many seats",
        "it doesn't need that many seats",
        "we don't need the extra seats",
        "not that many seats, please",
        "too many seats, a normal car is fine",
        "fewer seats would do",
        "we don't need a car with all those seats",
        "we do not want a vehicle with that many seats",
        "we don't need this many seats",
        "we don't need a lot of seats",
        # One person: a small car, or the same car with seats to spare.
        "actually the car is just for me",
        "it's only for me now",
        "it will only be for me",
        "the car is for me alone",
        "I want a car just for myself",
        "it's just me now, the kids have moved out",
        "the car is only for one person",
    ],
)
def test_fewer_seats_are_for_the_model_to_work_out(facets, later):
    assert settle_seats(5, ["a family of six", later], facets, TODAY) == 5
    assert settle_seats(None, ["a family of six", later], facets, TODAY) is None
    # The rules cannot work it out, so they drop the seats.
    assert merge_preferences(["a family of six", later], facets, TODAY).seats_min is None
    assert merge_preferences(["at least 7 seats", later], facets, TODAY).seats_min is None


@pytest.mark.parametrize(
    "later",
    [
        "we don't need 7 seats",
        "we don't need a seven-seater",
        "we do not need all 7 seats",
        "we no longer need 7 seats",
        "no need for 7 seats",
        "we don't need a car with 7 seats",
        "we don't need room for 7 people",
        "it doesn't have to be a 7-seater",
        "not a 7-seater please",
        "7 seats is too many",
        "a 7-seater is too big for us",
        "7 seats are not necessary",
        "the 7 seats are not a priority",
    ],
)
def test_a_number_of_seats_the_buyer_does_not_want_is_no_requirement(facets, later):
    # The rules used to read the number and miss the "no": "7+ seats".
    assert merge_preferences([later], facets, TODAY).seats_min is None
    assert merge_preferences(["a family of six", later], facets, TODAY).seats_min is None
    assert merge_preferences(["at least 7 seats", later], facets, TODAY).seats_min is None
    # Fewer than seven, and how many is for the model to work out.
    assert settle_seats(5, ["a family of six", later], facets, TODAY) == 5
    assert settle_seats(None, ["a family of six", later], facets, TODAY) is None


@pytest.mark.parametrize(
    ("message", "seats"),
    [
        # A "no" that belongs to something else leaves the number alone.
        ("we need 7 seats", 7),
        ("a 7-seater, not a van", 7),
        ("7 seats and not too expensive", 7),
        ("no diesel, 7 seats", 7),
        ("we don't want an SUV, we need 7 seats", 7),
        ("we don't need a tow bar but 7 seats", 7),
        ("why not a 7-seater?", 7),
        ("no fewer than 7 seats", 7),
        # The number the buyer wants counts, wherever the unwanted one stands.
        ("we don't need 7 seats, 5 seats are enough", 5),
        ("not 5 seats but 7 seats", 7),
        ("forget the 7 seats, 5 seats will do", 5),
        # Not enough means more.
        ("5 seats are not enough", 6),
        ("5 seats would not be enough for us", 6),
        ("5 seats are not enough, we need 7 seats", 7),
        # What a car shown has or lacks is not a number the buyer does not want.
        ("number 2 doesn't have 7 seats", 7),
        ("that one has no 7 seats", 7),
        ("the 7 seats are too small for adults", 7),
        # Asking to keep the seats is not taking them back.
        ("don't forget the 7 seats", 7),
        ("please don't drop the 7 seats", 7),
        ("do not remove the 7 seats requirement", 7),
    ],
)
def test_a_number_of_seats_next_to_a_no_is_read_for_what_it_says(facets, message, seats):
    assert merge_preferences([message], facets, TODAY).seats_min == seats
    assert merge_preferences(["a family of four", message], facets, TODAY).seats_min == seats


@pytest.mark.parametrize(
    ("messages", "asked", "seats", "rules"),
    [
        # What the buyer says about seats after taking them back counts again.
        (["a family of six", "forget the seats", "we are a family of six after all"], None, 6, 6),
        (["at least 7 seats", "forget the seats", "we are a family of five"], None, 5, 5),
        (["a family of six", "forget the seats", "at least 5 seats"], 5, 5, 5),
        # Until then they stay out, in every later turn.
        (["a family of six", "forget the seats", "under 30k please"], 6, None, None),
        # A head count ended by "just for me" comes back the same way.
        (["a family of six", "the car is just for me", "a family of six after all"], None, 6, 6),
        # In one message, "just for me" wins over the head count, a stated number over both.
        (["we are a family of six, but this car is just for me"], None, None, None),
        (["a family of six", "7 seats, even though the car is just for me"], 7, 7, 7),
    ],
)
def test_taking_the_seats_back_lasts_until_the_buyer_speaks_of_them_again(
    facets, messages, asked, seats, rules
):
    assert settle_seats(asked, messages, facets, TODAY) == seats
    assert merge_preferences(messages, facets, TODAY).seats_min == rules


@pytest.mark.parametrize(
    "later",
    [
        # Seats a family talks about without saying how many the car needs.
        "we need Isofix for two child seats",
        "room for three car seats in the back",
        "the rear seats must fold flat",
        "heated front seats please",
        "comfortable seats for long trips",
        # Questions.
        "how many seats does number 2 have?",
        "does the Touran have enough seats for us?",
        "doesn't it have enough seats?",
        "is the third row of seats removable?",
        # A "no" about the seats themselves, or about other seats.
        "the car should not have cloth seats",
        "we don't want cloth seats",
        "the seats should not be worn",
        "child seats are not needed anymore",
        "the rear seats are not important",
        # A "no" that belongs to something else.
        "no diesel please, and room for two child seats",
        "no more than 90,000 km with comfortable seats",
        "not too expensive and with good seats",
        # "Just me" that is not one person in the car.
        "the car is just for me and the kids",
        "it's only me and my wife and the four children",
        "the car is not just for me",
        "maybe it's just me, but number 2 looks expensive",
        "can you check that just for me?",
        "that is just for me to know",
        "the heated seats are just for me",
        "the report is just for me",
        "this is only for me, right?",
        "the discount is only for me",
        # Driving alone most of the time still leaves the others to carry.
        "I will mostly drive alone",
        # Asking to keep the seats.
        "don't forget the seats",
        "please don't drop the seats",
        "we should never forget the seats",
        # Equipment and the brand.
        "no leather seats",
        "heated seats would be nice",
        "what about a Seat Leon",
        "under 30k please",
    ],
)
def test_other_talk_about_seats_leaves_the_head_count_alone(facets, later):
    assert merge_preferences(["a family of six", later], facets, TODAY).seats_min == 6
    assert settle_seats(None, ["a family of six", later], facets, TODAY) == 6


@pytest.mark.parametrize(
    ("kept", "taken_back"),
    [
        ("don't forget the budget", "forget the budget"),
        ("do not drop the budget", "drop the budget"),
        ("let's not forget the budget", "forget about the budget"),
        ("dont ignore the budget", "ignore the budget"),
    ],
)
def test_asking_to_keep_a_constraint_does_not_take_it_back(facets, kept, taken_back):
    first = "a diesel under 30k"
    assert merge_preferences([first, kept], facets, TODAY).price_max_eur == 30_000
    assert merge_preferences([first, taken_back], facets, TODAY).price_max_eur is None


def test_a_head_count_keeps_the_family_body_types(facets):
    wanted = merge_preferences(["a car for our family of four"], facets, TODAY)
    assert (wanted.seats_min, wanted.body_types) == (4, ["estate", "suv", "van"])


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


def _merged(facets, *messages: str) -> dict:
    """The constraints a conversation ends up with (fields left at their default omitted)."""
    return merge_preferences(list(messages), facets, TODAY).model_dump(exclude_defaults=True)


@pytest.mark.parametrize(
    ("text", "models"),
    [
        ("Skoda Superb", ["Superb Combi"]),
        ("an Audi A4 would be nice", ["A4 Avant"]),
        ("BMW 3 Series", ["3 Series", "3 Series Touring"]),
        ("Mercedes C class estate", ["C-Class Estate"]),
        ("Toyota Corolla", ["Corolla", "Corolla Touring Sports"]),
    ],
)
def test_a_family_name_finds_every_body_style_of_the_model(facets, text, models):
    assert _merged(facets, text)["models"] == models


def test_short_family_names_still_need_their_brand(facets):
    assert "models" not in _merged(facets, "printed on a4 paper, tt for short")


def test_a_rejected_body_type_is_excluded_not_ignored(facets):
    assert _merged(facets, "no SUVs please, under 12k") == {
        "body_types": ["hatchback", "sedan", "estate", "coupe", "convertible", "van"],
        "price_max_eur": 12_000,
    }


@pytest.mark.parametrize(
    ("reply", "gone"),
    [
        ("forget the budget", "price_max_eur"),
        ("any fuel is fine", "fuel_types"),
        ("the gearbox doesn't matter", "transmission"),
        ("no mileage limit", "mileage_max_km"),
        ("anywhere in Germany", "cities"),
        ("I don't care about the brand", "makes"),
    ],
)
def test_the_buyer_can_take_a_constraint_back(facets, reply, gone):
    first = "automatic diesel Skoda in Munich under 20000 with less than 90,000 km"
    before, after = _merged(facets, first), _merged(facets, first, reply)

    assert gone in before and gone not in after
    kept = set(before) - {gone} - ({"models"} if gone == "makes" else set())
    assert {key: after[key] for key in kept} == {key: before[key] for key in kept}


def test_changing_a_value_is_not_taking_it_back(facets):
    assert _merged(facets, "SUV under 30000", "drop the budget to 20k")["price_max_eur"] == 20_000
    assert (
        _merged(facets, "SUV under 30000", "raise the budget to 40000")["price_max_eur"] == 40_000
    )


@pytest.mark.parametrize(
    ("messages", "expected"),
    [
        # The newer bound contradicts the older end of the range, so that end goes.
        (("between 20000 and 30000 euro", "actually under 15000"), {"price_max_eur": 15_000}),
        (
            ("between 60,000 and 70,000 euro", "ok, then up to 15,000 euro instead", "automatic"),
            {"price_max_eur": 15_000, "transmission": "automatic"},
        ),
        (("under 15000", "at least €20,000"), {"price_min_eur": 20_000}),
        (("from 2020", "before 2018"), {"year_max": 2018}),
        (("before 2018", "2020 or newer"), {"year_min": 2020}),
        # Bounds that still fit together are both kept.
        (
            ("between 20000 and 30000 euro", "under 25000 please"),
            {"price_min_eur": 20_000, "price_max_eur": 25_000},
        ),
        (
            ("under 15000", "make it between 20000 and 30000 euro"),
            {"price_min_eur": 20_000, "price_max_eur": 30_000},
        ),
        (("from 2018", "before 2022"), {"year_min": 2018, "year_max": 2022}),
    ],
)
def test_a_newer_bound_replaces_the_older_end_of_the_range_it_contradicts(
    facets, messages, expected
):
    assert _merged(facets, *messages) == expected


def test_a_lowered_budget_is_not_read_as_a_minimum(facets):
    merged = merge_preferences(
        ["petrol hatchback between 60,000 and 70,000 euro", "ok, then up to 15,000 euro instead"],
        facets,
        TODAY,
    )
    assert needs_from_filters(merged) == [
        "Body type: hatchback",
        "Fuel: petrol",
        "Budget: up to €15,000",
    ]


def test_too_widens_a_choice_and_equipment_adds_up(facets):
    assert _merged(facets, "petrol hatchback", "actually diesel is fine too")["fuel_types"] == [
        "petrol",
        "diesel",
    ]
    assert _merged(facets, "petrol hatchback", "make it a diesel")["fuel_types"] == ["diesel"]
    assert _merged(facets, "with heated seats", "and a tow bar")["features"] == [
        "heated_seats",
        "tow_bar",
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("petrol instead of electric", {"fuel_types": ["petrol"]}),
        (
            "diesel instead of hybrid, and under 50,000 km",
            {"fuel_types": ["diesel"], "mileage_max_km": 50_000},
        ),
        ("rather than a diesel, a petrol", {"fuel_types": ["petrol"]}),
        ("an estate instead of an SUV", {"body_types": ["estate"]}),
        ("manual instead of automatic", {"transmission": "manual"}),
        ("a Skoda instead of a VW", {"makes": ["Skoda"]}),
        ("a Superb instead of a VW Golf", {"models": ["Superb Combi"]}),
        ("in Munich rather than Berlin", {"cities": ["Munich"]}),
        ("navigation instead of the tow bar", {"features": ["navigation"]}),
    ],
)
def test_what_the_buyer_wants_something_else_instead_of_is_not_asked_for(facets, text, expected):
    hard, _ = parse_preferences(text, facets, TODAY)
    assert hard == expected


def test_instead_of_replaces_what_was_asked_for_before(facets):
    assert _merged(facets, "electric SUV under 30k", "petrol instead of electric") == {
        "body_types": ["suv"],
        "fuel_types": ["petrol"],
        "price_max_eur": 30_000,
    }


def test_rejected_equipment_comes_off_the_wish_list(facets):
    wishes = "with a tow bar and heated seats"
    assert _merged(facets, wishes, "navigation instead of the tow bar")["features"] == [
        "heated_seats",
        "navigation",
    ]
    assert _merged(facets, wishes, "without the tow bar")["features"] == ["heated_seats"]
    assert "features" not in _merged(facets, "with a tow bar", "no tow bar after all")


def test_newer_than_a_year_excludes_that_year(facets):
    assert _merged(facets, "newer than 2020")["year_min"] == 2021
    assert _merged(facets, "from 2020")["year_min"] == 2020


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


async def test_decide_searches_again_when_the_buyer_takes_equipment_back(facets):
    decision = await _decide(facets, ["SUV under 30k with a tow bar", "without the tow bar"])
    assert decision.action == "search"
    assert decision.needs == ["Body type: SUV", "Budget: up to €30,000"]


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
