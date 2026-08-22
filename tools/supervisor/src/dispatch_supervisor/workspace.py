"""Safe repository operations owned by the supervisor, never by a model."""

from __future__ import annotations

import os
import re
import signal
import subprocess
import time
from pathlib import Path, PurePosixPath

from dispatch_supervisor.models import GateCommand, GateResult
from dispatch_supervisor.policy import AllowedPathPolicy, PublicApiDetector

PATCH_PATH_PATTERN = re.compile(r"^(?:\+\+\+|---) (?:[ab]/)?([^\t\n]+)", re.MULTILINE)


class WorkspaceError(RuntimeError):
    pass


class Workspace:
    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root.resolve()

    def require_clean(self) -> None:
        result = self._git("status", "--porcelain")
        if result.stdout.strip():
            raise WorkspaceError("working tree must be clean before starting a supervisor run")

    def head(self) -> str:
        return self._git("rev-parse", "HEAD").stdout.strip()

    def changed_paths(self, baseline: str) -> tuple[str, ...]:
        output = self._git("diff", "--name-only", baseline, "--").stdout
        return tuple(line for line in output.splitlines() if line)

    def diff(self, baseline: str) -> str:
        return self._git("diff", "--no-ext-diff", "--unified=80", baseline, "--").stdout

    def patch_paths(self, patch: str) -> tuple[str, ...]:
        paths: list[str] = []
        for raw_path in PATCH_PATH_PATTERN.findall(patch):
            if raw_path == "/dev/null":
                continue
            normalized = str(PurePosixPath(raw_path))
            if normalized.startswith("../") or normalized.startswith("/"):
                raise WorkspaceError(f"unsafe patch path: {raw_path}")
            paths.append(normalized)
        if not paths:
            raise WorkspaceError("model response did not contain a unified diff")
        return tuple(dict.fromkeys(paths))

    def validate_patch(self, patch: str, allowed_paths: tuple[str, ...]) -> tuple[str, ...]:
        if "GIT binary patch" in patch or "Binary files" in patch:
            raise WorkspaceError("binary patches are not allowed")
        if re.search(r"^(?:new file mode|new mode) 120000$", patch, re.MULTILINE):
            raise WorkspaceError("symbolic-link patches are not allowed")
        paths = self.patch_paths(patch)
        for path in paths:
            candidate = self.repo_root / path
            for checked in (candidate, *candidate.parents):
                if checked == self.repo_root.parent:
                    break
                if checked.is_symlink():
                    raise WorkspaceError(f"patch path traverses a symbolic link: {path}")
        rejected = AllowedPathPolicy(allowed_paths).rejected(paths)
        if rejected:
            raise WorkspaceError(
                "patch touches paths outside the approved scope: " + ", ".join(rejected)
            )
        check = subprocess.run(
            ["git", "apply", "--check", "--whitespace=error-all", "-"],
            cwd=self.repo_root,
            input=patch,
            capture_output=True,
            text=True,
            check=False,
        )
        if check.returncode != 0:
            raise WorkspaceError(f"patch failed git apply --check: {check.stderr.strip()}")
        return paths

    def apply_patch(self, patch: str, allowed_paths: tuple[str, ...]) -> tuple[str, ...]:
        paths = self.validate_patch(patch, allowed_paths)
        result = subprocess.run(
            ["git", "apply", "--whitespace=error-all", "-"],
            cwd=self.repo_root,
            input=patch,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise WorkspaceError(f"git apply failed: {result.stderr.strip()}")
        return paths

    def run_gate(self, gate: GateCommand) -> GateResult:
        start = time.monotonic()
        process = subprocess.Popen(
            gate.command,
            cwd=self.repo_root / gate.cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=True,
        )
        try:
            output, _ = process.communicate(timeout=gate.timeout_seconds)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                output, _ = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                output, _ = process.communicate()
            output += f"\nTimed out after {gate.timeout_seconds} seconds."
            return_code = 124
        else:
            return_code = process.returncode
        return GateResult(
            name=gate.name,
            passed=return_code == 0,
            return_code=return_code,
            output=output[-20_000:],
            duration_seconds=round(time.monotonic() - start, 3),
        )

    def public_api_changed(self, baseline: str, changed_paths: tuple[str, ...]) -> bool:
        detector = PublicApiDetector()
        for path in changed_paths:
            if not path.endswith(".py") or "/tests/" in f"/{path}":
                continue
            before = self.file_at_revision(baseline, path)
            after_path = self.repo_root / path
            after = after_path.read_text(encoding="utf-8") if after_path.exists() else ""
            if detector.changed(before, after):
                return True
        return False

    def file_at_revision(self, revision: str, path: str) -> str:
        result = subprocess.run(
            ["git", "show", f"{revision}:{path}"],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout if result.returncode == 0 else ""

    def commit(self, paths: tuple[str, ...], message: str) -> str:
        if not paths:
            raise WorkspaceError("refusing to create an empty commit")
        self._git("add", "--", *paths)
        self._git("commit", "-m", message)
        return self.head()

    def _git(self, *arguments: str) -> subprocess.CompletedProcess[str]:
        result = subprocess.run(
            ["git", *arguments],
            cwd=self.repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise WorkspaceError(result.stderr.strip() or result.stdout.strip())
        return result
