from __future__ import annotations

import subprocess
from collections import deque
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dispatch_supervisor.context import REQUIRED_DOCS
from dispatch_supervisor.decisions import DecisionCache
from dispatch_supervisor.engine import Provider, SupervisorEngine
from dispatch_supervisor.models import (
    ConfidenceReport,
    GateCommand,
    ModelConfig,
    ModelReply,
    RunLimits,
    RunPhase,
    SupervisorConfig,
)
from dispatch_supervisor.providers import ClaudeProvider


class FakeProvider:
    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self.payloads = deque(payloads)
        self.prompts: list[str] = []

    def invoke(self, prompt: str, _response_schema: dict[str, Any]) -> ModelReply:
        self.prompts.append(prompt)
        payload = dict(self.payloads.popleft())
        output_tokens = payload.pop("_output_tokens", None)
        return ModelReply(
            payload=payload,
            confidence=ConfidenceReport(
                confidence=float(payload["confidence"]),
                reason=str(payload["reason"]),
                needs_human=bool(payload["needs_human"]),
                uncertainties=tuple(payload["uncertainties"]),
            ),
            usage_usd=0.01,
            output_tokens=output_tokens,
        )


class TestEngine(SupervisorEngine):
    __test__ = False

    def __init__(self, *args: Any, builder: Provider, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.builder = builder

    def _builder_provider(self, _provider: str, _model: str) -> Provider:
        return self.builder


def common_confidence() -> dict[str, Any]:
    return {
        "confidence": 0.99,
        "reason": "clear and bounded",
        "needs_human": False,
        "uncertainties": [],
    }


def config(repo: Path) -> SupervisorConfig:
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
        limits=RunLimits(max_context_lines=2_000),
        gates=(GateCommand("tests", ("python3", "-c", "print('ok')")),),
        auto_commit=False,
    )


def supervisor_payloads() -> list[dict[str, Any]]:
    confidence = common_confidence()
    return [
        {
            "task_class": "docs",
            "architecture_work": False,
            "risk": "low",
            "risk_reasons": ["ordinary documentation"],
            "flags": [],
            "planner_assignment": "Plan the README change",
            **confidence,
        },
        {
            "approved": True,
            "risk": "low",
            "risk_reasons": ["ordinary documentation"],
            "flags": [],
            "human_question": "Approve the bounded README plan?",
            "decision_classification": "implementation",
            **confidence,
        },
        {
            "approved": True,
            "plan_match": True,
            "flags": [],
            "explanation": "All gates passed and scope matches",
            **confidence,
        },
    ]


def planner_payload() -> dict[str, Any]:
    return {
        "summary": "Add one approved README line",
        "steps": ["Update README"],
        "files": ["README.md"],
        "tests": ["Run deterministic gate"],
        "decisions": [
            {
                "question": "Which sentence should be used?",
                "classification": "implementation",
                "resolution": "Use the approved sentence",
            }
        ],
        "flags": [],
        **common_confidence(),
    }


def readme_patch() -> str:
    return """diff --git a/README.md b/README.md
index b6fbd68..b2a8f66 100644
--- a/README.md
+++ b/README.md
@@ -1 +1,2 @@
 # Before
+After
"""


def test_engine_stops_for_approval_then_completes_low_risk_run(git_repo: Path) -> None:
    supervisor = FakeProvider(supervisor_payloads())
    planner = FakeProvider([planner_payload()])
    builder = FakeProvider(
        [
            {
                "summary": "Updated README",
                "patch": readme_patch(),
                "plan_match": True,
                **common_confidence(),
            }
        ]
    )
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=supervisor,
        planner_provider=planner,
        builder=builder,
    )

    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert planned.phase is RunPhase.AWAITING_APPROVAL
    assert (git_repo / "README.md").read_text(encoding="utf-8") == "# Before\n"

    finished = engine.approve(planned.run_id, approved_by="tester", note="approved")

    assert finished.phase is RunPhase.COMPLETE
    assert finished.gate_results[-1]["passed"] is True
    assert (git_repo / "README.md").read_text(encoding="utf-8") == "# Before\nAfter\n"
    assert len(supervisor.prompts) == 3


