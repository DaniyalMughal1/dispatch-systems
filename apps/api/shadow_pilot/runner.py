"""The shadow-pilot workflow. See the package docstring for what it is and is not.

Every product step below is an HTTP call into the real application in-process; this module never
calls dispatch_api.optimizer, independent_validator (except to re-run the validator as a second,
explicit check on the persisted proposal), or explanations for the schedule it evaluates.
"""

import hashlib
import io
import json
import os
import subprocess
import sys
import uuid
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import sample_data
from dispatch_api.api import create_app
from dispatch_api.api.auth import generate_api_token, hash_api_token
from dispatch_api.api.correlation import CORRELATION_ID_HEADER
from dispatch_api.api.dependencies import get_db_session, get_travel_time_provider
from dispatch_api.api.dto.schedule_result import proposal_row_to_domain_result
from dispatch_api.api.dto.scheduling_request import SchedulingRequestDTO
from dispatch_api.api.persistence.repository import (
    get_proposal,
    insert_api_credential,
    insert_organization,
)
from dispatch_api.api.persistence.session import build_engine, build_session_factory
from dispatch_api.explanations import SchedulingExplanation
from dispatch_api.independent_validator import validate_schedule
from dispatch_api.models import SchedulingRequest, SchedulingResult
from dispatch_api.production_travel import GoogleRoutesTravelTimeProvider
from dispatch_api.production_travel.config import API_KEY_ENV_VAR, MissingApiKeyError
from dispatch_api.production_travel.provider import PROVIDER_VERSION, ROUTING_MODE
from dispatch_api.travel import TravelTimeProvider
from sample_data.travel import SampleTravelTimeProvider

from . import report as rpt
from .csv_bundle import read_csv_bundle, write_csv_bundle
from .metrics import (
    compute_assignment_rows,
    compute_counts,
    compute_exceptions,
    compute_objective,
    compute_travel,
)

ProviderChoice = Literal["sample", "google"]

_API_ROOT = Path(__file__).resolve().parents[1]
_MIGRATIONS_DIR = _API_ROOT / "migrations"
_CHILD_HASH_SEEDS = ("4242", "4243")

EXIT_OK = 0
EXIT_PROVIDER = 2
EXIT_IMPORT = 3
EXIT_GENERATE = 4
EXIT_VALIDATION = 5
EXIT_REPRODUCIBILITY = 6
EXIT_EXPORT = 7

_STAGE_EXIT_CODES = {
    "provider": EXIT_PROVIDER,
    "import": EXIT_IMPORT,
    "generate": EXIT_GENERATE,
    "validation": EXIT_VALIDATION,
    "reproducibility": EXIT_REPRODUCIBILITY,
    "export": EXIT_EXPORT,
}


@dataclass(frozen=True)
class ShadowPilotOptions:
    out_dir: Path
    dataset: str | None = None
    csv_dir: Path | None = None
    provider: ProviderChoice = "sample"
    database_url: str | None = None
    approve: bool = False
    fresh_process: bool = False
    label: str | None = None
    run_id: str | None = None

    def __post_init__(self) -> None:
        if (self.dataset is None) == (self.csv_dir is None):
            raise ValueError("exactly one of dataset or csv_dir must be given")


class _StageFailure(Exception):
    def __init__(self, stage: str, error: dict[str, object]) -> None:
        super().__init__(f"{stage}: {error}")
        self.stage = stage
        self.error = error


def exit_code_for(report: rpt.ShadowPilotReport) -> int:
    if report.outcome.status == "ok":
        return EXIT_OK
    return _STAGE_EXIT_CODES.get(report.outcome.stage_failed or "", 1)


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _database_kind(url: str) -> str:
    # Never record the full URL: a PostgreSQL URL may carry credentials.
    return url.split(":", 1)[0]


