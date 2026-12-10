# Routing micro-benchmark: Dijkstra vs A*

Graph: Bengaluru bbox (real OSM), 17691 nodes, 44547 edges. 300 random pairs, seed 1.
Traffic multipliers are SIMULATED. Costs verified equal between the two algorithms.

| hour bucket | algo | mean expansions | mean ms | p95 ms |
|---|---|---|---|---|
| free-flow | dijkstra | 8862 | 17.67 | 33.80 |
| free-flow | astar | 3061 | 11.15 | 31.48 |
| | A* / Dijkstra expansions | 0.35x | 0.63x time | |
| 12:00 | dijkstra | 8862 | 16.73 | 31.97 |
| 12:00 | astar | 3061 | 10.57 | 31.28 |
| | A* / Dijkstra expansions | 0.35x | 0.63x time | |
| 18:00 | dijkstra | 8843 | 16.63 | 32.37 |
| 18:00 | astar | 2901 | 9.66 | 27.13 |
| | A* / Dijkstra expansions | 0.33x | 0.58x time | |
