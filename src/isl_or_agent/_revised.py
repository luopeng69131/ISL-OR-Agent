"""Evaluate gateway allowlists, best-effort caps, and shared service quotas."""

from collections import defaultdict
import math

from ._egress import evaluate
from ._paths import _exceeds, _failure, _number


def _valid_caps(caps, exits):
    return isinstance(caps, dict) and set(caps) == exits and all(
        _number(value) for value in caps.values()
    )


def check(instance, mode, plan):
    """Check P/Q rules on independently reconstructed flow-by-exit rates."""
    if mode not in ("P", "Q"):
        return _failure([f"unknown service mode {mode!r}"])
    if not isinstance(plan, dict) or plan.get("spec") != mode:
        return _failure([f"solution.spec must be {mode!r}"])
    result = evaluate(instance, "M", dict(plan, spec="M"))
    if not result["ok"]:
        return result
    exits = {entry["id"] for entry in instance["exits"]}
    violations = []
    by_flow = result["metrics"]["flows"]
    if mode == "P":
        caps = instance.get("best_effort_exit_caps_mbps")
        if not _valid_caps(caps, exits):
            return _failure(["input requires a nonnegative best-effort cap at every exit"])
        services = defaultdict(list)
        for flow in instance["flows"]:
            flow_id = flow["id"]
            allowed = flow.get("allowed_exits")
            if not isinstance(allowed, list) or any(
                not isinstance(exit_id, str) or exit_id not in exits for exit_id in allowed
            ):
                violations.append(f"invalid input allowlist for {flow_id}")
                continue
            assigned = by_flow[flow_id]["exit_rates_mbps"]
            if len(assigned) > 1:
                violations.append(f"single-egress rule: {flow_id} uses {len(assigned)} exits")
            forbidden = set(assigned) - set(allowed)
            if forbidden:
                violations.append(f"allowed-exit list: {flow_id} uses {sorted(forbidden)}")
            if flow["kind"] == "best_effort":
                for exit_id, rate in assigned.items():
                    services[exit_id].append(rate)
        loads = {exit_id: math.fsum(services[exit_id]) for exit_id in sorted(exits)}
        for exit_id, rate in loads.items():
            cap = caps[exit_id]
            if _exceeds(rate, cap):
                violations.append(f"aggregate best-effort cap: {exit_id} receives {rate:.9g} > {cap:g} Mbps")
        result["metrics"]["best_effort_exit_mbps"] = loads
    else:
        caps = instance.get("group_exit_caps_mbps")
        if not isinstance(caps, dict) or any(
            not isinstance(group, str) or not _valid_caps(limits, exits) for group, limits in caps.items()
        ):
            return _failure(["input requires nonnegative group limits at every exit"])
        services = defaultdict(list)
        for flow in instance["flows"]:
            flow_id = flow["id"]
            count = flow.get("required_egresses")
            group = flow.get("quota_group")
            guaranteed = flow["kind"] == "guaranteed"
            if type(count) is not int or count not in ((1, 2) if guaranteed else (1,)):
                violations.append(f"invalid input egress count for {flow_id}")
                continue
            if group is not None and (not guaranteed or not isinstance(group, str) or group not in caps):
                violations.append(f"invalid input quota group for {flow_id}")
                continue
            served = by_flow[flow_id]
            assigned = served["exit_rates_mbps"]
            if assigned and len(assigned) != count:
                violations.append(f"required egress count: {flow_id} uses {len(assigned)}, expected {count}")
            if count == 2:
                minimum_share = served["delivered_mbps"] / 4
                for exit_id, rate in assigned.items():
                    if _exceeds(minimum_share, rate):
                        violations.append(
                            f"quarter share: {flow_id} at {exit_id} receives {rate:.9g} < {minimum_share:.9g} Mbps"
                        )
            if group is not None:
                for exit_id, rate in assigned.items():
                    services[group, exit_id].append(rate)
        loads = {
            group: {exit_id: math.fsum(services[group, exit_id]) for exit_id in sorted(exits)}
            for group in sorted(caps)
        }
        for group, rates in loads.items():
            for exit_id, rate in rates.items():
                cap = caps[group][exit_id]
                if _exceeds(rate, cap):
                    violations.append(f"group exit quota: {group} at {exit_id} receives {rate:.9g} > {cap:g} Mbps")
        result["metrics"]["group_exit_mbps"] = loads
    return _failure(violations) if violations else result
