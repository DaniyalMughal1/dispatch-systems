"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { ApprovalResponseDTO, ApproveProposalRequestDTO } from "@/lib/api/approval";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";
import type { RequestStatus } from "@/types/workspace";

function truncate(value: string, length = 12): string {
  return value.length > length ? `${value.slice(0, length)}…` : value;
}

/** "Approve this proposal" -- a deliberate two-step confirmation, never a single click
 * (docs/specs/approval-workflow.md section 13). Proves only that a human explicitly approved this
 * exact, already-computed proposal -- never "Executed"/"Dispatched"/"Live"/"Sent" language, since
 * approval is not execution and no execution capability exists. Available for both generated and
 * simulated proposals (section 7); a simulated proposal keeps its "Simulation — not executed"
 * badge after approval. */
export function ApprovalPanel({
  proposal,
  approval,
  status,
  onSubmit,
}: {
  proposal: ScheduleProposalResponseDTO;
  approval: ApprovalResponseDTO | null;
  status: RequestStatus;
  onSubmit: (proposalId: string, request: ApproveProposalRequestDTO, idempotencyKey: string) => void;
}) {
  const [confirming, setConfirming] = useState(false);
  const [note, setNote] = useState("");

  // One idempotency key per distinct approval confirmation (docs/specs/approval-workflow.md
  // section 13): stable across re-renders/retries of the same confirmation, replaced only when
  // the operator edits the note or inspects a different proposal. Generated in an effect, not
  // during render (crypto.randomUUID() is impure).
  const commandSignature = JSON.stringify({ proposalId: proposal.proposal_id, note });
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null);
  const previousSignature = useRef<string | null>(null);
  useEffect(() => {
    if (previousSignature.current !== commandSignature) {
      previousSignature.current = commandSignature;
      setIdempotencyKey(crypto.randomUUID());
    }
  }, [commandSignature]);

  if (approval) {
    return (
      <div className="rounded-md border border-ok-700 bg-ok-100 p-3 text-sm text-ok-700">
        <p className="font-semibold">Approved</p>
        <p className="mt-1 text-xs">
          Approved at {new Date(approval.approved_at).toLocaleString()}
          {approval.note ? <> — “{approval.note}”</> : null}
        </p>
        <p className="mt-1 text-xs">
          Applies only to this exact proposal. A different or regenerated proposal needs its own
          approval.
        </p>
      </div>
    );
  }

  if (!confirming) {
    return (
      <Button type="button" variant="secondary" onClick={() => setConfirming(true)}>
        Approve this proposal
      </Button>
    );
  }

  return (
    <div className="flex flex-col gap-3 rounded-md border border-ink-300 p-3">
      <h4 className="text-sm font-semibold text-ink-900">Confirm approval</h4>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs text-ink-500 sm:grid-cols-4">
        <div>
          <dt className="font-medium text-ink-700">Proposal ID</dt>
          <dd className="font-mono">{truncate(proposal.proposal_id, 8)}…</dd>
        </div>
        <div>
          <dt className="font-medium text-ink-700">Kind</dt>
          <dd>{proposal.kind === "generated" ? "Generated" : "Simulation"}</dd>
        </div>
        <div>
          <dt className="font-medium text-ink-700">Proposal fingerprint</dt>
          <dd className="font-mono">{truncate(proposal.metadata.proposal_fingerprint)}</dd>
        </div>
        <div>
          <dt className="font-medium text-ink-700">Input fingerprint</dt>
          <dd className="font-mono">{truncate(proposal.metadata.input_fingerprint)}</dd>
        </div>
      </dl>
      <p className="text-xs text-ink-500">
        This approval applies only to this exact proposal, identified by the fingerprints above. A
        different or future-regenerated proposal will require its own new approval.
      </p>

      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">Reason (optional)</span>
        <input
          type="text"
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={note}
          onChange={(event) => setNote(event.target.value)}
        />
      </label>

      <div className="flex gap-2">
        <Button
          type="button"
          disabled={!idempotencyKey || status === "loading"}
          onClick={() => {
            if (!idempotencyKey) return;
            onSubmit(
              proposal.proposal_id,
              {
                expected_proposal_fingerprint: proposal.metadata.proposal_fingerprint,
                expected_input_fingerprint: proposal.metadata.input_fingerprint,
                note: note || null,
              },
              idempotencyKey,
            );
          }}
        >
          {status === "loading" ? <Spinner /> : null}
          Confirm approval
        </Button>
        <Button type="button" variant="secondary" onClick={() => setConfirming(false)}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
