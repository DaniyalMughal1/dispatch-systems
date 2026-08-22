"""Load the repository-local supervisor configuration."""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

from dispatch_supervisor.models import (
    GateCommand,
    ModelConfig,
    RunLimits,
    SupervisorConfig,
)

DEFAULT_IMPLEMENTATION_MODEL = "qwen/qwen3-coder-next"


def load_config(path: Path, repo_root: Path) -> SupervisorConfig:
    with path.open("rb") as config_file:
        raw: dict[str, Any] = tomllib.load(config_file)

    model_values = dict(raw["models"])
    model_values.setdefault("builder_low", DEFAULT_IMPLEMENTATION_MODEL)
    model_values.setdefault("builder_medium", DEFAULT_IMPLEMENTATION_MODEL)
    models = ModelConfig(**model_values)
    limits = RunLimits(**raw.get("limits", {}))
    gates = tuple(
        GateCommand(
            name=gate["name"],
            command=tuple(gate["command"]),
            cwd=gate.get("cwd", "."),
            timeout_seconds=gate.get("timeout_seconds", 300),
        )
        for gate in raw.get("gates", [])
    )
    return SupervisorConfig(
        repo_root=repo_root.resolve(),
        models=models,
        limits=limits,
        gates=gates,
        auto_commit=raw.get("workflow", {}).get("auto_commit", True),
    )
