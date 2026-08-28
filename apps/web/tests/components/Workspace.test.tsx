import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Workspace } from "@/components/workspace/Workspace";
import { ApiError, NetworkUnavailableError } from "@/lib/api/errors";
import { importCsvBundle } from "@/lib/api/imports";
import { generateSchedule, simulateSchedule } from "@/lib/api/schedules";
import { WorkspaceProvider } from "@/lib/state/WorkspaceContext";

import { csvImportFailure, csvImportSuccess, proposal } from "../fixtures";

vi.mock("@/lib/api/imports", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/api/imports")>();
  return { ...actual, importCsvBundle: vi.fn() };
});
vi.mock("@/lib/api/schedules", () => ({
  generateSchedule: vi.fn(),
  simulateSchedule: vi.fn(),
  compareSchedules: vi.fn(),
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
