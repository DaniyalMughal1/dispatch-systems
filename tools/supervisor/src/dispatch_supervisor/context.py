"""Build bounded, inspectable context without dumping the whole repository."""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import subprocess
from collections import deque
from pathlib import Path
from typing import Any

from dispatch_supervisor.build_plan import BUILD_PLAN_PATH, load_build_plan
from dispatch_supervisor.decisions import DecisionCache, sha256_file
from dispatch_supervisor.models import ContextManifest, FactBundle

REQUIRED_DOCS = (
    "CLAUDE.md",
    "docs/PRODUCT.md",
    "docs/ARCHITECTURE.md",
    "docs/DEVELOPMENT_WORKFLOW.md",
    BUILD_PLAN_PATH,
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
            text = self._context_text(path)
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

    def _context_text(self, path: Path) -> str:
        if self._display_path(path) == BUILD_PLAN_PATH:
            return load_build_plan(self.repo_root).context_excerpt()
        return path.read_text(encoding="utf-8")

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


class FactBundleBuilder:
    """Extract and cache repository facts without using a reasoning model."""

    MAX_FACTS_PER_GROUP = 120

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()
        self.cache_dir = self.repo_root / ".supervisor" / "knowledge" / "facts"

    def build(self, manifest: ContextManifest) -> FactBundle:
        source_hashes = self._source_hashes(manifest)
        cache_key = hashlib.sha256(json.dumps(source_hashes, sort_keys=True).encode()).hexdigest()
        cached = self.cache_dir / f"{cache_key}.json"
        if cached.is_file():
            raw: dict[str, Any] = json.loads(cached.read_text(encoding="utf-8"))
            facts = dict(raw["facts"])
            return FactBundle(
                cache_key=cache_key,
                cache_hit=True,
                source_hashes=source_hashes,
                facts=facts,
                approximate_tokens=max(1, len(json.dumps(facts)) // 4),
            )

        facts = self._extract(manifest)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cached.write_text(
            json.dumps({"facts": facts, "source_hashes": source_hashes}, indent=2, sort_keys=True)
            + "\n",
            encoding="utf-8",
        )
        return FactBundle(
            cache_key=cache_key,
            cache_hit=False,
            source_hashes=source_hashes,
            facts=facts,
            approximate_tokens=max(1, len(json.dumps(facts)) // 4),
        )

    def _source_hashes(self, manifest: ContextManifest) -> dict[str, str]:
        hashes = {
            path: sha256_file(self.repo_root / path)
            for path in manifest.included_files
            if (self.repo_root / path).is_file()
        }
        decisions_path = self.repo_root / ".supervisor" / "knowledge" / "decisions.jsonl"
        if decisions_path.is_file():
            hashes[".supervisor/knowledge/decisions.jsonl"] = sha256_file(decisions_path)
        return hashes

    def _extract(self, manifest: ContextManifest) -> dict[str, Any]:
        signatures: dict[str, list[str]] = {}
        types: dict[str, list[str]] = {}
        imports: dict[str, list[str]] = {}
        definitions: set[str] = set()

        for relative in manifest.included_files:
            path = self.repo_root / relative
            if path.suffix != ".py":
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            file_signatures, file_types, file_imports = self._python_facts(tree)
            if file_signatures:
                signatures[relative] = file_signatures[: self.MAX_FACTS_PER_GROUP]
                definitions.update(
                    item.split("(", 1)[0].rsplit(" ", 1)[-1] for item in file_signatures
                )
            if file_types:
                types[relative] = file_types[: self.MAX_FACTS_PER_GROUP]
            if file_imports:
                imports[relative] = file_imports[: self.MAX_FACTS_PER_GROUP]

        decisions = DecisionCache(self.repo_root)
        active = decisions.active(self.repo_root)
        stale = decisions.stale(self.repo_root)
        return {
            "source_files": list(manifest.included_files),
            "excluded_files": list(manifest.excluded_files),
            "signatures": signatures,
            "types": types,
            "imports": imports,
            "callers": self._callers(definitions),
            "relevant_tests": [
                path
                for path in manifest.included_files
                if "/test" in f"/{path}" or Path(path).name.startswith("test_")
            ],
            "document_facts": self._document_facts(manifest.included_files),
            "settled_decisions": [
                {
                    "id": item.decision_id,
                    "decision": item.decision,
                    "why": item.why,
                    "affected_paths": list(item.affected_paths),
                }
                for item in active
            ],
            "stale_decisions": [
                {
                    "id": item.decision_id,
                    "decision": item.decision,
                    "changed_sources": list(decisions.changed_sources(item, self.repo_root)),
                }
                for item in stale
            ],
        }

    @staticmethod
    def _python_facts(tree: ast.AST) -> tuple[list[str], list[str], list[str]]:
        signatures: list[str] = []
        types: list[str] = []
        imports: list[str] = []
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                signatures.append(f"{prefix} {node.name}({ast.unparse(node.args)}){returns}")
            elif isinstance(node, ast.ClassDef):
                bases = ", ".join(ast.unparse(base) for base in node.bases)
                signatures.append(f"class {node.name}({bases})" if bases else f"class {node.name}")
                types.append(f"class {node.name}")
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                types.append(f"{node.target.id}: {ast.unparse(node.annotation)}")
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(f"{node.module}: " + ", ".join(alias.name for alias in node.names))
        return signatures, types, sorted(set(imports))

    def _callers(self, definitions: set[str]) -> dict[str, list[str]]:
        if not definitions:
            return {}
        callers: dict[str, list[str]] = {}
        result = subprocess.run(
            ["git", "ls-files", "*.py"],
            cwd=self.repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        for relative in result.stdout.splitlines():
            path = self.repo_root / relative
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                name = self._called_name(node.func)
                if name in definitions:
                    locations = callers.setdefault(name, [])
                    if len(locations) < self.MAX_FACTS_PER_GROUP:
                        locations.append(f"{relative}:{node.lineno}")
        return callers

    def _document_facts(self, paths: tuple[str, ...]) -> dict[str, list[str]]:
        facts: dict[str, list[str]] = {}
        for relative in paths:
            path = self.repo_root / relative
            if path.suffix.lower() not in {".md", ".txt"}:
                continue
            if relative == BUILD_PLAN_PATH:
                facts[relative] = load_build_plan(self.repo_root).fact_lines()
                continue
            selected = [
                line.strip()
                for line in path.read_text(encoding="utf-8").splitlines()
                if line.strip().startswith(("#", "- ", "* "))
            ]
            if selected:
                facts[relative] = selected[: self.MAX_FACTS_PER_GROUP]
        return facts

    @staticmethod
    def _called_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None
