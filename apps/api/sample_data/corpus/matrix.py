"""Print the scenario catalogue and challenge-coverage matrix for docs/STRESS_TEST_MATRIX.md.

    cd apps/api && uv run python -m sample_data.corpus.matrix

Output is Markdown. Results columns are filled in by running the suites (the doc records
them by hand from the test output, so the doc says what was actually observed).
"""

import sys
from collections import Counter, defaultdict

from . import REGISTRY, Category, Scenario
from .generative import PROFILES
from .provenance import FieldOrigin

BEHAVIOURS: tuple[str, ...] = (
    *(f"IV{i}" for i in range(1, 10)),
    "ID_UNIQUENESS",
    *(f"HC{i}" for i in range(1, 14)),
    "SO1",
    "SO2",
    "PROVIDER_FAILURE",
    "DETERMINISM",
    "TIE_BREAK",
    "RETURN_TRIP",
    "NUMERICAL",
    "EXPLANATION",
    "MUTATION",
)


def _expectation_text(scenario: Scenario) -> str:
    e = scenario.expect
    parts: list[str] = []
    if e.input_invariants is not None:
        return "IV rejects: " + ", ".join(sorted(e.input_invariants))
    if e.scheduled is not None:
        parts.append(f"scheduled = {{{', '.join(sorted(e.scheduled))}}}")
    if e.unscheduled is not None:
        parts.append(f"unscheduled = {{{', '.join(sorted(e.unscheduled))}}}")
    if e.min_scheduled is not None or e.max_scheduled is not None:
        lo = "?" if e.min_scheduled is None else str(e.min_scheduled)
        hi = "?" if e.max_scheduled is None else str(e.max_scheduled)
        parts.append(f"{lo} <= scheduled <= {hi}")
    for trip_id, codes in e.reason_codes.items():
        parts.append(f"{trip_id}: " + "+".join(sorted(c.value for c in codes)))
    if e.every_unscheduled_has:
        parts.append(
            "all unscheduled: " + "+".join(sorted(c.value for c in e.every_unscheduled_has))
        )
    if e.exact_total_lateness_seconds is not None:
        parts.append(f"lateness = {e.exact_total_lateness_seconds}s")
    parts.append("validator valid; every trip accounted; deterministic")
    return "; ".join(parts)


def _provenance_text(scenario: Scenario) -> str:
    origins = Counter(scenario.provenance.fields.values())
    if len(origins) == 1:
        return next(iter(origins)).value
    return ", ".join(f"{o.value}:{n}" for o, n in sorted(origins.items(), key=lambda x: x[0].value))


def catalogue(scenarios: list[Scenario]) -> str:
    lines = [
        "| Scenario | Category | Trips | Pairings | Provenance | Challenges | Expected |",
        "|---|---|---|---|---|---|---|",
    ]
    for s in scenarios:
        lines.append(
            f"| `{s.name}` | {s.category.value} | {len(s.request.trips)} | "
            f"{len(s.request.pairings)} | {_provenance_text(s)} | "
            f"{', '.join(sorted(s.challenges))} | {_expectation_text(s)} |"
        )
    return "\n".join(lines)


def coverage(scenarios: list[Scenario]) -> str:
    by_behaviour: dict[str, Counter[Category]] = defaultdict(Counter)
    for s in scenarios:
        for label in s.challenges:
            by_behaviour[label][s.category] += 1
    categories = [Category.CONTRACT, Category.ADVERSARIAL, Category.GENERATIVE]
    lines = [
        "| Behaviour | " + " | ".join(c.value for c in categories) + " | Total |",
        "|---|" + "---|" * (len(categories) + 1),
    ]
    for label in BEHAVIOURS:
        counts = by_behaviour.get(label, Counter())
        total = sum(counts.values())
        cells = " | ".join(str(counts.get(c, 0)) for c in categories)
        lines.append(f"| {label} | {cells} | {total}{' **(none)**' if total == 0 else ''} |")
    return "\n".join(lines)


def main() -> int:
    scenarios = [build() for build in REGISTRY]
    from .generative import generate

    generated = [generate(0, profile) for profile in PROFILES]
    print("## Scenario catalogue (A. contract, B. adversarial)\n")
    print(catalogue(scenarios))
    print("\n## Generative profiles (F), seed 0 shown\n")
    print(catalogue(generated))
    print("\n## Behaviour coverage (scenario counts by category)\n")
    print(coverage(scenarios + generated))
    print(
        f"\nTotals: {len(scenarios)} registry scenarios "
        f"({sum(1 for s in scenarios if s.category is Category.CONTRACT)} contract, "
        f"{sum(1 for s in scenarios if s.category is Category.ADVERSARIAL)} adversarial), "
        f"{len(PROFILES)} generative profiles."
    )
    origins = Counter(o for s in scenarios for o in s.provenance.fields.values())
    print(
        "Field-origin tags across the registry: "
        + ", ".join(f"{k.value}={v}" for k, v in origins.items())
    )
    assert FieldOrigin.ORIGINAL_PUBLIC_DATA not in origins  # public data lives in C/D only
    return 0


if __name__ == "__main__":
    sys.exit(main())
