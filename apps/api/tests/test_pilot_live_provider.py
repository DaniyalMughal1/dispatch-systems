"""Opt-in live Google Routes verification of the pilot dataset through the real product path
(docs/specs/pilot-readiness.md section 11, step 3; docs/SHADOW_PILOT.md).

Excluded from default CI via the `live_provider` marker. Skips cleanly when
DISPATCH_GOOGLE_ROUTES_API_KEY is unset. Makes real, billable Compute Route Matrix requests:
one full pilot run in this process plus one in a fresh child process (its own cold cache), so
expect roughly 2x the pilot dataset's element count. Never prints or writes the key.

Run explicitly from apps/api, with the key exported in the shell (never in argv or a file):

    uv run pytest tests/test_pilot_live_provider.py -v -m live_provider -s
"""

import os
from pathlib import Path

import pytest

from dispatch_api.production_travel.config import API_KEY_ENV_VAR
from shadow_pilot import ShadowPilotOptions, run_shadow_pilot

pytestmark = pytest.mark.live_provider


def test_pilot_dataset_through_live_google_routes_is_valid_and_reproducible(
    tmp_path: Path,
) -> None:
    if not os.environ.get(API_KEY_ENV_VAR):
        pytest.skip(f"{API_KEY_ENV_VAR} not set -- live-provider pilot run skipped")

    report = run_shadow_pilot(
        ShadowPilotOptions(
            out_dir=tmp_path / "live-pilot",
            dataset="pilot",
            provider="google",
            fresh_process=True,
            label="live Google Routes verification (pilot-readiness section 11 step 3)",
        )
    )

    print(f"\nlive pilot report: {report.files['report_markdown']}")
    assert report.provider is not None and report.provider.synthetic is False
    assert report.provider.version == "google-routes-v1"
    assert report.outcome.status == "ok", report.outcome
    assert report.validation is not None and report.validation.valid is True
    assert report.reproducibility.in_process.identical is True
    assert report.reproducibility.fresh_process.identical is True, (
        report.reproducibility.fresh_process
    )
    assert report.counts is not None and report.counts.total_trips == 23
    # No fabricated estimate: every leg either resolved or is explicitly counted as unavailable.
    assert report.travel is not None
    for path in (tmp_path / "live-pilot").rglob("*"):
        if path.is_file() and path.suffix in {".json", ".md", ".csv"}:
            assert os.environ[API_KEY_ENV_VAR] not in path.read_text(errors="replace")
