"""Crash-safe local run state and append-only event storage."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dispatch_supervisor.models import RunState


def utc_now() -> str:
    return datetime.now(UTC).isoformat()


class RunStore:
    def __init__(self, repo_root: Path) -> None:
        self.root = repo_root / ".supervisor" / "runs"

    def run_dir(self, run_id: str) -> Path:
        return self.root / run_id

    def create(self, state: RunState) -> None:
        run_dir = self.run_dir(state.run_id)
        run_dir.mkdir(parents=True, exist_ok=False)
        self.save(state)
        self.append_event(state.run_id, "run_created", {"task": state.task})

    def save(self, state: RunState) -> None:
        state.updated_at = utc_now()
        run_dir = self.run_dir(state.run_id)
        run_dir.mkdir(parents=True, exist_ok=True)
        destination = run_dir / "state.json"
        fd, temporary_name = tempfile.mkstemp(prefix="state-", suffix=".json", dir=run_dir)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as temporary:
                json.dump(state.to_dict(), temporary, indent=2, sort_keys=True)
                temporary.write("\n")
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_name, destination)
        finally:
            if os.path.exists(temporary_name):
                os.unlink(temporary_name)

    def load(self, run_id: str) -> RunState:
        with (self.run_dir(run_id) / "state.json").open(encoding="utf-8") as state_file:
            raw: dict[str, Any] = json.load(state_file)
        return RunState.from_dict(raw)

    def append_event(self, run_id: str, event: str, data: dict[str, Any]) -> None:
        record = {"timestamp": utc_now(), "event": event, "data": data}
        events_path = self.run_dir(run_id) / "events.jsonl"
        with events_path.open("a", encoding="utf-8") as events_file:
            events_file.write(json.dumps(record, sort_keys=True) + "\n")

    def write_artifact(self, run_id: str, name: str, content: str) -> Path:
        if Path(name).name != name:
            raise ValueError("artifact name must not contain a path")
        path = self.run_dir(run_id) / name
        path.write_text(content, encoding="utf-8")
        return path
