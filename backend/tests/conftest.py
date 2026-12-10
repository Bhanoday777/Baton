import os

import pytest

from engine import graph as graph_mod


@pytest.fixture(scope="session")
def real_graph():
    """The cached Bengaluru network, or skip (download is an explicit step).

    With BATON_REQUIRE_GRAPH=1 (CI) a missing network is a failure, never a silent skip.
    """
    gp, _ = graph_mod.graph_paths()
    if not gp.exists():
        msg = "road network not cached; run `python -m engine.graph --download`"
        if os.environ.get("BATON_REQUIRE_GRAPH") == "1":
            pytest.fail(msg)
        pytest.skip(msg)
    return graph_mod.load_graph()


# database / API fixtures live in their own module
from tests.db_fixtures import api, db_url, grid, migrated_db  # noqa: E402,F401
