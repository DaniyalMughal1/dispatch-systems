import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ExportPanel } from "@/components/workspace/ExportPanel";

import { proposal } from "../fixtures";

describe("ExportPanel (docs/specs/exports.md section 20)", () => {
  it("submits the exact expected fingerprints on click, no confirmation step", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    const testProposal = proposal();
    render(<ExportPanel proposal={testProposal} status="idle" onSubmit={onSubmit} />);

    await user.click(screen.getByRole("button", { name: /^export$/i }));

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const [proposalId, request, idempotencyKey] = onSubmit.mock.calls[0]!;
    expect(proposalId).toBe(testProposal.proposal_id);
    expect(request).toEqual({
      expected_proposal_fingerprint: testProposal.metadata.proposal_fingerprint,
      expected_input_fingerprint: testProposal.metadata.input_fingerprint,
    });
    expect(typeof idempotencyKey).toBe("string");
    expect(idempotencyKey.length).toBeGreaterThan(0);
  });

  it("shows the routing-readiness caveat and never uses execution/dispatch language", () => {
    render(<ExportPanel proposal={proposal()} status="idle" onSubmit={vi.fn()} />);

    expect(screen.getByText(/routing conditions/i)).toBeInTheDocument();
    for (const bannedWord of [/execute/i, /dispatch/i, /^send$/i, /publish live/i]) {
      expect(screen.queryByText(bannedWord)).not.toBeInTheDocument();
    }
  });

  it("disables the button while a submission is loading", () => {
    render(<ExportPanel proposal={proposal()} status="loading" onSubmit={vi.fn()} />);

    expect(screen.getByRole("button", { name: /export/i })).toBeDisabled();
  });
});
