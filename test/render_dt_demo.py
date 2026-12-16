#!/usr/bin/env python3
"""Render a clip of one formal DT-ED-CBBA mission recovering from a robot failure.

The script replays one paired mission of the formal experiment
(test/run_dt_ed_cbba_experiment.py) with per-round tracing switched on, and
draws one panel per method, side by side. Every method sees the same mission,
failed robot and erasure draws. Each frame shows:

  * the map: tasks (air-only, ground-only, shared), robots by type and the
    survivors' communication links;
  * the failure: the failed robot is crossed out and its tasks are released;
  * each round: robots that broadcast their state message, delivered and lost
    transmissions, digest exchanges (mismatches highlighted), and repair
    requests and responses (DT-ED-CBBA only);
  * a status line saying whether the survivors' allocation is currently
    consistent (all survivors hold the same winners and bids) and valid (also
    conflict-free and matching the robots' plans), as in the formal trials.

Tracing only reads solver state, so the replayed runs are the formal runs. The
script checks that each method's final round matches results/dt_ed_cbba/formal/trials.csv.

Example (the clip used in the video):
    .venv/bin/python test/render_dt_demo.py --size 24 --seed 7 --loss 0.3
Write one still frame instead of a video, for checking the layout:
    .venv/bin/python test/render_dt_demo.py --still 12
"""

import argparse
import csv
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import animation  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

import run_dt_ed_cbba_experiment as dt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "results/dt_ed_cbba/formal/trials.csv"

# The paper's method names.
NAMES = {"standard": "Standard CBBA", "ed": "Plain ED-CBBA",
         "refresh": "ED-CBBA with periodic rebroadcast", "dt": "DT-ED-CBBA"}
TOPOLOGY = {"threshold": "minimum connected range", "full": "complete graph"}

# Colour plus shape for everything, so nothing depends on colour alone.
ROBOT_STYLE = {"air": dict(marker="^", color="#1f77b4"), "ground": dict(marker="s", color="#e08214")}
TASK_MARKER = {"air_only": "^", "ground_only": "s", "shared": "D"}
AGREED, DISPUTED, UNCLAIMED, RELEASED = "#4daf4a", "#d7301f", "white", "#ffd92f"
DELIVERED, LOST, DIGEST, MISMATCH = "#2ca02c", "#d62728", "#9e9ac8", "#c51b8a"
REQUEST, RESPONSE, HALO = "#17becf", "#08306b", "#fff200"


def replay(size, seed, topology, loss, methods, rounds):
    """Run the paired mission with tracing on; returns the mission and per-method runs."""
    mission = dt.prepare(size, seed)
    runs = {}
    for method in methods:
        print(f"replaying {NAMES[method]} ...", flush=True)
        row, solver = dt.run_method(mission, topology, loss, method, rounds, trace=True)
        status = []
        for entry in solver.trace:
            try:
                consistent, valid, _, _ = dt.allocation_status(
                    mission, entry["winners"], entry["bids"], entry["paths"], entry["times"],
                    entry["scores"])
            except AssertionError:  # a plan that is not executable is not valid
                consistent, valid = False, False
            status.append((consistent, valid))
        runs[method] = dict(row=row, solver=solver, trace=solver.trace, status=status)
    return mission, runs


def check_against_formal(runs, size, seed, topology, loss, rounds):
    """The replayed rows, including the final status, must equal the formal trials."""
    if not FORMAL.exists():
        print(f"warning: {FORMAL} not found; final status not checked", file=sys.stderr)
        return
    with FORMAL.open(newline="") as file:
        formal = {(r["size"], r["seed"], r["topology"], r["loss"], r["method"], r["rounds"]): r
                  for r in csv.DictReader(file)}
    for method, run in runs.items():
        key = (str(size), str(seed), topology, str(loss), method, str(rounds))
        if key not in formal:
            print(f"note: {key} is not a formal trial; final status not checked", file=sys.stderr)
            continue
        want = formal[key]
        got = {k: "" if v is None else str(v) for k, v in run["row"].items()}
        if got != want:
            diff = {k: (got.get(k), want[k]) for k in want if got.get(k) != want[k]}
            raise SystemExit(f"{method}: replay differs from formal trials.csv: {diff}")
        shown = tuple(int(x) for x in run["status"][-1])
        if shown != (int(want["consistent"]), int(want["valid"])):
            raise SystemExit(f"{method}: final status {shown} differs from trials.csv")
        print(f"{NAMES[method]}: final round matches trials.csv "
              f"(consistent={want['consistent']}, valid={want['valid']})")


