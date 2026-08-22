from __future__ import annotations

import json
import subprocess
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from dispatch_supervisor.epic import (
    EpicEngine,
    EpicLimits,
    EpicPhase,
    EpicTaskStatus,
    load_roadmap,
)
from dispatch_supervisor.models import (
    ModelConfig,
    RiskLevel,
    RunLimits,
    RunPhase,
    RunState,
    SupervisorConfig,
)
from dispatch_supervisor.store import utc_now


def supervisor_config(repo: Path) -> SupervisorConfig:
    return SupervisorConfig(
        repo_root=repo,
        models=ModelConfig(
            supervisor="gpt",
            planner="opus",
            builder_low="qwen/qwen3-coder-next",
            builder_medium="qwen/qwen3-coder-next",
            builder_high="sonnet",
            builder_critical="sonnet",
            builder_architecture="opus",
            reviewer_default="sonnet",
            reviewer_critical="opus",
        ),
        limits=RunLimits(),
        gates=(),
        auto_commit=True,
    )


class FakeRunner:
    def __init__(
        self,
        repo: Path,
        *,
        risks: dict[str, RiskLevel] | None = None,
        hard_stops: dict[str, list[str]] | None = None,
        outcomes: dict[str, list[RunPhase]] | None = None,
        usage_usd: float = 0.1,
        crash_once: bool = False,
    ) -> None:
        self.repo = repo
        self.risks = risks or {}
        self.hard_stops = hard_stops or {}
        self.outcomes = {task_id: deque(phases) for task_id, phases in (outcomes or {}).items()}
        self.usage_usd = usage_usd
        self.crash_once = crash_once
        self.runs: dict[str, RunState] = {}
        self.started: list[str] = []
        self.approved: list[str] = []
        self.attempts: defaultdict[str, int] = defaultdict(int)

    def start(
        self,
        *,
        task: str,
        spec_path: Path,
        allowed_paths: tuple[str, ...],
        run_id: str | None = None,
        epic_id: str | None = None,
        roadmap_task_id: str | None = None,
    ) -> RunState:
        assert spec_path.is_file()
        assert run_id is not None
        assert roadmap_task_id is not None
        self.started.append(roadmap_task_id)
        self.attempts[roadmap_task_id] += 1
        state = RunState(
            run_id=run_id,
            task=task,
            spec_path=str(spec_path.relative_to(self.repo)),
            allowed_paths=list(allowed_paths),
            baseline_commit=_git(self.repo, "rev-parse", "HEAD"),
            phase=RunPhase.AWAITING_APPROVAL,
            risk=self.risks.get(roadmap_task_id, RiskLevel.LOW),
            hard_stops=list(self.hard_stops.get(roadmap_task_id, [])),
            pending_question="Approve the explicit roadmap task?",
            started_at=utc_now(),
            epic_id=epic_id,
            roadmap_task_id=roadmap_task_id,
        )
        state.usage.total_usd = self.usage_usd
        self.runs[run_id] = state
        if self.crash_once:
            self.crash_once = False
            raise KeyboardInterrupt("simulated process crash")
        return state

    def approve(self, run_id: str, *, approved_by: str, note: str) -> RunState:
        assert approved_by
        assert note
        state = self.runs[run_id]
        task_id = state.roadmap_task_id or ""
        self.approved.append(task_id)
        outcome = self.outcomes.get(task_id, deque([RunPhase.COMPLETE]))
        phase = outcome.popleft() if outcome else RunPhase.COMPLETE
        if phase is RunPhase.COMPLETE:
            subprocess.run(
                ["git", "commit", "--allow-empty", "-m", f"complete {task_id}"],
                cwd=self.repo,
                check=True,
                capture_output=True,
                text=True,
            )
            state.commit = _git(self.repo, "rev-parse", "HEAD")
        else:
            state.failure = "simulated task failure"
        state.phase = phase
        self.runs[run_id] = state
        return state

    def status(self, run_id: str) -> RunState:
        try:
            return self.runs[run_id]
        except KeyError as error:
            raise FileNotFoundError(run_id) from error


