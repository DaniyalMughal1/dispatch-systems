/** Proposal history + reopen integration (docs/specs/proposal-history.md section 12). The
 * core acceptance test is "refresh hydration": a proposal exists, the URL names it, the app
 * re-initializes, fetches it by id, shows the same stored facts, and calls no generation
 * endpoint. Every other case here is a persisted-truth guarantee around that. */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Workspace } from "@/components/workspace/Workspace";
import { approveProposal } from "@/lib/api/approval";
import { ApiError, NetworkUnavailableError } from "@/lib/api/errors";
import { downloadExportBundle, exportSchedule } from "@/lib/api/exports";
import { importCsvBundle } from "@/lib/api/imports";
import { simulateManualOverride } from "@/lib/api/overrides";
import { getProposal, listProposals } from "@/lib/api/proposals";
import { compareSchedules, generateSchedule, simulateSchedule } from "@/lib/api/schedules";
import { WorkspaceProvider } from "@/lib/state/WorkspaceContext";

import { csvImportSuccess, proposal, proposalDetail, proposalSummary } from "../fixtures";

vi.mock("@/lib/api/approval", () => ({ approveProposal: vi.fn() }));
vi.mock("@/lib/api/exports", () => ({ exportSchedule: vi.fn(), downloadExportBundle: vi.fn() }));
vi.mock("@/lib/api/imports", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/imports")>();
  return { ...actual, importCsvBundle: vi.fn() };
});
vi.mock("@/lib/api/schedules", () => ({
  generateSchedule: vi.fn(),
  simulateSchedule: vi.fn(),
  compareSchedules: vi.fn(),
}));
vi.mock("@/lib/api/overrides", () => ({ simulateManualOverride: vi.fn() }));
vi.mock("@/lib/api/proposals", () => ({ listProposals: vi.fn(), getProposal: vi.fn() }));

const P_A = "aaaaaaaa-0000-0000-0000-000000000000";
const P_B = "bbbbbbbb-0000-0000-0000-000000000000";

function renderWorkspace() {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <WorkspaceProvider>
        <Workspace />
      </WorkspaceProvider>
    </QueryClientProvider>,
  );
}

function setUrl(search: string) {
  window.history.replaceState(null, "", `/${search}`);
}

function currentProposalParam(): string | null {
  return new URLSearchParams(window.location.search).get("proposal");
}

function emptyHistory() {
  return { proposals: [], limit: 50, truncated: false };
}

function expectNoGenerationCalls() {
  expect(generateSchedule).not.toHaveBeenCalled();
  expect(simulateSchedule).not.toHaveBeenCalled();
  expect(compareSchedules).not.toHaveBeenCalled();
  expect(simulateManualOverride).not.toHaveBeenCalled();
}

async function importAndGenerate(created = proposal({ proposal_id: P_A })) {
  vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
  vi.mocked(generateSchedule).mockResolvedValue(created);
  const user = userEvent.setup();
  const file = new File(["a,b\n1,2\n"], "any.csv", { type: "text/csv" });
  for (const label of [/metadata\.csv/, /trips\.csv/, /vehicles\.csv/, /drivers\.csv/, /pairings\.csv/]) {
    await user.upload(screen.getByLabelText(label), file);
  }
  await user.click(screen.getByRole("button", { name: /^import$/i }));
  await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
  // The history table also renders kind badges, so match all and rely on the trip row.
  await screen.findAllByText("Generated");
  return user;
}

beforeEach(() => {
  setUrl("");
  vi.mocked(listProposals).mockResolvedValue(emptyHistory());
  localStorage.clear();
  sessionStorage.clear();
});

afterEach(() => {
  vi.clearAllMocks();
});

