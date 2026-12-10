// A dark graphite basemap on OpenFreeMap vector tiles (OpenMapTiles schema, free, no key).
// Deliberately quiet: the congestion-coloured roads and riders drawn on top carry the information.
import type { StyleSpecification } from "maplibre-gl";

export const MAP_STYLE: StyleSpecification = {
  version: 8,
  glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
  sources: {
    omt: {
      type: "vector",
      url: "https://tiles.openfreemap.org/planet",
      attribution:
        '<a href="https://openfreemap.org">OpenFreeMap</a> © <a href="https://openmaptiles.org">OpenMapTiles</a>, data © <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    },
  },
  layers: [
    { id: "bg", type: "background", paint: { "background-color": "#0E0E0C" } },
    {
      id: "park",
      type: "fill",
      source: "omt",
      "source-layer": "park",
      paint: { "fill-color": "#13150F" },
    },
    {
      id: "water",
      type: "fill",
      source: "omt",
      "source-layer": "water",
      paint: { "fill-color": "#191C1D" },
    },
    {
      id: "building",
      type: "fill",
      source: "omt",
      "source-layer": "building",
      minzoom: 14,
      paint: { "fill-color": "#141412" },
    },
    {
      id: "road",
      type: "line",
      source: "omt",
      "source-layer": "transportation",
      paint: {
        "line-color": "#1E1D1A",
        "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.5, 16, 5],
      },
    },
    {
      id: "place",
      type: "symbol",
      source: "omt",
      "source-layer": "place",
      filter: ["in", ["get", "class"], ["literal", ["suburb", "neighbourhood", "quarter"]]],
      layout: {
        "text-field": ["coalesce", ["get", "name:en"], ["get", "name"]],
        "text-font": ["Noto Sans Regular"],
        "text-size": 11,
        "text-transform": "uppercase",
        "text-letter-spacing": 0.14,
      },
      paint: { "text-color": "#6F6B62", "text-halo-color": "#0E0E0C", "text-halo-width": 1.4 },
    },
  ],
};

/** Fits the simulated area (north 12.990, south 12.900, east 77.680, west 77.590). */
export const HOME_VIEW = { longitude: 77.637, latitude: 12.942, zoom: 12.6 };