def write_roadmap(
    repo: Path,
    tasks: list[dict[str, Any]],
    *,
    epic_id: str = "stage-1-test",
) -> Path:
    for task in tasks:
        spec = repo / str(task["spec_path"])
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(f"# Spec for {task['id']}\n", encoding="utf-8")
    path = repo / "docs" / "roadmap.json"
    path.write_text(
        json.dumps(
            {
                "version": 2,
                "epic_id": epic_id,
                "title": "Test epic",
                "plan_change_approval": None,
                "tasks": tasks,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    subprocess.run(["git", "add", "docs"], cwd=repo, check=True, capture_output=True, text=True)
    subprocess.run(
        ["git", "commit", "-m", "add test roadmap"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )
    return path


def task(
    task_id: str,
    *,
    dependencies: list[str] | None = None,
    status: str = "pending",
    stage: str = "phase-3d",
) -> dict[str, Any]:
    return {
        "id": task_id,
        "title": f"Implement {task_id}",
        "stage": stage,
        "status": status,
        "spec_path": f"docs/specs/{task_id}.md",
        "allowed_paths": [f"work/{task_id}.txt"],
        "dependencies": dependencies or [],
        "completion_criteria": [f"{task_id} criterion passes"],
    }


def test_dependency_order_is_deterministic_and_auto_advances(git_repo: Path) -> None:
    roadmap = write_roadmap(
        git_repo,
        [task("second", dependencies=["first"]), task("first"), task("third")],
    )
    runner = FakeRunner(git_repo)

    state = EpicEngine(supervisor_config(git_repo), runner=runner).start(roadmap, EpicLimits())

    assert state.phase is EpicPhase.COMPLETE
    assert runner.started == ["first", "second", "third"]
    assert runner.approved == runner.started
    assert all(item.status is EpicTaskStatus.COMPLETE for item in state.tasks.values())


@pytest.mark.parametrize("risk", [RiskLevel.LOW, RiskLevel.MEDIUM])
def test_low_and_medium_tasks_are_auto_approved(git_repo: Path, risk: RiskLevel) -> None:
    roadmap = write_roadmap(git_repo, [task("bounded")])
    runner = FakeRunner(git_repo, risks={"bounded": risk})

    state = EpicEngine(supervisor_config(git_repo), runner=runner).start(roadmap, EpicLimits())

    assert state.phase is EpicPhase.COMPLETE
    assert runner.approved == ["bounded"]


@pytest.mark.parametrize("risk", [RiskLevel.HIGH, RiskLevel.CRITICAL])
def test_high_and_critical_tasks_pause_without_downgrade(git_repo: Path, risk: RiskLevel) -> None:
    roadmap = write_roadmap(git_repo, [task("decision")])
    runner = FakeRunner(git_repo, risks={"decision": risk})
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)

    state = engine.start(roadmap, EpicLimits())

    assert state.phase is EpicPhase.PAUSED
    assert state.stop_kind == "human_approval"
    assert runner.approved == []
    run_id = state.tasks["decision"].run_id
    assert run_id is not None
    assert runner.status(run_id).risk is risk


def test_hard_stop_prevents_low_risk_auto_approval(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("architecture")])
    runner = FakeRunner(
        git_repo,
        hard_stops={"architecture": ["supervisor flagged architecture_change"]},
    )

    state = EpicEngine(supervisor_config(git_repo), runner=runner).start(roadmap, EpicLimits())

    assert state.phase is EpicPhase.PAUSED
    assert runner.approved == []


def test_human_approved_high_risk_run_resumes_and_auto_advances(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("high"), task("after", dependencies=["high"])])
    runner = FakeRunner(git_repo, risks={"high": RiskLevel.HIGH})
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)
    paused = engine.start(roadmap, EpicLimits())
    run_id = paused.tasks["high"].run_id
    assert run_id is not None

    runner.approve(run_id, approved_by="human", note="approved after review")
    finished = engine.resume(paused.epic_id)

    assert finished.phase is EpicPhase.COMPLETE
    assert runner.started == ["high", "after"]


