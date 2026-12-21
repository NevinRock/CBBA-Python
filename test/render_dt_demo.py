#!/usr/bin/env python3
"""Render the demo clip: one formal mission where a lost message leaves plain
ED-CBBA stuck and DT-ED-CBBA repairs it.

The clip tells one story in four chapters, each under a fixed title:

  1. the team, then a robot fails and its tasks are released;
  2. plain ED-CBBA re-auctions until no robot has anything new to send; zoom on one
     disputed task, where one robot holds a stale winner because its neighbour's messages
     with the news were lost and nothing resends them;
  3. the same run under DT-ED-CBBA: digests differ twice, the robot sends a repair
     request, and the neighbour's repair response fixes its belief;
  4. both methods side by side on the whole map, replayed from round 1 and fast-forwarded
     to the last round: plain ED-CBBA still disputed, DT-ED-CBBA agreed.

The captions are a model narration script, and each line is held for as long as it takes
to say at --wps spoken words per second, with silent pauses at chapter breaks and
changes of view. The .srt file is the script with its timings.

Everything shown comes from replaying the formal run with per-round tracing on
(test/run_dt_ed_cbba_experiment.py). The script picks the story from the trace
(a disputed task with a single stale robot that DT-ED-CBBA repairs, the
neighbour that repairs it, and the lost messages), and stops if a replayed run
differs from results/dt_ed_cbba/formal/trials.csv.

The clip used in the video:
    python test/render_dt_demo.py --size 24 --seed 7 --loss 0.3
Without the caption bar, to narrate over (captions go to the .srt either way):
    python test/render_dt_demo.py --no-captions
Write the frame at a given time (seconds) as a PNG instead, to check a scene:
    python test/render_dt_demo.py --still 30
"""

import argparse
import csv
import math
import sys
import textwrap
from collections import Counter
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import animation  # noqa: E402
from matplotlib.lines import Line2D  # noqa: E402

import run_dt_ed_cbba_experiment as dt  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FORMAL = ROOT / "results/dt_ed_cbba/formal/trials.csv"
TOPOLOGY = {"threshold": "minimum connected range", "full": "complete graph"}
FULL_VIEW = (-4, 104, -4, 104)

ROBOT, FAILED, TASK, RELEASED = "#1f77b4", "#888888", "#b0b0b0", "#ffd92f"
DELIVERED, LOST, MISMATCH, REQUEST, RESPONSE = "#2ca02c", "#d62728", "#c51b8a", "#17becf", "#08306b"
GOOD, BAD = "#c7e9c0", "#fcbba1"


# Replay and story ------------------------------------------------------------------------

def replay(size, seed, topology, loss, rounds):
    """The paired mission and the traced plain ED-CBBA and DT-ED-CBBA runs."""
    mission = dt.prepare(size, seed)
    runs = {}
    for method in ("ed", "dt"):
        print(f"replaying {method} ...", flush=True)
        row, solver = dt.run_method(mission, topology, loss, method, rounds, trace=True)
        runs[method] = dict(row=row, solver=solver, trace=solver.trace)
    return mission, runs


def check_against_formal(runs, size, seed, topology, loss, rounds):
    """Each replayed row, including final consistency and validity, must equal the formal one."""
    if not FORMAL.exists():
        print(f"warning: {FORMAL} not found; replay not checked", file=sys.stderr)
        return
    with FORMAL.open(newline="") as file:
        formal = {(r["size"], r["seed"], r["topology"], r["loss"], r["method"], r["rounds"]): r
                  for r in csv.DictReader(file)}
    for method, run in runs.items():
        key = (str(size), str(seed), topology, str(loss), method, str(rounds))
        if key not in formal:
            print(f"note: {key} is not a formal trial; replay not checked", file=sys.stderr)
            continue
        got = {k: "" if v is None else str(v) for k, v in run["row"].items()}
        if got != formal[key]:
            diff = {k: (got.get(k), v) for k, v in formal[key].items() if got.get(k) != v}
            raise SystemExit(f"{method}: replay differs from formal trials.csv: {diff}")
    print("replay matches trials.csv")


