from __future__ import annotations

import json
from typing import Any
from unittest.mock import patch

from dispatch_supervisor.prompts import INTAKE_SCHEMA
from dispatch_supervisor.providers import ClaudeProvider, OpenAISupervisor, redact_secrets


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
    assert "--strict-mcp-config" not in command
    assert "--mcp-config" not in command
