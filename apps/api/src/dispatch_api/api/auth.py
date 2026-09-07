"""Authenticated caller context (docs/specs/access-control.md sections 3-4).

`Authorization: Bearer <token>` -> `CallerContext(organization_id, actor_id, credential_id)`.
This dependency is the ONLY source of an organization identifier anywhere in the API: routers
pass `caller.organization_id`/`caller.actor_id` into the repository and never read either from a
request body, path, or query (pinned by tests/api/test_access_control_tripwires.py).

Token format: "dsk_" + secrets.token_urlsafe(32) (256 bits from the standard-library CSPRNG).
Stored form: SHA-256 hex of the full token. A random 256-bit secret needs no salted password
KDF (there is no dictionary to attack); SHA-256 keeps the lookup an indexed equality followed by
a constant-time compare. No third-party crypto dependency.

Every authentication failure -- missing header, wrong scheme, empty token, wrong prefix, unknown
token, disabled token -- produces the identical 401 UNAUTHENTICATED envelope, so a response
never reveals whether a token or an organization exists. The token is never logged and never
appears in an error message.
"""

import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from .correlation import CORRELATION_ID_HEADER
from .dependencies import get_db_session
from .errors import unauthenticated
from .persistence.repository import find_api_credential_by_token_hash

TOKEN_PREFIX = "dsk_"
_TOKEN_RANDOM_BYTES = 32


@dataclass(frozen=True)
class CallerContext:
    organization_id: uuid.UUID
    actor_id: str
    credential_id: uuid.UUID


def generate_api_token() -> str:
    """Produces a new raw bearer token. Called only by the bootstrap CLI; the value is printed
    once and never persisted (only its hash is)."""
    return TOKEN_PREFIX + secrets.token_urlsafe(_TOKEN_RANDOM_BYTES)


def hash_api_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


_bearer = HTTPBearer(auto_error=False, description="API credential issued per organization")


def _request_correlation_id(request: Request) -> str:
    value = request.headers.get(CORRELATION_ID_HEADER)
    return value if value and value.strip() else str(uuid.uuid4())


def get_caller_context(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    session: Session = Depends(get_db_session),
) -> CallerContext:
    """FastAPI dependency. Raises the uniform 401 for every failure mode."""
    correlation_id = _request_correlation_id(request)
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise unauthenticated(correlation_id=correlation_id)
    token = credentials.credentials.strip()
    if not token or not token.startswith(TOKEN_PREFIX):
        raise unauthenticated(correlation_id=correlation_id)

    presented_hash = hash_api_token(token)
    row = find_api_credential_by_token_hash(session, presented_hash)
    if row is None or row.disabled_at is not None:
        raise unauthenticated(correlation_id=correlation_id)
    # Defense in depth: the indexed equality already matched; compare again in constant time so
    # no code path ever accepts on anything but an exact hash match.
    if not hmac.compare_digest(row.token_hash, presented_hash):
        raise unauthenticated(correlation_id=correlation_id)

    return CallerContext(
        organization_id=row.organization_id,
        actor_id=row.actor_id,
        credential_id=row.credential_id,
    )
