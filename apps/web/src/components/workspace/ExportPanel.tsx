"use client";

import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { ExportRequestDTO } from "@/lib/api/exports";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";
import type { RequestStatus } from "@/types/workspace";

const ROUTING_CAVEAT_TEXT =
  "Approved proposal. Current routing conditions have not been independently revalidated for execution.";

/** "Export" -- only ever rendered by the caller when this exact proposal is known-approved
 * (docs/specs/exports.md section 20); the backend remains authoritative and enforces the same
 * gate independently, regardless of frontend state staleness. One click, no two-step
 * confirmation -- unlike ApprovalPanel, an export has no durable side effect an operator would
 * want to undo or double-check first; it is a download action. Never uses "Execute"/"Dispatch"/
 * "Send"/"Publish Live" language. Does not re-render the proposal's kind ("Generated"/
 * "Simulation") -- the already-visible ProposalBadge next to it is the one source of truth for
 * that fact; duplicating it here would just be a second place for it to go stale. */
export function ExportPanel({
  proposal,
  status,
  onSubmit,
}: {
  proposal: ScheduleProposalResponseDTO;
  status: RequestStatus;
  onSubmit: (proposalId: string, request: ExportRequestDTO, idempotencyKey: string) => void;
}) {
  // One idempotency key per distinct proposal being exported -- stable across a retry of the
  // same submission, replaced only when the proposal being exported changes (same
  // useEffect/useRef command-signature pattern as ApprovalPanel.tsx; crypto.randomUUID() is
  // impure and cannot run during render).
  const commandSignature = proposal.proposal_id;
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null);
  const previousSignature = useRef<string | null>(null);
  useEffect(() => {
    if (previousSignature.current !== commandSignature) {
      previousSignature.current = commandSignature;
      setIdempotencyKey(crypto.randomUUID());
    }
  }, [commandSignature]);

  return (
    <div className="flex flex-col gap-2 rounded-md border border-ink-300 p-3">
      <div className="flex items-center gap-3">
        <Button
          type="button"
          variant="secondary"
          disabled={!idempotencyKey || status === "loading"}
          onClick={() => {
            if (!idempotencyKey) return;
            onSubmit(
              proposal.proposal_id,
              {
                expected_proposal_fingerprint: proposal.metadata.proposal_fingerprint,
                expected_input_fingerprint: proposal.metadata.input_fingerprint,
              },
              idempotencyKey,
            );
          }}
        >
          {status === "loading" ? <Spinner /> : null}
          Export
        </Button>
      </div>
      <p className="text-xs text-ink-500">{ROUTING_CAVEAT_TEXT}</p>
    </div>
  );
}