def _resolve_input(options: ShadowPilotOptions, out_dir: Path) -> tuple[dict[str, bytes], Path]:
    if options.dataset is not None:
        bundle_dir = out_dir / "csv-bundle"
        dataset = sample_data.load_dataset(options.dataset)
        write_csv_bundle(dataset.request, bundle_dir)
    else:
        assert options.csv_dir is not None
        bundle_dir = options.csv_dir
    return read_csv_bundle(bundle_dir), bundle_dir


def _build_provider(choice: ProviderChoice) -> tuple[TravelTimeProvider, rpt.ProviderInfo]:
    if choice == "sample":
        return SampleTravelTimeProvider(), rpt.ProviderInfo(
            name="sample-straight-line",
            version="sample_data.travel.SampleTravelTimeProvider",
            routing_mode="straight-line haversine at a fixed 11 m/s",
            synthetic=True,
            api_key_env_var=None,
            note=(
                "SYNTHETIC routing: straight-line distance at a fixed speed. Travel figures "
                "are engineering estimates, not road routing."
            ),
        )
    try:
        provider = GoogleRoutesTravelTimeProvider()
    except MissingApiKeyError as exc:
        # The message names the env var only; it never contains a key value.
        raise _StageFailure("provider", {"code": "MISSING_API_KEY", "message": str(exc)}) from exc
    return provider, rpt.ProviderInfo(
        name="google-routes",
        version=PROVIDER_VERSION,
        routing_mode=ROUTING_MODE,
        synthetic=False,
        api_key_env_var=API_KEY_ENV_VAR,
        note=(
            "Real Google Routes Compute Route Matrix lookups (billable). The API key is read "
            "from the environment and is never written to any output."
        ),
    )


def _build_database(
    options: ShadowPilotOptions, out_dir: Path
) -> tuple[sessionmaker[Session], str]:
    url = options.database_url or f"sqlite:///{out_dir / 'shadow_pilot.sqlite'}"
    # No ini file on purpose: migrations/env.py only applies alembic.ini's logging config when
    # one is given, and its INFO lines are not part of this tool's output. The real migration
    # chain is still what runs -- script_location points at the same migrations directory.
    config = Config()
    config.set_main_option("script_location", str(_MIGRATIONS_DIR))
    config.set_main_option("sqlalchemy.url", url)
    command.upgrade(config, "head")
    return build_session_factory(build_engine(url)), url


SHADOW_PILOT_ORGANIZATION_NAME = "shadow-pilot"
SHADOW_PILOT_ACTOR_ID = "shadow-pilot-runner"


def _bootstrap_credential(session_factory: sessionmaker[Session]) -> tuple[uuid.UUID, str]:
    """Creates the runner's own organization and one credential in the throwaway run database
    (docs/specs/access-control.md section 3). The raw token lives only in this process's memory
    for the duration of the run -- never in the report, the artifacts, or a log line."""
    organization_id = uuid.uuid4()
    token = generate_api_token()
    session = session_factory()
    try:
        insert_organization(
            session, organization_id=organization_id, name=SHADOW_PILOT_ORGANIZATION_NAME
        )
        insert_api_credential(
            session,
            credential_id=uuid.uuid4(),
            organization_id=organization_id,
            token_hash=hash_api_token(token),
            actor_id=SHADOW_PILOT_ACTOR_ID,
        )
        session.commit()
    finally:
        session.close()
    return organization_id, token


def _build_client(
    session_factory: sessionmaker[Session], provider: TravelTimeProvider
) -> tuple[TestClient, uuid.UUID]:
    app = create_app()

    def _get_db_session() -> Iterator[Session]:
        session = session_factory()
        try:
            yield session
        finally:
            session.close()

    def _get_provider() -> TravelTimeProvider:
        return provider

    app.dependency_overrides[get_db_session] = _get_db_session
    app.dependency_overrides[get_travel_time_provider] = _get_provider
    organization_id, token = _bootstrap_credential(session_factory)
    client = TestClient(app, raise_server_exceptions=False)
    client.headers.update({"Authorization": f"Bearer {token}"})
    return client, organization_id


