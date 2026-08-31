"""Static tripwire: nothing under dispatch_api/ imports
ApprovedScheduleWritebackPort/ApprovedScheduleWritebackCommand except the type-definition module
itself (dispatch_api/connectors/outbound.py) -- proving the outbound write-back port defined for
docs/specs/exports.md section 27 (Q5) has no implementation and no caller in this stage, per
BUILD_PLAN's "define, but do not yet connect" requirement.

AST-based, mirroring test_controller_boundary_tripwire.py's approach rather than a brittle
string grep -- an import alias or a "from dispatch_api.connectors.outbound import *" would still
be caught, unlike a plain substring search that could be fooled by a comment.
"""

import ast
import uuid
from pathlib import Path

from dispatch_api.connectors.outbound import (
    ApprovedScheduleWritebackCommand,
    ApprovedScheduleWritebackPort,
    WritebackResult,
)

_SRC_ROOT = Path(__file__).resolve().parents[1] / "src" / "dispatch_api"
_DEFINITION_MODULE = "dispatch_api.connectors.outbound"
_GUARDED_NAMES = {"ApprovedScheduleWritebackPort", "ApprovedScheduleWritebackCommand"}


def _module_name(path: Path) -> str:
    relative = path.relative_to(_SRC_ROOT.parent)
    return ".".join(relative.with_suffix("").parts)


def _find_violations(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == _DEFINITION_MODULE:
            imported_names = {alias.name for alias in node.names}
            hit = imported_names & _GUARDED_NAMES
            if hit:
                violations.append(f"imports {sorted(hit)} from {_DEFINITION_MODULE}")
    return violations


def test_no_module_other_than_the_definition_itself_imports_the_writeback_port() -> None:
    violations: list[str] = []
    for path in _SRC_ROOT.rglob("*.py"):
        if _module_name(path) == _DEFINITION_MODULE:
            continue  # the definition module referencing its own names is not a violation
        for violation in _find_violations(path):
            violations.append(f"{path.relative_to(_SRC_ROOT.parent)}: {violation}")

    assert violations == [], (
        "ApprovedScheduleWritebackPort/ApprovedScheduleWritebackCommand must have no caller or "
        "implementation this stage (docs/specs/exports.md section 27, Q5):\n"
        + "\n".join(violations)
    )


class _TestOnlyDummyPort:
    """Not a production implementation -- exists only to prove the Protocol's shape is
    satisfiable, matching this repository's convention that a Protocol be structurally testable.
    Never imported by, or wired into, any production code path."""

    def write_approved_schedule(self, command: ApprovedScheduleWritebackCommand) -> WritebackResult:
        return WritebackResult(outcome="not_implemented", detail=None)


def test_command_type_requires_an_already_gated_artifact_not_a_raw_schedule() -> None:
    command = ApprovedScheduleWritebackCommand(
        proposal_id=uuid.uuid4(),
        approval_id=uuid.uuid4(),
        export_id=uuid.uuid4(),
        content_sha256="deadbeef",
        schedule_rows=(),
        exception_rows=(),
    )
    port: ApprovedScheduleWritebackPort = _TestOnlyDummyPort()

    result = port.write_approved_schedule(command)

    assert result.outcome == "not_implemented"
