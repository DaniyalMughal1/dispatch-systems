from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dispatch_supervisor.context import ContextBuilder, FactBundleBuilder
from dispatch_supervisor.decisions import DecisionCache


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
    assert "Current stage: phase-3d" in manifest.content
    assert "supervisor-build-plan" not in manifest.content
    assert "apps/api/src/dispatch_api/example.py" in manifest.included_files
    assert "apps/api/tests/test_example.py" in manifest.included_files
    assert "README.md" not in manifest.included_files


def test_context_requires_an_explicit_allowed_path(git_repo: Path) -> None:
    try:
        ContextBuilder(git_repo).build(git_repo / "docs/spec.md", ())
    except ValueError as error:
        assert "explicit allowed path" in str(error)
    else:
        raise AssertionError("missing allowed paths should fail")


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
