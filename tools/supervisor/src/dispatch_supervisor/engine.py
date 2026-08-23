"""State machine owned by the OpenAI-supervised orchestration process."""

from __future__ import annotations

import fnmatch
import json
import re
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

from dispatch_supervisor.confidence import ConfidenceCalibrator
from dispatch_supervisor.context import (
    REQUIRED_DOCS,
    ContextBuilder,
    FactBundleBuilder,
    PlanningContextBuilder,
)
from dispatch_supervisor.decisions import DecisionCache, DecisionClass, protected_plan_decisions
from dispatch_supervisor.models import (
    ContextManifest,
    FactBundle,
    GateResult,
    ModelReply,
    NextAction,
    RiskAssessment,
    RiskLevel,
    RunPhase,
    RunState,
    SupervisorConfig,
)
from dispatch_supervisor.policy import ContinuationPolicy, ModelRouter, SemanticRiskClassifier
from dispatch_supervisor.prompts import (
    INTAKE_SCHEMA,
    PATCH_SCHEMA,
    PLAN_APPROVAL_SCHEMA,
    PLAN_SCHEMA,
    REVIEW_SCHEMA,
    VERIFY_SCHEMA,
    builder_prompt,
    plan_approval_prompt,
    planner_prompt,
    reviewer_prompt,
    supervisor_intake_prompt,
    verification_prompt,
)
from dispatch_supervisor.providers import (
    ClaudeProvider,
    OpenAISupervisor,
    OpenRouterBuilder,
    ProviderError,
)
from dispatch_supervisor.store import RunStore, utc_now
from dispatch_supervisor.workspace import Workspace, WorkspaceError


class Provider(Protocol):
    def invoke(self, prompt: str, response_schema: dict[str, Any]) -> ModelReply: ...


class BudgetError(RuntimeError):
    pass


class BudgetManager:
    def __init__(self, config: SupervisorConfig) -> None:
        self.limits = config.limits

    def before_call(self, state: RunState, role: str) -> None:
        started = datetime.fromisoformat(state.started_at)
        elapsed_minutes = (datetime.now(UTC) - started).total_seconds() / 60
        if elapsed_minutes >= self.limits.max_minutes:
            raise BudgetError("wall-clock budget exhausted")
        if state.usage.total_usd >= self.limits.max_total_usd:
            raise BudgetError("monetary budget exhausted")
        limits = {
            "claude": (state.usage.claude_calls, self.limits.max_claude_calls),
            "supervisor": (state.usage.supervisor_calls, self.limits.max_supervisor_calls),
            "builder": (state.usage.builder_calls, self.limits.max_builder_calls),
        }
        used, maximum = limits[role]
        if used >= maximum:
            raise BudgetError(f"{role} call budget exhausted")

    def record(self, state: RunState, role: str, reply: ModelReply) -> None:
        self._record_call(state, role)
        state.usage.input_tokens += reply.input_tokens or 0
        state.usage.output_tokens += reply.output_tokens or 0
        if reply.usage_usd is None:
            state.usage.unpriced_calls += 1
        else:
            state.usage.total_usd += reply.usage_usd

    def record_failure(self, state: RunState, role: str) -> None:
        self._record_call(state, role)
        state.usage.unpriced_calls += 1

    @staticmethod
    def _record_call(state: RunState, role: str) -> None:
        if role == "claude":
            state.usage.claude_calls += 1
        elif role == "supervisor":
            state.usage.supervisor_calls += 1
        else:
            state.usage.builder_calls += 1


