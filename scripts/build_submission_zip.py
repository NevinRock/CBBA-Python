"""Build dist/Group08_code.zip, the coursework code archive, from the current checkout.

Usage, from the repository root:
    python scripts/build_submission_zip.py [--report ../coursework] [--check]

The archive holds only the files listed in REPO_FILES and REPORT_FILES. The build
stops if a listed file is missing or not committed to git, or if an included script
needs a file or package that the archive and requirements.txt do not provide.

--check also unzips the archive into a temporary directory, runs the commands of the
marker README's "Regenerate the figures and numbers" section there with the current
Python, and compares the results with the committed ones. It then runs the archive's
tests.
"""

import argparse
import ast
import json
import math
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "dist" / "Group08_code.zip"
TOP = "Group08_code"  # the archive unzips into this folder

# The allowlist: archive path -> path in this repository.
REPO_FILES = {
    # For the marker
    "README.md": "submission/README.md",
    "requirements.txt": "requirements.txt",
    "LICENSE": "LICENSE",
    # Solver and DT-ED-CBBA
    "lib/__init__.py": "lib/__init__.py",
    "lib/Agent.py": "lib/Agent.py",
    "lib/Task.py": "lib/Task.py",
    "lib/WorldInfo.py": "lib/WorldInfo.py",
    "lib/CBBA.py": "lib/CBBA.py",
    "lib/DisagreementRepair.py": "lib/DisagreementRepair.py",
    # Experiment runner; run_exp3_shared.py is the mission and graph helper it imports
    "config_exp3_shared.json": "config_exp3_shared.json",
    "test/__init__.py": "test/__init__.py",
    "test/run_exp3_shared.py": "test/run_exp3_shared.py",
    "test/run_dt_ed_cbba_experiment.py": "test/run_dt_ed_cbba_experiment.py",
    # Statistics, figures and demo clip
    "test/analyse_dt_ed_cbba.py": "test/analyse_dt_ed_cbba.py",
    "test/dt_ed_cbba_paper_stats.py": "test/dt_ed_cbba_paper_stats.py",
    "test/dt_ed_cbba_graph_stats.py": "test/dt_ed_cbba_graph_stats.py",
    "test/dt_ed_cbba_paper_figures.py": "test/dt_ed_cbba_paper_figures.py",
    "test/dt_ed_cbba_reallocation_figure.py": "test/dt_ed_cbba_reallocation_figure.py",
    "test/dt_ed_cbba_trigger_figure.py": "test/dt_ed_cbba_trigger_figure.py",
    "test/render_dt_demo.py": "test/render_dt_demo.py",
    # Tests of the above
    "test/test_disagreement_repair.py": "test/test_disagreement_repair.py",
    "test/test_dt_ed_cbba_graph_stats.py": "test/test_dt_ed_cbba_graph_stats.py",
    "test/test_dt_ed_cbba_paper_stats.py": "test/test_dt_ed_cbba_paper_stats.py",
    "test/test_dt_trace.py": "test/test_dt_trace.py",
    # Saved formal trials
    **{f"results/dt_ed_cbba/formal/{name}": f"results/dt_ed_cbba/formal/{name}" for name in (
        "headline.json", "metadata.json", "missions.jsonl", "paper_stats.json",
        "summary.csv", "trials.csv")},
    # Wrapper that compiles Fig. 1 without the paper
    "paper/figures/fig1_standalone.tex": "submission/fig1_standalone.tex",
}
# Archive path -> path in the report repository. make_tables.py reads paper/data.
REPORT_FILES = {
    "paper/scripts/make_tables.py": "report_2/scripts/make_tables.py",
    "paper/figures/fig1_timeline.tex": "report_2/figures/fig1_timeline.tex",
    "paper/data/paper_stats.json": "report_2/data/paper_stats.json",
    "paper/data/graph_stats.json": "report_2/data/graph_stats.json",
}

CODE_DIRS = ("", "lib", "test")  # where the scripts look for modules
README_BLOCK = re.compile(r"<!-- checked by build_submission_zip.py -->\s*```\w*\n(.*?)```", re.S)


def fail(message):
    sys.exit(f"error: {message}")


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


def collect(report):
    """{archive path: source file}, after checking every source is committed to git."""
    files = {}
    for repo, listing in ((ROOT, REPO_FILES), (report, REPORT_FILES)):
        if not (repo / ".git").exists():
            fail(f"{repo} is not a git checkout (set the report repository with --report)")
        for target, source in listing.items():
            if not (repo / source).is_file():
                fail(f"{source} is on the allowlist but missing from {repo}")
            files[target] = repo / source
        sources = sorted(set(listing.values()))
        untracked = set(sources) - set(git(repo, "ls-files", "--", *sources).splitlines())
        if untracked:
            fail(f"not committed in {repo}: {', '.join(sorted(untracked))}")
        dirty = git(repo, "status", "--porcelain", "--", *sources).rstrip()
        if dirty:
            print(f"warning: uncommitted changes in {repo}:\n{dirty}")
        print(f"{repo.name}: {git(repo, 'log', '-1', '--format=%h %s').strip()}")
    return files


def requirements():
    names = re.findall(r"^\s*([\w.-]+)", (ROOT / "requirements.txt").read_text(), re.M)
    return {name.lower().replace("-", "_") for name in names}


