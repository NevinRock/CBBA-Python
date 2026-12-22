# DT-ED-CBBA: code for the paper (Group 08)

This archive holds the Python code and saved trials behind *Disagreement-Triggered
Event-Driven CBBA: Targeted Repair after Robot Failure under Packet Loss*. It
reproduces every figure and every simulation result in the paper.

The base CBBA solver in `lib/` comes from Zehui Lu's
[CBBA-Python](https://github.com/zehuilu/CBBA-Python) (MIT licence, see `LICENSE`).
Our group added the event-driven communication, packet loss, targeted repair and
experiments. The full history is at <https://github.com/NevinRock/CBBA-Python>.

## Set up

You need Python 3.12 or later. Run every command from this folder (the one with this
README) unless it says otherwise.

```sh
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

`requirements.txt` pins NumPy, Matplotlib and PyQt6. PyQt6 only opens plot windows, and
nothing below needs it. Two optional steps need other programs: Fig. 1 needs LaTeX, and
the demo clip needs `ffmpeg`.

## 1. Regenerate the figures and numbers (under a minute)

This uses the saved trials. Only the Fig. 5 script runs a simulation. It replays one saved
trial and stops if the initial allocation or the number of assigned tasks differs from the
saved trial. We measured the times in this README on a 16-thread Linux laptop with Python
3.12.

<!-- checked by build_submission_zip.py -->
```sh
python test/dt_ed_cbba_paper_stats.py results/dt_ed_cbba/formal paper/data/paper_stats.json
python test/dt_ed_cbba_graph_stats.py results/dt_ed_cbba/formal paper/data/graph_stats.json
python paper/scripts/make_tables.py
python test/dt_ed_cbba_paper_figures.py results/dt_ed_cbba/formal paper/figures
python test/dt_ed_cbba_reallocation_figure.py results/dt_ed_cbba/formal paper/figures/fig5_reallocation.pdf
```

To compile Fig. 1, which is a TikZ diagram:

```sh
cd paper/figures
pdflatex fig1_standalone.tex
```

| In the paper | Made by | Output |
| --- | --- | --- |
| Fig. 1, repair timeline | `paper/figures/fig1_timeline.tex` (drawn by hand, no data) | `paper/figures/fig1_standalone.pdf` |
| Fig. 2, valid allocations | `test/dt_ed_cbba_paper_figures.py` | `paper/figures/fig2_validity.pdf` |
| Fig. 3, link-attempt bytes | `test/dt_ed_cbba_paper_figures.py` | `paper/figures/fig3_link_bytes.pdf` |
| Fig. 4, bytes by message type | `test/dt_ed_cbba_paper_figures.py` | `paper/figures/fig4_composition.pdf` |
| Fig. 5, example recovery | `test/dt_ed_cbba_reallocation_figure.py` | `paper/figures/fig5_reallocation.pdf` |
| Table I, headline results | `test/dt_ed_cbba_paper_stats.py`, then `paper/scripts/make_tables.py` | `paper/generated/table1.tex` |
| Table II, repair time | Worked out from the formulas in the table, not from trials | none |
| Results quoted in the text | `test/dt_ed_cbba_paper_stats.py`, then `paper/scripts/make_tables.py` | `paper/generated/numbers.tex` |
| λ₂, diameter and degree of the graphs | `test/dt_ed_cbba_graph_stats.py`, then `paper/scripts/make_tables.py` | `paper/generated/graph_numbers.tex` |

The figures use Arial. Without it, Matplotlib falls back to DejaVu Sans, so the text
looks slightly different but the data is the same.

## 2. Re-run the formal trials (about 10 minutes with 10 processes)

This runs all 7,200 trials: 4 methods × 3 team sizes × 2 graphs × 6 loss rates × 50
seeds. Set `--jobs` to the number of processes to use. The output folder must not exist
yet.

```sh
python test/run_dt_ed_cbba_experiment.py --jobs 10 --out-root outputs/dt_formal
python test/analyse_dt_ed_cbba.py outputs/dt_formal
```

The trials are seeded, and our re-run gave exactly the rows in
`results/dt_ed_cbba/formal/trials.csv`.

The second command writes `summary.csv` and `headline.json` (the paired bootstrap
intervals). To draw the figures from your own run, use `outputs/dt_formal` in place of
`results/dt_ed_cbba/formal` in section 1.

## 3. Run the pilot (under 30 seconds)

A quick check that the simulation runs: 20 trials in the paper's headline condition, on
seeds 100–104, which the formal trials do not use.

```sh
python test/run_dt_ed_cbba_experiment.py --sizes 24 --topologies threshold --loss-rates 0.3 --seeds 5 --start-seed 100 --jobs 5 --out-root outputs/dt_pilot
```

## Parameters

| Parameter | Value in the paper | Set in |
| --- | --- | --- |
| Robots before failure | 6, 12, 24 (half air, half ground) | `--sizes` |
| Communication graph | minimum connected range (`threshold`), complete (`full`) | `--topologies` |
| Packet-loss rate | 0, 0.1, 0.2, 0.3, 0.4, 0.6 | `--loss-rates` |
| Seeds | 50, starting at 0 | `--seeds`, `--start-seed` |
| Rounds per run | 100 | `--rounds` |
| Rebroadcast interval (periodic rebroadcast) | 5 rounds | `refresh_interval` in `run_method()`, `test/run_dt_ed_cbba_experiment.py` |
| Digest interval, mismatches before a request, retry interval | 5 rounds, 2, 3 rounds | defaults of `solve()`, `lib/DisagreementRepair.py` |
| Digest length | 128 bits | `digest()`, `lib/DisagreementRepair.py` |
| Message sizes in bytes | state 17 + 12T + 4Nₛ, digest 33, request 37, response state + 4 | `run_method()`, `test/run_dt_ed_cbba_experiment.py` |
| Map, robot speed, task value, discount, capacity, incumbency bonus | 100 m, 5 m/s, 100, 0.02, 4 tasks, 10% | `EXPERIMENT` in `config_exp3_shared.json` |
| Task durations and start window | 8 s (shared: air 10 s, ground 5 s), 0–240 s | `TASK_DEFAULTS` in `config_exp3_shared.json` |
| Fig. 5 example | 6 robots, seed 12, 30% loss, `threshold` graph | `SIZE`, `SEED`, `LOSS` and `load_example()` in `test/dt_ed_cbba_reallocation_figure.py` |

T is the number of tasks and Nₛ the number of surviving robots. The runner's four methods
are `standard` (standard CBBA), `ed` (plain ED-CBBA), `refresh` (periodic rebroadcast) and
`dt` (DT-ED-CBBA). `SEEDS`, `SCOPE_RADIUS_M` and `MAX_LOCAL_AFFECTED` in the
configuration belong to an earlier experiment and have no effect here.

## Folders

| Path | Contents |
| --- | --- |
| `lib/` | CBBA and ED-CBBA solver (`CBBA.py`), DT-ED-CBBA's digests and repair (`DisagreementRepair.py`), and the robot, task and map classes |
| `test/run_dt_ed_cbba_experiment.py` | Runs the trials |
| `test/run_exp3_shared.py` | Builds missions and communication graphs, and checks allocations. It also holds an earlier experiment that the paper does not use. |
| `test/analyse_dt_ed_cbba.py`, `test/dt_ed_cbba_*.py` | Statistics and figures |
| `test/test_*.py` | Automated tests |
| `results/dt_ed_cbba/formal/` | Saved formal trials: `trials.csv` has one row per run, and `missions.jsonl` the robots, tasks and failure of each mission |
| `paper/` | Table and number formatting, the Fig. 1 source, and the statistics files it reads |

## Tests, demo clip and extra figure

```sh
python -m unittest discover -s test      # run the tests
python test/render_dt_demo.py --size 24 --seed 7 --topology threshold --loss 0.3 --fps 10
python test/dt_ed_cbba_trigger_figure.py results/dt_ed_cbba/formal outputs
```

- `render_dt_demo.py` renders one formal run, in which DT-ED-CBBA repairs a disagreement
  after a robot failure, to `dist/`. It needs `ffmpeg`.
- `dt_ed_cbba_trigger_figure.py` draws every message sent in one run. **This figure is
  not in the paper.**
