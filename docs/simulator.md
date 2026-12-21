# Satellite traffic simulator

ISL-OR-Agent evaluates path-and-rate allocations on a satellite topology
snapshot. Flows enter at satellites and use directed inter-satellite links
(ISLs) to reach one or more downlinks. Gateway outage scenarios reuse the same
snapshot with the selected downlink unavailable. The simulator reconstructs
service and capacity usage in each scenario from the input and allocation.

## Build an instance

The demo command writes an editable `instance.json`. The Python
`demo_scenario()` function returns the same input and allocation as dictionaries.
For orbital snapshots, see the [orbital data guide](orbital-data.md).

| Field | Value |
| --- | --- |
| `id` | String identifier of the instance. |
| `nodes` | Unique satellite IDs and the common sink `ground`. |
| `links` | Directed links with `id`, `src`, `dst`, `capacity_mbps`, and `delay_ms`. |
| `exits` | Gateways with `id` and `link_id`. Each link runs from a distinct access satellite to `ground`. |
| `flows` | Traffic with `id`, `src`, `dst` (`ground`), `kind`, `demand_mbps`, `minimum_mbps`, `deadline_ms`, `weight`, `fixed_exit`, and `paths`. |
| `flows[].paths` | Candidate paths with `id`, `exit_id`, and an ordered `links` list that ends at the exit downlink. |

Use `guaranteed` for flows that need a positive minimum rate and a delay bound.
For `best_effort` traffic, set `minimum_mbps` to zero. A null
`deadline_ms` permits any propagation delay for best-effort flows. Flow weights
are integers. Capacity is shared by all positive path rates that traverse a
directed link, including the final downlink. Path delay is the sum of the
propagation delays of its links.

## Choose a service rule

| Mode | Gateway rule | Additional fields |
| --- | --- | --- |
| `F` | Fixed single egress | Each served flow uses its `fixed_exit`. |
| `S` | Selectable single egress | Each served flow uses one gateway. |
| `M` | Multiple egresses | A flow may use multiple gateways. |
| `P` | Eligible egresses and best-effort caps | Per-flow `allowed_exits` and an instance-level `best_effort_exit_caps_mbps` map covering every gateway. |
| `Q` | Required egress count and shared quotas | `required_egresses` is 1 for best effort and 1 or 2 for guaranteed traffic. Set `quota_group` for guaranteed flows subject to `group_exit_caps_mbps`, a map from group to limits at every gateway. Each of two selected gateways must carry at least one quarter of the flow's delivered rate. |
| `R` | Outage protection | `outages` lists the gateways to fail individually. Optional `primary_exits` and `recovery_exits` arrays restrict the primary and the replacement when that primary fails. A missing list allows every gateway, while an empty list permits none. |

A served flow can split its rate across paths at each permitted gateway. In
mode `R`, the allocation includes a normal plan and one plan per failed
gateway. Each outage preserves the normal admission decisions for guaranteed
traffic, keeps surviving primaries, and gives best-effort flows zero service.
Capacity is checked separately for each outage.

## Evaluate an allocation

An allocator supplies a JSON object with `instance_id`, `spec`, and `flows`.
Every input flow has one row with `id`, `accepted`, and `allocations`.
The latter is an array of objects with `path_id` and a positive `rate_mbps`.
A row with no service uses `"accepted": false` and an empty array. In mode `R`,
add an `outages` object that maps each failed gateway ID to an array with a row
for every input flow.

```bash
isl-or-agent simulate instance.json allocation.json --output report.json
```

The command exits with status 0 for a feasible allocation and 1 if the report
contains violations. It determines the service rule from `allocation.spec`.
To enforce an expected rule, pass `--mode`.

| Report field | Value |
| --- | --- |
| `ok` and `violations` | Feasibility and diagnostics, such as excess link load, a latency violation, or an unavailable recovery path. |
| `objective` | The normal-plan pair `[admitted guaranteed weight, delivered Mbps]` for a feasible allocation. |
| `metrics.flows` | Admission, delivered rate, carrying paths and delays, and rates by exit. |
| `metrics.link_loads` and `metrics.exit_loads` | Reconstructed load and utilization by directed link and gateway. |
| `metrics.outages` | Mode `R` scenario objectives, utilization, per-flow delivery, and rerouted guarantees. |

The Python entry point is `isl_or_agent.simulate(instance, allocation,
mode=None)`. Its verdict lets you compare multiple planners on the same
instance, test service-rule changes, or automate checks over your own set of
snapshots.

## Connect a solver program

`isl-or-agent packet instance.json --mode S --output-dir modeling-task` writes
the engineering brief, selected operating rule, and development instance.
The solver program accepts the input path and output path as its two
positional arguments. The workflow executes it with a wall-clock limit and
evaluates the allocation through the same simulator.

```bash
isl-or-agent run-solver instance.json solve.py --mode S --output-dir solver-output --timeout 60
```

The [COPT example](../examples/copt_single_egress.py) shows how path rates,
gateway selectors, shared capacities, and the two optimization stages fit
together. The example uses the vendor's separately installed COPT runtime.
