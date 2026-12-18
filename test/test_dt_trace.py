"""Opt-in round tracing for the demo clip leaves the formal DT-ED-CBBA results unchanged."""

import csv
import unittest
from pathlib import Path

import run_dt_ed_cbba_experiment as dt

FORMAL = Path(__file__).resolve().parents[1] / "results/dt_ed_cbba/formal/trials.csv"


def as_csv(row):
    """A runner row as csv.DictWriter writes it."""
    return {k: "" if v is None else str(v) for k, v in row.items()}


class FormalReproductionTest(unittest.TestCase):
    def test_tracing_off_reproduces_formal_rows(self):
        size, seed = 6, 3
        with FORMAL.open(newline="") as file:
            want = {(r["topology"], r["loss"], r["method"]): r for r in csv.DictReader(file)
                    if r["size"] == str(size) and r["seed"] == str(seed)}
        _, rows = dt.run((size, seed, ["threshold", "full"], [0, 0.3, 0.6], 100))
        self.assertEqual(len(rows), 24)
        for row in rows:
            with self.subTest(topology=row["topology"], loss=row["loss"], method=row["method"]):
                self.assertEqual(as_csv(row), want[row["topology"], str(row["loss"]), row["method"]])


class TraceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mission = dt.prepare(6, 3)

    def test_tracing_on_gives_the_same_row(self):
        for method in dt.METHODS:
            with self.subTest(method=method):
                plain, untraced = dt.run_method(self.mission, "threshold", 0.3, method, 100)
                traced_row, traced = dt.run_method(self.mission, "threshold", 0.3, method, 100,
                                                   trace=True)
                self.assertEqual(traced_row, plain)
                self.assertIsNone(untraced.trace)
                self.assertEqual(len(traced.trace), 100)

    def test_trace_records_events_and_final_status(self):
        row, solver = dt.run_method(self.mission, "threshold", 0.3, "dt", 100, trace=True)
        last = solver.trace[-1]
        consistent, valid, _, _ = dt.allocation_status(
            self.mission, last["winners"], last["bids"], last["paths"], last["times"],
            last["scores"])
        self.assertEqual((int(consistent), int(valid)), (row["consistent"], row["valid"]))
        state = [link for entry in solver.trace for link in entry["state"]]
        self.assertEqual(len(state), row["state_attempts"])
        self.assertEqual(sum(ok for *_, ok in state), row["state_delivered"])
        control = [event for entry in solver.trace for event in entry["control"]]
        for kind in ("digest", "request", "repair"):
            events = [ok for k, *_, ok in control if k == kind]
            self.assertEqual(len(events), row[kind + "_attempts"])
            self.assertEqual(sum(events), row[kind + "_delivered"])


if __name__ == "__main__":
    unittest.main()
