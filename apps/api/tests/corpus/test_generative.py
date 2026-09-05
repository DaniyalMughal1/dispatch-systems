"""Validator-as-oracle over seeded random days (sample_data.corpus.generative).

Default suite: a modest seed range per profile. `-m benchmark`: a much larger sweep. If a seed
ever fails, keep it: add it to PINNED_SEEDS so it stays a permanent regression fixture even when
the default range moves.
"""

import pytest

from sample_data.corpus.generative import PROFILES, Profile, generate

from .runner import run_scenario

DEFAULT_SEEDS = range(12)
SWEEP_SEEDS = range(150)
PINNED_SEEDS: dict[str, tuple[int, ...]] = {}
"""Seeds that once exposed a defect, by profile name. Never remove an entry."""


def _ids(profile: Profile) -> str:
    return profile.name


@pytest.mark.parametrize("profile", PROFILES, ids=_ids)
@pytest.mark.parametrize("seed", DEFAULT_SEEDS)
def test_generated_day_passes_the_oracle(profile: Profile, seed: int) -> None:
    run_scenario(generate(seed, profile))


@pytest.mark.parametrize(
    ("profile_name", "seed"),
    [(name, seed) for name, seeds in PINNED_SEEDS.items() for seed in seeds],
)
def test_pinned_regression_seed(profile_name: str, seed: int) -> None:
    profile = next(p for p in PROFILES if p.name == profile_name)
    run_scenario(generate(seed, profile))


@pytest.mark.benchmark
@pytest.mark.parametrize("profile", PROFILES, ids=_ids)
def test_generated_day_sweep(profile: Profile) -> None:
    failures: list[str] = []
    for seed in SWEEP_SEEDS:
        try:
            run_scenario(generate(seed, profile))
        except AssertionError as exc:  # keep sweeping, report every failing seed
            failures.append(f"seed {seed}: {exc}")
        except Exception as exc:  # noqa: BLE001 -- a raise on valid input is itself a finding
            failures.append(f"seed {seed}: {type(exc).__name__}: {exc}")
    assert not failures, "\n".join(failures)


def test_generation_is_deterministic() -> None:
    for profile in PROFILES:
        a = generate(3, profile)
        b = generate(3, profile)
        assert a.request == b.request
