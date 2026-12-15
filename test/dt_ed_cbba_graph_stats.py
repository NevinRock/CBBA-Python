"""Survivor-graph structure for the DT-ED-CBBA paper, computed from the formal trials.

Reads missions.jsonl and trials.csv in a fixed-horizon results directory (normally
results/dt_ed_cbba/formal). For every 24-robot mission it rebuilds the survivors'
communication graph the way test/run_dt_ed_cbba_experiment.py does: the minimum
connected range (longest edge of the Euclidean minimum spanning tree) plus 1e-9 m. It
checks that range against the radio_range column of trials.csv, then records the
graph's algebraic connectivity (lambda_2 of the Laplacian), diameter in hops and mean
degree, alongside the complete survivor graph. It also splits the missions by whether
DT-ED-CBBA ended valid at 60% loss. Values are stored unrounded; the paper rounds
them when it typesets them.

Usage: python test/dt_ed_cbba_graph_stats.py [RESULTS_DIR] [OUT_JSON]
Defaults: RESULTS_DIR = results/dt_ed_cbba/formal, OUT_JSON = RESULTS_DIR/graph_stats.json
"""

import csv
import hashlib
import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "test"))
from run_exp3_shared import adjacency, connect_threshold, graph_stats  # noqa: E402

SIZE = 24                # the paper's results discuss the 24-robot graphs
SPLIT_LOSS = 0.6         # loss rate at which missions are split by DT-ED-CBBA validity
MARGIN = 1e-9            # added to the connectivity threshold by the experiment runner


def describe(points, comm_range):
    """lambda_2, diameter and mean degree of the graph at comm_range (None = complete)."""
    n = len(points)
    graph = ([[i != j for j in range(n)] for i in range(n)] if comm_range is None
             else adjacency(points, comm_range))
    connected, diameter, lam2 = graph_stats(graph)
    if not connected:
        raise ValueError("survivor graph is disconnected")
    return dict(lambda2=lam2, diameter=diameter,
                mean_degree=sum(map(sum, graph)) / n)


def summary(graphs):
    lam = [g["lambda2"] for g in graphs]
    diam = [g["diameter"] for g in graphs]
    return dict(missions=len(graphs),
                lambda2=dict(median=statistics.median(lam), min=min(lam), max=max(lam)),
                diameter=dict(median=statistics.median(diam), min=min(diam), max=max(diam)),
                mean_degree=statistics.mean(g["mean_degree"] for g in graphs))


def compute(results_dir):
    results_dir = Path(results_dir)
    missions_path, trials_path = results_dir / "missions.jsonl", results_dir / "trials.csv"
    rows = [r for r in csv.DictReader(open(trials_path)) if r["topology"] == "threshold"]
    ranges = {(int(r["size"]), int(r["seed"])): float(r["radio_range"]) for r in rows}
    valid = {int(r["seed"]): int(r["valid"]) for r in rows
             if int(r["size"]) == SIZE and float(r["loss"]) == SPLIT_LOSS and r["method"] == "dt"}

    sparse, full = {}, {}
    for line in open(missions_path):
        mission = json.loads(line)
        if mission["size"] != SIZE:
            continue
        seed = mission["seed"]
        points = [(a["x"], a["y"]) for a in mission["robots"] if a["agent_id"] != mission["failed"]]
        radius = connect_threshold(points) + MARGIN
        if abs(radius - ranges[SIZE, seed]) > 1e-9:
            raise ValueError(f"seed {seed}: range {radius} differs from trials.csv {ranges[SIZE, seed]}")
        sparse[seed] = dict(seed=seed, radio_range=radius, **describe(points, radius))
        full[seed] = describe(points, None)
    if set(valid) != set(sparse):
        raise ValueError("trials.csv and missions.jsonl cover different seeds")

    complete = {(round(g["lambda2"], 9), g["diameter"], g["mean_degree"]) for g in full.values()}
    if len(complete) != 1:
        raise ValueError(f"complete survivor graphs differ: {complete}")
    lam2, diameter, degree = complete.pop()
    by_seed = [sparse[s] for s in sorted(sparse)]
    return dict(
        source=dict(results_dir=str(results_dir),
                    missions_sha256=hashlib.sha256(missions_path.read_bytes()).hexdigest(),
                    trials_sha256=hashlib.sha256(trials_path.read_bytes()).hexdigest()),
        size=SIZE,
        minimum_connected_range=summary(by_seed),
        complete=dict(lambda2=lam2, diameter=diameter, mean_degree=degree),
        dt_split=dict(loss=SPLIT_LOSS,
                      valid=summary([g for g in by_seed if valid[g["seed"]]]),
                      invalid=summary([g for g in by_seed if not valid[g["seed"]]])),
        missions=by_seed)


def main(argv):
    results_dir = Path(argv[1]) if len(argv) > 1 else ROOT / "results/dt_ed_cbba/formal"
    out = Path(argv[2]) if len(argv) > 2 else results_dir / "graph_stats.json"
    out.write_text(json.dumps(compute(results_dir), indent=1) + "\n")
    print(f"wrote {out}")


if __name__ == "__main__":
    main(sys.argv)
