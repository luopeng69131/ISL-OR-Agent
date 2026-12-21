"""A compact selectable-single-egress solver with two lexicographic stages."""

import argparse
from collections import defaultdict
import math
from pathlib import Path

import coptpy as cp
from coptpy import COPT

from isl_or_agent import simulate
from isl_or_agent.workflow import read_json, write_json


def solve(instance):
    rows = [{"id": flow["id"], "accepted": False, "allocations": []} for flow in instance["flows"]]
    allocation = {"instance_id": instance["id"], "spec": "S", "flows": rows}
    empty = simulate(instance, allocation)
    if not empty["ok"]:
        raise ValueError("; ".join(empty["violations"]))

    links = {link["id"]: link for link in instance["links"]}
    environment = cp.Envr()
    model = environment.createModel("single_egress")
    model.setParam(COPT.Param.Threads, 1)
    model.setParam(COPT.Param.FeasTol, 1e-9)
    model.setParam(COPT.Param.IntTol, 1e-9)
    model.setParam(COPT.Param.RelGap, 0)
    model.setParam(COPT.Param.AbsGap, 0)

    path_rates = {}
    link_terms = defaultdict(list)
    admission_terms = []
    for flow in instance["flows"]:
        by_exit = defaultdict(list)
        deadline = flow.get("deadline_ms")
        for path in flow["paths"]:
            delay = math.fsum(links[link]["delay_ms"] for link in path["links"])
            if deadline is None or delay <= deadline:
                by_exit[path["exit_id"]].append(path)

        choices = []
        for paths in by_exit.values():
            selected = model.addVar(vtype=COPT.BINARY)
            choices.append(selected)
            rates_at_exit = []
            for path in paths:
                rate = model.addVar(lb=0, ub=flow["demand_mbps"])
                path_rates[flow["id"], path["id"]] = rate
                rates_at_exit.append(rate)
                for link in path["links"]:
                    link_terms[link].append(rate)

            total = cp.quicksum(rates_at_exit)
            model.addConstr(total <= flow["demand_mbps"] * selected)
            if flow["kind"] == "guaranteed":
                model.addConstr(total >= flow["minimum_mbps"] * selected)
                admission_terms.append(flow["weight"] * selected)

        if choices:
            model.addConstr(cp.quicksum(choices) <= 1)

    if not path_rates:
        return allocation

    for link, rates in link_terms.items():
        model.addConstr(cp.quicksum(rates) <= links[link]["capacity_mbps"])

    if admission_terms:
        weight = cp.quicksum(admission_terms)
        model.setObjective(weight, COPT.MAXIMIZE)
        model.solve()
        if model.status != COPT.OPTIMAL:
            raise RuntimeError("COPT did not prove the maximum admission weight")
        model.addConstr(weight == round(model.objval))

    model.setObjective(cp.quicksum(path_rates.values()), COPT.MAXIMIZE)
    model.solve()
    if model.status != COPT.OPTIMAL:
        raise RuntimeError("COPT did not prove the maximum delivered rate")

    for row, flow in zip(rows, instance["flows"]):
        for path in flow["paths"]:
            rate = path_rates.get((flow["id"], path["id"]))
            if rate is not None and rate.x > 0:
                row["allocations"].append({"path_id": path["id"], "rate_mbps": rate.x})
        row["accepted"] = bool(row["allocations"])
    return allocation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write_json(args.output, solve(read_json(args.input)))


if __name__ == "__main__":
    main()