def _error_envelope(status_code: int, body: object) -> dict[str, object]:
    error: dict[str, object] = {"status_code": status_code}
    if isinstance(body, dict) and isinstance(body.get("error"), dict):
        for key in ("code", "message", "correlation_id"):
            error[key] = body["error"].get(key)
    return error


def _import(client: TestClient, files: dict[str, bytes]) -> dict[str, object]:
    uploads = {
        filename.removesuffix(".csv"): (filename, content, "text/csv")
        for filename, content in files.items()
    }
    response = client.post("/v1/imports/csv", files=uploads)
    if response.status_code != 200:
        raise _StageFailure("import", _error_envelope(response.status_code, response.json()))
    body = response.json()
    assert isinstance(body, dict)
    return body


def _import_summary(body: dict[str, object]) -> rpt.ImportSummary:
    provenance = body.get("provenance")
    counts: dict[str, dict[str, int]] = {
        "row_counts": {},
        "accepted_counts": {},
        "rejected_counts": {},
    }
    if isinstance(provenance, dict):
        for key in counts:
            value = provenance.get(key)
            if isinstance(value, dict):
                counts[key] = {str(k): int(v) for k, v in value.items()}
    import_errors = body.get("import_errors")
    row_errors = body.get("row_errors")
    return rpt.ImportSummary(
        success=bool(body.get("success")),
        row_counts=counts["row_counts"],
        accepted_counts=counts["accepted_counts"],
        rejected_counts=counts["rejected_counts"],
        import_errors=[e for e in import_errors if isinstance(e, dict)]
        if isinstance(import_errors, list)
        else [],
        row_errors=[e for e in row_errors if isinstance(e, dict)]
        if isinstance(row_errors, list)
        else [],
    )


def _generate(
    client: TestClient, request_json: dict[str, object], idempotency_key: str, correlation_id: str
) -> dict[str, object]:
    response = client.post(
        "/v1/schedules/generate",
        json=request_json,
        headers={"Idempotency-Key": idempotency_key, CORRELATION_ID_HEADER: correlation_id},
    )
    if response.status_code != 201:
        raise _StageFailure("generate", _error_envelope(response.status_code, response.json()))
    body = response.json()
    assert isinstance(body, dict)
    return body


def _proposal_info(body: dict[str, object]) -> rpt.ProposalInfo:
    metadata = body["metadata"]
    assert isinstance(metadata, dict)
    return rpt.ProposalInfo(
        proposal_id=str(body["proposal_id"]),
        proposal_version=int(str(body["proposal_version"])),
        kind=str(body["kind"]),
        objective_set=str(metadata["objective_set"]),
        input_fingerprint=str(metadata["input_fingerprint"]),
        proposal_fingerprint=str(metadata["proposal_fingerprint"]),
        correlation_id=str(metadata["correlation_id"]),
        generated_at=str(metadata["generated_at"]),
    )


def _load_persisted_proposal(
    session_factory: sessionmaker[Session], organization_id: uuid.UUID, proposal_id: str
) -> tuple[SchedulingResult, SchedulingExplanation]:
    session = session_factory()
    try:
        row = get_proposal(
            session, organization_id=organization_id, proposal_id=uuid.UUID(proposal_id)
        )
        if row is None:
            raise _StageFailure(
                "generate", {"code": "PROPOSAL_NOT_PERSISTED", "message": proposal_id}
            )
        schedule_json = row.canonical_schedule_json
        explanation_json = row.canonical_explanation_json
        assert isinstance(schedule_json, dict) and isinstance(explanation_json, dict)
        domain = proposal_row_to_domain_result(
            kind=row.kind,
            correlation_id=row.correlation_id,
            generated_at=row.created_at,
            objective_set=row.objective_set,
            input_fingerprint=row.input_fingerprint,
            proposal_fingerprint=row.proposal_fingerprint,
            canonical_schedule_json=schedule_json,
            canonical_explanation_json=explanation_json,
        )
    finally:
        session.close()
    return domain.schedule, domain.explanation


