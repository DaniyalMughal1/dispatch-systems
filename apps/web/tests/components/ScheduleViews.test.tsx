import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ScheduleView } from "@/components/workspace/ScheduleView";
import { UnscheduledView } from "@/components/workspace/UnscheduledView";

import { proposal } from "../fixtures";

describe("ScheduleView", () => {
  it("renders scheduled trip columns from a fixture assignment", () => {
    render(<ScheduleView proposal={proposal()} />);
    expect(screen.getByText("trip-1")).toBeInTheDocument();
    expect(screen.getByText("driver-1 / vehicle-1")).toBeInTheDocument();
  });
});

describe("UnscheduledView", () => {
  it("shows the empty state when nothing is unscheduled", () => {
    render(<UnscheduledView proposal={proposal()} />);
    expect(screen.getByText(/all trips scheduled/i)).toBeInTheDocument();
  });

  it("maps a reason code to its static label", () => {
    const withException = proposal({
      explanation: {
        operating_day: "2026-09-01",
        assignment_explanations: [],
        exception_explanations: [
          {
            trip_id: "trip-2",
            reasons: [
              {
                code: "no_feasible_pairing",
                trip_id: "trip-2",
                candidate_driver_id: null,
                candidate_vehicle_id: null,
                source_violation: null,
              },
            ],
          },
        ],
      },
    });
    render(<UnscheduledView proposal={withException} />);
    expect(screen.getByText(/no driver\/vehicle pairing could ever satisfy/i)).toBeInTheDocument();
  });
});
