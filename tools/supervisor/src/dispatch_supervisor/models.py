"""Typed contracts shared by the supervisor components."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

    @property
    def rank(self) -> int:
        return {
            RiskLevel.LOW: 0,
            RiskLevel.MEDIUM: 1,
            RiskLevel.HIGH: 2,
            RiskLevel.CRITICAL: 3,
        }[self]

    @classmethod
    def maximum(cls, *levels: RiskLevel) -> RiskLevel:
        return max(levels, key=lambda level: level.rank)


class RunPhase(StrEnum):
    CREATED = "created"
    CONTEXT_READY = "context_ready"
    INSPECTING = "inspecting"
    ANALYZING = "analyzing"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    IMPLEMENTING = "implementing"
    VALIDATING = "validating"
    REVIEWING = "reviewing"
    VERIFYING = "verifying"
    COMMITTING = "committing"
    COMPLETE = "complete"
    ESCALATED = "escalated"
    FAILED = "failed"
    BUDGET_EXHAUSTED = "budget_exhausted"


class NextAction(StrEnum):
    CONTINUE = "continue"
    REVIEW = "review"
    HUMAN = "human"


@dataclass(frozen=True)
class GateCommand:
    name: str
    command: tuple[str, ...]
    cwd: str = "."
    timeout_seconds: int = 300


@dataclass(frozen=True)
class RunLimits:
    max_iterations: int = 4
    max_minutes: int = 45
    max_total_usd: float = 5.0
    max_claude_calls: int = 3
    max_supervisor_calls: int = 8
    max_builder_calls: int = 6
    max_context_lines: int = 2_000
    max_inspection_tokens: int = 4_000
    max_planning_context_tokens: int = 6_000
    max_planning_output_tokens: int = 2_000
    max_approval_output_tokens: int = 1_000


@dataclass(frozen=True)
class ModelConfig:
    supervisor: str
    planner: str
    builder_low: str
    builder_medium: str
    builder_high: str
    builder_critical: str
    builder_architecture: str
    reviewer_default: str
    reviewer_critical: str


@dataclass(frozen=True)
class SupervisorConfig:
    repo_root: Path
    models: ModelConfig
    limits: RunLimits
    gates: tuple[GateCommand, ...]
    auto_commit: bool = True


@dataclass(frozen=True)
class ConfidenceReport:
    confidence: float
    reason: str
    needs_human: bool
    uncertainties: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("confidence must be between 0 and 1")


@dataclass(frozen=True)
class ModelReply:
    payload: dict[str, Any]
    confidence: ConfidenceReport
    usage_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class ContextManifest:
    included_files: tuple[str, ...]
    excluded_files: tuple[str, ...]
    writable_paths: tuple[str, ...]
    read_only_files: tuple[str, ...]
    line_count: int
    approximate_tokens: int
    content: str


@dataclass(frozen=True)
class FactBundle:
    cache_key: str
    cache_hit: bool
    source_hashes: dict[str, str]
    facts: dict[str, Any]
    approximate_tokens: int

    @property
    def content(self) -> str:
        return json.dumps(self.facts, indent=2, sort_keys=True)


@dataclass(frozen=True)
class PlanningContext:
    approximate_tokens: int
    content: str


@dataclass(frozen=True)
class RiskAssessment:
    level: RiskLevel
    reasons: tuple[str, ...]
    hard_stops: tuple[str, ...] = ()
    semantic_signals: tuple[str, ...] = ()

    @property
    def requires_human(self) -> bool:
        return bool(self.hard_stops) or self.level is RiskLevel.CRITICAL


@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    return_code: int
    output: str
    duration_seconds: float


@dataclass
class UsageLedger:
    total_usd: float = 0.0
    claude_calls: int = 0
    supervisor_calls: int = 0
    builder_calls: int = 0
    unpriced_calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0


@dataclass
class RunState:
    run_id: str
    task: str
    spec_path: str
    allowed_paths: list[str]
    baseline_commit: str
    phase: RunPhase = RunPhase.CREATED
    risk: RiskLevel = RiskLevel.LOW
    risk_reasons: list[str] = field(default_factory=list)
    hard_stops: list[str] = field(default_factory=list)
    iteration: int = 0
    approved: bool = False
    approval_note: str | None = None
    plan: dict[str, Any] | None = None
    pending_question: str | None = None
    changed_paths: list[str] = field(default_factory=list)
    gate_results: list[dict[str, Any]] = field(default_factory=list)
    stage_metrics: list[dict[str, Any]] = field(default_factory=list)
    usage: UsageLedger = field(default_factory=UsageLedger)
    started_at: str = ""
    updated_at: str = ""
    finished_at: str | None = None
    commit: str | None = None
    failure: str | None = None
    epic_id: str | None = None
    roadmap_task_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["phase"] = self.phase.value
        data["risk"] = self.risk.value
        return data

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> RunState:
        copied = dict(data)
        copied["phase"] = RunPhase(copied["phase"])
        copied["risk"] = RiskLevel(copied["risk"])
        copied["usage"] = UsageLedger(**copied.get("usage", {}))
        return cls(**copied)