describe("Previous proposals", () => {
  it("renders the history newest-first as returned and refreshes it after a generation", async () => {
    vi.mocked(listProposals).mockResolvedValue({
      proposals: [
        proposalSummary({ proposal_id: P_B, created_at: "2026-09-02T10:00:00+00:00" }),
        proposalSummary({ proposal_id: P_A, created_at: "2026-09-01T10:00:00+00:00" }),
      ],
      limit: 50,
      truncated: false,
    });
    renderWorkspace();

    const rows = await screen.findAllByRole("row");
    const ids = rows.slice(1).map((r) => r.getAttribute("data-proposal-id"));
    expect(ids).toEqual([P_B, P_A]);
    expect(listProposals).toHaveBeenCalledTimes(1);
    expectNoGenerationCalls();

    await importAndGenerate(proposal({ proposal_id: "cccccccc-0000-0000-0000-000000000000" }));
    await waitFor(() => expect(listProposals).toHaveBeenCalledTimes(2));
  });

  it("shows the empty state when there are no proposals", async () => {
    renderWorkspace();
    expect(await screen.findByText(/no previous proposals yet/i)).toBeInTheDocument();
    expect(screen.getByText(/import data first/i)).toBeInTheDocument();
  });

  it("shows a loading state while the history request is in flight", async () => {
    let resolve: (value: ReturnType<typeof emptyHistory>) => void = () => {};
    vi.mocked(listProposals).mockReturnValue(new Promise((r) => (resolve = r)));
    renderWorkspace();
    expect(screen.getByText(/loading previous proposals/i)).toBeInTheDocument();
    await act(async () => resolve(emptyHistory()));
    expect(await screen.findByText(/no previous proposals yet/i)).toBeInTheDocument();
  });

  it("an API error on the history load is isolated from the working panels and is retryable", async () => {
    vi.mocked(listProposals).mockRejectedValueOnce(new NetworkUnavailableError());
    renderWorkspace();

    expect(await screen.findByText(/previous proposals could not be loaded/i)).toBeInTheDocument();
    // The import/generate panels never inherit the history error.
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    vi.mocked(listProposals).mockResolvedValueOnce({ proposals: [proposalSummary({ proposal_id: P_A })], limit: 50, truncated: false });
    await userEvent.setup().click(screen.getByRole("button", { name: /retry/i }));
    expect(await screen.findByRole("button", { name: /reopen proposal aaaaaaaa/i })).toBeInTheDocument();
  });
});

