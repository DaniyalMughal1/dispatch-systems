"use client";

import { useMemo, useState } from "react";

import type { ChangeJson, DayPayload, WhatIfIndexItem } from "@/lib/contract";
import { hhmm, signed } from "@/lib/format";
import { OPERATION_LABELS } from "@/lib/labels";
import type { LiveStatus } from "@/lib/whatifClient";

import styles from "./Day.module.css";

interface Props {
  day: DayPayload;
  activeId: string | null;
  live: LiveStatus | null;
  busy: boolean;
  onRecorded: (item: WhatIfIndexItem) => void;
  onLive: (changes: ChangeJson[], newTrip: string | null, title: string) => void;
}

const OPERATIONS = [...Object.keys(OPERATION_LABELS)];

function impact(item: WhatIfIndexItem): string {
  const parts = [`${item.scheduled} scheduled${item.scheduled_delta ? ` (${signed(item.scheduled_delta)})` : ""}`];
  if (item.lateness_delta_seconds) parts.push(`lateness ${signed(Math.round(item.lateness_delta_seconds / 60))} min`);
  parts.push(`${item.changed_trips} trip${item.changed_trips === 1 ? "" : "s"} changed`);
  return parts.join(" · ");
}

export function WhatIfPanel({ day, activeId, live, busy, onRecorded, onLive }: Props) {
  const [operation, setOperation] = useState<string>("vehicle_availability");
  const counts = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of day.what_ifs) map.set(item.operation, (map.get(item.operation) ?? 0) + 1);
    return map;
  }, [day.what_ifs]);
  const recorded = day.what_ifs.filter((w) => w.operation === operation);
  const meta = OPERATION_LABELS[operation]!;

  return (
    <div className={styles.detail}>
      <p className={styles.hint}>
        Every option is one of the engine&apos;s nine typed overrides, applied with{" "}
        <span className="mono">apply_manual_overrides</span> and solved again. Nothing else can be edited, because nothing
        else is implemented.
      </p>
      <div className={styles.opGrid} role="radiogroup" aria-label="Change type">
        {OPERATIONS.map((op) => (
          <button
            key={op}
            role="radio"
            aria-checked={operation === op}
            className={operation === op ? styles.opActive : styles.op}
            onClick={() => setOperation(op)}
          >
            <span>{OPERATION_LABELS[op]!.name}</span>
            <span className={styles.opCount}>{counts.get(op) ?? 0}</span>
          </button>
        ))}
      </div>
      <p className={styles.engineType}>
        {meta.engineType ? (
          <>
            Engine type <span className="mono">{meta.engineType}</span>
          </>
        ) : (
          "Not an override: the original request plus one trip, solved as a new input."
        )}
      </p>

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Recorded results</h4>
        <p className={styles.blockNote}>Solved by the real engine when this site was built. Loading one does not re-run anything.</p>
        <ul className={styles.recordedList}>
          {recorded.map((item) => (
            <li key={item.id}>
              <button
                className={activeId === item.id ? styles.recordedActive : styles.recorded}
                onClick={() => onRecorded(item)}
                disabled={busy}
              >
                <span className={styles.recordedTitle}>{item.title}</span>
                <span className={styles.recordedImpact}>{impact(item)}</span>
              </button>
            </li>
          ))}
        </ul>
      </section>

      <section className={styles.block}>
        <h4 className={styles.blockTitle}>Your own change</h4>
        {live?.available ? (
          <LiveForm day={day} operation={operation} busy={busy} onLive={onLive} />
        ) : (
          <p className={styles.blockNote}>
            {live === null ? "Checking for a live solver…" : `${live.detail} The recorded results above are real engine output.`}
          </p>
        )}
      </section>
    </div>
  );
}

