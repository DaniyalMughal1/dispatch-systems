"""Versioned role prompts and response schemas."""

from __future__ import annotations

import json
from typing import Any

from dispatch_supervisor.models import ContextManifest, FactBundle, PlanningContext, RiskAssessment

CONFIDENCE_PROPERTIES: dict[str, Any] = {
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "reason": {"type": "string"},
    "needs_human": {"type": "boolean"},
    "uncertainties": {"type": "array", "items": {"type": "string"}},
}

DECISION_CLASSES = ["architecture", "public_api", "scope", "implementation"]
DECISION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "question": {"type": "string"},
        "classification": {"type": "string", "enum": DECISION_CLASSES},
        "resolution": {"type": "string"},
    },
    "required": ["question", "classification", "resolution"],
    "additionalProperties": False,
}


def schema(name: str, properties: dict[str, Any], required: list[str]) -> dict[str, Any]:
    return {
        "name": name,
        "schema": {
            "type": "object",
            "properties": {**properties, **CONFIDENCE_PROPERTIES},
            "required": [*required, *CONFIDENCE_PROPERTIES],
            "additionalProperties": False,
        },
    }


INTAKE_SCHEMA = schema(
    "supervisor_intake",
    {
        "task_class": {"type": "string"},
        "architecture_work": {"type": "boolean"},
        "risk": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
        "risk_reasons": {"type": "array", "items": {"type": "string"}},
        "flags": {"type": "array", "items": {"type": "string"}},
        "planner_assignment": {"type": "string"},
    },
    ["task_class", "architecture_work", "risk", "risk_reasons", "flags", "planner_assignment"],
)

PLAN_SCHEMA = schema(
    "implementation_plan",
    {
        "summary": {"type": "string"},
        "steps": {"type": "array", "items": {"type": "string"}},
        "files": {"type": "array", "items": {"type": "string"}},
        "tests": {"type": "array", "items": {"type": "string"}},
        "decisions": {"type": "array", "items": DECISION_SCHEMA},
        "flags": {"type": "array", "items": {"type": "string"}},
    },
    ["summary", "steps", "files", "tests", "decisions", "flags"],
)

PLAN_APPROVAL_SCHEMA = schema(
    "supervisor_plan_approval",
    {
        "approved": {"type": "boolean"},
        "risk": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
        "risk_reasons": {"type": "array", "items": {"type": "string"}},
        "flags": {"type": "array", "items": {"type": "string"}},
        "human_question": {"type": "string"},
        "decision_classification": {"type": "string", "enum": DECISION_CLASSES},
    },
    [
        "approved",
        "risk",
        "risk_reasons",
        "flags",
        "human_question",
        "decision_classification",
    ],
)

PATCH_SCHEMA = schema(
    "implementation_patch",
    {
        "summary": {"type": "string"},
        "patch": {"type": "string"},
        "plan_match": {"type": "boolean"},
    },
    ["summary", "patch", "plan_match"],
)

