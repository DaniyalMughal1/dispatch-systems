import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ImportErrorTable } from "@/components/workspace/ImportErrorTable";
import { ImportSummary } from "@/components/workspace/ImportSummary";

import { csvImportFailure, csvImportSuccess } from "../fixtures";

describe("ImportSummary", () => {
  it("shows the provenance summary on success", () => {
    render(<ImportSummary result={csvImportSuccess()} />);
    expect(screen.getByText(/import successful/i)).toBeInTheDocument();
    expect(screen.getByText(/11111111/)).toBeInTheDocument();
  });
});

describe("ImportErrorTable", () => {
  it("renders row and import errors with file/row/source-id/field/code/message", () => {
    render(<ImportErrorTable result={csvImportFailure()} />);
    expect(screen.getByText("MISSING_REQUIRED_FILE")).toBeInTheDocument();
    expect(screen.getByText("pairings.csv")).toBeInTheDocument();
    expect(screen.getByText("INVALID_INTEGER")).toBeInTheDocument();
    expect(screen.getByText("trip-1")).toBeInTheDocument();
    expect(screen.getByText("passenger_count")).toBeInTheDocument();
    expect(screen.getByText("2")).toBeInTheDocument();
  });
});
