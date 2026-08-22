from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from dispatch_supervisor.engine import BudgetError, BudgetManager
from dispatch_supervisor.models import (
    GateCommand,
    ModelConfig,
    RunLimits,
    RunState,
    SupervisorConfig,
)


def test_budget_stops_before_exceeding_role_call_limit(tmp_path: Path) -> None:
    config = SupervisorConfig(
        repo_root=tmp_path,
        models=ModelConfig(
            "gpt",
            "opus",
            "qwen/qwen3-coder-next",
            "qwen/qwen3-coder-next",
            "sonnet",
            "sonnet",
            "opus",
            "sonnet",
            "opus",
        ),
        limits=RunLimits(max_supervisor_calls=1),
        gates=(GateCommand("noop", ("true",)),),
    )
    state = RunState(
        run_id="run",
        task="task",
        spec_path="spec.md",
        allowed_paths=["README.md"],
        baseline_commit="abc",
        started_at=datetime.now(UTC).isoformat(),
    )
    state.usage.supervisor_calls = 1

    with pytest.raises(BudgetError, match="supervisor call budget exhausted"):
        BudgetManager(config).before_call(state, "supervisor")


def test_budget_stops_when_monetary_limit_is_reached(tmp_path: Path) -> None:
    config = SupervisorConfig(
        repo_root=tmp_path,
        models=ModelConfig(
            "gpt",
            "opus",
            "qwen/qwen3-coder-next",
            "qwen/qwen3-coder-next",
            "sonnet",
            "sonnet",
            "opus",
            "sonnet",
            "opus",
        ),
        limits=RunLimits(max_total_usd=1.0),
        gates=(),
    )
    state = RunState(
        run_id="run",
        task="task",
        spec_path="spec.md",
        allowed_paths=["README.md"],
        baseline_commit="abc",
        started_at=datetime.now(UTC).isoformat(),
    )
    state.usage.total_usd = 1.0

    with pytest.raises(BudgetError, match="monetary budget exhausted"):
        BudgetManager(config).before_call(state, "builder")
