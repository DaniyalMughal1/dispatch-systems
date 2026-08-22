from __future__ import annotations

import os
from pathlib import Path

import pytest

from dispatch_supervisor.models import GateCommand
from dispatch_supervisor.workspace import Workspace, WorkspaceError

README_PATCH = """diff --git a/README.md b/README.md
index b6fbd68..b2a8f66 100644
--- a/README.md
+++ b/README.md
@@ -1 +1,2 @@
 # Before
+After
"""


def test_patch_is_checked_and_applied_only_inside_scope(git_repo: Path) -> None:
    workspace = Workspace(git_repo)

    assert workspace.validate_patch(README_PATCH, ("README.md",)) == ("README.md",)
    workspace.apply_patch(README_PATCH, ("README.md",))

    assert (git_repo / "README.md").read_text(encoding="utf-8") == "# Before\nAfter\n"


def test_patch_outside_scope_stops_before_apply(git_repo: Path) -> None:
    workspace = Workspace(git_repo)

    with pytest.raises(WorkspaceError, match="outside the approved scope"):
        workspace.validate_patch(README_PATCH, ("docs/**",))

    assert (git_repo / "README.md").read_text(encoding="utf-8") == "# Before\n"


def test_patch_cannot_create_or_replace_a_symbolic_link(git_repo: Path) -> None:
    patch = """diff --git a/link b/link
new mode 120000
--- /dev/null
+++ b/link
@@ -0,0 +1 @@
+target
"""

    with pytest.raises(WorkspaceError, match="symbolic-link patches"):
        Workspace(git_repo).validate_patch(patch, ("link",))


def test_patch_cannot_traverse_an_existing_symbolic_link(git_repo: Path) -> None:
    outside = git_repo.parent / "outside"
    outside.mkdir()
    (outside / "file.md").write_text("Before\n", encoding="utf-8")
    os.symlink(outside, git_repo / "linked")
    patch = """diff --git a/linked/file.md b/linked/file.md
--- a/linked/file.md
+++ b/linked/file.md
@@ -1 +1 @@
-Before
+After
"""

    with pytest.raises(WorkspaceError, match="traverses a symbolic link"):
        Workspace(git_repo).validate_patch(patch, ("linked/**",))

    assert (outside / "file.md").read_text(encoding="utf-8") == "Before\n"


def test_public_api_change_is_semantic(git_repo: Path) -> None:
    source = git_repo / "module.py"
    source.write_text("def calculate(value: int) -> int:\n    return value\n", encoding="utf-8")
    workspace = Workspace(git_repo)
    workspace._git("add", "module.py")
    workspace._git("commit", "-m", "add module")
    baseline = workspace.head()
    source.write_text(
        "def calculate(value: int, scale: int = 1) -> int:\n    return value * scale\n",
        encoding="utf-8",
    )

    assert workspace.public_api_changed(baseline, ("module.py",))


def test_gate_timeout_is_a_failure(git_repo: Path) -> None:
    result = Workspace(git_repo).run_gate(
        GateCommand(
            name="slow",
            command=("python3", "-c", "import time; time.sleep(2)"),
            timeout_seconds=1,
        )
    )

    assert not result.passed
    assert result.return_code == 124
    assert "Timed out" in result.output