describe("Reopen", () => {
  it("Reopen fetches the stored proposal, shows it in the existing Inspect view, and updates the URL", async () => {
    vi.mocked(listProposals).mockResolvedValue({ proposals: [proposalSummary({ proposal_id: P_A })], limit: 50, truncated: false });
    vi.mocked(getProposal).mockResolvedValue(proposalDetail({ proposal_id: P_A }));
    renderWorkspace();

    await userEvent.setup().click(await screen.findByRole("button", { name: /reopen proposal aaaaaaaa/i }));

    expect(await screen.findByText("trip-1")).toBeInTheDocument();
    expect(screen.getAllByText("Generated").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/1 scheduled · 0 unresolved · 1 total/)).toBeInTheDocument();
    expect(screen.getByText(/google-routes google-routes-v1 \(TRAFFIC_UNAWARE\) · 2 legs/)).toBeInTheDocument();
    expect(getProposal).toHaveBeenCalledWith(P_A);
    expect(getProposal).toHaveBeenCalledTimes(1);
    expect(currentProposalParam()).toBe(P_A);
    expect(screen.getByText("Current")).toBeInTheDocument();
    expectNoGenerationCalls();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
  });

  it("direct URL load reopens the proposal without any import or generation", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockResolvedValue(proposalDetail({ proposal_id: P_A }));
    renderWorkspace();

    expect(await screen.findByText("trip-1")).toBeInTheDocument();
    expect(getProposal).toHaveBeenCalledWith(P_A);
    expect(getProposal).toHaveBeenCalledTimes(1);
    expect(screen.getByText(/import data first/i)).toBeInTheDocument();
    expectNoGenerationCalls();
    expect(currentProposalParam()).toBe(P_A);
  });

  it("CORE: refresh hydration -- a generated proposal survives re-initialization via GET by id, with no generation call", async () => {
    const created = proposal({
      proposal_id: P_A,
      schedule: {
        operating_day: "2026-09-01",
        assignments: [
          { trip_id: "trip-1", driver_id: "driver-1", vehicle_id: "vehicle-1", scheduled_pickup_time: "2026-09-01T12:00:00+00:00", scheduled_dropoff_time: "2026-09-01T12:30:00+00:00" },
        ],
        exceptions: [{ trip_id: "trip-9", violated_constraints: [] }],
      },
      explanation: {
        operating_day: "2026-09-01",
        assignment_explanations: [{ trip_id: "trip-1", facts: [] }],
        exception_explanations: [
          { trip_id: "trip-9", reasons: [{ code: "no_compatible_vehicle", trip_id: "trip-9", candidate_driver_id: null, candidate_vehicle_id: null, source_violation: null }] },
        ],
      },
    });
    // 1. proposal exists in the backend (created through the normal flow) and 2. user opens it.
    const first = renderWorkspace();
    await importAndGenerate(created);
    expect(generateSchedule).toHaveBeenCalledTimes(1);
    // 3. URL contains its proposal id.
    await waitFor(() => expect(currentProposalParam()).toBe(P_A));
    expect(screen.getByText("trip-9")).toBeInTheDocument();

    // 4. application reloads/initializes: fresh React tree, fresh QueryClient, fresh state --
    // only the URL survives (browser storage is empty by design).
    first.unmount();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    const stored = proposalDetail({
      proposal_id: P_A,
      schedule: created.schedule,
      explanation: created.explanation,
      metrics: { scheduled_count: 1, unscheduled_count: 1, total_trip_count: 2, coverage_percent: 50, total_appointment_lateness_seconds: 0, max_appointment_lateness_seconds: 0, late_trip_count: 0, vehicles_used_count: 1, drivers_used_count: 1, total_assignment_elapsed_seconds: 1800 },
    });
    vi.mocked(getProposal).mockResolvedValue(stored);
    vi.mocked(generateSchedule).mockClear();
    renderWorkspace();

    // 5. frontend fetches the proposal detail by the id in the URL.
    await waitFor(() => expect(getProposal).toHaveBeenCalledWith(P_A));
    // 6. the same assignments/exceptions/metrics appear.
    expect(await screen.findByText("trip-1")).toBeInTheDocument();
    expect(screen.getByText("trip-9")).toBeInTheDocument();
    expect(screen.getByText("no_compatible_vehicle")).toBeInTheDocument();
    expect(screen.getByText(/1 scheduled · 1 unresolved · 2 total/)).toBeInTheDocument();
    expect(screen.getAllByText("Generated").length).toBeGreaterThanOrEqual(1);
    // 7. no generation endpoint is called in the re-initialized session.
    expect(generateSchedule).not.toHaveBeenCalled();
    expect(simulateSchedule).not.toHaveBeenCalled();
    expect(compareSchedules).not.toHaveBeenCalled();
    expect(getProposal).toHaveBeenCalledTimes(1);
    expect(currentProposalParam()).toBe(P_A);
  });

  it("back/forward re-selects the proposal named by the URL without re-fetching a held one", async () => {
    vi.mocked(listProposals).mockResolvedValue({
      proposals: [proposalSummary({ proposal_id: P_B }), proposalSummary({ proposal_id: P_A })],
      limit: 50,
      truncated: false,
    });
    vi.mocked(getProposal).mockImplementation(async (id) =>
      proposalDetail({ proposal_id: id, kind: id === P_B ? "simulated" : "generated" }),
    );
    renderWorkspace();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /reopen proposal aaaaaaaa/i }));
    await screen.findByText("trip-1");
    await user.click(await screen.findByRole("button", { name: /reopen proposal bbbbbbbb/i }));
    await waitFor(() => expect(currentProposalParam()).toBe(P_B));
    await screen.findByText(/not executed/i);

    // Simulate the browser's Back: the URL reverts to P_A and popstate fires.
    setUrl(`?proposal=${P_A}`);
    await act(async () => {
      window.dispatchEvent(new PopStateEvent("popstate"));
    });

    await waitFor(() => expect(screen.getByRole("tab", { name: /generated/i })).toHaveAttribute("aria-selected", "true"));
    expect(getProposal).toHaveBeenCalledTimes(2); // both already held: no third fetch
    expectNoGenerationCalls();
  });
});

