"""Static architecture tripwires for organization isolation (docs/specs/access-control.md
section 14). Mirrors tests/api/test_controller_boundary_tripwire.py's AST approach so future code
cannot accidentally query without organization scope, persist without the caller's organization,
or trust an organization identifier supplied by a request.
"""

import ast
from pathlib import Path

_API_ROOT = Path(__file__).resolve().parents[2] / "src" / "dispatch_api" / "api"
_ROUTERS = _API_ROOT / "routers"
_REPOSITORY = _API_ROOT / "persistence" / "repository.py"
_DTOS = _API_ROOT / "dto"

# The two lookups that ARE the authentication boundary: they turn a presented secret or an
# operator-supplied name into an organization, so they cannot themselves take one.
_AUTH_BOUNDARY_READS = {"find_api_credential_by_token_hash", "get_organization_by_name"}

# Router calls whose organization must be the caller's, literally.
_ORG_STAMPED_WRITES = {
    "insert_proposal",
    "insert_audit_event",
    "upsert_scheduling_request",
    "claim_idempotency_key",
    "settle_idempotency_key",
    "get_settled_idempotency_record",
}


def _route_functions(tree: ast.Module) -> list[ast.FunctionDef | ast.AsyncFunctionDef]:
    found: list[ast.FunctionDef | ast.AsyncFunctionDef] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in node.decorator_list:
                if (
                    isinstance(decorator, ast.Call)
                    and isinstance(decorator.func, ast.Attribute)
                    and decorator.func.attr in {"get", "post", "put", "patch", "delete"}
                ):
                    found.append(node)
    return found


def _depends_on_caller(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    for default in fn.args.defaults + fn.args.kw_defaults:
        if (
            isinstance(default, ast.Call)
            and isinstance(default.func, ast.Name)
            and default.func.id == "Depends"
            and default.args
            and isinstance(default.args[0], ast.Name)
            and default.args[0].id == "get_caller_context"
        ):
            return True
    return False


def test_every_route_except_healthz_requires_the_caller_context() -> None:
    violations: list[str] = []
    for path in sorted(_ROUTERS.glob("*.py")):
        tree = ast.parse(path.read_text())
        for fn in _route_functions(tree):
            if path.name == "health.py":
                assert not _depends_on_caller(fn), "/healthz must stay anonymous liveness"
                continue
            if not _depends_on_caller(fn):
                violations.append(f"{path.name}:{fn.name}")
    assert violations == [], f"routes without Depends(get_caller_context): {violations}"


def test_routers_never_touch_the_session_directly() -> None:
    """All database access goes through the repository, where organization scope lives."""
    forbidden_attrs = {"get", "query", "execute", "scalars", "scalar"}
    violations: list[str] = []
    for path in sorted(_ROUTERS.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "session"
                and node.func.attr in forbidden_attrs
            ):
                violations.append(f"{path.name}:{node.lineno} session.{node.func.attr}(...)")
            if isinstance(node, ast.ImportFrom) and node.module == "sqlalchemy":
                names = {alias.name for alias in node.names}
                if names & {"select", "update", "delete", "text"}:
                    violations.append(f"{path.name}: imports {sorted(names)} from sqlalchemy")
    assert violations == [], violations


def test_every_repository_read_takes_an_organization() -> None:
    tree = ast.parse(_REPOSITORY.read_text())
    violations: list[str] = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        if not node.name.startswith(("get_", "list_", "find_", "claim_", "settle_")):
            continue
        if node.name in _AUTH_BOUNDARY_READS:
            continue
        params = {a.arg for a in node.args.args + node.args.kwonlyargs}
        if "organization_id" not in params:
            violations.append(node.name)
    assert violations == [], f"repository reads without organization_id: {violations}"


def test_no_dto_or_route_parameter_accepts_an_organization_or_actor() -> None:
    violations: list[str] = []
    for path in sorted(_DTOS.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id in {"organization_id", "actor_id", "credential_id"}:
                    violations.append(f"dto/{path.name}:{node.lineno} {node.target.id}")
    for path in sorted(_ROUTERS.glob("*.py")):
        tree = ast.parse(path.read_text())
        for fn in _route_functions(tree):
            for arg in fn.args.args + fn.args.kwonlyargs:
                if arg.arg in {"organization_id", "actor_id", "credential_id"}:
                    violations.append(f"{path.name}:{fn.name} parameter {arg.arg}")
        source = path.read_text()
        for needle in ("body.organization_id", "body.actor_id", "request.query_params"):
            if needle in source:
                violations.append(f"{path.name} reads {needle}")
    assert violations == [], violations


def test_router_writes_pass_the_callers_organization_literally() -> None:
    """Every organization-stamped repository call in a router passes
    organization_id=caller.organization_id -- an attribute of the injected CallerContext,
    never a value derived from the request."""
    violations: list[str] = []
    for path in sorted(_ROUTERS.glob("*.py")):
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if not (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in _ORG_STAMPED_WRITES
            ):
                continue
            keyword = next((k for k in node.keywords if k.arg == "organization_id"), None)
            if keyword is None:
                violations.append(
                    f"{path.name}:{node.lineno} {node.func.id} lacks organization_id="
                )
                continue
            value = keyword.value
            ok = (
                isinstance(value, ast.Attribute)
                and value.attr == "organization_id"
                and isinstance(value.value, ast.Name)
                and value.value.id == "caller"
            )
            if not ok:
                violations.append(
                    f"{path.name}:{node.lineno} {node.func.id} organization_id is not "
                    "caller.organization_id"
                )
    assert violations == [], violations


def test_the_auth_module_never_logs_or_echoes_the_token() -> None:
    source = (_API_ROOT / "auth.py").read_text()
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"info", "debug", "warning", "error", "exception", "print"}:
                raise AssertionError(f"auth.py logs at line {node.lineno}")
    assert "logging" not in source
    assert "print(" not in source
