"""The workflow end to end, driven exactly as the API drives it."""

from langchain_core.messages import HumanMessage
from langgraph.checkpoint.memory import InMemorySaver

from app.agent.nodes import ai_message, message_text, user_messages_of
from app.agent.offline import OfflineBrain
from app.agent.schemas import (
    FilterExtraction,
    ListingReport,
    RankedPick,
    Ranking,
    SourcedClaim,
    TurnDecision,
)
from app.listings.filters import RELAX_STEPS, SearchFilters
from app.research import Researcher, SearchHit
from tests.conftest import Conversation
from tests.fakes import FakeSearch, FakeSource, ScriptedBrain


def last_message(state: dict):
    return state["messages"][-1]


def kind(message) -> str:
    return message.additional_kwargs.get("kind", "text")


async def test_starts_with_a_greeting_and_waits(conversation):
    chat = await conversation()
    snapshot = await chat.snapshot()

    assert snapshot.next == ("wait_for_user",)
    assert len(snapshot.interrupts) == 1
    assert "400 listings" in message_text(snapshot.values["messages"][0])


async def test_search_inspect_and_end(conversation):
    chat = await conversation()

    state = await chat.say("automatic SUV under 30k")
    assert chat.nodes_run() == [
        "wait_for_user", "understand", "build_filters", "search_inventory", "rank_listings",
    ]  # fmt: skip
    assert state["filters"]["body_types"] == ["suv"]
    assert state["filters"]["price_max_eur"] == 30_000
    assert 1 <= len(state["shown"]) <= 5
    assert kind(last_message(state)) == "listings"
    assert "Gearbox: automatic" in state["needs"]

    state = await chat.say("tell me more about number 2")
    assert chat.nodes_run() == ["wait_for_user", "understand", "research_listing"]
    assert state["selected_listing_id"] == state["shown"][1]["listing"]["id"]
    report = last_message(state)
    assert kind(report) == "report"
    assert report.additional_kwargs["payload"]["listing"]["id"] == state["selected_listing_id"]

    state = await chat.say("thanks, bye")
    assert state["status"] == "ended"
    assert (await chat.snapshot()).next == ()


async def test_each_step_announces_itself(conversation):
    chat = await conversation()
    await chat.say("diesel estate under 20000")

    announced = [event["node"] for event in chat.custom_events("step")]
    assert announced == ["understand", "build_filters", "search_inventory", "rank_listings"]


async def test_refining_the_search_keeps_earlier_needs(conversation, source):
    chat = await conversation()
    await chat.say("SUV under 30k")
    state = await chat.say("actually it has to be electric")

    assert state["filters"]["body_types"] == ["suv"]
    assert state["filters"]["fuel_types"] == ["electric"]
    assert len(source.searches) == 2


def test_a_message_answered_with_a_report_is_not_part_of_what_the_buyer_wants():
    messages = [
        ai_message("Hi!"),
        HumanMessage("SUV under 30k"),
        ai_message("Searching the inventory with those criteria."),
        ai_message("5 listings match.", kind="listings"),
        HumanMessage("tell me more about the Kona"),
        ai_message("Taking a closer look at number 4."),
        ai_message("2025 Hyundai Kona", kind="report"),
        HumanMessage("under 50,000 km"),
    ]

    assert user_messages_of(messages) == ["SUV under 30k", "under 50,000 km"]
    # Until it is answered, the latest message is kept whatever it asks for.
    assert user_messages_of(messages[:5]) == ["SUV under 30k", "tell me more about the Kona"]


async def test_asking_about_a_listing_by_name_does_not_narrow_the_next_search(conversation):
    chat = await conversation()
    state = await chat.say("automatic SUV under 30k")
    car = state["shown"][0]["listing"]

    state = await chat.say(f"tell me more about number 1, the {car['make']} {car['model']}")
    assert kind(last_message(state)) == "report"

    state = await chat.say("under 60,000 km please")
    wanted = state["requested_filters"]
    assert wanted["makes"] == [] and wanted["models"] == []
    assert wanted["body_types"] == ["suv"]
    assert wanted["mileage_max_km"] == 60_000


def brain_asking_for_seats(seats: int | None) -> ScriptedBrain:
    """A model that searches on every message and always asks for this many seats."""
    search = TurnDecision(action="search", needs=["Family"], listing_number=None, reply="")
    return ScriptedBrain(
        decisions=[search, search, search, search],
        filters=FilterExtraction.from_filters(SearchFilters(seats_min=seats)),
        ranking=lambda ctx: Ranking(
            summary="One.", picks=[RankedPick(listing_id=ctx.candidates[0].id, reason="Fits.")]
        ),
    )


