"""The decision-making interface the workflow depends on.

The graph never talks to a model SDK directly. It asks a `Brain` four questions,
each with typed input and typed output. `ClaudeBrain` answers them with Claude;
`OfflineBrain` answers them with rules, which makes the whole workflow runnable
and testable without credentials and gives every model step a fallback.
"""

from typing import Protocol

from app.agent.schemas import (
    FilterContext,
    FilterExtraction,
    ListingReport,
    RankContext,
    Ranking,
    ReportContext,
    TurnContext,
    TurnDecision,
)


class BrainError(Exception):
    """A brain could not produce a usable answer (API failure, refusal, bad output)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class Brain(Protocol):
    name: str

    async def decide(self, ctx: TurnContext) -> TurnDecision:
        """Route the buyer's latest message and update the list of needs."""
        ...

    async def extract_filters(self, ctx: FilterContext) -> FilterExtraction:
        """Translate needs into search filters."""
        ...

    async def rank(self, ctx: RankContext) -> Ranking:
        """Choose the best candidates and say why."""
        ...

    async def report(self, ctx: ReportContext) -> ListingReport:
        """Write a buyer's briefing on one listing from the evidence given."""
        ...
