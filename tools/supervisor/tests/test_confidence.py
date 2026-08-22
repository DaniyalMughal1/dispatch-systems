from __future__ import annotations

from pathlib import Path

from dispatch_supervisor.confidence import ConfidenceCalibrator
from dispatch_supervisor.models import ConfidenceReport, GateResult, RiskLevel


def test_self_confidence_is_only_a_weak_signal(tmp_path: Path) -> None:
    calibrator = ConfidenceCalibrator(tmp_path)
    failed = GateResult("tests", False, 1, "failed", 0.1)

    result = calibrator.composite(
        model="qwen",
        task_class="low",
        report=ConfidenceReport(0.99, "certain", False),
        risk=RiskLevel.LOW,
        gates=(failed,),
        context_complete=True,
        plan_match=True,
    )

    assert result.confidence < 0.75
    assert "deterministic gates" in result.uncertainties[0]


def test_critical_confidence_is_capped_below_auto_continue(tmp_path: Path) -> None:
    calibrator = ConfidenceCalibrator(tmp_path)
    passed = GateResult("tests", True, 0, "ok", 0.1)

    result = calibrator.composite(
        model="opus",
        task_class="critical",
        report=ConfidenceReport(1.0, "certain", False),
        risk=RiskLevel.CRITICAL,
        gates=(passed,),
        context_complete=True,
        plan_match=True,
    )

    assert result.confidence == 0.74


def test_historical_accuracy_is_recorded_by_model_and_task(tmp_path: Path) -> None:
    calibrator = ConfidenceCalibrator(tmp_path)
    calibrator.record(model="qwen", task_class="low", predicted=0.9, successful=True)
    calibrator.record(model="qwen", task_class="low", predicted=0.9, successful=False)

    assert calibrator.historical_accuracy("qwen", "low") == 0.5
    assert calibrator.historical_accuracy("sonnet", "high") == 0.8
