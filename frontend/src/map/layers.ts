// deck.gl layers for one moment of one run. Called on every animation frame, so anything heavy
// (roads, trails) keeps a stable `data` reference and only its time/colour uniforms change.
import { HexagonLayer } from "@deck.gl/aggregation-layers";
import { TripsLayer } from "@deck.gl/geo-layers";
import { IconLayer, PathLayer, ScatterplotLayer, TextLayer } from "@deck.gl/layers";
import type { Layer } from "@deck.gl/core";
import type { Order, Road, Roads, Store, Trip } from "../lib/api";
import { COLOR, congestionColor, hex, riderColor, type RGB } from "../lib/theme";
import { orderAt, pathBetween, planAt, positionAt, riderStateAt, type RunIndex } from "../lib/timeline";

export type Selection = { kind: "rider" | "order"; id: number } | null;

export type FrameOptions = {
  t: number;
  speed: number;
  playing: boolean;
  selection: Selection;
  hexagons: boolean;
  speedScale: number; // the scenario's SIMULATED slowdown (rain)
};

const TRAIL_S = 240;
const PULSE_REAL_S = 1.2;

// Two square icons, tinted per order. Drawn once.
let atlas: string | null = null;
function squareAtlas(): string {
  if (atlas) return atlas;
  const c = document.createElement("canvas");
  c.width = 128;
  c.height = 64;
  const g = c.getContext("2d")!;
  g.fillStyle = "#fff";
  g.fillRect(8, 8, 48, 48);
  g.strokeStyle = "#fff";
  g.lineWidth = 6;
  g.strokeRect(72, 8, 48, 48);
  return (atlas = c.toDataURL());
}
const ICONS = {
  solid: { x: 0, y: 0, width: 64, height: 64, mask: true },
  ring: { x: 64, y: 0, width: 64, height: 64, mask: true },
};

const reducedMotion = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

function roadLayer(roads: Roads, hour: number, scale: number): Layer {
  const major = congestionColor(roads.major_multiplier[hour] * scale);
  const other = congestionColor(roads.other_multiplier[hour] * scale);
  return new PathLayer<Road>({
    id: "roads",
    data: roads.roads,
    getPath: (r) => r.path,
    getColor: (r) => (r.major ? [...major, 105] : [...other, 48]) as [number, number, number, number],
    getWidth: (r) => (r.major ? 1.8 : 0.7),
    widthUnits: "pixels",
    updateTriggers: { getColor: [hour, scale] },
  });
}

function hexagonLayer(index: RunIndex, t: number): Layer {
  // demand over the last simulated hour, refreshed once per simulated 5 minutes
  const until = Math.floor(t / 300) * 300;
  const key = `${index.data.run_id}:${until}`;
  if (hexCache.key !== key) {
    hexCache = {
      key,
      data: index.data.orders.filter((o) => o.created_at <= until && o.created_at > until - 3600),
    };
  }
  const accent = hex(COLOR.signal);
  return new HexagonLayer<Order>({
    id: "demand",
    data: hexCache.data,
    getPosition: (o) => [o.lon, o.lat],
    radius: 280,
    extruded: false,
    gpuAggregation: false,
    colorRange: [0.2, 0.34, 0.48, 0.62, 0.76, 0.9].map(
      (k) => accent.map((c, i) => Math.round(c * k + hex(COLOR.bg)[i] * (1 - k))) as RGB,
    ),
    opacity: 0.55,
  });
}
let hexCache: { key: string; data: Order[] } = { key: "", data: [] };

type OpenOrder = { order: Order; color: RGB; size: number; age: number };

