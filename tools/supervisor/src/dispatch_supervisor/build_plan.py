"""Parse and compact the canonical directional build plan."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

BUILD_PLAN_PATH = "docs/BUILD_PLAN.md"
BUILD_PLAN_VERSION = 1
_MACHINE_BLOCK = re.compile(r"```json supervisor-build-plan\s*(\{.*?\})\s*```", re.DOTALL)


class BuildStageStatus(StrEnum):
    COMPLETE = "complete"
    ACTIVE = "active"
    PLANNED = "planned"


@dataclass(frozen=True)
class BuildStage:
    stage_id: str
    title: str
    status: BuildStageStatus
    summary: str


@dataclass(frozen=True)
class BuildPlan:
    current_stage: str
    stages: tuple[BuildStage, ...]
    path: Path
    text: str

    def stage(self, stage_id: str) -> BuildStage:
        for stage in self.stages:
            if stage.stage_id == stage_id:
                return stage
        raise ValueError(f"roadmap references unknown build-plan stage: {stage_id}")

    def context_excerpt(self) -> str:
        active = self.stage(self.current_stage)
        complete = ", ".join(
            stage.stage_id for stage in self.stages if stage.status is BuildStageStatus.COMPLETE
        )
        next_stages = [
            f"- {stage.stage_id}: {stage.summary}"
            for stage in self.stages
            if stage.status is BuildStageStatus.PLANNED
        ][:4]
        selected = [
            "Authority: directional only; CLAUDE.md, PRODUCT.md, ARCHITECTURE.md, the per-run "
            "spec, and DEVELOPMENT_WORKFLOW.md take precedence.",
            f"Current stage: {active.stage_id} — {active.title}",
            f"Current-stage outcome: {active.summary}",
            f"Completed stages: {complete or 'none'}",
            "Next stages:",
            *next_stages,
        ]
        for heading in ("Not yet", "Development loop", "MVP success metric"):
            section = _markdown_section(self.text, heading)
            if section:
                selected.extend((f"{heading}:", section))
        return "\n".join(selected)

    def fact_lines(self) -> list[str]:
        active = self.stage(self.current_stage)
        lines = [
            f"- Current stage: {active.stage_id} ({active.title})",
            f"- Current-stage outcome: {active.summary}",
        ]
        lines.extend(
            f"- Completed stage: {stage.stage_id} ({stage.title})"
            for stage in self.stages
            if stage.status is BuildStageStatus.COMPLETE
        )
        lines.extend(
            f"- Planned stage: {stage.stage_id} ({stage.title})"
            for stage in self.stages
            if stage.status is BuildStageStatus.PLANNED
        )
        return lines


def load_build_plan(repo_root: Path) -> BuildPlan:
    path = repo_root / BUILD_PLAN_PATH
    text = path.read_text(encoding="utf-8")
    match = _MACHINE_BLOCK.search(text)
    if match is None:
        raise ValueError(f"{BUILD_PLAN_PATH} is missing its supervisor-build-plan record")
    raw: Any = json.loads(match.group(1))
    if not isinstance(raw, dict) or set(raw) != {"version", "current_stage", "stages"}:
        raise ValueError("build-plan record must contain exactly version, current_stage, stages")
    if raw["version"] != BUILD_PLAN_VERSION:
        raise ValueError(f"unsupported build-plan version: {raw['version']!r}")
    current_stage = _required_string(raw["current_stage"], "current_stage")
    if not isinstance(raw["stages"], list) or not raw["stages"]:
        raise ValueError("build-plan stages must be a non-empty array")
    stages = tuple(_parse_stage(item, index) for index, item in enumerate(raw["stages"]))
    ids = [stage.stage_id for stage in stages]
    if len(ids) != len(set(ids)):
        raise ValueError("build-plan stage IDs must be unique")
    active = [stage for stage in stages if stage.status is BuildStageStatus.ACTIVE]
    if len(active) != 1 or active[0].stage_id != current_stage:
        raise ValueError("current_stage must identify the single active build-plan stage")
    active_index = ids.index(current_stage)
    if any(stage.status is not BuildStageStatus.COMPLETE for stage in stages[:active_index]):
        raise ValueError("every build-plan stage before current_stage must be complete")
    if any(stage.status is not BuildStageStatus.PLANNED for stage in stages[active_index + 1 :]):
        raise ValueError("every build-plan stage after current_stage must be planned")
    return BuildPlan(current_stage=current_stage, stages=stages, path=path, text=text)


def _parse_stage(raw: Any, index: int) -> BuildStage:
    if not isinstance(raw, dict) or set(raw) != {"id", "title", "status", "summary"}:
        raise ValueError(f"build-plan stage {index} has invalid fields")
    return BuildStage(
        stage_id=_required_string(raw["id"], f"stages[{index}].id"),
        title=_required_string(raw["title"], f"stages[{index}].title"),
        status=BuildStageStatus(raw["status"]),
        summary=_required_string(raw["summary"], f"stages[{index}].summary"),
    )


def _required_string(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value.strip()


def _markdown_section(text: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\s*$\n(.*?)(?=^## |\Z)", text, flags=re.MULTILINE | re.DOTALL
    )
    return match.group(1).strip() if match else ""
