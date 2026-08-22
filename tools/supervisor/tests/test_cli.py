from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from dispatch_supervisor.cli import _claude_smoke, _routing_diagnostic, parser
from dispatch_supervisor.models import (
    ConfidenceReport,
    ModelConfig,
    ModelReply,
    RunLimits,
    SupervisorConfig,
)


def test_claude_smoke_reports_a_real_provider_success() -> None:
    reply = ModelReply(
        payload={"ok": True},
        confidence=ConfidenceReport(1.0, "connected", False),
    )

    with patch("dispatch_supervisor.cli.ClaudeProvider.invoke", return_value=reply) as invoke:
        result = _claude_smoke()

    assert result["passed"] is True
    invoke.assert_called_once()


def test_routing_diagnostic_is_secret_free_and_makes_no_provider_calls(tmp_path: Path) -> None:
    config = SupervisorConfig(
        repo_root=tmp_path,
        models=ModelConfig(
            supervisor="gpt-5.6",
            planner="opus",
            builder_low="qwen/qwen3-coder-next",
            builder_medium="qwen/qwen3-coder-next",
            builder_high="sonnet",
            builder_critical="sonnet",
            builder_architecture="opus",
            reviewer_default="sonnet",
            reviewer_critical="opus",
        ),
        limits=RunLimits(),
        gates=(),
    )

    with patch("dispatch_supervisor.providers.urllib.request.urlopen") as urlopen:
        diagnostic = _routing_diagnostic(config)

    urlopen.assert_not_called()
    implementation = diagnostic["implementation"]
    assert isinstance(implementation, dict)
    assert implementation["low"] == {
        "provider": "openrouter",
        "model": "qwen/qwen3-coder-next",
        "endpoint_host": "openrouter.ai",
        "api_key_env": "OPENROUTER_API_KEY",
        "mandatory_review": False,
        "review_model": "sonnet",
    }
    assert implementation["high"]["provider"] == "claude"
    assert implementation["critical"]["mandatory_review"] is True


def test_epic_commands_parse_start_resume_and_status() -> None:
    start = parser().parse_args(["start", "--roadmap", "docs/roadmap.json"])
    resume = parser().parse_args(["resume", "stage-1"])
    status = parser().parse_args(["status", "--epic", "stage-1"])

    assert start.command == "start"
    assert start.roadmap == Path("docs/roadmap.json")
    assert resume.epic_id == "stage-1"
    assert status.epic_id == "stage-1"
