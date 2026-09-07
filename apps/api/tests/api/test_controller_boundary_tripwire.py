"""Static tripwire: no file under dispatch_api/api/ imports dispatch_api.optimizer, or imports
the orchestration entry points of dispatch_api.independent_validator/dispatch_api.explanations
(validate_schedule, validate_schedule_or_raise, explain_result) -- the deterministic core's own
scheduling/validation/explanation orchestration functions
(docs/specs/scheduling-api.md sections 2, 11; docs/specs/application-services.md section 12's
"must call generate_schedule/simulate_schedule, never optimizer.schedule() directly" policy,
now enforced by this test as that spec's own section 12 anticipated).

This deliberately does NOT forbid importing plain typed data shapes (ValidationResult,
SchedulingExplanation, ScheduledFactCode, etc.) from independent_validator/explanations --
dispatch_api.services.types itself imports exactly those same types for GenerateScheduleResult/
SimulationResult's own field annotations, so dto/schedule_result.py doing the same to
reconstruct/serialize that same already-approved public contract is not a boundary violation.
The boundary violation this test actually guards against is calling the core's orchestration
functions from a controller, bypassing dispatch_api.services -- never type reuse.

Mirrors this project's existing sample-data-no-tests-dependency static-tripwire precedent
(test_sample_data.py).
"""

import ast
from pathlib import Path

_API_PACKAGE_ROOT = Path(__file__).resolve().parents[2] / "src" / "dispatch_api" / "api"

_FORBIDDEN_ORCHESTRATION_NAMES = {
    "dispatch_api.independent_validator": {"validate_schedule", "validate_schedule_or_raise"},
    "dispatch_api.explanations": {"explain_result"},
}


def _find_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "dispatch_api.optimizer" or alias.name.startswith(
                    "dispatch_api.optimizer."
                ):
                    violations.append("imports dispatch_api.optimizer")
                if alias.name in _FORBIDDEN_ORCHESTRATION_NAMES:
                    violations.append(
                        f"imports the whole {alias.name} module (would allow calling "
                        f"{sorted(_FORBIDDEN_ORCHESTRATION_NAMES[alias.name])} on it)"
                    )
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            if node.module == "dispatch_api.optimizer" or node.module.startswith(
                "dispatch_api.optimizer."
            ):
                violations.append("imports from dispatch_api.optimizer")
            forbidden_names = _FORBIDDEN_ORCHESTRATION_NAMES.get(node.module, set())
            imported_names = {alias.name for alias in node.names}
            hit = imported_names & forbidden_names
            if hit:
                violations.append(f"imports {sorted(hit)} from {node.module}")
    return violations


def test_no_api_module_calls_the_core_orchestration_functions_directly() -> None:
    violations: list[str] = []
    for path in _API_PACKAGE_ROOT.rglob("*.py"):
        for violation in _find_violations(path):
            violations.append(f"{path.relative_to(_API_PACKAGE_ROOT)}: {violation}")

    assert violations == [], (
        "dispatch_api/api/ must reach the deterministic core's orchestration only through "
        "dispatch_api.services:\n" + "\n".join(violations)
    )


# --- proposal-history read-only tripwire (docs/specs/proposal-history.md section 7) ---------

_READ_ONLY_ROUTER = _API_PACKAGE_ROOT / "routers" / "proposal_history.py"
_WRITE_PRIMITIVE_PREFIXES = ("insert_", "upsert_", "settle_", "claim_")
_SERVICE_ORCHESTRATION_NAMES = {"generate_schedule", "simulate_schedule", "compare_proposals"}


def _imported_names(path: Path) -> set[str]:
    tree = ast.parse(path.read_text())
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
    return names


def test_get_endpoints_import_no_write_primitive_and_no_services_orchestration() -> None:
    """GET retrieval must never write, never settle idempotency, and never run the scheduling
    pipeline -- the module simply cannot reach any of those names."""
    names = _imported_names(_READ_ONLY_ROUTER)
    writes = sorted(n for n in names if n.startswith(_WRITE_PRIMITIVE_PREFIXES))
    assert writes == [], f"read-only router imports write primitives: {writes}"
    orchestration = sorted(names & _SERVICE_ORCHESTRATION_NAMES)
    assert orchestration == [], f"read-only router imports orchestration: {orchestration}"
    assert "get_travel_time_provider" not in names, "read-only router must not depend on a provider"