async def test_a_head_count_sets_the_seats_whether_or_not_the_model_does(make_graph):
    brain = brain_asking_for_seats

    chat = await Conversation(make_graph(brain=brain(None))).start()
    state = await chat.say("an estate for our family of four")
    assert state["requested_filters"]["seats_min"] == 4
    assert state["filters"]["seats_min"] == 4
    state = await chat.say("the number of seats doesn't matter")
    assert state["requested_filters"]["seats_min"] is None

    # A number of seats the model does set is the one that counts.
    chat = await Conversation(make_graph(brain=brain(5))).start()
    state = await chat.say("an estate for our family of four")
    assert state["requested_filters"]["seats_min"] == 5


async def test_once_the_buyer_wants_fewer_seats_the_model_decides(make_graph):
    brain = brain_asking_for_seats(None)
    chat = await Conversation(make_graph(brain=brain)).start()
    state = await chat.say("an estate for our family of four")
    assert state["requested_filters"]["seats_min"] == 4

    state = await chat.say("we need Isofix for two child seats")
    assert state["requested_filters"]["seats_min"] == 4

    state = await chat.say("we don't need that many seats")
    assert state["requested_filters"]["seats_min"] is None

    # The head count stays out of it in later turns, whatever the model then asks for.
    brain.filters = FilterExtraction.from_filters(SearchFilters(seats_min=5))
    state = await chat.say("under 30k please")
    assert state["requested_filters"]["seats_min"] == 5


async def test_a_car_just_for_the_buyer_ends_the_head_count(make_graph):
    # The model leaves the seats out. Without the buyer's sentence the head count
    # would put them back in every search.
    chat = await Conversation(make_graph(brain=brain_asking_for_seats(None))).start()
    state = await chat.say("a van for our household of 6")
    assert state["requested_filters"]["seats_min"] == 6

    state = await chat.say("actually the car is just for me")
    assert state["requested_filters"]["seats_min"] is None

    state = await chat.say("under 30k please")
    assert state["requested_filters"]["seats_min"] is None


async def test_seats_the_buyer_took_back_stay_out_whatever_the_model_asks_for(make_graph):
    # The model keeps asking for five seats, as Claude did after agreeing to drop them.
    chat = await Conversation(make_graph(brain=brain_asking_for_seats(5))).start()
    state = await chat.say("an estate for our family of five")
    assert state["requested_filters"]["seats_min"] == 5

    state = await chat.say("actually the seats are not a priority, I will mostly drive alone")
    assert state["requested_filters"]["seats_min"] is None
    assert state["filters"]["seats_min"] is None

    state = await chat.say("under 30k please")
    assert state["requested_filters"]["seats_min"] is None

    state = await chat.say("on second thought, at least 5 seats")
    assert state["requested_filters"]["seats_min"] == 5


async def test_relaxes_one_constraint_at_a_time_until_something_matches(make_graph, listings):
    def matcher(filters: SearchFilters):
        # Nothing matches while the search is limited to one city or has required equipment.
        return [] if filters.cities or filters.features else listings[:3]

    source = FakeSource(listings, matcher)
    chat = await Conversation(make_graph(src=source)).start()
    state = await chat.say("SUV in Munich with tow bar under 30k")

    assert chat.nodes_run().count("relax_filters") == 2
    assert [entry["key"] for entry in state["relaxations"]] == ["cities", "features"]
    assert state["requested_filters"]["cities"] == ["Munich"]  # the original ask is kept
    assert state["filters"]["cities"] == []
    payload = last_message(state).additional_kwargs["payload"]
    assert len(payload["relaxations"]) == 2
    assert "Nothing matched exactly" in message_text(last_message(state))


async def test_explains_an_empty_result_and_keeps_listening(make_graph, listings):
    def matcher(filters: SearchFilters):
        return [] if filters.makes else listings[:7]

    source = FakeSource(listings, matcher)
    chat = await Conversation(make_graph(src=source)).start()
    state = await chat.say("Porsche under 9000 with less than 20,000 km")

    assert chat.nodes_run()[-1] == "no_results"
    assert chat.nodes_run().count("relax_filters") <= len(RELAX_STEPS)
    text = message_text(last_message(state))
    assert "could not find" in text
    assert "Without “Porsche”: 7 matches" in text
    assert state["shown"] == []
    assert (await chat.snapshot()).next == ("wait_for_user",)


async def test_what_if_count_for_a_range_is_counted_without_the_whole_range(make_graph, listings):
    def matcher(filters: SearchFilters):
        # Any price limit at all rules out every car.
        priced = filters.price_min_eur is not None or filters.price_max_eur is not None
        return [] if priced else listings[:7]

    source = FakeSource(listings, matcher)
    chat = await Conversation(make_graph(src=source)).start()
    state = await chat.say("SUV between 10000 and 12000 euro")

    assert chat.nodes_run()[-1] == "no_results"
    assert state["filters"]["price_min_eur"] == 10_000
    assert "Without “€10,000 – €13,200”: 7 matches" in message_text(last_message(state))


