import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ProposalHistory } from "@/components/workspace/ProposalHistory";

import { proposalSummary } from "../fixtures";

const noop = () => {};

describe("ProposalHistory (docs/specs/proposal-history.md section 12)", () => {
  it("renders rows in exactly the order the backend returned, with persisted summary facts", () => {
    // Deliberately NOT chronologically sorted on the client: the backend's newest-first order
    // is the contract, and the component must not re-sort, filter, or search.
    const rows = [
      proposalSummary({ proposal_id: "aaaaaaaa-0000-0000-0000-000000000000", created_at: "2026-09-03T10:00:00+00:00", scheduled_count: 20, unscheduled_count: 3, approval_status: "approved", approval_id: "dddddddd-0000-0000-0000-000000000000" }),
      proposalSummary({ proposal_id: "bbbbbbbb-0000-0000-0000-000000000000", created_at: "2026-09-01T10:00:00+00:00", kind: "simulated", provider_name: null, provider_version: null, routing_mode: null, routing_snapshot_fingerprint: null }),
      proposalSummary({ proposal_id: "cccccccc-0000-0000-0000-000000000000", created_at: "2026-09-02T10:00:00+00:00", operating_day: "2026-09-02" }),
    ];
    render(
      <ProposalHistory history={rows} truncated={false} status="success" error={null} inspectedProposalId={null} reopenStatus="idle" reopenTargetId={null} onReopen={noop} onRetry={noop} />,
    );

    const bodyRows = screen.getAllByRole("row").slice(1);
    expect(bodyRows.map((r) => r.getAttribute("data-proposal-id"))).toEqual(rows.map((r) => r.proposal_id));
    expect(within(bodyRows[0]!).getByText("20")).toBeInTheDocument();
    expect(within(bodyRows[0]!).getByText("3")).toBeInTheDocument();
    expect(within(bodyRows[0]!).getByText("Approved")).toBeInTheDocument();
    expect(within(bodyRows[0]!).getByText("google-routes")).toBeInTheDocument();
    expect(within(bodyRows[1]!).getByText("Simulation")).toBeInTheDocument();
    expect(within(bodyRows[1]!).getByText("Not approved")).toBeInTheDocument();
    expect(within(bodyRows[1]!).getByText("—")).toBeInTheDocument(); // legacy: no provider
    expect(within(bodyRows[2]!).getByText("2026-09-02")).toBeInTheDocument();
  });

  it("Reopen calls back with the row's proposal id; the current proposal shows no Reopen action", async () => {
    const onReopen = vi.fn();
    const rows = [
      proposalSummary({ proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" }),
      proposalSummary({ proposal_id: "bbbbbbbb-0000-0000-0000-000000000000" }),
    ];
    render(
      <ProposalHistory history={rows} truncated={false} status="success" error={null} inspectedProposalId="aaaaaaaa-0000-0000-0000-000000000000" reopenStatus="idle" reopenTargetId={null} onReopen={onReopen} onRetry={noop} />,
    );

    expect(screen.getByText("Current")).toBeInTheDocument();
    const reopenButtons = screen.getAllByRole("button", { name: /reopen proposal/i });
    expect(reopenButtons).toHaveLength(1);
    await userEvent.setup().click(reopenButtons[0]!);
    expect(onReopen).toHaveBeenCalledWith("bbbbbbbb-0000-0000-0000-000000000000");
  });

  it("shows empty, loading, truncated, and error states without a dashboard", async () => {
    const { rerender } = render(
      <ProposalHistory history={null} truncated={false} status="loading" error={null} inspectedProposalId={null} reopenStatus="idle" reopenTargetId={null} onReopen={noop} onRetry={noop} />,
    );
    expect(screen.getByText(/loading previous proposals/i)).toBeInTheDocument();

    rerender(
      <ProposalHistory history={[]} truncated={false} status="success" error={null} inspectedProposalId={null} reopenStatus="idle" reopenTargetId={null} onReopen={noop} onRetry={noop} />,
    );
    expect(screen.getByText(/no previous proposals yet/i)).toBeInTheDocument();

    rerender(
      <ProposalHistory history={[proposalSummary()]} truncated={true} status="success" error={null} inspectedProposalId={null} reopenStatus="idle" reopenTargetId={null} onReopen={noop} onRetry={noop} />,
    );
    expect(screen.getByText(/most recent proposals only/i)).toBeInTheDocument();

    const onRetry = vi.fn();
    rerender(
      <ProposalHistory history={null} truncated={false} status="error" error={{ code: "NETWORK_UNAVAILABLE", message: "down", correlationId: "", details: null }} inspectedProposalId={null} reopenStatus="idle" reopenTargetId={null} onReopen={noop} onRetry={onRetry} />,
    );
    expect(screen.getByText(/could not be loaded/i)).toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /retry/i }));
    expect(onRetry).toHaveBeenCalled();
  });
});
