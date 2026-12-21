"""Reconstruct path delays, admission, and link loads from a flow allocation."""

import math


ABS_TOLERANCE = 1e-6
REL_TOLERANCE = 1e-9


def _exceeds(value, limit):
    # Scale down the absolute tolerance for small limits. Zero remains exact.
    return value > limit and not math.isclose(
        value,
        limit,
        abs_tol=min(ABS_TOLERANCE, limit * ABS_TOLERANCE),
        rel_tol=REL_TOLERANCE,
    )


def _number(value, *, positive=False):
    if type(value) not in (float, int):
        return False
    try:
        finite = math.isfinite(value)
    except OverflowError:
        return False
    return finite and (value > 0 if positive else value >= 0)


def _identifier(value):
    return isinstance(value, str) and bool(value.strip())


def _index_rows(rows, label, violations):
    if not isinstance(rows, list):
        violations.append(f"{label} must be an array")
        return {}
    indexed = {}
    for position, row in enumerate(rows):
        if not isinstance(row, dict) or not _identifier(row.get("id")):
            violations.append(f"{label}[{position}] requires a nonempty string id")
            continue
        identifier = row["id"]
        if identifier in indexed:
            violations.append(f"{label} contains duplicate id {identifier!r}")
            continue
        indexed[identifier] = row
    return indexed


def _verify_paths(flow, links, label, violations):
    path_index = {}
    paths = _index_rows(flow.get("paths"), f"{label}.paths", violations)
    for path_id, path in paths.items():
        path_label = f"{label}, path {path_id!r}"
        link_ids = path.get("links")
        if not isinstance(link_ids, list) or not link_ids:
            violations.append(f"{path_label} requires a nonempty links array")
            continue

        current_node = flow["src"]
        visited_nodes = {current_node}
        link_delays = []
        for link_id in link_ids:
            if not _identifier(link_id) or link_id not in links:
                violations.append(f"{path_label} references unknown link {link_id!r}")
                break
            link = links[link_id]
            if link["src"] != current_node:
                violations.append(f"{path_label} is discontinuous at link {link_id!r}")
                break
            current_node = link["dst"]
            if current_node in visited_nodes:
                violations.append(f"{path_label} revisits node {current_node!r}")
                break
            visited_nodes.add(current_node)
            link_delays.append(link["delay_ms"])
        else:
            if current_node == flow["dst"]:
                path_index[path_id] = (link_ids, math.fsum(link_delays))
            else:
                violations.append(f"{path_label} does not end at {flow['dst']!r}")
    return path_index


def _failure(violations):
    return {"ok": False, "violations": violations, "objective": None, "metrics": None}


def evaluate_paths(instance, solution):
    """Return a verdict with the lexicographic objective and recomputed metrics.

    An objective is reported for valid solutions only, ordered by admitted
    guaranteed weight, then total allocated Mbps. Rates and deadlines allow
    absolute comparison error of up to 1e-6 in their respective units and
    relative comparison error of 1e-9. For small limits the absolute tolerance
    is capped at one millionth of the limit. Every allocation must carry a
    positive rate. A flow with zero allocation has an empty allocations array.
    """
    try:
        return _evaluate(instance, solution)
    except OverflowError:
        return _failure(["a rate or delay sum exceeds the finite numeric range"])


