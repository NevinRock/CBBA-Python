"""The graph stats script reproduces the survivor-graph values the DT-ED-CBBA paper quotes."""

import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "dt_ed_cbba_graph_stats", ROOT / "test" / "dt_ed_cbba_graph_stats.py")
graphs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(graphs)


class GraphStatsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = graphs.compute(ROOT / "results/dt_ed_cbba/formal")

    def test_minimum_connected_range_graphs(self):
        # Rounded as report_2/scripts/make_tables.py prints them.
        s = self.data["minimum_connected_range"]
        self.assertEqual(s["missions"], 50)
        self.assertEqual([f"{s['lambda2'][k]:.2f}" for k in ("median", "min", "max")],
                         ["0.17", "0.04", "0.77"])
        self.assertEqual([s["diameter"][k] for k in ("median", "min", "max")], [7, 5, 14])
        self.assertEqual(f"{s['mean_degree']:.1f}", "5.1")

    def test_complete_graph(self):
        # K_23: lambda_2 = n, diameter 1, degree n - 1.
        c = self.data["complete"]
        self.assertAlmostEqual(c["lambda2"], 23)
        self.assertEqual((c["diameter"], c["mean_degree"]), (1, 22))

    def test_split_by_dt_validity_at_sixty_percent(self):
        split = self.data["dt_split"]
        self.assertEqual((split["valid"]["missions"], split["invalid"]["missions"]), (17, 33))
        self.assertEqual(f"{split['valid']['lambda2']['median']:.2f}", "0.33")
        self.assertEqual(f"{split['invalid']['lambda2']['median']:.2f}", "0.14")
        self.assertEqual((split["valid"]["diameter"]["median"],
                          split["invalid"]["diameter"]["median"]), (5, 7))


if __name__ == "__main__":
    unittest.main()
