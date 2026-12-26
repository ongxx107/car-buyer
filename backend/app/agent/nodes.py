"""Graph nodes: each one is a small async function from state to a state update.

Model output is treated as untrusted input everywhere in this module: decisions are
checked against what is on screen, picks against the retrieved candidates, and
reliability claims against the numbered search results.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date
from typing import Any

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage
from langgraph.config import get_stream_writer
from langgraph.types import interrupt

from app.agent import render
from app.agent.brain import Brain, BrainError
from app.agent.facts import derive_facts
from app.agent.offline import settle_seats
from app.agent.schemas import (
    Evidence,
    FilterContext,
    FilterExtraction,
    ListingReport,
    RankContext,
    Ranking,
    ReportContext,
    Turn,
    TurnContext,
    TurnDecision,
)
from app.agent.state import AgentState
from app.listings.filters import SearchFilters, describe, normalize, relax, without
from app.listings.models import Listing
from app.listings.repository import ListingSource
from app.research import Researcher

logger = logging.getLogger(__name__)

TRANSCRIPT_TURNS = 12
TRANSCRIPT_TURN_CHARS = 1_500
MAX_NEEDS = 20

NODE_LABELS: dict[str, str] = {
    "greet": "Greet the buyer",
    "wait_for_user": "Wait for the buyer",
    "understand": "Understand the message",
    "build_filters": "Turn needs into filters",
    "search_inventory": "Search the inventory",
    "relax_filters": "Loosen a constraint",
    "rank_listings": "Rank the matches",
    "no_results": "Explain the empty result",
    "research_listing": "Research the listing",
    "finish": "Close the conversation",
}


@dataclass
class AgentDeps:
    brain: Brain
    source: ListingSource
    researcher: Researcher
    fallback: Brain | None = None
    """Used when the primary brain fails. None means failures propagate."""
    candidate_limit: int = 24
    shown_limit: int = 5


# ------------------------------------------------------------------ helpers


def _emit(event: dict[str, Any]) -> None:
    """Send a progress event to whoever is streaming this run (no-op otherwise)."""
    get_stream_writer()(event)


def _step(node: str, detail: str | None = None) -> None:
    _emit({"type": "step", "node": node, "detail": detail})


def ai_message(
    text: str, *, kind: str = "text", payload: dict | None = None, degraded: bool = False
) -> AIMessage:
    extra: dict[str, Any] = {"kind": kind}
    if payload is not None:
        extra["payload"] = payload
    if degraded:
        extra["degraded"] = True
    return AIMessage(content=text, id=str(uuid.uuid4()), additional_kwargs=extra)


def message_text(message: AnyMessage) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return " ".join(part.get("text", "") for part in content if isinstance(part, dict))


def transcript_of(messages: list[AnyMessage]) -> list[Turn]:
    turns = [
        Turn(
            role="user" if isinstance(message, HumanMessage) else "assistant",
            text=message_text(message)[:TRANSCRIPT_TURN_CHARS],
        )
        for message in messages
    ]
    return turns[-TRANSCRIPT_TURNS:]


def user_messages_of(messages: list[AnyMessage]) -> list[str]:
    """What the buyer has said about the car they want, oldest first.

    A message that was answered with a report asked about one listing on screen. It is
    left out, so that "tell me more about the Kona" does not later read as a wish for
    a Kona. The latest message has no answer yet and is always included.
    """
    said: list[str] = []
    unanswered = False
    for message in messages:
        if isinstance(message, HumanMessage):
            said.append(message_text(message))
            unanswered = True
        elif unanswered and message.additional_kwargs.get("kind") == "report":
            said.pop()
            unanswered = False
    return said


def shown_listings(state: AgentState) -> list[Listing]:
    return [Listing.model_validate(item["listing"]) for item in state.get("shown", [])]


def guard_decision(decision: TurnDecision, shown: list[Listing]) -> TurnDecision:
    """Make a routing decision safe to act on, whatever the model returned."""
    needs = list(dict.fromkeys(n.strip() for n in decision.needs if n.strip()))[:MAX_NEEDS]
    decision = decision.model_copy(update={"needs": needs})

    if decision.action == "inspect_listing":
        number = decision.listing_number
        if not shown:
            return decision.model_copy(
                update={
                    "action": "ask_user",
                    "listing_number": None,
                    "reply": "There are no listings on screen yet. Tell me what you are "
                    "looking for and I will search.",
                }
            )
        if number is None or not 1 <= number <= len(shown):
            return decision.model_copy(
                update={
                    "action": "ask_user",
                    "listing_number": None,
                    "reply": f"Which listing do you mean? Give me its number (1–{len(shown)}).",
                }
            )
        return decision

    decision = decision.model_copy(update={"listing_number": None})
    if decision.action == "search" and not needs:
        return decision.model_copy(
            update={
                "action": "ask_user",
                "reply": "Tell me a little about what you need first — a budget and the kind "
                "of car are enough to start.",
            }
        )
    return decision


def validate_picks(
    ranking: Ranking, candidates: list[Listing], limit: int
) -> list[tuple[Listing, str]]:
    """Keep only picks that refer to retrieved candidates; never show an invented id."""
    by_id = {listing.id: listing for listing in candidates}
    picks: list[tuple[Listing, str]] = []
    seen: set[str] = set()
    for pick in ranking.picks:
        listing = by_id.get(pick.listing_id.strip())
        if listing is None:
            logger.warning("ranking returned unknown listing id %r", pick.listing_id)
            continue
        if listing.id not in seen:
            seen.add(listing.id)
            picks.append((listing, pick.reason.strip()))
    if not picks:
        # Nothing usable came back: fall back to the database's own ordering.
        picks = [(listing, "Matches your search filters.") for listing in candidates]
    return picks[:limit]


def enforce_grounding(report: ListingReport, evidence: list[Evidence]) -> ListingReport:
    """Drop reliability claims that do not cite a search result that was actually given."""
    valid = {item.n for item in evidence}
    kept, dropped = [], 0
    for issue in report.known_issues:
        sources = sorted({n for n in issue.source_numbers if n in valid})
        if sources:
            kept.append(issue.model_copy(update={"source_numbers": sources}))
        else:
            dropped += 1
    gaps = list(report.evidence_gaps)
    if dropped:
        gaps.append(
            f"{dropped} reliability claim{'s' if dropped != 1 else ''} removed because "
            "no search result supported "
            f"{'them' if dropped != 1 else 'it'}"
        )
    if not evidence and not any("search" in gap.lower() for gap in gaps):
        gaps.append("No web search results were available, so model-specific issues are unknown")
    return report.model_copy(update={"known_issues": kept, "evidence_gaps": gaps})


def requested_filters(
    extraction: FilterExtraction, ctx: FilterContext
) -> tuple[SearchFilters, list[str]]:
    """The search an extraction asks for, and notes on what had to be corrected.

    What the buyer said about seats in plain words is settled here and not by the
    brain. The language model reads "a family of four" as four seats in some turns and
    not in others, and has kept the seats in a search after agreeing to drop them.
    """
    wanted = extraction.model_dump()
    wanted["seats_min"] = settle_seats(
        wanted["seats_min"], ctx.user_messages, ctx.facets, ctx.today
    )
    return normalize(SearchFilters.model_validate(wanted), ctx.facets)


# -------------------------------------------------------------------- nodes


class Nodes:
    def __init__(self, deps: AgentDeps) -> None:
        self._deps = deps

    async def _think(self, step: str, ctx: Any) -> tuple[Any, bool]:
        """Ask the brain; on failure use the fallback brain and flag the answer."""
        try:
            return await getattr(self._deps.brain, step)(ctx), False
        except BrainError as exc:
            if self._deps.fallback is None:
                raise
            logger.warning("brain step %s failed: %s — using fallback", step, exc.reason)
            _emit(
                {
                    "type": "notice",
                    "text": f"The language model was unavailable ({exc.reason}), "
                    "so this step used the built-in rules.",
                }
            )
            return await getattr(self._deps.fallback, step)(ctx), True

    async def greet(self, state: AgentState) -> dict:
        facets = await self._deps.source.facets()
        text = (
            f"Hi! I help you find a used car in an inventory of {facets.total:,} listings "
            "across Germany. Tell me what you need it for, your budget, and anything you "
            "care about — body type, fuel, gearbox, mileage."
        )
        return {
            "messages": [ai_message(text)],
            "needs": [],
            "shown": [],
            "relaxations": [],
            "filter_notes": [],
            "filters": None,
            "requested_filters": None,
            "status": "active",
        }

    async def wait_for_user(self, state: AgentState) -> dict:
        # Human in the loop: the run is checkpointed here and resumes when the
        # buyer's next message arrives as Command(resume=...).
        text = interrupt({"awaiting": "user_message"})
        return {"messages": [HumanMessage(content=str(text), id=str(uuid.uuid4()))]}

    async def understand(self, state: AgentState) -> dict:
        _step("understand")
        messages = state.get("messages", [])
        shown = shown_listings(state)
        ctx = TurnContext(
            transcript=transcript_of(messages),
            user_messages=user_messages_of(messages),
            needs=state.get("needs", []),
            shown=shown,
        )
        decision, degraded = await self._think("decide", ctx)
        decision = guard_decision(decision, shown)
        update: dict[str, Any] = {"decision": decision.model_dump(), "needs": decision.needs}
        if decision.reply.strip():
            update["messages"] = [ai_message(decision.reply.strip(), degraded=degraded)]
        return update

    async def build_filters(self, state: AgentState) -> dict:
        _step("build_filters")
        facets = await self._deps.source.facets()
        ctx = FilterContext(
            needs=state.get("needs", []),
            user_messages=user_messages_of(state.get("messages", [])),
            facets=facets,
            today=date.today(),
        )
        extraction, _ = await self._think("extract_filters", ctx)
        filters, notes = requested_filters(extraction, ctx)
        dumped = filters.model_dump()
        return {
            "requested_filters": dumped,
            "filters": dumped,
            "filter_notes": notes,
            "relaxations": [],
            "selected_listing_id": None,
        }

    async def search_inventory(self, state: AgentState) -> dict:
        filters = SearchFilters.model_validate(state["filters"])
        _step("search_inventory", ", ".join(chip.label for chip in describe(filters)) or None)
        result = await self._deps.source.search(filters, self._deps.candidate_limit)
        return {
            "candidates": [listing.model_dump(mode="json") for listing in result.listings],
            "total_matches": result.total,
        }

    async def relax_filters(self, state: AgentState) -> dict:
        filters = SearchFilters.model_validate(state["filters"])
        used = {entry["key"] for entry in state.get("relaxations", [])}
        step = relax(filters, used)
        assert step is not None, "routing only sends us here when a relaxation exists"
        relaxed, key, note = step
        _step("relax_filters", note)
        return {
            "filters": relaxed.model_dump(),
            "relaxations": [*state.get("relaxations", []), {"key": key, "note": note}],
        }

    async def rank_listings(self, state: AgentState) -> dict:
        total = state.get("total_matches", 0)
        _step("rank_listings", f"{total} match{'es' if total != 1 else ''}")
        candidates = [Listing.model_validate(item) for item in state.get("candidates", [])]
        filters = SearchFilters.model_validate(state["filters"])
        ctx = RankContext(
            needs=state.get("needs", []),
            filters=filters,
            candidates=candidates,
            total=total,
            limit=self._deps.shown_limit,
        )
        ranking, degraded = await self._think("rank", ctx)
        picks = validate_picks(ranking, candidates, self._deps.shown_limit)

        relaxations = [entry["note"] for entry in state.get("relaxations", [])]
        notes = state.get("filter_notes", [])
        items = [
            {"number": number, "listing": listing.model_dump(mode="json"), "reason": reason}
            for number, (listing, reason) in enumerate(picks, start=1)
        ]
        message = ai_message(
            render.render_listings(ranking.summary, picks, total, relaxations),
            kind="listings",
            payload={
                "summary": ranking.summary,
                "items": items,
                "total": total,
                "relaxations": relaxations,
                "notes": notes,
            },
            degraded=degraded,
        )
        return {
            "shown": [{"listing": item["listing"], "reason": item["reason"]} for item in items],
            "messages": [message],
            "candidates": [],  # no longer needed; keeps checkpoints small
        }

    async def no_results(self, state: AgentState) -> dict:
        _step("no_results")
        filters = SearchFilters.model_validate(state["filters"])
        chips = describe(filters)

        # "What if" counts: how many listings would match with one constraint removed.
        hints: list[tuple[int, str]] = []
        for key in dict.fromkeys(chip.key for chip in chips):
            count = await self._deps.source.count(without(filters, key))
            if count:
                label = ", ".join(chip.label for chip in chips if chip.key == key)
                hints.append((count, label))
        hints.sort(reverse=True)

        lines = []
        relaxations = [entry["note"] for entry in state.get("relaxations", [])]
        if relaxations:
            lines.append(
                "I could not find a single matching listing, even after I "
                + "; ".join(relaxations)
                + "."
            )
        else:
            lines.append("I could not find a single listing that matches.")
        lines += [f"Note: {note}." for note in state.get("filter_notes", [])]
        if hints:
            lines += ["", "The constraints that rule out the most cars:"]
            lines += [
                f"- Without “{label}”: {count} match{'es' if count != 1 else ''}"
                for count, label in hints[:3]
            ]
            lines += ["", "Tell me which of these you can loosen, or describe something different."]
        else:
            lines += [
                "",
                "No single constraint is responsible — try loosening two of them, "
                "or describe what matters most and I will start again.",
            ]
        return {"shown": [], "total_matches": 0, "messages": [ai_message("\n".join(lines))]}

    async def research_listing(self, state: AgentState) -> dict:
        number = state["decision"]["listing_number"]
        shown = shown_listings(state)
        on_screen = shown[number - 1]
        _step("research_listing", on_screen.title)

        listing = await self._deps.source.get(on_screen.id) or on_screen
        market = await self._deps.source.market_context(listing)
        requested = state.get("requested_filters")
        facts = derive_facts(
            listing, market, SearchFilters.model_validate(requested) if requested else None
        )
        if self._deps.researcher.enabled:
            _step("research_listing", f"Searching the web for {listing.make} {listing.model}")
        evidence = await self._deps.researcher.gather(listing)

        ctx = ReportContext(
            listing=listing, needs=state.get("needs", []), facts=facts, evidence=evidence
        )
        report, degraded = await self._think("report", ctx)
        report = enforce_grounding(report, evidence)

        message = ai_message(
            render.render_report(listing, report, facts, evidence),
            kind="report",
            payload={
                "number": number,
                "listing": listing.model_dump(mode="json"),
                "report": report.model_dump(),
                "market": market.model_dump(),
                "sources": [item.model_dump() for item in evidence],
                "web_search": self._deps.researcher.enabled,
            },
            degraded=degraded,
        )
        return {"selected_listing_id": listing.id, "messages": [message]}

    async def finish(self, state: AgentState) -> dict:
        return {"status": "ended"}


# ------------------------------------------------------------------ routing


def route_after_understand(state: AgentState) -> str:
    action = state["decision"]["action"]
    if action == "search":
        return "build_filters"
    if action == "inspect_listing":
        return "research_listing"
    if action == "end_conversation":
        return "finish"
    return "wait_for_user"  # ask_user and off_topic: the reply is already in the state


def route_after_search(state: AgentState) -> str:
    if state.get("total_matches", 0) > 0:
        return "rank_listings"
    filters = SearchFilters.model_validate(state["filters"])
    used = {entry["key"] for entry in state.get("relaxations", [])}
    return "relax_filters" if relax(filters, used) else "no_results"
