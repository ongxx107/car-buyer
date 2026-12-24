"""Shapes exchanged with the frontend."""

from datetime import datetime
from typing import Any, Literal

from langchain_core.messages import AnyMessage, HumanMessage
from pydantic import BaseModel, ConfigDict, Field

from app.agent.nodes import message_text
from app.listings.filters import FilterChip, SearchFilters, describe


class MessageDTO(BaseModel):
    id: str
    role: Literal["user", "assistant"]
    kind: Literal["text", "listings", "report"] = "text"
    text: str
    payload: dict[str, Any] | None = None
    degraded: bool = False
    """True when the model failed and the built-in rules produced this message."""


class AgentView(BaseModel):
    """The parts of the agent's state the UI shows next to the conversation."""

    needs: list[str] = Field(default_factory=list)
    filters: list[FilterChip] = Field(default_factory=list)
    relaxations: list[str] = Field(default_factory=list)
    total_matches: int | None = None


class SessionSnapshot(AgentView):
    id: str
    status: Literal["awaiting_user", "running", "ended"]
    messages: list[MessageDTO]


class SessionSummary(BaseModel):
    id: str
    title: str | None
    status: Literal["active", "ended"]
    updated_at: datetime


class NewMessage(BaseModel):
    # Whitespace around a message is not part of it, so a message of nothing else is
    # empty. The limits apply to what is left.
    model_config = ConfigDict(str_strip_whitespace=True)

    text: str = Field(min_length=1, max_length=2_000)


class BrainInfo(BaseModel):
    mode: Literal["claude", "offline"]
    model: str | None = None
    note: str | None = None


class WorkflowNode(BaseModel):
    id: str
    label: str


class Meta(BaseModel):
    brain: BrainInfo
    web_search: bool
    inventory_size: int
    makes: int
    workflow: list[WorkflowNode]
    mermaid: str


def to_message(message: AnyMessage) -> MessageDTO:
    extra = message.additional_kwargs
    return MessageDTO(
        id=message.id or "",
        role="user" if isinstance(message, HumanMessage) else "assistant",
        kind=extra.get("kind", "text"),
        text=message_text(message),
        payload=extra.get("payload"),
        degraded=bool(extra.get("degraded", False)),
    )


def view_fields(values: dict[str, Any]) -> dict[str, Any]:
    """Translate raw graph state keys into AgentView fields (only the keys present)."""
    view: dict[str, Any] = {}
    if "needs" in values:
        view["needs"] = values["needs"]
    if "filters" in values:
        filters = values["filters"]
        view["filters"] = (
            [chip.model_dump() for chip in describe(SearchFilters.model_validate(filters))]
            if filters
            else []
        )
    if "relaxations" in values:
        view["relaxations"] = [entry["note"] for entry in values["relaxations"]]
    if "total_matches" in values:
        view["total_matches"] = values["total_matches"]
    return view