def test_engine_preserves_unapproved_patch_and_requires_explicit_scope(git_repo: Path) -> None:
    supervisor = FakeProvider(supervisor_payloads())
    planner = FakeProvider([planner_payload()])
    outside_patch = """diff --git a/UNAPPROVED.md b/UNAPPROVED.md
new file mode 100644
--- /dev/null
+++ b/UNAPPROVED.md
@@ -0,0 +1 @@
+After
"""
    builder = FakeProvider(
        [
            {
                "summary": "Wrong path",
                "patch": outside_patch,
                "plan_match": False,
                **common_confidence(),
            },
            {
                "summary": "Approved expanded path",
                "patch": outside_patch,
                "plan_match": True,
                **common_confidence(),
            },
        ]
    )
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=supervisor,
        planner_provider=planner,
        builder=builder,
    )
    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    stopped = engine.approve(planned.run_id, approved_by="tester", note="approved")

    assert stopped.phase is RunPhase.ESCALATED
    assert "outside the approved scope" in (stopped.failure or "")
    assert not (git_repo / "UNAPPROVED.md").exists()
    assert (engine.store.run_dir(planned.run_id) / "iteration-1.patch").is_file()

    finished = engine.approve(
        planned.run_id,
        approved_by="tester",
        note="explicitly approved the additional path",
        additional_allowed_paths=("UNAPPROVED.md",),
    )

    assert finished.phase is RunPhase.COMPLETE
    assert (git_repo / "UNAPPROVED.md").read_text(encoding="utf-8") == "After\n"


def test_engine_stops_unexpected_critical_semantics_before_apply(git_repo: Path) -> None:
    source = git_repo / "module.py"
    source.write_text("def work() -> int:\n    return 1\n", encoding="utf-8")
    subprocess.run(["git", "add", "module.py"], cwd=git_repo, check=True)
    subprocess.run(["git", "commit", "-m", "add module"], cwd=git_repo, check=True)
    supervisor = FakeProvider(supervisor_payloads()[:2])
    plan = planner_payload()
    plan["files"] = ["module.py"]
    planner = FakeProvider([plan])
    critical_patch = """diff --git a/module.py b/module.py
--- a/module.py
+++ b/module.py
@@ -1,2 +1,2 @@
 def work() -> int:
-    return 1
+    return model.Minimize(total_cost)
"""
    builder = FakeProvider(
        [
            {
                "summary": "Unexpected solver change",
                "patch": critical_patch,
                "plan_match": False,
                **common_confidence(),
            }
        ]
    )
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=supervisor,
        planner_provider=planner,
        builder=builder,
    )
    planned = engine.start(
        task="Make the approved internal edit",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("module.py",),
    )

    stopped = engine.approve(planned.run_id, approved_by="tester", note="approved")

    assert stopped.phase is RunPhase.ESCALATED
    assert "new protected decision before apply" in (stopped.failure or "")
    assert source.read_text(encoding="utf-8") == "def work() -> int:\n    return 1\n"


def test_planning_and_review_use_cached_facts_without_repository_tools(git_repo: Path) -> None:
    supervisor_responses = supervisor_payloads()
    supervisor_responses[0]["risk"] = "high"
    supervisor_responses[0]["risk_reasons"] = ["review required"]
    supervisor_responses[1]["risk"] = "high"
    supervisor_responses[1]["risk_reasons"] = ["review required"]
    supervisor = FakeProvider(supervisor_responses)
    plan_reply = planner_payload()
    review_reply = {
        "clean": True,
        "findings": [],
        "fix_instructions": "",
        **common_confidence(),
    }
    builder = FakeProvider(
        [
            {
                "summary": "Updated README",
                "patch": readme_patch(),
                "plan_match": True,
                **common_confidence(),
            }
        ]
    )

    with patch(
        "dispatch_supervisor.engine.ClaudeProvider.invoke",
        side_effect=[
            ModelReply(
                payload=plan_reply,
                confidence=ConfidenceReport(0.99, "clear and bounded", False),
            ),
            ModelReply(
                payload=review_reply,
                confidence=ConfidenceReport(0.99, "clear and bounded", False),
            ),
        ],
    ) as claude_invoke:
        engine = TestEngine(config(git_repo), supervisor_provider=supervisor, builder=builder)
        planned = engine.start(
            task="Add the approved README line",
            spec_path=git_repo / "docs/spec.md",
            allowed_paths=("README.md",),
        )
        finished = engine.approve(planned.run_id, approved_by="tester", note="approved")

    assert finished.phase is RunPhase.COMPLETE
    assert claude_invoke.call_count == 2
    assert "PLANNING CONTEXT" in claude_invoke.call_args_list[0].args[0]
    assert "FACT BUNDLE" in claude_invoke.call_args_list[1].args[0]
    assert isinstance(engine.planner_provider, ClaudeProvider)
    assert engine.planner_provider.inspection_root is None


