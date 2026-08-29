import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { OverrideForm } from "@/components/workspace/OverrideForm";
import type { SchedulingRequestDTO } from "@/lib/api/schedules";

import { proposal } from "../fixtures";

function schedulingRequest(): SchedulingRequestDTO {
  return {
    operating_day: "2026-09-01",
    operating_day_timezone: "UTC",
    trips: [
      {
        trip_id: "trip-1",
        pickup_location: { latitude: 43.65, longitude: -79.38 },
        dropoff_location: { latitude: 43.66, longitude: -79.39 },
        pickup_window: { start: "2026-09-01T12:00:00+00:00", end: "2026-09-01T13:00:00+00:00" },
        passenger_count: 1,
        wheelchair_passenger_count: 0,
        required_vehicle_type: "ambulatory",
        required_driver_qualifications: [],
      },
    ],
    vehicles: [
      {
        vehicle_id: "vehicle-1",
        vehicle_type: "ambulatory",
        seat_capacity: 4,
        wheelchair_capacity: 2,
        availability_window: { start: "2026-09-01T06:00:00+00:00", end: "2026-09-01T20:00:00+00:00" },
      },
    ],
    drivers: [
      {
        driver_id: "driver-1",
        shift: { start: "2026-09-01T06:00:00+00:00", end: "2026-09-01T20:00:00+00:00" },
        qualifications: [],
        qualified_vehicle_types: ["ambulatory"],
      },
    ],
    pairings: [
      {
        driver_id: "driver-1",
        vehicle_id: "vehicle-1",
        start_location: { latitude: 43.645, longitude: -79.375 },
      },
    ],
    vehicle_type_compatibility: { ambulatory: ["ambulatory"], wheelchair: ["wheelchair"] },
  };
}

describe("OverrideForm (docs/specs/manual-overrides.md frontend UX, test items 32-34)", () => {
  it("32. renders all 9 supported override types and submits the pickup-window change shape", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(
      <OverrideForm
        schedulingRequest={schedulingRequest()}
        baselineProposal={proposal()}
        status="idle"
        onSubmit={onSubmit}
      />,
    );

    const typeSelect = screen.getByLabelText(/override type/i);
    for (const option of [
      "Trip pickup window",
      "Trip dropoff window",
      "Trip appointment time",
      "Trip required vehicle type",
      "Trip passenger count",
      "Trip wheelchair passenger count",
      "Exclude trip",
      "Vehicle availability window",
      "Driver shift",
    ]) {
      expect(screen.getByRole("option", { name: option })).toBeInTheDocument();
    }
    expect(typeSelect).toHaveValue("trip_pickup_window");

    await user.selectOptions(screen.getByLabelText(/target trip/i), "trip-1");
    await user.type(screen.getByLabelText(/^start$/i), "2026-09-01T14:00");
    await user.type(screen.getByLabelText(/^end$/i), "2026-09-01T15:00");
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    expect(onSubmit).toHaveBeenCalledTimes(1);
    const [proposalId, request] = onSubmit.mock.calls[0]!;
    expect(proposalId).toBe(proposal().proposal_id);
    expect(request.changes).toEqual([
      {
        change_type: "trip_pickup_window",
        trip_id: "trip-1",
        new_pickup_window: {
          start: new Date("2026-09-01T14:00").toISOString(),
          end: new Date("2026-09-01T15:00").toISOString(),
        },
      },
    ]);
  });

  it("33. reason is optional -- omitted reason submits null, provided reason submits verbatim", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(
      <OverrideForm
        schedulingRequest={schedulingRequest()}
        baselineProposal={proposal()}
        status="idle"
        onSubmit={onSubmit}
      />,
    );

    await user.selectOptions(screen.getByLabelText(/override type/i), "trip_exclusion");
    await user.selectOptions(screen.getByLabelText(/target trip/i), "trip-1");
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    expect(onSubmit.mock.calls[0]![1].reason).toBeNull();

    await user.type(screen.getByLabelText(/reason/i), "operator judgment call");
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    expect(onSubmit.mock.calls[1]![1].reason).toBe("operator judgment call");
  });

  it("34. reuses the same idempotency key across repeated clicks of an unchanged command, and issues a new one after the command changes", async () => {
    const onSubmit = vi.fn();
    const user = userEvent.setup();
    render(
      <OverrideForm
        schedulingRequest={schedulingRequest()}
        baselineProposal={proposal()}
        status="idle"
        onSubmit={onSubmit}
      />,
    );

    await user.selectOptions(screen.getByLabelText(/override type/i), "trip_exclusion");
    await user.selectOptions(screen.getByLabelText(/target trip/i), "trip-1");

    await user.click(screen.getByRole("button", { name: /simulate change/i }));
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    expect(onSubmit).toHaveBeenCalledTimes(2);
    const firstKey = onSubmit.mock.calls[0]![2];
    const secondKey = onSubmit.mock.calls[1]![2];
    expect(firstKey).toBe(secondKey);
    expect(typeof firstKey).toBe("string");
    expect(firstKey.length).toBeGreaterThan(0);

    // Changing the command (a new reason) must produce a different key.
    await user.type(screen.getByLabelText(/reason/i), "changed my mind");
    await user.click(screen.getByRole("button", { name: /simulate change/i }));

    const thirdKey = onSubmit.mock.calls[2]![2];
    expect(thirdKey).not.toBe(firstKey);
  });

  it("submit is disabled until a target is selected", () => {
    render(
      <OverrideForm
        schedulingRequest={schedulingRequest()}
        baselineProposal={proposal()}
        status="idle"
        onSubmit={vi.fn()}
      />,
    );
    expect(screen.getByRole("button", { name: /simulate change/i })).toBeDisabled();
  });
});
