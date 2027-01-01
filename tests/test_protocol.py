"""Regression checks for the experiment matrix and metric definitions."""
import collections
import itertools
import pathlib
import sys
import unittest
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from bench import STACKS, matrix, read_json, resolve_topology
from metrics import summarize_k6, passes_slo, resource_summary

CONF = read_json(ROOT / "config/homelab.json")


class ProtocolTests(unittest.TestCase):
    def test_guest_vcpu_pinning_groups_reported_smt_siblings(self):
        config = read_json(ROOT / "config/gcp.json")
        with patch("bench.ssh") as ssh:
            ssh.return_value.stdout = "# CPU,Core,Socket\n0,0,0\n1,1,0\n2,0,0\n3,1,0\n"
            resolved, _ = resolve_topology(config)
        self.assertEqual(resolved["app_cpuset"], "0,2")
        self.assertEqual(resolved["db_cpuset"], "1,3")
        self.assertEqual(len(matrix("A-grid", resolved)), 720)

    def test_homelab_still_requires_distinct_physical_cores(self):
        with patch("bench.ssh") as ssh:
            ssh.return_value.stdout = "0,0,0\n1,1,0\n2,0,0\n3,1,0\n"
            with self.assertRaises(RuntimeError):
                resolve_topology(CONF)

    def test_experiment_sizes_and_unique_ids(self):
        expected = {"A-calibrate": 60, "A-tune": 96, "A-grid": 720, "B": 108, "C": 720, "D": 108, "Dcpu": 180}
        for stage, count in expected.items():
            runs = matrix(stage, CONF)
            self.assertEqual(len(runs), count)
            self.assertEqual(len({r["run_id"] for r in runs}), count)

    def test_permutations_balanced(self):
        groups = collections.defaultdict(list)
        for run in matrix("C", CONF):
            groups[run["cell"], run["rep"]].append(run["stack"])
            self.assertEqual(run["read_rps"] + run["write_rps"], run["rate"])
        permutations = collections.defaultdict(collections.Counter)
        for (cell, _), order in groups.items():
            permutations[cell][tuple(order)] += 1
        for counts in permutations.values():
            self.assertEqual(counts, collections.Counter({p: 2 for p in itertools.permutations(STACKS)}))

    def test_fixed_read_interference(self):
        self.assertEqual({r["read_rps"] for r in matrix("D", CONF)}, {500})
        self.assertEqual({r["write_rps"] for r in matrix("D", CONF)}, {0, 125, 500})

    def test_boundary_and_dropped_requests_counted(self):
        def val(n):
            return {"values": {"count": n}}
        summary = {
            "mode": "open", "duration": 10, "targetRates": {"read": 8, "write": 2, "ping": 0},
            "metrics": {
                "read_started": val(81), "read_completed": val(81), "read_successful": val(81),
                "read_timely_200": val(81), "write_started": val(15), "write_completed": val(15),
                "write_successful": val(15), "write_timely_200": val(15),
                "dropped_iterations": val(5), "dropped_iterations{scenario:write}": val(5),
            },
        }
        row = summarize_k6(summary)
        self.assertEqual(row["scheduled"], 101)
        self.assertEqual(row["successful"], 96)
        self.assertEqual(row["read_attainment_200"], 1)
        self.assertEqual(row["write_attainment_200"], .75)
        self.assertFalse(passes_slo(row, CONF))

    def test_resource_counter_bracketing(self):
        samples = [{"epoch_ms": t, "app": {"usage_usec": t * 1000, "memory_bytes": 1048576},
                    "db": {"usage_usec": t * 500, "memory_bytes": 2097152}} for t in (0, 1000, 2000, 3000)]
        result = resource_summary(samples, 1000, 2000, 0, 1000, 100)
        self.assertTrue(result["app_resource_complete"])
        self.assertEqual(result["app_cpu_ms_per_success"], 10)
        self.assertEqual(result["total_cpu_ms_per_success"], 15)


if __name__ == "__main__":
    unittest.main()
