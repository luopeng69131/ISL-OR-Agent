"""Evaluate flow allocations on a configurable inter-satellite network snapshot."""

from . import _egress, _outages, _revised
from ._paths import _failure


MODES = (*_egress.MODES, "P", "Q", "R")


def simulate(instance, allocation, *, mode=None):
    """Reconstruct a proposed allocation from its path IDs and positive rates.

    The service mode defaults to allocation["spec"]. A valid report contains
    the normal objective [admitted guaranteed weight, delivered Mbps] and
    recomputed per-flow, per-link, and per-gateway metrics. Mode R also includes
    a separate report for each declared outage. Feasibility is checked under
    the supplied candidate paths and capacities.
    """
    if not isinstance(allocation, dict):
        return _failure(["allocation must be an object"])
    if mode is None:
        mode = allocation.get("spec")
    if mode not in MODES:
        return _failure([f"unknown service mode {mode!r}, expected {', '.join(MODES)}"])
    if mode in _egress.MODES:
        return _egress.evaluate(instance, mode, allocation)
    if mode == "R":
        return _outages.check(instance, mode, allocation)
    return _revised.check(instance, mode, allocation)