def check_dependencies(files):
    """Every module an included script imports, and every .py or .json file it names,
    must be in the archive, the standard library or requirements.txt."""
    packages, problems = requirements(), []

    def locate(relative):
        """Archive path of a repository file or package, or None if there is none."""
        for folder in CODE_DIRS:
            path = Path(folder, relative)
            for candidate in (path.with_name(path.name + ".py"), path / "__init__.py", path):
                if (ROOT / candidate).is_file():
                    return candidate.as_posix()
        return None

    for target, source in files.items():
        if not target.endswith(".py"):
            continue
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"), str(source))):
            needed = []  # (what the script asks for, optional)
            if isinstance(node, ast.Import):
                needed = [(alias.name, False) for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    problems.append(f"{target}:{node.lineno}: relative imports are not checked")
                    continue
                needed = [(node.module, False)]
                # "from package import x": x may be a module of that package
                needed += [(f"{node.module}.{alias.name}", True) for alias in node.names]
            elif isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and re.fullmatch(r"[\w./-]+\.(py|json)", node.value):
                found = locate(node.value)
                if found and found not in files:
                    problems.append(f"{target}:{node.lineno}: uses {found}, "
                                    "which is not in the archive")
            for module, optional in needed:
                found = locate(module.replace(".", "/"))
                top = module.split(".")[0]
                if found:
                    if found not in files:
                        problems.append(f"{target}:{node.lineno}: imports {module}, "
                                        f"but {found} is not in the archive")
                elif not optional and top not in sys.stdlib_module_names \
                        and top.lower() not in packages:
                    problems.append(f"{target}:{node.lineno}: imports {module}, which is not in "
                                    "the archive, the standard library or requirements.txt")
    if problems:
        fail("the archive would not run:\n  " + "\n  ".join(sorted(set(problems))))


def build(files):
    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for target in sorted(files):
            # A fixed timestamp makes equal contents give an equal archive.
            info = zipfile.ZipInfo(f"{TOP}/{target}", (2026, 1, 1, 0, 0, 0))
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            data = files[target].read_bytes()
            archive.writestr(info, data)
            print(f"{len(data):>10,}  {target}")
    print(f"wrote {OUT}: {len(files)} files, {OUT.stat().st_size / 1e6:.2f} MB")


def same(a, b):
    """Equal JSON values, allowing for rounding in the last digits of a float."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(same, a, b))
    if isinstance(a, float) and isinstance(b, float):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def smoke_test(report):
    with tempfile.TemporaryDirectory() as folder:
        with zipfile.ZipFile(OUT) as archive:
            archive.extractall(folder)
        top = Path(folder, TOP)

        def run(command, cwd=top):
            print(f"$ {shlex.join(command)}", flush=True)
            if command[0] == "python":
                command = [sys.executable, *command[1:]]
            if subprocess.run(command, cwd=cwd).returncode:
                fail(f"failed in the unzipped archive: {shlex.join(command)}")

        # Remove the shipped copies, so that the comparison below sees new files only.
        for path in (top / "paper/data").iterdir():
            path.unlink()
        block = README_BLOCK.search((top / "README.md").read_text(encoding="utf-8"))
        if not block:
            fail("submission/README.md has lost its checked command block")
        for line in block[1].splitlines():
            if line.strip():
                run(shlex.split(line, comments=True))
        for name, committed in (
                ("paper_stats.json", ROOT / "results/dt_ed_cbba/formal/paper_stats.json"),
                ("paper_stats.json", report / "report_2/data/paper_stats.json"),
                ("graph_stats.json", report / "report_2/data/graph_stats.json")):
            new = json.loads((top / "paper/data" / name).read_text())
            if not same(new, json.loads(committed.read_text())):
                fail(f"the regenerated {name} differs from {committed}")
            print(f"{name} matches {committed}")
        for name in ("table1.tex", "numbers.tex", "graph_numbers.tex"):
            committed = report / "report_2/generated" / name
            if (top / "paper/generated" / name).read_text() != committed.read_text():
                fail(f"the regenerated {name} differs from {committed}")
            print(f"{name} matches the paper's")
        for name in ("fig2_validity", "fig3_link_bytes", "fig4_composition",
                     "fig5_reallocation"):
            if not (top / f"paper/figures/{name}.pdf").is_file():
                fail(f"{name}.pdf was not written")
        if shutil.which("pdflatex"):
            run(["pdflatex", "-interaction=batchmode", "-halt-on-error", "fig1_standalone.tex"],
                top / "paper/figures")
        else:
            print("warning: Fig. 1 not checked, because pdflatex is not installed")
        run(["python", "-m", "unittest", "discover", "-s", "test"])
    print("check passed")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--report", type=Path, default=ROOT.parent / "coursework",
                        help="checkout of the report repository (default ../coursework)")
    parser.add_argument("--check", action="store_true",
                        help="unzip the archive and reproduce the figures and numbers from it")
    args = parser.parse_args()
    report = args.report.resolve()
    OUT.unlink(missing_ok=True)  # a failed build must not leave an old archive behind
    files = collect(report)
    check_dependencies(files)
    build(files)
    if args.check:
        smoke_test(report)


if __name__ == "__main__":
    main()
