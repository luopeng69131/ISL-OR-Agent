"""Command-line interface for demonstration, simulation, and solver integration."""

import argparse
import json
import math
from pathlib import Path
import subprocess

from .demo import demo_scenario
from .simulator import simulate
from .workflow import RULES, read_json, run_program, write_json, write_packet


def positive_seconds(value):
    seconds = float(value)
    if not math.isfinite(seconds) or seconds <= 0:
        raise argparse.ArgumentTypeError("the timeout must be finite and positive")
    return seconds


def show_report(report, output=None):
    if output is not None:
        write_json(output, report)
    print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    return 0 if report["ok"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    demo = commands.add_parser("demo", help="generate and verify a synthetic outage scenario")
    demo.add_argument("--output-dir", type=Path, default=Path("demo-output"))
    demo.add_argument("--backup-capacity", type=float, default=12.0, metavar="MBPS")

    replay = commands.add_parser("simulate", help="check a supplied allocation and report its metrics")
    replay.add_argument("instance", type=Path)
    replay.add_argument("allocation", type=Path)
    replay.add_argument("--mode", choices=RULES)
    replay.add_argument("--output", type=Path)

    packet = commands.add_parser("packet", help="write engineering inputs for a modeling agent")
    packet.add_argument("instance", type=Path)
    packet.add_argument("--mode", choices=RULES, required=True)
    packet.add_argument("--output-dir", type=Path, required=True)

    solver = commands.add_parser("run-solver", help="run and check a local Python solver program")
    solver.add_argument("instance", type=Path)
    solver.add_argument("program", type=Path)
    solver.add_argument("--mode", choices=RULES, required=True)
    solver.add_argument("--output-dir", type=Path, required=True)
    solver.add_argument("--timeout", type=positive_seconds, default=60.0)

    args = parser.parse_args(argv)
    try:
        if args.command == "demo":
            instance, allocation = demo_scenario(backup_capacity_mbps=args.backup_capacity)
            args.output_dir.mkdir(parents=True)
            write_json(args.output_dir / "instance.json", instance)
            write_json(args.output_dir / "allocation.json", allocation)
            return show_report(simulate(instance, allocation), args.output_dir / "report.json")
        if args.command == "simulate":
            return show_report(
                simulate(read_json(args.instance), read_json(args.allocation), mode=args.mode),
                args.output,
            )
        if args.command == "packet":
            write_packet(read_json(args.instance), args.mode, args.output_dir)
            print(f"Modeling inputs written to {args.output_dir}")
            return 0
        return show_report(run_program(
            args.instance, args.program, mode=args.mode, directory=args.output_dir, timeout=args.timeout,
        ))
    except FileExistsError as error:
        parser.exit(2, f"Choose a new output directory: {error.filename}\n")
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    raise SystemExit(main())
