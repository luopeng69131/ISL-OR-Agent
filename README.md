<div align="center">

# ISL-OR-Agent

**A configurable traffic engineering simulator for low Earth orbit satellite networks**

English · [简体中文](README.zh-CN.md)

[Quick start](#quick-start) · [Simulator guide](docs/simulator.md) · [Orbital data](docs/orbital-data.md)

</div>

<p align="center">
  <img src="assets/scenario.jpg" width="720" alt="A satellite network reroutes an emergency video flow from an unavailable ground gateway to an operating gateway over laser inter-satellite links">
</p>
<p align="center"><em>Inter-satellite links keep an alternate gateway within reach. A usable route also needs capacity and acceptable delay.</em></p>

When a ground gateway goes offline, a low Earth orbit (LEO) network can relay traffic across satellites to another gateway. A video call still needs enough bandwidth and low enough delay, and concurrent traffic competes for the same inter-satellite and downlink capacity. **ISL-OR-Agent models which flows to admit, where they leave the constellation, and how to split traffic among eligible paths.** Use the simulator to configure these decisions, replay your own allocations, and inspect what happens when a gateway loses service.

## How it works

<p align="center">
  <img src="assets/framework.svg" width="900" alt="ISL-OR-Agent workflow from engineering specifications through solver program generation to independent allocation verification">
</p>

1. **Specify the service.** A modeling packet pairs a network snapshot and flow demands with an engineering specification and an egress rule.
2. **Generate a solver program.** An agent translates the rule into mathematical constraints, implements the objectives, and runs executable rule checks before delivering the program.
3. **Replay and verify.** The simulator reconstructs an allocation from its path rates and independently evaluates capacity, delays, and the service rule. The same solver program can accept a new snapshot or workload under that rule.

Explore the [modeling workflow](src/isl_or_agent/workflow.py) and [simulator entry point](src/isl_or_agent/simulator.py).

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

## Connect your solver

Export a task packet containing `SPECIFICATION.md`, `SERVICE_RULE.md`, and `instance.json`. Use it as input to a modeling agent or your own implementation.

```sh
isl-or-agent packet demo-output/instance.json --mode R \
  --output-dir modeling-task
```

The program interface is `python solve.py INPUT OUTPUT`. `run-solver` runs a local Python program under a time budget and independently verifies the allocation it exports. The [COPT example](examples/copt_single_egress.py) illustrates the two-stage objective for selectable single egress. It uses a COPT runtime and license supplied by the user.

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
