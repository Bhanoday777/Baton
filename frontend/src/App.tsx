import { useEffect, useRef, useState } from "react";
import { api } from "./lib/api";
import { useFetch } from "./lib/useRuns";
import { Header, type Page } from "./components/Header";
import { Benchmarks } from "./pages/Benchmarks";
import { Compare } from "./pages/Compare";
import { Live } from "./pages/Live";

// Hash routes keep the run ids in the URL, so a reload shows the same runs: #/live?run=3
function useRoute() {
  const [hash, setHash] = useState(location.hash);
  useEffect(() => {
    const on = () => setHash(location.hash);
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  const [path, query] = hash.replace(/^#\//, "").split("?");
  const page: Page = path === "compare" || path === "benchmarks" ? path : "live";
  return { page, params: new URLSearchParams(query), hash };
}

const ids = (s: string | null) => (s ?? "").split(",").map(Number).filter((n) => Number.isInteger(n) && n > 0);

export default function App() {
  const { page, params, hash } = useRoute();
  const scenarios = useFetch(api.scenarios);
  const roads = useFetch(api.roads);

  // remember each screen's address so switching tabs returns to the same runs
  const links = useRef<Record<Page, string>>({ live: "#/live", compare: "#/compare", benchmarks: "#/benchmarks" });
  if (hash.startsWith(`#/${page}`)) links.current[page] = hash;

  const apiError = scenarios.error ?? roads.error;
  const shared = { scenarios: scenarios.data, roads: roads.data, apiError };

  return (
    <div className="flex h-full flex-col">
      <Header page={page} links={links.current} />
      {page === "live" && <Live {...shared} runId={ids(params.get("run"))[0] ?? null} demo={params.get("demo") === "1"} />}
      {page === "compare" && <Compare {...shared} runIds={ids(params.get("runs")).slice(0, 3)} />}
      {page === "benchmarks" && <Benchmarks />}
      <footer className="shrink-0 border-t border-hair bg-bar px-4 py-1 font-cond text-[10px] uppercase tracking-[0.14em] text-muted">
        Map data © OpenStreetMap contributors. Tiles by OpenFreeMap, © OpenMapTiles. Stores and orders are SAMPLE data; traffic is SIMULATED.
      </footer>
    </div>
  );
}
