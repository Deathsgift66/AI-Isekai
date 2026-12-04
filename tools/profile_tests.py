#!/usr/bin/env python3
"""Time every test file separately and write tools/test_timings.json (input of tools/ci_shards.py).

    python3 tools/profile_tests.py [-j JOBS] [--out tools/test_timings.json] [--raw DIR]

Each file runs in its own pytest process (as a shard would see it, import cost included). Pure stdlib.
Run with JOBS no larger than the free cores, or the timings inflate. Refresh the file when the suite changes a lot.
"""
import argparse, json, re, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "runtime" / "tests"


def run(path, raw):
    t = time.time()
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--durations=10", str(path.relative_to(ROOT))],
                       cwd=ROOT, capture_output=True, text=True)
    secs = time.time() - t
    out = p.stdout + p.stderr
    if raw:
        (Path(raw) / (path.name + ".txt")).write_text(out)
    last = out.strip().splitlines()[-1] if out.strip() else ""
    counts = {k: int(n) for n, k in re.findall(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed)", last)}
    slow = [{"seconds": float(s), "phase": ph, "test": n} for s, ph, n in re.findall(r"^\s*([\d.]+)s (call|setup|teardown)\s+(\S+)", out, re.M)]
    return {"file": path.name, "seconds": round(secs, 1), "rc": p.returncode, "counts": counts, "slowest": slow[:5]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-j", type=int, default=4)
    ap.add_argument("--out", default=str(ROOT / "tools" / "test_timings.json"))
    ap.add_argument("--raw", help="directory for each file's raw pytest output")
    ap.add_argument("--detail", help="also write per-file counts and slowest tests here (json)")
    a = ap.parse_args()
    if a.raw:
        Path(a.raw).mkdir(parents=True, exist_ok=True)
    files = sorted(TESTS.glob("test_*.py"))
    with ThreadPoolExecutor(a.j) as ex:
        rows = list(ex.map(lambda f: run(f, a.raw), files))
    rows.sort(key=lambda r: -r["seconds"])
    data = {"note": "seconds per test file, one process per file; regenerate with tools/profile_tests.py",
            "total_seconds": round(sum(r["seconds"] for r in rows), 1),
            "files": {r["file"]: r["seconds"] for r in sorted(rows, key=lambda r: r["file"])}}
    Path(a.out).write_text(json.dumps(data, indent=1) + "\n")
    if a.detail:
        Path(a.detail).write_text(json.dumps(rows, indent=1))
    print(f"{len(rows)} files, {data['total_seconds']}s total, failing files: {[r['file'] for r in rows if r['rc']]}")


if __name__ == "__main__":
    main()
