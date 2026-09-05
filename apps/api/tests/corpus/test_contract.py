"""Runs every contract fixture (A) and adversarial day (B) through the generic corpus runner."""

import pytest

from sample_data.corpus import REGISTRY, ScenarioBuilder

from .runner import run_scenario


def _name(build: ScenarioBuilder) -> str:
    return build().name


@pytest.mark.parametrize("build", REGISTRY, ids=_name)
def test_corpus_scenario(build: ScenarioBuilder) -> None:
    run_scenario(build())


def test_scenario_names_are_unique() -> None:
    names = [build().name for build in REGISTRY]
    assert len(names) == len(set(names)), sorted(n for n in names if names.count(n) > 1)
