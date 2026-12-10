// Read-only lookups over a finished run: "what did the world look like at time t?"
// Nothing here routes or dispatches. It only replays what the backend recorded.
import type { Order, Playback, SimEvent, Snapshot, Store, Trip, Waypoint } from "./api";

/** Index of the last item with key <= t, or -1. `items` must be sorted by key. */
export function lastAtOrBefore<T>(items: T[], t: number, key: (x: T) => number): number {
  let lo = 0;
  let hi = items.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (key(items[mid]) <= t) {
      found = mid;
      lo = mid + 1;
    } else hi = mid - 1;
  }
  return found;
}

/** Where a rider is at time t: linear between the two road waypoints around t. */
export function positionAt(path: Waypoint[], t: number): [number, number] {
  const i = lastAtOrBefore(path, t, (p) => p[2]);
  if (i < 0) return [path[0][0], path[0][1]];
  if (i === path.length - 1) return [path[i][0], path[i][1]];
  const a = path[i];
  const b = path[i + 1];
  const f = b[2] > a[2] ? (t - a[2]) / (b[2] - a[2]) : 0;
  return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
}

export type OrderPhase = "pending" | "assigned" | "picked_up" | "delivered" | "failed";
export type OrderChange = { t: number; phase: OrderPhase; rider: number | null };

export type OrderTrack = {
  order: Order;
  changes: OrderChange[];
  atRiskAt: number; // Infinity if never flagged
};

export type RiderStateChange = { t: number; state: string };

export type RunIndex = {
  data: Playback;
  stores: Map<number, Store>;
  trips: Map<number, Trip>;
  orders: Map<number, OrderTrack>;
  orderList: OrderTrack[]; // sorted by creation time
  riderStates: Map<number, RiderStateChange[]>;
  feed: SimEvent[]; // the events worth showing a human, in time order
};

const FEED_TYPES = new Set([
  "ORDER_ASSIGNED",
  "ORDER_QUEUED",
  "ORDER_AT_RISK",
  "ORDER_DELIVERED",
  "ORDER_FAILED",
  "ORDER_REHOMED",
  "RIDER_DROPOUT",
  "DISRUPTION",
  "HOUR_CHANGE",
]);

export function buildIndex(data: Playback): RunIndex {
  const orderList: OrderTrack[] = [...data.orders]
    .sort((a, b) => a.created_at - b.created_at)
    .map((order) => ({ order, changes: [], atRiskAt: Infinity }));
  const orders = new Map(orderList.map((o) => [o.order.id, o]));
  const riderStates = new Map<number, RiderStateChange[]>(data.trips.map((t) => [t.rider_id, []]));
  const feed: SimEvent[] = [];

  for (const e of data.events) {
    if (FEED_TYPES.has(e.type)) feed.push(e);
    if (e.type === "RIDER_STATE") riderStates.get(e.rider!)?.push({ t: e.t, state: e.state! });
    if (e.order == null) continue;
    const track = orders.get(e.order);
    if (!track) continue;
    const change = (phase: OrderPhase, rider: number | null) => track.changes.push({ t: e.t, phase, rider });
    if (e.type === "ORDER_QUEUED" || e.type === "ORDER_REQUEUED") change("pending", null);
    else if (e.type === "ORDER_ASSIGNED") change("assigned", e.rider!);
    else if (e.type === "ORDER_PICKED_UP") change("picked_up", e.rider!);
    else if (e.type === "ORDER_DELIVERED") change("delivered", e.rider!);
    else if (e.type === "ORDER_FAILED") change("failed", e.rider ?? null);
    else if (e.type === "ORDER_AT_RISK") track.atRiskAt = Math.min(track.atRiskAt, e.t);
  }

  return {
    data,
    stores: new Map(data.stores.map((s) => [s.id, s])),
    trips: new Map(data.trips.map((t) => [t.rider_id, t])),
    orders,
    orderList,
    riderStates,
    feed,
  };
}

export type OrderNow = { phase: OrderPhase; rider: number | null; atRisk: boolean };

/** null before the order exists. */
export function orderAt(track: OrderTrack, t: number): OrderNow | null {
  if (t < track.order.created_at) return null;
  const i = lastAtOrBefore(track.changes, t, (c) => c.t);
  const c = i < 0 ? { phase: "pending" as const, rider: null } : track.changes[i];
  const done = c.phase === "delivered" || c.phase === "failed";
  return { phase: c.phase, rider: c.rider, atRisk: !done && (t >= track.atRiskAt || t > track.order.deadline) };
}

export function riderStateAt(index: RunIndex, rider: number, t: number): string {
  const states = index.riderStates.get(rider) ?? [];
  const i = lastAtOrBefore(states, t, (s) => s.t);
  return i < 0 ? "idle" : states[i].state;
}

export type PlanStop = { kind: "pickup" | "drop"; orderId: number; at: number };

/**
 * The rider's remaining stops at time t, in the order they were actually driven.
 * (A later re-plan can change what the dispatcher intended at t; this shows what happened.)
 */
export function planAt(index: RunIndex, rider: number, t: number): PlanStop[] {
  const stops: PlanStop[] = [];
  for (const track of index.orderList) {
    if (track.order.created_at > t) break;
    const now = orderAt(track, t)!;
    if (now.rider !== rider || (now.phase !== "assigned" && now.phase !== "picked_up")) continue;
    for (const c of track.changes) {
      if (c.t <= t || c.rider !== rider) continue;
      if (c.phase === "picked_up") stops.push({ kind: "pickup", orderId: track.order.id, at: c.t });
      if (c.phase === "delivered") stops.push({ kind: "drop", orderId: track.order.id, at: c.t });
    }
  }
  return stops.sort((a, b) => a.at - b.at);
}

/** The road geometry the rider drives between now and `until`. */
export function pathBetween(path: Waypoint[], t: number, until: number): [number, number][] {
  const out: [number, number][] = [positionAt(path, t)];
  for (let i = lastAtOrBefore(path, t, (p) => p[2]) + 1; i < path.length && path[i][2] <= until; i++) {
    out.push([path[i][0], path[i][1]]);
  }
  return out;
}

export function snapshotAt(data: Playback, t: number): Snapshot | null {
  const i = lastAtOrBefore(data.metrics, t, (m) => m.t);
  return i < 0 ? null : data.metrics[i];
}

/** Newest-first slice of the feed up to time t. */
export function feedAt(index: RunIndex, t: number, limit: number): SimEvent[] {
  const end = lastAtOrBefore(index.feed, t, (e) => e.t);
  return index.feed.slice(Math.max(0, end - limit + 1), end + 1).reverse();
}

/** Orders created per bucket across the window, for the timeline histogram. */
export function demandHistogram(data: Playback, buckets: number): number[] {
  const { start, end } = data.window;
  const out = new Array<number>(buckets).fill(0);
  for (const o of data.orders) {
    const i = Math.floor(((o.created_at - start) / (end - start)) * buckets);
    out[Math.min(buckets - 1, Math.max(0, i))]++;
  }
  return out;
}