export function frameLayers(index: RunIndex | null, roads: Roads | null, opt: FrameOptions): Layer[] {
  const layers: Layer[] = [];
  const hour = Math.floor((index ? opt.t : 8 * 3600) / 3600) % 24;
  if (roads) layers.push(roadLayer(roads, hour, opt.speedScale));
  if (!index) return layers;

  const { t, selection } = opt;
  const { data } = index;
  const start = data.window.start;
  if (opt.hexagons) layers.push(hexagonLayer(index, t));

  layers.push(
    new TripsLayer<Trip>({
      id: `trails-${data.run_id}`,
      data: data.trips,
      getPath: (d) => d.path.map((p) => [p[0], p[1]] as [number, number]),
      getTimestamps: (d) => d.path.map((p) => p[2] - start), // small numbers keep float32 precise
      getColor: (d) => hex(riderColor(d.rider_id)),
      currentTime: t - start,
      trailLength: TRAIL_S,
      widthMinPixels: 4,
      capRounded: true,
      jointRounded: true,
      opacity: 0.95,
    }),
  );

  // ---- the selected rider's road ahead
  if (selection?.kind === "rider") {
    const trip = index.trips.get(selection.id);
    const plan = planAt(index, selection.id, t);
    if (trip && plan.length) {
      layers.push(
        new PathLayer<{ path: [number, number][] }>({
          id: "plan",
          data: [{ path: pathBetween(trip.path, t, plan[plan.length - 1].at) }],
          getPath: (d) => d.path,
          getColor: [...hex(COLOR.ink), 210] as [number, number, number, number],
          getWidth: 2,
          widthUnits: "pixels",
        }),
      );
      layers.push(
        new ScatterplotLayer<{ position: [number, number] }>({
          id: "plan-stops",
          data: plan.map((s) => {
            const o = index.orders.get(s.orderId)!.order;
            const store = index.stores.get(o.store_id)!;
            return { position: s.kind === "drop" ? [o.lon, o.lat] : [store.lon, store.lat] };
          }),
          getPosition: (d) => d.position,
          radiusUnits: "pixels",
          getRadius: 9,
          filled: false,
          stroked: true,
          lineWidthUnits: "pixels",
          getLineWidth: 1.5,
          getLineColor: hex(COLOR.ink),
        }),
      );
    }
  }

  // ---- open orders
  const open: OpenOrder[] = [];
  for (const track of index.orderList) {
    if (track.order.created_at > t) break;
    const now = orderAt(track, t)!;
    const selected = selection?.kind === "order" && selection.id === track.order.id;
    if ((now.phase === "delivered" || now.phase === "failed") && !selected) continue;
    const color = hex(now.atRisk ? COLOR.late : now.phase === "picked_up" ? COLOR.muted : COLOR.queued);
    open.push({ order: track.order, color, size: selected ? 16 : now.atRisk ? 11 : 9, age: t - track.order.created_at });
  }
  const square = {
    iconAtlas: squareAtlas(),
    iconMapping: ICONS,
    sizeUnits: "pixels" as const,
    getPosition: (d: OpenOrder) => [d.order.lon, d.order.lat] as [number, number],
    getColor: (d: OpenOrder) => d.color,
  };
  layers.push(new IconLayer<OpenOrder>({ ...square, id: "orders", data: open, getIcon: () => "solid", getSize: (d) => d.size, pickable: true }));

  if (opt.playing && !reducedMotion()) {
    const life = PULSE_REAL_S * opt.speed; // the pulse lasts 1.2 s on screen at any playback speed
    layers.push(
      new IconLayer<OpenOrder>({
        ...square,
        id: "pulses",
        data: open.filter((d) => d.age < life),
        getIcon: () => "ring",
        getSize: (d) => 10 + 22 * (1 - (1 - d.age / life) ** 3),
        getColor: (d) => [...d.color, Math.round(230 * (1 - d.age / life))] as [number, number, number, number],
        updateTriggers: { getSize: t, getColor: t },
      }),
    );
  }

  // ---- stores: bold off-white squares
  const storeSquare = {
    iconAtlas: squareAtlas(),
    iconMapping: ICONS,
    sizeUnits: "pixels" as const,
    data: data.stores,
    getIcon: () => "solid",
    getPosition: (s: Store) => [s.lon, s.lat] as [number, number],
  };
  layers.push(new IconLayer<Store>({ ...storeSquare, id: "store-edge", getSize: 26, getColor: hex(COLOR.bg) }));
  layers.push(new IconLayer<Store>({ ...storeSquare, id: "stores", getSize: 20, getColor: hex(COLOR.ink) }));
  layers.push(
    new TextLayer<Store>({
      id: "store-names",
      data: data.stores,
      getPosition: (s) => [s.lon, s.lat],
      getText: (s) => s.name.toUpperCase(),
      getSize: 11,
      getColor: hex(COLOR.ink),
      getPixelOffset: [0, 22],
      fontFamily: "IBM Plex Sans Condensed, sans-serif",
      fontWeight: 600,
      background: true,
      getBackgroundColor: [...hex(COLOR.bg), 215] as [number, number, number, number],
      backgroundPadding: [5, 2],
    }),
  );

  // ---- riders
  const riders = data.trips.map((trip) => ({
    id: trip.rider_id,
    position: positionAt(trip.path, t),
    offline: riderStateAt(index, trip.rider_id, t) === "offline",
    selected: selection?.kind === "rider" && selection.id === trip.rider_id,
  }));
  layers.push(
    new ScatterplotLayer<(typeof riders)[number]>({
      id: "riders",
      data: riders,
      getPosition: (d) => d.position,
      radiusUnits: "pixels",
      getRadius: (d) => (d.selected ? 9 : 6),
      getFillColor: (d) => (d.offline ? hex(COLOR.hair) : hex(riderColor(d.id))),
      stroked: true,
      lineWidthUnits: "pixels",
      getLineWidth: 2,
      getLineColor: (d) => hex(d.selected ? COLOR.ink : COLOR.bg),
      pickable: true,
    }),
  );
  return layers;
}
