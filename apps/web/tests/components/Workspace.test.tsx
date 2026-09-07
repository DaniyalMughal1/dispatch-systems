import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Workspace } from "@/components/workspace/Workspace";
import { approveProposal } from "@/lib/api/approval";
import { ApiError, NetworkUnavailableError } from "@/lib/api/errors";
import { downloadExportBundle, exportSchedule } from "@/lib/api/exports";
import { importCsvBundle } from "@/lib/api/imports";
import { simulateManualOverride } from "@/lib/api/overrides";
import { listProposals } from "@/lib/api/proposals";
import { compareSchedules, generateSchedule, simulateSchedule } from "@/lib/api/schedules";
import { WorkspaceProvider } from "@/lib/state/WorkspaceContext";

import { comparison, csvImportFailure, csvImportSuccess, proposal } from "../fixtures";

vi.mock("@/lib/api/approval", () => ({
  approveProposal: vi.fn(),
}));
vi.mock("@/lib/api/exports", () => ({
  exportSchedule: vi.fn(),
  downloadExportBundle: vi.fn(),
}));
vi.mock("@/lib/api/imports", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/imports")>();
  return { ...actual, importCsvBundle: vi.fn() };
});
vi.mock("@/lib/api/schedules", () => ({
  generateSchedule: vi.fn(),
  simulateSchedule: vi.fn(),
  compareSchedules: vi.fn(),
}));
vi.mock("@/lib/api/overrides", () => ({
  simulateManualOverride: vi.fn(),
}));
vi.mock("@/lib/api/proposals", () => ({
  listProposals: vi.fn().mockResolvedValue({ proposals: [], limit: 50, truncated: false }),
  getProposal: vi.fn(),
}));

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

async function fillRequiredSlotsAndImport() {
  const user = userEvent.setup();
  const file = new File(["a,b\n1,2\n"], "any.csv", { type: "text/csv" });
  for (const label of [/metadata\.csv/, /trips\.csv/, /vehicles\.csv/, /drivers\.csv/, /pairings\.csv/]) {
    await user.upload(screen.getByLabelText(label), file);
  }
  await user.click(screen.getByRole("button", { name: /^import$/i }));
  return user;
}

afterEach(() => {
  vi.clearAllMocks();
  vi.mocked(listProposals).mockResolvedValue({ proposals: [], limit: 50, truncated: false });
  window.history.replaceState(null, "", "/");
});

