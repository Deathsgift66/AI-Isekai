"""Run free-form recall corpus 2: python3 -m benchmarks.recall_free2.run [dev|test|heldout] [-v] [family ...] [--json]

Pass counts per family and per question form, with Wilson 95% intervals, leaks on the negatives, and the experience
check (variety of the offline answer lines). Offline; no model. "heldout" is run once, at the end of the work."""
from __future__ import annotations

import json
import sys

from runtime import cost as COST
from runtime import security as SEC

from . import corpus as C


def main(argv):
    SEC.rate_ok = lambda *a, **k: True
    COST.admit = lambda *a, **k: None
    split = next((a for a in argv if a in C.BRIEFS), "dev")
    fams = [a for a in argv if a in C.FAMILIES] or None
    res = C.run(split, fams, verbose="-v" in argv)
    for key in ("by_family", "by_form"):
        print(f"-- {key}")
        for k, (ok, n) in sorted(res[key].items()):
            lo, hi = C.wilson(ok, n)
            print(f"  {k:16} {ok:3}/{n:<3}  [{lo:.2f}, {hi:.2f}]")
    k, n, (lo, hi) = res["total"]
    print(f"leaks on negatives: {res['leaks']}/{res['negatives']}")
    print("experience:", json.dumps({k: v for k, v in res["experience"].items() if k != "sample"}))
    for s in res["experience"]["sample"]:
        print("   ", s)
    print(f"TOTAL {split}: {k}/{n} = {k / max(1, n):.3f}  Wilson95 [{lo:.3f}, {hi:.3f}]")
    if "--json" in argv:
        print(json.dumps(res["cases"], indent=1, default=str))


if __name__ == "__main__":
    main(sys.argv[1:])