async def test_off_topic_message_does_not_search(conversation, source):
    chat = await conversation()
    state = await chat.say("what's the weather like tomorrow")

    assert state["decision"]["action"] == "off_topic"
    assert source.searches == []
    assert (await chat.snapshot()).next == ("wait_for_user",)


async def test_inspect_request_for_a_listing_that_is_not_on_screen_is_caught(make_graph, source):
    brain = ScriptedBrain(
        decisions=[
            TurnDecision(action="inspect_listing", needs=[], listing_number=3, reply="Sure!")
        ]
    )
    chat = await Conversation(make_graph(brain=brain)).start()
    state = await chat.say("show me number 3")

    assert state["decision"]["action"] == "ask_user"
    assert "no listings on screen" in message_text(last_message(state))
    assert chat.nodes_run() == ["wait_for_user", "understand"]


async def test_listing_ids_invented_by_the_model_never_reach_the_buyer(
    make_graph, listings, source
):
    real = listings[0]
    brain = ScriptedBrain(
        decisions=[TurnDecision(action="search", needs=["any car"], listing_number=None, reply="")],
        filters=FilterExtraction.from_filters(SearchFilters()),
        ranking=Ranking(
            summary="Two picks.",
            picks=[
                RankedPick(listing_id="inv-99999", reason="Invented."),
                RankedPick(listing_id=real.id, reason="Real."),
                RankedPick(listing_id=real.id, reason="Duplicate."),
            ],
        ),
    )
    chat = await Conversation(make_graph(brain=brain)).start()
    state = await chat.say("anything")

    assert [item["listing"]["id"] for item in state["shown"]] == [real.id]


async def test_reliability_claims_without_a_real_source_are_removed(make_graph, listings, source):
    hits = [SearchHit("Owner reports", "https://example.org/a", "Timing chain stretch reported.")]
    brain = ScriptedBrain(
        decisions=[
            TurnDecision(action="search", needs=["any car"], listing_number=None, reply=""),
            TurnDecision(action="inspect_listing", needs=["any car"], listing_number=1, reply=""),
        ],
        filters=FilterExtraction.from_filters(SearchFilters()),
        ranking=lambda ctx: Ranking(
            summary="One.", picks=[RankedPick(listing_id=ctx.candidates[0].id, reason="Fits.")]
        ),
        report=ListingReport(
            verdict="Fine.",
            strengths=[],
            concerns=[],
            known_issues=[
                SourcedClaim(claim="Timing chain can stretch.", source_numbers=[1]),
                SourcedClaim(claim="Gearbox fails at 60,000 km.", source_numbers=[7]),
                SourcedClaim(claim="Rust on the sills.", source_numbers=[]),
            ],
            questions_for_seller=[],
            evidence_gaps=[],
        ),
    )
    researcher = Researcher(FakeSearch(hits))
    chat = await Conversation(make_graph(brain=brain, researcher=researcher)).start()
    await chat.say("anything")
    state = await chat.say("number 1")

    report = last_message(state).additional_kwargs["payload"]["report"]
    assert [issue["claim"] for issue in report["known_issues"]] == ["Timing chain can stretch."]
    assert any("2 reliability claims removed" in gap for gap in report["evidence_gaps"])


async def test_falls_back_to_rules_when_the_model_fails(make_graph, source):
    failing = ScriptedBrain(fail=("decide", "extract_filters", "rank"))
    graph = make_graph(brain=failing, fallback=OfflineBrain(source.facets))
    chat = await Conversation(graph).start()
    state = await chat.say("automatic SUV under 30k")

    assert kind(last_message(state)) == "listings"
    assert last_message(state).additional_kwargs["degraded"] is True
    assert len(chat.custom_events("notice")) == 3
    assert [step for step, _ in failing.calls] == ["decide", "extract_filters", "rank"]


async def test_a_paused_conversation_resumes_on_a_fresh_graph(make_graph):
    checkpointer = InMemorySaver()
    first = await Conversation(make_graph(checkpointer=checkpointer), "restart").start()
    await first.say("SUV under 30k")

    # A new graph object stands in for a restarted process sharing the same checkpoints.
    second = Conversation(make_graph(checkpointer=checkpointer), "restart")
    state = await second.say("number 1")

    assert kind(last_message(state)) == "report"
    assert len([m for m in state["messages"] if m.type == "human"]) == 2
