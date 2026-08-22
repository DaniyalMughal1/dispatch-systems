"""Deterministic risk, allowed-path, routing, and continuation policy."""

from __future__ import annotations

import ast
import fnmatch
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from dispatch_supervisor.models import (
    ConfidenceReport,
    GateResult,
    ModelConfig,
    NextAction,
    RiskAssessment,
    RiskLevel,
)

PROTECTED_FILES = {
    "CLAUDE.md",
    "docs/PRODUCT.md",
    "docs/ARCHITECTURE.md",
    "docs/BUILD_PLAN.md",
}
DEPENDENCY_FILES = {
    "pyproject.toml",
    "uv.lock",
    "requirements.txt",
    "package.json",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "Cargo.toml",
    "Cargo.lock",
    "go.mod",
    "go.sum",
}

OPTIMIZER_SEMANTIC_PATTERNS = (
    re.compile(r"\b(?:NewBoolVar|NewIntVar|NewIntervalVar|CpModel|CpSolver)\b"),
    re.compile(r"\.(?:Add|Minimize|Maximize|OnlyEnforceIf)\s*\("),
    re.compile(
        r"(?:^|[^A-Za-z0-9])(?:solver|objective|feasib\w*|decision[_ ]?var\w*|"
        r"solver[_ ]?var\w*|scheduler|scheduling[_ ]?strategy)(?:\b|_)",
        re.IGNORECASE,
    ),
)
HARD_CONSTRAINT_PATTERNS = (
    re.compile(r"\bcheck_hc\d+\b"),
    re.compile(r"\bConstraintType\b"),
    re.compile(r"\b(?:hard constraint|constraint violation)\b", re.IGNORECASE),
)
SAFETY_PATTERNS = (
    re.compile(r"\b(?:dispatch|cancel|reassign|notify)\s*\("),
    re.compile(r"\bsubprocess\.(?:run|Popen|call)\b"),
    re.compile(r"\bos\.system\b"),
)


@dataclass(frozen=True)
class Route:
    implementation_provider: str
    implementation_model: str
    review_model: str | None
    mandatory_review: bool
    analysis_model: str | None = None
    human_before_implementation: bool = False


class AllowedPathPolicy:
    def __init__(self, patterns: tuple[str, ...]) -> None:
        if not patterns:
            raise ValueError("every run requires at least one explicit allowed path")
        self.patterns = patterns

    def allows(self, path: str) -> bool:
        normalized = str(PurePosixPath(path))
        if normalized.startswith("../") or normalized.startswith("/"):
            return False
        return any(fnmatch.fnmatch(normalized, pattern) for pattern in self.patterns)

    def rejected(self, paths: tuple[str, ...]) -> tuple[str, ...]:
        return tuple(path for path in paths if not self.allows(path))


class SemanticRiskClassifier:
    def assess(
        self,
        *,
        changed_paths: tuple[str, ...],
        diff_text: str,
        allowed_paths: tuple[str, ...],
        public_api_changed: bool = False,
        supervisor_flags: tuple[str, ...] = (),
    ) -> RiskAssessment:
        level = RiskLevel.LOW
        reasons: list[str] = []
        hard_stops: list[str] = []
        semantic_signals: list[str] = []

        rejected = AllowedPathPolicy(allowed_paths).rejected(changed_paths)
        if rejected:
            hard_stops.append("patch touches unapproved paths: " + ", ".join(rejected))

        for path in changed_paths:
            name = Path(path).name
            if path in PROTECTED_FILES:
                hard_stops.append(f"protected architecture/spec file changed: {path}")
            if name in DEPENDENCY_FILES:
                hard_stops.append(f"dependency or lockfile changed: {path}")

        runtime_diff = self._runtime_diff(diff_text)
        if self._matches(runtime_diff, OPTIMIZER_SEMANTIC_PATTERNS):
            level = RiskLevel.CRITICAL
            semantic_signals.append("optimizer or scheduler semantics changed")
        if self._matches(runtime_diff, HARD_CONSTRAINT_PATTERNS):
            level = RiskLevel.CRITICAL
            semantic_signals.append("hard-constraint or feasibility behavior changed")
        if public_api_changed:
            level = RiskLevel.CRITICAL
            hard_stops.append("public API signature or export changed")
        if self._matches(runtime_diff, SAFETY_PATTERNS):
            level = RiskLevel.maximum(level, RiskLevel.HIGH)
            reasons.append("runtime side-effect or command execution code changed")

        if any("test" not in path.lower() and path.endswith(".py") for path in changed_paths):
            level = RiskLevel.maximum(level, RiskLevel.MEDIUM)
        if any(Path(path).name == "constraints.py" for path in changed_paths):
            level = RiskLevel.maximum(level, RiskLevel.HIGH)
            reasons.append("constraint module changed")
        if len(changed_paths) > 8:
            level = RiskLevel.maximum(level, RiskLevel.HIGH)
            reasons.append("change spans more than eight files")

        for flag in supervisor_flags:
            normalized = flag.strip().lower()
            if normalized in {
                "architecture_change",
                "spec_change",
                "public_api_change",
                "new_dependency",
                "safety_decision",
                "scheduler_strategy_change",
            }:
                hard_stops.append(f"supervisor flagged {normalized}")
                level = RiskLevel.CRITICAL

        if semantic_signals:
            reasons.extend(semantic_signals)
        if not reasons:
            reasons.append("no high-risk semantic behavior detected")
        return RiskAssessment(
            level=level,
            reasons=tuple(dict.fromkeys(reasons)),
            hard_stops=tuple(dict.fromkeys(hard_stops)),
            semantic_signals=tuple(dict.fromkeys(semantic_signals)),
        )

    @staticmethod
    def _matches(text: str, patterns: tuple[re.Pattern[str], ...]) -> bool:
        return any(pattern.search(text) for pattern in patterns)

    @staticmethod
    def _runtime_diff(diff_text: str) -> str:
        lines: list[str] = []
        current_runtime_file = False
        for line in diff_text.splitlines():
            if line.startswith("+++ b/"):
                path = line[6:]
                current_runtime_file = path.endswith(".py") and "/tests/" not in f"/{path}"
                continue
            if current_runtime_file and line.startswith("@@"):
                closing = line.find("@@", 2)
                if closing >= 0:
                    lines.append(line[closing + 2 :].strip())
                continue
            if (
                current_runtime_file
                and line[:1] in {"+", "-"}
                and not line.startswith(("+++", "---"))
            ):
                stripped = line[1:].strip()
                if stripped and not stripped.startswith("#"):
                    lines.append(stripped)
        return "\n".join(lines)


