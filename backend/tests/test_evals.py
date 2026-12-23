"""The golden set doubles as a regression check for the rule-based brain."""

from app.agent.offline import OfflineBrain
from app.listings.models import summarise
from app.seed.generator import generate_listings
from evals.golden import build_cases
from evals.run import run_case

# Groups the rules are expected to get entirely right. The others ("context", "soft",
# "robustness", and unknown brands) are known limits of pattern matching.
SOLID_GROUPS = {"explicit", "negation", "traps", "multi-turn"}


async def test_rules_handle_every_explicit_request_in_the_golden_set():
    facets = summarise(generate_listings(1500))

    async def facets_now():
        return facets

    brain = OfflineBrain(facets_now)
    cases = [case for case in build_cases(facets) if case.group in SOLID_GROUPS]
    outcomes = [await run_case(brain, case, facets) for case in cases]

    failed = {
        o.case.id: {"missed": o.missed, "invented": o.invented} for o in outcomes if not o.passed
    }
    assert len(cases) >= 20
    assert failed == {}
