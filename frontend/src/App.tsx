import { useEffect, useState } from "react";

type Health = { status: string; version: string; db: { status: string; detail?: string | null } };
type NetworkInfo = {
  bbox: { north: number; south: number; east: number; west: number };
  cached: boolean; cache_path: string; cache_size_bytes: number | null;
  nodes: number | null; edges: number | null; dropped_nodes: number | null; dropped_edges: number | null;
  source: string | null; traffic_model: string; hint: string | null;
};

type Remote<T> = { state: "loading" } | { state: "error"; message: string } | { state: "ok"; data: T };

function usePolled<T>(url: string, ms = 5000): Remote<T> {
  const [r, setR] = useState<Remote<T>>({ state: "loading" });
  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch(url);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const data = (await res.json()) as T;
        if (alive) setR({ state: "ok", data });
      } catch (e) {
        if (alive) setR({ state: "error", message: e instanceof Error ? e.message : String(e) });
      }
    };
    tick();
    const id = setInterval(tick, ms);
    return () => { alive = false; clearInterval(id); };
  }, [url, ms]);
  return r;
}

const label = "font-cond text-[11px] font-medium uppercase tracking-[0.14em] text-muted";
const mono = "font-mono tabular-nums";

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-6 border-b border-hair py-2 last:border-b-0">
      <span className={label}>{k}</span>
      <span className={`${mono} text-sm`}>{children}</span>
    </div>
  );
}

function Dot({ color }: { color: string }) {
  return <span className="mr-2 inline-block h-2 w-2 rounded-[1px] align-middle" style={{ background: color }} />;
}

function Panel({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-sm border border-hair bg-panel">
      <h2 className={`${label} border-b border-hair px-4 py-2`}>{title}</h2>
      <div className="px-4 py-1">{children}</div>
    </section>
  );
}

export default function App() {
  const health = usePolled<Health>("/api/health");
  const net = usePolled<NetworkInfo>("/api/network/info");

  const dbColor = (s: string) => (s === "ok" ? "#2FA36B" : s === "down" ? "#E5484D" : "#E8B10C");

  return (
    <div className="flex min-h-full flex-col">
      <header className="flex h-12 items-center border-b border-hair bg-bar px-5">
        <span className="font-cond text-lg font-semibold uppercase tracking-[0.28em]">Baton</span>
        <span className={`${label} ml-6`}>Dispatch simulator / Bengaluru</span>
      </header>

      <main className="mx-auto grid w-full max-w-4xl gap-4 p-5 md:grid-cols-2">
        <Panel title="API health">
          {health.state === "loading" && <Row k="Status">checking</Row>}
          {health.state === "error" && (
            <Row k="Status"><Dot color="#E5484D" />unreachable ({health.message})</Row>
          )}
          {health.state === "ok" && (
            <>
              <Row k="API"><Dot color="#2FA36B" />{health.data.status} v{health.data.version}</Row>
              <Row k="Database">
                <Dot color={dbColor(health.data.db.status)} />{health.data.db.status}
              </Row>
              {health.data.db.detail && <Row k="Detail">{health.data.db.detail}</Row>}
            </>
          )}
        </Panel>

        <Panel title="Road network">
          {net.state === "loading" && <Row k="Status">checking</Row>}
          {net.state === "error" && <Row k="Status"><Dot color="#E5484D" />unreachable ({net.message})</Row>}
          {net.state === "ok" && (
            <>
              <Row k="Cache">
                <Dot color={net.data.cached ? "#2FA36B" : "#E8B10C"} />
                {net.data.cached ? "cached" : "not cached"}
              </Row>
              {net.data.nodes != null && <Row k="Nodes">{net.data.nodes.toLocaleString()}</Row>}
              {net.data.edges != null && <Row k="Edges">{net.data.edges.toLocaleString()}</Row>}
              {net.data.dropped_nodes != null && (
                <Row k="Dropped (SCC)">{net.data.dropped_nodes} nodes / {net.data.dropped_edges} edges</Row>
              )}
              <Row k="Bbox N/S">{net.data.bbox.north} / {net.data.bbox.south}</Row>
              <Row k="Bbox E/W">{net.data.bbox.east} / {net.data.bbox.west}</Row>
              <Row k="Traffic">SIMULATED</Row>
              {net.data.hint && <Row k="Hint">{net.data.hint}</Row>}
            </>
          )}
        </Panel>
      </main>

      <footer className={`${label} mt-auto border-t border-hair bg-bar px-5 py-2`}>
        Map data &copy; OpenStreetMap contributors. Stores and orders are SAMPLE data; traffic is SIMULATED.
      </footer>
    </div>
  );
}
