from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from unittest.mock import patch

from dispatch_supervisor.prompts import INTAKE_SCHEMA, PATCH_SCHEMA
from dispatch_supervisor.providers import (
    OPENROUTER_ENDPOINT,
    ClaudeProvider,
    OpenAISupervisor,
    OpenRouterBuilder,
    redact_secrets,
)


class FakeResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self.payload = payload

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.payload).encode()


def test_secret_redaction_removes_live_values() -> None:
    text = "OPENAI_API_KEY=sk-example0123456789abcdef"

    redacted = redact_secrets(text)

    assert "example0123456789" not in redacted
    assert "[REDACTED_SECRET]" in redacted


def test_openai_provider_parses_structured_output(monkeypatch: Any) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    payload = {
        "task_class": "docs",
        "architecture_work": False,
        "risk": "low",
        "risk_reasons": ["documentation only"],
        "flags": [],
        "planner_assignment": "Plan the docs edit",
        "confidence": 0.95,
        "reason": "clear",
        "needs_human": False,
        "uncertainties": [],
    }
    response = {"output_text": json.dumps(payload), "usage": {"input_tokens": 10}}

    with patch("urllib.request.urlopen", return_value=FakeResponse(response)):
        reply = OpenAISupervisor("test-model").invoke("prompt", INTAKE_SCHEMA)

    assert reply.payload["risk"] == "low"
    assert reply.confidence.confidence == 0.95
    assert reply.input_tokens == 10


def test_qwen_builder_uses_openrouter_endpoint_and_api_key(monkeypatch: Any) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "openrouter-test-key")
    payload = {
        "summary": "patch",
        "patch": "",
        "plan_match": True,
        "confidence": 0.95,
        "reason": "clear",
        "needs_human": False,
        "uncertainties": [],
    }
    response = {
        "choices": [{"message": {"content": json.dumps(payload)}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 7, "cost": 0.002},
    }

    with patch("urllib.request.urlopen", return_value=FakeResponse(response)) as urlopen:
        reply = OpenRouterBuilder("qwen/qwen3-coder-next").invoke("prompt", PATCH_SCHEMA)

    request = urlopen.call_args.args[0]
    body = json.loads(request.data)
    assert request.full_url == OPENROUTER_ENDPOINT
    assert request.get_header("Authorization") == "Bearer openrouter-test-key"
    assert body["model"] == "qwen/qwen3-coder-next"
    assert reply.input_tokens == 12
    assert reply.output_tokens == 7
    assert reply.usage_usd == 0.002


def test_default_claude_command_does_not_enable_mcp() -> None:
    payload = {
        "task_class": "docs",
        "architecture_work": False,
        "risk": "low",
        "risk_reasons": ["documentation only"],
        "flags": [],
        "planner_assignment": "Plan the docs edit",
        "confidence": 0.95,
        "reason": "clear",
        "needs_human": False,
        "uncertainties": [],
    }
    wrapper = {"structured_output": payload, "usage": {}}

    with patch("subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps(wrapper)
        run.return_value.stderr = ""
        ClaudeProvider("opus").invoke("prompt", INTAKE_SCHEMA)

    command = run.call_args.args[0]
    assert command[command.index("--tools") + 1] == ""
    assert "--permission-mode" not in command
    assert run.call_args.kwargs["cwd"] is None
    assert "--strict-mcp-config" not in command
    assert "--mcp-config" not in command


def test_repository_inspection_enables_reads_and_blocks_side_effects(tmp_path: Path) -> None:
    payload = {
        "task_class": "docs",
        "architecture_work": False,
        "risk": "low",
        "risk_reasons": ["documentation only"],
        "flags": [],
        "planner_assignment": "Inspect the repository and plan the docs edit",
        "confidence": 0.95,
        "reason": "clear",
        "needs_human": False,
        "uncertainties": [],
    }
    wrapper = {"structured_output": payload, "usage": {}}

    with patch("subprocess.run") as run:
        run.return_value.returncode = 0
        run.return_value.stdout = json.dumps(wrapper)
        run.return_value.stderr = ""
        ClaudeProvider.for_repository_inspection("opus", tmp_path).invoke("prompt", INTAKE_SCHEMA)

    command = run.call_args.args[0]
    assert command[command.index("--tools") + 1] == "Read,Glob,Grep,Bash"
    assert command[command.index("--permission-mode") + 1] == "plan"
    assert "--safe-mode" in command
    assert "--dangerously-skip-permissions" not in command
    assert run.call_args.kwargs["cwd"] == tmp_path.resolve()

    settings = json.loads(command[command.index("--settings") + 1])
    assert {"Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch"}.issubset(
        settings["permissions"]["deny"]
    )
    sandbox = settings["sandbox"]
    assert sandbox["enabled"] is True
    assert sandbox["failIfUnavailable"] is True
    assert sandbox["allowUnsandboxedCommands"] is False
    assert str(tmp_path.resolve()) in sandbox["filesystem"]["allowRead"]
    assert str(tmp_path.resolve()) in sandbox["filesystem"]["denyWrite"]
    assert sandbox["network"] == {"strictAllowlist": True, "allowedDomains": []}
