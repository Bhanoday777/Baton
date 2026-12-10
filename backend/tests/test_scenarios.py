import pytest

from engine.routing import bounded_search
from engine.scenarios import ScenarioError, closed_edges, list_scenarios, load_scenario, resolve_stores

SIX = ["dinner_rush", "normal", "rain", "rider_dropout", "road_closure", "store_outage"]


def test_all_six_scenarios_load():
    assert sorted(list_scenarios()) == sorted(SIX + ["demo"])
    for n in SIX:
        s = load_scenario(n)
        assert s.name == n and s.end_s > s.start_s


def test_demo_script_happens_inside_the_minute_that_is_played():
    """The UI plays 19:00-20:00 at 60x (60 s), so every scripted event must fall inside that hour."""
    s = load_scenario("demo")
    assert s.start_s == 19 * 3600 and s.end_s <= s.start_s + 3600
    starts = [d.start for d in s.disruptions]
    assert starts == sorted(starts) and len({d.type for d in s.disruptions}) == 3, "one of each disruption, in order"
    assert all(getattr(d, "end", None) is None or d.end <= s.start_s + 3600 for d in s.disruptions)


def test_the_benchmark_covers_the_six_scenarios_and_not_the_demo():
    import bench
    assert bench.benchmark_scenarios() == SIX


def test_riders_per_store_sums_to_fleet():
    s = load_scenario("normal")
    split = s.riders_per_store()
    assert sum(split.values()) == s.fleet.riders == 20 and split["koramangala"] == 10


def test_unknown_scenario_and_bad_fields(tmp_path):
    with pytest.raises(ScenarioError, match="not found"):
        load_scenario("nope")
    bad = tmp_path / "bad.yaml"
    bad.write_text("name: x\nbogus_key: 1\n")
    with pytest.raises(ScenarioError):
        load_scenario(str(bad))
    bad.write_text("name: x\nstart: '25:00'\n")
    with pytest.raises(ScenarioError):
        load_scenario(str(bad))
    bad.write_text("name: x\ndisruptions:\n  - {type: store_outage, store: nowhere, start: '19:00', end: '20:00'}\n")
    with pytest.raises(ScenarioError, match="unknown store"):
        load_scenario(str(bad))
    bad.write_text("name: x\nfleet: {riders: 3}\ndisruptions:\n  - {type: rider_dropout, start: '19:00', count: 3}\n")
    with pytest.raises(ScenarioError, match="at least one rider"):
        load_scenario(str(bad))


def test_demand_factor_surge():
    s = load_scenario("dinner_rush")
    assert s.demand_factor(12 * 3600) == 1.0
    assert s.demand_factor(20 * 3600) == pytest.approx(1.7)


@pytest.mark.parametrize("name", list_scenarios())
def test_no_closure_cuts_a_store_off_from_the_network(real_graph, name):
    """Riders must still be able to get to and from every store (road_closure once trapped Koramangala:
    they could leave it but not come back, so its orders waited three hours)."""
    sc = load_scenario(name)
    for d in sc.disruptions:
        if d.type != "road_closure":
            continue
        closed = closed_edges(real_graph, d)
        assert closed, "a closure that closes nothing is not a disruption"
        weights = real_graph.weights(d.start // 3600)
        for store in resolve_stores(sc, real_graph):
            for reverse in (False, True):
                reached = len(bounded_search(real_graph, store.node, weights, closed, reverse=reverse))
                assert reached > 0.99 * real_graph.n_nodes, (
                    f"{store.key}: {'reachable from' if reverse else 'can reach'} only {reached} nodes")
