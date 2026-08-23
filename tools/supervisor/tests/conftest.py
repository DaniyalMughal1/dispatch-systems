from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


@pytest.fixture
def git_repo(tmp_path: Path) -> Path:
    files = {
        "CLAUDE.md": "# Rules\nKeep changes simple.\n",
        "docs/PRODUCT.md": "# Product\nMVP only.\n",
        "docs/ARCHITECTURE.md": "# Architecture\nNo decisions yet.\n",
        "docs/DEVELOPMENT_WORKFLOW.md": "# Workflow\nHuman approval is mandatory.\n",
        "docs/BUILD_PLAN.md": (
            "# Build plan\n\n```json supervisor-build-plan\n"
            '{"version":1,"current_stage":"phase-3d","stages":['
            '{"id":"phase-3c","title":"Constraints","status":"complete",'
            '"summary":"Constraint foundation exists."},'
            '{"id":"phase-3d","title":"Scheduler","status":"active",'
            '"summary":"Build the deterministic scheduler."},'
            '{"id":"frontend","title":"Frontend","status":"planned",'
            '"summary":"Build the operator UI."}]}'
            "\n```\n\n## Not yet\n\n- Frontend.\n\n## Development loop\n\n"
            "Spec, approve, build, test.\n\n## MVP success metric\n\nZero violations.\n"
        ),
        "docs/PROJECT_DECISIONS.md": (
            "# Project decisions\n\n```json supervisor-project-decisions\n"
            '{"version":1,"decisions":[{"id":"approved-sentence",'
            '"section":"Documentation","decision":"Use the approved sentence",'
            '"rationale":"The wording was approved."}]}\n```\n'
        ),
        "docs/spec.md": "# Feature spec\nUpdate the ordinary documentation.\n",
        "README.md": "# Before\n",
        ".gitignore": ".supervisor/\n",
    }
    for relative, content in files.items():
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    _run(tmp_path, "git", "init")
    _run(tmp_path, "git", "config", "user.email", "supervisor-tests@example.invalid")
    _run(tmp_path, "git", "config", "user.name", "Supervisor Tests")
    _run(tmp_path, "git", "add", ".")
    _run(tmp_path, "git", "commit", "-m", "initial")
    return tmp_path


def _run(cwd: Path, *command: str) -> None:
    subprocess.run(command, cwd=cwd, check=True, capture_output=True, text=True)