def test_stage_metrics_report_cache_hits_and_model_reasons(git_repo: Path) -> None:
    first = TestEngine(
        config(git_repo),
        supervisor_provider=FakeProvider(supervisor_payloads()[:2]),
        planner_provider=FakeProvider([planner_payload()]),
        builder=FakeProvider([]),
    ).start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )
    second = TestEngine(
        config(git_repo),
        supervisor_provider=FakeProvider(supervisor_payloads()[:2]),
        planner_provider=FakeProvider([planner_payload()]),
        builder=FakeProvider([]),
    ).start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert first.stage_metrics[0]["stage"] == "inspection"
    assert first.stage_metrics[0]["cache_hit"] is False
    assert second.stage_metrics[0]["cache_hit"] is True
    assert all(metric["reason"] for metric in second.stage_metrics)


def test_settled_decision_is_injected_and_not_re_escalated(git_repo: Path) -> None:
    DecisionCache(git_repo).append(
        decision_id="approved-1",
        decision="Use the approved sentence",
        why="Already approved in an earlier run",
        scope="repo",
        approved_by="tester",
        source_spec="docs/spec.md",
        source_paths=tuple(git_repo / path for path in REQUIRED_DOCS)
        + (git_repo / "docs/spec.md",),
    )
    supervisor = FakeProvider(supervisor_payloads()[:2])
    planner = FakeProvider([planner_payload()])
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=supervisor,
        planner_provider=planner,
        builder=FakeProvider([]),
    )

    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert planned.phase is RunPhase.AWAITING_APPROVAL
    assert planned.plan is not None
    assert planned.plan["decisions"] == []
    assert "approved-1" in planner.prompts[0]


def test_implementation_decision_does_not_create_a_human_escalation(git_repo: Path) -> None:
    supervisor_replies = supervisor_payloads()[:2]
    supervisor_replies[1].update(
        {
            "approved": False,
            "human_question": "Which internal helper name should be used?",
            "decision_classification": "implementation",
            "needs_human": True,
            "reason": "An internal helper name remains open",
        }
    )
    plan = planner_payload()
    plan["decisions"] = [
        {
            "question": "Which internal helper name should be used?",
            "classification": "implementation",
            "resolution": "Use _render_summary.",
        }
    ]
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=FakeProvider(supervisor_replies),
        planner_provider=FakeProvider([plan]),
        builder=FakeProvider([]),
    )

    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert planned.phase is RunPhase.AWAITING_APPROVAL
    assert planned.hard_stops == []
    assert "internal helper" not in (planned.pending_question or "")


def test_architecture_decision_remains_a_human_stop(git_repo: Path) -> None:
    supervisor_replies = supervisor_payloads()[:2]
    supervisor_replies[1].update(
        {
            "approved": False,
            "human_question": "Should the system add a second scheduling engine?",
            "decision_classification": "architecture",
        }
    )
    plan = planner_payload()
    plan["decisions"] = [
        {
            "question": "Should the system add a second scheduling engine?",
            "classification": "architecture",
            "resolution": "Await a human architecture decision.",
        }
    ]
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=FakeProvider(supervisor_replies),
        planner_provider=FakeProvider([plan]),
        builder=FakeProvider([]),
    )

    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert planned.phase is RunPhase.AWAITING_APPROVAL
    assert planned.pending_question == "Should the system add a second scheduling engine?"
    assert any("architecture decision" in stop for stop in planned.hard_stops)


def test_planner_retries_once_when_output_exceeds_its_token_budget(git_repo: Path) -> None:
    oversized = planner_payload()
    oversized["_output_tokens"] = 2_001
    planner = FakeProvider([oversized, planner_payload()])
    engine = TestEngine(
        config(git_repo),
        supervisor_provider=FakeProvider(supervisor_payloads()[:2]),
        planner_provider=planner,
        builder=FakeProvider([]),
    )

    planned = engine.start(
        task="Add the approved README line",
        spec_path=git_repo / "docs/spec.md",
        allowed_paths=("README.md",),
    )

    assert planned.phase is RunPhase.AWAITING_APPROVAL
    assert len(planner.prompts) == 2
    assert "COMPRESSION RETRY" in planner.prompts[1]
