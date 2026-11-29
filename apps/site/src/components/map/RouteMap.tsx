"use client";

import "maplibre-gl/dist/maplibre-gl.css";

import type { GeoJSONSource, Map as MapLibreMap, MapLayerMouseEvent } from "maplibre-gl";
import { useEffect, useMemo, useRef, useState } from "react";

import { MAP_ATTRIBUTION, MAP_STYLE_URL } from "@/lib/config";
import { hhmm } from "@/lib/format";
import { darkStyle } from "@/lib/mapStyle";
import type { ProposalView, ViewSource } from "@/lib/model";
import { plannedPosition, tripLabel } from "@/lib/model";
import { CRITICAL, UNASSIGNED } from "@/lib/palette";

import styles from "./RouteMap.module.css";

export interface Selection {
  vehicle: string | null;
  trip: string | null;
}

interface Props {
  view: ProposalView<ViewSource>;
  selection: Selection;
  onSelect: (selection: Selection) => void;
  /** Planned vehicle positions at this instant (from the proposal), or null to hide them. */
  time: number | null;
  /** Before routes are revealed (README capture): show requests only. */
  showRoutes?: boolean;
  /** 0..1 progressive reveal of routes (README capture). */
  reveal?: number;
  className?: string;
  ariaLabel: string;
  fitKey?: string;
  /** "critical": unplaced trips are engine exceptions (red). "neutral": not yet assigned (grey). */
  unassignedTone?: "critical" | "neutral";
  /** Trips to mark red (for example, trips the validator flagged). */
  flaggedTrips?: Set<string>;
  /** Move the camera to the selected trip or vehicle (off for hover-driven highlighting). */
  followSelection?: boolean;
  /** Fixed camera, applied without animation (README capture). Overrides automatic framing. */
  camera?: { center: [number, number]; zoom: number } | null;
  /** Expose the map instance on window.__dispatchMap (README capture only). */
  exposeMap?: boolean;
}

interface HoverInfo {
  x: number;
  y: number;
  title: string;
  lines: string[];
}

interface Feature {
  type: "Feature";
  properties: Record<string, string | number>;
  geometry: { type: "Point"; coordinates: [number, number] } | { type: "LineString"; coordinates: [number, number][] };
}
interface FC {
  type: "FeatureCollection";
  features: Feature[];
}

function legsCollection(view: ProposalView<ViewSource>, reveal: number): FC {
  const cutoff =
    reveal >= 1 ? Infinity : view.timeRange[0] + (view.timeRange[1] - view.timeRange[0]) * reveal;
  return {
    type: "FeatureCollection",
    features: view.legs
      .filter((leg) => leg.start <= cutoff)
      .map((leg) => ({
        type: "Feature",
        properties: { vehicle: leg.vehicle, color: leg.color, kind: leg.kind, trip: leg.trip ?? "" },
        geometry: { type: "LineString", coordinates: leg.coordinates },
      })),
  };
}

function stopsCollection(
  view: ProposalView<ViewSource>,
  showRoutes: boolean,
  tone: "critical" | "neutral",
  flagged: Set<string> | undefined,
  reveal = 1,
): FC {
  const colorByVehicle = new Map(view.vehicles.map((v) => [v.id, v.color]));
  const features: Feature[] = [];
  const cutoff =
    showRoutes || reveal >= 1 ? Infinity : view.timeRange[0] + (view.timeRange[1] - view.timeRange[0]) * reveal;
  for (const trip of view.trips.values()) {
    if (trip.request.pickup_window[0] > cutoff) continue;
    const vehicle = trip.assignment?.vehicle ?? "";
    const flaggedTrip = flagged?.has(trip.id) ?? false;
    if (!showRoutes) {
      // Requests only (before any plan is shown): no trip is marked as placed or unplaced yet.
      const neutral = { trip: trip.id, vehicle: "", color: UNASSIGNED, unscheduled: 0 };
      features.push({ type: "Feature", properties: { ...neutral, role: "pickup" }, geometry: { type: "Point", coordinates: [trip.pickup.lng, trip.pickup.lat] } });
      features.push({ type: "Feature", properties: { ...neutral, role: "dropoff" }, geometry: { type: "Point", coordinates: [trip.dropoff.lng, trip.dropoff.lat] } });
      continue;
    }
    const color = flaggedTrip
      ? CRITICAL
      : !trip.assignment
        ? tone === "critical"
          ? CRITICAL
          : UNASSIGNED
        : showRoutes
          ? (colorByVehicle.get(vehicle) ?? UNASSIGNED)
          : UNASSIGNED;
    const unscheduled = (!trip.assignment && tone === "critical") || flaggedTrip ? 1 : 0;
    const base = { trip: trip.id, vehicle, color, unscheduled };
    features.push({
      type: "Feature",
      properties: { ...base, role: "pickup" },
      geometry: { type: "Point", coordinates: [trip.pickup.lng, trip.pickup.lat] },
    });
    features.push({
      type: "Feature",
      properties: { ...base, role: "dropoff" },
      geometry: { type: "Point", coordinates: [trip.dropoff.lng, trip.dropoff.lat] },
    });
  }
  return { type: "FeatureCollection", features };
}

