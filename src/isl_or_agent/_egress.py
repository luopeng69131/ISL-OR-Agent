"""Validate a multi-egress traffic allocation and recompute its objectives."""

import math

from ._paths import _exceeds, _failure, _identifier, evaluate_paths


MODES = ("F", "S", "M")
GROUND = "ground"


def _exit_index(instance, violations):
    exits = instance.get("exits")
    if not isinstance(exits, list) or not exits:
        violations.append("instance.exits must be a nonempty array")
        return {}
    if GROUND not in instance["nodes"]:
        violations.append(f"instance.nodes must contain the common sink {GROUND!r}")

    links = {link["id"]: link for link in instance["links"]}
    by_exit = {}
    sources = set()
    access_ids = set()
    for position, row in enumerate(exits):
        if not isinstance(row, dict) or not _identifier(row.get("id")):
            violations.append(f"instance.exits[{position}] requires a nonempty string id")
            continue
        exit_id = row["id"]
        if exit_id in by_exit:
            violations.append(f"instance.exits contains duplicate id {exit_id!r}")
            continue
        link_id = row.get("link_id")
        if not _identifier(link_id) or link_id not in links:
            violations.append(f"exit {exit_id!r} references unknown link {link_id!r}")
            continue
        link = links[link_id]
        if link["src"] == GROUND or link["dst"] != GROUND:
            violations.append(f"exit {exit_id!r} must have an incoming access link to {GROUND!r}")
        if link_id in access_ids:
            violations.append(f"access link {link_id!r} is used by multiple exits")
        if link["src"] in sources:
            violations.append(f"satellite {link['src']!r} is the access source of multiple exits")
        by_exit[exit_id] = link
        access_ids.add(link_id)
        sources.add(link["src"])

    for link_id, link in links.items():
        if link["src"] == GROUND:
            violations.append(f"link {link_id!r} leaves the ground sink")
        if link["dst"] == GROUND and link_id not in access_ids:
            violations.append(f"ground access link {link_id!r} is missing a declared exit")
    return by_exit


def _flow_exit_index(instance, exits, violations):
    access_ids = {link["id"] for link in exits.values()}
    flow_exits = {}
    for flow in instance["flows"]:
        flow_id = flow["id"]
        if flow["dst"] != GROUND:
            violations.append(f"flow {flow_id!r} must end at the common sink {GROUND!r}")
        fixed_exit = flow.get("fixed_exit")
        if not _identifier(fixed_exit) or fixed_exit not in exits:
            violations.append(f"flow {flow_id!r} has unknown fixed exit {fixed_exit!r}")
        path_exits = {}
        for path in flow["paths"]:
            label = f"flow {flow_id!r}, path {path['id']!r}"
            exit_id = path.get("exit_id")
            if not _identifier(exit_id) or exit_id not in exits:
                violations.append(f"{label} declares unknown exit {exit_id!r}")
                continue
            if path["links"][-1] != exits[exit_id]["id"]:
                violations.append(f"{label} does not end at its declared exit {exit_id!r}")
            if not access_ids.isdisjoint(path["links"][:-1]):
                violations.append(f"{label} uses a ground access link before the last hop")
            path_exits[path["id"]] = exit_id
        flow_exits[flow_id] = (fixed_exit, path_exits)
    return flow_exits


def evaluate(instance, spec, solution):
    """Check candidate use, service, and exit constraints for F, S, or M.

    F permits only the fixed exit. S permits one distinct exit per served
    flow. M permits any combination of eligible exits. All three allow
    multiple paths to one permitted exit. The shared checker recomputes
    directed-link capacity, delays, QoS constraints, and the ordered objective.
    """
    if spec not in MODES:
        return _failure([f"unknown specification {spec!r}, expected F, S, or M"])
    if not isinstance(solution, dict) or solution.get("spec") != spec:
        return _failure([f"solution.spec must be {spec!r}"])

    result = evaluate_paths(instance, solution)
    if not result["ok"]:
        return result

    violations = []
    exits = _exit_index(instance, violations)
    flow_exits = _flow_exit_index(instance, exits, violations)
    if violations:
        return _failure(violations)

    rates_by_exit = {exit_id: [] for exit_id in exits}
    moved = 0
    moved_all = 0
    same_exit_multipath = 0
    multiple_exits = 0
    for row in solution["flows"]:
        flow_id = row["id"]
        fixed_exit, path_exits = flow_exits[flow_id]
        flow_rates_by_exit = {}
        for allocation in row["allocations"]:
            exit_id = path_exits[allocation["path_id"]]
            rate = allocation["rate_mbps"]
            flow_rates_by_exit.setdefault(exit_id, []).append(rate)
            rates_by_exit[exit_id].append(rate)

        departure_exits = set(flow_rates_by_exit) - {fixed_exit}
        if spec == "F" and departure_exits:
            violations.append(
                f"flow {flow_id!r} uses {sorted(departure_exits)!r} outside fixed exit {fixed_exit!r}"
            )
        if spec == "S" and len(flow_rates_by_exit) > 1:
            violations.append(f"flow {flow_id!r} uses multiple exits under specification S")

        moved += bool(departure_exits)
        moved_all += bool(departure_exits) and fixed_exit not in flow_rates_by_exit
        same_exit_multipath += any(len(rates) > 1 for rates in flow_rates_by_exit.values())
        multiple_exits += len(flow_rates_by_exit) > 1
        result["metrics"]["flows"][flow_id].update(
            fixed_exit=fixed_exit,
            exit_rates_mbps={exit_id: math.fsum(rates) for exit_id, rates in flow_rates_by_exit.items()},
        )

    exit_loads = {}
    for exit_id, link in exits.items():
        load = math.fsum(rates_by_exit[exit_id])
        capacity = link["capacity_mbps"]
        if _exceeds(load, capacity):
            violations.append(f"exit {exit_id!r}: load {load:.12g} Mbps exceeds capacity {capacity:.12g} Mbps")
        exit_loads[exit_id] = {
            "link_id": link["id"],
            "load_mbps": load,
            "capacity_mbps": capacity,
            "utilization": load / capacity if capacity > 0 else None,
        }
    if violations:
        return _failure(violations)

    # A flow may use multiple paths to one exit and also use other exits.
    result["metrics"].update(
        exit_loads=exit_loads,
        flows_moved_off_fixed=moved,
        flows_exclusively_off_fixed=moved_all,
        flows_with_multiple_paths_at_one_exit=same_exit_multipath,
        flows_with_multiple_exits=multiple_exits,
    )
    return result
