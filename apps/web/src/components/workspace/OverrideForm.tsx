"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { Button } from "@/components/ui/Button";
import { Spinner } from "@/components/ui/Spinner";
import type { OverrideChangeDTO } from "@/lib/api/overrides";
import type { ManualOverrideRequestDTO } from "@/lib/api/overrides";
import type { ScheduleProposalResponseDTO, SchedulingRequestDTO } from "@/lib/api/schedules";
import type { RequestStatus } from "@/types/workspace";

type ChangeType = OverrideChangeDTO["change_type"];
type TargetKind = "trip" | "vehicle" | "driver";

const CHANGE_TYPE_OPTIONS: { value: ChangeType; label: string; target: TargetKind }[] = [
  { value: "trip_pickup_window", label: "Trip pickup window", target: "trip" },
  { value: "trip_dropoff_window", label: "Trip dropoff window", target: "trip" },
  { value: "trip_appointment_time", label: "Trip appointment time", target: "trip" },
  { value: "trip_required_vehicle_type", label: "Trip required vehicle type", target: "trip" },
  { value: "trip_passenger_count", label: "Trip passenger count", target: "trip" },
  {
    value: "trip_wheelchair_passenger_count",
    label: "Trip wheelchair passenger count",
    target: "trip",
  },
  { value: "trip_exclusion", label: "Exclude trip", target: "trip" },
  { value: "vehicle_availability_window", label: "Vehicle availability window", target: "vehicle" },
  { value: "driver_shift", label: "Driver shift", target: "driver" },
];

function targetIdsFor(kind: TargetKind, request: SchedulingRequestDTO | null): string[] {
  if (request === null) return [];
  if (kind === "trip") return request.trips.map((t) => t.trip_id);
  if (kind === "vehicle") return request.vehicles.map((v) => v.vehicle_id);
  return request.drivers.map((d) => d.driver_id);
}

function toIsoOrNull(localDateTime: string): string | null {
  if (!localDateTime) return null;
  const parsed = new Date(localDateTime);
  return Number.isNaN(parsed.getTime()) ? null : parsed.toISOString();
}

/** A small "Simulate change" form -- one of the 9 approved override types, a target entity id
 * (never free-typed against an unknown id -- selected from the frontend's own known
 * SchedulingRequestDTO), a new value, and an optional reason. No editor grid, no drag/drop
 * (docs/specs/manual-overrides.md's frontend UX decision). The backend union supports multiple
 * changes per command; this V1 form deliberately submits one change at a time, per the same
 * decision's explicit allowance. */
