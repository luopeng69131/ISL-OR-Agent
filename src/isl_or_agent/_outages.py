"""Independently validate single-egress allocations under declared outages."""

from ._egress import evaluate
from ._paths import _failure


def _exit_list(values, exits):
    return isinstance(values, list) and all(isinstance(exit_id, str) and exit_id in exits for exit_id in values)


def _with_failed_exit(instance, link_id):
    links = [dict(link, capacity_mbps=0) if link["id"] == link_id else link
             for link in instance["links"]]
    return dict(instance, links=links)


def check(instance, mode, plan):
    """Reconstruct every scenario from candidate paths and positive rates."""
    if mode != "R":
        return _failure([f"unknown resilience specification {mode!r}"])
    if not isinstance(plan, dict) or plan.get("spec") != mode:
        return _failure([f"solution.spec must be {mode!r}"])

    normal = evaluate(instance, "S", dict(plan, spec="S"))
    if not normal["ok"]:
        return _failure(["normal: " + violation for violation in normal["violations"]])

    exit_links = {exit["id"]: exit["link_id"] for exit in instance["exits"]}
    outages = instance.get("outages")
    if not _exit_list(outages, exit_links) or len(outages) != len(set(outages)):
        return _failure(["instance.outages must list distinct known exit IDs"])
    outage_plans = plan.get("outages")
    if not isinstance(outage_plans, dict) or set(outage_plans) != set(outages):
        return _failure(["solution.outages must contain exactly the declared failed exits"])

    normal_state = normal["metrics"]["flows"]
    all_exits = list(exit_links)
    primary_exits, backup_exits = {}, {}
    violations = []
    for flow in instance["flows"]:
        flow_id = flow["id"]
        choices = flow.get("primary_exits", all_exits)
        recovery = flow.get("recovery_exits", all_exits)
        if not _exit_list(choices, exit_links) or not _exit_list(recovery, exit_links):
            violations.append(f"flow {flow_id!r}: invalid input primary or recovery allowlist")
            continue
        assigned = next(iter(normal_state[flow_id]["exit_rates_mbps"]), None)
        primary_exits[flow_id] = assigned
        backup_exits[flow_id] = set(recovery)
        if assigned is not None and assigned not in choices:
            violations.append(f"normal: flow {flow_id!r} uses disallowed primary exit {assigned!r}")
    if violations:
        return _failure(violations)

    scenario_metrics = {}
    for failed in outages:
        context = f"outage {failed!r}"
        state = evaluate(_with_failed_exit(instance, exit_links[failed]), "S", {
            "instance_id": instance["id"], "spec": "S", "flows": outage_plans[failed],
        })
        if not state["ok"]:
            violations.extend(f"{context}: {item}" for item in state["violations"])
            continue

        rerouted = []
        for flow in instance["flows"]:
            flow_id = flow["id"]
            row = state["metrics"]["flows"][flow_id]
            assigned = next(iter(row["exit_rates_mbps"]), None)
            primary = primary_exits[flow_id]
            if flow["kind"] == "best_effort":
                if assigned is not None:
                    violations.append(f"{context}: best-effort flow {flow_id!r} carries traffic")
            elif row["accepted"] != normal_state[flow_id]["accepted"]:
                violations.append(f"{context}: flow {flow_id!r} does not preserve normal admission")
            elif primary == failed:
                if assigned not in backup_exits[flow_id]:
                    violations.append(f"{context}: flow {flow_id!r} uses disallowed recovery exit {assigned!r}")
                else:
                    rerouted.append(flow_id)
            elif assigned != primary:
                violations.append(f"{context}: flow {flow_id!r} changes surviving primary exit {primary!r}")

        scenario_metrics[failed] = {
            "objective": state["objective"],
            "guaranteed_weight": state["objective"][0],
            "delivered_mbps": state["objective"][1],
            "exit_loads": state["metrics"]["exit_loads"],
            "link_loads": state["metrics"]["link_loads"],
            "flows": state["metrics"]["flows"],
            "rerouted_guarantees": rerouted,
        }
    if violations:
        return _failure(violations)
    normal["metrics"]["outages"] = scenario_metrics
    return normal
