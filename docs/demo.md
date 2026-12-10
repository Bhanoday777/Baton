# 60-second demo

Open http://localhost:5173 and press **Play 60-second demo**. It runs the `demo` scenario (insertion, seed 42) and
plays 19:00 to 20:00 at 60×, so one second on screen is one simulated minute. It pauses by itself.

Do one throwaway run beforehand so the road network is already loaded.

| Second | Clock | On screen | What to say |
|---|---|---|---|
| 0 | 19:00 | Riders leave three stores | "A 10-minute delivery service on Bengaluru's real road network. The orders and traffic are simulated." |
| 5 | 19:05 | Roads are orange | "Roads are coloured by simulated evening congestion. Riders move along real street shapes." |
| 12 | 19:12 | Feed: main roads closed | "Now the main roads west of the busiest store close. Routes are recalculated around them." |
| 18 | 19:18 | Dispatch feed scrolling | "Every order is assigned the moment it arrives. This is my insertion heuristic: it tries every position in every rider's route." |
| 25 | 19:25 | Feed: 3 riders drop out | "Three riders go offline just as demand peaks. Their unpicked orders are reassigned." |
| 38 | 19:38 | Feed: HSR store goes dark | "A store goes down. New orders move to the next nearest one." |
| 45 | 19:45 | Red squares | "Red means at risk. The system says so instead of hiding it." |
| 60 | 20:00 | Paused | "The interesting question is whether a smarter strategy does better on exactly the same orders." |

Then switch to **Compare**, choose the Demo scenario with Greedy and Insertion, press Compare, and drag the timeline to
about 19:45: greedy has a queue of waiting orders, insertion does not.

The demo scenario is not part of the benchmarks.