describe("Workspace integration (docs/specs/frontend.md section 18, 32-item list)", () => {
  it("1. empty workspace prompts to import data first", () => {
    renderWorkspace();
    expect(screen.getByText(/import data first/i)).toBeInTheDocument();
  });

  it("3 & 6. successful import enables Step 2's actions and shows the summary", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    renderWorkspace();

    await fillRequiredSlotsAndImport();

    expect(await screen.findByText(/import successful/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /generate schedule/i })).toBeEnabled();
  });

  it("2. missing-file / import-level error rendering", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportFailure());
    renderWorkspace();

    await fillRequiredSlotsAndImport();

    expect(await screen.findByText("MISSING_REQUIRED_FILE")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /generate schedule/i })).not.toBeInTheDocument();
    expect(screen.getByText(/import data first/i)).toBeInTheDocument();
  });

  it("8 & 12. generate happy path shows the schedule view with a Generated badge", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockResolvedValue(proposal({ kind: "generated" }));
    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());

    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));

    expect(await screen.findByText("Generated")).toBeInTheDocument();
    expect(screen.getByText("trip-1")).toBeInTheDocument();
  });

  it("9. generate typed API error renders its code-specific alert", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockRejectedValue(
      new ApiError("SCHEDULE_COMMAND_INVALID", "invalid", "corr-1", null),
    );
    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());

    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));

    expect(await screen.findByText(/failed validation/i)).toBeInTheDocument();
  });

  it("14. re-import a modified CSV then Simulate appends a proposal without discarding the baseline", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockResolvedValue(
      proposal({ kind: "generated", proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" }),
    );
    vi.mocked(simulateSchedule).mockResolvedValue(
      proposal({ kind: "simulated", proposal_id: "bbbbbbbb-0000-0000-0000-000000000000" }),
    );
    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
    await screen.findByText("Generated");

    // Re-import (modified data) then Simulate.
    await fillRequiredSlotsAndImport();
    await user.click(await screen.findByRole("button", { name: /simulate schedule/i }));

    await waitFor(() => expect(screen.getByRole("tab", { name: /generated/i })).toBeInTheDocument());
    expect(screen.getByRole("tab", { name: /simulation/i })).toBeInTheDocument();
  });

  it("19. loading state shows a spinner and disables the Import button", async () => {
    let resolvePromise: (value: ReturnType<typeof csvImportSuccess>) => void = () => {};
    vi.mocked(importCsvBundle).mockReturnValue(
      new Promise((resolve) => {
        resolvePromise = resolve;
      }),
    );
    renderWorkspace();
    const user = userEvent.setup();
    const file = new File(["a,b\n1,2\n"], "any.csv", { type: "text/csv" });
    for (const label of [/metadata\.csv/, /trips\.csv/, /vehicles\.csv/, /drivers\.csv/, /pairings\.csv/]) {
      await user.upload(screen.getByLabelText(label), file);
    }
    await user.click(screen.getByRole("button", { name: /^import$/i }));

    expect(screen.getByRole("button", { name: /^import$/i })).toBeDisabled();
    resolvePromise(csvImportSuccess());
  });

  it("20. API-unavailable state renders the generic fallback alert", async () => {
    vi.mocked(importCsvBundle).mockRejectedValue(new NetworkUnavailableError());
    renderWorkspace();

    await fillRequiredSlotsAndImport();

    expect(await screen.findByText(/can't reach the server/i)).toBeInTheDocument();
  });

  it("35 & 36. a successful override shows a Simulation badge and automatically triggers the existing comparison", async () => {
    const baseline = proposal({ kind: "generated", proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" });
    const simulated = proposal({ kind: "simulated", proposal_id: "bbbbbbbb-0000-0000-0000-000000000000" });
    const importWithTrip = {
      ...csvImportSuccess(),
      scheduling_request: {
        ...csvImportSuccess().scheduling_request!,
        trips: [
          {
            trip_id: "trip-1",
            pickup_location: { latitude: 43.65, longitude: -79.38 },
            dropoff_location: { latitude: 43.66, longitude: -79.39 },
            pickup_window: { start: "2026-09-01T12:00:00+00:00", end: "2026-09-01T13:00:00+00:00" },
            passenger_count: 1,
            wheelchair_passenger_count: 0,
            required_vehicle_type: "ambulatory" as const,
            required_driver_qualifications: [],
          },
        ],
      },
    };
    vi.mocked(importCsvBundle).mockResolvedValue(importWithTrip);
    vi.mocked(generateSchedule).mockResolvedValue(baseline);
    vi.mocked(simulateManualOverride).mockResolvedValue({
      override_id: "cccccccc-0000-0000-0000-000000000000",
      baseline_proposal_id: baseline.proposal_id,
      simulation_proposal: simulated,
      change_facts: [
        {
          change_code: "TRIP_EXCLUDED",
          entity_type: "trip",
          entity_id: "trip-1",
          old_value: "present",
          new_value: null,
        },
      ],
    });
    vi.mocked(compareSchedules).mockResolvedValue(
      comparison({
        compatibility: {
          comparable_for_objective_preference: false,
          same_input_fingerprint: false,
          same_objective_set: true,
          same_operating_day: true,
          same_fingerprint_schema_version: true,
          reasons: ["input_fingerprint_differs"],
        },
        preference: { preference: "not_comparable", decided_by: null, reasons: ["input_fingerprint_differs"] },
      }),
    );

    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
    await screen.findByText("Generated");

    await user.selectOptions(screen.getByLabelText(/override type/i), "trip_exclusion");
    await user.selectOptions(screen.getByLabelText(/target trip/i), "trip-1");
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    // 35: the newly-inspected proposal (the override's own simulation result) carries the
    // truthful "Simulation — not executed" badge, never "Approved"/"Executed".
    expect(await screen.findByText("Simulation")).toBeInTheDocument();
    expect(screen.getByText(/not executed/i)).toBeInTheDocument();

    // 36: the existing /compare call is triggered automatically against
    // (baseline_proposal_id, simulation_proposal.proposal_id) -- no new comparison logic.
    await waitFor(() =>
      expect(compareSchedules).toHaveBeenCalledWith(baseline.proposal_id, simulated.proposal_id),
    );
    expect(await screen.findByText(/not directly comparable/i)).toBeInTheDocument();
  });

  it("approval-workflow: approving a proposal shows Approved alongside the Generated badge, never replacing it", async () => {
    const baseline = proposal({ kind: "generated", proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" });
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockResolvedValue(baseline);
    vi.mocked(approveProposal).mockResolvedValue({
      approval_id: "dddddddd-0000-0000-0000-000000000000",
      proposal_id: baseline.proposal_id,
      proposal_version: 1,
      proposal_fingerprint: baseline.metadata.proposal_fingerprint,
      input_fingerprint: baseline.metadata.input_fingerprint,
      kind: "generated",
      approved_at: "2026-08-31T12:00:00+00:00",
      note: null,
    });

    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
    await screen.findByText("Generated");

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));

    // Approval is additive -- the existing "Generated" kind badge never disappears. Both the
    // ApprovedBadge and the ApprovalPanel's own status box render the word "Approved".
    await waitFor(() => expect(screen.getAllByText(/^approved$/i).length).toBeGreaterThanOrEqual(1));
    expect(screen.getByText("Generated")).toBeInTheDocument();
    expect(approveProposal).toHaveBeenCalledWith(
      baseline.proposal_id,
      {
        expected_proposal_fingerprint: baseline.metadata.proposal_fingerprint,
        expected_input_fingerprint: baseline.metadata.input_fingerprint,
        note: null,
      },
      expect.any(String),
    );
  });

  it("exports: Export is absent until approved, then submits and triggers a download", async () => {
    const baseline = proposal({ kind: "generated", proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" });
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockResolvedValue(baseline);
    vi.mocked(approveProposal).mockResolvedValue({
      approval_id: "dddddddd-0000-0000-0000-000000000000",
      proposal_id: baseline.proposal_id,
      proposal_version: 1,
      proposal_fingerprint: baseline.metadata.proposal_fingerprint,
      input_fingerprint: baseline.metadata.input_fingerprint,
      kind: "generated",
      approved_at: "2026-08-31T12:00:00+00:00",
      note: null,
    });
    const exportBundle = { blob: new Blob(["zip-bytes"]), filename: "dispatch-schedule-aaaaaaaa.zip" };
    vi.mocked(exportSchedule).mockResolvedValue(exportBundle);

    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
    await screen.findByText("Generated");

    // Not approved yet -- no Export action.
    expect(screen.queryByRole("button", { name: /^export$/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));
    await waitFor(() => expect(screen.getAllByText(/^approved$/i).length).toBeGreaterThanOrEqual(1));

    const exportButton = await screen.findByRole("button", { name: /^export$/i });
    await user.click(exportButton);

    await waitFor(() =>
      expect(exportSchedule).toHaveBeenCalledWith(
        baseline.proposal_id,
        {
          expected_proposal_fingerprint: baseline.metadata.proposal_fingerprint,
          expected_input_fingerprint: baseline.metadata.input_fingerprint,
        },
        expect.any(String),
      ),
    );
    await waitFor(() => expect(downloadExportBundle).toHaveBeenCalledWith(exportBundle));
  });

  it("exports: a typed export error renders the existing ErrorAlert", async () => {
    const baseline = proposal({ kind: "generated", proposal_id: "aaaaaaaa-0000-0000-0000-000000000000" });
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockResolvedValue(baseline);
    vi.mocked(approveProposal).mockResolvedValue({
      approval_id: "dddddddd-0000-0000-0000-000000000000",
      proposal_id: baseline.proposal_id,
      proposal_version: 1,
      proposal_fingerprint: baseline.metadata.proposal_fingerprint,
      input_fingerprint: baseline.metadata.input_fingerprint,
      kind: "generated",
      approved_at: "2026-08-31T12:00:00+00:00",
      note: null,
    });
    vi.mocked(exportSchedule).mockRejectedValue(
      new ApiError("PROPOSAL_NOT_APPROVED", "not approved", "corr-export", null),
    );

    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));
    await screen.findByText("Generated");
    await user.click(screen.getByRole("button", { name: /approve this proposal/i }));
    await user.click(screen.getByRole("button", { name: /confirm approval/i }));
    await screen.findByRole("button", { name: /^export$/i });

    await user.click(screen.getByRole("button", { name: /^export$/i }));

    expect(await screen.findByText(/not approved/i)).toBeInTheDocument();
  });

  it("21. correlation-id error rendering appears in the support-detail disclosure", async () => {
    vi.mocked(importCsvBundle).mockResolvedValue(csvImportSuccess());
    vi.mocked(generateSchedule).mockRejectedValue(
      new ApiError("INTERNAL_ERROR", "boom", "corr-support-123", null),
    );
    const user = renderWorkspace() && (await fillRequiredSlotsAndImport());
    await user.click(await screen.findByRole("button", { name: /generate schedule/i }));

    await user.click(await screen.findByText(/support details/i));
    expect(screen.getByText("corr-support-123")).toBeInTheDocument();
  });
});
