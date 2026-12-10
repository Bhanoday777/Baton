import { useEffect } from "react";
import { clock, SPEEDS, useClock } from "../lib/clock";
import { hhmmss } from "../lib/format";
import { Button, mono, Segmented } from "./ui";

export type Page = "live" | "compare" | "benchmarks";

function Transport() {
  const ready = useClock((c) => c.end > c.start);
  const playing = useClock((c) => c.playing);
  const speed = useClock((c) => c.speed);
  const time = useClock((c) => (c.end > c.start ? hhmmss(c.t) : "--:--:--"));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.code !== "Space" || el.closest("input, select, button, a")) return;
      e.preventDefault();
      clock.playing ? clock.pause() : clock.play();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  return (
    <div className="flex items-center gap-3">
      <span data-testid="sim-clock" aria-label="Simulation clock" className={`${mono} text-lg`}>
        {time}
      </span>
      <Button className="w-20" disabled={!ready} onClick={() => (playing ? clock.pause() : clock.play())}>
        {playing ? "Pause" : "Play"}
      </Button>
      <Segmented
        name="Playback speed"
        value={speed}
        options={SPEEDS.map((s) => ({ value: s, text: `${s}×` }))}
        onChange={clock.setSpeed}
      />
    </div>
  );
}

export function Header({ page, links }: { page: Page; links: Record<Page, string> }) {
  return (
    <header className="flex min-h-12 shrink-0 flex-wrap items-center gap-x-5 gap-y-2 border-b border-hair bg-bar px-4 py-2">
      <span className="font-cond text-lg font-semibold uppercase tracking-[0.28em]">Baton</span>
      <span
        title="Every order, rider and traffic condition here is simulated"
        className="rounded-sm border border-signal px-2 py-0.5 font-cond text-[11px] font-semibold uppercase tracking-[0.16em] text-signal"
      >
        Simulating
      </span>
      {page !== "benchmarks" && <Transport />}
      <nav className="ml-auto flex gap-1">
        {(["live", "compare", "benchmarks"] as const).map((p) => (
          <a
            key={p}
            href={links[p]}
            aria-current={p === page ? "page" : undefined}
            className={`press flex h-8 items-center rounded-sm border px-3 font-cond text-xs font-semibold uppercase tracking-[0.14em] ${
              p === page ? "border-ink bg-ink text-bg" : "border-transparent text-muted hover:text-ink"
            }`}
          >
            {p}
          </a>
        ))}
      </nav>
    </header>
  );
}