export function OverrideForm({
  schedulingRequest,
  baselineProposal,
  status,
  onSubmit,
}: {
  schedulingRequest: SchedulingRequestDTO | null;
  baselineProposal: ScheduleProposalResponseDTO;
  status: RequestStatus;
  onSubmit: (proposalId: string, request: ManualOverrideRequestDTO, idempotencyKey: string) => void;
}) {
  const [changeType, setChangeType] = useState<ChangeType>("trip_pickup_window");
  const [targetId, setTargetId] = useState("");
  const [windowStart, setWindowStart] = useState("");
  const [windowEnd, setWindowEnd] = useState("");
  const [clearOptionalValue, setClearOptionalValue] = useState(false);
  const [vehicleType, setVehicleType] = useState<"ambulatory" | "wheelchair">("ambulatory");
  const [passengerCount, setPassengerCount] = useState(1);
  const [wheelchairCount, setWheelchairCount] = useState(0);
  const [reason, setReason] = useState("");

  const option = CHANGE_TYPE_OPTIONS.find((o) => o.value === changeType)!;
  const targetOptions = targetIdsFor(option.target, schedulingRequest);
  const needsWindow = [
    "trip_pickup_window",
    "trip_dropoff_window",
    "trip_appointment_time",
    "vehicle_availability_window",
    "driver_shift",
  ].includes(changeType);
  const needsEndField = changeType !== "trip_appointment_time";
  const canClear = changeType === "trip_dropoff_window" || changeType === "trip_appointment_time";

  const change = useMemo<OverrideChangeDTO | null>(() => {
    if (!targetId) return null;
    switch (changeType) {
      case "trip_pickup_window": {
        const start = toIsoOrNull(windowStart);
        const end = toIsoOrNull(windowEnd);
        if (!start || !end) return null;
        return {
          change_type: "trip_pickup_window",
          trip_id: targetId,
          new_pickup_window: { start, end },
        };
      }
      case "trip_dropoff_window": {
        if (clearOptionalValue) {
          return { change_type: "trip_dropoff_window", trip_id: targetId, new_dropoff_window: null };
        }
        const start = toIsoOrNull(windowStart);
        const end = toIsoOrNull(windowEnd);
        if (!start || !end) return null;
        return {
          change_type: "trip_dropoff_window",
          trip_id: targetId,
          new_dropoff_window: { start, end },
        };
      }
      case "trip_appointment_time": {
        if (clearOptionalValue) {
          return { change_type: "trip_appointment_time", trip_id: targetId, new_appointment_time: null };
        }
        const value = toIsoOrNull(windowStart);
        if (!value) return null;
        return { change_type: "trip_appointment_time", trip_id: targetId, new_appointment_time: value };
      }
      case "trip_required_vehicle_type":
        return {
          change_type: "trip_required_vehicle_type",
          trip_id: targetId,
          new_required_vehicle_type: vehicleType,
        };
      case "trip_passenger_count":
        return { change_type: "trip_passenger_count", trip_id: targetId, new_passenger_count: passengerCount };
      case "trip_wheelchair_passenger_count":
        return {
          change_type: "trip_wheelchair_passenger_count",
          trip_id: targetId,
          new_wheelchair_passenger_count: wheelchairCount,
        };
      case "trip_exclusion":
        return { change_type: "trip_exclusion", trip_id: targetId };
      case "vehicle_availability_window": {
        const start = toIsoOrNull(windowStart);
        const end = toIsoOrNull(windowEnd);
        if (!start || !end) return null;
        return {
          change_type: "vehicle_availability_window",
          vehicle_id: targetId,
          new_availability_window: { start, end },
        };
      }
      case "driver_shift": {
        const start = toIsoOrNull(windowStart);
        const end = toIsoOrNull(windowEnd);
        if (!start || !end) return null;
        return { change_type: "driver_shift", driver_id: targetId, new_shift: { start, end } };
      }
      default:
        return null;
    }
  }, [changeType, targetId, windowStart, windowEnd, clearOptionalValue, vehicleType, passengerCount, wheelchairCount]);

  // One idempotency key per distinct submitted command (docs/specs/manual-overrides.md's
  // Idempotency-Key decision): stable across re-renders/retries of the same command, replaced
  // only when the operator actually changes a field. Generated in an effect, not during render
  // (crypto.randomUUID() is impure) -- see React's rules on component/hook purity.
  const commandSignature = JSON.stringify({ change, reason });
  const [idempotencyKey, setIdempotencyKey] = useState<string | null>(null);
  const previousSignature = useRef<string | null>(null);
  useEffect(() => {
    if (previousSignature.current !== commandSignature) {
      previousSignature.current = commandSignature;
      setIdempotencyKey(crypto.randomUUID());
    }
  }, [commandSignature]);

  const canSubmit = change !== null && idempotencyKey !== null && status !== "loading";

  return (
    <form
      className="flex flex-col gap-3 rounded-md border border-ink-300 p-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!change || !idempotencyKey) return;
        onSubmit(
          baselineProposal.proposal_id,
          {
            baseline_proposal_fingerprint: baselineProposal.metadata.proposal_fingerprint,
            changes: [change],
            reason: reason || null,
          },
          idempotencyKey,
        );
      }}
    >
      <h4 className="text-sm font-semibold text-ink-900">Simulate change</h4>

      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">Override type</span>
        <select
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={changeType}
          onChange={(event) => {
            setChangeType(event.target.value as ChangeType);
            setTargetId("");
            setClearOptionalValue(false);
          }}
        >
          {CHANGE_TYPE_OPTIONS.map((o) => (
            <option key={o.value} value={o.value}>
              {o.label}
            </option>
          ))}
        </select>
      </label>

      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">
          Target {option.target} {targetOptions.length === 0 ? "(none known this session)" : ""}
        </span>
        <select
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={targetId}
          onChange={(event) => setTargetId(event.target.value)}
        >
          <option value="">Choose a {option.target}…</option>
          {targetOptions.map((id) => (
            <option key={id} value={id}>
              {id}
            </option>
          ))}
        </select>
      </label>

      {canClear ? (
        <label className="flex items-center gap-1.5 text-xs text-ink-500">
          <input
            type="checkbox"
            checked={clearOptionalValue}
            onChange={(event) => setClearOptionalValue(event.target.checked)}
          />
          Clear this value instead of setting a new one
        </label>
      ) : null}

      {needsWindow && !(canClear && clearOptionalValue) ? (
        <div className="flex gap-2">
          <label className="flex flex-1 flex-col gap-1 text-sm">
            <span className="font-medium text-ink-900">Start</span>
            <input
              type="datetime-local"
              className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
              value={windowStart}
              onChange={(event) => setWindowStart(event.target.value)}
            />
          </label>
          {needsEndField ? (
            <label className="flex flex-1 flex-col gap-1 text-sm">
              <span className="font-medium text-ink-900">End</span>
              <input
                type="datetime-local"
                className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
                value={windowEnd}
                onChange={(event) => setWindowEnd(event.target.value)}
              />
            </label>
          ) : null}
        </div>
      ) : null}

      {changeType === "trip_required_vehicle_type" ? (
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink-900">New required vehicle type</span>
          <select
            className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
            value={vehicleType}
            onChange={(event) => setVehicleType(event.target.value as "ambulatory" | "wheelchair")}
          >
            <option value="ambulatory">Ambulatory</option>
            <option value="wheelchair">Wheelchair</option>
          </select>
        </label>
      ) : null}

      {changeType === "trip_passenger_count" ? (
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink-900">New passenger count</span>
          <input
            type="number"
            className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
            value={passengerCount}
            onChange={(event) => setPassengerCount(Number(event.target.value))}
          />
        </label>
      ) : null}

      {changeType === "trip_wheelchair_passenger_count" ? (
        <label className="flex flex-col gap-1 text-sm">
          <span className="font-medium text-ink-900">New wheelchair passenger count</span>
          <input
            type="number"
            className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
            value={wheelchairCount}
            onChange={(event) => setWheelchairCount(Number(event.target.value))}
          />
        </label>
      ) : null}

      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-ink-900">Reason (optional)</span>
        <input
          type="text"
          className="rounded-md border border-ink-300 px-2 py-1.5 text-sm"
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>

      <Button type="submit" disabled={!canSubmit} className="self-start">
        {status === "loading" ? <Spinner /> : null}
        Simulate change
      </Button>
    </form>
  );
}
