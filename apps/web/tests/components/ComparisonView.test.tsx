import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ComparisonView } from "@/components/workspace/ComparisonView";

import { comparison } from "../fixtures";

describe("ComparisonView", () => {
  it("renders the backend preference result when comparable", () => {
    render(<ComparisonView comparison={comparison({ preference: { preference: "candidate_preferred", decided_by: "SO1", reasons: [] } })} />);
    expect(screen.getByText(/the candidate is preferred/i)).toBeInTheDocument();
    expect(screen.getByText(/SO1/)).toBeInTheDocument();
  });

  it("shows an explicit NOT_COMPARABLE banner with reasons and no better/worse language", () => {
    render(
      <ComparisonView
        comparison={comparison({
          compatibility: {
            comparable_for_objective_preference: false,
            same_input_fingerprint: false,
            same_objective_set: true,
            same_operating_day: true,
            same_fingerprint_schema_version: true,
            reasons: ["input_fingerprint_differs"],
          },
          preference: { preference: "not_comparable", decided_by: null, reasons: ["input_fingerprint_differs"] },
        })}
      />,
    );
    expect(screen.getByText(/not directly comparable/i)).toBeInTheDocument();
    expect(screen.getByText(/built from different imported data/i)).toBeInTheDocument();
    expect(screen.queryByText(/better/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/worse/i)).not.toBeInTheDocument();
  });

  it("still renders factual metric deltas when NOT_COMPARABLE", () => {
    render(
      <ComparisonView
        comparison={comparison({
          compatibility: {
            comparable_for_objective_preference: false,
            same_input_fingerprint: false,
            same_objective_set: true,
            same_operating_day: true,
            same_fingerprint_schema_version: true,
            reasons: ["input_fingerprint_differs"],
          },
          preference: { preference: "not_comparable", decided_by: null, reasons: ["input_fingerprint_differs"] },
        })}
      />,
    );
    expect(screen.getByText("Scheduled trips")).toBeInTheDocument();
    expect(screen.getByText("Coverage %")).toBeInTheDocument();
  });
});
