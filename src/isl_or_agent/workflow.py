"""Prepare engineering inputs and evaluate the output of a local solver program."""

import json
from pathlib import Path
import subprocess
import sys

from .simulator import simulate


RULES = {
    "F": "A served flow uses its fixed_exit. It may split bandwidth across paths to that exit.",
    "S": "Choose one exit per served flow. A flow may split bandwidth across paths to its chosen exit.",
    "M": "A served flow may use paths to several exits. Enforce its service requirements across all paths.",
    "P": (
        "Choose one exit from each flow's allowed_exits list. For each exit, sum the rates of all "
        "best-effort flows and respect best_effort_exit_caps_mbps for that exit. Guaranteed traffic "
        "still counts toward physical link capacity."
    ),
    "Q": (
        "A served flow uses exactly required_egresses distinct exits. A flow that uses two exits "
        "delivers at least one quarter of its actual total rate through each exit. Sum the rates of "
        "flows in each quota_group at each exit and enforce group_exit_caps_mbps in addition to "
        "physical link capacity. Rejected flows use zero exits."
    ),
    "R": (
        "Choose one permitted primary exit per served flow. For each failed exit in instance.outages, "
        "export a separate outage allocation under the same key in solution.outages. Set the failed "
        "downlink capacity to zero and enforce the other capacities separately in each outage. "
        "Keep exactly the guaranteed flows admitted in the normal plan at or above their original "
        "minimum rates. Keep a surviving primary exit. If the primary fails, choose one permitted "
        "surviving recovery exit. All best-effort rates are zero in an outage. An omitted primary_exits "
        "or recovery_exits list permits any otherwise eligible exit. An empty list permits none."
    ),
}

SPECIFICATION = """# Traffic allocation specification

Read SERVICE_RULE.md and instance.json. Build a mathematical model for the
stated allocation problem and implement it as a standalone Python solver
program. The program accepts two positional paths: INPUT and OUTPUT.

## Network and traffic

The instance lists nodes, directed links, ground gateway exits, and flows.
A link has an identifier, source, destination, capacity_mbps, and delay_ms.
An exit maps to a downlink terminating at the common ground sink. Each
candidate path has an identifier and an ordered list of links. Its final
link leads to the path's declared exit.

Use only candidate paths. Sum the propagation delay along each used path
and enforce the flow's deadline_ms when given. Sum concurrent path rates
on each directed link, including downlinks, and respect its capacity.
Choose which guaranteed flows to admit. An admitted guaranteed flow
receives at least minimum_mbps and at most demand_mbps. A rejected flow
receives zero. Best-effort flows can receive any rate up to their demand.

## Objectives and allocation format

First maximize the sum of admitted guaranteed flow weights. With that
objective fixed, maximize the total delivered rate. For outage protection,
both objectives are computed on the normal allocation.

Write a JSON object with instance_id, spec, and flows. Include one row per
input flow with id, accepted, and allocations. Each positive allocation
has a candidate path_id and rate_mbps. Use an empty allocations array and
accepted=false for zero service. Under outage protection, also include
outages with one array of flow rows per declared failed exit.

## Development workflow

Map service rules to model constraints and document that mapping in
MODEL.md. Implement solve.py with a mathematical optimization solver.
Use the public instance and small contrasting cases to test the rules,
then revise the program in response to the checks. Run the program on the
development instance and save its allocation for independent verification.
"""


def read_json(path):
    """Read a UTF-8 JSON document."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    """Write a JSON document with portable finite numeric values."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
                    encoding="utf-8")


def write_packet(instance, mode, directory):
    """Write the model-generation inputs to a new directory."""
    if mode not in RULES:
        raise ValueError(f"Unknown service mode: {mode!r}")
    directory = Path(directory)
    directory.mkdir(parents=True)
    (directory / "SPECIFICATION.md").write_text(SPECIFICATION, encoding="utf-8")
    (directory / "SERVICE_RULE.md").write_text(
        f"# Service rule {mode}\n\n{RULES[mode]}\n\nUse {mode!r} as the output spec value.\n",
        encoding="utf-8",
    )
    write_json(directory / "instance.json", instance)


def run_program(instance_path, program_path, *, mode, directory, timeout):
    """Execute a local Python solver and verify its allocation independently."""
    instance_path = Path(instance_path).resolve()
    program_path = Path(program_path).resolve()
    instance = read_json(instance_path)
    if not program_path.is_file():
        raise ValueError(f"Solver program was not found: {program_path}")
    directory = Path(directory).resolve()
    directory.mkdir(parents=True)
    allocation_path = directory / "allocation.json"
    subprocess.run(
        [sys.executable, str(program_path), str(instance_path), str(allocation_path)],
        cwd=directory, stdin=subprocess.DEVNULL, check=True, timeout=timeout,
    )
    allocation = read_json(allocation_path)
    report = simulate(instance, allocation, mode=mode)
    write_json(directory / "report.json", report)
    return report
