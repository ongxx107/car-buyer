"""Domain types for car listings."""

from datetime import datetime
from typing import Literal, get_args

from pydantic import BaseModel, computed_field

BodyType = Literal["hatchback", "sedan", "estate", "suv", "coupe", "convertible", "van"]
FuelType = Literal["petrol", "diesel", "hybrid", "plug_in_hybrid", "electric"]
Transmission = Literal["manual", "automatic"]
Drivetrain = Literal["fwd", "rwd", "awd"]
SellerType = Literal["dealer", "private"]
Feature = Literal[
    "navigation",
    "heated_seats",
    "parking_sensors",
    "rear_camera",
    "adaptive_cruise",
    "carplay",
    "led_headlights",
    "panoramic_roof",
    "leather_seats",
    "tow_bar",
    "keyless_entry",
    "lane_assist",
    "heat_pump",
    "isofix",
]
SortBy = Literal[
    "best_match", "price_asc", "price_desc", "mileage_asc", "year_desc", "newest_listed"
]

BODY_TYPES: tuple[str, ...] = get_args(BodyType)
FUEL_TYPES: tuple[str, ...] = get_args(FuelType)
FEATURES: tuple[str, ...] = get_args(Feature)

BODY_LABELS: dict[str, str] = {
    "hatchback": "hatchback",
    "sedan": "sedan",
    "estate": "estate",
    "suv": "SUV",
    "coupe": "coupé",
    "convertible": "convertible",
    "van": "van",
}
FUEL_LABELS: dict[str, str] = {
    "petrol": "petrol",
    "diesel": "diesel",
    "hybrid": "hybrid",
    "plug_in_hybrid": "plug-in hybrid",
    "electric": "electric",
}
DRIVETRAIN_LABELS: dict[str, str] = {
    "fwd": "front-wheel drive",
    "rwd": "rear-wheel drive",
    "awd": "all-wheel drive",
}
FEATURE_LABELS: dict[str, str] = {
    "navigation": "navigation",
    "heated_seats": "heated seats",
    "parking_sensors": "parking sensors",
    "rear_camera": "rear camera",
    "adaptive_cruise": "adaptive cruise control",
    "carplay": "Apple CarPlay / Android Auto",
    "led_headlights": "LED headlights",
    "panoramic_roof": "panoramic roof",
    "leather_seats": "leather seats",
    "tow_bar": "tow bar",
    "keyless_entry": "keyless entry",
    "lane_assist": "lane assist",
    "heat_pump": "heat pump",
    "isofix": "Isofix",
}


def eur(amount: int | float) -> str:
    return f"€{round(amount):,}"


def km(distance: int | float) -> str:
    return f"{round(distance):,} km"


class Listing(BaseModel):
    id: str
    source: str = "inventory"
    make: str
    model: str
    variant: str
    year: int
    price_eur: int
    mileage_km: int
    fuel_type: FuelType
    transmission: Transmission
    body_type: BodyType
    drivetrain: Drivetrain
    power_kw: int
    seats: int
    doors: int
    color: str
    features: list[str]
    electric_range_km: int | None = None
    owners: int
    accident_free: bool
    seller_type: SellerType
    seller_name: str
    city: str
    description: str
    listed_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def title(self) -> str:
        # Some variants already carry the model name ("EQA 250" for an EQA, "500e" for a 500).
        name = (
            self.variant if self.variant.startswith(self.model) else f"{self.model} {self.variant}"
        )
        return f"{self.year} {self.make} {name}"

    def one_line(self) -> str:
        """Compact, fact-only description used in prompts and plain-text messages."""
        parts = [
            self.title,
            eur(self.price_eur),
            km(self.mileage_km),
            FUEL_LABELS[self.fuel_type],
            self.transmission,
            BODY_LABELS[self.body_type],
            f"{self.power_kw} kW",
            f"{self.seats} seats",
        ]
        if self.electric_range_km:
            parts.append(f"{self.electric_range_km} km range")
        parts += [
            f"colour {self.color.lower()}",
            self.city,
            self.seller_type,
            f"{self.owners} owner{'s' if self.owners != 1 else ''}",
            "accident-free" if self.accident_free else "repaired accident damage",
        ]
        return " | ".join(parts)


class Facets(BaseModel):
    """What the inventory contains — given to the model so filters use real values."""

    total: int
    makes: dict[str, list[str]]
    cities: list[str]
    price_min_eur: int
    price_max_eur: int
    year_min: int
    year_max: int


def summarise(listings: list[Listing]) -> Facets:
    """Facets of an in-memory set of listings (the database computes its own in SQL)."""
    makes: dict[str, set[str]] = {}
    for listing in listings:
        makes.setdefault(listing.make, set()).add(listing.model)
    return Facets(
        total=len(listings),
        makes={make: sorted(models) for make, models in sorted(makes.items())},
        cities=sorted({listing.city for listing in listings}),
        price_min_eur=min(listing.price_eur for listing in listings),
        price_max_eur=max(listing.price_eur for listing in listings),
        year_min=min(listing.year for listing in listings),
        year_max=max(listing.year for listing in listings),
    )


class MarketContext(BaseModel):
    """How one listing compares with similar cars in the same inventory."""

    comparable_count: int
    median_price_eur: int | None = None
    median_mileage_km: int | None = None
    min_price_eur: int | None = None
    max_price_eur: int | None = None

    def price_delta_pct(self, price_eur: int) -> float | None:
        if not self.median_price_eur:
            return None
        return (price_eur - self.median_price_eur) / self.median_price_eur * 100
