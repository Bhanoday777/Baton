# Algorithms

How Baton finds routes (Dijkstra, A*) and how it decides which rider takes an order (greedy, insertion, OR-Tools).
Traffic and demand are SIMULATED throughout.

Notation: `n` road nodes, `m` road segments (17,691 and 44,547 in the cached network), `R` riders, `k` stops in a
rider's remaining plan.

## 1. The road graph

A directed graph from OpenStreetMap, one-way streets respected, reduced to its largest strongly connected component so
that every node can reach every other. An edge's weight is **travel time in seconds**:

```
weight = length / speed(road class) × traffic multiplier(hour, road class) × scenario scale
```

Two-wheeler speeds: primary 22 km/h, secondary 20, tertiary 18, everything else 14. The multipliers are fixed per hour
of day (for example ×1.6 on main roads from 17:00 to 21:00). A road closure is a set of edges the search may not use.

## 2. Dijkstra and A* (`engine/routing.py`)

**Dijkstra** keeps a priority queue of nodes by cost from the source, and settles the cheapest one each step. Because
weights are never negative, a node's cost is final the first time it is popped. Stale queue entries are skipped
("lazy deletion") instead of being updated in place. Cost: `O((n + m) log n)`.

**A\*** is the same search, ordered by `g(v) + h(v)`: cost so far plus an estimate of the cost still to come.

```
h(v) = straight-line distance(v, destination) / fastest speed on any edge in this hour
```

Why this heuristic is **admissible** (never overestimates):

1. no road from `v` to the destination can be shorter than the straight line, and
2. no road can be driven faster than the fastest speed.

So the true remaining time is at least `h(v)`. It is also **consistent**, `h(u) ≤ w(u,v) + h(v)`, by the triangle
inequality, so a settled node never has to be re-opened. Closing roads only makes true costs larger, so the heuristic
stays admissible during closures. The divisor is recomputed per hour: dividing by a speed that is too *high* would only
make A* slower, but one that is too *low* would break correctness.

On 300 random pairs A* expands about a third as many nodes as Dijkstra and takes about 60% of the time
(`docs/routing-benchmark.md`). The time saving is smaller than the node saving because each A* step also computes the
heuristic. Both are tested against NetworkX on 200 random pairs.

**Speed-ups.** A shortest-path tree from each store per hour, and an LRU cache of node-to-node results. The cache key
includes the hour and a closure version number, so a closed road can never be served from a stale entry.

## 3. Greedy, the baseline (`dispatch/greedy.py`)

Give the order to the nearest idle rider of its store; if none is idle, queue it. One order per trip. `O(R)` per order.

It is deliberately naive: it never uses spare bag capacity, which is exactly what the other two strategies exploit.

## 4. Insertion (`dispatch/insertion.py`)

For a new order (pick up at store `S`, drop at customer `C`), try to slot it into every rider's existing plan.

```
for each online rider:
    for i in positions of the plan:             # pickup goes here
        for j in positions at or after i:       # drop goes here, so pickup is always first
            skip if the bag would ever exceed capacity
            replay the plan on the clock
            added_travel = riding time with the order − without it
            added_late   = total lateness of ALL orders on the route, after − before
            cost         = added_travel + 5 × added_late
pick: the cheapest option that makes nobody late
      else the cheapest option overall, and flag the order "at risk"
      else (every rider full or offline) queue it
```

Example: a rider has the plan `[drop A]`. A new order B can go `[pickup B, drop B, drop A]`,
`[pickup B, drop A, drop B]` or `[drop A, pickup B, drop B]`. Each is timed, including the wait if B is not yet
packed, and lateness is counted for A as well as B. Counting A is what stops the algorithm from helping a new order by
quietly ruining an old one.

**λ = 5** means one second of lateness is as bad as five seconds of extra riding.

### Complexity

`O(R · k³)` per order: `R` riders × `O(k²)` position pairs × `O(k)` to replay the rest of the plan.

The textbook `O(R · k²)` insertion keeps "slack time" per stop so that feasibility can be checked in constant time. That
answers only *"is anyone late?"*. This cost function needs *how late, summed over all orders*, so the tail is replayed.
Plans are short (the bag holds 4), so `k` stays small.

### Making it fast (`dispatch/travel.py`)

One cold A* query takes about 10 ms, and one decision needs hundreds of travel times. But every new pair involves
either the store `S` or the new customer `C`, so they can be fetched in bulk:

- store → anywhere and anywhere → store: one forward and one reverse tree per store per hour;
- customer ↔ rider stops: two searches around `C` that stop at 15 minutes of travel.

After that, each lookup is a dictionary read.

### Limits

- It is greedy over time: each decision is the best for *this* order, and earlier assignments are never revisited.
- All travel times use the current hour, even if a plan runs into the next one.
- The ride home after the last drop is not costed.

## 5. OR-Tools reference (`dispatch/ortools_pdp.py`)

Every 60 simulated seconds, re-plan **all** orders not yet picked up, together. This is a pickup-and-delivery problem
with capacities and time windows:

| Model element | Meaning |
|---|---|
| Vehicle | an online rider, starting where they can next change course, carrying their current bag |
| Nodes | a pickup and a drop per open order, plus a drop for each order already in a bag |
| Pickup-delivery pair | same rider does both, pickup first |
| Load dimension | +1 at pickup, −1 at drop, never above capacity |
| Time dimension | a pickup waits until the order is packed |
| Soft deadline | each second past the 10-minute promise costs λ = 5, the same weight insertion uses |
| Disjunction penalty | leaving an order out is possible but very expensive |

Search: the current plans are the starting solution, then greedy-descent local search with a 1-second limit.
Guided local search was tried and gave the same dispatch results while hitting the time limit on every solve
(`docs/decisions.md`).

**What the status means.** Every solve is recorded as `feasible` (reached a local optimum), `time_limited`, `optimal`
(only if OR-Tools itself proves it, which in these runs never happened) or `no_solution`. A feasible solution is **not**
proven optimal.

So OR-Tools here is a strong *reference*, not an upper bound. It sees all open orders at once, but it only runs once a
minute (an order can wait up to 60 s before anyone considers it) and it stops at a local optimum. That is why a good
event-driven heuristic can match it.

## 6. What limits every strategy

Some orders cannot be delivered in 10 minutes even if a rider is already waiting at the store: preparation plus the ride
is simply too long. Each run counts these as `infeasible_best_case`, and the benchmark report shows the resulting
ceiling next to the results.
