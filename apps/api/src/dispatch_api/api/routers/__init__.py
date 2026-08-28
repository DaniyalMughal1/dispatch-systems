"""HTTP route handlers (docs/specs/scheduling-api.md section 2).

Each handler calls exactly one dispatch_api.services function (or nothing, for /healthz) and
never imports dispatch_api.optimizer/independent_validator/explanations directly -- enforced by
tests/api/test_controller_boundary_tripwire.py.
"""
