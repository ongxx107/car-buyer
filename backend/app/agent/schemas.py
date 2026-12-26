"""Structured outputs the model must produce, and the inputs each step receives.

The output models double as JSON schemas for Claude's structured outputs. Every
field is required and uses `| None` or an empty list for "not specified", so a reply
always has a valid place for a missing value.
"""

from dataclasses import dataclass, field
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

from app.listings.filters import SearchFilters
from app.listings.models import (
    BodyType,
    Drivetrain,
    Facets,
    Feature,
    FuelType,
    Listing,
    MarketContext,
    SellerType,
    SortBy,
    Transmission,
)

Action = Literal["ask_user", "search", "inspect_listing", "end_conversation", "off_topic"]


class TurnDecision(BaseModel):
    """What the assistant does in response to the buyer's latest message."""

    action: Action
    needs: list[str] = Field(
        description="Complete, updated list of what the buyer wants, one short bullet each."
    )
    listing_number: int | None = Field(
        description="For inspect_listing: the on-screen number of the listing. Otherwise null."
    )
    reply: str = Field(description="What the assistant says to the buyer next.")


class FilterExtraction(BaseModel):
    """Search filters derived from the buyer's needs. Unset means no constraint."""

    makes: list[str]
    models: list[str]
    body_types: list[BodyType]
    fuel_types: list[FuelType]
    transmission: Transmission | None
    drivetrain: Drivetrain | None
    price_min_eur: int | None
    price_max_eur: int | None
    year_min: int | None
    year_max: int | None
    mileage_max_km: int | None
    power_min_kw: int | None
    seats_min: int | None
    electric_range_min_km: int | None
    features: list[Feature]
    seller_type: SellerType | None
    accident_free_only: bool
    owners_max: int | None
    cities: list[str]
    sort_by: SortBy

    @classmethod
    def from_filters(cls, filters: SearchFilters) -> "FilterExtraction":
        return cls.model_validate(filters.model_dump())


class RankedPick(BaseModel):
    listing_id: str = Field(description="Id of a candidate listing, copied exactly.")
    reason: str = Field(description="One sentence on why it fits this buyer.")


class Ranking(BaseModel):
    summary: str = Field(description="One or two sentences on the results overall.")
    picks: list[RankedPick]


class SourcedClaim(BaseModel):
    claim: str
    source_numbers: list[int] = Field(
        description="Numbers of the search results that support the claim."
    )


class ListingReport(BaseModel):
    verdict: str
    strengths: list[str]
    concerns: list[str]
    known_issues: list[SourcedClaim]
    questions_for_seller: list[str]
    evidence_gaps: list[str]


# ------------------------------------------------------------------ step inputs


class Evidence(BaseModel):
    """One web search result, numbered so claims can cite it."""

    n: int
    title: str
    url: str
    snippet: str


class ListingFacts(BaseModel):
    """Observations computed from inventory data, not written by a model."""

    strengths: list[str] = Field(default_factory=list)
    concerns: list[str] = Field(default_factory=list)
    gaps: list[str] = Field(default_factory=list)
    market: MarketContext | None = None


@dataclass(frozen=True)
class Turn:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class TurnContext:
    transcript: list[Turn]
    """Recent turns, oldest first. The buyer's latest message is last."""
    user_messages: list[str]
    """What the buyer has said about the car they want, the latest message last.
    Earlier requests for a report on a listing are not among them."""
    needs: list[str]
    shown: list[Listing] = field(default_factory=list)
    """Listings currently on screen, in display order (number = index + 1)."""


@dataclass(frozen=True)
class FilterContext:
    needs: list[str]
    user_messages: list[str]
    facets: Facets
    today: date


@dataclass(frozen=True)
class RankContext:
    needs: list[str]
    filters: SearchFilters
    candidates: list[Listing]
    total: int
    limit: int


@dataclass(frozen=True)
class ReportContext:
    listing: Listing
    needs: list[str]
    facts: ListingFacts
    evidence: list[Evidence]
