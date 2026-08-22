"""Model adapters. Providers return data; only the supervisor may mutate the repository."""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from dispatch_supervisor.models import ConfidenceReport, ModelReply


class ProviderError(RuntimeError):
    pass


SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\b(?:OPENAI|OPENROUTER|ANTHROPIC)_API_KEY\s*=\s*\S+"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"),
)


def redact_secrets(text: str) -> str:
    redacted = text
    for pattern in SECRET_PATTERNS:
        redacted = pattern.sub("[REDACTED_SECRET]", redacted)
    return redacted


def _confidence(payload: dict[str, Any]) -> ConfidenceReport:
    return ConfidenceReport(
        confidence=float(payload["confidence"]),
        reason=str(payload["reason"]),
        needs_human=bool(payload["needs_human"]),
        uncertainties=tuple(str(item) for item in payload.get("uncertainties", [])),
    )


def _validated_payload(payload: Any, schema: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ProviderError("model response was not a JSON object")
    required = schema["schema"]["required"]
    missing = [key for key in required if key not in payload]
    if missing:
        raise ProviderError("model response omitted required fields: " + ", ".join(missing))
    _confidence(payload)
    return payload


@dataclass(frozen=True)
class OpenAISupervisor:
    model: str
    timeout_seconds: int = 180
    endpoint: str = "https://api.openai.com/v1/responses"

    def invoke(self, prompt: str, response_schema: dict[str, Any]) -> ModelReply:
        api_key = os.environ.get("OPENAI_API_KEY")
        if not api_key:
            raise ProviderError("OPENAI_API_KEY is not set")
        body = {
            "model": self.model,
            "input": redact_secrets(prompt),
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": response_schema["name"],
                    "schema": response_schema["schema"],
                    "strict": True,
                }
            },
        }
        raw = self._request(body, api_key)
        output_text = self._output_text(raw)
        payload = _validated_payload(json.loads(output_text), response_schema)
        usage = raw.get("usage", {})
        return ModelReply(
            payload=payload,
            confidence=_confidence(payload),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )

    def _request(self, body: dict[str, Any], api_key: str) -> dict[str, Any]:
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                parsed: Any = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ProviderError(f"OpenAI request failed: {error}") from error
        if not isinstance(parsed, dict):
            raise ProviderError("OpenAI response was not a JSON object")
        return parsed

    @staticmethod
    def _output_text(raw: dict[str, Any]) -> str:
        if isinstance(raw.get("output_text"), str):
            return str(raw["output_text"])
        for output in raw.get("output", []):
            for content in output.get("content", []):
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    return str(content["text"])
        raise ProviderError("OpenAI response contained no output_text")


@dataclass(frozen=True)
class OpenRouterBuilder:
    model: str
    timeout_seconds: int = 240
    endpoint: str = "https://openrouter.ai/api/v1/chat/completions"

    def invoke(self, prompt: str, response_schema: dict[str, Any]) -> ModelReply:
        api_key = os.environ.get("OPENROUTER_API_KEY")
        if not api_key:
            raise ProviderError("OPENROUTER_API_KEY is not set")
        body = {
            "model": self.model,
            "messages": [{"role": "user", "content": redact_secrets(prompt)}],
            "response_format": {
                "type": "json_schema",
                "json_schema": response_schema,
            },
        }
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw: Any = json.loads(response.read())
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as error:
            raise ProviderError(f"OpenRouter request failed: {error}") from error
        if not isinstance(raw, dict):
            raise ProviderError("OpenRouter response was not a JSON object")
        try:
            content = raw["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as error:
            raise ProviderError("OpenRouter response contained no assistant message") from error
        payload = _validated_payload(json.loads(content), response_schema)
        usage = raw.get("usage", {})
        cost = usage.get("cost")
        return ModelReply(
            payload=payload,
            confidence=_confidence(payload),
            usage_usd=float(cost) if cost is not None else None,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )


@dataclass(frozen=True)
class ClaudeProvider:
    model: str
    timeout_seconds: int = 300

    def invoke(self, prompt: str, response_schema: dict[str, Any]) -> ModelReply:
        command = [
            "claude",
            "-p",
            "--model",
            self.model,
            "--tools",
            "",
            "--strict-mcp-config",
            "--mcp-config",
            "{}",
            "--no-session-persistence",
            "--output-format",
            "json",
            "--json-schema",
            json.dumps(response_schema["schema"]),
            redact_secrets(prompt),
        ]
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as error:
            raise ProviderError(f"Claude timed out after {self.timeout_seconds} seconds") from error
        if result.returncode != 0:
            raise ProviderError(f"Claude failed: {result.stderr.strip()}")
        try:
            raw: Any = json.loads(result.stdout)
        except json.JSONDecodeError as error:
            raise ProviderError("Claude output was not valid JSON") from error
        if not isinstance(raw, dict):
            raise ProviderError("Claude response wrapper was not a JSON object")
        structured = raw.get("structured_output")
        if structured is None:
            result_text = raw.get("result")
            if not isinstance(result_text, str):
                raise ProviderError("Claude response contained no structured output")
            structured = json.loads(result_text)
        payload = _validated_payload(structured, response_schema)
        usage = raw.get("usage", {})
        return ModelReply(
            payload=payload,
            confidence=_confidence(payload),
            usage_usd=(
                float(raw["total_cost_usd"]) if raw.get("total_cost_usd") is not None else None
            ),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
        )
