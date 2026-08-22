"""Calibrate model confidence against deterministic evidence and past outcomes."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from dispatch_supervisor.models import ConfidenceReport, GateResult, RiskLevel


@dataclass(frozen=True)
class ConfidenceOutcome:
    timestamp: str
    model: str
    task_class: str
    predicted: float
    successful: bool


class ConfidenceCalibrator:
    """Use self-confidence as a weak signal, then calibrate it with observed evidence."""

    def __init__(self, repo_root: Path) -> None:
        self.path = repo_root / ".supervisor" / "knowledge" / "confidence.jsonl"

    def composite(
        self,
        *,
        model: str,
        task_class: str,
        report: ConfidenceReport,
        risk: RiskLevel,
        gates: tuple[GateResult, ...],
        context_complete: bool,
        plan_match: bool,
    ) -> ConfidenceReport:
        gate_score = 1.0 if gates and all(item.passed for item in gates) else 0.0
        evidence_score = (
            0.10 * report.confidence
            + 0.35 * gate_score
            + 0.20 * float(context_complete)
            + 0.20 * float(plan_match)
            + 0.15 * self.historical_accuracy(model, task_class)
        )
        risk_cap = {
            RiskLevel.LOW: 1.0,
            RiskLevel.MEDIUM: 0.95,
            RiskLevel.HIGH: 0.89,
            RiskLevel.CRITICAL: 0.74,
        }[risk]
        calibrated = min(evidence_score, risk_cap)
        uncertainties = list(report.uncertainties)
        if not gates or any(not gate.passed for gate in gates):
            uncertainties.append("one or more deterministic gates did not pass")
        if not context_complete:
            uncertainties.append("context builder excluded relevant files")
        if not plan_match:
            uncertainties.append("patch does not fully match the approved plan")
        return ConfidenceReport(
            confidence=round(calibrated, 4),
            reason=(
                f"calibrated from model={report.confidence:.2f}, gates={gate_score:.2f}, "
                f"history={self.historical_accuracy(model, task_class):.2f}"
            ),
            needs_human=report.needs_human,
            uncertainties=tuple(dict.fromkeys(uncertainties)),
        )

    def historical_accuracy(self, model: str, task_class: str) -> float:
        matches = [
            item for item in self.load() if item.model == model and item.task_class == task_class
        ]
        if not matches:
            return 0.8
        successes = sum(item.successful for item in matches[-50:])
        return successes / len(matches[-50:])

    def record(
        self,
        *,
        model: str,
        task_class: str,
        predicted: float,
        successful: bool,
    ) -> None:
        record = ConfidenceOutcome(
            timestamp=datetime.now(UTC).isoformat(),
            model=model,
            task_class=task_class,
            predicted=predicted,
            successful=successful,
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(asdict(record), sort_keys=True) + "\n")

    def load(self) -> tuple[ConfidenceOutcome, ...]:
        if not self.path.exists():
            return ()
        records: list[ConfidenceOutcome] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                records.append(ConfidenceOutcome(**json.loads(line)))
        return tuple(records)
