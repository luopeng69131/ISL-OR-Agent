"""Exercise the public simulation API on compact synthetic networks."""

from copy import deepcopy
import unittest

from isl_or_agent.demo import demo_scenario
from isl_or_agent.simulator import simulate


class SimulatorTests(unittest.TestCase):
    def test_demo_and_outage_replay(self):
        instance, allocation = demo_scenario()
        before = deepcopy((instance, allocation))
        report = simulate(instance, allocation)
        self.assertTrue(report["ok"], report["violations"])
        self.assertEqual(report["objective"], [5, 13.0])
        self.assertEqual(report["metrics"]["link_loads"]["relay-west"]["load_mbps"], 7.0)
        self.assertEqual(report["metrics"]["exit_loads"]["west"]["load_mbps"], 13.0)
        self.assertEqual(report["metrics"]["flows"]["video"]["carrying_paths"], 2)
        outage = report["metrics"]["outages"]["west"]
        self.assertEqual(outage["objective"], [5, 8.0])
        self.assertEqual(outage["rerouted_guarantees"], ["video"])
        self.assertEqual(outage["exit_loads"]["west"]["capacity_mbps"], 0)
        self.assertEqual((instance, allocation), before)

    def test_insufficient_backup_capacity(self):
        instance, allocation = demo_scenario(backup_capacity_mbps=7.0)
        report = simulate(instance, allocation)
        self.assertFalse(report["ok"])
        self.assertTrue(any("outage 'west'" in v and "east-downlink" in v for v in report["violations"]))
        self.assertTrue(simulate(instance, dict(allocation, spec="S"))["ok"])

    def test_fixed_single_and_multiple_egress_rules(self):
        instance, allocation = demo_scenario()
        self.assertTrue(simulate(instance, dict(allocation, spec="F"))["ok"])
        allocation["flows"][0]["allocations"] = [{"path_id": "east-direct", "rate_mbps": 10.0}]
        self.assertFalse(simulate(instance, dict(allocation, spec="F"))["ok"])
        self.assertTrue(simulate(instance, dict(allocation, spec="S"))["ok"])
        allocation["flows"][0]["allocations"] = [
            {"path_id": "west-direct", "rate_mbps": 6.0},
            {"path_id": "east-direct", "rate_mbps": 4.0},
        ]
        self.assertFalse(simulate(instance, dict(allocation, spec="S"))["ok"])
        self.assertTrue(simulate(instance, dict(allocation, spec="M"))["ok"])

    def test_allowlists_and_quotas(self):
        instance, allocation = demo_scenario()
        for flow in instance["flows"]:
            flow["allowed_exits"] = ["west"]
        instance["best_effort_exit_caps_mbps"] = {"west": 3.0, "east": 0.0}
        self.assertTrue(simulate(instance, dict(allocation, spec="P"))["ok"])
        instance["best_effort_exit_caps_mbps"]["west"] = 2.0
        report = simulate(instance, dict(allocation, spec="P"))
        self.assertFalse(report["ok"])
        self.assertIn("aggregate best-effort cap", report["violations"][0])

        instance["flows"][0].update(required_egresses=2, quota_group="priority")
        instance["flows"][1].update(required_egresses=1)
        instance["group_exit_caps_mbps"] = {"priority": {"west": 6.0, "east": 4.0}}
        allocation["flows"][0]["allocations"] = [
            {"path_id": "west-direct", "rate_mbps": 6.0},
            {"path_id": "east-direct", "rate_mbps": 4.0},
        ]
        self.assertTrue(simulate(instance, dict(allocation, spec="Q"))["ok"])
        instance["group_exit_caps_mbps"]["priority"]["east"] = 3.0
        report = simulate(instance, dict(allocation, spec="Q"))
        self.assertFalse(report["ok"])
        self.assertIn("group exit quota", report["violations"][0])

    def test_malformed_input_and_late_path(self):
        instance, allocation = demo_scenario()
        self.assertFalse(simulate(None, allocation)["ok"])
        self.assertFalse(simulate(instance, None)["ok"])
        self.assertFalse(simulate(instance, allocation, mode="unsupported")["ok"])
        instance["flows"][0]["deadline_ms"] = 2.1
        report = simulate(instance, allocation)
        self.assertFalse(report["ok"])
        self.assertTrue(any("exceeds 2.1 ms" in v for v in report["violations"]))


if __name__ == "__main__":
    unittest.main()
