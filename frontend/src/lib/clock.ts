// The playback clock. It lives outside React: the map reads it on every animation frame, while
// text panels subscribe at a few updates per second, so 60 fps never re-renders the whole tree.
import { useSyncExternalStore } from "react";

export const SPEEDS = [1, 10, 60] as const;
export type Speed = (typeof SPEEDS)[number];

export type Clock = ReturnType<typeof createClock>;

export function createClock() {
  let t = 0;
  let start = 0;
  let end = 0;
  let playing = false;
  let speed: Speed = 10;
  let frame = 0;
  let last = 0;
  const listeners = new Set<() => void>();
  const emit = () => listeners.forEach((fn) => fn());

  function tick(now: number) {
    // clamp: a backgrounded tab must not jump the simulation forward by minutes
    const dt = Math.min((now - last) / 1000, 0.1);
    last = now;
    t = Math.min(end, t + dt * speed);
    if (t >= end) playing = false;
    emit();
    if (playing) frame = requestAnimationFrame(tick);
  }

  function pause() {
    playing = false;
    cancelAnimationFrame(frame);
    emit();
  }

  return {
    get t() { return t; },
    get start() { return start; },
    get end() { return end; },
    get playing() { return playing; },
    get speed() { return speed; },
    /** Set the time window of the loaded run(s) and rewind. */
    load(newStart: number, newEnd: number) {
      start = newStart;
      end = newEnd;
      t = newStart;
      pause();
    },
    play() {
      if (playing || end <= start) return;
      if (t >= end) t = start;
      playing = true;
      last = performance.now();
      frame = requestAnimationFrame(tick);
      emit();
    },
    pause,
    seek(to: number) {
      t = Math.min(end, Math.max(start, to));
      emit();
    },
    setSpeed(s: Speed) {
      speed = s;
      emit();
    },
    subscribe(fn: () => void) {
      listeners.add(fn);
      return () => { listeners.delete(fn); };
    },
  };
}

export const clock = createClock();

/**
 * Subscribe a component to the clock, re-rendering only when `select` changes.
 * `select` must return a primitive.
 */
export function useClock<T extends string | number | boolean>(select: (c: Clock) => T): T {
  return useSyncExternalStore(clock.subscribe, () => select(clock));
}

/** Sim time rounded down to `step` sim seconds, but never coarser than ~8 updates per real second. */
export function useSimTime(step = 1): number {
  return useClock((c) => {
    const s = c.playing ? Math.max(step, c.speed / 8) : 0.1;
    return Math.min(c.end, Math.floor(c.t / s) * s);
  });
}
