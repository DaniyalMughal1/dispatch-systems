import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { axe } from "jest-axe";
import { describe, expect, it, vi } from "vitest";

import { ComparisonView } from "@/components/workspace/ComparisonView";
import { ImportErrorTable } from "@/components/workspace/ImportErrorTable";
import { ScheduleView } from "@/components/workspace/ScheduleView";
import { Workspace } from "@/components/workspace/Workspace";
import { WorkspaceProvider } from "@/lib/state/WorkspaceContext";

import { comparison, csvImportFailure, proposal } from "./fixtures";

vi.mock("@/lib/api/proposals", () => ({
  listProposals: vi.fn().mockResolvedValue({ proposals: [], limit: 50, truncated: false }),
  getProposal: vi.fn(),
}));

function renderWithProviders(ui: React.ReactElement) {
  const client = new QueryClient();
  return render(
    <QueryClientProvider client={client}>
      <WorkspaceProvider>{ui}</WorkspaceProvider>
    </QueryClientProvider>,
  );
}

describe("accessibility basics (docs/specs/frontend.md section 15/18, test-list item 25)", () => {
  it("empty workspace has no critical violations", async () => {
    const { container } = renderWithProviders(<Workspace />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("import error state has no critical violations", async () => {
    const { container } = render(<ImportErrorTable result={csvImportFailure()} />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("schedule view has no critical violations", async () => {
    const { container } = render(<ScheduleView proposal={proposal()} />);
    expect(await axe(container)).toHaveNoViolations();
  });

  it("comparison view has no critical violations", async () => {
    const { container } = render(<ComparisonView comparison={comparison()} />);
    expect(await axe(container)).toHaveNoViolations();
  });
});