def _evaluate(instance, solution):
    if not isinstance(instance, dict) or not _identifier(instance.get("id")):
        return _failure(["instance requires a nonempty string id"])
    if not isinstance(solution, dict):
        return _failure(["solution must be an object"])

    violations = []
    node_ids = instance.get("nodes")
    if not isinstance(node_ids, list) or not all(_identifier(node) for node in node_ids):
        return _failure(["instance.nodes must be an array of node identifiers"])
    nodes = set(node_ids)
    if len(nodes) != len(node_ids):
        violations.append("instance.nodes contains duplicate identifiers")

    links = _index_rows(instance.get("links"), "instance.links", violations)
    flows = _index_rows(instance.get("flows"), "instance.flows", violations)
    for link_id, link in links.items():
        label = f"link {link_id!r}"
        src, dst = link.get("src"), link.get("dst")
        if not (_identifier(src) and src in nodes and _identifier(dst) and dst in nodes):
            violations.append(f"{label} has an unknown endpoint")
        elif src == dst:
            violations.append(f"{label} has the same source and destination")
        for field in ("capacity_mbps", "delay_ms"):
            if not _number(link.get(field)):
                violations.append(f"{label}.{field} must be finite and nonnegative")
    if violations:
        return _failure(violations)

    flow_paths = {}
    for flow_id, flow in flows.items():
        label = f"flow {flow_id!r}"
        src, dst = flow.get("src"), flow.get("dst")
        if not (_identifier(src) and src in nodes and _identifier(dst) and dst in nodes):
            violations.append(f"{label} has an unknown endpoint")
        elif src == dst:
            violations.append(f"{label} has the same source and destination")
        else:
            flow_paths[flow_id] = _verify_paths(flow, links, label, violations)

        kind = flow.get("kind")
        if kind not in ("guaranteed", "best_effort"):
            violations.append(f"{label} has unknown kind {kind!r}")
        demand, minimum = flow.get("demand_mbps"), flow.get("minimum_mbps")
        if not _number(demand, positive=True):
            violations.append(f"{label}.demand_mbps must be finite and positive")
        if kind == "guaranteed":
            if not _number(minimum, positive=True):
                violations.append(f"{label}.minimum_mbps must be finite and positive")
            elif _number(demand, positive=True) and minimum > demand:
                violations.append(f"{label}.minimum_mbps exceeds its demand")
        elif kind == "best_effort" and (not _number(minimum) or minimum != 0):
            violations.append(f"{label}.minimum_mbps must be zero for best effort")
        deadline = flow.get("deadline_ms")
        if kind == "guaranteed" or deadline is not None:
            if not _number(deadline, positive=True):
                violations.append(f"{label}.deadline_ms must be finite and positive")
        if type(flow.get("weight")) is not int:
            violations.append(f"{label}.weight must be an integer")
    if violations:
        return _failure(violations)

    if solution.get("instance_id") != instance["id"]:
        violations.append(f"solution.instance_id must be {instance['id']!r}")

    rows = _index_rows(solution.get("flows"), "solution.flows", violations)
    for flow_id in sorted(set(rows) - set(flows)):
        violations.append(f"solution contains unknown flow {flow_id!r}")
    for flow_id in sorted(set(flows) - set(rows)):
        violations.append(f"solution is missing flow {flow_id!r}")

    link_rates = {link_id: [] for link_id in links}
    flow_results = {}
    guaranteed_weight = 0
    for flow_id, flow in flows.items():
        if flow_id not in rows:
            continue
        label = f"flow {flow_id!r}"
        row = rows[flow_id]
        accepted = row.get("accepted")
        if type(accepted) is not bool:
            violations.append(f"{label}.accepted must be a boolean")

        allocations = row.get("allocations")
        if not isinstance(allocations, list):
            violations.append(f"{label}.allocations must be an array")
            continue
        rates = []
        used_paths = []
        seen_paths = set()
        for position, allocation in enumerate(allocations):
            if not isinstance(allocation, dict):
                violations.append(f"{label}.allocations[{position}] must be an object")
                continue
            path_id = allocation.get("path_id")
            if not _identifier(path_id) or path_id not in flow_paths[flow_id]:
                violations.append(f"{label} allocates to unknown candidate path {path_id!r}")
                continue
            if path_id in seen_paths:
                violations.append(f"{label} has duplicate allocation to path {path_id!r}")
                continue
            seen_paths.add(path_id)
            rate = allocation.get("rate_mbps")
            if not _number(rate, positive=True):
                violations.append(f"{label}, path {path_id!r} requires a finite positive rate")
                continue
            link_ids, delay = flow_paths[flow_id][path_id]
            deadline = flow.get("deadline_ms")
            if deadline is not None and _exceeds(delay, deadline):
                violations.append(
                    f"{label}, path {path_id!r}: delay {delay:.12g} ms exceeds {deadline:.12g} ms"
                )
            rates.append(rate)
            used_paths.append({"path_id": path_id, "rate_mbps": rate, "delay_ms": delay})
            for link_id in link_ids:
                link_rates[link_id].append(rate)

        delivered = math.fsum(rates)
        demand = flow["demand_mbps"]
        if _exceeds(delivered, demand):
            violations.append(f"{label}: delivered {delivered:.12g} Mbps exceeds demand {demand:.12g} Mbps")

        if flow["kind"] == "guaranteed":
            minimum = flow["minimum_mbps"]
            if accepted is True and (delivered == 0 or _exceeds(minimum, delivered)):
                violations.append(
                    f"{label}: accepted with {delivered:.12g} Mbps below minimum {minimum:.12g} Mbps"
                )
            if accepted is False and delivered > 0:
                violations.append(f"{label}: denied guaranteed flow carries traffic")
            if accepted is True:
                guaranteed_weight += flow["weight"]
        elif type(accepted) is bool and accepted != (delivered > 0):
            violations.append(f"{label}: best-effort acceptance must match positive delivery")
        flow_results[flow_id] = {
            "accepted": accepted,
            "delivered_mbps": delivered,
            "carrying_paths": len(rates),
            "paths": used_paths,
        }

    peak_link = None
    link_loads = {}
    for link_id, rates in link_rates.items():
        load = math.fsum(rates)
        capacity = links[link_id]["capacity_mbps"]
        if _exceeds(load, capacity):
            violations.append(f"link {link_id!r}: load {load:.12g} Mbps exceeds capacity {capacity:.12g} Mbps")
        utilization = load / capacity if capacity > 0 else None
        row = {
            "id": link_id,
            "load_mbps": load,
            "capacity_mbps": capacity,
            "utilization": utilization,
        }
        link_loads[link_id] = row
        if utilization is not None and (peak_link is None or utilization > peak_link["utilization"]):
            peak_link = row
    if violations:
        return _failure(violations)

    total_delivered = math.fsum(result["delivered_mbps"] for result in flow_results.values())
    guaranteed_ids = [flow_id for flow_id, flow in flows.items() if flow["kind"] == "guaranteed"]
    guaranteed_served = sum(flow_results[flow_id]["accepted"] for flow_id in guaranteed_ids)
    return {
        "ok": True,
        "violations": [],
        "objective": [guaranteed_weight, total_delivered],
        "metrics": {
            "guaranteed_served": guaranteed_served,
            "guaranteed_total": len(guaranteed_ids),
            "guaranteed_allocated_mbps": math.fsum(
                flow_results[flow_id]["delivered_mbps"] for flow_id in guaranteed_ids
            ),
            "peak_link": peak_link,
            "link_loads": link_loads,
            "flows": flow_results,
        },
    }
