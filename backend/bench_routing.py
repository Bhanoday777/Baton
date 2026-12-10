"""Micro-benchmark: my Dijkstra vs my A* (node expansions and wall-clock ms).

Usage: python bench_routing.py [--pairs 300] [--seed 1] [--synthetic]
Writes docs/routing-benchmark.md. Uses the cached real network unless --synthetic.
"""
import argparse
import random
import statistics as st
import time
from pathlib import Path

from engine import graph as gm
from engine.routing import Stats, astar, dijkstra


def bench(G, hour, pairs, seed):
    w, ms = G.weights(hour), G.max_speed_for(hour)
    rng = random.Random(seed)
    qs = [(rng.randrange(G.n_nodes), rng.randrange(G.n_nodes)) for _ in range(pairs)]
    out = {}
    for name, fn in (("dijkstra", lambda s, t, k: dijkstra(G, s, t, w, stats=k)),
                     ("astar", lambda s, t, k: astar(G, s, t, w, max_speed=ms, stats=k))):
        exps, times, costs = [], [], []
        for s, t in qs:
            k = Stats()
            t0 = time.perf_counter()
            c, _ = fn(s, t, k)
            times.append((time.perf_counter() - t0) * 1000)
            exps.append(k.expansions)
            costs.append(c)
        out[name] = (st.mean(exps), st.mean(times), sorted(times)[int(0.95 * len(times)) - 1], costs)
    assert all(abs(a - b) < 1e-6 for a, b in zip(out["dijkstra"][3], out["astar"][3])), "costs differ!"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=300)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--synthetic", action="store_true")
    a = ap.parse_args()
    if a.synthetic:
        from tests.helpers import random_grid
        G, label = random_grid(40, 40), "synthetic 40x40 grid"
    else:
        G, label = gm.load_graph(), "Bengaluru bbox (real OSM)"
    lines = [f"# Routing micro-benchmark: Dijkstra vs A*", "",
             f"Graph: {label}, {G.n_nodes} nodes, {G.n_edges} edges. {a.pairs} random pairs, seed {a.seed}.",
             "Traffic multipliers are SIMULATED. Costs verified equal between the two algorithms.", "",
             "| hour bucket | algo | mean expansions | mean ms | p95 ms |", "|---|---|---|---|---|"]
    for hour in (None, 12, 18):
        r = bench(G, hour, a.pairs, a.seed)
        for name in ("dijkstra", "astar"):
            e, m, p, _ = r[name]
            lines.append(f"| {'free-flow' if hour is None else f'{hour:02d}:00'} | {name} | {e:.0f} | {m:.2f} | {p:.2f} |")
        lines.append(f"| | A* / Dijkstra expansions | {r['astar'][0] / r['dijkstra'][0]:.2f}x | {r['astar'][1] / r['dijkstra'][1]:.2f}x time | |")
    text = "\n".join(lines) + "\n"
    print(text)
    if not a.synthetic:
        Path(__file__).resolve().parents[1].joinpath("docs", "routing-benchmark.md").write_text(text)


if __name__ == "__main__":
    main()
