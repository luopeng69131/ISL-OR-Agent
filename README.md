<div align="center">

# ISL-OR-Agent

**Automatic mathematical modeling and solving for LEO satellite traffic engineering**

English · [简体中文](README.zh-CN.md)

[Method](#automatic-modeling-and-solving) · [Quick start](#quick-start) · [Simulator guide](docs/simulator.md) · [Orbital data](docs/orbital-data.md)

</div>

<p align="center">
  <img src="assets/scenario.jpg" width="720" alt="A satellite network reroutes an emergency video flow from an unavailable ground gateway to an operating gateway over laser inter-satellite links">
</p>
<p align="center"><em>Inter-satellite links keep an alternate gateway within reach. A usable route also needs capacity and acceptable delay.</em></p>

When a ground gateway goes offline, a low Earth orbit (LEO) network can relay a video flow across satellites to an operating gateway. Usable paths must meet the flow's delay limit and together carry its required rate. Concurrent flows compete for the same inter-satellite and downlink capacity. Which flows can be admitted depends on where they leave the constellation and how bandwidth is allocated across their paths.

**ISL-OR-Agent turns engineering rules into runnable optimizers for these joint decisions.** A tool-using large language model (LLM) agent reads the rules and a development instance, derives a mathematical optimization model, and writes a program that calls a solver. The resulting program can solve new instances under the same rules. Each allocation can be independently replayed in the simulator.

## Automatic modeling and solving

<p align="center">
  <img src="assets/framework.svg" width="900" alt="ISL-OR-Agent workflow from a service specification to a generated solver program and independent allocation verification">
</p>
<p align="center"><em>The agent develops and tests a program for a service specification. The frozen program solves new instances, and the verifier checks each allocation.</em></p>

1. **Formulate the rules.** The agent maps the engineering specification to decisions about admission, gateway choice, and path rates. It records how the variables and constraints enforce the rules in `MODEL.md`.
2. **Implement and test the formulation.** The agent writes `solve.py` and runs it on the development instance and on small cases that should pass or fail a rule. It uses the observed outputs to refine the model and code before freezing the program.
3. **Solve each instance.** The generated program constructs the optimization problem using the current topology, capacities, and demand. It maximizes the total admitted weight of guaranteed flows, fixes that value, and then maximizes total delivered bandwidth. It exports admitted flows and their paths and rates.
4. **Verify the allocation.** The simulator reconstructs link and gateway loads from the exported path rates. It checks shared capacities, end-to-end propagation delays, admission requirements, and any declared outage scenarios. A verification report records delivered service and pinpoints rule violations.

### What a new service rule changes

A single-egress rule allows a flow to split its rate over several paths to the same gateway. If the operator adds outage protection, admitting a guaranteed flow in normal operation also requires maintaining its minimum rate in every declared outage. The model needs a separate set of path rates for each failure, tied to the same normal admission decisions. The solver can therefore account for backup capacity before admitting traffic. The four-satellite demo below exercises this rule.

A revised rule goes through the modeling and testing steps to produce a program for that policy. For changes in traffic or network conditions under the same rule, the frozen program reads the new instance and solves it directly. The repository exposes this workflow through [modeling packets and solver execution](src/isl_or_agent/workflow.py), a [two-stage COPT implementation](examples/copt_single_egress.py), and the [independent simulator](src/isl_or_agent/simulator.py).

## Quick start

Install with Python 3.8 or newer. The simulator and the bundled demo use the Python standard library at runtime.

```sh
git clone https://github.com/luopeng69131/ISL-OR-Agent.git
cd ISL-OR-Agent
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
```

### Run a gateway-outage scenario

The demo supplies a synthetic four-satellite network with two ground gateways, a guaranteed video flow, and a best-effort flow. Run it and then replay its allocation with the same simulator interface you can use for your own programs.

```sh
isl-or-agent demo --output-dir demo-output
isl-or-agent simulate demo-output/instance.json demo-output/allocation.json \
  --output demo-output/replay.json
```

| Operating state | Gateway used by the video flow | Admitted guaranteed weight | Total delivered rate |
| --- | --- | ---: | ---: |
| Normal | West, with 6 and 4 Mbit/s on two paths | 5 | 13 Mbit/s |
| West gateway outage | East, with 8 Mbit/s on a backup path | 5 | 8 Mbit/s |

The normal plan also delivers 3 Mbit/s of best-effort traffic. In the outage, the backup path preserves the video's 8 Mbit/s minimum. The output directory contains the network and workload in `instance.json`, path rates in `allocation.json`, and verification results in `report.json`. The second command writes those results to `replay.json`.

Try setting the backup to 7 Mbit/s with `isl-or-agent demo --backup-capacity 7 --output-dir tight-backup`. Replaying the same allocation identifies the overloaded link, records the violation, and returns exit status 1.

## Configure a scenario

| Set in the instance | What you can study |
| --- | --- |
| Satellites, directed inter-satellite links, ground gateways, capacities, and propagation delays | Bottlenecks along shared routes and at downlinks |
| Flow sources, offered rates, guaranteed minimum rates, path-delay limits, and priority weights | How service commitments affect admission and capacity allocation |
| Candidate paths and gateway eligibility | Fixed or selectable single egress, multipath, and multi-egress policies |
| Shared quotas and failed gateways | Policy limits and the ability to retain admitted guarantees in each outage |

Choose a mode to match the service rule. `F` fixes the egress gateway, `S` selects one gateway per served flow, and `M` allows multiple gateways. `P` adds eligibility lists and best-effort caps to single egress, `Q` specifies egress counts and shared quotas, and `R` adds single-gateway outage protection. For `simulate`, the mode defaults to the allocation's `spec` field and can be specified explicitly with `--mode`.

The replay report provides feasibility and violations, delivered path and flow rates, link and gateway loads, and admission and throughput objectives. In mode `R` it also reports the outcome of each separate outage scenario. The [simulator guide](docs/simulator.md) describes the JSON fields, units, and report structure.

## Connect a modeling agent or solver

Export a task packet containing `SPECIFICATION.md`, `SERVICE_RULE.md`, and `instance.json`. The packet pairs a concrete network and workload with the rules the optimizer should enforce.

```sh
isl-or-agent packet demo-output/instance.json --mode R \
  --output-dir modeling-task
```

Give the packet to a tool-using modeling agent and ask it to follow the development workflow in `SPECIFICATION.md`. It documents the formulation in `MODEL.md` and writes a Python program with the interface `python solve.py INPUT OUTPUT`. Once the program is ready, run it under the same rule and verify its allocation.

```sh
isl-or-agent run-solver modeling-task/instance.json modeling-task/solve.py \
  --mode R --output-dir agent-output --timeout 60
```

The runner saves `allocation.json` and `report.json` in the output directory. To try the same interface with a bundled implementation, use the [COPT example](examples/copt_single_egress.py) for selectable single egress. It uses a COPT runtime and license supplied by the user.

```sh
python -m pip install '.[copt]'
isl-or-agent run-solver demo-output/instance.json examples/copt_single_egress.py \
  --mode S --output-dir solver-output --timeout 60
```

## Build a scenario from orbital elements

The optional orbital adapter propagates OMM elements at a specified time, derives eligible inter-satellite links and gateway contacts, and converts candidate routes and traffic demands into simulator input. The bundled OMM sample is synthetic.

```sh
python -m pip install '.[orbits]'
python -m isl_or_agent.orbits examples/orbits/synthetic-omm.json \
  examples/orbits/config.json runs/orbital.json --epoch 2026-01-01T00:00:00Z
```

See [orbital data preparation](docs/orbital-data.md) for inputs and configurable geometry and traffic parameters.

## Community and license

We welcome new scenario examples, solver integrations, and improvements to the simulator through [issues](https://github.com/luopeng69131/ISL-OR-Agent/issues) and pull requests. The project is available under the [MIT License](LICENSE).