function unscheduledLinks(view: ProposalView<ViewSource>): FC {
  return {
    type: "FeatureCollection",
    features: view.unscheduled.map((trip) => ({
      type: "Feature",
      properties: { trip: trip.id },
      geometry: {
        type: "LineString",
        coordinates: [
          [trip.pickup.lng, trip.pickup.lat],
          [trip.dropoff.lng, trip.dropoff.lat],
        ],
      },
    })),
  };
}

function depotsCollection(view: ProposalView<ViewSource>): FC {
  const depots = new Set(view.vehicles.map((v) => v.lane.start_stop));
  return {
    type: "FeatureCollection",
    features: [...depots].map((id) => {
      const stop = view.stops.get(id)!;
      return {
        type: "Feature",
        properties: { label: stop.label.replace("Depot · ", "") },
        geometry: { type: "Point", coordinates: [stop.lng, stop.lat] },
      };
    }),
  };
}

function vehiclesCollection(view: ProposalView<ViewSource>, time: number | null): FC {
  if (time === null) return { type: "FeatureCollection", features: [] };
  return {
    type: "FeatureCollection",
    features: view.vehicles.flatMap((v) => {
      const within = time >= v.lane.availability[0] && time <= v.lane.availability[1];
      const position = plannedPosition(view, v.id, time);
      if (!position || !within) return [];
      return [
        {
          type: "Feature" as const,
          properties: { vehicle: v.id, color: v.color },
          geometry: { type: "Point" as const, coordinates: position },
        },
      ];
    }),
  };
}

function bounds(view: ProposalView<ViewSource>): [[number, number], [number, number]] {
  const pts = [...view.trips.values()].flatMap((t) => [
    [t.pickup.lng, t.pickup.lat],
    [t.dropoff.lng, t.dropoff.lat],
  ]);
  for (const v of view.vehicles) {
    const s = view.stops.get(v.lane.start_stop)!;
    pts.push([s.lng, s.lat]);
  }
  const lngs = pts.map((p) => p[0]!);
  const lats = pts.map((p) => p[1]!);
  return [
    [Math.min(...lngs), Math.min(...lats)],
    [Math.max(...lngs), Math.max(...lats)],
  ];
}

