# DT-ED-CBBA experiment runs

## Design and scope

The [proposal](DT-ED-CBBA_Experiment_Proposal.md) tests whether periodic
digests and targeted full-state repair improve ED-CBBA reliability without
the byte cost of periodic full-state refresh. Standard CBBA, plain ED-CBBA,
refresh every five rounds, and DT-ED-CBBA share the same initial mission,
failure and global re-auction graph. The primary matrix uses 6, 12 and 24
robots, two topologies, six loss rates (0%, 10%, 20%, 30%, 40% and 60%),
seed indices 0–49 and a common 100-round horizon. The five-seed pilot used
separate development seeds 100–104.

## Primary results

All 7,200 primary runs completed with zero recorded execution errors. At the
pre-specified headline condition (24 robots, barely connected, 30% loss):

| Method | Valid allocations | Mean modeled directed link-attempt bytes |
|---|---:|---:|
| Standard CBBA | 50/50 | 11,310,152 |
| Plain ED-CBBA | 17/50 | 1,199,495 |
| ED-CBBA with refresh | 50/50 | 3,263,092 |
| DT-ED-CBBA | 49/50 | 1,383,953 |

DT improved observed validity by 64 percentage points over plain ED-CBBA
and used 57.6% fewer modeled link-attempt bytes than refresh (paired bootstrap
95% interval 55.6–59.5%). Mean coverage and score matched refresh in this
condition. The result meets the proposed headline engineering targets.
One fewer valid run and a finite sample leave statistical non-inferiority
unestablished.

The cost advantage comes with a reliability trade-off at higher loss. At
60% loss and 24 robots on the barely connected graph, DT reached 17/50 valid
allocations versus 45/50 for refresh, while using about half its modeled
link-attempt bytes. On the fully connected graph at the same size and loss,
both reached 50/50. These observations support a claim conditioned on
topology and loss. Experiment 3B motivated the intervention using legacy
stopping and broadcast counts. The comparisons above use the new common
horizon and byte accounting.

Evidence: [trials](results/dt_ed_cbba/formal/trials.csv),
[cell summaries](results/dt_ed_cbba/formal/summary.csv),
[headline contrasts](results/dt_ed_cbba/formal/headline.json),
and [run metadata](results/dt_ed_cbba/formal/metadata.json).

## Reproduce

Run from the project root with the project's Python dependencies installed.

```powershell
$env:PYTHONPATH = (Resolve-Path lib).Path
python -m unittest discover -s test -p 'test_*.py'
python test/run_dt_ed_cbba_experiment.py --sizes 24 --topologies threshold --loss-rates .3 --seeds 5 --start-seed 100 --jobs 5 --out-root outputs/dt_pilot
python test/run_dt_ed_cbba_experiment.py --jobs 12 --out-root outputs/dt_formal
python test/analyse_dt_ed_cbba.py outputs/dt_formal
```

Use fresh output directories. The runner writes mission inputs and trial rows as JSON Lines as missions finish. It exports the complete CSV at the end. Metadata captures parameters and source hashes. The pilot uses separate seeds from the 7,200-run primary study.

The solver keeps the existing draw stream for ordinary state messages and draws control deliveries independently by class and directed link. If ordinary and repair state both arrive from one sender in a round, consensus applies their identical round-start snapshot once and the ledger charges both transmissions. Only an ordinary broadcast updates the ordinary ED send history. Byte counts use the proposal's application-layer sizing model. The transport is an in-process simulation with one episode per solve and no delayed packet delivery or replay.

Current exports cover final consistency, path ownership and bid agreement, schedule validation, coverage, score, communication counts and byte totals. The analysis script gives cell summaries and paired headline comparisons. Sensitivity sweeps and wire serialization are follow-on work. A round-by-round trace is available for single runs (see Demo clip).

## Paper statistics and figures

