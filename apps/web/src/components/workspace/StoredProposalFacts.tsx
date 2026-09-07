import type { ProposalDetailResponseDTO } from "@/lib/api/proposals";

function minutes(seconds: number): string {
  return `${Math.round(seconds / 60)}m`;
}

/** Persisted facts about a reopened proposal that the freshly-generated view never had
 * (docs/specs/proposal-history.md section 12): when it was stored, its derived metrics, its
 * routing-snapshot summary (never individual legs), its override lineage, and its export
 * relationship. Every value is read from the GET response -- nothing recomputed. A proposal
 * stored before routing snapshots existed says so neutrally; it is historical, not corrupt. */
export function StoredProposalFacts({ detail }: { detail: ProposalDetailResponseDTO }) {
  const { metrics, routing_snapshot: snapshot, lineage, exports } = detail;
  const lastExport = exports.length > 0 ? exports[exports.length - 1] : null;

  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-1 rounded-md border border-ink-300 p-3 text-xs text-ink-500 sm:grid-cols-2">
      <div>
        <dt className="font-medium text-ink-700">Stored proposal</dt>
        <dd>
          Created {new Date(detail.created_at).toLocaleString()} · operating day {detail.operating_day}
          {detail.validation.validated_at_generation ? " · independently validated at generation" : null}
        </dd>
      </div>
      <div>
        <dt className="font-medium text-ink-700">Metrics</dt>
        <dd>
          {metrics.scheduled_count} scheduled · {metrics.unscheduled_count} unresolved ·{" "}
          {metrics.total_trip_count} total
          {metrics.late_trip_count > 0
            ? ` · ${metrics.late_trip_count} late (${minutes(metrics.total_appointment_lateness_seconds)} total lateness)`
            : " · no appointment lateness"}
        </dd>
      </div>
      <div>
        <dt className="font-medium text-ink-700">Routing</dt>
        <dd>
          {snapshot ? (
            <>
              {snapshot.provider_name} {snapshot.provider_version} ({snapshot.routing_mode}) ·{" "}
              {snapshot.leg_count} legs
              {snapshot.unavailable_leg_count > 0 ? `, ${snapshot.unavailable_leg_count} unavailable` : ""}
            </>
          ) : (
            "Historical routing snapshot unavailable"
          )}
        </dd>
      </div>
      {lineage ? (
        <div>
          <dt className="font-medium text-ink-700">Lineage</dt>
          <dd>
            Derived by manual override from proposal{" "}
            <span className="font-mono">{lineage.baseline_proposal_id.slice(0, 8)}…</span>
          </dd>
        </div>
      ) : null}
      {lastExport ? (
        <div>
          <dt className="font-medium text-ink-700">Exports</dt>
          <dd>
            Exported {exports.length} time{exports.length === 1 ? "" : "s"} · last{" "}
            {new Date(lastExport.generated_at).toLocaleString()}
          </dd>
        </div>
      ) : null}
    </dl>
  );
}
