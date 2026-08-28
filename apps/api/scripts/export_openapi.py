"""Dumps the FastAPI app's OpenAPI schema to apps/api/openapi.json for frontend type generation
(docs/specs/frontend.md section 7). Deterministic given the same route/DTO code -- no live server,
no network call. Not part of dispatch_api's importable package surface.

Usage: uv run --no-sync python scripts/export_openapi.py
"""

import json
from pathlib import Path

from dispatch_api.api.app import app

_OUTPUT_PATH = Path(__file__).resolve().parent.parent / "openapi.json"


def main() -> None:
    schema = app.openapi()
    _OUTPUT_PATH.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n")
    print(f"wrote {_OUTPUT_PATH}")


if __name__ == "__main__":
    main()
