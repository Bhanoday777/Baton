const pad = (n: number) => String(n).padStart(2, "0");

/** Sim seconds since midnight -> "19:05:09" (or "19:05"). */
export function hhmmss(t: number, seconds = true): string {
  const s = Math.max(0, Math.floor(t));
  const base = `${pad(Math.floor(s / 3600) % 24)}:${pad(Math.floor(s / 60) % 60)}`;
  return seconds ? `${base}:${pad(s % 60)}` : base;
}

/** A number from the API, or a dash while there is nothing to show. */
export function num(x: number | null | undefined, digits = 0, suffix = ""): string {
  return x == null ? "–" : `${x.toLocaleString("en-IN", { maximumFractionDigits: digits, minimumFractionDigits: digits })}${suffix}`;
}

export const title = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

export const STRATEGY_NAME: Record<string, string> = {
  greedy: "Greedy",
  insertion: "Insertion",
  ortools: "OR-Tools",
};
