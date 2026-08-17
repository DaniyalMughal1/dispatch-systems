#!/usr/bin/env python3
"""
destructive-command-guard.py — PreToolUse hook for the Bash tool.

Purpose
-------
Block a small, explicit set of clearly destructive shell commands before
they run: broad/root-level `rm -rf`, force-pushing main/master, `git reset
--hard`, `--no-verify` on commit/push, and destructive SQL (DROP TABLE,
DROP DATABASE, TRUNCATE).

This is a best-effort advisory guard, not a security boundary. It inspects
the command as TEXT using a simple tokenizer (Python's stdlib `shlex`), not
a real shell parser. It does not execute Git, does not know the current
branch, and does not understand shell variables, aliases, or functions. A
command can be written in a way that evades this guard. It exists to catch
the plain, everyday phrasing of a genuinely destructive command — nothing
more.

Contract
--------
Reads a Claude Code PreToolUse hook payload as JSON on stdin:
  {"tool_name": "Bash", "tool_input": {"command": "..."}, ...}

Writes a JSON decision to stdout and always exits 0. The exit code is not
used to signal the decision — Claude Code reads permissionDecision from
the JSON body:

  allow -> {}
  deny  -> {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                    "permissionDecision": "deny",
                                    "permissionDecisionReason": "..."}}
  ask   -> same shape, permissionDecision "ask"  (used only when this hook
                                                    itself fails to run)

Fail-safe behavior: if the payload can't be read or parsed, or anything
inside this script raises, the decision is "ask" — never a silent allow.
An "ask" decision defers to the normal Claude Code permission prompt; it
does not claim the command is safe.
"""

import json
import re
import shlex
import sys

HOOK_TAG = "[dispatch-destructive-guard]"

# Standalone command-separator tokens shlex(punctuation_chars=True) emits.
SHELL_SEPARATORS = {";", "&&", "||", "&", "|", "(", ")", "\n"}

# Targets treated as "broad/root-level" for rm -rf purposes: the exact
# string a token must equal (after stripping a trailing slash) to count.
BROAD_RM_TARGETS = {"/", "/*", "~", "~/", ".", "..", "*", "./*", "$HOME", "${HOME}"}

# A single path segment directly under root, e.g. /Users, /etc, /home,
# /var, /System — an entire top-level system/user directory, not a
# scoped project subpath.
ROOT_LEVEL_DIR_RE = re.compile(r"^/[^/]+/?$")

GIT_MAIN_BRANCH_RE = re.compile(r"(^|:)(main|master)$")


def decision_allow():
    return {}


def decision_deny(reason: str):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"{HOOK_TAG} {reason}",
        }
    }


def decision_ask(reason: str):
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "ask",
            "permissionDecisionReason": f"{HOOK_TAG} {reason}",
        }
    }


