from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dispatch_supervisor.context import ContextBuilder, FactBundleBuilder, PlanningContextBuilder
from dispatch_supervisor.decisions import DecisionCache
from dispatch_supervisor.project_decisions import load_project_decisions


def test_context_includes_required_docs_allowed_target_and_related_test(git_repo: Path) -> None:
    source = git_repo / "apps/api/src/dispatch_api/example.py"
    test = git_repo / "apps/api/tests/test_example.py"
    source.parent.mkdir(parents=True)
    test.parent.mkdir(parents=True)
    source.write_text("def example() -> int:\n    return 1\n", encoding="utf-8")
    test.write_text("def test_example() -> None:\n    assert True\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add source"], cwd=git_repo, check=True)

    manifest = ContextBuilder(git_repo).build(
        git_repo / "docs/spec.md",
        ("apps/api/src/dispatch_api/example.py",),
    )

    assert "CLAUDE.md" in manifest.included_files
    assert "docs/BUILD_PLAN.md" in manifest.included_files
    assert "docs/PROJECT_DECISIONS.md" in manifest.included_files
    assert "Current stage: phase-3d" in manifest.content
    assert "supervisor-build-plan" not in manifest.content
    assert "Use the approved sentence" in manifest.content
    assert "supervisor-project-decisions" not in manifest.content
    assert "apps/api/src/dispatch_api/example.py" in manifest.included_files
    assert "apps/api/tests/test_example.py" in manifest.included_files
    assert "README.md" not in manifest.included_files
    assert "docs/ARCHITECTURE.md" not in manifest.included_files


def test_context_requires_an_explicit_allowed_path(git_repo: Path) -> None:
    try:
        ContextBuilder(git_repo).build(git_repo / "docs/spec.md", ())
    except ValueError as error:
        assert "explicit allowed path" in str(error)
    else:
        raise AssertionError("missing allowed paths should fail")


def test_project_decisions_are_loaded_as_settled_facts(git_repo: Path) -> None:
    loaded = load_project_decisions(git_repo)
    manifest = ContextBuilder(git_repo).build(git_repo / "docs/spec.md", ("README.md",))
    facts = FactBundleBuilder(git_repo).build(manifest)

    assert loaded.decisions[0].decision_id == "approved-sentence"
    assert facts.facts["settled_decisions"][0] == {
        "id": "approved-sentence",
        "decision": "Use the approved sentence",
        "why": "The wording was approved.",
        "section": "Documentation",
        "source": "docs/PROJECT_DECISIONS.md",
        "affected_paths": [],
    }
    assert facts.facts["document_facts"]["docs/PROJECT_DECISIONS.md"] == [
        "- [approved-sentence] Documentation: Use the approved sentence"
    ]


def test_architecture_is_loaded_only_for_architecture_work(git_repo: Path) -> None:
    ordinary = ContextBuilder(git_repo).build(git_repo / "docs/spec.md", ("README.md",))
    architecture = ContextBuilder(git_repo).build(
        git_repo / "docs/spec.md", ("docs/ARCHITECTURE.md",)
    )

    assert "docs/ARCHITECTURE.md" not in ordinary.included_files
    assert "docs/ARCHITECTURE.md" in architecture.included_files


def test_planning_context_contains_only_bounded_planning_inputs(git_repo: Path) -> None:
    manifest = ContextBuilder(git_repo).build(git_repo / "docs/spec.md", ("README.md",))
    facts = FactBundleBuilder(git_repo, max_tokens=4_000).build(manifest)
    context = PlanningContextBuilder(git_repo, max_tokens=6_000).build(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
        facts=facts,
    )

    assert context.approximate_tokens <= 6_000
    assert '"task"' in context.content
    assert '"current_build_stage"' in context.content
    assert '"relevant_project_decisions"' in context.content
    assert '"inspection_summary"' in context.content
    assert "docs/ARCHITECTURE.md" not in context.content