def _approve_and_export(
    client: TestClient, proposal: rpt.ProposalInfo, out_dir: Path, run_id: str, label: str | None
) -> rpt.ExportSummary:
    note = (
        f"shadow pilot rehearsal run {run_id}"
        + (f" ({label})" if label else "")
        + ": explicit approval of this exact proposal recorded by the shadow_pilot runner because "
        "the operator passed --approve. Not an operational dispatch decision; nothing is executed."
    )
    fingerprints = {
        "expected_proposal_fingerprint": proposal.proposal_fingerprint,
        "expected_input_fingerprint": proposal.input_fingerprint,
    }
    approve = client.post(
        f"/v1/schedules/{proposal.proposal_id}/approve",
        json={**fingerprints, "note": note},
        headers={"Idempotency-Key": f"shadow-{run_id}-approve"},
    )
    if approve.status_code != 201:
        raise _StageFailure("export", _error_envelope(approve.status_code, approve.json()))
    approval_id = str(approve.json()["approval_id"])

    export = client.post(
        f"/v1/schedules/{proposal.proposal_id}/exports",
        json=fingerprints,
        headers={"Idempotency-Key": f"shadow-{run_id}-export"},
    )
    if export.status_code != 200:
        raise _StageFailure("export", _error_envelope(export.status_code, export.json()))
    export_path = out_dir / "export.zip"
    export_path.write_bytes(export.content)
    export_id: str | None = None
    with zipfile.ZipFile(io.BytesIO(export.content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
    if isinstance(manifest, dict) and manifest.get("export_id") is not None:
        export_id = str(manifest["export_id"])
    return rpt.ExportSummary(
        requested=True,
        approval_id=approval_id,
        export_id=export_id,
        file=str(export_path),
        content_sha256=hashlib.sha256(export.content).hexdigest(),
        note=note,
    )


def _fresh_process_check(
    options: ShadowPilotOptions, parent_fingerprint: str, out_dir: Path
) -> rpt.ReproducibilityCheck:
    child_out = out_dir / "fresh-process"
    parent_seed = os.environ.get("PYTHONHASHSEED")
    child_seed = (
        _CHILD_HASH_SEEDS[0] if parent_seed != _CHILD_HASH_SEEDS[0] else _CHILD_HASH_SEEDS[1]
    )
    argv = [sys.executable, "-m", "shadow_pilot", "--out", str(child_out), "--no-fresh-process"]
    if options.dataset is not None:
        argv += ["--dataset", options.dataset]
    else:
        assert options.csv_dir is not None
        argv += ["--csv-dir", str(options.csv_dir)]
    argv += ["--provider", options.provider]
    if options.database_url is not None:
        argv += ["--database-url", options.database_url]
    env = {**os.environ, "PYTHONHASHSEED": child_seed}
    completed = subprocess.run(argv, cwd=_API_ROOT, env=env, capture_output=True, text=True)
    child_report_path = child_out / "shadow_report.json"
    if not child_report_path.is_file():
        return rpt.ReproducibilityCheck(
            performed=True,
            identical=None,
            detail=(
                f"child process (PYTHONHASHSEED={child_seed}) produced no report; exit code "
                f"{completed.returncode}; stderr tail: {completed.stderr[-500:]!r}"
            ),
        )
    child = json.loads(child_report_path.read_text())
    child_proposal = child.get("proposal")
    if not isinstance(child_proposal, dict):
        return rpt.ReproducibilityCheck(
            performed=True,
            identical=None,
            detail=(
                f"child process (PYTHONHASHSEED={child_seed}) failed before producing a "
                f"proposal: {child.get('outcome')}"
            ),
        )
    child_fingerprint = str(child_proposal["proposal_fingerprint"])
    identical = child_fingerprint == parent_fingerprint
    return rpt.ReproducibilityCheck(
        performed=True,
        identical=identical,
        detail=(
            f"parent PYTHONHASHSEED={parent_seed or 'unset (random)'}, child "
            f"PYTHONHASHSEED={child_seed}; proposal fingerprints "
            f"{'match' if identical else 'DIFFER'}"
        ),
        other_proposal_fingerprint=child_fingerprint,
    )


def run_shadow_pilot(options: ShadowPilotOptions) -> rpt.ShadowPilotReport:
    """Run the workflow and write `shadow_report.json` / `shadow_report.md` (plus the
    intermediate artifacts) into `options.out_dir`. Never raises for a failed stage: the
    returned report's `outcome` records where it stopped and why."""
    run_id = options.run_id or str(uuid.uuid4())
    out_dir = options.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    started_at = _now_iso()
    timings: dict[str, float] = {}
    files: dict[str, str] = {}
    warnings: list[str] = []

    provider_info: rpt.ProviderInfo | None = None
    input_info: rpt.InputInfo | None = None
    import_summary: rpt.ImportSummary | None = None
    proposal: rpt.ProposalInfo | None = None
    validation: rpt.ValidationSummary | None = None
    counts: rpt.Counts | None = None
    exceptions: rpt.ExceptionSummary | None = None
    objective: rpt.ObjectiveSummary | None = None
    travel: rpt.TravelSummary | None = None
    assignments: list[rpt.AssignmentRow] = []
    in_process = rpt.ReproducibilityCheck(performed=False, identical=None, detail="not reached")
    fresh = rpt.ReproducibilityCheck(
        performed=False,
        identical=None,
        detail="not requested" if not options.fresh_process else "not reached",
    )
    export = rpt.ExportSummary(requested=options.approve)
    outcome = rpt.Outcome(status="ok")
    database = "not configured"
    provider: TravelTimeProvider | None = None

    try:
        provider, provider_info = _build_provider(options.provider)

        files_bytes, bundle_dir = _resolve_input(options, out_dir)
        input_info = rpt.InputInfo(
            source="dataset" if options.dataset is not None else "csv_dir",
            dataset_name=options.dataset,
            csv_dir=str(options.csv_dir) if options.csv_dir is not None else None,
            bundle_dir=str(bundle_dir),
            bundle_fingerprint=None,
            file_hashes={
                name: hashlib.sha256(content).hexdigest()
                for name, content in sorted(files_bytes.items())
            },
        )

        session_factory, database_url = _build_database(options, out_dir)
        database = _database_kind(database_url)
        client, organization_id = _build_client(session_factory, provider)

        with client:
            started = perf_counter()
            import_body = _import(client, files_bytes)
            timings["import"] = perf_counter() - started
            import_path = out_dir / "import.json"
            import_path.write_text(json.dumps(import_body, indent=2, sort_keys=True) + "\n")
            files["import"] = str(import_path)
            import_summary = _import_summary(import_body)
            provenance = import_body.get("provenance")
            if isinstance(provenance, dict):
                input_info = replace(
                    input_info, bundle_fingerprint=str(provenance.get("bundle_fingerprint"))
                )
            if not import_summary.success:
                raise _StageFailure(
                    "import",
                    {
                        "code": "CSV_IMPORT_FAILED",
                        "import_errors": len(import_summary.import_errors),
                        "row_errors": len(import_summary.row_errors),
                    },
                )
            request_json = import_body["scheduling_request"]
            assert isinstance(request_json, dict)
            request: SchedulingRequest = SchedulingRequestDTO.model_validate(
                request_json
            ).to_domain()

            started = perf_counter()
            generate_body = _generate(
                client, request_json, f"shadow-{run_id}-generate-1", f"shadow-{run_id}-1"
            )
            timings["generate"] = perf_counter() - started
            proposal_path = out_dir / "proposal.json"
            proposal_path.write_text(json.dumps(generate_body, indent=2, sort_keys=True) + "\n")
            files["proposal"] = str(proposal_path)
            proposal = _proposal_info(generate_body)

            started = perf_counter()
            second_body = _generate(
                client, request_json, f"shadow-{run_id}-generate-2", f"shadow-{run_id}-2"
            )
            timings["generate_repeat"] = perf_counter() - started
            second = _proposal_info(second_body)
            in_process = rpt.ReproducibilityCheck(
                performed=True,
                identical=second.proposal_fingerprint == proposal.proposal_fingerprint,
                detail="second generate of the identical input in the same process",
                other_proposal_fingerprint=second.proposal_fingerprint,
            )

            result, explanation = _load_persisted_proposal(
                session_factory, organization_id, proposal.proposal_id
            )

            started = perf_counter()
            validation_result = validate_schedule(request, result, provider)
            timings["independent_validation"] = perf_counter() - started
            validation = rpt.ValidationSummary(
                valid=validation_result.valid,
                violation_count=len(validation_result.violations),
                violation_codes=sorted({v.code.value for v in validation_result.violations}),
            )

            counts = compute_counts(request, result)
            exceptions = compute_exceptions(explanation)
            objective = compute_objective(request, result, explanation, proposal.objective_set)
            assignments = compute_assignment_rows(request, result, explanation)
            started = perf_counter()
            travel = compute_travel(
                request,
                result,
                provider,
                basis=(
                    "per-pairing assigned sequence: start_location -> pickups/dropoffs in "
                    "scheduled order -> end_location if set; legs estimated by this run's "
                    f"travel provider ({provider_info.name}). Not a solver objective."
                ),
            )
            timings["travel_metrics"] = perf_counter() - started

            if not validation.valid:
                raise _StageFailure(
                    "validation",
                    {
                        "code": "INDEPENDENT_VALIDATION_FAILED",
                        "violation_codes": validation.violation_codes,
                    },
                )

            if options.approve:
                started = perf_counter()
                export = _approve_and_export(client, proposal, out_dir, run_id, options.label)
                timings["approve_and_export"] = perf_counter() - started
                if export.file:
                    files["export"] = export.file

        if options.fresh_process:
            started = perf_counter()
            fresh = _fresh_process_check(options, proposal.proposal_fingerprint, out_dir)
            timings["fresh_process_check"] = perf_counter() - started
            files["fresh_process_report"] = str(out_dir / "fresh-process" / "shadow_report.json")

        if in_process.identical is False or fresh.identical is False:
            raise _StageFailure(
                "reproducibility",
                {
                    "code": "PROPOSAL_FINGERPRINT_MISMATCH",
                    "in_process": in_process.identical,
                    "fresh_process": fresh.identical,
                },
            )
        if fresh.performed and fresh.identical is None:
            warnings.append(f"fresh-process check inconclusive: {fresh.detail}")

    except _StageFailure as failure:
        outcome = rpt.Outcome(status="failed", stage_failed=failure.stage, error=failure.error)
    finally:
        if isinstance(provider, GoogleRoutesTravelTimeProvider):
            provider.close()

    report_json_path = out_dir / "shadow_report.json"
    report_md_path = out_dir / "shadow_report.md"
    files["report_json"] = str(report_json_path)
    files["report_markdown"] = str(report_md_path)
    report = rpt.ShadowPilotReport(
        schema_version=rpt.SCHEMA_VERSION,
        run_id=run_id,
        label=options.label,
        started_at=started_at,
        finished_at=_now_iso(),
        output_dir=str(out_dir),
        database=database,
        provider=provider_info,
        input=input_info,
        import_summary=import_summary,
        proposal=proposal,
        validation=validation,
        counts=counts,
        exceptions=exceptions,
        objective=objective,
        travel=travel,
        assignments=assignments,
        reproducibility=rpt.Reproducibility(in_process=in_process, fresh_process=fresh),
        export=export,
        timings_seconds=timings,
        files=files,
        outcome=outcome,
        warnings=warnings,
    )
    report_json_path.write_text(report.to_json())
    report_md_path.write_text(report.to_markdown())
    return report
