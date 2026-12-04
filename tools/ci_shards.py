#!/usr/bin/env python3
"""Split the runtime test suite into duration-balanced shards. Pure stdlib.

    python3 tools/ci_shards.py list  SHARD [--shards N]      files of one shard (1-based), one per line
    python3 tools/ci_shards.py run   SHARD [--shards N] [-- PYTEST ARGS]
    python3 tools/ci_shards.py all   [--shards N] [-j JOBS] [-- PYTEST ARGS]   every shard, concurrently, one summary
    python3 tools/ci_shards.py check [--shards N]            every test file in exactly one shard; collection matches

Assignment is deterministic: files sorted by weight (seconds from tools/test_timings.json, median for a file the
file does not know yet), then greedy longest-first onto the lightest shard. A new test file is therefore picked up
automatically; refresh the timings with tools/profile_tests.py now and then. `check` fails if a file is assigned
twice or not at all, if pytest collects a test file the script does not know, or if a node id is collected twice.
"""
import argparse, json, os, re, statistics, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS = ROOT / "runtime" / "tests"
TIMINGS = Path(__file__).resolve().parent / "test_timings.json"
DEFAULT_SHARDS = 6


def test_files():
    return sorted(str(p.relative_to(ROOT)) for pat in ("test_*.py", "*_test.py") for p in TESTS.rglob(pat))


def weights(files):
    known = json.loads(TIMINGS.read_text())["files"] if TIMINGS.exists() else {}
    default = statistics.median(known.values()) if known else 1.0
    return {f: float(known.get(Path(f).name, default)) for f in files}


def assign(files, n):
    w = weights(files)
    shards = [[] for _ in range(n)]
    load = [0.0] * n
    for f in sorted(files, key=lambda f: (-w[f], f)):
        i = min(range(n), key=lambda i: (load[i], i))
        shards[i].append(f)
        load[i] += w[f]
    return [sorted(s) for s in shards], load


def collect():
    p = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True)
    ids = [l for l in p.stdout.splitlines() if "::" in l]
    if p.returncode not in (0,) or not ids:
        sys.exit(f"collection failed (rc {p.returncode}):\n{p.stdout[-2000:]}\n{p.stderr[-2000:]}")
    return ids


def check(n):
    files = test_files()
    shards, load = assign(files, n)
    flat = [f for s in shards for f in s]
    errors = []
    dup = sorted({f for f in flat if flat.count(f) > 1})
    if dup:
        errors.append(f"assigned more than once: {dup}")
    if set(flat) != set(files):
        errors.append(f"unassigned: {sorted(set(files) - set(flat))}")
    ids = collect()
    if len(ids) != len(set(ids)):
        errors.append("a test node id is collected twice")
    collected = {i.split("::")[0] for i in ids}
    if collected - set(files):
        errors.append(f"pytest collects test files this script does not assign: {sorted(collected - set(files))}")
    empty = sorted(set(files) - collected)
    if empty:
        print(f"note: assigned files that collect no tests: {empty}")
    stale = sorted(set(json.loads(TIMINGS.read_text())["files"]) - {Path(f).name for f in files}) if TIMINGS.exists() else []
    if stale:
        print(f"note: tools/test_timings.json lists files that no longer exist: {stale}")
    for i, s in enumerate(shards, 1):
        print(f"shard {i}/{n}: {len(s)} files, {sum(1 for x in ids if x.split('::')[0] in set(s))} tests, ~{load[i-1]:.0f}s")
    if errors:
        sys.exit("FAIL: " + "; ".join(errors))
    print(f"OK: {len(files)} files in {n} shards, {len(ids)} tests collected, each exactly once")


def pytest_cmd(files, extra):
    return [sys.executable, "-m", "pytest", "-q", *extra, *files]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["list", "run", "all", "check"])
    ap.add_argument("shard", nargs="?", type=int)
    ap.add_argument("--shards", type=int, default=int(os.environ.get("ISEKAI_SHARDS", DEFAULT_SHARDS)))
    ap.add_argument("-j", type=int, default=os.cpu_count() or 1)
    argv = sys.argv[1:]
    extra = []
    if "--" in argv:
        k = argv.index("--")
        argv, extra = argv[:k], argv[k + 1:]
    a = ap.parse_args(argv)
    n = a.shards
    if a.cmd == "check":
        return check(n)
    shards, load = assign(test_files(), n)
    if a.cmd in ("list", "run"):
        if not a.shard or not 1 <= a.shard <= n:
            sys.exit(f"SHARD must be 1..{n}")
        files = shards[a.shard - 1]
        if a.cmd == "list":
            print("\n".join(files))
            return
        print(f"shard {a.shard}/{n}: {len(files)} files", flush=True)
        sys.exit(subprocess.call(pytest_cmd(files, extra), cwd=ROOT))
    # all: run the shards concurrently, at most -j at a time
    pending = list(range(1, n + 1))
    running, results = {}, {}
    logdir = ROOT / ".shard-logs"
    logdir.mkdir(exist_ok=True)
    while pending or running:
        while pending and len(running) < a.j:
            i = pending.pop(0)
            log = open(logdir / f"shard-{i}.log", "w")
            running[i] = (subprocess.Popen(pytest_cmd(shards[i - 1], extra), cwd=ROOT, stdout=log, stderr=subprocess.STDOUT), time.time(), log)
        time.sleep(1)
        for i in list(running):
            proc, t0, log = running[i]
            if proc.poll() is not None:
                log.close()
                results[i] = (proc.returncode, time.time() - t0)
                del running[i]
                last = (logdir / f"shard-{i}.log").read_text().strip().splitlines()[-1:]
                print(f"shard {i}/{n}: rc={proc.returncode} {results[i][1]:.0f}s  {last[0] if last else ''}", flush=True)
    bad = [i for i, (rc, _) in results.items() if rc]
    print("logs in .shard-logs/; " + ("FAILED shards: " + str(sorted(bad)) if bad else "all shards passed"))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
