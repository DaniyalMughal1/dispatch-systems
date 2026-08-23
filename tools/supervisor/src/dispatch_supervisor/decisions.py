"""Append-only, local decision cache with source-document staleness checks."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class DecisionClass(StrEnum):
    ARCHITECTURE = "architecture"
    PUBLIC_API = "public_api"
    SCOPE = "scope"
    IMPLEMENTATION = "implementation"

    @property
    def requires_human(self) -> bool:
        return self is not DecisionClass.IMPLEMENTATION


def protected_plan_decisions(plan: dict[str, Any]) -> tuple[dict[str, str], ...]:
    protected: list[dict[str, str]] = []
    for raw in plan.get("decisions", []):
        if not isinstance(raw, dict):
            continue
        classification = DecisionClass(str(raw["classification"]))
        if classification.requires_human:
            protected.append({str(key): str(value) for key, value in raw.items()})
    return tuple(protected)


@dataclass(frozen=True)
class Decision:
    decision_id: str
    decision: str
    why: str
    scope: str
    approved_by: str
    approved_at: str
    source_spec: str
    source_hashes: dict[str, str]
    affected_paths: tuple[str, ...] = ()
    supersedes: str | None = None


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class DecisionCache:
    def __init__(self, repo_root: Path) -> None:
        self.path = repo_root / ".supervisor" / "knowledge" / "decisions.jsonl"

    def append(
        self,
        *,
        decision_id: str,
        decision: str,
        why: str,
        scope: str,
        approved_by: str,
        source_spec: str,
        source_paths: tuple[Path, ...],
        affected_paths: tuple[str, ...] = (),
        supersedes: str | None = None,
    ) -> Decision:
        existing = {item.decision_id for item in self.load_all()}
        if decision_id in existing:
            raise ValueError(f"decision id already exists: {decision_id}")
        record = Decision(
            decision_id=decision_id,
            decision=decision,
            why=why,
            scope=scope,
            approved_by=approved_by,
            approved_at=datetime.now(UTC).isoformat(),
            source_spec=source_spec,
            source_hashes={str(path): sha256_file(path) for path in source_paths},
            affected_paths=affected_paths,
            supersedes=supersedes,
        )
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as cache_file:
            cache_file.write(json.dumps(asdict(record), sort_keys=True) + "\n")
        return record

    def load_all(self) -> tuple[Decision, ...]:
        if not self.path.exists():
            return ()
        records: list[Decision] = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw: dict[str, Any] = json.loads(line)
            raw["affected_paths"] = tuple(raw.get("affected_paths", []))
            records.append(Decision(**raw))
        return tuple(records)

    def active(self, repo_root: Path) -> tuple[Decision, ...]:
        records = self.load_all()
        superseded = {record.supersedes for record in records if record.supersedes}
        active: list[Decision] = []
        for record in records:
            if record.decision_id in superseded:
                continue
            if self._sources_current(record, repo_root):
                active.append(record)
        return tuple(active)

    def stale(self, repo_root: Path) -> tuple[Decision, ...]:
        records = self.load_all()
        superseded = {record.supersedes for record in records if record.supersedes}
        return tuple(
            record
            for record in records
            if record.decision_id not in superseded and not self._sources_current(record, repo_root)
        )

    @staticmethod
    def changed_sources(record: Decision, repo_root: Path) -> tuple[str, ...]:
        changed: list[str] = []
        for raw_path, expected_hash in record.source_hashes.items():
            path = Path(raw_path)
            if not path.is_absolute():
                path = repo_root / path
            if not path.is_file() or sha256_file(path) != expected_hash:
                try:
                    changed.append(str(path.relative_to(repo_root)))
                except ValueError:
                    changed.append(str(path))
        return tuple(changed)

    @staticmethod
    def _sources_current(record: Decision, repo_root: Path) -> bool:
        for raw_path, expected_hash in record.source_hashes.items():
            path = Path(raw_path)
            if not path.is_absolute():
                path = repo_root / path
            if not path.is_file() or sha256_file(path) != expected_hash:
                return False
        return True
