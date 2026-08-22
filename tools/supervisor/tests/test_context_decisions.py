from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from dispatch_supervisor.context import ContextBuilder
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
