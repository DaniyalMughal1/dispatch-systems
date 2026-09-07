"""Tests for dispatch_api.services.replay (docs/specs/proposal-history.md section 4): exact
replay from a recorded snapshot, independent validation of the stored schedule, fail-closed
corrupt/inconsistent records, missing-leg detection, and provider-drift immunity.
"""

import uuid
from dataclasses import replace

import pytest

import sample_data
from dispatch_api.services.replay import (
    PersistedRecordInconsistentError,
    ReplayRecord,
    ReplayStatus,
    replay_proposal,
)
from dispatch_api.services.routing_snapshot import (
    RoutingSnapshot,
    RoutingSnapshotCorruptError,
    build_routing_snapshot,
    compute_routing_snapshot_fingerprint,
    record_travel,
)
from dispatch_api.services.scheduling import generate_schedule
from dispatch_api.services.types import GenerateScheduleResult, ScheduleCommand
from tests.fakes import FakeTravelTimeProvider


def _generate_with_snapshot(
    dataset_name: str, provider: FakeTravelTimeProvider
) -> tuple[GenerateScheduleResult, RoutingSnapshot, ReplayRecord]:
    dataset = sample_data.load_dataset(dataset_name)
    recorder = record_travel(provider)
    result = generate_schedule(ScheduleCommand(request=dataset.request), recorder)
    snapshot = recorder.snapshot()
    record = ReplayRecord(
        proposal_id=uuid.uuid4(),
        kind="generated",
        request=dataset.request,
        snapshot=snapshot,
        input_fingerprint=result.metadata.input_fingerprint,
        proposal_fingerprint=result.metadata.proposal_fingerprint,
        routing_snapshot_fingerprint=compute_routing_snapshot_fingerprint(snapshot),
        stored_schedule=result.schedule,
        stored_explanation=result.explanation,
    )
    return result, snapshot, record


@pytest.mark.parametrize("dataset_name", ["tiny", "normal", "wheelchair_heavy"])
def test_exact_replay_reproduces_the_recorded_proposal(dataset_name: str) -> None:
    provider = FakeTravelTimeProvider()
    result, snapshot, record = _generate_with_snapshot(dataset_name, provider)
    calls_after_generation = provider.call_count

    outcome = replay_proposal(record)

    assert outcome.status is ReplayStatus.REPRODUCED
    assert outcome.fingerprint_match
    assert outcome.replayed_proposal_fingerprint == result.metadata.proposal_fingerprint
    assert outcome.replayed_validation.valid
    assert outcome.stored_schedule_validation.valid
    assert outcome.stored_schedule_validation.violations == ()
    assert outcome.stored_metrics == outcome.replayed_metrics
    assert outcome.missing_legs == ()
    assert outcome.replayed_schedule == result.schedule
    # Replay consulted the snapshot only -- the original provider was never asked again.
    assert provider.call_count == calls_after_generation


def test_replay_is_immune_to_provider_drift() -> None:
    """The live provider can change its answers arbitrarily after generation; replay still
    reproduces the stored proposal from the stored snapshot."""
    _, _, record = _generate_with_snapshot("normal", FakeTravelTimeProvider())
    drifted = FakeTravelTimeProvider(duration_scale=1.7)
    fresh = generate_schedule(ScheduleCommand(request=record.request), drifted)
    assert fresh.metadata.input_fingerprint == record.input_fingerprint
    assert fresh.metadata.proposal_fingerprint != record.proposal_fingerprint

    outcome = replay_proposal(record)

    assert outcome.status is ReplayStatus.REPRODUCED
    assert outcome.replayed_proposal_fingerprint == record.proposal_fingerprint


def test_replay_reports_divergence_when_the_stored_snapshot_content_differs() -> None:
    """Same request, a snapshot whose durations differ from what the stored schedule was built
    from (its fingerprint recomputed so the record is internally consistent): the stored
    schedule no longer validates against it (HC12 travel-duration consistency) and/or the
    replayed fingerprint differs. Either way: DIVERGED, never silently 'reproduced'."""
    _, snapshot, record = _generate_with_snapshot("normal", FakeTravelTimeProvider())
    altered_legs = [
        replace(leg, duration_seconds=leg.duration_seconds * 3)
        if leg.available and leg.duration_seconds is not None
        else leg
        for leg in snapshot.legs
    ]
    altered = build_routing_snapshot(snapshot.provider, altered_legs)
    altered_record = replace(
        record,
        snapshot=altered,
        routing_snapshot_fingerprint=compute_routing_snapshot_fingerprint(altered),
    )

    outcome = replay_proposal(altered_record)

    assert outcome.status is ReplayStatus.DIVERGED
    assert not outcome.fingerprint_match or not outcome.stored_schedule_validation.valid
    assert outcome.stored_proposal_fingerprint == record.proposal_fingerprint


def test_replay_reports_missing_legs_as_divergence() -> None:
    _, snapshot, record = _generate_with_snapshot("tiny", FakeTravelTimeProvider())
    assert snapshot.leg_count >= 1
    truncated = build_routing_snapshot(snapshot.provider, snapshot.legs[1:])
    truncated_record = replace(
        record,
        snapshot=truncated,
        routing_snapshot_fingerprint=compute_routing_snapshot_fingerprint(truncated),
    )

    outcome = replay_proposal(truncated_record)

    assert outcome.status is ReplayStatus.DIVERGED
    assert snapshot.legs[0].key in outcome.missing_legs


def test_replay_fails_closed_on_a_corrupt_snapshot_fingerprint() -> None:
    _, _, record = _generate_with_snapshot("tiny", FakeTravelTimeProvider())
    corrupt = replace(record, routing_snapshot_fingerprint="0" * 64)
    with pytest.raises(RoutingSnapshotCorruptError):
        replay_proposal(corrupt)


def test_replay_fails_closed_on_an_inconsistent_input_fingerprint() -> None:
    _, _, record = _generate_with_snapshot("tiny", FakeTravelTimeProvider())
    inconsistent = replace(record, input_fingerprint="f" * 64)
    with pytest.raises(PersistedRecordInconsistentError):
        replay_proposal(inconsistent)


def test_replay_outcome_carries_the_proposal_identity() -> None:
    _, _, record = _generate_with_snapshot("tiny", FakeTravelTimeProvider())
    outcome = replay_proposal(record)
    assert outcome.proposal_id == record.proposal_id
    assert outcome.stored_proposal_fingerprint == record.proposal_fingerprint
