"""Scheduling API -- the api build-plan stage (docs/specs/scheduling-api.md).

Thin FastAPI HTTP layer over the already-approved dispatch_api.services capabilities. Never
imports dispatch_api.optimizer, dispatch_api.independent_validator, or dispatch_api.explanations
directly -- enforced by tests/api/test_controller_boundary_tripwire.py.
"""

from .app import create_app

__all__ = ["create_app"]
