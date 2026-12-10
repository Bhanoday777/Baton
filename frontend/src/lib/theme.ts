// §8 design tokens for the places CSS variables cannot reach (WebGL and chart props).
export type RGB = [number, number, number];

export const hex = (h: string): RGB => [
  parseInt(h.slice(1, 3), 16),
  parseInt(h.slice(3, 5), 16),
  parseInt(h.slice(5, 7), 16),
];

export const COLOR = {
  bg: "#0E0E0C",
  panel: "#151513",
  hair: "#2A2925",
  ink: "#EDEAE3",
  muted: "#9C978B",
  signal: "#FF5A1F",
  ontime: "#2FA36B",
  queued: "#E8B10C",
  late: "#E5484D",
};

export const ROUTE_COLORS = ["#FF5A1F", "#E8B10C", "#2FA36B", "#4A90C2", "#D96C9A", "#C7C2B5"];
export const riderColor = (rider: number) => ROUTE_COLORS[rider % ROUTE_COLORS.length];

export const CONGESTION = ["#3E8E5E", "#C98F1E", "#C2413A"];

/** Strategy line colours on the Compare and Benchmarks screens. */
export const STRATEGY_COLOR: Record<string, string> = {
  greedy: "#C7C2B5",
  insertion: "#FF5A1F",
  ortools: "#4A90C2",
};

/**
 * Travel-time multiplier -> congestion colour. 1.0 is free flow (green), 1.4 amber, 1.8+ red.
 * This is the one gradient the design allows.
 */
export function congestionColor(multiplier: number): RGB {
  const f = Math.min(1, Math.max(0, (multiplier - 1) / 0.8)) * 2;
  const i = Math.min(1, Math.floor(f));
  const a = hex(CONGESTION[i]);
  const b = hex(CONGESTION[i + 1]);
  const k = f - i;
  return [0, 1, 2].map((c) => Math.round(a[c] + (b[c] - a[c]) * k)) as RGB;
}