def test_new_solver_target_inspects_dependencies_outside_write_allowlist(
    git_repo: Path,
) -> None:
    files = {
        "docs/spec.md": (
            "# Solver\nCreate solver.py using SchedulingRequest, DriverVehiclePairing, "
            "TravelTimeProvider, request validation, and evaluate_pairing_sequence.\n"
        ),
        "apps/api/src/dispatch_api/models.py": (
            "from dataclasses import dataclass\n\n"
            "@dataclass\nclass SchedulingRequest:\n    trips: list[str]\n\n"
            "@dataclass\nclass DriverVehiclePairing:\n    driver_id: str\n"
        ),
        "apps/api/src/dispatch_api/travel.py": (
            'class TravelTimeProvider:\n    """Return deterministic travel estimates."""\n'
        ),
        "apps/api/src/dispatch_api/constraints.py": (
            "from dispatch_api.models import DriverVehiclePairing, SchedulingRequest\n"
            "from dispatch_api.travel import TravelTimeProvider\n\n"
            "def evaluate_pairing_sequence(\n"
            "    request: SchedulingRequest, pairing: DriverVehiclePairing, "
            "provider: TravelTimeProvider\n"
            ") -> tuple[str, ...]:\n"
            '    """Return every hard-constraint violation for one pairing."""\n'
            "    private_implementation_detail = 'must not be dumped into context'\n"
            "    return (private_implementation_detail,)\n"
        ),
        "apps/api/src/dispatch_api/validation.py": (
            "from dispatch_api.models import SchedulingRequest\n\n"
            "def validate_scheduling_request(request: SchedulingRequest) -> tuple[str, ...]:\n"
            '    """Return all input validation errors."""\n'
            "    return ()\n"
        ),
        "apps/api/src/dispatch_api/service.py": (
            "from dispatch_api.models import SchedulingRequest\n"
            "from dispatch_api.validation import validate_scheduling_request\n\n"
            "def validate_before_scheduling(request: SchedulingRequest) -> tuple[str, ...]:\n"
            "    return validate_scheduling_request(request)\n"
        ),
        "apps/api/tests/test_models.py": "from dispatch_api.models import SchedulingRequest\n",
        "apps/api/tests/test_constraints.py": (
            "from dispatch_api.constraints import evaluate_pairing_sequence\n"
        ),
        "apps/api/tests/test_validation.py": (
            "from dispatch_api.validation import validate_scheduling_request\n"
        ),
        "apps/api/tests/test_travel.py": "from dispatch_api.travel import TravelTimeProvider\n",
    }
    for relative, content in files.items():
        path = git_repo / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add solver dependencies"], cwd=git_repo, check=True)

    writable_paths = (
        "apps/api/src/dispatch_api/solver.py",
        "apps/api/tests/test_solver.py",
    )
    manifest = ContextBuilder(git_repo, max_lines=500).build(
        git_repo / "docs/spec.md", writable_paths
    )
    facts = FactBundleBuilder(git_repo).build(manifest)

    dependencies = {
        "apps/api/src/dispatch_api/models.py",
        "apps/api/src/dispatch_api/constraints.py",
        "apps/api/src/dispatch_api/validation.py",
        "apps/api/src/dispatch_api/travel.py",
    }
    relevant_tests = {
        "apps/api/tests/test_models.py",
        "apps/api/tests/test_constraints.py",
        "apps/api/tests/test_validation.py",
        "apps/api/tests/test_travel.py",
    }
    assert dependencies | relevant_tests <= set(manifest.included_files)
    assert manifest.writable_paths == writable_paths
    assert dependencies | relevant_tests <= set(manifest.read_only_files)
    assert "apps/api/src/dispatch_api/service.py" in manifest.read_only_files
    assert dependencies | relevant_tests <= set(facts.facts["inspected_read_only_files"])
    assert facts.facts["writable_paths"] == list(writable_paths)
    assert "evaluate_pairing_sequence" in " ".join(
        facts.facts["signatures"]["apps/api/src/dispatch_api/constraints.py"]
    )
    assert "SchedulingRequest" in " ".join(
        facts.facts["types"]["apps/api/src/dispatch_api/models.py"]
    )
    assert "hard-constraint violation" in " ".join(
        facts.facts["contracts"]["apps/api/src/dispatch_api/constraints.py"]
    )
    assert facts.facts["callers"]["validate_scheduling_request"] == [
        "apps/api/src/dispatch_api/service.py:5"
    ]
    assert set(facts.facts["relevant_tests"]) >= relevant_tests
    assert "class SchedulingRequest:" in manifest.content
    assert "    trips: list[str]" in manifest.content
    assert "must not be dumped into context" not in manifest.content
    assert manifest.line_count <= 500
    assert facts.approximate_tokens < 5_000