class SupervisorEngine:
    def __init__(
        self,
        config: SupervisorConfig,
        *,
        supervisor_provider: Provider | None = None,
        planner_provider: Provider | None = None,
        progress: Callable[[RunState, str, str, str], None] | None = None,
    ) -> None:
        self.config = config
        self.store = RunStore(config.repo_root)
        self.workspace = Workspace(config.repo_root)
        self.classifier = SemanticRiskClassifier()
        self.router = ModelRouter(config.models)
        self.continuation = ContinuationPolicy()
        self.calibrator = ConfidenceCalibrator(config.repo_root)
        self.decisions = DecisionCache(config.repo_root)
        self.budget = BudgetManager(config)
        self.supervisor_provider = supervisor_provider or OpenAISupervisor(config.models.supervisor)
        self.planner_provider = planner_provider or ClaudeProvider(config.models.planner)
        self.progress = progress or (lambda _state, _stage, _provider, _model: None)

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
        self.workspace.require_clean()
        if not allowed_paths:
            raise ValueError("--allow is required at least once")
        resolved_spec = spec_path.resolve()
        if not resolved_spec.is_relative_to(self.config.repo_root):
            raise ValueError("the feature spec must live inside the repository")
        run_id = run_id or (
            datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
        )
        state = RunState(
            run_id=run_id,
            task=task,
            spec_path=str(resolved_spec.relative_to(self.config.repo_root)),
            allowed_paths=list(allowed_paths),
            baseline_commit=self.workspace.head(),
            started_at=utc_now(),
            epic_id=epic_id,
            roadmap_task_id=roadmap_task_id,
        )
        self.store.create(state)
        try:
            manifest = self._build_context(state)
            state.phase = RunPhase.INSPECTING
            self.store.save(state)
            facts = self._build_fact_bundle(state, manifest)
            planning_context = PlanningContextBuilder(
                self.config.repo_root, self.config.limits.max_planning_context_tokens
            ).build(
                task=task,
                spec_path=resolved_spec,
                allowed_paths=allowed_paths,
                facts=facts,
            )
            state.phase = RunPhase.ANALYZING
            self.store.save(state)
            intake = self._invoke(
                state,
                "supervisor",
                self.supervisor_provider,
                supervisor_intake_prompt(task, facts, allowed_paths),
                INTAKE_SCHEMA,
                stage="intake",
                reason="workflow ownership and semantic risk classification",
            )
            state.phase = RunPhase.PLANNING
            self.store.save(state)
            plan_reply = self._invoke(
                state,
                "claude",
                self.planner_provider,
                planner_prompt(
                    str(intake.payload["planner_assignment"]), planning_context, allowed_paths
                ),
                PLAN_SCHEMA,
                stage="planning",
                reason="reason about only the unresolved choices after factual inspection",
                max_output_tokens=self.config.limits.max_planning_output_tokens,
            )
            state.plan = self._without_settled_decisions(plan_reply.payload, facts)
            plan_approval = self._invoke(
                state,
                "supervisor",
                self.supervisor_provider,
                plan_approval_prompt(task, state.plan, planning_context, allowed_paths),
                PLAN_APPROVAL_SCHEMA,
                stage="plan_approval",
                reason="independent workflow approval and final pre-human risk check",
                max_output_tokens=self.config.limits.max_approval_output_tokens,
            )
            requested_risk = RiskLevel.maximum(
                RiskLevel(str(intake.payload["risk"])),
                RiskLevel(str(plan_approval.payload["risk"])),
            )
            flags = (
                tuple(str(item) for item in intake.payload.get("flags", []))
                + tuple(str(item) for item in plan_reply.payload.get("flags", []))
                + tuple(str(item) for item in plan_approval.payload.get("flags", []))
            )
            file_paths = tuple(str(item) for item in plan_reply.payload.get("files", []))
            assessed = self.classifier.assess(
                changed_paths=file_paths,
                diff_text="",
                allowed_paths=allowed_paths,
                supervisor_flags=flags,
            )
            state.risk = RiskLevel.maximum(requested_risk, assessed.level)
            state.risk_reasons = list(
                dict.fromkeys(
                    [*map(str, intake.payload.get("risk_reasons", [])), *assessed.reasons]
                    + list(map(str, plan_approval.payload.get("risk_reasons", [])))
                )
            )
            planning_hard_stops = list(assessed.hard_stops)
            protected_decisions = protected_plan_decisions(state.plan)
            planning_hard_stops.extend(
                f"unresolved {decision['classification']} decision: {decision['question']}"
                for decision in protected_decisions
            )
            approval_class = DecisionClass(str(plan_approval.payload["decision_classification"]))
            approval_requires_human = (
                not bool(plan_approval.payload["approved"]) and approval_class.requires_human
            )
            if approval_requires_human:
                planning_hard_stops.append("plan approval identified an unresolved human decision")
            state.hard_stops = list(dict.fromkeys(planning_hard_stops))
            state.phase = RunPhase.AWAITING_APPROVAL
            state.pending_question = (
                str(plan_approval.payload["human_question"])
                if approval_requires_human
                else self._approval_summary(state)
            )
            self.store.write_artifact(
                state.run_id, "plan.json", json.dumps(state.plan, indent=2, sort_keys=True) + "\n"
            )
            self.store.save(state)
            self.store.append_event(
                state.run_id,
                "approval_required",
                {"risk": state.risk.value, "question": state.pending_question},
            )
            return state
        except BudgetError as error:
            return self._stop(state, RunPhase.BUDGET_EXHAUSTED, str(error))
        except Exception as error:
            return self._stop(state, RunPhase.FAILED, str(error))

    def approve(
        self,
        run_id: str,
        *,
        approved_by: str,
        note: str,
        additional_allowed_paths: tuple[str, ...] = (),
    ) -> RunState:
        state = self.store.load(run_id)
        if state.phase not in {RunPhase.AWAITING_APPROVAL, RunPhase.ESCALATED}:
            raise ValueError(f"run is not awaiting approval: {state.phase.value}")
        first_approval = not state.approved
        state.approved = True
        state.approval_note = note
        state.pending_question = None
        state.failure = None
        state.finished_at = None
        state.allowed_paths = list(dict.fromkeys([*state.allowed_paths, *additional_allowed_paths]))
        if first_approval:
            self._cache_plan_decisions(state, approved_by)
        self.store.append_event(
            run_id,
            "human_approval",
            {
                "approved_by": approved_by,
                "note": note,
                "risk": state.risk.value,
                "added_allowed_paths": list(additional_allowed_paths),
            },
        )
        self.store.save(state)
        return self._implement(state)

    def status(self, run_id: str) -> RunState:
        return self.store.load(run_id)

    def _implement(self, state: RunState) -> RunState:
        manifest = self._load_manifest(state)
        original_risk = RiskAssessment(
            level=state.risk,
            reasons=tuple(state.risk_reasons),
            hard_stops=tuple(state.hard_stops),
        )
        architecture_work = any(
            item in {"architecture_change", "scheduler_strategy_change"}
            for item in (state.plan or {}).get("flags", [])
        )
        route = self.router.route(original_risk, architecture_work=architecture_work)
        if original_risk.level is RiskLevel.CRITICAL and not state.approved:
            return self._escalate(
                state, "critical work requires human approval after Opus analysis"
            )

        feedback = ""
        review_clean = False
        try:
            while state.iteration < self.config.limits.max_iterations:
                state.iteration += 1
                state.phase = RunPhase.IMPLEMENTING
                self.store.save(state)
                builder = self._builder_provider(
                    route.implementation_provider, route.implementation_model
                )
                reply = self._invoke(
                    state,
                    "builder",
                    builder,
                    builder_prompt(
                        state.plan or {},
                        manifest,
                        tuple(state.allowed_paths),
                        prior_feedback=feedback,
                    ),
                    PATCH_SCHEMA,
                    stage="implementation",
                    reason=f"approved {state.risk.value}-risk implementation route",
                )
                if reply.confidence.needs_human:
                    return self._escalate(state, reply.confidence.reason)
                patch = str(reply.payload["patch"])
                self.store.write_artifact(state.run_id, f"iteration-{state.iteration}.patch", patch)

                try:
                    patch_paths = self.workspace.validate_patch(patch, tuple(state.allowed_paths))
                except WorkspaceError as error:
                    return self._escalate(state, str(error))

                pre_apply_risk = self.classifier.assess(
                    changed_paths=patch_paths,
                    diff_text=patch,
                    allowed_paths=tuple(state.allowed_paths),
                    public_api_changed=self._patch_may_change_public_api(patch),
                    supervisor_flags=tuple(
                        str(item) for item in (state.plan or {}).get("flags", [])
                    ),
                )
                if self._new_human_gate(original_risk, pre_apply_risk):
                    state.risk = pre_apply_risk.level
                    state.risk_reasons = list(pre_apply_risk.reasons)
                    state.hard_stops = list(pre_apply_risk.hard_stops)
                    return self._escalate(
                        state,
                        "implementation patch introduced a new protected decision before apply: "
                        + "; ".join((*pre_apply_risk.hard_stops, *pre_apply_risk.semantic_signals)),
                    )

                self.workspace.apply_patch(patch, tuple(state.allowed_paths))
                state.changed_paths = list(self.workspace.changed_paths(state.baseline_commit))
                diff_text = self.workspace.diff(state.baseline_commit)
                post_risk = self.classifier.assess(
                    changed_paths=tuple(state.changed_paths),
                    diff_text=diff_text,
                    allowed_paths=tuple(state.allowed_paths),
                    public_api_changed=self.workspace.public_api_changed(
                        state.baseline_commit, tuple(state.changed_paths)
                    ),
                    supervisor_flags=tuple(
                        str(item) for item in (state.plan or {}).get("flags", [])
                    ),
                )
                state.risk = RiskLevel.maximum(state.risk, post_risk.level)
                state.risk_reasons = list(dict.fromkeys([*state.risk_reasons, *post_risk.reasons]))
                state.hard_stops = list(dict.fromkeys([*state.hard_stops, *post_risk.hard_stops]))
                if self._new_human_gate(original_risk, post_risk):
                    return self._escalate(
                        state,
                        "applied diff revealed a new protected decision; "
                        "inspect the preserved working tree",
                    )

                state.phase = RunPhase.VALIDATING
                gates = self._run_gates(state)
                if any(not gate.passed for gate in gates):
                    self.calibrator.record(
                        model=route.implementation_model,
                        task_class=state.risk.value,
                        predicted=reply.confidence.confidence,
                        successful=False,
                    )
                    feedback = self._gate_feedback(gates, diff_text)
                    if state.iteration >= self.config.limits.max_iterations:
                        return self._escalate(
                            state, "deterministic gates still fail at iteration limit"
                        )
                    continue

                calibrated = self.calibrator.composite(
                    model=route.implementation_model,
                    task_class=state.risk.value,
                    report=reply.confidence,
                    risk=state.risk,
                    gates=gates,
                    context_complete=not manifest.excluded_files,
                    plan_match=bool(reply.payload["plan_match"]),
                )
                action = self.continuation.decide(
                    risk=RiskAssessment(
                        level=state.risk,
                        reasons=tuple(state.risk_reasons),
                        hard_stops=(),
                    ),
                    confidence=calibrated,
                    gates=gates,
                    mandatory_review=route.mandatory_review,
                )
                if action is NextAction.HUMAN:
                    return self._escalate(
                        state,
                        f"calibrated confidence {calibrated.confidence:.2f}: {calibrated.reason}",
                    )
                if action is NextAction.REVIEW:
                    review_clean, feedback = self._review(
                        state, route.review_model or self.config.models.reviewer_default, gates
                    )
                    if not review_clean:
                        self.calibrator.record(
                            model=route.implementation_model,
                            task_class=state.risk.value,
                            predicted=calibrated.confidence,
                            successful=False,
                        )
                        if state.iteration >= self.config.limits.max_iterations:
                            return self._escalate(
                                state, "review findings remain at iteration limit"
                            )
                        feedback += "\nCURRENT DIFF:\n" + diff_text
                        continue
                else:
                    review_clean = True
                return self._verify_and_finish(state, gates, review_clean, route.mandatory_review)
            return self._escalate(state, "iteration budget exhausted")
        except BudgetError as error:
            return self._stop(state, RunPhase.BUDGET_EXHAUSTED, str(error))
        except Exception as error:
            return self._stop(state, RunPhase.FAILED, str(error))

    def _review(
        self, state: RunState, model: str, gates: tuple[GateResult, ...]
    ) -> tuple[bool, str]:
        state.phase = RunPhase.REVIEWING
        self.store.save(state)
        risk = RiskAssessment(
            level=state.risk,
            reasons=tuple(state.risk_reasons),
            hard_stops=(),
        )
        gate_output = "\n\n".join(f"{gate.name}: PASS" for gate in gates)
        facts = self._load_fact_bundle(state)
        review = self._invoke(
            state,
            "claude",
            ClaudeProvider(model),
            reviewer_prompt(
                state.plan or {},
                self.workspace.diff(state.baseline_commit),
                risk,
                gate_output,
                facts,
            ),
            REVIEW_SCHEMA,
            stage="review",
            reason=f"{state.risk.value}-risk policy or calibrated confidence requires review",
        )
        self.store.write_artifact(
            state.run_id,
            f"review-{state.iteration}.json",
            json.dumps(review.payload, indent=2, sort_keys=True) + "\n",
        )
        return bool(review.payload["clean"]), str(review.payload["fix_instructions"])

    def _verify_and_finish(
        self,
        state: RunState,
        gates: tuple[GateResult, ...],
        review_clean: bool,
        review_required: bool,
    ) -> RunState:
        state.phase = RunPhase.VERIFYING
        self.store.save(state)
        risk = RiskAssessment(
            level=state.risk,
            reasons=tuple(state.risk_reasons),
            hard_stops=(),
        )
        verification = self._invoke(
            state,
            "supervisor",
            self.supervisor_provider,
            verification_prompt(
                state.plan or {},
                self.workspace.diff(state.baseline_commit),
                risk,
                gates_passed=bool(gates) and all(item.passed for item in gates),
                review_clean=review_clean,
            ),
            VERIFY_SCHEMA,
            stage="verification",
            reason="final workflow gate before a local commit",
        )
        flags = tuple(str(item) for item in verification.payload.get("flags", []))
        if flags or not bool(verification.payload["approved"]):
            return self._escalate(
                state,
                str(verification.payload["explanation"]) or "supervisor rejected final diff",
            )
        if not all(item.passed for item in gates):
            return self._escalate(state, "deterministic gates did not all pass")
        if review_required and not review_clean:
            return self._escalate(state, "mandatory review did not pass")

        self.calibrator.record(
            model=self.router.route(risk).implementation_model,
            task_class=state.risk.value,
            predicted=verification.confidence.confidence,
            successful=True,
        )
        if self.config.auto_commit:
            state.phase = RunPhase.COMMITTING
            self.store.save(state)
            self.progress(state, "committing", "local", "git")
            state.commit = self.workspace.commit(
                tuple(state.changed_paths), self._commit_message(state.task)
            )
        state.phase = RunPhase.COMPLETE
        state.finished_at = utc_now()
        self.store.save(state)
        self.store.append_event(
            state.run_id,
            "run_complete",
            {"commit": state.commit, "usage_usd": state.usage.total_usd},
        )
        return state

    def _build_context(self, state: RunState) -> ContextManifest:
        self.progress(state, "inspection", "local", "deterministic-ast-facts")
        builder = ContextBuilder(self.config.repo_root, self.config.limits.max_context_lines)
        manifest = builder.build(
            self.config.repo_root / state.spec_path, tuple(state.allowed_paths)
        )
        self.store.write_artifact(
            state.run_id,
            "context-manifest.json",
            json.dumps(
                {
                    "included_files": manifest.included_files,
                    "excluded_files": manifest.excluded_files,
                    "writable_paths": manifest.writable_paths,
                    "read_only_files": manifest.read_only_files,
                    "line_count": manifest.line_count,
                    "approximate_tokens": manifest.approximate_tokens,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        self.store.write_artifact(state.run_id, "context.txt", manifest.content)
        state.phase = RunPhase.CONTEXT_READY
        self.store.save(state)
        return manifest

    def _build_fact_bundle(self, state: RunState, manifest: ContextManifest) -> FactBundle:
        facts = FactBundleBuilder(
            self.config.repo_root, self.config.limits.max_inspection_tokens
        ).build(manifest)
        if facts.approximate_tokens > self.config.limits.max_inspection_tokens:
            raise BudgetError("inspection token budget exhausted")
        self.store.write_artifact(
            state.run_id,
            "facts.json",
            json.dumps(
                {
                    "cache_key": facts.cache_key,
                    "source_hashes": facts.source_hashes,
                    "facts": facts.facts,
                    "approximate_tokens": facts.approximate_tokens,
                },
                indent=2,
                sort_keys=True,
            )
            + "\n",
        )
        metric = {
            "stage": "inspection",
            "provider": "local",
            "model": "deterministic-ast-facts",
            "input_tokens": 0,
            "output_tokens": facts.approximate_tokens,
            "usage_usd": 0.0,
            "cache_hit": facts.cache_hit,
            "reason": "collect signatures, types, decisions, tests, imports, and callers",
        }
        state.stage_metrics.append(metric)
        self.store.append_event(state.run_id, "stage_usage", metric)
        self.store.save(state)
        return facts

    def _load_manifest(self, state: RunState) -> ContextManifest:
        run_dir = self.store.run_dir(state.run_id)
        raw = json.loads((run_dir / "context-manifest.json").read_text(encoding="utf-8"))
        writable_paths = tuple(raw.get("writable_paths", state.allowed_paths))
        return ContextManifest(
            included_files=tuple(raw["included_files"]),
            excluded_files=tuple(raw["excluded_files"]),
            writable_paths=writable_paths,
            read_only_files=tuple(
                raw.get(
                    "read_only_files",
                    [
                        path
                        for path in raw["included_files"]
                        if not any(fnmatch.fnmatch(path, pattern) for pattern in writable_paths)
                    ],
                )
            ),
            line_count=int(raw["line_count"]),
            approximate_tokens=int(raw["approximate_tokens"]),
            content=(run_dir / "context.txt").read_text(encoding="utf-8"),
        )

    def _load_fact_bundle(self, state: RunState) -> FactBundle:
        raw = json.loads(
            (self.store.run_dir(state.run_id) / "facts.json").read_text(encoding="utf-8")
        )
        return FactBundle(
            cache_key=str(raw["cache_key"]),
            cache_hit=True,
            source_hashes={str(key): str(value) for key, value in raw["source_hashes"].items()},
            facts=dict(raw["facts"]),
            approximate_tokens=int(raw["approximate_tokens"]),
        )

    def _invoke(
        self,
        state: RunState,
        role: str,
        provider: Provider,
        prompt: str,
        response_schema: dict[str, Any],
        *,
        stage: str,
        reason: str,
        max_output_tokens: int | None = None,
    ) -> ModelReply:
        last_error: ProviderError | None = None
        provider_name, model = self._provider_identity(provider)
        call_prompt = prompt
        for attempt in range(1, 3):
            self.budget.before_call(state, role)
            self.progress(state, stage, provider_name, model)
            self.store.append_event(
                state.run_id,
                "model_invoked",
                {
                    "stage": stage,
                    "role": role,
                    "provider": provider_name,
                    "model": model,
                    "attempt": attempt,
                    "reason": reason,
                },
            )
            try:
                reply = provider.invoke(call_prompt, response_schema)
            except ProviderError as error:
                self.budget.record_failure(state, role)
                self.store.save(state)
                self.store.append_event(
                    state.run_id,
                    "provider_failure",
                    {"role": role, "attempt": attempt, "error": str(error)},
                )
                last_error = error
                continue
            self.budget.record(state, role, reply)
            metric = {
                "stage": stage,
                "provider": provider_name,
                "model": model,
                "input_tokens": reply.input_tokens,
                "output_tokens": reply.output_tokens,
                "usage_usd": reply.usage_usd,
                "cache_hit": False,
                "reason": reason,
            }
            state.stage_metrics.append(metric)
            self.store.append_event(state.run_id, "stage_usage", metric)
            self.store.save(state)
            measured_output = reply.output_tokens
            if measured_output is None:
                measured_output = max(1, len(json.dumps(reply.payload)) // 4)
            if max_output_tokens is not None and measured_output > max_output_tokens:
                if attempt == 1:
                    call_prompt = (
                        prompt + "\n\nCOMPRESSION RETRY: Your prior response exceeded the "
                        f"{max_output_tokens}-token {stage} budget. Return the same required JSON "
                        "with only essential decisions, steps, and evidence."
                    )
                    continue
                raise BudgetError(
                    f"{stage} output exceeded {max_output_tokens} tokens after compression retry"
                )
            return reply
        raise last_error or ProviderError(f"{role} provider failed without an error")

    def _run_gates(self, state: RunState) -> tuple[GateResult, ...]:
        results: list[GateResult] = []
        for gate in self.config.gates:
            self.progress(state, f"gate:{gate.name}", "local", "deterministic-command")
            result = self.workspace.run_gate(gate)
            results.append(result)
            state.gate_results.append(asdict(result))
            self.store.append_event(
                state.run_id,
                "gate_finished",
                {"name": result.name, "passed": result.passed},
            )
            self.store.save(state)
        return tuple(results)

    def _builder_provider(self, provider: str, model: str) -> Provider:
        if provider == "openrouter":
            return OpenRouterBuilder(model)
        return ClaudeProvider(model)

    @staticmethod
    def _provider_identity(provider: Provider) -> tuple[str, str]:
        if isinstance(provider, OpenRouterBuilder):
            return "openrouter", provider.model
        if isinstance(provider, OpenAISupervisor):
            return "openai", provider.model
        if isinstance(provider, ClaudeProvider):
            return "claude", provider.model
        return provider.__class__.__name__, str(getattr(provider, "model", "test-double"))

    @staticmethod
    def _without_settled_decisions(plan: dict[str, Any], facts: FactBundle) -> dict[str, Any]:
        settled = {
            re.sub(r"\s+", " ", str(item.get("decision", ""))).strip().casefold()
            for item in facts.facts.get("settled_decisions", [])
            if isinstance(item, dict)
        }
        filtered = dict(plan)
        filtered["decisions"] = [
            decision
            for decision in plan.get("decisions", [])
            if not isinstance(decision, dict)
            or re.sub(r"\s+", " ", str(decision.get("resolution", ""))).strip().casefold()
            not in settled
        ]
        return filtered

    def _cache_plan_decisions(self, state: RunState, approved_by: str) -> None:
        source_paths = tuple(self.config.repo_root / path for path in REQUIRED_DOCS) + (
            self.config.repo_root / state.spec_path,
        )
        for index, decision in enumerate((state.plan or {}).get("decisions", []), start=1):
            if not isinstance(decision, dict):
                continue
            self.decisions.append(
                decision_id=f"{state.run_id}-{index}",
                decision=str(decision["resolution"]),
                why=f"Approved as part of supervisor run {state.run_id}",
                scope="run",
                approved_by=approved_by,
                source_spec=state.spec_path,
                source_paths=source_paths,
                affected_paths=tuple(state.allowed_paths),
            )

    def _approval_summary(self, state: RunState) -> str:
        return (
            f"Approve run {state.run_id}? Risk={state.risk.value}. "
            f"Allowed paths={', '.join(state.allowed_paths)}. "
            f"Hard stops={'; '.join(state.hard_stops) or 'none'}."
        )

    def _escalate(self, state: RunState, reason: str) -> RunState:
        state.pending_question = reason
        return self._stop(state, RunPhase.ESCALATED, reason)

    def _stop(self, state: RunState, phase: RunPhase, reason: str) -> RunState:
        state.phase = phase
        state.failure = reason
        state.finished_at = utc_now()
        self.store.save(state)
        self.store.append_event(
            state.run_id, "run_stopped", {"phase": phase.value, "reason": reason}
        )
        return state

    @staticmethod
    def _new_human_gate(original: RiskAssessment, current: RiskAssessment) -> bool:
        if current.hard_stops and not set(current.hard_stops).issubset(original.hard_stops):
            return True
        if current.level is RiskLevel.CRITICAL and original.level is not RiskLevel.CRITICAL:
            return True
        return current.level is RiskLevel.HIGH and original.level.rank < RiskLevel.HIGH.rank

    @staticmethod
    def _patch_may_change_public_api(patch: str) -> bool:
        runtime = SemanticRiskClassifier._runtime_diff(patch)
        return bool(
            re.search(r"^(?:async\s+)?def\s+[A-Za-z][A-Za-z0-9_]*\s*\(", runtime, re.MULTILINE)
            or re.search(r"^class\s+[A-Za-z][A-Za-z0-9_]*\b", runtime, re.MULTILINE)
            or re.search(r"^__all__\s*=", runtime, re.MULTILINE)
        )

    @staticmethod
    def _gate_feedback(gates: tuple[GateResult, ...], diff_text: str) -> str:
        failures = "\n\n".join(
            f"{gate.name} (exit {gate.return_code}):\n{gate.output}"
            for gate in gates
            if not gate.passed
        )
        return f"Fix only these deterministic failures:\n{failures}\n\nCURRENT DIFF:\n{diff_text}"

    @staticmethod
    def _commit_message(task: str) -> str:
        summary = re.sub(r"\s+", " ", task).strip().rstrip(".")
        summary = summary[:65].rstrip()
        return f"feat: {summary.lower()}"
