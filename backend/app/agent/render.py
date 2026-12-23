"""Plain-text renderings of structured results.

The UI draws cards from the structured payload attached to a message; the text
version is what the model sees in the transcript on later turns and what a client
without rich rendering would show.
"""

from app.agent.schemas import Evidence, ListingFacts, ListingReport
from app.listings.models import FUEL_LABELS, Listing, eur, km


def listing_headline(listing: Listing) -> str:
    return (
        f"{listing.title} — {eur(listing.price_eur)} · {km(listing.mileage_km)} · "
        f"{FUEL_LABELS[listing.fuel_type]} · {listing.transmission}"
    )


def relaxation_sentence(notes: list[str]) -> str:
    if not notes:
        return ""
    return "Nothing matched exactly, so I " + "; ".join(notes) + "."


def render_listings(
    summary: str, shown: list[tuple[Listing, str]], total: int, relaxations: list[str]
) -> str:
    lines = []
    if relaxations:
        lines += [relaxation_sentence(relaxations), ""]
    lines += [summary, ""]
    for number, (listing, reason) in enumerate(shown, start=1):
        lines.append(f"{number}. {listing_headline(listing)}")
        lines.append(f"   {reason}")
    if total > len(shown):
        lines += ["", f"Showing {len(shown)} of {total} matches."]
    lines += ["", "Ask for the details of any listing by its number, or tell me what to change."]
    return "\n".join(lines)


def render_report(
    listing: Listing, report: ListingReport, facts: ListingFacts, evidence: list[Evidence]
) -> str:
    def section(title: str, items: list[str]) -> list[str]:
        return [f"{title}:", *[f"- {item}" for item in items], ""] if items else []

    lines = [listing_headline(listing), "", report.verdict, ""]
    lines += section("Strengths", report.strengths)
    lines += section("Concerns", report.concerns)
    lines += section(
        "Known issues for this model",
        [
            f"{issue.claim} [{', '.join(str(n) for n in issue.source_numbers)}]"
            for issue in report.known_issues
        ],
    )
    lines += section("Ask the seller", report.questions_for_seller)
    lines += section("Could not be verified", report.evidence_gaps)
    lines += section("Sources", [f"[{item.n}] {item.title} — {item.url}" for item in evidence])
    return "\n".join(lines).rstrip()
