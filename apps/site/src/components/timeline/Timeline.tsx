"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import { duration, hhmm, windowLabel } from "@/lib/format";
import type { ProposalView, TripView, ViewSource } from "@/lib/model";
import { CRITICAL } from "@/lib/palette";

import type { Selection } from "../map/RouteMap";
import styles from "./Timeline.module.css";

interface Props {
  view: ProposalView<ViewSource>;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  time: number | null;
  onTime?: (time: number) => void;
  /** 0..1 progressive reveal (README capture). */
  reveal?: number;
  /** Trips that changed against a comparison baseline (outlined). */
  changedTrips?: Set<string>;
  laneHeight?: number;
  showUnscheduledLane?: boolean;
  /** Trips to outline in red (validator findings in the challenge). */
  flaggedTrips?: Set<string>;
  unscheduledLabel?: string;
}

interface Tip {
  x: number;
  y: number;
  title: string;
  lines: string[];
}

const LABEL_W = 132;
const AXIS_H = 26;

export function Timeline({
  view,
  selection,
  onSelect,
  time,
  onTime,
  reveal = 1,
  changedTrips,
  laneHeight = 30,
  showUnscheduledLane = true,
  flaggedTrips,
  unscheduledLabel = "Not scheduled",
}: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(900);
  const [tip, setTip] = useState<Tip | null>(null);
  const dragging = useRef(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => {
      if (entry) setWidth(Math.max(480, Math.floor(entry.contentRect.width)));
    });
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  const [t0, t1] = useMemo(() => {
    const start = Math.floor(view.timeRange[0] / 3600) * 3600;
    const end = Math.ceil(view.timeRange[1] / 3600) * 3600;
    return [start, end];
  }, [view.timeRange]);
  const plotW = width - LABEL_W - 12;
  const x = (t: number) => LABEL_W + ((t - t0) / (t1 - t0)) * plotW;
  const lanes = view.vehicles;
  const unscheduledRows = showUnscheduledLane && view.unscheduled.length > 0 ? 1 : 0;
  const height = AXIS_H + (lanes.length + unscheduledRows) * laneHeight + 8;
  const revealCut = reveal >= 1 ? Infinity : t0 + (t1 - t0) * reveal;
  const hours: number[] = [];
  for (let t = t0; t <= t1; t += 3600) hours.push(t);

  const focusVehicle =
    selection.vehicle ?? (selection.trip ? (view.trips.get(selection.trip)?.assignment?.vehicle ?? null) : null);
  const selectedTrip: TripView | undefined = selection.trip ? view.trips.get(selection.trip) : undefined;

  function timeAt(clientX: number): number {
    const rect = ref.current!.getBoundingClientRect();
    const px = clientX - rect.left;
    const f = Math.min(1, Math.max(0, (px - LABEL_W) / plotW));
    return Math.round((t0 + f * (t1 - t0)) / 60) * 60;
  }

  function showTip(event: React.MouseEvent, title: string, lines: string[]) {
    const rect = ref.current!.getBoundingClientRect();
    setTip({ x: event.clientX - rect.left, y: event.clientY - rect.top, title, lines });
  }

  const laneY = (i: number) => AXIS_H + i * laneHeight;

  return (
    <div className={styles.wrap} ref={ref}>
      <svg
        className={styles.svg}
        width={width}
        height={height}
        role="img"
        aria-label="Vehicle timeline: one lane per vehicle from shift start to shift end"
        onMouseLeave={() => setTip(null)}
        onPointerMove={(e) => {
          if (dragging.current && onTime) onTime(timeAt(e.clientX));
        }}
        onPointerUp={() => {
          dragging.current = false;
        }}
      >
        <defs>
          <pattern id="tl-hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="rgba(255,255,255,0.07)" strokeWidth="2" />
          </pattern>
          <pattern id="tl-hatch-red" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <line x1="0" y1="0" x2="0" y2="6" stroke="rgba(229,72,77,0.35)" strokeWidth="2" />
          </pattern>
        </defs>

        {/* Hour grid and axis */}
        <rect
          x={LABEL_W}
          y={0}
          width={plotW}
          height={AXIS_H}
          fill="transparent"
          className={onTime ? styles.axisHit : undefined}
          onPointerDown={(e) => {
            if (!onTime) return;
            dragging.current = true;
            (e.target as Element).setPointerCapture?.(e.pointerId);
            onTime(timeAt(e.clientX));
          }}
        />
        {hours.map((h) => (
          <g key={h}>
            <line x1={x(h)} x2={x(h)} y1={AXIS_H - 6} y2={height - 6} className={styles.grid} />
            <text x={x(h)} y={14} className={styles.axisLabel} textAnchor="middle">
              {hhmm(h)}
            </text>
          </g>
        ))}

        {lanes.map((v, i) => {
          const y = laneY(i);
          const usableStart = Math.max(v.lane.shift[0], v.lane.availability[0]);
          const usableEnd = Math.min(v.lane.shift[1], v.lane.availability[1]);
          const reduced =
            v.lane.availability[1] < v.lane.shift[1] || v.lane.availability[0] > v.lane.shift[0] ||
            v.lane.shift[1] < v.lane.availability[1] || v.lane.shift[0] > v.lane.availability[0];
          const dim = focusVehicle && focusVehicle !== v.id;
          return (
            <g key={v.id} opacity={dim ? 0.32 : 1} className={styles.lane}>
              <rect
                x={0}
                y={y + 2}
                width={width}
                height={laneHeight - 4}
                fill={focusVehicle === v.id ? "rgba(255,255,255,0.035)" : "transparent"}
                onClick={() => onSelect({ vehicle: focusVehicle === v.id && !selection.trip ? null : v.id, trip: null })}
                className={styles.laneHit}
              />
              <g
                onClick={() => onSelect({ vehicle: focusVehicle === v.id && !selection.trip ? null : v.id, trip: null })}
                className={styles.laneLabel}
              >
                <rect x={10} y={y + laneHeight / 2 - 5} width={10} height={10} rx={2} fill={v.color} />
                <text x={28} y={y + laneHeight / 2 + 4} className={styles.vehicleId}>
                  {v.id}
                </text>
                <text x={52} y={y + laneHeight / 2 + 4} className={styles.vehicleMeta}>
                  {v.unit.type === "wheelchair" ? `WC ×${v.unit.wheelchair_positions}` : `${v.unit.seats} seats`}
                </text>
              </g>
              {/* Outside the usable window: hatched. A what-if reduction is hatched red. */}
              <rect x={LABEL_W} y={y + 6} width={Math.max(0, x(usableStart) - LABEL_W)} height={laneHeight - 12} fill="url(#tl-hatch)" />
              <rect x={x(usableEnd)} y={y + 6} width={Math.max(0, LABEL_W + plotW - x(usableEnd))} height={laneHeight - 12} fill={reduced ? "url(#tl-hatch-red)" : "url(#tl-hatch)"} />
              <line x1={x(usableStart)} x2={x(usableEnd)} y1={y + laneHeight / 2} y2={y + laneHeight / 2} className={styles.shiftLine} />
              <line x1={x(usableStart)} x2={x(usableStart)} y1={y + 7} y2={y + laneHeight - 7} className={styles.shiftEdge} />
              <line x1={x(usableEnd)} x2={x(usableEnd)} y1={y + 7} y2={y + laneHeight - 7} className={reduced ? styles.shiftEdgeReduced : styles.shiftEdge} />
              {v.lane.segments
                .filter((s) => s.start <= revealCut)
                .map((s) => {
                  const sx = x(s.start);
                  const sw = Math.max(1.5, x(Math.min(s.end, revealCut)) - sx);
                  const cy = y + laneHeight / 2;
                  if (s.kind === "ride") {
                    const trip = view.trips.get(s.trip!);
                    const active = selection.trip === s.trip;
                    const changed = changedTrips?.has(s.trip!);
                    const flagged = flaggedTrips?.has(s.trip!);
                    const late = (trip?.assignment?.lateness_seconds ?? 0) > 0;
                    return (
                      <g key={`r-${s.trip}`}>
                        <rect
                          x={sx}
                          y={cy - 6}
                          width={sw}
                          height={12}
                          rx={2.5}
                          fill={v.color}
                          opacity={selection.trip && !active ? 0.55 : 1}
                          stroke={flagged ? CRITICAL : active ? "#eceef1" : changed ? "#eceef1" : "none"}
                          strokeWidth={active || flagged ? 1.8 : 1}
                          strokeDasharray={changed && !active ? "2 2" : undefined}
                          className={styles.ride}
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelect({ vehicle: v.id, trip: s.trip ?? null });
                          }}
                          onMouseMove={(e) =>
                            trip &&
                            showTip(e, `${trip.id} · ${v.id}`, [
                              `${trip.pickup.label} → ${trip.dropoff.label}`,
                              `Pickup ${hhmm(s.start)} · drop-off ${hhmm(s.end)}`,
                              `Window ${windowLabel(trip.request.pickup_window)}${trip.wheelchair ? " · wheelchair" : ""}`,
                              ...(late ? [`Late ${duration(trip.assignment!.lateness_seconds!)} for the appointment`] : []),
                            ])
                          }
                          onMouseLeave={() => setTip(null)}
                        />
                        {sw > 26 ? (
                          <text x={sx + 4} y={cy + 3.5} className={styles.rideLabel} pointerEvents="none">
                            {s.trip}
                          </text>
                        ) : null}
                        {late ? <circle cx={sx + sw} cy={cy - 7} r={2.6} fill="var(--warn)" pointerEvents="none" /> : null}
                      </g>
                    );
                  }
                  if (s.kind === "travel") {
                    return (
                      <line
                        key={`t-${s.start}`}
                        x1={sx}
                        x2={sx + sw}
                        y1={cy}
                        y2={cy}
                        stroke={v.color}
                        strokeWidth={1.6}
                        strokeDasharray="2 2.5"
                        opacity={0.9}
                        onMouseMove={(e) =>
                          showTip(e, `${v.id} · driving empty`, [
                            `${hhmm(s.start)}–${hhmm(s.end)} · ${duration(s.seconds ?? s.end - s.start)}`,
                            s.before ? `to pickup ${s.before}` : "back to the depot",
                          ])
                        }
                        onMouseLeave={() => setTip(null)}
                        className={styles.travel}
                      />
                    );
                  }
                  return (
                    <line
                      key={`w-${s.start}`}
                      x1={sx}
                      x2={sx + sw}
                      y1={cy}
                      y2={cy}
                      className={styles.wait}
                      onMouseMove={(e) =>
                        showTip(e, `${v.id} · waiting`, [
                          `${hhmm(s.start)}–${hhmm(s.end)} · ${duration(s.end - s.start)}`,
                          `at the pickup for ${s.before}, until its scheduled time`,
                        ])
                      }
                      onMouseLeave={() => setTip(null)}
                    />
                  );
                })}
            </g>
          );
        })}

        {unscheduledRows ? (
          <g>
            <text x={10} y={laneY(lanes.length) + laneHeight / 2 + 4} className={styles.unscheduledLabel}>
              {unscheduledLabel}
            </text>
            {view.unscheduled.map((trip) => {
              const [ws, we] = trip.request.pickup_window;
              const y = laneY(lanes.length);
              const active = selection.trip === trip.id;
              return (
                <g
                  key={trip.id}
                  className={styles.ride}
                  onClick={() => onSelect({ vehicle: null, trip: trip.id })}
                  onMouseMove={(e) =>
                    showTip(e, `${trip.id} · not scheduled`, [
                      `${trip.pickup.label} → ${trip.dropoff.label}`,
                      `Pickup window ${windowLabel(trip.request.pickup_window)}`,
                    ])
                  }
                  onMouseLeave={() => setTip(null)}
                >
                  <rect
                    x={x(ws)}
                    y={y + laneHeight / 2 - 7}
                    width={Math.max(4, x(we) - x(ws))}
                    height={14}
                    rx={3}
                    fill={active ? "rgba(229,72,77,0.25)" : "url(#tl-hatch-red)"}
                    stroke={CRITICAL}
                    strokeWidth={active ? 1.6 : 1}
                    strokeDasharray={active ? undefined : "3 2"}
                  />
                  <text x={x(we) + 5} y={y + laneHeight / 2 + 4} className={styles.unscheduledTrip}>
                    {trip.id}
                  </text>
                </g>
              );
            })}
          </g>
        ) : null}

        {/* Selected trip: its pickup window, drop-off window and appointment on its lane. */}
        {selectedTrip ? (() => {
          const laneIndex = selectedTrip.assignment
            ? lanes.findIndex((v) => v.id === selectedTrip.assignment!.vehicle)
            : lanes.length;
          if (laneIndex < 0) return null;
          const y = laneY(laneIndex);
          const [ws, we] = selectedTrip.request.pickup_window;
          const dw = selectedTrip.request.dropoff_window;
          const appt = selectedTrip.request.appointment;
          return (
            <g pointerEvents="none">
              <rect x={x(ws)} y={y + 2} width={Math.max(2, x(we) - x(ws))} height={laneHeight - 4} className={styles.window} rx={3} />
              <text x={x(ws)} y={y + 1} className={styles.windowLabel}>
                pickup window
              </text>
              {dw ? <rect x={x(dw[0])} y={y + 2} width={Math.max(2, x(dw[1]) - x(dw[0]))} height={laneHeight - 4} className={styles.windowDropoff} rx={3} /> : null}
              {appt ? (
                <g>
                  <line x1={x(appt)} x2={x(appt)} y1={y + 1} y2={y + laneHeight - 1} className={styles.appointment} />
                  <text x={x(appt) + 3} y={y + laneHeight - 2} className={styles.windowLabel}>
                    appt {hhmm(appt)}
                  </text>
                </g>
              ) : null}
            </g>
          );
        })() : null}

        {time !== null ? (
          <g pointerEvents="none">
            <line x1={x(time)} x2={x(time)} y1={AXIS_H - 4} y2={height - 6} className={styles.cursor} />
            <rect x={x(time) - 20} y={2} width={40} height={16} rx={3} className={styles.cursorTag} />
            <text x={x(time)} y={14} textAnchor="middle" className={styles.cursorText}>
              {hhmm(time)}
            </text>
          </g>
        ) : null}
      </svg>
      {tip ? (
        <div
          className={styles.tip}
          style={{ left: Math.min(tip.x + 14, width - 270), top: tip.y + 16 }}
          role="tooltip"
        >
          <div className={styles.tipTitle}>{tip.title}</div>
          {tip.lines.map((line) => (
            <div key={line}>{line}</div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