def test_task_count_and_spend_caps_stop_before_another_task(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("one"), task("two")])
    task_capped = EpicEngine(supervisor_config(git_repo), runner=FakeRunner(git_repo)).start(
        roadmap, EpicLimits(max_tasks=1)
    )
    assert task_capped.stop_reason == "epic task-count limit reached"
    assert task_capped.tasks_completed == 1

    second_roadmap = write_roadmap(
        git_repo, [task("money-one"), task("money-two")], epic_id="money-cap"
    )
    spend_capped = EpicEngine(
        supervisor_config(git_repo), runner=FakeRunner(git_repo, usage_usd=0.6)
    ).start(second_roadmap, EpicLimits(max_total_usd=0.5))
    assert spend_capped.stop_reason == "epic monetary limit reached"
    assert spend_capped.tasks_completed == 1


def test_wall_clock_cap_stops_without_starting_a_task(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("late")])
    first = datetime(2026, 1, 1, tzinfo=UTC)
    times = iter([first, first + timedelta(minutes=2)])
    runner = FakeRunner(git_repo)

    state = EpicEngine(supervisor_config(git_repo), runner=runner, now=lambda: next(times)).start(
        roadmap, EpicLimits(max_minutes=1)
    )

    assert state.stop_reason == "epic wall-clock limit reached"
    assert runner.started == []


def test_crash_after_durable_run_creation_resumes_without_task_invention(
    git_repo: Path,
) -> None:
    roadmap = write_roadmap(git_repo, [task("only-explicit-task")])
    runner = FakeRunner(git_repo, crash_once=True)
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)

    with pytest.raises(KeyboardInterrupt, match="simulated process crash"):
        engine.start(roadmap, EpicLimits())

    finished = engine.resume("stage-1-test")

    assert finished.phase is EpicPhase.COMPLETE
    assert runner.started == ["only-explicit-task"]
    assert set(finished.tasks) == {"only-explicit-task"}


def test_clean_preimplementation_interruption_restarts_same_task(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("restart-me")])
    runner = FakeRunner(git_repo, crash_once=True)
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)
    with pytest.raises(KeyboardInterrupt):
        engine.start(roadmap, EpicLimits())
    epic_state = engine.status("stage-1-test")
    run_id = epic_state.tasks["restart-me"].run_id
    assert run_id is not None
    runner.runs[run_id].phase = RunPhase.PLANNING

    finished = engine.resume("stage-1-test")

    assert finished.phase is EpicPhase.COMPLETE
    assert runner.started == ["restart-me", "restart-me"]


def test_dirty_worktree_resume_persists_stop_reason(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("human")])
    runner = FakeRunner(git_repo, risks={"human": RiskLevel.HIGH})
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)
    paused = engine.start(roadmap, EpicLimits())
    (git_repo / "README.md").write_text("# Dirty\n", encoding="utf-8")

    dirty = engine.resume(paused.epic_id)

    assert dirty.stop_kind == "dirty_worktree"
    assert "working tree must be clean" in (dirty.stop_reason or "")
    assert engine.status(paused.epic_id).stop_kind == "dirty_worktree"


def test_progress_is_concise_route_aware_and_secret_free(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("visible")])
    messages: list[str] = []

    state = EpicEngine(
        supervisor_config(git_repo),
        runner=FakeRunner(git_repo),
        progress=messages.append,
    ).start(roadmap, EpicLimits())

    output = "\n".join(messages)
    assert state.phase is EpicPhase.COMPLETE
    assert "task=visible" in output
    assert "risk=low" in output
    assert "route=openrouter/qwen/qwen3-coder-next" in output
    assert "spend=$" in output
    assert "OPENROUTER_API_KEY" not in output


