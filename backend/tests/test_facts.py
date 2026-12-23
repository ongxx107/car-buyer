from app.agent.facts import derive_facts
from app.listings.filters import SearchFilters
from app.listings.models import Listing, MarketContext
from tests.conftest import TODAY


def car(listings: list[Listing], **changes) -> Listing:
    base = {"year": 2021, "mileage_km": 60_000, "price_eur": 20_000, "owners": 2,
            "accident_free": True, "seller_type": "dealer", "features": []}  # fmt: skip
    return listings[0].model_copy(update={**base, **changes})


def market(median: int, count: int = 8) -> MarketContext:
    return MarketContext(comparable_count=count, median_price_eur=median)


def test_price_is_compared_with_the_median_of_comparable_listings(listings):
    cheap = derive_facts(car(listings), market(24_000), today=TODAY)
    assert any("Priced 17% below the median (€24,000) of 8" in s for s in cheap.strengths)

    dear = derive_facts(car(listings), market(17_000), today=TODAY)
    assert any("Priced 18% above" in c for c in dear.concerns)

    fair = derive_facts(car(listings), market(20_400), today=TODAY)
    assert any("Priced in line with" in s for s in fair.strengths)


def test_too_few_comparables_is_reported_as_a_gap_not_a_verdict(listings):
    facts = derive_facts(car(listings), market(30_000, count=2), today=TODAY)

    assert not any("Priced" in text for text in facts.strengths + facts.concerns)
    assert any("too few for a price comparison" in gap for gap in facts.gaps)


def test_history_and_seller_observations(listings):
    risky = derive_facts(
        car(listings, owners=4, accident_free=False, seller_type="private", mileage_km=150_000),
        None,
        today=TODAY,
    )
    assert "4 previous owners" in risky.concerns
    assert any("accident damage" in c for c in risky.concerns)
    assert any("Private sale" in c for c in risky.concerns)
    assert any("High mileage for its age (about 30,000 km per year)" in c for c in risky.concerns)

    tidy = derive_facts(car(listings, owners=1, mileage_km=20_000), None, today=TODAY)
    assert "One previous owner" in tidy.strengths
    assert any("Low mileage for its age" in s for s in tidy.strengths)


def test_compares_against_what_the_buyer_originally_asked_for(listings):
    asked = SearchFilters(price_max_eur=18_000, features=["tow_bar", "navigation"])
    facts = derive_facts(car(listings, features=["navigation"]), None, asked, today=TODAY)

    assert "Missing equipment you asked for: tow bar" in facts.concerns
    assert "€2,000 above your budget" in facts.concerns
