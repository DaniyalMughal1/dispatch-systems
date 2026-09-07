"""The single designated organization that owns every row persisted before access control
existed (docs/specs/access-control.md section 7).

Migration 0006 inserts this organization and assigns all pre-existing scheduling requests,
proposals, idempotency records, and audit events to it. Exactly one legacy tenant is ever
created -- historical data is never split into fabricated organizations. No credential is
created for it by the migration; an operator bootstraps one deliberately with
scripts/bootstrap_api_credential.py when the legacy history should become readable.
"""

import uuid

LEGACY_ORGANIZATION_ID = uuid.UUID("11111111-1111-4111-8111-111111111111")
LEGACY_ORGANIZATION_NAME = "legacy-development"
