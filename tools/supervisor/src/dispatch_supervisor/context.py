"""Build bounded, inspectable context without dumping the whole repository."""

from __future__ import annotations

import ast
import fnmatch
import hashlib
import json
import re
import subprocess
from collections import deque
from pathlib import Path
from typing import Any

from dispatch_supervisor.build_plan import BUILD_PLAN_PATH, load_build_plan
from dispatch_supervisor.decisions import DecisionCache, sha256_file
from dispatch_supervisor.models import ContextManifest, FactBundle, PlanningContext
from dispatch_supervisor.project_decisions import (
    PROJECT_DECISIONS_PATH,
    load_project_decisions,
)

REQUIRED_DOCS = (
    "CLAUDE.md",
    "docs/PRODUCT.md",
    "docs/DEVELOPMENT_WORKFLOW.md",
    BUILD_PLAN_PATH,
    PROJECT_DECISIONS_PATH,
)
ARCHITECTURE_PATH = "docs/ARCHITECTURE.md"


class ContextBuilder:
    MAX_DISCOVERED_FILES = 25

    def __init__(self, repo_root: Path, max_lines: int = 2_000) -> None:
        self.repo_root = repo_root.resolve()
        self.max_lines = max_lines

    def build(self, spec_path: Path, allowed_paths: tuple[str, ...]) -> ContextManifest:
        if not allowed_paths:
            raise ValueError("at least one explicit allowed path is required")
        required = [self.repo_root / path for path in REQUIRED_DOCS]
        if self._needs_architecture(spec_path, allowed_paths):
            required.append(self.repo_root / ARCHITECTURE_PATH)
        required.append(spec_path)
        for path in required:
            if not self._is_repo_text_path(path):
                raise FileNotFoundError(f"required context file is missing: {path}")

        tracked = self._tracked_files()
        writable_candidates = [
            self.repo_root / path
            for path in tracked
            if any(fnmatch.fnmatch(path, pattern) for pattern in allowed_paths)
        ]
        writable_candidates = [
            path for path in writable_candidates if self._is_repo_text_path(path)
        ]
        discovered = self._discover_read_only_context(
            spec_path, writable_candidates, tracked, allowed_paths
        )

        ordered = self._deduplicate([*required, *writable_candidates, *discovered])
        included: list[str] = []
        excluded: list[str] = []
        sections: list[str] = []
        line_count = 0

        for path in ordered:
            if not self._is_repo_text_path(path):
                excluded.append(self._display_path(path))
                continue
            relative = self._display_path(path)
            is_writable = any(fnmatch.fnmatch(relative, pattern) for pattern in allowed_paths)
            text = self._context_text(path, compact=path not in required and not is_writable)
            lines = text.splitlines()
            if path not in required and line_count + len(lines) > self.max_lines:
                excluded.append(relative)
                continue
            included.append(relative)
            line_count += len(lines)
            sections.append(f"===== {relative} =====\n{text}")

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
            writable_paths=allowed_paths,
            read_only_files=tuple(
                path
                for path in included
                if not any(fnmatch.fnmatch(path, pattern) for pattern in allowed_paths)
            ),
            line_count=line_count,
            approximate_tokens=max(1, len(content) // 4),
            content=content,
        )

    def _needs_architecture(self, spec_path: Path, allowed_paths: tuple[str, ...]) -> bool:
        if any(fnmatch.fnmatch(ARCHITECTURE_PATH, pattern) for pattern in allowed_paths):
            return True
        text = spec_path.read_text(encoding="utf-8").casefold()
        return "architecture change" in text or "architectural change" in text

    def _context_text(self, path: Path, *, compact: bool = False) -> str:
        if self._display_path(path) == BUILD_PLAN_PATH:
            return load_build_plan(self.repo_root).context_excerpt()
        if self._display_path(path) == PROJECT_DECISIONS_PATH:
            return load_project_decisions(self.repo_root).context_excerpt()
        if compact and path.suffix == ".py":
            return self._python_context_excerpt(path)
        return path.read_text(encoding="utf-8")

    def _discover_read_only_context(
        self,
        spec_path: Path,
        writable_candidates: list[Path],
        tracked: tuple[str, ...],
        writable_paths: tuple[str, ...],
    ) -> list[Path]:
        """Discover bounded inspection inputs independently of mutation scope."""
        spec_text = spec_path.read_text(encoding="utf-8")
        component_prefixes = self._component_prefixes(writable_paths)
        referenced = self._referenced_python_files(spec_text, tracked, component_prefixes)
        seeds = self._deduplicate([*writable_candidates, *referenced])
        imports = self._direct_imports(seeds, tracked)
        sources = self._deduplicate([*seeds, *imports])
        callers = self._callers(sources, tracked, component_prefixes)
        tests = self._related_tests(
            [*sources, *callers], tracked, spec_text, component_prefixes=component_prefixes
        )
        writable = {path.resolve() for path in writable_candidates}
        return [
            path
            for path in self._deduplicate([*sources, *callers, *tests])
            if path.resolve() not in writable
        ][: self.MAX_DISCOVERED_FILES]

    def _referenced_python_files(
        self, spec_text: str, tracked: tuple[str, ...], component_prefixes: tuple[str, ...]
    ) -> list[Path]:
        identifiers = set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", spec_text))
        words = {word.lower() for word in identifiers}
        scored: list[tuple[int, str, Path]] = []
        for relative in tracked:
            path = self.repo_root / relative
            if (
                path.suffix != ".py"
                or self._is_test_path(relative)
                or not any(relative.startswith(prefix) for prefix in component_prefixes)
            ):
                continue
            tree = self._parse_python(path)
            if tree is None:
                continue
            definitions = self._defined_names(tree)
            stem_words = set(path.stem.lower().split("_"))
            score = 4 * len(definitions & identifiers) + 3 * len(stem_words & words)
            if score:
                scored.append((-score, relative, path))
        return [path for _score, _relative, path in sorted(scored)]

    def _tracked_files(self) -> tuple[str, ...]:
        result = subprocess.run(
            ["git", "ls-files"],
            cwd=self.repo_root,
            check=True,
            capture_output=True,
            text=True,
        )
        return tuple(line for line in result.stdout.splitlines() if line)

    def _related_tests(
        self,
        paths: list[Path],
        tracked: tuple[str, ...],
        reference_text: str = "",
        component_prefixes: tuple[str, ...] = (),
    ) -> list[Path]:
        source_modules = {self._module_name(path) for path in paths if path.suffix == ".py"}
        source_modules.discard("")
        source_stems = {path.stem.removeprefix("test_") for path in paths}
        referenced_words = {
            word.lower() for word in re.findall(r"[A-Za-z_][A-Za-z0-9_]*", reference_text)
        }
        related: list[Path] = []
        for relative in tracked:
            if not self._is_test_path(relative) or (
                component_prefixes
                and not any(relative.startswith(prefix) for prefix in component_prefixes)
            ):
                continue
            path = self.repo_root / relative
            tree = self._parse_python(path)
            if tree is None:
                continue
            imported = self._imported_modules(tree)
            test_words = set(path.stem.lower().removeprefix("test_").split("_"))
            if (
                any(stem and stem in path.stem for stem in source_stems)
                or bool(imported & source_modules)
                or bool(test_words & referenced_words)
            ):
                related.append(path)
        return related

    def _direct_imports(self, paths: list[Path], tracked: tuple[str, ...]) -> list[Path]:
        modules = {
            self._module_name(path): path for path in map(self.repo_root.__truediv__, tracked)
        }
        discovered: list[Path] = []
        queue: deque[Path] = deque(path for path in paths if path.suffix == ".py")
        seen: set[Path] = set(queue)
        while queue and len(discovered) < 25:
            path = queue.popleft()
            tree = self._parse_python(path)
            if tree is None:
                continue
            for name in self._imported_modules(tree):
                related = modules.get(name)
                if related and related not in seen:
                    seen.add(related)
                    discovered.append(related)
                    queue.append(related)
        return discovered

    def _callers(
        self,
        paths: list[Path],
        tracked: tuple[str, ...],
        component_prefixes: tuple[str, ...],
    ) -> list[Path]:
        modules = {self._module_name(path) for path in paths if path.suffix == ".py"}
        modules.discard("")
        definitions: set[str] = set()
        for path in paths:
            tree = self._parse_python(path)
            if tree is not None:
                definitions.update(self._defined_names(tree))
        callers: list[Path] = []
        selected = {path.resolve() for path in paths}
        for relative in tracked:
            path = self.repo_root / relative
            if (
                path.suffix != ".py"
                or path.resolve() in selected
                or self._is_test_path(relative)
                or not any(relative.startswith(prefix) for prefix in component_prefixes)
            ):
                continue
            tree = self._parse_python(path)
            if tree is None:
                continue
            called = {
                self._called_name(node.func)
                for node in ast.walk(tree)
                if isinstance(node, ast.Call)
            }
            if self._imported_modules(tree) & modules or definitions & called:
                callers.append(path)
        return callers

    @staticmethod
    def _parse_python(path: Path) -> ast.Module | None:
        try:
            return ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, SyntaxError, UnicodeDecodeError):
            return None

    @staticmethod
    def _defined_names(tree: ast.AST) -> set[str]:
        return {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }

    @staticmethod
    def _imported_modules(tree: ast.AST) -> set[str]:
        modules: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.add(node.module)
        return modules

    @staticmethod
    def _is_test_path(relative: str) -> bool:
        return Path(relative).name.startswith("test_")

    @staticmethod
    def _component_prefixes(writable_paths: tuple[str, ...]) -> tuple[str, ...]:
        prefixes: list[str] = []
        for writable in writable_paths:
            parts = Path(writable).parts
            boundary = next(
                (index for index, part in enumerate(parts) if part in {"src", "test", "tests"}),
                None,
            )
            if boundary is None or boundary == 0:
                continue
            prefix = "/".join(parts[:boundary]) + "/"
            if prefix not in prefixes:
                prefixes.append(prefix)
        return tuple(prefixes)

    @staticmethod
    def _called_name(node: ast.expr) -> str | None:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        return None

    def _python_context_excerpt(self, path: Path) -> str:
        tree = self._parse_python(path)
        if tree is None:
            return "# Python facts unavailable"
        lines = ["# Compact read-only inspection excerpt"]
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                lines.append(ast.unparse(node))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                lines.append(self._definition_signature(node))
                docstring = ast.get_docstring(node, clean=True)
                if docstring:
                    lines.append(f'    """{docstring[:500]}"""')
                if isinstance(node, ast.ClassDef):
                    for member in node.body:
                        if isinstance(member, ast.AnnAssign):
                            lines.append(f"    {ast.unparse(member)}")
                        elif isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            lines.append(f"    {self._definition_signature(member)}")
            elif isinstance(node, ast.AnnAssign):
                lines.append(ast.unparse(node))
            elif isinstance(node, ast.TypeAlias):
                lines.append(ast.unparse(node))
        return "\n".join(lines)

    @staticmethod
    def _definition_signature(
        node: ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef,
    ) -> str:
        if isinstance(node, ast.ClassDef):
            bases = ", ".join(ast.unparse(base) for base in node.bases)
            return f"class {node.name}({bases}):" if bases else f"class {node.name}:"
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
        return f"{prefix} {node.name}({ast.unparse(node.args)}){returns}:"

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

    FACT_SCHEMA_VERSION = 3
    MAX_FACTS_PER_GROUP = 120
    MAX_TEST_FACTS_PER_GROUP = 30
    MAX_CONTRACT_CHARS = 300

    def __init__(self, repo_root: Path, max_tokens: int = 4_000) -> None:
        self.repo_root = repo_root.resolve()
        self.cache_dir = self.repo_root / ".supervisor" / "knowledge" / "facts"
        self.max_tokens = max_tokens

    def build(self, manifest: ContextManifest) -> FactBundle:
        source_hashes = self._source_hashes(manifest)
        cache_key = hashlib.sha256(
            json.dumps(
                {
                    "schema_version": self.FACT_SCHEMA_VERSION,
                    "source_hashes": source_hashes,
                    "writable_paths": manifest.writable_paths,
                    "max_tokens": self.max_tokens,
                },
                sort_keys=True,
            ).encode()
        ).hexdigest()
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

        facts = self._bounded(self._extract(manifest))
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        cached.write_text(
            json.dumps(
                {
                    "schema_version": self.FACT_SCHEMA_VERSION,
                    "facts": facts,
                    "source_hashes": source_hashes,
                },
                indent=2,
                sort_keys=True,
            )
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

    def _bounded(self, facts: dict[str, Any]) -> dict[str, Any]:
        """Trim low-priority inspection detail while preserving contracts and decisions."""
        maximum_chars = self.max_tokens * 4
        trimmable = ("contracts", "callers", "imports", "types", "signatures", "document_facts")
        while len(json.dumps(facts, sort_keys=True)) > maximum_chars:
            candidate: list[Any] | None = None
            for group_name in trimmable:
                group = facts.get(group_name)
                if not isinstance(group, dict):
                    continue
                lists = [value for value in group.values() if isinstance(value, list) and value]
                if lists:
                    candidate = max(lists, key=lambda value: len(json.dumps(value)))
                    break
            if candidate is None:
                raise ValueError("inspection facts cannot fit the configured token budget")
            candidate.pop()
        return facts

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
        contracts: dict[str, list[str]] = {}
        definitions: set[str] = set()

        for relative in manifest.included_files:
            path = self.repo_root / relative
            if path.suffix != ".py":
                continue
            try:
                tree = ast.parse(path.read_text(encoding="utf-8"))
            except (OSError, SyntaxError, UnicodeDecodeError):
                continue
            file_signatures, file_types, file_imports, file_contracts = self._python_facts(tree)
            group_limit = (
                self.MAX_TEST_FACTS_PER_GROUP
                if ContextBuilder._is_test_path(relative)
                else self.MAX_FACTS_PER_GROUP
            )
            if file_signatures:
                signatures[relative] = file_signatures[:group_limit]
                definitions.update(
                    item.split("(", 1)[0].rsplit(" ", 1)[-1] for item in file_signatures
                )
            if file_types:
                types[relative] = file_types[:group_limit]
            if file_imports:
                imports[relative] = file_imports[:group_limit]
            if file_contracts:
                contracts[relative] = file_contracts[:group_limit]

        decisions = DecisionCache(self.repo_root)
        active = decisions.active(self.repo_root)
        stale = decisions.stale(self.repo_root)
        project_decisions = load_project_decisions(self.repo_root).decisions
        return {
            "source_files": list(manifest.included_files),
            "excluded_files": list(manifest.excluded_files),
            "writable_paths": list(manifest.writable_paths),
            "inspected_read_only_files": list(manifest.read_only_files),
            "signatures": signatures,
            "types": types,
            "imports": imports,
            "contracts": contracts,
            "callers": self._callers(definitions),
            "relevant_tests": [
                path for path in manifest.included_files if ContextBuilder._is_test_path(path)
            ],
            "document_facts": self._document_facts(manifest.included_files),
            "settled_decisions": [
                {
                    "id": item.decision_id,
                    "decision": item.decision,
                    "why": item.rationale,
                    "section": item.section,
                    "source": PROJECT_DECISIONS_PATH,
                    "affected_paths": [],
                }
                for item in project_decisions
            ]
            + [
                {
                    "id": item.decision_id,
                    "decision": item.decision,
                    "why": item.why,
                    "section": item.scope,
                    "source": ".supervisor/knowledge/decisions.jsonl",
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
    def _python_facts(
        tree: ast.Module,
    ) -> tuple[list[str], list[str], list[str], list[str]]:
        signatures: list[str] = []
        types: list[str] = []
        imports: list[str] = []
        contracts: list[str] = []
        module_docstring = ast.get_docstring(tree, clean=True)
        if module_docstring:
            contracts.append(f"module: {module_docstring[: FactBundleBuilder.MAX_CONTRACT_CHARS]}")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
                returns = f" -> {ast.unparse(node.returns)}" if node.returns else ""
                signatures.append(f"{prefix} {node.name}({ast.unparse(node.args)}){returns}")
                docstring = ast.get_docstring(node, clean=True)
                if docstring:
                    contracts.append(
                        f"{node.name}: {docstring[: FactBundleBuilder.MAX_CONTRACT_CHARS]}"
                    )
            elif isinstance(node, ast.ClassDef):
                bases = ", ".join(ast.unparse(base) for base in node.bases)
                signatures.append(f"class {node.name}({bases})" if bases else f"class {node.name}")
                types.append(f"class {node.name}")
                docstring = ast.get_docstring(node, clean=True)
                if docstring:
                    contracts.append(
                        f"{node.name}: {docstring[: FactBundleBuilder.MAX_CONTRACT_CHARS]}"
                    )
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                types.append(f"{node.target.id}: {ast.unparse(node.annotation)}")
            elif isinstance(node, ast.TypeAlias):
                types.append(ast.unparse(node))
            elif isinstance(node, ast.Import):
                imports.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.append(f"{node.module}: " + ", ".join(alias.name for alias in node.names))
        return signatures, types, sorted(set(imports)), contracts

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
            if relative == PROJECT_DECISIONS_PATH:
                facts[relative] = load_project_decisions(self.repo_root).fact_lines()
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


class PlanningContextBuilder:
    """Build the only context supplied to planning and approval models."""

    def __init__(self, repo_root: Path, max_tokens: int = 6_000) -> None:
        self.repo_root = repo_root.resolve()
        self.max_tokens = max_tokens

    def build(
        self,
        *,
        task: str,
        spec_path: Path,
        allowed_paths: tuple[str, ...],
        facts: FactBundle,
    ) -> PlanningContext:
        plan = load_build_plan(self.repo_root)
        active = plan.stage(plan.current_stage)
        spec = spec_path.read_text(encoding="utf-8")
        relevance_text = "\n".join((task, spec, *allowed_paths))
        decisions = load_project_decisions(self.repo_root).relevant(relevance_text)
        code_facts = {
            key: facts.facts.get(key, {})
            for key in ("signatures", "types", "contracts", "imports", "callers")
        }
        packet: dict[str, Any] = {
            "task": task,
            "current_build_stage": {
                "id": active.stage_id,
                "title": active.title,
                "outcome": active.summary,
            },
            "relevant_build_plan": {
                "current_build_order": _selected_markdown_section(plan.text, "Current build order"),
                "not_yet": _selected_markdown_section(plan.text, "Not yet"),
            },
            "relevant_project_decisions": [
                {
                    "id": item.decision_id,
                    "section": item.section,
                    "decision": item.decision,
                    "rationale": item.rationale,
                }
                for item in decisions
            ],
            "relevant_spec": spec,
            "relevant_files": list(facts.facts.get("source_files", [])),
            "inspection_summary": {
                "code_facts": code_facts,
                "relevant_tests": facts.facts.get("relevant_tests", []),
                "settled_run_decisions": [
                    item
                    for item in facts.facts.get("settled_decisions", [])
                    if isinstance(item, dict) and item.get("source") != PROJECT_DECISIONS_PATH
                ],
                "stale_decisions": facts.facts.get("stale_decisions", []),
            },
        }
        content = json.dumps(packet, indent=2, sort_keys=True)
        if len(content) > self.max_tokens * 4:
            raise ValueError("planning context exceeds the configured token budget")
        return PlanningContext(approximate_tokens=max(1, len(content) // 4), content=content)


def _selected_markdown_section(text: str, heading: str) -> str:
    match = re.search(
        rf"^## {re.escape(heading)}\s*$\n(.*?)(?=^## |\Z)",
        text,
        flags=re.MULTILINE | re.DOTALL,
    )
    return match.group(1).strip() if match else ""
