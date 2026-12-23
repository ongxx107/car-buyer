"""The state that flows through the graph and is checkpointed after every step.

Only plain JSON-compatible values are stored (dicts, lists, strings), never Pydantic
objects, so a checkpoint written by one version of the code stays readable by the next.
"""

from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], add_messages]
    """The conversation. Assistant messages carry structured payloads for the UI."""
    needs: list[str]
    """What the buyer wants, as short bullets. This is the agent's long-term memory."""
    decision: dict
    """The routing decision for the latest user message (a TurnDecision)."""
    requested_filters: dict | None
    """Filters as derived from the needs, before any relaxation."""
    filters: dict | None
    """Filters actually applied to the last search (possibly relaxed)."""
    filter_notes: list[str]
    relaxations: list[dict]
    """Constraints loosened during the last search: [{key, note}]."""
    candidates: list[dict]
    total_matches: int
    shown: list[dict]
    """Listings currently on screen, in order: [{listing, reason}]."""
    selected_listing_id: str | None
    status: Literal["active", "ended"]
