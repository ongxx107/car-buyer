"""Score a brain on the golden set.

    python -m evals.run                    # rule-based brain: free, deterministic
    python -m evals.run --brain claude --yes   # sends about 85 billed API requests

The same two steps the graph runs are run here — `decide` on every message, then
`extract_filters` — followed by the same normalisation, so the score reflects what
the search would actually be given.
"""

import argparse
import asyncio
import json
import sys
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from typing import Any

from app.agent.brain import Brain, BrainError
from app.agent.offline import OfflineBrain
from app.agent.schemas import FilterContext, Turn, TurnContext
from app.config import get_settings
from app.listings.filters import SearchFilters, normalize
from app.listings.models import Facets, summarise
from app.seed.generator import generate_listings
from evals.golden import Case, build_cases

TODAY = date(2026, 12, 23)  # fixed, so "no more than 5 years old" has one right answer
DEFAULTS = SearchFilters().model_dump()
RESULTS_DIR = Path(__file__).parent / "results"


@dataclass
class Outcome:
    case: Case
    got: dict[str, Any]
    missed: dict[str, Any]
    """Expected field -> what came out instead."""
    invented: dict[str, Any]
    """Constraints nobody asked for."""
    error: str | None = None

    @property
    def passed(self) -> bool:
        return not (self.missed or self.invented or self.error)


def _same(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(a) == sorted(b)
    return a == b


async def extract(brain: Brain, case: Case, facets: Facets) -> SearchFilters:
    needs: list[str] = []
    transcript: list[Turn] = []
    for count, message in enumerate(case.messages, start=1):
        transcript.append(Turn("user", message))
        decision = await brain.decide(
            TurnContext(
                transcript=list(transcript),
                user_messages=list(case.messages[:count]),
                needs=needs,
            )
        )
        needs = decision.needs
        transcript.append(Turn("assistant", decision.reply))

    extraction = await brain.extract_filters(
        FilterContext(needs=needs, user_messages=list(case.messages), facets=facets, today=TODAY)
    )
    filters, _ = normalize(SearchFilters.model_validate(extraction.model_dump()), facets)
    return filters


async def run_case(brain: Brain, case: Case, facets: Facets) -> Outcome:
    try:
        filters = (await extract(brain, case, facets)).model_dump()
    except BrainError as error:
        return Outcome(case, {}, {}, {}, error=error.reason)

    got = {key: value for key, value in filters.items() if not _same(value, DEFAULTS[key])}
    missed = {
        key: got.get(key) for key, wanted in case.expect.items() if not _same(filters[key], wanted)
    }
    invented = {
        key: value for key, value in got.items() if key not in case.expect and key not in case.free
    }
    return Outcome(case, got, missed, invented)


def report(name: str, outcomes: list[Outcome]) -> dict[str, Any]:
    groups: dict[str, list[Outcome]] = {}
    for outcome in outcomes:
        groups.setdefault(outcome.case.group, []).append(outcome)

    print(f"\nBrain: {name}\n")
    print(f"{'group':<12} {'passed':>8}")
    for group, members in groups.items():
        print(f"{group:<12} {sum(o.passed for o in members):>4} / {len(members)}")
    passed = sum(o.passed for o in outcomes)
    print(f"{'all':<12} {passed:>4} / {len(outcomes)}")
    print(
        f"\ncases with a missed constraint:   {sum(bool(o.missed) for o in outcomes)}"
        f"\ncases with an invented constraint: {sum(bool(o.invented) for o in outcomes)}"
    )

    failures = [o for o in outcomes if not o.passed]
    if failures:
        print("\nFailures")
    for outcome in failures:
        print(f"\n  [{outcome.case.group}/{outcome.case.id}] " + " | ".join(outcome.case.messages))
        if outcome.error:
            print(f"    error: {outcome.error}")
        for key, value in outcome.missed.items():
            print(f"    missed   {key}: wanted {outcome.case.expect[key]!r}, got {value!r}")
        for key, value in outcome.invented.items():
            print(f"    invented {key}: {value!r}")

    return {
        "brain": name,
        "passed": passed,
        "total": len(outcomes),
        "by_group": {
            group: {"passed": sum(o.passed for o in members), "total": len(members)}
            for group, members in groups.items()
        },
        "cases": [
            {
                "id": o.case.id,
                "group": o.case.group,
                "messages": list(o.case.messages),
                "passed": o.passed,
                "got": o.got,
                "missed": o.missed,
                "invented": o.invented,
                "error": o.error,
            }
            for o in outcomes
        ],
    }


async def build_brain(kind: str, facets: Facets) -> tuple[str, Brain]:
    async def facets_now() -> Facets:
        return facets

    if kind == "offline":
        return "offline rules", OfflineBrain(facets_now)

    from anthropic import AsyncAnthropic

    from app.agent.claude import ClaudeBrain

    settings = get_settings()
    brain = ClaudeBrain(
        AsyncAnthropic(timeout=60.0, max_retries=2),
        model=settings.anthropic_model,
        effort=settings.anthropic_effort,
        fallbacks=settings.anthropic_fallbacks,
    )
    await brain.check()
    return f"{settings.anthropic_model} (effort {settings.anthropic_effort})", brain


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--brain", choices=["offline", "claude"], default="offline")
    parser.add_argument("--yes", action="store_true", help="confirm billed API requests")
    parser.add_argument("--concurrency", type=int, default=4)
    args = parser.parse_args()

    facets = summarise(generate_listings(get_settings().seed_size))
    cases = build_cases(facets)

    if args.brain == "claude" and not args.yes:
        requests = sum(len(case.messages) + 1 for case in cases)
        print(f"This sends about {requests} requests to the Anthropic API, which are billed.")
        print("Run again with --yes to go ahead.")
        return 2

    try:
        name, brain = await build_brain(args.brain, facets)
    except BrainError as error:
        print(f"Claude cannot be used: {error.reason}", file=sys.stderr)
        return 1

    limit = asyncio.Semaphore(args.concurrency)

    async def guarded(case: Case) -> Outcome:
        async with limit:
            return await run_case(brain, case, facets)

    outcomes = await asyncio.gather(*(guarded(case) for case in cases))
    summary = report(name, list(outcomes))
    if spent := getattr(brain, "usage", None):
        summary["usage"] = asdict(spent)
        print(
            f"\nAPI usage: {spent.requests} requests, {spent.input_tokens:,} input tokens, "
            f"{spent.output_tokens:,} output tokens"
        )

    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{args.brain}.json"
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"\nDetails written to {path.relative_to(Path.cwd())}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