describe("Reopen failure and legacy states", () => {
  it("a missing proposal (404) shows a clear not-found state and lets the user return to the workflow", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockRejectedValue(new ApiError("PROPOSAL_NOT_FOUND", "proposal not found", "corr-404", null));
    renderWorkspace();

    expect(await screen.findByText(/proposal not found/i)).toBeInTheDocument();
    expect(screen.getByText("corr-404")).toBeInTheDocument();
    expect(screen.getByText(/import data first/i)).toBeInTheDocument();
    expectNoGenerationCalls();

    await userEvent.setup().click(screen.getByRole("button", { name: /back to workspace/i }));
    expect(currentProposalParam()).toBeNull();
    expect(screen.queryByText(/proposal not found/i)).not.toBeInTheDocument();
    expect(getProposal).toHaveBeenCalledTimes(1); // no retry loop, no replacement generated
  });

  it("a malformed ?proposal= id does not crash and is reported as not found", async () => {
    setUrl("?proposal=not-a-uuid");
    vi.mocked(getProposal).mockRejectedValue(new ApiError("REQUEST_SCHEMA_INVALID", "malformed", "corr-422", null));
    renderWorkspace();

    expect(await screen.findByText(/proposal not found/i)).toBeInTheDocument();
    expect(getProposal).toHaveBeenCalledWith("not-a-uuid");
    expectNoGenerationCalls();
  });

  it("backend unavailable during reopen shows the load error, not a fabricated proposal", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockRejectedValue(new NetworkUnavailableError());
    renderWorkspace();

    expect(await screen.findByText(/the proposal could not be loaded/i)).toBeInTheDocument();
    expect(screen.queryByText("trip-1")).not.toBeInTheDocument();
    expectNoGenerationCalls();
  });

  it("a legacy proposal without a routing snapshot still reopens and says so neutrally", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockResolvedValue(proposalDetail({ proposal_id: P_A, routing_snapshot: null }));
    renderWorkspace();

    expect(await screen.findByText("trip-1")).toBeInTheDocument();
    expect(screen.getByText(/historical routing snapshot unavailable/i)).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /approve this proposal/i })).toBeInTheDocument();
    expectNoGenerationCalls();
  });

  it("an unresolved-trip proposal reopens with its exceptions and reasons", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockResolvedValue(
      proposalDetail({
        proposal_id: P_A,
        schedule: { operating_day: "2026-09-01", assignments: [], exceptions: [{ trip_id: "trip-7", violated_constraints: [] }] },
        explanation: {
          operating_day: "2026-09-01",
          assignment_explanations: [],
          exception_explanations: [
            { trip_id: "trip-7", reasons: [{ code: "global_scheduling_contention", trip_id: "trip-7", candidate_driver_id: null, candidate_vehicle_id: null, source_violation: null }] },
          ],
        },
        metrics: { scheduled_count: 0, unscheduled_count: 1, total_trip_count: 1, coverage_percent: 0, total_appointment_lateness_seconds: 0, max_appointment_lateness_seconds: 0, late_trip_count: 0, vehicles_used_count: 0, drivers_used_count: 0, total_assignment_elapsed_seconds: 0 },
      }),
    );
    renderWorkspace();

    expect(await screen.findByText("trip-7")).toBeInTheDocument();
    expect(screen.getByText("global_scheduling_contention")).toBeInTheDocument();
    expect(screen.getByText(/no trips were scheduled/i)).toBeInTheDocument();
    expect(screen.getByText(/0 scheduled · 1 unresolved · 1 total/)).toBeInTheDocument();
  });
});