def split_into_subcommands(command: str):
    """Best-effort tokenizer: splits `command` into a list of sub-command
    token lists, breaking on shell separators (;, &&, ||, &, |, (, )).
    Not a real shell parser — quoted strings are kept intact via shlex,
    but variable expansion, subshells, and obfuscation are not resolved."""
    lexer = shlex.shlex(command, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    tokens = list(lexer)

    subcommands = []
    current = []
    for tok in tokens:
        if tok in SHELL_SEPARATORS:
            if current:
                subcommands.append(current)
                current = []
        else:
            current.append(tok)
    if current:
        subcommands.append(current)

    # Strip a single leading `sudo` so `sudo rm -rf /` is inspected the
    # same as `rm -rf /`. Does not handle sudo's own flags (e.g. `sudo -u`).
    for sub in subcommands:
        if sub and sub[0] == "sudo" and len(sub) > 1:
            del sub[0]

    return subcommands


def is_broad_rm_target(path: str) -> bool:
    p = path.strip()
    if p in BROAD_RM_TARGETS:
        return True
    if ROOT_LEVEL_DIR_RE.match(p):
        return True
    return False


def check_rm(tokens):
    """rm with recursive+force flags targeting a broad/root-level path."""
    if not tokens or tokens[0] != "rm":
        return None

    has_recursive = False
    has_force = False
    paths = []

    for tok in tokens[1:]:
        if tok == "--recursive":
            has_recursive = True
        elif tok == "--force":
            has_force = True
        elif tok.startswith("--"):
            continue  # other long flags are irrelevant here
        elif tok.startswith("-") and len(tok) > 1:
            letters = tok[1:]
            if "r" in letters or "R" in letters:
                has_recursive = True
            if "f" in letters:
                has_force = True
        else:
            paths.append(tok)

    if has_recursive and has_force and any(is_broad_rm_target(p) for p in paths):
        broad = [p for p in paths if is_broad_rm_target(p)]
        return (
            f"Recursive, forced delete targeting a broad/root-level path "
            f"({', '.join(broad)}). Command: rm ... {' '.join(paths)}"
        )
    return None


def check_git_force_push_main(tokens):
    if len(tokens) < 2 or tokens[0] != "git" or tokens[1] != "push":
        return None

    force = any(
        t in ("--force", "-f", "--force-with-lease") or t.startswith("--force-with-lease=")
        for t in tokens
    )
    if not force:
        return None

    for t in tokens:
        if t in ("main", "master") or GIT_MAIN_BRANCH_RE.search(t):
            return (
                "Force-push targeting main/master explicitly named in the "
                "command. This can overwrite shared history."
            )
    return None


def check_git_reset_hard(tokens):
    if len(tokens) < 2 or tokens[0] != "git" or tokens[1] != "reset":
        return None
    if "--hard" in tokens:
        return "git reset --hard discards local changes and commits ahead of the target ref."
    return None


def check_git_no_verify(tokens):
    if len(tokens) < 2 or tokens[0] != "git":
        return None

    if tokens[1] == "commit" and ("--no-verify" in tokens or "-n" in tokens):
        return "git commit --no-verify bypasses commit hooks (e.g. the redact/secret-scan guard)."

    # push has no short flag for --no-verify; `-n` on push means --dry-run
    # (the opposite of dangerous) and must not be matched here.
    if tokens[1] == "push" and "--no-verify" in tokens:
        return "git push --no-verify bypasses pre-push hooks."

    return None


SUBCOMMAND_CHECKS = [
    check_rm,
    check_git_force_push_main,
    check_git_reset_hard,
    check_git_no_verify,
]

# Destructive SQL keywords, matched against the raw command string (not
# tokenized) since SQL text usually arrives as a quoted argument to a
# client like psql/mysql/sqlite3, inside a heredoc, or piped into one.
SQL_PATTERNS = [
    (re.compile(r"\bDROP\s+TABLE\b", re.IGNORECASE), "DROP TABLE"),
    (re.compile(r"\bDROP\s+DATABASE\b", re.IGNORECASE), "DROP DATABASE"),
    (re.compile(r"\bTRUNCATE\b(\s+TABLE)?", re.IGNORECASE), "TRUNCATE"),
]


def check_sql(command: str):
    for pattern, label in SQL_PATTERNS:
        if pattern.search(command):
            return f"Command contains destructive SQL ({label})."
    return None


def inspect(command: str):
    """Returns a block reason string, or None if nothing matched."""
    sql_reason = check_sql(command)
    if sql_reason:
        return sql_reason

    for tokens in split_into_subcommands(command):
        for check in SUBCOMMAND_CHECKS:
            reason = check(tokens)
            if reason:
                return reason

    return None


def main():
    try:
        raw = sys.stdin.read()
    except Exception as exc:
        print(json.dumps(decision_ask(f"Could not read hook input ({exc}).")))
        return

    if not raw.strip():
        print(json.dumps(decision_ask("Received empty hook input; cannot safety-check this command.")))
        return

    try:
        payload = json.loads(raw)
    except Exception as exc:
        print(json.dumps(decision_ask(f"Could not parse hook input as JSON ({exc}).")))
        return

    try:
        tool_input = payload.get("tool_input", {})
        if not isinstance(tool_input, dict) or "command" not in tool_input:
            # Not a Bash payload in the shape this hook expects.
            print(json.dumps(decision_ask("Bash payload missing a 'command' field; cannot safety-check it.")))
            return

        command = tool_input["command"]
        if not isinstance(command, str) or command.strip() == "":
            print(json.dumps(decision_allow()))
            return

        reason = inspect(command)
        if reason:
            print(json.dumps(decision_deny(reason)))
        else:
            print(json.dumps(decision_allow()))

    except Exception as exc:
        print(json.dumps(decision_ask(f"Internal error while safety-checking this command ({exc}).")))


if __name__ == "__main__":
    main()
