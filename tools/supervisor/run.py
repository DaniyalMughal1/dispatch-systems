# ruff: noqa: E402, I001
"""Repository-local bootstrap that is reliable inside Finder-hidden macOS virtualenvs."""

from __future__ import annotations

import sys
from pathlib import Path

SOURCE_ROOT = Path(__file__).resolve().parent / "src"
sys.path.insert(0, str(SOURCE_ROOT))

from dispatch_supervisor.cli import main  # noqa: E402


if __name__ == "__main__":
    raise SystemExit(main())
