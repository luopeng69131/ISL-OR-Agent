"""Check that orbital data can feed the independent allocation simulator."""

import importlib.util
import json
from pathlib import Path
import unittest

from isl_or_agent import simulate


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "orbits"


@unittest.skipUnless(
    all(importlib.util.find_spec(name) for name in ("networkx", "sgp4")),
    "orbital adapter dependencies are installed through the orbits extra",
)
class OrbitalAdapterTests(unittest.TestCase):
    def test_synthetic_snapshot_and_outage(self):
        from isl_or_agent.orbits import build_instance

        records = json.loads((EXAMPLE / "synthetic-omm.json").read_text())
        config = json.loads((EXAMPLE / "config.json").read_text())
        instance = build_instance(records, config, "2026-01-01T00:00:00Z")
        self.assertEqual(len(instance["nodes"]), 5)
        self.assertEqual(len({exit["satellite_id"] for exit in instance["exits"]}), 2)

        def allocate(flow, exit_id, rate):
            route = next(p for p in flow["paths"] if p["exit_id"] == exit_id)
            return {"id": flow["id"], "accepted": True,
                    "allocations": [{"path_id": route["id"], "rate_mbps": rate}]}

        video, bulk = instance["flows"]
        allocation = {
            "instance_id": instance["id"],
            "spec": "R",
            "flows": [allocate(video, "A", 8), allocate(bulk, "B", 10)],
            "outages": {"A": [allocate(video, "B", 5), {
                "id": bulk["id"], "accepted": False, "allocations": [],
            }]},
        }
        report = simulate(instance, allocation)
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["objective"], [3, 18.0])
        self.assertEqual(report["metrics"]["outages"]["A"]["rerouted_guarantees"], ["video"])
