import type { StyleSpecification } from "maplibre-gl";

import { MAP_GLYPHS_URL, MAP_TILES_URL } from "./config";

/**
 * A deliberately quiet dark basemap over any OpenMapTiles-schema vector source (OpenFreeMap by
 * default). Roads and water give orientation; labels stay sparse so vehicle routes carry the
 * colour. Swap the source with NEXT_PUBLIC_MAP_TILES_URL, or the whole style with
 * NEXT_PUBLIC_MAP_STYLE_URL.
 */
const polygon: ["match", ["geometry-type"], string[], boolean, boolean] = [
  "match",
  ["geometry-type"],
  ["MultiPolygon", "Polygon"],
  true,
  false,
];
const line: ["match", ["geometry-type"], string[], boolean, boolean] = [
  "match",
  ["geometry-type"],
  ["LineString", "MultiLineString"],
  true,
  false,
];
const name = ["coalesce", ["get", "name_en"], ["get", "name"]];

export function darkStyle(): StyleSpecification {
  return {
    version: 8,
    glyphs: MAP_GLYPHS_URL,
    sources: {
      basemap: { type: "vector", url: MAP_TILES_URL },
    },
    layers: [
      { id: "background", type: "background", paint: { "background-color": "#0c0f13" } },
      {
        id: "landuse-residential",
        type: "fill",
        source: "basemap",
        "source-layer": "landuse",
        filter: ["all", polygon, ["==", ["get", "class"], "residential"]],
        paint: { "fill-color": "#0f1317" },
      },
      {
        id: "park",
        type: "fill",
        source: "basemap",
        "source-layer": "landuse",
        filter: ["all", polygon, ["match", ["get", "class"], ["park", "cemetery"], true, false]],
        paint: { "fill-color": "#101814" },
      },
      {
        id: "wood",
        type: "fill",
        source: "basemap",
        "source-layer": "landcover",
        filter: ["all", polygon, ["match", ["get", "class"], ["wood", "grass"], true, false]],
        paint: { "fill-color": "#101713", "fill-opacity": 0.8 },
      },
      {
        id: "water",
        type: "fill",
        source: "basemap",
        "source-layer": "water",
        filter: ["all", polygon, ["!=", ["get", "brunnel"], "tunnel"]],
        paint: { "fill-color": "#0b1620" },
      },
      {
        id: "waterway",
        type: "line",
        source: "basemap",
        "source-layer": "waterway",
        filter: line,
        paint: { "line-color": "#0b1620", "line-width": 1 },
      },
      {
        id: "building",
        type: "fill",
        source: "basemap",
        "source-layer": "building",
        minzoom: 14,
        paint: { "fill-color": "#13171c", "fill-opacity": 0.8 },
      },
      {
        id: "road-minor",
        type: "line",
        source: "basemap",
        "source-layer": "transportation",
        minzoom: 11,
        filter: ["all", line, ["match", ["get", "class"], ["minor", "service"], true, false]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#191e24",
          "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 11, 0.4, 16, 4],
        },
      },
      {
        id: "road-major",
        type: "line",
        source: "basemap",
        "source-layer": "transportation",
        minzoom: 8,
        filter: [
          "all",
          line,
          ["match", ["get", "class"], ["primary", "secondary", "tertiary", "trunk"], true, false],
        ],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#222830",
          "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 8, 0.4, 12, 1.1, 16, 7],
        },
      },
      {
        id: "road-motorway",
        type: "line",
        source: "basemap",
        "source-layer": "transportation",
        minzoom: 6,
        filter: ["all", line, ["==", ["get", "class"], "motorway"]],
        layout: { "line-cap": "round", "line-join": "round" },
        paint: {
          "line-color": "#2a313a",
          "line-width": ["interpolate", ["exponential", 1.5], ["zoom"], 6, 0.5, 12, 1.6, 16, 9],
        },
      },
      {
        id: "rail",
        type: "line",
        source: "basemap",
        "source-layer": "transportation",
        minzoom: 12,
        filter: ["all", line, ["==", ["get", "class"], "rail"], ["!", ["has", "service"]]],
        paint: { "line-color": "#1c2127", "line-width": 1, "line-dasharray": [3, 3] },
      },
      {
        id: "place-neighbourhood",
        type: "symbol",
        source: "basemap",
        "source-layer": "place",
        minzoom: 12,
        filter: ["match", ["get", "class"], ["neighbourhood", "suburb"], true, false],
        layout: {
          "text-field": name as never,
          "text-font": ["Noto Sans Regular"],
          "text-size": 10,
          "text-transform": "uppercase",
          "text-letter-spacing": 0.08,
        },
        paint: { "text-color": "#47505b", "text-halo-color": "#0c0f13", "text-halo-width": 1.2 },
      },
      {
        id: "place-city",
        type: "symbol",
        source: "basemap",
        "source-layer": "place",
        maxzoom: 12,
        filter: ["match", ["get", "class"], ["city", "town"], true, false],
        layout: {
          "text-field": name as never,
          "text-font": ["Noto Sans Regular"],
          "text-size": 11,
          "text-letter-spacing": 0.04,
        },
        paint: { "text-color": "#5b6470", "text-halo-color": "#0c0f13", "text-halo-width": 1.2 },
      },
    ],
  };
}
