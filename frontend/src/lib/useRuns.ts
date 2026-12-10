import { useEffect, useState } from "react";
import { api, ApiError, type RunStatus } from "./api";
import { buildIndex, type RunIndex } from "./timeline";

// A finished run never changes, so switching screens does not download it again.
const cache = new Map<number, Promise<RunIndex>>();
const MAX_CACHED = 4; // a full day is a few MB of JSON

function loadIndex(id: number): Promise<RunIndex> {
  let p = cache.get(id);
  if (!p) {
    p = api.playback(id).then(buildIndex);
    p.catch(() => cache.delete(id));
    cache.set(id, p);
    if (cache.size > MAX_CACHED) cache.delete(cache.keys().next().value!);
  }
  return p;
}

export type RunsState = {
  statuses: RunStatus[];
  indexes: RunIndex[] | null; // all requested runs, once every one is done
  error: string | null;
  elapsed: number; // wall seconds spent waiting
};

const EMPTY: RunsState = { statuses: [], indexes: null, error: null, elapsed: 0 };

/** Poll the given runs until they finish, then load their playback. */
export function useRuns(ids: number[]): RunsState {
  const key = ids.join(",");
  const [state, setState] = useState<RunsState & { key: string }>({ ...EMPTY, key: "" });

  useEffect(() => {
    if (!key) return;
    const wanted = key.split(",").map(Number);
    let alive = true;
    let timer = 0;
    const began = Date.now();

    async function poll() {
      try {
        const statuses = await Promise.all(wanted.map(api.run));
        if (!alive) return;
        const elapsed = Math.round((Date.now() - began) / 1000);
        const failed = statuses.find((s) => s.status === "failed");
        if (failed) {
          setState({ key, statuses, indexes: null, elapsed, error: `Run ${failed.id} failed: ${failed.error}` });
        } else if (statuses.every((s) => s.status === "done")) {
          setState({ key, statuses, indexes: null, elapsed, error: null });
          const indexes = await Promise.all(wanted.map(loadIndex));
          if (alive) setState({ key, statuses, indexes, elapsed, error: null });
        } else {
          setState({ key, statuses, indexes: null, elapsed, error: null });
          timer = window.setTimeout(poll, 1000);
        }
      } catch (e) {
        if (!alive) return;
        const message = e instanceof ApiError && e.status === 404 ? `${e.message}. Start a new run.` : (e as Error).message;
        setState({ ...EMPTY, key, error: message });
      }
    }
    poll();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [key]);

  return state.key === key ? state : EMPTY;
}

/** One-shot fetch with loading and error states. */
export function useFetch<T>(fn: () => Promise<T>): { data: T | null; error: string | null } {
  const [state, setState] = useState<{ data: T | null; error: string | null }>({ data: null, error: null });
  useEffect(() => {
    let alive = true;
    fn().then(
      (data) => alive && setState({ data, error: null }),
      (e: Error) => alive && setState({ data: null, error: e.message }),
    );
    return () => {
      alive = false;
    };
  }, [fn]);
  return state;
}
