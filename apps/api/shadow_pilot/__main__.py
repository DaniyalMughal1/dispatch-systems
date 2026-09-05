"""CLI entry point: `uv run python -m shadow_pilot --help` (run from apps/api)."""

import argparse
import sys
from pathlib import Path

from .runner import ShadowPilotOptions, exit_code_for, run_shadow_pilot


def _parse(argv: list[str]) -> ShadowPilotOptions:
    parser = argparse.ArgumentParser(
        prog="shadow_pilot",
        description=(
            "Run one operating day through the real import -> generate -> validate -> persist "
            "-> (approve + export) -> metrics -> reproducibility workflow and write a report."
        ),
    )
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--dataset", help="named synthetic sample dataset, e.g. pilot")
    source.add_argument("--csv-dir", type=Path, help="directory holding a connector CSV bundle")
    parser.add_argument("--out", type=Path, required=True, help="output directory for artifacts")
    parser.add_argument(
        "--provider",
        choices=("sample", "google"),
        default="sample",
        help="sample = SYNTHETIC straight-line routing; google = real Google Routes (needs key)",
    )
    parser.add_argument(
        "--database-url",
        help="SQLAlchemy URL (default: a fresh SQLite file inside --out). Never printed.",
    )
    parser.add_argument(
        "--approve",
        action="store_true",
        help="record an explicit approval of the generated proposal and export it",
    )
    parser.add_argument(
        "--fresh-process",
        dest="fresh_process",
        action="store_true",
        help="re-run generation in a child process with a different hash seed and compare",
    )
    parser.add_argument(
        "--no-fresh-process", dest="fresh_process", action="store_false", help=argparse.SUPPRESS
    )
    parser.set_defaults(fresh_process=False)
    parser.add_argument("--label", help="free-text label recorded in the report")
    parser.add_argument("--run-id", help="override the generated run id (tests only)")
    args = parser.parse_args(argv)
    return ShadowPilotOptions(
        out_dir=args.out,
        dataset=args.dataset,
        csv_dir=args.csv_dir,
        provider=args.provider,
        database_url=args.database_url,
        approve=args.approve,
        fresh_process=args.fresh_process,
        label=args.label,
        run_id=args.run_id,
    )


def main(argv: list[str] | None = None) -> int:
    options = _parse(sys.argv[1:] if argv is None else argv)
    report = run_shadow_pilot(options)
    summary = [f"shadow pilot run {report.run_id}: {report.outcome.status.upper()}"]
    if report.outcome.stage_failed:
        summary.append(f"  failed at {report.outcome.stage_failed}: {report.outcome.error}")
    if report.proposal and report.counts:
        summary.append(
            f"  proposal {report.proposal.proposal_id} fingerprint "
            f"{report.proposal.proposal_fingerprint}"
        )
        summary.append(
            f"  trips {report.counts.total_trips} total / {report.counts.assigned_trips} assigned "
            f"/ {report.counts.unresolved_trips} unresolved"
        )
    if report.validation:
        summary.append(f"  independent validation valid={report.validation.valid}")
    repro = report.reproducibility
    summary.append(
        f"  reproducible in-process={repro.in_process.identical} "
        f"fresh-process={repro.fresh_process.identical if repro.fresh_process.performed else 'n/a'}"
    )
    if report.export.requested:
        summary.append(f"  export {report.export.file or 'not produced'}")
    summary.append(f"  report {report.files.get('report_markdown')}")
    print("\n".join(summary))
    return exit_code_for(report)


if __name__ == "__main__":
    sys.exit(main())
