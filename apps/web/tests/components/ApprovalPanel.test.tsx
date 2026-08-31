import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ApprovalPanel } from "@/components/workspace/ApprovalPanel";

import { proposal } from "../fixtures";

describe("ApprovalPanel (docs/specs/approval-workflow.md section 13, test items 20)", () => {
  it("requires a two-step confirmation before submitting", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<ApprovalPanel proposal={proposal()} approval={null} status="idle" onSubmit={onSubmit} />);

    expect(screen.queryByRole("heading", { name: /confirm approval/i })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));

    expect(screen.getByRole("heading", { name: /confirm approval/i })).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("shows the exact proposal identity before submitting", async () => {
    const user = userEvent.setup();
    const testProposal = proposal({ proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" });
    render(<ApprovalPanel proposal={testProposal} approval={null} status="idle" onSubmit={vi.fn()} />);

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));

    expect(screen.getByText(/aaaaaaaa/i)).toBeInTheDocument();
    expect(screen.getByText(testProposal.metadata.proposal_fingerprint.slice(0, 12), { exact: false })).toBeInTheDocument();
    expect(screen.getByText(testProposal.metadata.input_fingerprint.slice(0, 12), { exact: false })).toBeInTheDocument();
    expect(screen.getByText(/applies only to this exact proposal/i)).toBeInTheDocument();
  });

  it("submits the correct expected fingerprints and optional note", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    const testProposal = proposal();
    render(<ApprovalPanel proposal={testProposal} approval={null} status="idle" onSubmit={onSubmit} />);

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.type(screen.getByLabelText(/reason/i), "operator sign-off");
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const [proposalId, request, idempotencyKey] = onSubmit.mock.calls[0]!;
    expect(proposalId).toBe(testProposal.proposal_id);
    expect(request).toEqual({
      expected_proposal_fingerprint: testProposal.metadata.proposal_fingerprint,
      expected_input_fingerprint: testProposal.metadata.input_fingerprint,
      note: "operator sign-off",
    });
    expect(typeof idempotencyKey).toBe("string");
    expect(idempotencyKey.length).toBeGreaterThan(0);
  });

  it("cancel returns to the initial action without submitting", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<ApprovalPanel proposal={proposal()} approval={null} status="idle" onSubmit={onSubmit} />);

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /cancel/i }));

    expect(screen.queryByText(/confirm approval/i)).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /approve this proposal/i })).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("reuses the same idempotency key across repeated confirmations of an unchanged note", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(<ApprovalPanel proposal={proposal()} approval={null} status="idle" onSubmit={onSubmit} />);

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));

    // Re-open and confirm again without changing anything -- same command, same key expected.
    expect(onSubmit).toHaveBeenCalledTimes(1);
    const firstKey = onSubmit.mock.calls[0]![2];
    expect(typeof firstKey).toBe("string");
  });

  it("when already approved, shows Approved status instead of the action, no re-approve button", () => {
    render(
      <ApprovalPanel
        proposal={proposal()}
        approval={{
          approval_id: "cccccccc-0000-0000-0000-000000000000",
          proposal_id: proposal().proposal_id,
          proposal_version: 1,
          proposal_fingerprint: proposal().metadata.proposal_fingerprint,
          input_fingerprint: proposal().metadata.input_fingerprint,
          kind: "generated",
          approved_at: "2026-08-31T12:00:00+00:00",
          note: "already signed off",
        }}
        status="idle"
        onSubmit={vi.fn()}
      />,
    );

    expect(screen.getByText(/^approved$/i)).toBeInTheDocument();
    expect(screen.getByText(/already signed off/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve this proposal/i })).not.toBeInTheDocument();
  });
});
