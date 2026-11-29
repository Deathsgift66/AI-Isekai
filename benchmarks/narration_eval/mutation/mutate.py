"""Mutation harness for the narration and dialogue pipeline (Round 6, audit 02).

Applies one source mutant at a time to a COPY of the repo (never the working tree), runs a pytest subset, and
only when the subset passes runs the full suite. Prints KILLED(by test) or SURVIVES per mutant.

    python3 benchmarks/narration_eval/mutation/mutate.py SPEC.py [--only M01a,M02a] [--jobs 3] [--out FILE.json]

SPEC.py defines MUTANTS = [{"id", "desc", "edits": [(relpath, old, new)]}] and optionally SUBSET (list of
pytest args). Each `old` must occur exactly once unless the edit is (relpath, old, new, count).

A mutant whose edit no longer applies (the code moved on) is STALE: neither a kill nor a survivor. Before running anything
the harness checks every edit against the working tree, lists the stale ones and exits 2 (RV6-20), so a drifted spec can
never report a clean run. `--check` does only that check.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def load(spec: str):
    s = importlib.util.spec_from_file_location("mutspec", spec)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


def first_failure(out: str) -> str:
    m = re.search(r"^FAILED (\S+)", out, re.M) or re.search(r"^ERROR (\S+)", out, re.M)
    return m.group(1) if m else "?"


def pytest(work: Path, args: list[str]) -> tuple[bool, str]:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", ISEKAI_MUTATION_RUN="1")   # R7-F2: staleness guards skip themselves in a mutated copy
    env.pop("ANTHROPIC_API_KEY", None)
    p = subprocess.run(["nice", "-n", "19", sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *args],
                       cwd=work, capture_output=True, text=True, env=env)
    return p.returncode == 0, p.stdout + p.stderr


def stale(muts: list[dict], root: Path = ROOT) -> list[str]:
    """'id: relpath: n matches (want k)' for every edit that does not apply to the tree at `root`."""
    out = []
    for m in muts:
        for rel, old, _new, *cnt in m["edits"]:
            p = root / rel
            n = p.read_text().count(old) if p.exists() else 0
            want = cnt[0] if cnt else 1
            if n != want:
                out.append(f"{m['id']}: {rel}: {n} matches (want {want})")
    return out


def run_one(m: dict, subset: list[str], base: Path, full: bool) -> dict:
    subset = m.get("subset", subset)                       # a mutant may name its own first-stage tests (R7-F2)
    work = Path(tempfile.mkdtemp(prefix=f"mut_{m['id']}_", dir=base))
    try:
        for d in ("runtime", "rules", "m0", "benchmarks"):
            if (ROOT / d).exists():
                shutil.copytree(ROOT / d, work / d, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for f in ("pyproject.toml",):
            if (ROOT / f).exists():
                shutil.copy(ROOT / f, work / f)
        for e in m["edits"]:
            rel, old, new, *cnt = e
            p = work / rel
            src = p.read_text()
            want = cnt[0] if cnt else 1
            if src.count(old) != want:
                return {"id": m["id"], "status": "EDIT-FAILED", "by": f"{rel}: {src.count(old)} matches"}
            p.write_text(src.replace(old, new))
        ok, out = pytest(work, subset)
        if not ok:
            return {"id": m["id"], "status": "KILLED", "by": first_failure(out), "stage": "subset"}
        if full:
            ok, out = pytest(work, [])
            if not ok:
                return {"id": m["id"], "status": "KILLED", "by": first_failure(out), "stage": "full"}
        return {"id": m["id"], "status": "SURVIVES", "by": "", "stage": "full" if full else "subset"}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("spec")
    ap.add_argument("--only", default="")
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--out", default="")
    ap.add_argument("--no-full", action="store_true")
    ap.add_argument("--check", action="store_true", help="only check that every edit still applies")
    a = ap.parse_args(argv)
    mod = load(a.spec)
    only = {x for x in a.only.split(",") if x}
    muts = [m for m in mod.MUTANTS if not only or m["id"] in only]
    bad = stale(muts)
    if bad:
        print(f"STALE MUTANTS ({len(bad)}): the edit no longer applies; port them before trusting any result", file=sys.stderr)
        for b in bad:
            print("  " + b, file=sys.stderr)
        return 2
    if a.check:
        print(f"{len(muts)} mutants: every edit applies")
        return 0
    subset = getattr(mod, "SUBSET", [])
    base = Path(tempfile.mkdtemp(prefix="mutbase_"))
    results = []
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        futs = {ex.submit(run_one, m, subset, base, not a.no_full): m for m in muts}
        for f in cf.as_completed(futs):
            r = f.result()
            results.append(r)
            print(f"{r['id']:8} {r['status']:11} {r.get('stage', ''):7} {r['by']}", flush=True)
    shutil.rmtree(base, ignore_errors=True)
    if a.out:
        Path(a.out).write_text(json.dumps(sorted(results, key=lambda r: r["id"]), indent=1))
    failed = sorted(r["id"] for r in results if r["status"] == "EDIT-FAILED")
    if failed:                                             # a file changed while the batch ran: still loud
        print(f"STALE MUTANTS: {', '.join(failed)}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
