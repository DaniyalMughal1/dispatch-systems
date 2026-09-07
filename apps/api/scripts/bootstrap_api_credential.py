"""Operator CLI: create an organization (if it does not exist) and one API credential for it
(docs/specs/access-control.md sections 2-3, 7).

    uv run python scripts/bootstrap_api_credential.py --organization-name <name> --actor-id <label>

Prints ONE JSON object to stdout containing the raw bearer token. That is the only time the
token is ever visible: only its SHA-256 hash is persisted, nothing is logged, and no API ever
returns it. Store it in the consuming deployment's server-side secret configuration (for the
operator UI: the Next.js server's DISPATCH_API_BEARER_TOKEN), never in a browser or a repository.

To make pre-access-control history readable, bootstrap a credential for the designated legacy
organization: --organization-name legacy-development (created by migration 0006; this script
never creates a second legacy tenant).

Reads DISPATCH_DATABASE_URL (same resolution as the API); --database-url overrides it.
"""

import argparse
import json
import sys
import uuid

from dispatch_api.api.auth import generate_api_token, hash_api_token
from dispatch_api.api.persistence.repository import (
    get_organization_by_name,
    insert_api_credential,
    insert_organization,
)
from dispatch_api.api.persistence.session import build_engine, build_session_factory


def bootstrap(
    *, organization_name: str, actor_id: str, database_url: str | None = None
) -> dict[str, str]:
    """Returns the printable record. The raw token is returned to the caller exactly once."""
    name = organization_name.strip()
    actor = actor_id.strip()
    if not name or not actor:
        raise ValueError("organization name and actor id must be non-blank")
    engine = build_engine(database_url)
    session = build_session_factory(engine)()
    try:
        organization = get_organization_by_name(session, name)
        created_organization = organization is None
        if organization is None:
            organization = insert_organization(session, organization_id=uuid.uuid4(), name=name)
        token = generate_api_token()
        credential = insert_api_credential(
            session,
            credential_id=uuid.uuid4(),
            organization_id=organization.organization_id,
            token_hash=hash_api_token(token),
            actor_id=actor,
        )
        session.commit()
        return {
            "organization_id": str(organization.organization_id),
            "organization_name": organization.name,
            "organization_created": "true" if created_organization else "false",
            "credential_id": str(credential.credential_id),
            "actor_id": credential.actor_id,
            "token": token,
        }
    finally:
        session.close()
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--organization-name", required=True)
    parser.add_argument("--actor-id", required=True, help="attributable actor label")
    parser.add_argument(
        "--database-url", default=None, help="overrides DISPATCH_DATABASE_URL for this run"
    )
    args = parser.parse_args(argv)
    record = bootstrap(
        organization_name=args.organization_name,
        actor_id=args.actor_id,
        database_url=args.database_url,
    )
    print(json.dumps(record, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