def timeline(runs, rounds, fps, round_seconds, fast_seconds, intro_seconds, outro_seconds):
    """Frame list: (phase, round) per video frame. Rounds up to a few after the last
    belief change of any shown method play slowly; the quiet rest plays fast."""
    busy = max(run["row"]["last_change"] for run in runs.values()) + 5
    frames = []

    def hold(item, seconds):
        frames.extend([item] * max(1, round(seconds * fps)))

    hold(("initial", 0), intro_seconds)
    hold(("failure", 0), intro_seconds)
    for r in range(1, rounds + 1):
        hold(("round", r), round_seconds if r <= busy else fast_seconds)
    hold(("final", rounds), outro_seconds)
    return frames, busy


class Renderer:
    def __init__(self, mission, runs, topology, loss, rounds, busy):
        self.m, self.runs, self.loss, self.rounds, self.busy = mission, runs, loss, rounds, busy
        self.topology = topology
        config = mission["config"]
        self.agent_types, self.task_types = config["AGENT_TYPES"], config["TASK_TYPES"]
        self.pos = {a.agent_id: (a.x, a.y) for a in mission["agents"]}
        self.task_pos = {t.task_id: (t.x, t.y) for t in mission["tasks"]}
        self.task_kind = {t.task_id: self.task_types[t.task_type] for t in mission["tasks"]}
        self.robot_kind = {a.agent_id: self.agent_types[a.agent_type] for a in mission["agents"]}
        self.live = mission["live"]
        self.sorted_tasks = sorted(mission["task_ids"])
        self.released = set(mission["initial_paths"].get(mission["failed"], []))
        self.side = float(config["EXPERIMENT"]["MAP_SIZE_M"])
        # Cumulative counters per method, per round (index r = after round r).
        self.totals = {method: self.cumulative(run["trace"]) for method, run in runs.items()}

        n = len(runs)
        self.fig = plt.figure(figsize=(19.2, 10.8), dpi=100)
        width = 0.43 if n > 1 else 0.6
        lefts = [0.045, 0.53] if n > 1 else [0.04]
        self.axes = [self.fig.add_axes([left, 0.245, width, 0.6]) for left in lefts[:n]]
        self.title = self.fig.text(0.5, 0.98, "", ha="center", va="top", fontsize=26,
                                   weight="bold")
        self.caption = self.fig.text(0.5, 0.93, "", ha="center", va="top", fontsize=19)
        self.status = [self.fig.text(ax.get_position().x0 + ax.get_position().width / 2, 0.228,
                                     "", ha="center", va="top", fontsize=17, linespacing=1.5)
                       for ax in self.axes]
        if n == 1:
            self.fig.legend(handles=self.legend_handles(), loc="center left",
                            bbox_to_anchor=(0.66, 0.54), fontsize=15, frameon=False)
        else:
            self.fig.legend(handles=self.legend_handles(), loc="lower center", ncol=6,
                            bbox_to_anchor=(0.5, 0.0), fontsize=14, frameon=False,
                            columnspacing=1.4)
        self.last_key = None

    @staticmethod
    def cumulative(trace):
        keys = ("sent", "lost", "digests", "mismatches", "requests", "repairs")
        total = dict.fromkeys(keys, 0)
        out = [dict(total)]
        for entry in trace:
            total["sent"] += len(entry["senders"])
            total["lost"] += sum(not ok for *_, ok in entry["state"])
            total["lost"] += sum(not ok for kind, *_, ok in entry["control"] if kind != "mismatch")
            total["digests"] += sum(1 for kind, *_ in entry["control"] if kind == "digest")
            total["mismatches"] += sum(1 for kind, *_ in entry["control"] if kind == "mismatch")
            total["requests"] += sum(1 for kind, *_ in entry["control"] if kind == "request")
            total["repairs"] += sum(ok for kind, *_, ok in entry["control"] if kind == "repair")
            out.append(dict(total))
        return out

    def legend_handles(self):
        def mark(marker, face, label, edge="black", size=13):
            return Line2D([], [], ls="none", marker=marker, markerfacecolor=face,
                          markeredgecolor=edge, markersize=size, label=label)

        def line(color, label, ls="-", lw=3, marker=None):
            return Line2D([], [], color=color, ls=ls, lw=lw, marker=marker, markersize=12,
                          label=label)
        return [
            mark("^", ROBOT_STYLE["air"]["color"], "air robot", size=16),
            mark("s", ROBOT_STYLE["ground"]["color"], "ground robot", size=15),
            mark("X", "black", "failed robot", edge="white", size=18),
            mark("o", HALO, "sent state message", edge=HALO, size=18),
            mark("^", "white", "air-only task", size=11),
            mark("s", "white", "ground-only task", size=10),
            mark("D", "white", "shared task", size=10),
            mark("D", AGREED, "task: survivors agree", size=10),
            mark("D", DISPUTED, "task: survivors disagree", edge=DISPUTED, size=13),
            mark("D", RELEASED, "task released by failure", size=12),
            line("#bbbbbb", "radio link", lw=1.5),
            line(DELIVERED, "state message delivered"),
            line(LOST, "transmission lost", ls="--", marker="x"),
            line(DIGEST, "digest, matched", ls=":", lw=2.5),
            line(MISMATCH, "digest mismatch", ls="-.", lw=3.5, marker="*"),
            line(REQUEST, "repair request", lw=3, marker=">"),
            line(RESPONSE, "repair response", lw=4.5, marker=">"),
        ]

    # Drawing helpers -------------------------------------------------------------------

    def link(self, ax, a, b, **style):
        (x0, y0), (x1, y1) = self.pos[a], self.pos[b]
        ax.plot([x0, x1], [y0, y1], solid_capstyle="round", **style)

    def mark_along(self, ax, a, b, frac, **style):
        (x0, y0), (x1, y1) = self.pos[a], self.pos[b]
        ax.plot([x0 + frac * (x1 - x0)], [y0 + frac * (y1 - y0)], ls="none", **style)

    def arrow(self, ax, a, b, color, lw, zorder):
        ax.annotate("", xy=self.pos[b], xytext=self.pos[a], zorder=zorder,
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, mutation_scale=28,
                                    shrinkA=11, shrinkB=11))

    def draw_base(self, ax, method):
        ax.set_xlim(-4, self.side + 4)
        ax.set_ylim(-4, self.side + 4)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        ax.set_title(NAMES[method], fontsize=24, weight="bold", pad=10)
        graph = self.runs[method]["solver"].graph
        for i, a in enumerate(self.live):
            for j in range(i + 1, len(self.live)):
                if graph[i][j]:
                    self.link(ax, a, self.live[j], color="#bbbbbb", lw=1.5, zorder=1)

    def draw_tasks(self, ax, fill, owner_lines):
        for robot, task in owner_lines:
            (x0, y0), (x1, y1) = self.pos[robot], self.task_pos[task]
            ax.plot([x0, x1], [y0, y1], color="#777777", lw=0.8, alpha=0.6, zorder=2)
        for task, (x, y) in self.task_pos.items():
            face = fill.get(task, UNCLAIMED)
            disputed = face == DISPUTED
            ax.plot([x], [y], ls="none", marker=TASK_MARKER[self.task_kind[task]],
                    markersize=14 if disputed or face == RELEASED else 10,
                    markerfacecolor=face, markeredgecolor=DISPUTED if disputed else "black",
                    markeredgewidth=2.5 if disputed else 1, zorder=3)

    def draw_robots(self, ax, senders=(), failed_visible=True):
        for robot in senders:
            ax.plot(*self.pos[robot], ls="none", marker="o", markersize=30,
                    markerfacecolor=HALO, markeredgecolor=HALO, alpha=0.9, zorder=4)
        for robot, (x, y) in self.pos.items():
            style = ROBOT_STYLE[self.robot_kind[robot]]
            failed = robot == self.m["failed"]
            if failed and not failed_visible:
                continue
            ax.plot([x], [y], ls="none", marker=style["marker"], markersize=18,
                    markerfacecolor="#aaaaaa" if failed else style["color"],
                    markeredgecolor="black", markeredgewidth=1.5, zorder=8)
            if failed and failed_visible == "crossed":
                ax.plot([x], [y], ls="none", marker="X", markersize=30, markerfacecolor="black",
                        markeredgecolor="white", markeredgewidth=2, zorder=9)
                ax.annotate(f"robot {robot} failed", (x, y), xytext=(0, 26),
                            textcoords="offset points", ha="center", fontsize=16,
                            weight="bold", zorder=10,
                            bbox=dict(boxstyle="round", fc="white", ec="black"))

    def draw_messages(self, ax, entry):
        for k, i, ok in entry["state"]:
            a, b = self.live[k], self.live[i]
            if ok:
                self.link(ax, a, b, color=DELIVERED, lw=3, zorder=5)
        for kind, k, i, ok in entry["control"]:
            a, b = self.live[k], self.live[i]
            if kind == "digest" and ok:
                self.link(ax, a, b, color=DIGEST, lw=2.5, ls=":", zorder=5)
        # Lost digests are drawn lighter than lost state messages and repairs, which
        # carry the beliefs; otherwise digest rounds drown the map in red.
        lost = [(k, i, 2.5, 12) for k, i, ok in entry["state"] if not ok] + \
               [(k, i, 1.2, 8) for kind, k, i, ok in entry["control"]
                if kind == "digest" and not ok] + \
               [(k, i, 2.5, 12) for kind, k, i, ok in entry["control"]
                if kind in ("request", "repair") and not ok]
        for k, i, lw, size in lost:
            a, b = self.live[k], self.live[i]
            self.link(ax, a, b, color=LOST, lw=lw, ls="--", zorder=6)
            # The cross sits nearer the intended receiver, so direction is visible.
            self.mark_along(ax, a, b, 0.65, marker="x", color=LOST, markersize=size,
                            markeredgewidth=lw + 0.5, zorder=7)
        for kind, k, i, ok in entry["control"]:
            a, b = self.live[k], self.live[i]
            if kind == "mismatch":
                self.link(ax, a, b, color=MISMATCH, lw=4, ls="-.", zorder=6)
                self.mark_along(ax, a, b, 0.5, marker="*", markersize=24, color=MISMATCH,
                                markeredgecolor="black", zorder=7)
            elif kind == "request" and ok:
                self.arrow(ax, a, b, REQUEST, 3, zorder=7)
            elif kind == "repair" and ok:
                self.arrow(ax, a, b, RESPONSE, 4.5, zorder=7)

    def belief_fill(self, entry):
        """Task fill: agreed (all survivors name the same winner), disputed or unclaimed;
        plus thin lines from each agreed winner to its task."""
        fill, lines = {}, []
        winners = entry["winners"]
        for j, task in enumerate(self.sorted_tasks):
            column = {row[j] for row in winners}
            if len(column) > 1:
                fill[task] = DISPUTED
            elif column != {-1}:
                fill[task] = AGREED
                lines.append((self.live[next(iter(column))], task))
        return fill, lines

    # Frames ----------------------------------------------------------------------------

    def draw(self, item):
        if item == self.last_key:
            return  # identical frame; the canvas already shows it
        self.last_key = item
        phase, r = item
        size, seed = self.m["size"], self.m["seed"]
        condition = (f"{size} robots, {TOPOLOGY[self.topology]}, "
                     f"{self.loss:.0%} packet loss, seed {seed}")
        n_released = len(self.released)
        if phase == "initial":
            self.title.set_text("Before the failure: initial allocation")
            self.caption.set_text(condition)
        elif phase == "failure":
            self.title.set_text(f"Robot {self.m['failed']} fails: its {n_released} tasks "
                                f"are released")
            self.caption.set_text("Survivors re-auction all tasks, with the same mission, "
                                  "failure and lost packets for every method")
        else:
            fast = r > self.busy and phase == "round"
            self.title.set_text(f"Round {r} / {self.rounds}" + ("   (fast-forward)" if fast else "")
                                + ("   final" if phase == "final" else ""))
            self.caption.set_text(condition)
        initial_lines = [(robot, task) for robot, path in self.m["initial_paths"].items()
                         for task in path]
        for ax, text, (method, run) in zip(self.axes, self.status, self.runs.items()):
            ax.clear()
            self.draw_base(ax, method)
            if phase == "initial":
                self.draw_tasks(ax, {t: AGREED for _, t in initial_lines}, initial_lines)
                self.draw_robots(ax)
                text.set_text("All robots agree on the initial allocation")
                text.set_bbox(dict(boxstyle="round", fc="#eeeeee", ec="none"))
                continue
            if phase == "failure":
                fill = {t: (RELEASED if t in self.released else AGREED) for _, t in initial_lines}
                kept = [(robot, t) for robot, t in initial_lines if t not in self.released]
                self.draw_tasks(ax, fill, kept)
                self.draw_robots(ax, failed_visible="crossed")
                text.set_text(f"{n_released} tasks need a new owner")
                text.set_bbox(dict(boxstyle="round", fc="#eeeeee", ec="none"))
                continue
            entry = run["trace"][r - 1]
            fill, lines = self.belief_fill(entry)
            self.draw_tasks(ax, fill, lines)
            if phase == "round":
                self.draw_messages(ax, entry)
            self.draw_robots(ax, [self.live[k] for k in entry["senders"]] if phase == "round"
                             else (), failed_visible="crossed")
            consistent, valid = run["status"][r - 1]
            disputed = sum(1 for f in fill.values() if f == DISPUTED)
            if consistent and valid:
                verdict, colour = "✔ allocation VALID and CONSISTENT", "#c7e9c0"
            elif consistent:
                verdict, colour = "✖ allocation consistent but NOT VALID", "#fdd0a2"
            else:
                verdict, colour = (f"✖ INCONSISTENT: survivors disagree on {disputed} "
                                   f"task{'s' * (disputed != 1)}"), "#fcbba1"
            t = self.totals[method][r]
            counts = f"state messages sent {t['sent']}, transmissions lost {t['lost']}"
            if method == "dt":
                counts += (f"\ndigests {t['digests']}, mismatches {t['mismatches']}, "
                           f"repair requests {t['requests']}, repairs delivered {t['repairs']}")
            text.set_text(f"{verdict}\n{counts}")
            text.set_bbox(dict(boxstyle="round", fc=colour, ec="none"))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--size", type=int, default=24, help="team size (default 24)")
    parser.add_argument("--seed", type=int, default=7, help="formal mission seed (default 7)")
    parser.add_argument("--topology", choices=["threshold", "full"], default="threshold",
                        help="threshold = minimum connected range (default)")
    parser.add_argument("--loss", type=float, default=0.3, help="packet loss rate (default 0.3)")
    parser.add_argument("--method", nargs="+", choices=list(NAMES), default=["ed", "dt"],
                        help="one method for a single clip, or two side by side (default: ed dt)")
    parser.add_argument("--rounds", type=int, default=100, help="round budget (formal: 100)")
    parser.add_argument("--fps", type=int, default=10)
    parser.add_argument("--round-seconds", type=float, default=0.8,
                        help="screen time per round while beliefs are still changing")
    parser.add_argument("--fast-seconds", type=float, default=0.1,
                        help="screen time per round once every shown method is quiet")
    parser.add_argument("--intro-seconds", type=float, default=3.5,
                        help="hold for the initial allocation and for the failure")
    parser.add_argument("--outro-seconds", type=float, default=4.0, help="hold on the final round")
    parser.add_argument("--out", type=Path, default=None,
                        help="output MP4 (default dist/demo_<methods>_n<size>_seed<seed>_loss<pct>.mp4)")
    parser.add_argument("--still", type=int, default=None, metavar="ROUND",
                        help="write a PNG of this round (0 = failure frame) instead of a video")
    args = parser.parse_args(argv)
    if len(args.method) > 2:
        parser.error("--method takes one or two methods")

    tag = (f"{'_vs_'.join(args.method)}_n{args.size}_seed{args.seed}_{args.topology}"
           f"_loss{round(args.loss * 100)}")
    out = args.out or ROOT / "dist" / f"demo_{tag}.{'png' if args.still is not None else 'mp4'}"
    if args.still is None and not animation.writers.is_available("ffmpeg"):
        raise SystemExit("ffmpeg was not found on PATH. Install it (e.g. `sudo apt install "
                         "ffmpeg`, `brew install ffmpeg` or `conda install ffmpeg`) and retry.")

    mission, runs = replay(args.size, args.seed, args.topology, args.loss, args.method, args.rounds)
    check_against_formal(runs, args.size, args.seed, args.topology, args.loss, args.rounds)
    frames, busy = timeline(runs, args.rounds, args.fps, args.round_seconds, args.fast_seconds,
                            args.intro_seconds, args.outro_seconds)
    renderer = Renderer(mission, runs, args.topology, args.loss, args.rounds, busy)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.still is not None:
        renderer.draw(("failure", 0) if args.still == 0 else ("round", args.still))
        renderer.fig.savefig(out)
        print(f"wrote {out}")
        return 0

    print(f"rendering {len(frames)} frames ({len(frames) / args.fps:.1f} s at {args.fps} fps)",
          flush=True)
    anim = animation.FuncAnimation(renderer.fig, renderer.draw, frames=frames,
                                   cache_frame_data=False, blit=False)
    writer = animation.FFMpegWriter(fps=args.fps, codec="libx264", bitrate=8000,
                                    extra_args=["-pix_fmt", "yuv420p"])
    anim.save(out, writer=writer, dpi=100)
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(frames) / args.fps:.1f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
