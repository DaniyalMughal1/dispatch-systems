"""Deterministic, crash-safe continuous execution of explicit roadmap tasks."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from datetime import UTC, datetime
from enum import StrEnum
from math import ceil
from pathlib import Path
from typing import Any, Protocol

from dispatch_supervisor.build_plan import BuildPlan, BuildStageStatus, load_build_plan
from dispatch_supervisor.engine import SupervisorEngine
from dispatch_supervisor.models import (
    RiskAssessment,
    RiskLevel,
    RunPhase,
    RunState,
    SupervisorConfig,
)
from dispatch_supervisor.policy import ModelRouter
from dispatch_supervisor.store import utc_now
from dispatch_supervisor.workspace import Workspace, WorkspaceError

ROADMAP_VERSION = 2
ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,79}$")


class RoadmapTaskStatus(StrEnum):
    PENDING = "pending"
    COMPLETE = "complete"


class EpicTaskStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    FAILED = "failed"
    COMPLETE = "complete"


class EpicPhase(StrEnum):
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    COMPLETE = "complete"


@dataclass(frozen=True)
class RoadmapTask:
    task_id: str
    title: str
    stage: str
    status: RoadmapTaskStatus
    spec_path: str
    allowed_paths: tuple[str, ...]
    dependencies: tuple[str, ...]
    completion_criteria: tuple[str, ...]


@dataclass(frozen=True)
class Roadmap:
    epic_id: str
    title: str
    tasks: tuple[RoadmapTask, ...]
    path: Path
    sha256: str
    plan_change_approval: PlanChangeApproval | None


@dataclass(frozen=True)
class PlanChangeApproval:
    approved_by: str
    approved_at: str
    reason: str
    stages: tuple[str, ...]


@dataclass(frozen=True)
class EpicLimits:
    max_tasks: int = 50
    max_minutes: int = 240
    max_total_usd: float = 25.0
    max_failures_per_task: int = 3

    def __post_init__(self) -> None:
        if self.max_tasks < 1 or self.max_minutes < 1 or self.max_total_usd <= 0:
            raise ValueError("epic limits must be positive")
        if self.max_failures_per_task < 1:
            raise ValueError("max_failures_per_task must be positive")


@dataclass
class EpicTaskState:
    status: EpicTaskStatus
    allowed_paths: list[str] = field(default_factory=list)
    attempts: int = 0
    run_id: str | None = None
    commit: str | None = None
    usage_usd: float = 0.0
    failure: str | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> EpicTaskState:
        copied = dict(raw)
        copied["status"] = EpicTaskStatus(copied["status"])
        return cls(**copied)


@dataclass
class EpicState:
    epic_id: str
    roadmap_path: str
    roadmap_sha256: str
    phase: EpicPhase
    tasks: dict[str, EpicTaskState]
    limits: EpicLimits
    started_at: str
    updated_at: str = ""
    current_task_id: str | None = None
    tasks_completed: int = 0
    total_usd: float = 0.0
    stop_reason: str | None = None
    stop_kind: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "epic_id": self.epic_id,
            "roadmap_path": self.roadmap_path,
            "roadmap_sha256": self.roadmap_sha256,
            "phase": self.phase.value,
            "tasks": {
                key: asdict(value) | {"status": value.status.value}
                for key, value in self.tasks.items()
            },
            "limits": asdict(self.limits),
            "started_at": self.started_at,
            "updated_at": self.updated_at,
            "current_task_id": self.current_task_id,
            "tasks_completed": self.tasks_completed,
            "total_usd": self.total_usd,
            "stop_reason": self.stop_reason,
            "stop_kind": self.stop_kind,
        }

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> EpicState:
        return cls(
            epic_id=str(raw["epic_id"]),
            roadmap_path=str(raw["roadmap_path"]),
            roadmap_sha256=str(raw["roadmap_sha256"]),
            phase=EpicPhase(raw["phase"]),
            tasks={key: EpicTaskState.from_dict(value) for key, value in raw["tasks"].items()},
            limits=EpicLimits(**raw["limits"]),
            started_at=str(raw["started_at"]),
            updated_at=str(raw.get("updated_at", "")),
            current_task_id=raw.get("current_task_id"),
            tasks_completed=int(raw.get("tasks_completed", 0)),
            total_usd=float(raw.get("total_usd", 0.0)),
            stop_reason=raw.get("stop_reason"),
            stop_kind=raw.get("stop_kind"),
        )


class TaskRunner(Protocol):
    def start(
        self,
        *,
        task: str,
        spec_path: Path,
        allowed_paths: tuple[str, ...],
        run_id: str | None = None,
        epic_id: str | None = None,
        roadmap_task_id: str | None = None,
    ) -> RunState: ...

    def approve(self, run_id: str, *, approved_by: str, note: str) -> RunState: ...

    def status(self, run_id: str) -> RunState: ...


Progress = Callable[[str], None]


def load_roadmap(path: Path, repo_root: Path) -> Roadmap:
    resolved = path.resolve()
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError as error:
        raise ValueError("roadmap must live inside the repository") from error
    raw_bytes = resolved.read_bytes()
    raw: Any = json.loads(raw_bytes)
    required = {"version", "epic_id", "title", "plan_change_approval", "tasks"}
    if not isinstance(raw, dict) or set(raw) != required:
        raise ValueError(f"roadmap must contain exactly {sorted(required)}")
    if raw["version"] != ROADMAP_VERSION:
        raise ValueError(f"unsupported roadmap version: {raw['version']!r}")
    epic_id = _required_string(raw["epic_id"], "epic_id")
    if not ID_PATTERN.fullmatch(epic_id):
        raise ValueError("epic_id must be a stable ASCII identifier")
    title = _required_string(raw["title"], "title")
    if not isinstance(raw["tasks"], list) or not raw["tasks"]:
        raise ValueError("roadmap tasks must be a non-empty array")
    tasks = tuple(_parse_task(item, index) for index, item in enumerate(raw["tasks"]))
    approval = _parse_plan_change_approval(raw["plan_change_approval"])
    ids = [task.task_id for task in tasks]
    if len(ids) != len(set(ids)):
        raise ValueError("roadmap task IDs must be unique")
    known = set(ids)
    for task in tasks:
        missing = set(task.dependencies) - known
        if missing:
            raise ValueError(f"task {task.task_id} has unknown dependencies: {sorted(missing)}")
        if task.task_id in task.dependencies:
            raise ValueError(f"task {task.task_id} cannot depend on itself")
        spec = repo_root / task.spec_path
        if not spec.is_file():
            raise ValueError(f"task {task.task_id} spec is missing: {task.spec_path}")
    _reject_cycles(tasks)
    _validate_build_plan_alignment(tasks, load_build_plan(repo_root), approval)
    return Roadmap(
        epic_id=epic_id,
        title=title,
        tasks=tasks,
        path=resolved,
        sha256=hashlib.sha256(raw_bytes).hexdigest(),
        plan_change_approval=approval,
    )


def _parse_task(raw: Any, index: int) -> RoadmapTask:
    required = {
        "id",
        "title",
        "stage",
        "status",
        "spec_path",
        "allowed_paths",
        "dependencies",
        "completion_criteria",
    }
    if not isinstance(raw, dict) or set(raw) != required:
        raise ValueError(f"roadmap task {index} must contain exactly {sorted(required)}")
    task_id = _required_string(raw["id"], f"tasks[{index}].id")
    if not ID_PATTERN.fullmatch(task_id):
        raise ValueError(f"invalid stable task ID: {task_id!r}")
    spec_path = _safe_relative(_required_string(raw["spec_path"], f"task {task_id} spec_path"))
    allowed = _string_tuple(raw["allowed_paths"], f"task {task_id} allowed_paths", nonempty=True)
    for value in allowed:
        _safe_relative(value, allow_glob=True)
    dependencies = _string_tuple(raw["dependencies"], f"task {task_id} dependencies")
    criteria = _string_tuple(
        raw["completion_criteria"], f"task {task_id} completion_criteria", nonempty=True
    )
    return RoadmapTask(
        task_id=task_id,
        title=_required_string(raw["title"], f"task {task_id} title"),
        stage=_required_string(raw["stage"], f"task {task_id} stage"),
        status=RoadmapTaskStatus(raw["status"]),
        spec_path=spec_path,
        allowed_paths=allowed,
        dependencies=dependencies,
        completion_criteria=criteria,
    )


def _parse_plan_change_approval(raw: Any) -> PlanChangeApproval | None:
    if raw is None:
        return None
    required = {"approved_by", "approved_at", "reason", "stages"}
    if not isinstance(raw, dict) or set(raw) != required:
        raise ValueError(f"plan_change_approval must contain exactly {sorted(required)}")
    approved_at = _required_string(raw["approved_at"], "plan_change_approval.approved_at")
    try:
        parsed = datetime.fromisoformat(approved_at)
    except ValueError as error:
        raise ValueError("plan_change_approval.approved_at must be ISO-8601") from error
    if parsed.tzinfo is None:
        raise ValueError("plan_change_approval.approved_at must include a timezone")
    return PlanChangeApproval(
        approved_by=_required_string(raw["approved_by"], "plan_change_approval.approved_by"),
        approved_at=approved_at,
        reason=_required_string(raw["reason"], "plan_change_approval.reason"),
        stages=_string_tuple(raw["stages"], "plan_change_approval.stages", nonempty=True),
    )


def _validate_build_plan_alignment(
    tasks: tuple[RoadmapTask, ...],
    build_plan: BuildPlan,
    approval: PlanChangeApproval | None,
) -> None:
    approved_stages = set(approval.stages if approval else ())
    for task in tasks:
        stage = build_plan.stage(task.stage)
        if stage.status is BuildStageStatus.COMPLETE:
            if task.status is not RoadmapTaskStatus.COMPLETE:
                raise ValueError(
                    f"task {task.task_id} re-proposes completed build-plan stage {task.stage}"
                )
            continue
        if stage.status is BuildStageStatus.PLANNED and task.stage not in approved_stages:
            raise ValueError(
                f"task {task.task_id} is out of order: stage {task.stage} follows active stage "
                f"{build_plan.current_stage}; record an explicit human plan_change_approval"
            )
    unknown_approvals = approved_stages - {stage.stage_id for stage in build_plan.stages}
    if unknown_approvals:
        raise ValueError(f"plan_change_approval has unknown stages: {sorted(unknown_approvals)}")


def _required_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _string_tuple(value: Any, name: str, *, nonempty: bool = False) -> tuple[str, ...]:
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"{name} must be {'a non-empty' if nonempty else 'an'} array")
    result = tuple(_required_string(item, name) for item in value)
    if len(result) != len(set(result)):
        raise ValueError(f"{name} must not contain duplicates")
    return result


def _safe_relative(value: str, *, allow_glob: bool = False) -> str:
    if value.startswith("/") or any(part == ".." for part in Path(value).parts):
        raise ValueError(f"path must be repository-relative: {value}")
    if not allow_glob and any(char in value for char in "*?["):
        raise ValueError(f"path must not contain a glob: {value}")
    return value


def _reject_cycles(tasks: tuple[RoadmapTask, ...]) -> None:
    dependencies = {task.task_id: set(task.dependencies) for task in tasks}
    ready = [task.task_id for task in tasks if not dependencies[task.task_id]]
    visited = 0
    while ready:
        current = ready.pop(0)
        visited += 1
        for task in tasks:
            if current in dependencies[task.task_id]:
                dependencies[task.task_id].remove(current)
                if not dependencies[task.task_id]:
                    ready.append(task.task_id)
    if visited != len(tasks):
        raise ValueError("roadmap dependencies contain a cycle")


class EpicStore:
    def __init__(self, repo_root: Path) -> None:
        self.root = repo_root / ".supervisor" / "epics"

    def state_path(self, epic_id: str) -> Path:
        return self.root / epic_id / "state.json"

    def create(self, state: EpicState, roadmap: Roadmap) -> None:
        directory = self.state_path(state.epic_id).parent
        directory.mkdir(parents=True, exist_ok=False)
        (directory / "roadmap.snapshot.json").write_bytes(roadmap.path.read_bytes())
        self.save(state)

    def save(self, state: EpicState) -> None:
        state.updated_at = utc_now()
        destination = self.state_path(state.epic_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary_name = tempfile.mkstemp(
            prefix="state-", suffix=".json", dir=destination.parent
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as temporary:
                json.dump(state.to_dict(), temporary, indent=2, sort_keys=True)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, destination)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def load(self, epic_id: str) -> EpicState:
        raw: dict[str, Any] = json.loads(self.state_path(epic_id).read_text(encoding="utf-8"))
        return EpicState.from_dict(raw)


class EpicEngine:
    def __init__(
        self,
        config: SupervisorConfig,
        *,
        runner: TaskRunner | None = None,
        progress: Progress | None = None,
        now: Callable[[], datetime] | None = None,
    ) -> None:
        self.config = config
        self.workspace = Workspace(config.repo_root)
        self.store = EpicStore(config.repo_root)
        self.router = ModelRouter(config.models)
        self.progress = progress or (lambda _message: None)
        self.now = now or (lambda: datetime.now(UTC))
        self._progress_spend_base = 0.0
        self.runner = runner or SupervisorEngine(config, progress=self._run_progress)

    def start(self, roadmap_path: Path, limits: EpicLimits) -> EpicState:
        self.workspace.require_clean()
        roadmap = load_roadmap(roadmap_path, self.config.repo_root)
        tasks = {
            task.task_id: EpicTaskState(
                status=(
                    EpicTaskStatus.COMPLETE
                    if task.status is RoadmapTaskStatus.COMPLETE
                    else EpicTaskStatus.PENDING
                ),
                allowed_paths=list(task.allowed_paths),
            )
            for task in roadmap.tasks
        }
        state = EpicState(
            epic_id=roadmap.epic_id,
            roadmap_path=str(roadmap.path.relative_to(self.config.repo_root)),
            roadmap_sha256=roadmap.sha256,
            phase=EpicPhase.RUNNING,
            tasks=tasks,
            limits=limits,
            started_at=self.now().isoformat(),
        )
        self.store.create(state, roadmap)
        self.progress(f"epic={state.epic_id} stage=start spend=$0.0000")
        return self._drive(state, roadmap)

    def resume(self, epic_id: str) -> EpicState:
        state = self.store.load(epic_id)
        roadmap = load_roadmap(self.config.repo_root / state.roadmap_path, self.config.repo_root)
        if roadmap.sha256 != state.roadmap_sha256:
            return self._stop(
                state, EpicPhase.PAUSED, "roadmap changed since epic start", "roadmap_changed"
            )
        try:
            self.workspace.require_clean()
        except WorkspaceError as error:
            return self._stop(state, EpicPhase.PAUSED, str(error), "dirty_worktree")
        state.phase = EpicPhase.RUNNING
        state.stop_reason = None
        state.stop_kind = None
        self.store.save(state)
        return self._drive(state, roadmap)

    def status(self, epic_id: str) -> EpicState:
        return self.store.load(epic_id)

    def _drive(self, state: EpicState, roadmap: Roadmap) -> EpicState:
        while True:
            if state.current_task_id:
                current = state.tasks[state.current_task_id]
                self._progress_spend_base = state.total_usd - current.usage_usd
                result = self._reconcile_current(state)
                if result is not None:
                    return result
            capped = self._limit_reason(state)
            if capped:
                return self._stop(state, EpicPhase.STOPPED, capped, "limit")
            task = self._next_task(state, roadmap)
            if task is None:
                if all(item.status is EpicTaskStatus.COMPLETE for item in state.tasks.values()):
                    return self._stop(
                        state, EpicPhase.COMPLETE, "all roadmap tasks complete", "complete"
                    )
                return self._stop(
                    state, EpicPhase.PAUSED, "no dependency-ready roadmap task", "dependencies"
                )
            task_state = state.tasks[task.task_id]
            task_state.status = EpicTaskStatus.RUNNING
            task_state.attempts += 1
            task_state.run_id = _new_run_id()
            task_state.usage_usd = 0.0
            task_state.failure = None
            state.current_task_id = task.task_id
            self.store.save(state)
            self._progress_spend_base = state.total_usd
            self._apply_remaining_limits(state)
            self.progress(
                f"epic={state.epic_id} task={task.task_id} stage=inspection "
                f"risk=pending spend=${state.total_usd:.4f}"
            )
            run = self.runner.start(
                task=f"{task.task_id}: {task.title}\nCompletion criteria: "
                + "; ".join(task.completion_criteria),
                spec_path=self.config.repo_root / task.spec_path,
                allowed_paths=task.allowed_paths,
                run_id=task_state.run_id,
                epic_id=state.epic_id,
                roadmap_task_id=task.task_id,
            )
            result = self._handle_run(state, run)
            if result is not None:
                return result

    def _reconcile_current(self, state: EpicState) -> EpicState | None:
        task = state.tasks[state.current_task_id or ""]
        if not task.run_id:
            task.status = EpicTaskStatus.PENDING
            state.current_task_id = None
            self.store.save(state)
            return None
        try:
            run = self.runner.status(task.run_id)
        except FileNotFoundError:
            task.status = EpicTaskStatus.PENDING
            task.run_id = None
            state.current_task_id = None
            self.store.save(state)
            return None
        return self._handle_run(state, run)

    def _handle_run(self, state: EpicState, run: RunState) -> EpicState | None:
        task = state.tasks[state.current_task_id or ""]
        if run.epic_id != state.epic_id or run.roadmap_task_id != state.current_task_id:
            return self._stop(
                state,
                EpicPhase.PAUSED,
                "persisted run identity does not match the current roadmap task",
                "run_identity_mismatch",
            )
        self._record_usage(state, task, run)
        architecture_work = any(
            flag in {"architecture_change", "scheduler_strategy_change"}
            for flag in (run.plan or {}).get("flags", [])
        )
        route = self.router.route(
            RiskAssessment(run.risk, tuple(run.risk_reasons), tuple(run.hard_stops)),
            architecture_work=architecture_work,
        )
        self.progress(
            f"epic={state.epic_id} task={state.current_task_id} stage={run.phase.value} "
            f"risk={run.risk.value} "
            f"route={route.implementation_provider}/{route.implementation_model} "
            f"spend=${state.total_usd:.4f}"
        )
        if run.phase is RunPhase.AWAITING_APPROVAL:
            if run.risk in {RiskLevel.LOW, RiskLevel.MEDIUM} and not run.hard_stops:
                run = self.runner.approve(
                    run.run_id,
                    approved_by="dispatch-supervisor-epic",
                    note=(
                        "Automatic Stage 1 approval for explicit "
                        f"{run.risk.value}-risk roadmap task"
                    ),
                )
                self._record_usage(state, task, run)
                return self._handle_run(state, run)
            task.status = EpicTaskStatus.PAUSED
            return self._stop(
                state,
                EpicPhase.PAUSED,
                f"task {state.current_task_id} requires human approval: "
                f"{run.pending_question or '; '.join(run.hard_stops)}",
                "human_approval",
            )
        if run.phase is RunPhase.COMPLETE:
            if run.allowed_paths != task.allowed_paths:
                return self._stop(
                    state,
                    EpicPhase.PAUSED,
                    "completed run scope differs from the pinned roadmap allowed paths",
                    "scope_changed",
                )
            if not self.config.auto_commit or not run.commit:
                return self._stop(
                    state,
                    EpicPhase.PAUSED,
                    "task completed without a clean commit",
                    "missing_commit",
                )
            try:
                self.workspace.require_clean()
            except WorkspaceError as error:
                return self._stop(state, EpicPhase.PAUSED, str(error), "dirty_worktree")
            if self.workspace.head() != run.commit:
                return self._stop(
                    state, EpicPhase.PAUSED, "task commit is not repository HEAD", "commit_mismatch"
                )
            task.status = EpicTaskStatus.COMPLETE
            task.commit = run.commit
            task.failure = None
            state.tasks_completed += 1
            state.current_task_id = None
            self.store.save(state)
            self.progress(
                f"epic={state.epic_id} task={run.roadmap_task_id or '-'} stage=complete "
                f"risk={run.risk.value} spend=${state.total_usd:.4f}"
            )
            return None
        if run.phase is RunPhase.BUDGET_EXHAUSTED:
            task.status = EpicTaskStatus.FAILED
            task.failure = run.failure
            return self._stop(
                state, EpicPhase.STOPPED, run.failure or "task budget exhausted", "budget"
            )
        if run.phase is RunPhase.FAILED:
            task.status = EpicTaskStatus.FAILED
            task.failure = run.failure
            task.run_id = None
            state.current_task_id = None
            kind = (
                "repeated_failure"
                if task.attempts >= state.limits.max_failures_per_task
                else "task_failure"
            )
            reason = (
                f"task {run.roadmap_task_id or '-'} reached repeated failure limit"
                if kind == "repeated_failure"
                else f"task {run.roadmap_task_id or '-'} failed; resume retries it"
            )
            return self._stop(
                state, EpicPhase.STOPPED, f"{reason}: {run.failure or 'unknown error'}", kind
            )
        if run.phase is RunPhase.ESCALATED:
            task.status = EpicTaskStatus.PAUSED
            return self._stop(
                state, EpicPhase.PAUSED, run.failure or "existing hard stop", "hard_stop"
            )
        if run.phase in {
            RunPhase.CREATED,
            RunPhase.CONTEXT_READY,
            RunPhase.INSPECTING,
            RunPhase.ANALYZING,
            RunPhase.PLANNING,
        }:
            task.status = EpicTaskStatus.PENDING
            task.run_id = None
            state.current_task_id = None
            self.store.save(state)
            return None
        return self._stop(
            state,
            EpicPhase.PAUSED,
            f"interrupted task is in durable stage {run.phase.value}; inspect run {run.run_id}",
            "interrupted",
        )

    def _next_task(self, state: EpicState, roadmap: Roadmap) -> RoadmapTask | None:
        complete = {
            task_id
            for task_id, item in state.tasks.items()
            if item.status is EpicTaskStatus.COMPLETE
        }
        return next(
            (
                task
                for task in roadmap.tasks
                if state.tasks[task.task_id].status
                in {EpicTaskStatus.PENDING, EpicTaskStatus.FAILED}
                and set(task.dependencies).issubset(complete)
            ),
            None,
        )

    def _record_usage(self, state: EpicState, task: EpicTaskState, run: RunState) -> None:
        delta = max(0.0, run.usage.total_usd - task.usage_usd)
        task.usage_usd = run.usage.total_usd
        state.total_usd += delta
        self.store.save(state)

    def _limit_reason(self, state: EpicState) -> str | None:
        elapsed = (self.now() - datetime.fromisoformat(state.started_at)).total_seconds() / 60
        if elapsed >= state.limits.max_minutes:
            return "epic wall-clock limit reached"
        if state.total_usd >= state.limits.max_total_usd:
            return "epic monetary limit reached"
        if state.tasks_completed >= state.limits.max_tasks:
            return "epic task-count limit reached"
        return None

    def _apply_remaining_limits(self, state: EpicState) -> None:
        if not isinstance(self.runner, SupervisorEngine):
            return
        elapsed = (self.now() - datetime.fromisoformat(state.started_at)).total_seconds() / 60
        remaining_minutes = max(1, ceil(state.limits.max_minutes - elapsed))
        remaining_usd = max(0.000001, state.limits.max_total_usd - state.total_usd)
        self.runner.budget.limits = replace(
            self.config.limits,
            max_minutes=min(self.config.limits.max_minutes, remaining_minutes),
            max_total_usd=min(self.config.limits.max_total_usd, remaining_usd),
        )

    def _stop(self, state: EpicState, phase: EpicPhase, reason: str, kind: str) -> EpicState:
        state.phase = phase
        state.stop_reason = reason
        state.stop_kind = kind
        self.store.save(state)
        self.progress(
            f"epic={state.epic_id} stage=stop spend=${state.total_usd:.4f} reason={reason}"
        )
        return state

    def _run_progress(self, run: RunState, stage: str, provider: str, model: str) -> None:
        self.progress(
            f"epic={run.epic_id or '-'} task={run.roadmap_task_id or '-'} "
            f"stage={stage} risk={run.risk.value} route={provider}/{model} "
            f"spend=${self._progress_spend_base + run.usage.total_usd:.4f}"
        )


def _new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
