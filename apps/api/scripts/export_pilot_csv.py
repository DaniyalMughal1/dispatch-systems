"""Exports the `pilot` sample dataset to a CSV bundle matching the connector's exact schema
(dispatch_api.connectors.csv.columns), for the pilot-readiness browser smoke test
(docs/specs/pilot-readiness.md section 12). Thin wrapper over shadow_pilot.csv_bundle, which
the shadow-pilot runner also uses. Not part of dispatch_api's importable package surface.

Usage: uv run --no-sync python scripts/export_pilot_csv.py <output_dir> [dataset_name]
"""

import sys
from pathlib import Path

import sample_data
from shadow_pilot.csv_bundle import write_csv_bundle


def main() -> None:
    out_dir = Path(sys.argv[1])
    dataset_name = sys.argv[2] if len(sys.argv) > 2 else "pilot"
    dataset = sample_data.load_dataset(dataset_name)
    written = write_csv_bundle(dataset.request, out_dir)
    print(f"wrote {dataset_name} CSV bundle ({len(written)} files) to {out_dir}")


if __name__ == "__main__":
    main()
