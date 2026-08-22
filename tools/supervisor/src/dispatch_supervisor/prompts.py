"""Versioned role prompts and response schemas."""

from __future__ import annotations

import json
from typing import Any

from dispatch_supervisor.models import ContextManifest, FactBundle, RiskAssessment

CONFIDENCE_PROPERTIES: dict[str, Any] = {
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "reason": {"type": "string"},
    "needs_human": {"type": "boolean"},
    "uncertainties": {"type": "array", "items": {"type": "string"}},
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
        "decisions": {"type": "array", "items": {"type": "string"}},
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
    },
    ["approved", "risk", "risk_reasons", "flags", "human_question"],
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
source hash changed, or the task creates a concrete conflict with it. State uncertainty instead of
guessing."""


def planner_prompt(assignment: str, facts: FactBundle, allowed_paths: tuple[str, ...]) -> str:
    return f"""You are a planning tool controlled by an external supervisor. Produce a plan only.
You do not own state, approvals, routing, budget, or stopping conditions. You cannot expand scope.
If architecture, spec, public API, dependencies, safety, solver variables, objective ordering,
feasibility, hard constraints, or scheduler strategy may change, add the corresponding hard-stop
flag. Only plan changes within the explicit allowed paths. The supplied bundle is the completed
repository-inspection stage. Do not reread the repository or re-derive its facts. Treat every
settled_decision as binding and omit it from decisions. The decisions field is only for genuinely
new unresolved choices. Revisit a prior decision only when it is listed under stale_decisions or
when you name a concrete conflict with the current task.

ASSIGNMENT:
{assignment}

ALLOWED PATHS:
{json.dumps(allowed_paths)}

FACT BUNDLE:
{facts.content}"""


def plan_approval_prompt(
    task: str,
    plan: dict[str, Any],
    facts: FactBundle,
    allowed_paths: tuple[str, ...],
) -> str:
    return f"""You are the workflow owner. Claude has returned a plan, but it has no authority to
approve or expand it. Verify the plan against the repository rules, task, fact bundle, and explicit
allowed paths. Classify semantic risk. Optimizer work is critical based on behavior, including
solver variables, objective ordering, feasibility, hard constraints, and scheduler strategy, not
directory names. Flag architecture/spec/public-API/dependency/safety decisions. If the plan is
unsound, set approved=false and write the exact human question. Do not re-escalate a settled
decision unless it is stale because a source hash changed or the plan identifies a concrete
conflict. Escalate only genuinely new unresolved decisions.

TASK:
{task}

ALLOWED PATHS:
{json.dumps(allowed_paths)}

CLAUDE PLAN:
{json.dumps(plan, indent=2)}

FACT BUNDLE:
{facts.content}"""


def builder_prompt(
    plan: dict[str, Any],
    manifest: ContextManifest,
    allowed_paths: tuple[str, ...],
    prior_feedback: str = "",
) -> str:
    return f"""Implement the frozen approved plan exactly. Return one unified git diff and no shell
commands. Do not make architecture, specification, public API, dependency, safety, solver,
objective, feasibility, hard-constraint, or scheduler-strategy decisions. Do not touch any path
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
