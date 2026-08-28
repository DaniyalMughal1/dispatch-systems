"""Environment-based configuration for the production Google Routes travel-time provider.

Fails loudly at provider construction time if the required API key is missing -- never falls
back to a fake or silent provider (CLAUDE.md §13). See docs/specs/travel-provider.md decision
D4.
"""

import os
from dataclasses import dataclass

API_KEY_ENV_VAR = "DISPATCH_GOOGLE_ROUTES_API_KEY"
TIMEOUT_ENV_VAR = "DISPATCH_TRAVEL_PROVIDER_TIMEOUT_SECONDS"
CACHE_TTL_ENV_VAR = "DISPATCH_TRAVEL_PROVIDER_CACHE_TTL_SECONDS"
NEGATIVE_CACHE_TTL_ENV_VAR = "DISPATCH_TRAVEL_PROVIDER_NEGATIVE_CACHE_TTL_SECONDS"
MAX_OPERATION_SECONDS_ENV_VAR = "DISPATCH_TRAVEL_PROVIDER_MAX_OPERATION_SECONDS"

_DEFAULT_TIMEOUT_SECONDS = 10.0
_DEFAULT_CACHE_TTL_SECONDS = 86400.0
_DEFAULT_NEGATIVE_CACHE_TTL_SECONDS = 300.0
_DEFAULT_MAX_OPERATION_SECONDS = 120.0


class MissingApiKeyError(RuntimeError):
    """Raised at provider construction time when the required API key env var is unset."""

    def __init__(self, env_var: str) -> None:
        super().__init__(
            f"{env_var} is not set. GoogleRoutesTravelTimeProvider requires a real API key; "
            "it never falls back to a fake or silent provider."
        )


@dataclass(frozen=True)
class GoogleRoutesConfig:
    api_key: str
    timeout_seconds: float
    cache_ttl_seconds: float
    negative_cache_ttl_seconds: float
    max_operation_seconds: float


def load_config() -> GoogleRoutesConfig:
    """Read configuration from the environment. Raises MissingApiKeyError immediately if
    API_KEY_ENV_VAR is unset -- never deferred to first request."""
    api_key = os.environ.get(API_KEY_ENV_VAR)
    if not api_key:
        raise MissingApiKeyError(API_KEY_ENV_VAR)
    return GoogleRoutesConfig(
        api_key=api_key,
        timeout_seconds=float(os.environ.get(TIMEOUT_ENV_VAR, _DEFAULT_TIMEOUT_SECONDS)),
        cache_ttl_seconds=float(os.environ.get(CACHE_TTL_ENV_VAR, _DEFAULT_CACHE_TTL_SECONDS)),
        negative_cache_ttl_seconds=float(
            os.environ.get(NEGATIVE_CACHE_TTL_ENV_VAR, _DEFAULT_NEGATIVE_CACHE_TTL_SECONDS)
        ),
        max_operation_seconds=float(
            os.environ.get(MAX_OPERATION_SECONDS_ENV_VAR, _DEFAULT_MAX_OPERATION_SECONDS)
        ),
    )