def disputed(mission, entry):
    """{task ID: Counter of believed winners (robot IDs, -1 = none)} for disputed tasks."""
    live, out = mission["live"], {}
    for j, task in enumerate(sorted(mission["task_ids"])):
        beliefs = Counter(live[row[j]] if row[j] >= 0 else -1 for row in entry["winners"])
        if len(beliefs) > 1:
            out[task] = beliefs
    return out


def find_story(mission, runs):
    """Pick the disputed task and the robots, rounds and messages that the clip shows."""
    live = mission["live"]
    local = {robot: i for i, robot in enumerate(live)}
    column = {t: j for j, t in enumerate(sorted(mission["task_ids"]))}
    ed, dtr = runs["ed"]["trace"], runs["dt"]["trace"]
    final = disputed(mission, ed[-1])
    if not final:
        raise SystemExit("plain ED-CBBA ends consistent for this run; pick another seed")
    if disputed(mission, dtr[-1]):
        raise SystemExit("DT-ED-CBBA ends with disputed tasks for this run; pick another seed")

    def belief(entry, robot, task):
        w = entry["winners"][local[robot]][column[task]]
        return live[w] if w >= 0 else -1

    def link(entry, kind, a, b):
        return any(k == kind and ok and live[i] == a and live[j] == b
                   for k, i, j, ok in entry["control"])

    for task, beliefs in sorted(final.items()):
        truth = beliefs.most_common(1)[0][0]
        stale = [robot for robot in live if belief(ed[-1], robot, task) != truth]
        if len(stale) != 1:
            continue
        robot = stale[0]
        # First DT round from which the robot holds the truth for good.
        fixed = next((e["round"] for e in dtr if all(
            belief(x, robot, task) == truth for x in dtr[e["round"] - 1:])), None)
        if fixed is None:
            continue
        repairers = [live[i] for k, i, j, ok in dtr[fixed - 1]["control"]
                     if k == "repair" and ok and live[j] == robot]
        if not repairers:
            continue
        neighbour = repairers[0]
        # Plain ED-CBBA: the neighbour's state messages to the robot that carried the
        # truth (a message holds the sender's beliefs at the end of the previous round)
        # and were lost after the last one that got through.
        sent = [(e["round"], ok) for e in ed for k, i, ok in e["state"]
                if live[k] == neighbour and live[i] == robot]
        last_ok = max((r for r, ok in sent if ok), default=0)
        lost = [r for r, ok in sent if r > max(last_ok, 1) and not ok
                and belief(ed[r - 2], neighbour, task) == truth]
        mismatches = [e["round"] for e in dtr[:fixed]
                      if link(e, "mismatch", neighbour, robot) or link(e, "mismatch", robot, neighbour)]
        requests = [e["round"] for e in dtr[:fixed] if link(e, "request", robot, neighbour)]
        if not lost or len(mismatches) < 2 or not requests:
            continue
        last_change = runs["ed"]["row"]["last_change"]
        quiet = next(e["round"] for e in ed if e["round"] > last_change and not e["senders"])
        return dict(task=task, truth=truth, stale=robot, wrong=belief(ed[-1], robot, task),
                    neighbour=neighbour, lost=lost, mismatches=mismatches[-2:],
                    request=requests[-1], fixed=fixed, quiet=quiet,
                    degree=sum(runs["ed"]["solver"].graph[local[robot]]),
                    dt_settled=runs["dt"]["row"]["last_change"], ed_disputed=len(final))
    raise SystemExit("no disputed task with a single stale robot that DT-ED-CBBA repairs; "
                     "pick another seed")


