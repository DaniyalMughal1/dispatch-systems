"""Build bounded, inspectable context without dumping the whole repository."""

from __future__ import annotations

import ast
import fnmatch
import subprocess
from collections import deque
from pathlib import Path

from dispatch_supervisor.decisions import DecisionCache
from dispatch_supervisor.models import ContextManifest

REQUIRED_DOCS = (
    "CLAUDE.md",
    "docs/PRODUCT.md",
    "docs/ARCHITECTURE.md",
    "docs/DEVELOPMENT_WORKFLOW.md",
)


class ContextBuilder:
    def __init__(self, repo_root: Path, max_lines: int = 2_000) -> None:
        self.repo_root = repo_root.resolve()
        self.max_lines = max_lines

    def build(self, spec_path: Path, allowed_paths: tuple[str, ...]) -> ContextManifest:
        if not allowed_paths:
            raise ValueError("at least one explicit allowed path is required")
        required = [self.repo_root / path for path in REQUIRED_DOCS]
        required.append(spec_path)
        for path in required:
            if not self._is_repo_text_path(path):
                raise FileNotFoundError(f"required context file is missing: {path}")

        tracked = self._tracked_files()
        candidates = [
            self.repo_root / path
            for path in tracked
            if any(fnmatch.fnmatch(path, pattern) for pattern in allowed_paths)
        ]
        candidates = [path for path in candidates if self._is_repo_text_path(path)]
        candidates.extend(self._related_tests(candidates, tracked))
        candidates.extend(self._direct_imports(candidates, tracked))

        ordered = self._deduplicate([*required, *candidates])
        included: list[str] = []
        excluded: list[str] = []
        sections: list[str] = []
        line_count = 0

        for path in ordered:
            if not self._is_repo_text_path(path):
                excluded.append(self._display_path(path))
                continue
            text = path.read_text(encoding="utf-8")
            lines = text.splitlines()
            if path not in required and line_count + len(lines) > self.max_lines:
                excluded.append(self._display_path(path))
                continue
            included.append(self._display_path(path))
            line_count += len(lines)
            sections.append(f"===== {self._display_path(path)} =====\n{text}")

        decisions = DecisionCache(self.repo_root).active(self.repo_root)
        if decisions:
            rendered = "\n".join(
                f"- {item.decision_id}: {item.decision}\n  Why: {item.why}" for item in decisions
            )
            sections.append(f"===== ACTIVE APPROVED DECISIONS =====\n{rendered}")

        content = "\n\n".join(sections)
        return ContextManifest(
            included_files=tuple(included),
            excluded_files=tuple(excluded),
            line_count=line_count,
            approximate_tokens=max(1, len(content) // 4),
            content=content,
        )

    def _tracked_files(self) -> tuple[str, ...]:
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=self.repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        return tuple(line for line in result.stdout.splitlines() if line)

    def _related_tests(self, paths: list[Path], tracked: tuple[str, ...]) -> list[Path]:
        stems = {path.stem.removeprefix("test_") for path in paths}
        return [
            self.repo_root / tracked_path
            for tracked_path in tracked
            if "/test" in tracked_path
            and any(stem and stem in Path(tracked_path).stem for stem in stems)
        ]

    def _direct_imports(self, paths: list[Path], tracked: tuple[str, ...]) -> list[Path]:
        modules = {
            self._module_name(path): path for path in map(self.repo_root.__truediv__, tracked)
        }
        discovered: list[Path] = []
        queue: deque[Path] = deque(path for path in paths if path.suffix == ".py")
        seen: set[Path] = set(queue)
        while queue and len(discovered) < 25:
            path = queue.popleft()
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            names: set[str] = set()
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    names.update(alias.name for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    names.add(node.module)
            for name in names:
                related = modules.get(name)
                if related and related not in seen:
                    seen.add(related)
                    discovered.append(related)
        return discovered

    def _module_name(self, path: Path) -> str:
        if path.suffix != ".py":
            return ""
        parts = list(path.relative_to(self.repo_root).with_suffix("").parts)
        if "src" in parts:
            parts = parts[parts.index("src") + 1 :]
        if parts and parts[-1] == "__init__":
            parts.pop()
        return ".".join(parts)

    def _display_path(self, path: Path) -> str:
        try:
            return str(path.resolve().relative_to(self.repo_root))
        except ValueError:
            return str(path.resolve())

    @staticmethod
    def _deduplicate(paths: list[Path]) -> list[Path]:
        result: list[Path] = []
        seen: set[Path] = set()
        for path in paths:
            resolved = path.resolve()
            if resolved not in seen:
                seen.add(resolved)
                result.append(resolved)
        return result

    @staticmethod
    def _is_safe_text_file(path: Path) -> bool:
        if not path.is_file() or path.name.startswith(".env"):
            return False
        if path.suffix.lower() in {".pem", ".key", ".p12", ".sqlite", ".db"}:
            return False
        try:
            sample = path.read_bytes()[:8_192]
        except OSError:
            return False
        return b"\x00" not in sample

    def _is_repo_text_path(self, path: Path) -> bool:
        candidate = path if path.is_absolute() else self.repo_root / path
        try:
            candidate.relative_to(self.repo_root)
            candidate.resolve().relative_to(self.repo_root)
        except ValueError:
            return False
        if any(checked.is_symlink() for checked in (candidate, *candidate.parents)):
            return False
        return self._is_safe_text_file(candidate)
