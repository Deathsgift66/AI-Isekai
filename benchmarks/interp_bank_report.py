"""P0-2: play the interpretation regression bank (runtime/tests/interp_bank.py) and print accuracy by category and the
misses. Offline, deterministic, no model calls. Run from the repo root: python3 -m benchmarks.interp_bank_report [--json out.json]"""
import collections
import json
import sys

from runtime.tests import interp_bank as B


def main(argv: list[str]) -> int:
    res = [B.run(c) for c in B.CASES]
    rep = B.report(res)
    total = sum(v[0] for v in rep.values()), sum(v[1] for v in rep.values())
    for cat, (ok, n) in rep.items():
        print(f"{cat:8s} {ok:4d}/{n:<4d} {100 * ok / n:6.2f}%")
    print(f"{'all':8s} {total[0]:4d}/{total[1]:<4d} {100 * total[0] / total[1]:6.2f}%")
    print(dict(collections.Counter(r["verdict"] for r in res)))
    for r in res:
        if r["verdict"] != "correct":
            print(f"  [{r['cat']}] {r['verdict']}: {r['setup']} {r['line']!r} -> {r['kind']} {[t for t in r['tags'] if not t.startswith('ev:')]} | {r['text'][:90]}")
    if "--json" in argv:
        json.dump(res, open(argv[argv.index("--json") + 1], "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