REVIEW_SCHEMA = schema(
    "diff_review",
    {
        "clean": {"type": "boolean"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "fix_instructions": {"type": "string"},
    },
    ["clean", "findings", "fix_instructions"],
)

VERIFY_SCHEMA = schema(
    "supervisor_verification",
    {
        "approved": {"type": "boolean"},
        "plan_match": {"type": "boolean"},
        "flags": {"type": "array", "items": {"type": "string"}},
        "explanation": {"type": "string"},
    },
    ["approved", "plan_match", "flags", "explanation"],
)


def supervisor_intake_prompt(task: str, facts: FactBundle, allowed_paths: tuple[str, ...]) -> str:
    return f"""You are the architectural brain and workflow owner for Dispatch Systems.
You own state transitions, risk classification, stopping conditions, budgets, and routing.
Claude is a bounded planning/review tool. The implementation model cannot make architecture
decisions.

Hard-stop flags are exactly: architecture_change, spec_change, public_api_change,
new_dependency, safety_decision, scheduler_strategy_change. Optimizer work is critical when
behavior changes, including solver variables, objective ordering, feasibility behavior, hard
constraints, or scheduler strategy. Do not classify by directory name alone.

TASK:
{task}

EXPLICIT ALLOWED PATHS:
{json.dumps(allowed_paths)}

FACT BUNDLE ({facts.approximate_tokens} approximate tokens; cache key {facts.cache_key}):
{facts.content}

Classify the work and produce a concise assignment for the Claude planner. Never approve work
outside the allowed paths. Treat settled_decisions as binding constraints. A settled decision is
not unresolved and must not be escalated again unless the bundle identifies it as stale because a
source hash changed, or the task creates a concrete conflict with it. Classify every unresolved
choice as Architecture, Public API, Scope, or Implementation. Implementation choices are delegated
to the planner and must not set needs_human. State uncertainty instead of guessing."""


def planner_prompt(
    assignment: str, context: PlanningContext, allowed_paths: tuple[str, ...]
) -> str:
    return f"""You are a planning tool controlled by an external supervisor. Produce a plan only.
You do not own state, approvals, routing, budget, or stopping conditions. You cannot expand scope.
Classify every genuinely unresolved choice as Architecture, Public API, Scope, or Implementation.
Only Architecture, Public API, and Scope decisions require a human. Normal engineering choices,
including internal data structures, helper names, integer time representation, and constraint
encoding that preserve settled behavior, are Implementation decisions: choose a sound resolution
and proceed without setting needs_human. If approved architecture, objective ordering, public
contracts, hard-constraint semantics, dependencies, safety boundaries, or build scope may change,
add the corresponding hard-stop flag. Only plan changes within the explicit allowed paths. The
supplied bundle is the completed repository-inspection stage. Do not reread the repository or
re-derive its facts. Treat every settled_decision as binding and omit it from decisions. The
decisions field is only for genuinely new unresolved choices. For each decision return its
question, classification, and resolution. Revisit a prior decision only when it is listed under
stale_decisions or when you name a concrete conflict with the current task.

ASSIGNMENT:
{assignment}

ALLOWED PATHS:
{json.dumps(allowed_paths)}

PLANNING CONTEXT ({context.approximate_tokens} approximate tokens):
{context.content}"""


def plan_approval_prompt(
    task: str,
    plan: dict[str, Any],
    context: PlanningContext,
    allowed_paths: tuple[str, ...],
) -> str:
    return f"""You are the workflow owner. Claude has returned a plan, but it has no authority to
approve or expand it. Verify the plan against the repository rules, task, fact bundle, and explicit
allowed paths. Classify semantic risk. Optimizer work is critical based on behavior, including
solver variables, objective ordering, feasibility, hard constraints, and scheduler strategy, not
directory names. Flag architecture/spec/public-API/dependency/safety decisions. If the plan is
unsound, classify the blocking decision and write the exact human question. Set approved=false
only for Architecture, Public API, or Scope decisions. An Implementation decision is delegated:
approve a sound resolution and do not set needs_human. Do not re-escalate a settled
decision unless it is stale because a source hash changed or the plan identifies a concrete
conflict. Escalate only genuinely new unresolved Architecture, Public API, or Scope decisions.

TASK:
{task}

ALLOWED PATHS:
{json.dumps(allowed_paths)}

CLAUDE PLAN:
{json.dumps(plan, indent=2)}

PLANNING CONTEXT ({context.approximate_tokens} approximate tokens):
{context.content}"""


def builder_prompt(
    plan: dict[str, Any],
    manifest: ContextManifest,
    allowed_paths: tuple[str, ...],
    prior_feedback: str = "",
) -> str:
    return f"""Implement the frozen approved plan exactly. Return one unified git diff and no shell
commands. Normal Implementation decisions are delegated to you when they preserve the plan and
settled project decisions. Do not change architecture, specification, public API, dependency,
safety, objective, feasibility semantics, hard-constraint semantics, scope, or scheduler strategy.
Do not touch any path
outside the explicit allowed list. If the plan cannot be implemented safely, set needs_human=true
and return an empty patch.

APPROVED PLAN:
{json.dumps(plan, indent=2)}

ALLOWED PATHS:
{json.dumps(allowed_paths)}

PRIOR VALIDATION OR REVIEW FEEDBACK:
{prior_feedback or "None"}

CONTEXT:
{manifest.content}"""


def reviewer_prompt(
    plan: dict[str, Any],
    diff_text: str,
    risk: RiskAssessment,
    gate_output: str,
    facts: FactBundle,
) -> str:
    return f"""Review only the supplied diff against the frozen plan. Do not modify files. Find
correctness bugs, scope drift, missing error paths, weak tests, public API changes, and optimizer
semantic changes. For critical work, verify the implementation matches the human-approved Opus
analysis. A passing test suite is evidence, not proof.

Use the supplied fact bundle from the inspection stage. Do not reread the repository. Settled
decisions remain binding unless the bundle marks them stale or the diff creates a concrete
conflict.

APPROVED PLAN:
{json.dumps(plan, indent=2)}

DETERMINISTIC RISK:
{risk.level.value}: {json.dumps(risk.reasons)}

GATE OUTPUT:
{gate_output}

FACT BUNDLE:
{facts.content}

DIFF:
{diff_text}"""


def verification_prompt(
    plan: dict[str, Any],
    diff_text: str,
    risk: RiskAssessment,
    gates_passed: bool,
    review_clean: bool,
) -> str:
    return f"""You own the final workflow decision. Verify that this diff matches the approved plan,
stays inside scope, and introduces no unapproved architecture, spec, public API, dependency,
safety, solver-variable, objective-ordering, feasibility, hard-constraint, or scheduler-strategy
change. Deterministic gates must all pass. Critical work must have completed Opus analysis, human
approval, implementation, and mandatory Opus review. Do not approve based on confidence alone.

PLAN:
{json.dumps(plan, indent=2)}

RISK:
{risk.level.value}: {json.dumps(risk.reasons)}

ALL GATES PASSED: {gates_passed}
REQUIRED REVIEW CLEAN: {review_clean}

DIFF:
{diff_text}"""