Four scripts turn the committed formal trials into the numbers and figures of
the DT-ED-CBBA paper. The stats and figure scripts do not rerun any trials. The
trigger script reruns one formal trial with message tracing and stops unless the
rerun reproduces that trial's row in `trials.csv`. The reallocation script replays one
formal trial and stops unless its initial allocation and number of assigned tasks match
the saved ones. They need Matplotlib.

```powershell
python test/dt_ed_cbba_paper_stats.py     # -> results/dt_ed_cbba/formal/paper_stats.json
python test/dt_ed_cbba_paper_figures.py   # -> results/dt_ed_cbba/formal/figures/fig{2,3,4}_*.pdf
python test/dt_ed_cbba_trigger_figure.py  # -> results/dt_ed_cbba/formal/figures/fig_triggers.pdf
python test/dt_ed_cbba_reallocation_figure.py results/dt_ed_cbba/formal results/dt_ed_cbba/formal/figures/fig5_reallocation.pdf
```

All four take optional arguments `RESULTS_DIR OUT`. For the reallocation script, `OUT` is
a PDF path. To write the figures straight into the report repository, run
`python test/dt_ed_cbba_paper_figures.py results/dt_ed_cbba/formal ../coursework/report_2/figures`,
and the same arguments for the trigger script. For the reallocation script, add
`/fig5_reallocation.pdf` to the second argument.
The figure PDFs are not committed here. The paper repository keeps the rendered copies.

| Figure | Contents | Parameters |
|---|---|---|
| Fig. 2 | Valid allocations at round 100 (% of 50) against loss, with 95% Wilson bands | One panel per team size (6, 12 and 24 robots before failure). Solid lines show all four methods on the minimum connected range. A dashed line shows plain ED-CBBA on the complete graph. The script stops if any other method is ever invalid on the complete graph. |
| Fig. 3 | Mean modeled directed link-attempt bytes (decimal MB, log scale) against loss | 24 robots, one panel per topology, all four methods |
| Fig. 4 | Mean link-attempt bytes split into state messages, digests, and repair requests with their responses. Each bar is labelled with its valid allocations. | 24 robots, minimum connected range, 30% and 60% loss. Plain ED-CBBA, periodic rebroadcast and DT-ED-CBBA are shown. |
| Fig. 5 | Owners of the failed robot's four tasks before the failure and after DT-ED-CBBA recovery | 6 robots, minimum connected range, 30% loss, seed 12 |

The trigger script writes `fig_triggers.pdf`, a raster of every ordinary state
broadcast, digest round, repair request and repair response by survivor and round
in one DT-ED-CBBA run (24 robots, minimum connected range, 30% loss, seed 7), with an
inset of rounds 1 to 12. The paper does not include it at present. All figures
share one palette, checked for colour vision deficiency: orange for
change-triggered state and plain ED-CBBA, green for scheduled messages and periodic rebroadcast, blue
for targeted repair and DT-ED-CBBA, and dark grey for standard CBBA.

The split uses the byte model of the runner: ordinary state is
`17 + 12T + 4N_s` bytes (T = 3N tasks, N_s = N - 1 survivors), a digest 33
bytes, a request 37 bytes and a repair response state + 4 bytes. The stats
script checks that the four parts add up to `link_bytes` in every run.
The `prose` section of `paper_stats.json` holds the values the paper quotes in
its text, unrounded. Its paired bootstrap intervals come from
`paired_headline` in `test/analyse_dt_ed_cbba.py`, with the same seed, so they
equal `headline.json`. The paper repository rounds them into LaTeX macros.

`test/test_dt_ed_cbba_paper_stats.py` checks Table I, the figure data and each
prose value, rounded as the paper prints it, against the draft. It also checks
that the figure script writes all three PDFs.

### Survivor-graph structure

