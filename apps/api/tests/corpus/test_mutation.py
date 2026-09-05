"""Mutation-style stress (sample_data.corpus.mutation): known-good days with one thing changed.

Asserted per mutation: the mutated day passes the whole oracle pipeline, and the SO1 maximum
moves only in the direction the contract allows (a tightening never gains a trip, a loosening
never loses one)."""

import pytest

from sample_data.corpus.generative import MEDIUM, SMALL, generate
from sample_data.corpus.mutation import Direction, from_sample_dataset, mutations_for
from sample_data.corpus.scenario import Scenario

from .runner import run_pipeline, run_scenario

BASES: list[Scenario] = [
    from_sample_dataset("tiny"),
    from_sample_dataset("normal"),
    from_sample_dataset("wheelchair_heavy"),
    from_sample_dataset("pilot"),
    generate(1, SMALL),
    generate(2, MEDIUM),
]
SLOW_BASES: list[Scenario] = [from_sample_dataset("shadow")]
"""42-trip days: ~4s per mutation, so they run under `-m benchmark`."""


def _cases() -> list[tuple[Scenario, str]]:
    return [(base, m.name) for base in BASES for m in mutations_for(base)]


@pytest.mark.parametrize(
    ("base", "mutation_name"), _cases(), ids=lambda x: x if isinstance(x, str) else x.name
)
def test_single_mutation_changes_only_in_explainable_ways(
    base: Scenario, mutation_name: str
) -> None:
    mutation = next(m for m in mutations_for(base) if m.name == mutation_name)
    mutated = mutation.apply(base)
    before = len(run_pipeline(base).result.assignments)
    outcome = run_scenario(mutated)
    assert outcome is not None
    after = len(outcome.result.assignments)
    if mutation.direction is Direction.TIGHTEN:
        assert after <= before, f"{mutated.name}: tightening gained trips ({before} -> {after})"
    elif mutation.direction is Direction.LOOSEN:
        assert after >= before, f"{mutated.name}: loosening lost trips ({before} -> {after})"


def test_sample_datasets_pass_the_oracle_unmutated() -> None:
    for base in BASES:
        run_scenario(base)


@pytest.mark.benchmark
def test_slow_bases_and_their_mutations() -> None:
    for base in SLOW_BASES:
        before = len(run_pipeline(base).result.assignments)
        for mutation in mutations_for(base):
            outcome = run_scenario(mutation.apply(base))
            assert outcome is not None
            after = len(outcome.result.assignments)
            if mutation.direction is Direction.TIGHTEN:
                assert after <= before, mutation.name
            elif mutation.direction is Direction.LOOSEN:
                assert after >= before, mutation.name
