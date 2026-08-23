"""Load the repository's human-approved project decisions."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROJECT_DECISIONS_PATH = "docs/PROJECT_DECISIONS.md"
PROJECT_DECISIONS_VERSION = 1
_MACHINE_BLOCK = re.compile(r"```json supervisor-project-decisions\s*(\{.*?\})\s*```", re.DOTALL)


@dataclass(frozen=True)
class ProjectDecision:
    decision_id: str
    section: str
    decision: str
    rationale: str


@dataclass(frozen=True)
class ProjectDecisions:
    decisions: tuple[ProjectDecision, ...]
    path: Path
    text: str

    def context_excerpt(self) -> str:
        sections: dict[str, list[ProjectDecision]] = {}
        for decision in self.decisions:
            sections.setdefault(decision.section, []).append(decision)
        rendered: list[str] = ["These decisions are settled and binding before planning."]
        for section, decisions in sections.items():
            rendered.append(f"{section}:")
            rendered.extend(
                f"- [{decision.decision_id}] {decision.decision} Why: {decision.rationale}"
                for decision in decisions
            )
        return "\n".join(rendered)

    def fact_lines(self) -> list[str]:
        return [
            f"- [{decision.decision_id}] {decision.section}: {decision.decision}"
            for decision in self.decisions
        ]

    def relevant(self, text: str) -> tuple[ProjectDecision, ...]:
        terms = _terms(text)
        matching = tuple(
            decision
            for decision in self.decisions
            if terms & _terms(f"{decision.section} {decision.decision} {decision.rationale}")
        )
        return matching or self.decisions


def load_project_decisions(repo_root: Path) -> ProjectDecisions:
    path = repo_root / PROJECT_DECISIONS_PATH
    text = path.read_text(encoding="utf-8")
    match = _MACHINE_BLOCK.search(text)
    if match is None:
        raise ValueError(
            f"{PROJECT_DECISIONS_PATH} is missing its supervisor-project-decisions record"
        )
    raw: Any = json.loads(match.group(1))
    if not isinstance(raw, dict) or set(raw) != {"version", "decisions"}:
        raise ValueError("project-decisions record must contain exactly version and decisions")
    if raw["version"] != PROJECT_DECISIONS_VERSION:
        raise ValueError(f"unsupported project-decisions version: {raw['version']!r}")
    if not isinstance(raw["decisions"], list) or not raw["decisions"]:
        raise ValueError("project decisions must be a non-empty array")
    decisions = tuple(_parse_decision(item, index) for index, item in enumerate(raw["decisions"]))
    ids = [item.decision_id for item in decisions]
    if len(ids) != len(set(ids)):
        raise ValueError("project decision IDs must be unique")
    return ProjectDecisions(decisions=decisions, path=path, text=text)


def _parse_decision(raw: Any, index: int) -> ProjectDecision:
    required = {"id", "section", "decision", "rationale"}
    if not isinstance(raw, dict) or set(raw) != required:
        raise ValueError(f"project decision {index} has invalid fields")
    return ProjectDecision(
        decision_id=_required_string(raw["id"], f"decisions[{index}].id"),
        section=_required_string(raw["section"], f"decisions[{index}].section"),
        decision=_required_string(raw["decision"], f"decisions[{index}].decision"),
        rationale=_required_string(raw["rationale"], f"decisions[{index}].rationale"),
    )


def _required_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _terms(text: str) -> set[str]:
    ignored = {"and", "the", "for", "with", "from", "that", "this", "into", "only"}
    return {
        term.casefold()
        for term in re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}", text)
        if term.casefold() not in ignored
    }
