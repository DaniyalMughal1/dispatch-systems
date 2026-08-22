"""Non-interactive command-line interface for starting and resuming runs."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from dispatch_supervisor.config import load_config
from dispatch_supervisor.engine import SupervisorEngine
from dispatch_supervisor.epic import EpicEngine, EpicLimits, EpicPhase, EpicState
from dispatch_supervisor.models import (
    RiskAssessment,
    RiskLevel,
    RunPhase,
    RunState,
    SupervisorConfig,
)
from dispatch_supervisor.policy import ModelRouter
from dispatch_supervisor.providers import (
    OPENAI_ENDPOINT,
    OPENROUTER_ENDPOINT,
    ClaudeProvider,
    ProviderError,
)

CLAUDE_SMOKE_SCHEMA: dict[str, object] = {
    "name": "claude_doctor",
    "schema": {
        "type": "object",
        "properties": {
            "ok": {"type": "boolean"},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "reason": {"type": "string"},
            "needs_human": {"type": "boolean"},
            "uncertainties": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["ok", "confidence", "reason", "needs_human", "uncertainties"],
        "additionalProperties": False,
    },
}


def repo_root() -> Path:
    result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError("dispatch-supervisor must run inside a git repository")
    return Path(result.stdout.strip()).resolve()


def parser() -> argparse.ArgumentParser:
    root_parser = argparse.ArgumentParser(
        prog="dispatch-supervisor",
        description="Run the local multi-model Dispatch Systems development supervisor.",
    )
    root_parser.add_argument(
        "--config",
        type=Path,
        help="Configuration TOML (default: tools/supervisor/supervisor.toml)",
    )
    subcommands = root_parser.add_subparsers(dest="command", required=True)

    run = subcommands.add_parser("run", help="Plan a task and stop at the approval gate")
    run.add_argument("--task", required=True)
    run.add_argument("--spec", required=True, type=Path)
    run.add_argument(
        "--allow",
        action="append",
        required=True,
        help="Explicit allowed path or glob; repeat for multiple scopes",
    )

    start = subcommands.add_parser("start", help="Continuously execute an explicit roadmap")
    start.add_argument("--roadmap", required=True, type=Path)
    start.add_argument("--max-tasks", type=int, default=50)
    start.add_argument("--max-minutes", type=int, default=240)
    start.add_argument("--max-spend-usd", type=float, default=25.0)
    start.add_argument("--max-failures-per-task", type=int, default=3)

    resume = subcommands.add_parser("resume", help="Resume a persisted epic run")
    resume.add_argument("epic_id")

    approve = subcommands.add_parser("approve", help="Approve a planned run and continue it")
    approve.add_argument("run_id")
    approve.add_argument("--by", default=os.environ.get("USER", "human"))
    approve.add_argument("--note", required=True)
    approve.add_argument(
        "--allow",
        action="append",
        default=[],
        help="Explicitly approve an additional path after a scope escalation; repeat as needed",
    )

    status = subcommands.add_parser("status", help="Print machine-readable run or epic state")
    status.add_argument("run_id", nargs="?")
    status.add_argument("--epic", dest="epic_id")

    subcommands.add_parser("doctor", help="Check executables, API keys, and Claude connectivity")
    subcommands.add_parser("routes", help="Print resolved provider/model routing without API calls")
    return root_parser


def main(arguments: list[str] | None = None) -> int:
    args = parser().parse_args(arguments)
    try:
        root = repo_root()
        config_path = args.config or root / "tools" / "supervisor" / "supervisor.toml"
        config = load_config(config_path, root)
        if args.command == "doctor":
            return _doctor(config)
        if args.command == "routes":
            print(json.dumps(_routing_diagnostic(config), indent=2, sort_keys=True))
            return 0
        if args.command == "start":
            epic = EpicEngine(config, progress=print)
            epic_state = epic.start(
                root / args.roadmap if not args.roadmap.is_absolute() else args.roadmap,
                EpicLimits(
                    max_tasks=args.max_tasks,
                    max_minutes=args.max_minutes,
                    max_total_usd=args.max_spend_usd,
                    max_failures_per_task=args.max_failures_per_task,
                ),
            )
            _print_epic_state(epic_state)
            return _epic_exit_code(epic_state)
        if args.command == "resume":
            epic = EpicEngine(config, progress=print)
            epic_state = epic.resume(args.epic_id)
            _print_epic_state(epic_state)
            return _epic_exit_code(epic_state)
        if args.command == "status" and args.epic_id:
            epic_state = EpicEngine(config).status(args.epic_id)
            _print_epic_state(epic_state)
            return _epic_exit_code(epic_state)
        if args.command == "status" and not args.run_id:
            raise ValueError("status requires a run ID or --epic <epic-id>")
        engine = SupervisorEngine(config)
        if args.command == "run":
            state = engine.start(
                task=args.task,
                spec_path=(root / args.spec if not args.spec.is_absolute() else args.spec),
                allowed_paths=tuple(args.allow),
            )
        elif args.command == "approve":
            state = engine.approve(
                args.run_id,
                approved_by=args.by,
                note=args.note,
                additional_allowed_paths=tuple(args.allow),
            )
        else:
            state = engine.status(args.run_id)
        _print_state(state)
        return _exit_code(state)
    except Exception as error:
        print(json.dumps({"error": str(error)}, indent=2), file=sys.stderr)
        return 1


def _doctor(config: SupervisorConfig) -> int:
    executables = {name: shutil.which(name) is not None for name in ("git", "uv", "claude")}
    claude_smoke = (
        _claude_smoke()
        if executables["claude"]
        else {
            "passed": False,
            "detail": "claude executable is not available",
        }
    )
    checks = {
        "executables": executables,
        "openai_api_key": bool(os.environ.get("OPENAI_API_KEY")),
        "openrouter_api_key": bool(os.environ.get("OPENROUTER_API_KEY")),
        "routing": _routing_diagnostic(config),
        "claude_smoke": claude_smoke,
    }
    checks["ready"] = (
        all(executables.values())
        and checks["openai_api_key"]
        and checks["openrouter_api_key"]
        and claude_smoke["passed"]
    )
    print(json.dumps(checks, indent=2, sort_keys=True))
    return 0 if checks["ready"] else 1


def _routing_diagnostic(config: SupervisorConfig) -> dict[str, object]:
    router = ModelRouter(config.models)
    implementation: dict[str, object] = {}
    for level in RiskLevel:
        route = router.route(RiskAssessment(level, ("routing diagnostic",)))
        implementation[level.value] = {
            "provider": route.implementation_provider,
            "model": route.implementation_model,
            "endpoint_host": (
                urlparse(OPENROUTER_ENDPOINT).hostname
                if route.implementation_provider == "openrouter"
                else "local-claude-cli"
            ),
            "api_key_env": (
                "OPENROUTER_API_KEY"
                if route.implementation_provider == "openrouter"
                else "Claude CLI authentication"
            ),
            "mandatory_review": route.mandatory_review,
            "review_model": route.review_model,
        }
    return {
        "inspection": {
            "provider": "local",
            "model": "deterministic-ast-facts",
            "paid_api_call": False,
        },
        "supervisor": {
            "provider": "openai",
            "model": config.models.supervisor,
            "endpoint_host": urlparse(OPENAI_ENDPOINT).hostname,
            "api_key_env": "OPENAI_API_KEY",
        },
        "planning": {
            "provider": "claude",
            "model": config.models.planner,
            "endpoint_host": "local-claude-cli",
            "api_key_env": "Claude CLI authentication",
        },
        "review": {
            "provider": "claude",
            "default_model": config.models.reviewer_default,
            "critical_model": config.models.reviewer_critical,
            "endpoint_host": "local-claude-cli",
            "api_key_env": "Claude CLI authentication",
        },
        "implementation": implementation,
        "architecture_builder": {
            "provider": "claude",
            "model": config.models.builder_architecture,
        },
    }


def _claude_smoke() -> dict[str, object]:
    try:
        reply = ClaudeProvider("haiku", timeout_seconds=60).invoke(
            "Return ok=true. This is a tiny connectivity check; do not use tools.",
            CLAUDE_SMOKE_SCHEMA,
        )
    except (ProviderError, json.JSONDecodeError) as error:
        return {"passed": False, "detail": str(error)}
    passed = reply.payload.get("ok") is True
    return {
        "passed": passed,
        "detail": "Claude planning/review invocation succeeded" if passed else "unexpected reply",
    }


def _print_state(state: RunState) -> None:
    print(json.dumps(state.to_dict(), indent=2, sort_keys=True))


def _print_epic_state(state: EpicState) -> None:
    print(json.dumps(state.to_dict(), indent=2, sort_keys=True))


def _exit_code(state: RunState) -> int:
    if state.phase in {RunPhase.COMPLETE, RunPhase.AWAITING_APPROVAL}:
        return 0
    if state.phase in {RunPhase.ESCALATED, RunPhase.BUDGET_EXHAUSTED}:
        return 2
    return 1


def _epic_exit_code(state: EpicState) -> int:
    if state.phase is EpicPhase.COMPLETE:
        return 0
    if state.phase in {EpicPhase.PAUSED, EpicPhase.STOPPED}:
        return 2 if state.stop_kind not in {"task_failure", "repeated_failure"} else 1
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
