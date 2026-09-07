import { Badge } from "@/components/ui/Badge";
import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import type { ProposalSummaryDTO } from "@/lib/api/proposals";
import type { ApiErrorInfo, RequestStatus } from "@/types/workspace";

/** "Previous proposals" (docs/specs/proposal-history.md section 12): the bounded, newest-first
 * list the backend returns, rendered in the order returned -- never re-sorted, searched, or
 * filtered client-side. Every cell is a persisted fact from GET /v1/schedules. "Reopen" fetches
 * the exact stored proposal; it never regenerates. Not a dashboard: no charts, no analytics. */
export function ProposalHistory({
  history,
  truncated,
  status,
  error,
  inspectedProposalId,
  reopenStatus,
  reopenTargetId,
  onReopen,
  onRetry,
}: {
  history: ProposalSummaryDTO[] | null;
  truncated: boolean;
  status: RequestStatus;
  error: ApiErrorInfo | null;
  inspectedProposalId: string | null;
  reopenStatus: RequestStatus;
  reopenTargetId: string | null;
  onReopen: (proposalId: string) => void;
  onRetry: () => void;
}) {
  if (status === "error" && error) {
    return (
      <div className="flex flex-col gap-2 text-sm">
        <p className="text-danger-700">Previous proposals could not be loaded.</p>
        {error.correlationId ? (
          <p className="text-xs text-ink-500">
            Correlation ID: <span className="font-mono">{error.correlationId}</span>
          </p>
        ) : null}
        <div>
          <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
            Retry
          </Button>
        </div>
      </div>
    );
  }

  if (history === null) {
    return (
      <p className="flex items-center gap-2 text-sm text-ink-500">
        <Spinner /> Loading previous proposals…
      </p>
    );
  }

  if (history.length === 0) {
    return <p className="text-sm text-ink-500">No previous proposals yet.</p>;
  }

  return (
    <div className="flex flex-col gap-2">
      <Table caption="Previous proposals, newest first">
        <Thead>
          <Tr>
            <Th>Operating day</Th>
            <Th>Created</Th>
            <Th>Kind</Th>
            <Th>Scheduled</Th>
            <Th>Unresolved</Th>
            <Th>Approval</Th>
            <Th>Provider</Th>
            <Th>
              <span className="sr-only">Action</span>
            </Th>
          </Tr>
        </Thead>
        <Tbody>
          {history.map((row) => {
            const isCurrent = row.proposal_id === inspectedProposalId;
            const isOpening = reopenStatus === "loading" && reopenTargetId === row.proposal_id;
            return (
              <Tr key={row.proposal_id} data-proposal-id={row.proposal_id}>
                <Td>{row.operating_day}</Td>
                <Td>{new Date(row.created_at).toLocaleString()}</Td>
                <Td>
                  {row.kind === "generated" ? (
                    <Badge tone="accent">Generated</Badge>
                  ) : (
                    <Badge tone="accentOutline">Simulation</Badge>
                  )}
                </Td>
                <Td>{row.scheduled_count}</Td>
                <Td>{row.unscheduled_count}</Td>
                <Td>
                  {row.approval_status === "approved" ? (
                    <Badge tone="ok">Approved</Badge>
                  ) : (
                    <span className="text-xs text-ink-500">Not approved</span>
                  )}
                </Td>
                <Td className="text-xs text-ink-500">{row.provider_name ?? "—"}</Td>
                <Td>
                  {isCurrent ? (
                    <span className="text-xs font-medium text-ink-700">Current</span>
                  ) : (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={isOpening}
                      aria-label={`Reopen proposal ${row.proposal_id.slice(0, 8)}`}
                      onClick={() => onReopen(row.proposal_id)}
                    >
                      {isOpening ? <Spinner /> : null}
                      Reopen
                    </Button>
                  )}
                </Td>
              </Tr>
            );
          })}
        </Tbody>
      </Table>
      {status === "loading" ? <p className="text-xs text-ink-500">Refreshing…</p> : null}
      {truncated ? (
        <p className="text-xs text-ink-500">Showing the most recent proposals only.</p>
      ) : null}
    </div>
  );
}
