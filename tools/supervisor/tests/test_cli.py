from __future__ import annotations

from unittest.mock import patch

from dispatch_supervisor.cli import _claude_smoke
from dispatch_supervisor.models import ConfidenceReport, ModelReply


def test_claude_smoke_reports_a_real_provider_success() -> None:
    reply = ModelReply(
        payload={"ok": True},
        confidence=ConfidenceReport(1.0, "connected", False),
    )

    with patch("dispatch_supervisor.cli.ClaudeProvider.invoke", return_value=reply) as invoke:
        result = _claude_smoke()

    assert result["passed"] is True
    invoke.assert_called_once()