export function RouteMap({
  view,
  selection,
  onSelect,
  time,
  showRoutes = true,
  reveal = 1,
  className,
  ariaLabel,
  fitKey,
  unassignedTone = "critical",
  flaggedTrips,
  followSelection = true,
  camera = null,
  exposeMap = false,
}: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false);
  const [failed, setFailed] = useState<string | null>(null);
  const [hover, setHover] = useState<HoverInfo | null>(null);
  const viewRef = useRef(view);
  const onSelectRef = useRef(onSelect);
  const selectionRef = useRef(selection);
  useEffect(() => {
    viewRef.current = view;
    onSelectRef.current = onSelect;
    selectionRef.current = selection;
  });

  const initialBounds = useMemo(() => bounds(view), [view]);

  // Create the map once.
  useEffect(() => {
    let cancelled = false;
    let map: MapLibreMap | null = null;
    (async () => {
      const maplibre = (await import("maplibre-gl")).default;
      if (cancelled || !containerRef.current) return;
      try {
        map = new maplibre.Map({
          container: containerRef.current,
          style: MAP_STYLE_URL || darkStyle(),
          bounds: initialBounds,
          fitBoundsOptions: { padding: 40 },
          attributionControl: false,
          dragRotate: false,
          pitchWithRotate: false,
          cooperativeGestures: true,
          maxZoom: 16,
          minZoom: 8,
          fadeDuration: 0,
        });
      } catch (error) {
        setFailed(error instanceof Error ? error.message : "The map could not start (WebGL unavailable).");
        return;
      }
      map.addControl(
        new maplibre.AttributionControl({ compact: true, ...(MAP_ATTRIBUTION ? { customAttribution: MAP_ATTRIBUTION } : {}) }),
        "bottom-right",
      );
      map.addControl(new maplibre.NavigationControl({ showCompass: false }), "top-right");
      map.touchZoomRotate.disableRotation();
      map.on("error", (e) => {
        // Tile or glyph failures degrade the basemap only; routes still render.
        if (process.env.NODE_ENV !== "production") console.warn("map:", e.error?.message);
      });
      map.on("load", () => {
        if (!map || cancelled) return;
        const m = map;
        m.addSource("legs", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addSource("unscheduled-links", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addSource("stops", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addSource("depots", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
        m.addSource("vehicles", { type: "geojson", data: { type: "FeatureCollection", features: [] } });

        m.addLayer({
          id: "legs-travel",
          type: "line",
          source: "legs",
          filter: ["==", ["get", "kind"], "travel"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": ["get", "color"], "line-width": 1.6, "line-dasharray": [1.2, 1.6], "line-opacity": 0.55 },
        });
        m.addLayer({
          id: "legs-ride-casing",
          type: "line",
          source: "legs",
          filter: ["==", ["get", "kind"], "ride"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": "#0c0f13", "line-width": 5.5, "line-opacity": 0.9 },
        });
        m.addLayer({
          id: "legs-ride",
          type: "line",
          source: "legs",
          filter: ["==", ["get", "kind"], "ride"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: { "line-color": ["get", "color"], "line-width": 2.6 },
        });
        m.addLayer({
          id: "unscheduled-links",
          type: "line",
          source: "unscheduled-links",
          paint: { "line-color": CRITICAL, "line-width": 1.4, "line-dasharray": [1, 2], "line-opacity": 0.8 },
        });
        m.addLayer({
          id: "depots",
          type: "circle",
          source: "depots",
          paint: {
            "circle-radius": 5,
            "circle-color": "#0c0f13",
            "circle-stroke-color": "#8b93a1",
            "circle-stroke-width": 1.5,
          },
        });
        m.addLayer({
          id: "depot-labels",
          type: "symbol",
          source: "depots",
          minzoom: 10.5,
          layout: {
            "text-field": ["concat", "Depot · ", ["get", "label"]],
            "text-font": ["Noto Sans Regular"],
            "text-size": 10,
            "text-offset": [0, 1.2],
            "text-anchor": "top",
          },
          paint: { "text-color": "#8b93a1", "text-halo-color": "#0c0f13", "text-halo-width": 1.2 },
        });
        m.addLayer({
          id: "dropoffs",
          type: "circle",
          source: "stops",
          filter: ["==", ["get", "role"], "dropoff"],
          paint: {
            "circle-radius": ["case", ["==", ["get", "unscheduled"], 1], 5.5, 4.5],
            "circle-color": "#0c0f13",
            "circle-stroke-color": ["get", "color"],
            "circle-stroke-width": 2,
          },
        });
        m.addLayer({
          id: "pickups",
          type: "circle",
          source: "stops",
          filter: ["==", ["get", "role"], "pickup"],
          paint: {
            "circle-radius": ["case", ["==", ["get", "unscheduled"], 1], 5.5, 4],
            "circle-color": ["case", ["==", ["get", "unscheduled"], 1], "#0c0f13", ["get", "color"]],
            "circle-stroke-color": ["case", ["==", ["get", "unscheduled"], 1], CRITICAL, "#0c0f13"],
            "circle-stroke-width": ["case", ["==", ["get", "unscheduled"], 1], 2, 1],
          },
        });
        m.addLayer({
          id: "trip-labels",
          type: "symbol",
          source: "stops",
          filter: ["==", ["get", "role"], "pickup"],
          minzoom: 12,
          layout: {
            "text-field": ["get", "trip"],
            "text-font": ["Noto Sans Regular"],
            "text-size": 10,
            "text-offset": [0, -1.1],
            "text-anchor": "bottom",
            "text-allow-overlap": false,
          },
          paint: { "text-color": "#a7afba", "text-halo-color": "#0c0f13", "text-halo-width": 1.4 },
        });
        m.addLayer({
          id: "vehicles",
          type: "circle",
          source: "vehicles",
          paint: {
            "circle-radius": 7,
            "circle-color": ["get", "color"],
            "circle-stroke-color": "#eceef1",
            "circle-stroke-width": 1.5,
          },
        });
        m.addLayer({
          id: "vehicle-labels",
          type: "symbol",
          source: "vehicles",
          layout: {
            "text-field": ["get", "vehicle"],
            "text-font": ["Noto Sans Regular"],
            "text-size": 10,
            "text-offset": [0, -1.35],
            "text-anchor": "bottom",
            "text-allow-overlap": true,
          },
          paint: { "text-color": "#eceef1", "text-halo-color": "#0c0f13", "text-halo-width": 1.6 },
        });

        const describe = (event: MapLayerMouseEvent): HoverInfo | null => {
          const feature = event.features?.[0];
          if (!feature) return null;
          const v = viewRef.current;
          const props = feature.properties as Record<string, string | number>;
          const trip = props.trip ? v.trips.get(String(props.trip)) : undefined;
          if (feature.layer.id === "legs-ride" || feature.layer.id === "legs-travel") {
            const vehicle = v.vehicles.find((x) => x.id === props.vehicle);
            const kind = props.kind === "ride" ? `Rider aboard · ${props.trip}` : `Driving empty${props.trip ? ` to ${props.trip}` : " back to depot"}`;
            return { x: event.point.x, y: event.point.y, title: vehicle?.unit.label ?? String(props.vehicle), lines: [kind] };
          }
          if (!trip) return null;
          const role = props.role === "pickup" ? "Pickup" : "Drop-off";
          const lines = [tripLabel(trip)];
          if (trip.assignment) {
            lines.push(
              `${role} ${hhmm(props.role === "pickup" ? trip.assignment.pickup : trip.assignment.dropoff)} · ${trip.assignment.vehicle}`,
            );
          } else {
            lines.push("Not scheduled");
          }
          return { x: event.point.x, y: event.point.y, title: `${trip.id} · ${role.toLowerCase()}`, lines };
        };
        for (const layer of ["pickups", "dropoffs", "legs-ride", "legs-travel"]) {
          m.on("mousemove", layer, (e) => {
            m.getCanvas().style.cursor = "pointer";
            setHover(describe(e));
          });
          m.on("mouseleave", layer, () => {
            m.getCanvas().style.cursor = "";
            setHover(null);
          });
        }
        m.on("click", (e) => {
          const hits = m.queryRenderedFeatures(e.point, { layers: ["pickups", "dropoffs", "legs-ride", "legs-travel", "vehicles"] });
          const hit = hits[0];
          if (!hit) {
            onSelectRef.current({ vehicle: null, trip: null });
            return;
          }
          const props = hit.properties as Record<string, string>;
          if (hit.layer.id === "vehicles") onSelectRef.current({ vehicle: props.vehicle ?? null, trip: null });
          else if (hit.layer.id === "legs-travel") onSelectRef.current({ vehicle: props.vehicle ?? null, trip: null });
          else onSelectRef.current({ vehicle: props.vehicle || null, trip: props.trip || null });
        });
        setReady(true);
      });
      mapRef.current = map;
      if (exposeMap) (window as unknown as { __dispatchMap?: MapLibreMap }).__dispatchMap = map;
    })();
    return () => {
      cancelled = true;
      map?.remove();
      mapRef.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- create once
  }, []);

  // Data.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    (map.getSource("legs") as GeoJSONSource).setData(showRoutes ? legsCollection(view, reveal) : { type: "FeatureCollection", features: [] });
    (map.getSource("stops") as GeoJSONSource).setData(stopsCollection(view, showRoutes, unassignedTone, flaggedTrips, reveal));
    (map.getSource("unscheduled-links") as GeoJSONSource).setData(
      showRoutes && unassignedTone === "critical" ? unscheduledLinks(view) : { type: "FeatureCollection", features: [] },
    );
    (map.getSource("depots") as GeoJSONSource).setData(depotsCollection(view));
  }, [ready, view, showRoutes, reveal, unassignedTone, flaggedTrips]);

  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    (map.getSource("vehicles") as GeoJSONSource).setData(vehiclesCollection(view, time));
  }, [ready, view, time]);

  // Selection emphasis.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const { vehicle, trip } = selection;
    const focusVehicle = vehicle ?? (trip ? (view.trips.get(trip)?.assignment?.vehicle ?? null) : null);
    const dim = (base: number, dimmed: number) =>
      focusVehicle ? (["case", ["==", ["get", "vehicle"], focusVehicle], base, dimmed] as never) : base;
    map.setPaintProperty("legs-ride", "line-opacity", dim(1, 0.12));
    map.setPaintProperty("legs-ride-casing", "line-opacity", dim(0.9, 0.1));
    map.setPaintProperty("legs-travel", "line-opacity", dim(0.85, 0.06));
    map.setPaintProperty(
      "legs-ride",
      "line-width",
      trip ? (["case", ["==", ["get", "trip"], trip], 5, 2.6] as never) : focusVehicle ? 3.2 : 2.6,
    );
    const stopOpacity = trip
      ? (["case", ["==", ["get", "trip"], trip], 1, ["==", ["get", "vehicle"], focusVehicle ?? "_"], 0.8, 0.22] as never)
      : focusVehicle
        ? (["case", ["==", ["get", "vehicle"], focusVehicle], 1, ["==", ["get", "unscheduled"], 1], 0.7, 0.22] as never)
        : 1;
    for (const layer of ["pickups", "dropoffs"]) {
      map.setPaintProperty(layer, "circle-opacity", stopOpacity);
      map.setPaintProperty(layer, "circle-stroke-opacity", stopOpacity);
      const base = layer === "pickups" ? 4 : 4.5;
      map.setPaintProperty(
        layer,
        "circle-radius",
        trip
          ? (["case", ["==", ["get", "trip"], trip], 8, ["==", ["get", "unscheduled"], 1], 5.5, base] as never)
          : (["case", ["==", ["get", "unscheduled"], 1], 5.5, base] as never),
      );
    }
    map.setPaintProperty("trip-labels", "text-opacity", stopOpacity);
    map.setLayoutProperty("trip-labels", "visibility", "visible");
    map.setFilter(
      "trip-labels",
      trip
        ? ["all", ["==", ["get", "role"], "pickup"], ["==", ["get", "trip"], trip]]
        : focusVehicle
          ? ["all", ["==", ["get", "role"], "pickup"], ["==", ["get", "vehicle"], focusVehicle]]
          : ["==", ["get", "role"], "pickup"],
    );
    map.setLayerZoomRange("trip-labels", trip || focusVehicle ? 9 : 12, 24);
  }, [ready, selection, view]);

  // Fixed camera (capture): jump without animation so every frame is deterministic.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !camera) return;
    map.jumpTo({ center: camera.center, zoom: camera.zoom });
  }, [ready, camera]);

  // Camera: refit when the proposal or the focus changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || camera) return;
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    let target = bounds(view);
    if (!followSelection) {
      map.resize();
      map.fitBounds(target, { padding: 36, maxZoom: 14, duration: reduce ? 0 : 450 });
      return;
    }
    if (selection.trip) {
      const t = view.trips.get(selection.trip);
      if (t) {
        target = [
          [Math.min(t.pickup.lng, t.dropoff.lng), Math.min(t.pickup.lat, t.dropoff.lat)],
          [Math.max(t.pickup.lng, t.dropoff.lng), Math.max(t.pickup.lat, t.dropoff.lat)],
        ];
      }
    } else if (selection.vehicle) {
      const coords = view.legs.filter((l) => l.vehicle === selection.vehicle).flatMap((l) => l.coordinates);
      if (coords.length) {
        target = [
          [Math.min(...coords.map((c) => c[0])), Math.min(...coords.map((c) => c[1]))],
          [Math.max(...coords.map((c) => c[0])), Math.max(...coords.map((c) => c[1]))],
        ];
      }
    }
    map.resize();
    map.fitBounds(target, { padding: selection.trip ? 120 : 36, maxZoom: 14, duration: reduce ? 0 : 650 });
    // eslint-disable-next-line react-hooks/exhaustive-deps -- refit on focus or fitKey only
  }, [ready, followSelection ? selection.vehicle : null, followSelection ? selection.trip : null, fitKey]);

  // Keep the whole day framed when the container changes size and nothing is focused.
  useEffect(() => {
    const el = containerRef.current;
    const map = mapRef.current;
    if (!ready || !el || !map) return;
    let frame = 0;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        map.resize();
        if (!selectionRef.current.trip && !selectionRef.current.vehicle) {
          map.fitBounds(bounds(viewRef.current), { padding: 36, maxZoom: 14, duration: 0 });
        }
      });
    });
    if (!camera) observer.observe(el);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [ready, camera]);

  return (
    <div className={`${styles.wrap} ${className ?? ""}`}>
      <div ref={containerRef} className={styles.map} role="region" aria-label={ariaLabel} />
      {!ready && !failed ? <div className={styles.loading}>Loading map…</div> : null}
      {failed ? (
        <div className={styles.failed}>
          <p>The interactive map could not start in this browser.</p>
          <p className={styles.failedDetail}>{failed}</p>
          <p className={styles.failedDetail}>The timeline and every panel below still show the full schedule.</p>
        </div>
      ) : null}
      {hover ? (
        <div className={styles.tooltip} style={{ left: hover.x + 14, top: hover.y + 14 }} role="tooltip">
          <div className={styles.tooltipTitle}>{hover.title}</div>
          {hover.lines.map((line) => (
            <div key={line} className={styles.tooltipLine}>
              {line}
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