def focus_view(m, s):
    """Square axis limits around the stale robot, its neighbour, both winners and the task."""
    pos = {a.agent_id: (a.x, a.y) for a in m["agents"]}
    task = next(t for t in m["tasks"] if t.task_id == s["task"])
    points = [pos[s["stale"]], pos[s["neighbour"]], pos[s["truth"]], pos[s["wrong"]],
              (task.x, task.y)]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    half = max(max(xs) - min(xs), max(ys) - min(ys)) / 2 + 14
    return (cx - half, cx + half, cy - half, cy + half)


# Scenes ---------------------------------------------------------------------------------

def spoken_words(text):
    """Words as spoken: '22' is 'twenty-two' (two), '30%' is 'thirty percent' (two)."""
    n = 0
    for word in text.split():
        digits = "".join(c for c in word if c.isdigit())
        if digits:
            v = int(digits)
            n += 1 if v <= 20 or (v < 100 and v % 10 == 0) else 2
            n += "%" in word
        else:
            n += 1
    return n


def scenes(m, s, rounds, fps, pace=1.0, wps=2.3):
    """The frame list. Each frame is a dict describing what to draw; a frame equal to the
    previous one reuses its image.

    The clip is four chapters, each with a fixed title, timed to a model narration. Each
    line of the script is held on screen for as long as it takes to say at `wps` spoken
    words per second, and the visuals for that line share its time. Lines within a chapter
    run on without a break; the chapter breaks and changes of view get a silent pause.
    All times are multiplied by `pace`."""
    frames = []
    failed, stale, nb = m["failed"], s["stale"], s["neighbour"]
    zoom = focus_view(m, s)
    who = f"robot {stale}'s only neighbour" if s["degree"] == 1 else f"its neighbour robot {nb}"

    def n_frames(seconds):
        return max(1, round(seconds * pace * fps))

    def hold(n, **frame):
        frame.setdefault("view", FULL_VIEW)
        for k in range(n):
            f = dict(frame)
            if "flash" in f:  # released tasks pulse twice a second
                f["flash"] = (2 * k // fps) % 2 == 0
            frames.append(f)

    def say(caption, *shots, least=0.0):
        """Show `shots` (weight, frame) one after another, sharing the time it takes to say
        `caption` (or `least` seconds, if longer), in proportion to their weights."""
        n = n_frames(max(spoken_words(caption) / wps, least))
        total, used = sum(w for w, _ in shots), 0
        for i, (w, frame) in enumerate(shots):
            k = n - used if i == len(shots) - 1 else round(n * w / total)
            hold(max(1, k), caption=caption, **frame)
            used += k

    def pause(seconds, **frame):
        hold(n_frames(seconds), caption="", **frame)

    # 1. The team and the failure.
    ch1 = "A robot fails"
    pause(1.0, scene="map", title=ch1)
    say("We'll watch the baseline handle a robot failure, "
        "then replay the same run with our method.",
        (1, dict(scene="map", title=ch1)))
    failure = dict(scene="failure", flash=True, title=ch1)
    say(f"Robot {failed} fails and its {len(m['initial_paths'][failed])} tasks are "
        f"re-auctioned, while the radio drops 30% of messages.", (1, failure))
    pause(1.0, **failure)

    # 2. Plain ED-CBBA re-auctions until it goes quiet; one robot is left stale.
    ch2 = "The baseline: plain ED-CBBA"
    quiet = s["quiet"]
    say(f"Robots only send when their beliefs change, so by round {quiet} the traffic stops.",
        *[(1, dict(scene="round", method="ed", round=r, title=ch2, counter=f"round {r}",
                   legend=("delivered", "lost"))) for r in range(1, quiet)],
        (2.5, dict(scene="round", method="ed", round=quiet, title=ch2,
                   counter=f"round {quiet}", legend=("delivered", "lost"))),
        least=0.55 * (quiet - 1) + 1.5)
    steps = n_frames(1.2)  # the zoom is a change of view: let it land before speaking
    for k in range(1, steps + 1):
        a = 0.5 - 0.5 * math.cos(math.pi * k / steps)  # ease in and out
        frames.append(dict(scene="focus", method="ed", stage="wrong", round=quiet, title=ch2,
                           counter=f"round {quiet}", caption="",
                           view=tuple(f + a * (z - f) for f, z in zip(FULL_VIEW, zoom))))
    pause(0.5, scene="focus", method="ed", view=zoom, stage="wrong", round=quiet, title=ch2,
          counter=f"round {quiet}")
    say(f"But robot {stale} still thinks robot {s['wrong']} wins task {s['task']}, "
        f"while everyone else says robot {s['truth']} is the winner.",
        (1, dict(scene="focus", method="ed", view=zoom, stage="wrong", round=quiet,
                 title=ch2, counter=f"round {quiet}")))
    rounds_lost = " and ".join(str(r) for r in s["lost"])
    say(f"Back in round{'s' * (len(s['lost']) > 1)} {rounds_lost}, {who} sent the news that "
        f"{s['truth']} wins, but {'both messages were' if len(s['lost']) == 2 else 'it was'} lost,",
        *[(1, dict(scene="focus", method="ed", view=zoom, stage="lost", round=r, title=ch2,
                   counter=f"round {r}", legend=("lost",))) for r in s["lost"]])
    stuck = dict(scene="focus", method="ed", view=zoom, stage="stuck", round=rounds,
                 title=ch2, counter=f"round {rounds}")
    say(f"and since nothing is ever resent, robot {stale} stays wrong to the end.", (1, stuck))
    pause(1.0, **stuck)

    # 3. The same run under DT-ED-CBBA.
    ch3 = "Our method: DT-ED-CBBA"
    m1, m2 = s["mismatches"]
    say("Now the same run with our method, where neighbours also swap a short digest "
        "of their beliefs.",
        (1, dict(scene="focus", method="dt", view=zoom, stage="intro", round=m1, title=ch3,
                 counter=f"round {m1}")))
    say(f"Their digests differ twice, so robot {stale} asks robot {nb} directly,",
        *[(1, dict(scene="focus", method="dt", view=zoom, stage="mismatch", round=r,
                   title=ch3, counter=f"round {r}", legend=("mismatch",))) for r in (m1, m2)],
        (1.2, dict(scene="focus", method="dt", view=zoom, stage="request", round=s["request"],
                   title=ch3, counter=f"round {s['request']}", legend=("request",))))
    fixed = dict(scene="focus", method="dt", view=zoom, stage="fixed", round=s["fixed"],
                 title=ch3, counter=f"round {s['fixed']}", legend=("response",))
    say(f"and one reply from robot {nb} brings it into agreement.", (1, fixed), least=3.0)
    pause(1.0, **fixed)

    # 4. Both methods side by side on the whole map, replayed from round 1: slowly while
    # beliefs still change, then fast-forward through the quiet rounds to the last one.
    ch4 = "Side by side: the whole run"
    busy = max(s["quiet"], s["dt_settled"] + 1)
    race = lambda r: dict(scene="race", round=r, title=ch4, counter=f"round {r}",  # noqa: E731
                          legend=("delivered", "lost", "disputed"))
    pause(1.0, **race(1))  # a new layout: let it land
    intro = "Here's a side by side of both methods running."
    slow = [r for r in range(1, busy + 1) for _ in range(n_frames(0.3))]
    for k, r in enumerate(slow):
        hold(1, caption=intro if k < n_frames(spoken_words(intro) / wps) else "", **race(r))
    fast = n_frames(2.0)
    for k in range(1, fast + 1):
        hold(1, caption="", **race(busy + round(k * (rounds - busy) / fast)))
    say(f"By the last round the baseline still has {s['ed_disputed']} disputed "
        f"task{'s' * (s['ed_disputed'] != 1)}, and ours has none.", (1, race(rounds)))
    pause(2.0, **race(rounds))
    return frames


# Drawing --------------------------------------------------------------------------------

LEGEND = {
    "delivered": Line2D([], [], color=DELIVERED, lw=3, label="state message delivered"),
    "lost": Line2D([], [], color=LOST, lw=3, ls="--", marker="x", markersize=14,
                   markeredgewidth=3, label="message lost"),
    "disputed": Line2D([], [], color=LOST, ls="none", marker="D", markersize=16,
                       markeredgecolor="black", label="disputed task"),
    "mismatch": Line2D([], [], color=MISMATCH, lw=4, ls="-.", marker="*", markersize=20,
                       label="digests differ"),
    "request": Line2D([], [], color=REQUEST, lw=4, marker=">", markersize=14,
                      label="repair request"),
    "response": Line2D([], [], color=RESPONSE, lw=5, marker=">", markersize=14,
                       label="repair response (its state message)"),
}


class Renderer:
    def __init__(self, mission, runs, story, topology, loss, captions=True):
        self.m, self.runs, self.s = mission, runs, story
        self.captions = captions
        self.pos = {a.agent_id: (a.x, a.y) for a in mission["agents"]}
        self.task_pos = {t.task_id: (t.x, t.y) for t in mission["tasks"]}
        self.live = mission["live"]
        self.graph = runs["ed"]["solver"].graph
        self.released = set(mission["initial_paths"].get(mission["failed"], []))
        self.disputes = {k: [disputed(mission, e) for e in runs[k]["trace"]] for k in runs}
        self.fig = plt.figure(figsize=(19.2, 10.8), dpi=100)
        self.main = self.fig.add_axes([0.25, 0.14, 0.5, 0.72])
        self.pair = [self.fig.add_axes([0.07, 0.12, 0.38, 0.6]),
                     self.fig.add_axes([0.55, 0.12, 0.38, 0.6])]
        self.title = self.fig.text(0.5, 0.975, "", ha="center", va="top", fontsize=34,
                                   weight="bold")
        self.caption = self.fig.text(0.5, 0.068, "", ha="center", va="center", fontsize=25,
                                     bbox=dict(boxstyle="round,pad=0.5", fc="#f2f2f2", ec="none"))
        self.fig.text(0.99, 0.008, f"Formal run: {mission['size']} robots, {TOPOLOGY[topology]}, "
                      f"{loss:.0%} loss, seed {mission['seed']}", ha="right", va="bottom",
                      fontsize=14, color="#666666")
        self.counter = self.fig.text(0.97, 0.975, "", ha="right", va="top", fontsize=28,
                                     color="#444444")
        self.legend = None
        self.last = None

    # Primitives ------------------------------------------------------------------------

    def line(self, ax, a, b, **style):
        ax.plot([a[0], b[0]], [a[1], b[1]], solid_capstyle="round", **style)

    def arrow(self, ax, a, b, color, lw):
        ax.annotate("", xy=self.pos[b], xytext=self.pos[a], zorder=11,
                    arrowprops=dict(arrowstyle="-|>", color=color, lw=lw, mutation_scale=40,
                                    shrinkA=24, shrinkB=24))

    def lost_link(self, ax, a, b, lw=3, size=16):
        """Dashed red line with a cross nearer the intended receiver."""
        pa, pb = self.pos[a], self.pos[b]
        self.line(ax, pa, pb, color=LOST, lw=lw, ls="--", zorder=5)
        ax.plot([pa[0] + 0.65 * (pb[0] - pa[0])], [pa[1] + 0.65 * (pb[1] - pa[1])], ls="none",
                marker="x", color=LOST, markersize=size, markeredgewidth=lw + 1, zorder=6)

    def base(self, ax, view, keep=None, failed=True):
        """Radio links, tasks and robots. With keep=(robots, tasks), everything else fades."""
        ax.clear()
        ax.set_xlim(view[0], view[1])
        ax.set_ylim(view[2], view[3])
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_color("#cccccc")
        robots, tasks = keep or (None, None)
        fade = lambda on: 1.0 if on else 0.15  # noqa: E731
        for i, a in enumerate(self.live):
            for j in range(i + 1, len(self.live)):
                if self.graph[i][j]:
                    b = self.live[j]
                    self.line(ax, self.pos[a], self.pos[b], color="#cfcfcf", lw=1.5, zorder=1,
                              alpha=fade(robots is None or {a, b} <= robots))
        for task, (x, y) in self.task_pos.items():
            ax.plot([x], [y], ls="none", marker="D", markersize=9, markerfacecolor=TASK,
                    markeredgecolor="#777777", zorder=2, alpha=fade(tasks is None or task in tasks))
        for robot, (x, y) in self.pos.items():
            dead = failed and robot == self.m["failed"]
            alpha = fade(robots is None or robot in robots)
            ax.plot([x], [y], ls="none", marker="o", markersize=20, zorder=8, alpha=alpha,
                    markerfacecolor=FAILED if dead else ROBOT, markeredgecolor="white",
                    markeredgewidth=2)
            if dead:
                ax.plot([x], [y], ls="none", marker="X", markersize=34, markerfacecolor="black",
                        markeredgecolor="white", markeredgewidth=2, zorder=9, alpha=alpha)

    def label(self, ax, xy, text, offset=(0, 28), fc="white", ec="#444444"):
        ax.annotate(text, xy, xytext=offset, textcoords="offset points", ha="center",
                    va="center", fontsize=20, weight="bold", zorder=10,
                    bbox=dict(boxstyle="round,pad=0.3", fc=fc, ec=ec))

    def set_legend(self, keys):
        if self.legend is not None:
            self.legend.remove()
            self.legend = None
        if keys:
            self.legend = self.fig.legend(handles=[LEGEND[k] for k in keys], loc="upper center",
                                          bbox_to_anchor=(0.5, 0.91), ncol=len(keys),
                                          fontsize=20, frameon=False)

    # Scenes ----------------------------------------------------------------------------

    def draw(self, frame):
        if frame == self.last:
            return
        self.last = frame
        self.title.set_text(frame["title"])
        self.counter.set_text(frame.get("counter", ""))
        self.caption.set_text(textwrap.fill(frame["caption"], 72))
        self.caption.set_visible(self.captions and bool(frame["caption"]))
        self.set_legend(frame.get("legend"))
        result = frame["scene"] == "race"
        self.main.set_visible(not result)
        for ax in self.pair:
            ax.set_visible(result)
        getattr(self, "draw_" + frame["scene"])(frame)

    def draw_map(self, frame):
        self.base(self.main, frame["view"], failed=False)

    def draw_failure(self, frame):
        self.base(self.main, frame["view"])
        for task in self.released:
            self.main.plot(*self.task_pos[task], ls="none", marker="D",
                           markersize=22 if frame["flash"] else 16, markerfacecolor=RELEASED,
                           markeredgecolor="black", markeredgewidth=2, zorder=6)
        self.label(self.main, self.pos[self.m["failed"]], f"robot {self.m['failed']}",
                   offset=(0, 36))

    def draw_round(self, frame):
        self.base(self.main, frame["view"])
        entry = self.runs[frame["method"]]["trace"][frame["round"] - 1]
        for k, i, ok in entry["state"]:
            if ok:
                self.line(self.main, self.pos[self.live[k]], self.pos[self.live[i]],
                          color=DELIVERED, lw=3, zorder=4)
        for k, i, ok in entry["state"]:
            if not ok:
                self.lost_link(self.main, self.live[k], self.live[i], lw=2.5, size=12)

    def draw_focus(self, frame):
        s, stage, ax = self.s, frame["stage"], self.main
        self.base(ax, frame["view"], keep=({s["stale"], s["neighbour"], s["truth"], s["wrong"]},
                                           {s["task"]}))
        task_xy = self.task_pos[s["task"]]
        ax.plot(*task_xy, ls="none", marker="D", markersize=24, markerfacecolor="white",
                markeredgecolor="black", markeredgewidth=2.5, zorder=6)
        self.label(ax, task_xy, f"task {s['task']}", offset=(0, 32))
        for robot in {s["neighbour"], s["truth"], s["wrong"]} - {s["stale"]}:
            self.label(ax, self.pos[robot], f"robot {robot}", offset=(82, 0))
        # The robot's belief at the end of the round on screen, from the trace. It is
        # marked wrong when it differs from what most survivors believe in that round.
        beliefs = self.beliefs(self.runs[frame["method"]]["trace"][frame["round"] - 1], s["task"])
        winner = beliefs[s["stale"]]
        agrees = winner == Counter(beliefs.values()).most_common(1)[0][0]
        self.label(ax, self.pos[s["stale"]],
                   f"robot {s['stale']} thinks: task {s['task']} → "
                   + (f"robot {winner} " if winner >= 0 else "nobody ") + ("✔" if agrees else "✖"),
                   offset=(0, 36), fc=GOOD if agrees else BAD, ec=DELIVERED if agrees else LOST)
        fixed = stage == "fixed"
        if stage == "lost":
            self.lost_link(ax, s["neighbour"], s["stale"], lw=4, size=28)
        elif stage == "stuck":
            ax.annotate("STUCK", self.pos[s["stale"]], xytext=(0, -44), textcoords="offset points",
                        ha="center", va="center", fontsize=28, weight="bold", color=LOST,
                        zorder=10)
        elif stage == "mismatch":
            a, b = self.pos[s["stale"]], self.pos[s["neighbour"]]
            self.line(ax, a, b, color=MISMATCH, lw=5, ls="-.", zorder=5)
            ax.plot([(a[0] + b[0]) / 2], [(a[1] + b[1]) / 2], ls="none", marker="*",
                    markersize=40, markerfacecolor=MISMATCH, markeredgecolor="black", zorder=6)
        elif stage == "request":
            self.arrow(ax, s["stale"], s["neighbour"], REQUEST, 5)
        elif fixed:
            self.arrow(ax, s["neighbour"], s["stale"], RESPONSE, 7)

    def beliefs(self, entry, task):
        """{robot ID: believed winner (robot ID, -1 = none)} for one task."""
        j = sorted(self.m["task_ids"]).index(task)
        return {robot: self.live[row[j]] if row[j] >= 0 else -1
                for robot, row in zip(self.live, entry["winners"])}

    def draw_race(self, frame):
        """Both methods at one round: its state messages, and the tasks disputed after it."""
        names = {"ed": "Plain ED-CBBA", "dt": "DT-ED-CBBA"}
        r = frame["round"]
        for ax, method in zip(self.pair, ("ed", "dt")):
            self.base(ax, FULL_VIEW)
            for k, i, ok in self.runs[method]["trace"][r - 1]["state"]:
                if ok:
                    self.line(ax, self.pos[self.live[k]], self.pos[self.live[i]],
                              color=DELIVERED, lw=2, zorder=4)
            for k, i, ok in self.runs[method]["trace"][r - 1]["state"]:
                if not ok:
                    self.lost_link(ax, self.live[k], self.live[i], lw=2, size=9)
            bad = self.disputes[method][r - 1]
            for task in bad:
                ax.plot(*self.task_pos[task], ls="none", marker="D", markersize=18,
                        markerfacecolor=LOST, markeredgecolor="black", markeredgewidth=1.5,
                        zorder=6)
            if bad:
                verdict, colour = f"{len(bad)} task{'s' * (len(bad) != 1)} disputed", BAD
            else:
                verdict, colour = "all survivors agree", GOOD
            ax.set_title(names[method], fontsize=28, weight="bold", pad=56)
            ax.text(0.5, 1.025, verdict, transform=ax.transAxes, ha="center", va="bottom",
                    fontsize=22, bbox=dict(boxstyle="round,pad=0.3", fc=colour, ec="none"))


def write_srt(frames, fps, path):
    """The captions as a subtitle file, one cue per caption: a narration cue sheet,
    and accessible captions for a version rendered without them."""
    cues, start = [], 0
    for i in range(1, len(frames) + 1):
        if i == len(frames) or frames[i]["caption"] != frames[start]["caption"]:
            if frames[start]["caption"]:  # silent pauses get no cue
                cues.append((start / fps, i / fps, frames[start]["caption"]))
            start = i

    def stamp(t):
        ms = round(t * 1000)
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    path.write_text("".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n"
                            for n, (a, b, text) in enumerate(cues, 1)))
    print(f"wrote {path} ({len(cues)} cues)")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--size", type=int, default=24, help="team size (default 24)")
    parser.add_argument("--seed", type=int, default=7, help="formal mission seed (default 7)")
    parser.add_argument("--topology", choices=["threshold", "full"], default="threshold",
                        help="threshold = minimum connected range (default)")
    parser.add_argument("--loss", type=float, default=0.3, help="packet loss rate (default 0.3)")
    parser.add_argument("--rounds", type=int, default=100, help="round budget (formal: 100)")
    parser.add_argument("--fps", type=int, default=10)
    parser.add_argument("--out", type=Path, default=None,
                        help="output file (default dist/demo_n<size>_seed<seed>_<topology>_loss<pct>.mp4)")
    parser.add_argument("--no-captions", action="store_true",
                        help="leave out the caption bar, e.g. for a narrated version; "
                             "the captions are still written to the .srt file")
    parser.add_argument("--pace", type=float, default=1.0,
                        help="multiply every hold time, e.g. 1.2 for a slower narration")
    parser.add_argument("--wps", type=float, default=2.3,
                        help="model narration pace in spoken words per second (default 2.3)")
    parser.add_argument("--still", type=float, default=None, metavar="SECONDS",
                        help="write the frame at this time as a PNG instead of a video")
    args = parser.parse_args(argv)

    tag = f"n{args.size}_seed{args.seed}_{args.topology}_loss{round(args.loss * 100)}"
    tag += "_nocaptions" * args.no_captions
    out = args.out or ROOT / "dist" / f"demo_{tag}.{'png' if args.still is not None else 'mp4'}"
    if args.still is None and not animation.writers.is_available("ffmpeg"):
        raise SystemExit("ffmpeg was not found on PATH. Install it (e.g. `sudo apt install "
                         "ffmpeg`, `brew install ffmpeg` or `conda install ffmpeg`) and retry.")

    mission, runs = replay(args.size, args.seed, args.topology, args.loss, args.rounds)
    check_against_formal(runs, args.size, args.seed, args.topology, args.loss, args.rounds)
    story = find_story(mission, runs)
    print("story:", story)
    frames = scenes(mission, story, args.rounds, args.fps, args.pace, args.wps)
    renderer = Renderer(mission, runs, story, args.topology, args.loss,
                        captions=not args.no_captions)
    out.parent.mkdir(parents=True, exist_ok=True)
    if args.still is not None:
        renderer.draw(frames[min(len(frames) - 1, round(args.still * args.fps))])
        renderer.fig.savefig(out)
        print(f"wrote {out} ({len(frames) / args.fps:.1f} s clip)")
        return 0

    print(f"rendering {len(frames)} frames ({len(frames) / args.fps:.1f} s at {args.fps} fps)",
          flush=True)
    anim = animation.FuncAnimation(renderer.fig, renderer.draw, frames=frames,
                                   cache_frame_data=False, blit=False)
    writer = animation.FFMpegWriter(fps=args.fps, codec="libx264", bitrate=8000,
                                    extra_args=["-pix_fmt", "yuv420p"])
    anim.save(out, writer=writer, dpi=100)
    write_srt(frames, args.fps, out.with_suffix(".srt"))
    print(f"wrote {out} ({out.stat().st_size / 1e6:.1f} MB, {len(frames) / args.fps:.1f} s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