function LiveForm({
  day,
  operation,
  busy,
  onLive,
}: {
  day: DayPayload;
  operation: string;
  busy: boolean;
  onLive: Props["onLive"];
}) {
  const request = day.scenario.request;
  const trips = request.trips;
  const [target, setTarget] = useState<string>("");
  const [param, setParam] = useState<string>("");

  const tripOptions = trips.map((t) => t.id);
  const vehicleOptions = request.vehicles.map((v) => v.id);
  const driverOptions = request.drivers.map((d) => d.id);

  let targets: string[] = tripOptions;
  let params: { value: string; label: string }[] = [];
  if (operation === "vehicle_availability") {
    targets = vehicleOptions;
    const v = request.vehicles.find((x) => x.id === (target || vehicleOptions[0]));
    if (v) {
      for (let t = v.availability[0] + 3600; t < v.availability[1]; t += 1800) params.push({ value: String(t), label: `available until ${hhmm(t)}` });
    }
  } else if (operation === "driver_shift") {
    targets = driverOptions;
    params = [
      { value: "late-60", label: "starts 1 h late" },
      { value: "late-120", label: "starts 2 h late" },
      { value: "early-60", label: "finishes 1 h early" },
      { value: "early-120", label: "finishes 2 h early" },
    ];
  } else if (operation === "pickup_window" || operation === "appointment_time") {
    params = [-30, -15, 15, 30, 45, 60].map((m) => ({ value: String(m), label: `${m > 0 ? "+" : "−"}${Math.abs(m)} min` }));
    if (operation === "appointment_time") targets = trips.filter((t) => t.appointment !== null).map((t) => t.id);
  } else if (operation === "dropoff_window") {
    targets = trips.filter((t) => t.appointment !== null || t.dropoff_window !== null).map((t) => t.id);
    params = [
      { value: "hard", label: "must arrive by the appointment" },
      { value: "none", label: "remove the drop-off window" },
    ];
  } else if (operation === "required_vehicle_type") {
    params = [
      { value: "wheelchair", label: "wheelchair-accessible vehicle" },
      { value: "ambulatory", label: "any vehicle" },
    ];
  } else if (operation === "passenger_count") {
    params = [1, 2, 3, 4].map((n) => ({ value: String(n), label: `${n} passenger${n > 1 ? "s" : ""}` }));
  } else if (operation === "wheelchair_passengers") {
    params = [0, 1, 2, 3].map((n) => ({ value: String(n), label: `${n} wheelchair passenger${n === 1 ? "" : "s"}` }));
  } else if (operation === "new_request") {
    targets = ["L01", "L02", "L03"];
  }
  const chosenTarget = targets.includes(target) ? target : (targets[0] ?? "");
  const chosenParam = params.find((p) => p.value === param)?.value ?? params[0]?.value ?? "";

  function build(): { changes: ChangeJson[]; newTrip: string | null; title: string } | null {
    const trip = trips.find((t) => t.id === chosenTarget);
    switch (operation) {
      case "vehicle_availability": {
        const v = request.vehicles.find((x) => x.id === chosenTarget)!;
        const end = Number(chosenParam);
        return { changes: [{ type: operation, vehicle_id: v.id, new_availability_window: [v.availability[0], end] }], newTrip: null, title: `${v.id} available until ${hhmm(end)}` };
      }
      case "driver_shift": {
        const d = request.drivers.find((x) => x.id === chosenTarget)!;
        const [kind, minutes] = chosenParam.split("-") as [string, string];
        const delta = Number(minutes) * 60;
        const shift = kind === "late" ? [d.shift[0] + delta, d.shift[1]] : [d.shift[0], d.shift[1] - delta];
        return { changes: [{ type: operation, driver_id: d.id, new_shift: shift }], newTrip: null, title: `Driver ${d.id.replace("D-", "")} ${kind === "late" ? "starts" : "finishes"} ${minutes} min ${kind}` };
      }
      case "pickup_window": {
        const delta = Number(chosenParam) * 60;
        return { changes: [{ type: operation, trip_id: trip!.id, new_pickup_window: [trip!.pickup_window[0] + delta, trip!.pickup_window[1] + delta] }], newTrip: null, title: `${trip!.id}: pickup window ${chosenParam} min` };
      }
      case "appointment_time": {
        const delta = Number(chosenParam) * 60;
        return { changes: [{ type: operation, trip_id: trip!.id, new_appointment_time: trip!.appointment! + delta }], newTrip: null, title: `${trip!.id}: appointment ${chosenParam} min` };
      }
      case "dropoff_window": {
        const window = chosenParam === "hard" && trip!.appointment ? [trip!.appointment - 2700, trip!.appointment] : null;
        return { changes: [{ type: operation, trip_id: trip!.id, new_dropoff_window: window }], newTrip: null, title: `${trip!.id}: ${chosenParam === "hard" ? "hard arrival window" : "no drop-off window"}` };
      }
      case "required_vehicle_type":
        return { changes: [{ type: operation, trip_id: trip!.id, new_required_vehicle_type: chosenParam }], newTrip: null, title: `${trip!.id}: needs ${chosenParam} vehicle` };
      case "passenger_count":
        return { changes: [{ type: operation, trip_id: trip!.id, new_passenger_count: Number(chosenParam) }], newTrip: null, title: `${trip!.id}: ${chosenParam} passengers` };
      case "wheelchair_passengers": {
        const n = Number(chosenParam);
        const changes: ChangeJson[] = [{ type: operation, trip_id: trip!.id, new_wheelchair_passenger_count: n }];
        if (n > 0 && trip!.vehicle_type !== "wheelchair") changes.push({ type: "required_vehicle_type", trip_id: trip!.id, new_required_vehicle_type: "wheelchair" });
        return { changes, newTrip: null, title: `${trip!.id}: ${n} wheelchair passenger${n === 1 ? "" : "s"}` };
      }
      case "trip_exclusion":
        return { changes: [{ type: operation, trip_id: trip!.id }], newTrip: null, title: `${trip!.id} cancelled` };
      case "new_request":
        return { changes: [], newTrip: chosenTarget, title: `New request ${chosenTarget}` };
      default:
        return null;
    }
  }

  return (
    <form
      className={styles.liveForm}
      onSubmit={(e) => {
        e.preventDefault();
        const built = build();
        if (built) onLive(built.changes, built.newTrip, built.title);
      }}
    >
      <label>
        <span>{operation === "vehicle_availability" ? "Vehicle" : operation === "driver_shift" ? "Driver" : operation === "new_request" ? "Request" : "Trip"}</span>
        <select id={`live-target-${operation}`} value={chosenTarget} onChange={(e) => setTarget(e.target.value)}>
          {targets.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </label>
      {params.length ? (
        <label>
          <span>Change</span>
          <select id={`live-param-${operation}`} value={chosenParam} onChange={(e) => setParam(e.target.value)}>
            {params.map((p) => (
              <option key={p.value} value={p.value}>
                {p.label}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      <button type="submit" className={styles.primary} disabled={busy}>
        Solve with the live engine
      </button>
    </form>
  );
}