def test_context_rejects_a_spec_outside_the_repository(git_repo: Path) -> None:
    outside_spec = git_repo.parent / "outside-spec.md"
    outside_spec.write_text("external content", encoding="utf-8")

    with pytest.raises(FileNotFoundError, match="required context file"):
        ContextBuilder(git_repo).build(outside_spec, ("README.md",))


def test_stale_decision_is_not_loaded(git_repo: Path) -> None:
    cache = DecisionCache(git_repo)
    architecture = git_repo / "docs/ARCHITECTURE.md"
    cache.append(
        decision_id="d1",
        decision="Keep the interface narrow",
        why="The current feature needs one caller",
        scope="repo",
        approved_by="tester",
        source_spec="docs/spec.md",
        source_paths=(architecture,),
    )
    assert [item.decision_id for item in cache.active(git_repo)] == ["d1"]

    architecture.write_text("# Architecture\nChanged.\n", encoding="utf-8")

    assert cache.active(git_repo) == ()
    assert cache.stale(git_repo)[0].decision_id == "d1"
    assert cache.changed_sources(cache.stale(git_repo)[0], git_repo) == ("docs/ARCHITECTURE.md",)


def test_fact_bundle_extracts_compact_code_facts_and_reuses_cache(git_repo: Path) -> None:
    source = git_repo / "apps/api/src/dispatch_api/example.py"
    caller = git_repo / "apps/api/tests/test_example.py"
    source.parent.mkdir(parents=True)
    caller.parent.mkdir(parents=True)
    source.write_text(
        "from pathlib import Path\n\n"
        "class Result:\n"
        "    value: int\n\n"
        "def calculate(path: Path, scale: int = 1) -> Result:\n"
        "    return Result()\n",
        encoding="utf-8",
    )
    caller.write_text(
        "from dispatch_api.example import calculate\n\n"
        "def test_calculate() -> None:\n"
        "    calculate(None)\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "."], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add source"], cwd=git_repo, check=True)
    manifest = ContextBuilder(git_repo).build(
        git_repo / "docs/spec.md",
        ("apps/api/src/dispatch_api/example.py",),
    )

    first = FactBundleBuilder(git_repo).build(manifest)
    second = FactBundleBuilder(git_repo).build(manifest)

    assert first.cache_hit is False
    assert second.cache_hit is True
    signatures = first.facts["signatures"]["apps/api/src/dispatch_api/example.py"]
    assert any("calculate" in signature and "Result" in signature for signature in signatures)
    assert "pathlib: Path" in first.facts["imports"]["apps/api/src/dispatch_api/example.py"]
    assert first.facts["callers"]["calculate"] == ["apps/api/tests/test_example.py:4"]
    assert first.facts["relevant_tests"] == ["apps/api/tests/test_example.py"]
    assert "docs/BUILD_PLAN.md" in first.source_hashes
    build_plan_facts = first.facts["document_facts"]["docs/BUILD_PLAN.md"]
    assert build_plan_facts[0] == "- Current stage: phase-3d (Scheduler)"
    assert all("supervisor-build-plan" not in fact for fact in build_plan_facts)
