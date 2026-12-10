"""Dispatch strategies behind one interface (see base.Dispatcher)."""
from .base import Dispatcher, InvalidAssignment, validate_plan
from .greedy import GreedyDispatcher
from .insertion import InsertionDispatcher


def _ortools():
    from .ortools_pdp import OrToolsDispatcher      # imported lazily: OR-Tools is a heavy import
    return OrToolsDispatcher


_REGISTRY = {"greedy": GreedyDispatcher, "insertion": InsertionDispatcher, "ortools": None}


def available() -> list[str]:
    return sorted(_REGISTRY)


def get_dispatcher(name: str) -> Dispatcher:
    if name not in _REGISTRY:
        raise KeyError(f"unknown strategy {name!r}; available: {available()}")
    return (_ortools() if name == "ortools" else _REGISTRY[name])()


__all__ = ["Dispatcher", "InvalidAssignment", "validate_plan", "GreedyDispatcher", "InsertionDispatcher",
           "get_dispatcher", "available"]
