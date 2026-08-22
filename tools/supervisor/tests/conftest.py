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