class PublicApiDetector:
    """Compare public Python signatures, not raw line counts."""

    def changed(self, before: str, after: str) -> bool:
        try:
            return self._signatures(before) != self._signatures(after)
        except SyntaxError:
            return True

    def _signatures(self, source: str) -> tuple[str, ...]:
        tree = ast.parse(source)
        signatures: list[str] = []
        for node in tree.body:
            if isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) and not node.name.startswith("_"):
                signatures.append(
                    f"function:{node.name}:{ast.dump(node.args, include_attributes=False)}"
                )
            elif isinstance(node, ast.ClassDef) and not node.name.startswith("_"):
                bases = ",".join(ast.dump(base, include_attributes=False) for base in node.bases)
                methods = [
                    f"{child.name}:{ast.dump(child.args, include_attributes=False)}"
                    for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and not child.name.startswith("_")
                ]
                signatures.append(f"class:{node.name}:{bases}:{'|'.join(methods)}")
            elif self._assigned_name(node) == "__all__":
                signatures.append(f"exports:{ast.dump(node, include_attributes=False)}")
        return tuple(signatures)

    @staticmethod
    def _assigned_name(node: ast.stmt) -> str | None:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            return target.id if isinstance(target, ast.Name) else None
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            return node.target.id
        return None


class ModelRouter:
    def __init__(self, models: ModelConfig) -> None:
        for field_name in ("builder_low", "builder_medium"):
            model = getattr(models, field_name)
            if not model.startswith("qwen/"):
                raise ValueError(
                    f"{field_name} must be an OpenRouter Qwen model identifier, got {model!r}"
                )
        self.models = models

    def route(self, risk: RiskAssessment, architecture_work: bool = False) -> Route:
        if risk.level is RiskLevel.CRITICAL:
            builder = (
                self.models.builder_architecture
                if architecture_work
                else self.models.builder_critical
            )
            return Route(
                implementation_provider="claude",
                implementation_model=builder,
                review_model=self.models.reviewer_critical,
                mandatory_review=True,
                analysis_model=self.models.planner,
                human_before_implementation=True,
            )
        if risk.level is RiskLevel.HIGH:
            return Route(
                implementation_provider="claude",
                implementation_model=self.models.builder_high,
                review_model=self.models.reviewer_default,
                mandatory_review=True,
            )
        model = (
            self.models.builder_low if risk.level is RiskLevel.LOW else self.models.builder_medium
        )
        return Route(
            implementation_provider="openrouter",
            implementation_model=model,
            review_model=self.models.reviewer_default,
            mandatory_review=False,
        )


class ContinuationPolicy:
    """Deterministic gates dominate confidence and model judgment."""

    def decide(
        self,
        *,
        risk: RiskAssessment,
        confidence: ConfidenceReport,
        gates: tuple[GateResult, ...],
        mandatory_review: bool,
    ) -> NextAction:
        if risk.requires_human or confidence.needs_human:
            return NextAction.HUMAN
        if not gates or any(not gate.passed for gate in gates):
            return NextAction.HUMAN
        if confidence.confidence < 0.75:
            return NextAction.HUMAN
        if mandatory_review or confidence.confidence <= 0.90:
            return NextAction.REVIEW
        return NextAction.CONTINUE
