from engine.demand import generate_orders
from engine.scenarios import resolve_stores
from tests.helpers import make_scenario, random_grid


def gen(seed, **over):
    g = random_grid()
    sc = make_scenario(**over)
    return g, sc, generate_orders(g, sc, resolve_stores(sc, g), seed)


def test_same_seed_same_orders_different_seed_differs():
    _, _, a = gen(5)
    _, _, b = gen(5)
    _, _, c = gen(6)
    assert [(o.created_at, o.customer_node, o.store_id, o.prep_s) for o in a] == \
           [(o.created_at, o.customer_node, o.store_id, o.prep_s) for o in b]
    assert [o.created_at for o in a] != [o.created_at for o in c]


def test_order_fields():
    g, sc, orders = gen(1)
    assert orders and [o.id for o in orders] == list(range(len(orders)))
    ts = [o.created_at for o in orders]
    assert ts == sorted(ts) and sc.start_s <= ts[0] and ts[-1] < sc.end_s
    for o in orders:
        assert o.deadline == o.created_at + 600 and 90 <= o.prep_s <= 150 and o.service_s == 60
        assert 0 <= o.store_id < 3 and 0 <= o.customer_node < g.n_nodes


def test_dinner_peak_beats_afternoon_and_multiplier_scales():
    def count(start, end, **over):
        return sum(len(gen(s, start=start, end=end, **over)[2]) for s in range(8))
    assert count("19:00", "21:00") > 1.5 * count("14:00", "16:00")
    assert count("19:00", "21:00", demand={"multiplier": 2.0}) > 1.6 * count("19:00", "21:00")