def test_failed_task_stops_then_resume_retries_and_repeated_failure_caps(
    git_repo: Path,
) -> None:
    roadmap = write_roadmap(git_repo, [task("flaky")])
    runner = FakeRunner(git_repo, outcomes={"flaky": [RunPhase.FAILED, RunPhase.COMPLETE]})
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)

    failed = engine.start(roadmap, EpicLimits(max_failures_per_task=3))
    assert failed.stop_kind == "task_failure"
    finished = engine.resume(failed.epic_id)
    assert finished.phase is EpicPhase.COMPLETE
    assert runner.attempts["flaky"] == 2

    repeated_roadmap = write_roadmap(git_repo, [task("always-bad")], epic_id="repeated-failure")
    repeated = EpicEngine(
        supervisor_config(git_repo),
        runner=FakeRunner(git_repo, outcomes={"always-bad": [RunPhase.FAILED]}),
    ).start(repeated_roadmap, EpicLimits(max_failures_per_task=1))
    assert repeated.stop_kind == "repeated_failure"


def test_completion_requires_clean_head_commit_and_persists_status(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("committed")])
    runner = FakeRunner(git_repo)
    engine = EpicEngine(supervisor_config(git_repo), runner=runner)

    finished = engine.start(roadmap, EpicLimits())
    persisted = engine.status(finished.epic_id)

    assert finished.phase is EpicPhase.COMPLETE
    assert persisted.tasks["committed"].commit == _git(git_repo, "rev-parse", "HEAD")
    assert _git(git_repo, "status", "--porcelain") == ""


def test_roadmap_rejects_unknown_dependencies_cycles_and_missing_specs(
    git_repo: Path,
) -> None:
    unknown = write_roadmap(git_repo, [task("one", dependencies=["invented"])])
    with pytest.raises(ValueError, match="unknown dependencies"):
        load_roadmap(unknown, git_repo)

    cycle = write_roadmap(
        git_repo,
        [task("left", dependencies=["right"]), task("right", dependencies=["left"])],
        epic_id="cycle",
    )
    with pytest.raises(ValueError, match="cycle"):
        load_roadmap(cycle, git_repo)

    missing_raw = json.loads(cycle.read_text(encoding="utf-8"))
    missing_raw["epic_id"] = "missing-spec"
    missing_raw["tasks"] = [task("missing")]
    (git_repo / "docs/specs/missing.md").unlink(missing_ok=True)
    cycle.write_text(json.dumps(missing_raw), encoding="utf-8")
    with pytest.raises(ValueError, match="spec is missing"):
        load_roadmap(cycle, git_repo)


def test_completed_build_plan_stage_is_not_reproposed(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("redo-constraints", stage="phase-3c")])

    with pytest.raises(ValueError, match="re-proposes completed build-plan stage phase-3c"):
        load_roadmap(roadmap, git_repo)


def test_out_of_order_stage_requires_explicit_human_plan_change(git_repo: Path) -> None:
    roadmap = write_roadmap(git_repo, [task("premature-ui", stage="frontend")])

    with pytest.raises(ValueError, match="out of order.*active stage phase-3d"):
        load_roadmap(roadmap, git_repo)

    raw = json.loads(roadmap.read_text(encoding="utf-8"))
    raw["plan_change_approval"] = {
        "approved_by": "human-owner",
        "approved_at": "2026-08-22T12:00:00+00:00",
        "reason": "Approved a deliberate sequencing exception.",
        "stages": ["frontend"],
    }
    roadmap.write_text(json.dumps(raw), encoding="utf-8")

    assert load_roadmap(roadmap, git_repo).plan_change_approval is not None


def _git(repo: Path, *arguments: str) -> str:
    result = subprocess.run(
        ["git", *arguments], cwd=repo, check=True, capture_output=True, text=True
    )
    return result.stdout.strip()
