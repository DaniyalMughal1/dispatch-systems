"""Developer CLI: historically replay one persisted proposal from its stored routing snapshot
(docs/specs/proposal-history.md section 4, decision D7).

    uv run python scripts/replay_proposal.py <proposal_id> --organization-id <organization_id>

Reads DISPATCH_DATABASE_URL (same resolution as the API). The organization is explicit and
required (docs/specs/access-control.md section 13): the loader is organization-scoped, so a
proposal owned by another organization is reported as PROPOSAL_NOT_FOUND, never replayed.
Prints one JSON object. Exit codes:

    0  REPRODUCED -- the current implementation reproduces the stored proposal from the
                     stored inputs, and the stored schedule independently validates.
    1  DIVERGED   -- see fingerprint_match / stored_schedule_validation / missing_legs.
    2  cannot replay: PROPOSAL_NOT_FOUND, ROUTING_SNAPSHOT_UNAVAILABLE (pre-migration
       proposal, decision D5), ROUTING_SNAPSHOT_CORRUPT, or PERSISTED_RECORD_INCONSISTENT.

Never calls a live travel provider: the only provider constructed anywhere on this path is the
snapshot-backed one, and this script imports nothing from dispatch_api.production_travel.
Persists nothing.
"""

import argparse
import json
import sys
import uuid
from dataclasses import asdict

from dispatch_api.api.persistence.session import build_engine, build_session_factory
from dispatch_api.api.replay import (
    ProposalNotFoundError,
    RoutingSnapshotUnavailableError,
    load_replay_record,
)
from dispatch_api.services.replay import (
    PersistedRecordInconsistentError,
    ReplayOutcome,
    ReplayStatus,
    replay_proposal,
)
from dispatch_api.services.routing_snapshot import RoutingSnapshotCorruptError


def _outcome_json(outcome: ReplayOutcome) -> dict[str, object]:
    return {
        "status": outcome.status.value.upper(),
        "proposal_id": str(outcome.proposal_id),
        "stored_proposal_fingerprint": outcome.stored_proposal_fingerprint,
        "replayed_proposal_fingerprint": outcome.replayed_proposal_fingerprint,
        "fingerprint_match": outcome.fingerprint_match,
        "replayed_validation_valid": outcome.replayed_validation.valid,
        "stored_schedule_validation": {
            "valid": outcome.stored_schedule_validation.valid,
            "violation_count": len(outcome.stored_schedule_validation.violations),
        },
        "stored_metrics": asdict(outcome.stored_metrics),
        "replayed_metrics": asdict(outcome.replayed_metrics),
        "missing_legs": [list(key) for key in outcome.missing_legs],
        "replayed_assignment_count": len(outcome.replayed_schedule.assignments),
        "replayed_exception_count": len(outcome.replayed_schedule.exceptions),
    }


def run(
    proposal_id: uuid.UUID, organization_id: uuid.UUID, database_url: str | None = None
) -> tuple[int, dict[str, object]]:
    engine = build_engine(database_url)
    session = build_session_factory(engine)()
    try:
        try:
            record = load_replay_record(
                session, organization_id=organization_id, proposal_id=proposal_id
            )
        except ProposalNotFoundError:
            return 2, {"status": "PROPOSAL_NOT_FOUND", "proposal_id": str(proposal_id)}
        except RoutingSnapshotUnavailableError:
            return 2, {
                "status": "ROUTING_SNAPSHOT_UNAVAILABLE",
                "proposal_id": str(proposal_id),
                "detail": "no persisted routing snapshot; replay refused, no live provider used",
            }
        except RoutingSnapshotCorruptError as exc:
            return 2, {
                "status": "ROUTING_SNAPSHOT_CORRUPT",
                "proposal_id": str(proposal_id),
                "detail": str(exc),
            }
    finally:
        session.close()
        engine.dispose()

    try:
        outcome = replay_proposal(record)
    except RoutingSnapshotCorruptError as exc:
        return 2, {
            "status": "ROUTING_SNAPSHOT_CORRUPT",
            "proposal_id": str(proposal_id),
            "detail": str(exc),
        }
    except PersistedRecordInconsistentError as exc:
        return 2, {
            "status": "PERSISTED_RECORD_INCONSISTENT",
            "proposal_id": str(proposal_id),
            "detail": str(exc),
        }
    return (0 if outcome.status is ReplayStatus.REPRODUCED else 1), _outcome_json(outcome)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("proposal_id", type=uuid.UUID)
    parser.add_argument(
        "--organization-id",
        type=uuid.UUID,
        required=True,
        help="the organization that owns the proposal; a foreign proposal is PROPOSAL_NOT_FOUND",
    )
    parser.add_argument(
        "--database-url", default=None, help="overrides DISPATCH_DATABASE_URL for this run"
    )
    args = parser.parse_args(argv)
    code, payload = run(args.proposal_id, args.organization_id, args.database_url)
    print(json.dumps(payload, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    sys.exit(main())