`test/dt_ed_cbba_graph_stats.py` gives the paper's graph-structure values. It
rebuilds each 24-robot survivor graph from `missions.jsonl` at the minimum
connected range, using `connect_threshold`, `adjacency` and `graph_stats`
from `test/run_exp3_shared.py`. It checks that range against `trials.csv`, then
records the algebraic connectivity (lambda_2), diameter and mean degree. It
also splits the missions by whether DT-ED-CBBA ended valid at 60% loss.

```powershell
python test/dt_ed_cbba_graph_stats.py   # -> results/dt_ed_cbba/formal/graph_stats.json
python test/dt_ed_cbba_graph_stats.py results/dt_ed_cbba/formal ../coursework/report_2/data/graph_stats.json
```

`test/test_dt_ed_cbba_graph_stats.py` checks the values the paper prints.

## Demo clip

`test/render_dt_demo.py` renders the MP4 for the video from one formal run,
replayed with per-round tracing on. It needs Matplotlib and `ffmpeg` on `PATH`.
The clip in the video was made with

```bash
python test/render_dt_demo.py --size 24 --seed 7 --topology threshold --loss 0.3 --fps 10
# -> dist/demo_n24_seed7_threshold_loss30.mp4 (1920x1080, 86.4 s at --wps 2.3)
```

It tells one story in four chapters, each under a fixed title, with the round
in a counter at the top right:

1. **A robot fails.** 24 robots share 72 tasks. Robot 18 fails and its 3 tasks
   are released.
2. **The baseline: plain ED-CBBA.** It re-auctions, showing every state message
   delivered or lost, until round 11, when no robot has anything new to send.
   Then it zooms on task 16. Robot 0 still believes robot 22 wins it; the other
   22 survivors say robot 14. Robot 0's only neighbour, robot 22, sent that news
   in rounds 7 and 8, and both messages were lost. Nothing resends them, so
   robot 0 is still wrong at round 100.
3. **Our method: DT-ED-CBBA.** The same run: robots 0 and 22 see their digests
   differ in rounds 5 and 10, robot 0 sends a repair request in round 11, and
   robot 22's repair response in round 12 fixes robot 0's belief.
4. **Side by side: the whole run.** Both methods on the whole map, replayed
   from round 1 with their state messages and their disputed tasks marked red
   each round (repair messages are not drawn). Rounds 1 to 22 play at 0.3 s each,
   then the quiet rounds fast-forward in 2 s to round 100: plain ED-CBBA still
   disputes 3 tasks, and under DT-ED-CBBA all survivors agree from round 22.

The captions are a model narration script. Each line is held for as long as it
takes to say at `--wps` spoken words per second (default 2.3; numbers count as
spoken, so "22" is two words), and the visuals for a line share its time. Lines
within a chapter run on. Silent pauses come only at chapter breaks and changes
of view (the opening map, the zoom, the side-by-side replay).

The script finds the story in the trace: a task disputed at the end of plain
ED-CBBA by a single robot, the neighbour whose repair fixes it under DT-ED-CBBA,
and that neighbour's lost messages after its last delivered one. Labels show each
robot's belief at the round on screen. The script stops if a replayed run differs
from `results/dt_ed_cbba/formal/trials.csv`, if the run has no such story, or if
DT-ED-CBBA does not end with every survivor agreeing.
`--no-captions` leaves out the caption bar for a narrated version, keeping the
chapter title, the round counter and the labels on the map. Every render also
writes the captions as a subtitle file next to the video (`.srt`, one cue per
line, none for the silent pauses). That file is the timed script for the
narrator. `--wps 2.6` fits a faster speaker; `--pace 1.2` stretches every hold,
pauses included, by 20%. `--still SECONDS` writes the frame at that time as a PNG instead of a video.

Tracing is opt-in per solver (`solver.trace = []`, or `run_method(..., trace=True)`).
It only reads solver state and draws no random numbers, so the formal results are
unchanged. `test/test_dt_trace.py` checks the untraced runner against the formal
rows, and checks that a traced run gives the same row and the same final status.