describe("Approval and export after reopen", () => {
  const storedApproval = {
    approval_id: "dddddddd-0000-0000-0000-000000000000",
    proposal_id: P_A,
    proposal_version: 1,
    proposal_fingerprint: "proposal-fingerprint-def",
    input_fingerprint: "input-fingerprint-abc",
    kind: "generated" as const,
    approved_at: "2026-09-01T13:00:00+00:00",
    note: "reviewed",
  };

  it("an already-approved proposal shows its persisted approval and export state, and offers no second approval", async () => {
    setUrl(`?proposal=${P_A}`);
    vi.mocked(getProposal).mockResolvedValue(
      proposalDetail({
        proposal_id: P_A,
        approval: storedApproval,
        exports: [
          { export_id: "eeeeeeee-0000-0000-0000-000000000000", export_type: "approved_schedule_bundle", export_schema_version: "v1", generated_at: "2026-09-01T14:00:00+00:00", content_sha256: "abc", outcome: "success" },
        ],
      }),
    );
    renderWorkspace();

    expect(await screen.findByText("trip-1")).toBeInTheDocument();
    expect(screen.getAllByText(/^approved$/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/“reviewed”/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /approve this proposal/i })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^export$/i })).toBeInTheDocument();
    expect(screen.getByText(/exported 1 time/i)).toBeInTheDocument();
    expect(approveProposal).not.toHaveBeenCalled();
  });

  it("reopen -> approve -> export uses the stored fingerprints and the existing endpoints", async () => {
    setUrl(`?proposal=${P_A}`);
    const detail = proposalDetail({ proposal_id: P_A });
    vi.mocked(getProposal).mockResolvedValue(detail);
    vi.mocked(approveProposal).mockResolvedValue({ ...storedApproval, note: null });
    vi.mocked(exportSchedule).mockResolvedValue({ blob: new Blob(["zip"]), filename: "x.zip" });
    renderWorkspace();
    const user = userEvent.setup();
    await screen.findByText("trip-1");

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));
    await waitFor(() =>
      expect(approveProposal).toHaveBeenCalledWith(
        P_A,
        { expected_proposal_fingerprint: detail.metadata.proposal_fingerprint, expected_input_fingerprint: detail.metadata.input_fingerprint, note: null },
        expect.any(String),
      ),
    );
    // The persisted record is re-read after the approval so the displayed facts stay stored truth.
    vi.mocked(getProposal).mockResolvedValue(proposalDetail({ proposal_id: P_A, approval: { ...storedApproval, note: null } }));
    await user.click(await screen.findByRole("button", { name: /^export$/i }));
    await waitFor(() =>
      expect(exportSchedule).toHaveBeenCalledWith(
        P_A,
        { expected_proposal_fingerprint: detail.metadata.proposal_fingerprint, expected_input_fingerprint: detail.metadata.input_fingerprint },
        expect.any(String),
      ),
    );
    await waitFor(() => expect(downloadExportBundle).toHaveBeenCalled());
    expectNoGenerationCalls();
  });
});

describe("Comparison from a reopened proposal", () => {
  it("a reopened proposal is offered as a comparison baseline against a newly generated one", async () => {
    vi.mocked(listProposals).mockResolvedValue({ proposals: [proposalSummary({ proposal_id: P_A })], limit: 50, truncated: false });
    vi.mocked(getProposal).mockResolvedValue(proposalDetail({ proposal_id: P_A }));
    renderWorkspace();
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /reopen proposal aaaaaaaa/i }));
    await screen.findByText("trip-1");

    await importAndGenerate(proposal({ proposal_id: P_B }));

    const baseline = screen.getByLabelText(/baseline/i);
    expect(within(baseline).getByRole("option", { name: /aaaaaaaa/ })).toBeInTheDocument();
    expect(within(baseline).getByRole("option", { name: /bbbbbbbb/ })).toBeInTheDocument();
  });
});
