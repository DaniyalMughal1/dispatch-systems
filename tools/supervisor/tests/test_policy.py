from __future__ import annotations

import pytest

from dispatch_supervisor.models import (
    ConfidenceReport,
    GateResult,
    ModelConfig,
    NextAction,
    RiskAssessment,
    RiskLevel,
)
from dispatch_supervisor.policy import (
    AllowedPathPolicy,
    ContinuationPolicy,
    ModelRouter,
    PublicApiDetector,
    SemanticRiskClassifier,
)


def test_allowed_paths_reject_scope_expansion_and_traversal() -> None:
    policy = AllowedPathPolicy(("docs/**", "README.md"))

    assert policy.allows("docs/feature.md")
    assert policy.allows("README.md")
    assert not policy.allows("apps/api/src/solver.py")
    assert not policy.allows("../README.md")


def test_optimizer_behavior_is_critical_outside_optimizer_directory() -> None:
    diff = """diff --git a/apps/api/src/service.py b/apps/api/src/service.py
+++ b/apps/api/src/service.py
@@
+model.Minimize(total_deadhead)
"""

    risk = SemanticRiskClassifier().assess(
        changed_paths=("apps/api/src/service.py",),
        diff_text=diff,
        allowed_paths=("apps/api/src/service.py",),
    )

    assert risk.level is RiskLevel.CRITICAL
    assert "optimizer or scheduler semantics changed" in risk.semantic_signals


def test_optimizer_function_context_makes_numeric_change_critical() -> None:
    diff = """diff --git a/apps/api/src/scoring.py b/apps/api/src/scoring.py
+++ b/apps/api/src/scoring.py
@@ -20,2 +20,2 @@ def build_objective(model: object) -> object:
-    weight = 10
+    weight = 20
"""

    risk = SemanticRiskClassifier().assess(
        changed_paths=("apps/api/src/scoring.py",),
        diff_text=diff,
        allowed_paths=("apps/api/src/scoring.py",),
    )

    assert risk.level is RiskLevel.CRITICAL
    assert "optimizer or scheduler semantics changed" in risk.semantic_signals


def test_optimizer_words_in_docs_do_not_create_semantic_critical_signal() -> None:
    diff = """diff --git a/docs/notes.md b/docs/notes.md
+++ b/docs/notes.md
@@
+The objective ordering remains unchanged.
"""

    risk = SemanticRiskClassifier().assess(
        changed_paths=("docs/notes.md",),
        diff_text=diff,
        allowed_paths=("docs/**",),
    )

    assert risk.level is RiskLevel.LOW


def test_unapproved_path_is_a_hard_stop() -> None:
    risk = SemanticRiskClassifier().assess(
        changed_paths=("README.md", "apps/api/src/solver.py"),
        diff_text="",
        allowed_paths=("README.md",),
    )

    assert risk.requires_human
    assert "apps/api/src/solver.py" in risk.hard_stops[0]


def test_public_api_detector_compares_semantic_signatures() -> None:
    detector = PublicApiDetector()
    before = "def calculate(value: int) -> int:\n    return value\n"
    body_only = "def calculate(value: int) -> int:\n    return value + 1\n"
    signature_change = (
        "def calculate(value: int, scale: int = 1) -> int:\n    return value * scale\n"
    )

    assert not detector.changed(before, body_only)
    assert detector.changed(before, signature_change)
    assert detector.changed('__all__ = ["calculate"]\n', '__all__ = ["calculate", "scale"]\n')


def test_continuation_requires_every_gate_to_pass() -> None:
    policy = ContinuationPolicy()
    risk = RiskAssessment(RiskLevel.LOW, ("ordinary docs",))
    confidence = ConfidenceReport(0.99, "high", False)
    failed = GateResult("tests", False, 1, "failure", 0.1)
    passed = GateResult("tests", True, 0, "ok", 0.1)

    assert (
        policy.decide(
            risk=risk,
            confidence=confidence,
            gates=(failed,),
            mandatory_review=False,
        )
        is NextAction.HUMAN
    )
    assert (
        policy.decide(
            risk=risk,
            confidence=confidence,
            gates=(passed,),
            mandatory_review=False,
        )
        is NextAction.CONTINUE
    )


def test_critical_route_requires_human_and_mandatory_opus_review() -> None:
    models = ModelConfig(
        supervisor="gpt",
        planner="opus",
        builder_low="qwen/qwen3-coder-next",
        builder_medium="qwen/qwen3-coder-next",
        builder_high="sonnet",
        builder_critical="sonnet",
        builder_architecture="opus",
        reviewer_default="sonnet",
        reviewer_critical="opus",
    )
    route = ModelRouter(models).route(
        RiskAssessment(RiskLevel.CRITICAL, ("objective ordering changed",)),
        architecture_work=False,
    )

    assert route.analysis_model == "opus"
    assert route.human_before_implementation
    assert route.implementation_model == "sonnet"
    assert route.review_model == "opus"
    assert route.mandatory_review


def test_high_route_upgrades_builder_to_sonnet() -> None:
    models = ModelConfig(
        supervisor="gpt",
        planner="opus",
        builder_low="qwen/qwen3-coder-next",
        builder_medium="qwen/qwen3-coder-next",
        builder_high="sonnet",
        builder_critical="sonnet",
        builder_architecture="opus",
        reviewer_default="sonnet",
        reviewer_critical="opus",
    )

    route = ModelRouter(models).route(RiskAssessment(RiskLevel.HIGH, ("high risk",)))

    assert route.implementation_provider == "claude"
    assert route.implementation_model == "sonnet"
    assert route.mandatory_review


@pytest.mark.parametrize("level", [RiskLevel.LOW, RiskLevel.MEDIUM])
def test_normal_implementation_routes_to_qwen_on_openrouter(level: RiskLevel) -> None:
    models = ModelConfig(
        supervisor="gpt",
        planner="opus",
        builder_low="qwen/qwen3-coder-next",
        builder_medium="qwen/qwen3-coder-next",
        builder_high="sonnet",
        builder_critical="sonnet",
        builder_architecture="opus",
        reviewer_default="sonnet",
        reviewer_critical="opus",
    )

    route = ModelRouter(models).route(RiskAssessment(level, ("normal implementation",)))

    assert route.implementation_provider == "openrouter"
    assert route.implementation_model == "qwen/qwen3-coder-next"


def test_normal_builder_config_rejects_non_qwen_models() -> None:
    models = ModelConfig(
        supervisor="gpt",
        planner="opus",
        builder_low="claude-sonnet",
        builder_medium="qwen/qwen3-coder-next",
        builder_high="sonnet",
        builder_critical="sonnet",
        builder_architecture="opus",
        reviewer_default="sonnet",
        reviewer_critical="opus",
    )

    with pytest.raises(ValueError, match="OpenRouter Qwen"):
        ModelRouter(models)
