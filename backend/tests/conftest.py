import pytest

from engine import graph as graph_mod


@pytest.fixture(scope="session")
def real_graph():
    """The cached Bengaluru network, or skip (download is an explicit step)."""
    gp, _ = graph_mod.graph_paths()
    if not gp.exists():
        pytest.skip("road network not cached; run `python -m engine.graph --download`")
    return graph_mod.load_graph()


# database / API fixtures live in their own module
from tests.db_fixtures import api, db_url, grid, migrated_db  # noqa: E402,F401
