"""Outcome harness (batch AG3): does every major action category produce mechanically meaningful outcomes?

Plays one scripted outcome player per category (benchmarks/quality/players.py CATEGORIES) over several seeds against the
real engine with the offline scripted narrator (no key, no network, no cost), and reports per category the measures and
gate verdicts of docs/proposals/meaningful_outcomes_v1.md, read from the event log (benchmarks/quality/outcomes.py).
Combat and magic are reported as pending: their gates are defined and block their own build stages.

    python3 -m benchmarks.quality.run_outcomes --out /tmp/oh                         # default: 4 seeds x 5 categories x 70 turns
    python3 -m benchmarks.quality.run_outcomes --seeds o1,o2 --categories exploration --turns 40 --out /tmp/oh
    python3 -m benchmarks.quality.run_outcomes --compare before.json after.json      # gate table, before and after

Output (in --out): outcome_report.json (no timestamps: byte-identical for the same code, seeds and turns) and
outcome_report.md (the gate table). A proxy can fail a build; it cannot pass quality on its own.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.quality import outcomes as OC  # noqa: E402
from benchmarks.quality import players as PL  # noqa: E402
from benchmarks.quality.run_quality import commit_id  # noqa: E402

LABEL = "offline outcome proxy (scripted players, scripted template narrator): measured from the event log, not a quality score"
DEFAULT_SEEDS = ("o1", "o2", "o3", "o4", "o5", "o6")
TURNS = 70
PENDING = ("combat", "magic")
GATE_ROWS = [("sample", "adjudicated acts"), ("effect_rate", "typed persistent effect"), ("failure_marks", "failures that leave a mark"),
             ("used_or_referenced", "later used or referenced"), ("used", "later used (event log)"), ("distinct_types", "distinct effect types"),
             ("reversal", "effects that silently vanish"), ("median_turns_to_first", "median turns to first use")]


def run(seeds, categories, turns: int, save_dir: Path | None = None) -> dict:
    from benchmarks.quality import session as SS
    cfg = OC.config()
    rows, sessions = [], []
    for cat in categories:
        for seed in seeds:
            sess = SS.play_session(seed, cat, turns)
            if save_dir:
                save_dir.mkdir(parents=True, exist_ok=True)
                (save_dir / f"{cat}.{seed}.json").write_text(json.dumps(sess, sort_keys=True))
            r = OC.analyse(sess, cfg)
            rows += [dict(x, seed=seed) for x in r]
            sessions.append({"category": cat, "seed": seed, "turns": len(sess["turns"]), "acts": len(r)})
    cats = {c: OC.summarise(rows, c, cfg) for c in categories}
    for c in PENDING:
        g = OC.gates_for(cfg, c)
        cats[c] = {"status": "pending", "blocks": g.get("blocks"), "gates_defined": {k: v for k, v in g.items() if k not in ("status", "blocks")}}
    return {"label": LABEL, "outcome_version": OC.OUTCOME_VERSION, "commit": commit_id(), "seeds": list(seeds), "turns": turns,
            "categories": cats, "sessions": sessions,
            "not_used": [{k: r[k] for k in ("category", "seed", "i", "input", "band", "types")} for r in rows
                         if r["adjudicated"] and r["effects"] and not (r["used"] or r["referenced"])][:60],
            "no_effect": [{k: r[k] for k in ("category", "seed", "i", "input", "band")} for r in rows if r["adjudicated"] and not r["effects"]][:120],
            "misread": [{k: r[k] for k in ("category", "seed", "i", "input")} for r in rows if r["misread"]][:60]}


def _fmt(v) -> str:
    if isinstance(v, dict) and "rate" in v:
        if v["rate"] is None:
            return "n/a (0)"
        lo, hi = v["wilson95"]
        return f"{v['rate']:.3f} [{lo:.2f}, {hi:.2f}] ({v['k']}/{v['n']})"
    if isinstance(v, float):
        return f"{v:.1f}"
    return "n/a" if v is None else str(v)


def to_markdown(rep: dict) -> str:
    L = [f"# Outcome gates (commit {rep['commit']})", "", f"**{rep['label']}.**", "",
         f"Seeds {', '.join(rep['seeds'])}; {rep['turns']} turns per session. Rates: point estimate, Wilson 95% interval, k/n. "
         "A gate passes when the point estimate and the lower bound both clear the threshold.", ""]
    for cat, m in rep["categories"].items():
        if m.get("status") == "pending":
            L += [f"## {cat}: PENDING (blocks {m['blocks']})", "",
                  "Gates defined (docs/proposals/meaningful_outcomes_v1.md); nothing to measure until the system exists.", ""]
            continue
        L += [f"## {cat}: {m['status'].upper()}", "", "| Gate | Measured | Threshold | Pass |", "|---|---|---|---|"]
        for key, label in GATE_ROWS:
            g = m["gates"].get(key)
            if g is None:
                L.append(f"| {label} | {_fmt(m.get(key)) if key in m else 'n/a'} | not gated | - |")
                continue
            L.append(f"| {label} | {_fmt(g['value'])} | {g['threshold']} | {'yes' if g['pass'] else 'NO'} |")
        L += ["", f"Attempted {m['attempted']}; not adjudicated as this category: {m['misread']} misread by interpretation (taken as talk), "
              f"{m['unresolved']} open attempts the offline placeholder answered (need the referee model).",
              f"Bands {m['bands']}; used by {m['used_how']}; referenced {_fmt(m['referenced'])}; observable in the act's own turn "
              f"{_fmt(m['observable_now'])}.", f"Effect types: {', '.join(m['types']) or 'none'}.",
              "By family (adjudicated acts with an effect): " + "; ".join(f"{f} {_fmt(r)}" for f, r in m["by_family"].items()) + ".", ""]
    return "\n".join(L) + "\n"


def compare(a: dict, b: dict) -> str:
    L = ["| Category | Gate | Before | After | Threshold | Pass after |", "|---|---|---|---|---|---|"]
    for cat, mb in b["categories"].items():
        if mb.get("status") == "pending":
            L.append(f"| {cat} | all | pending | pending | defined | blocks {mb['blocks']} |")
            continue
        ma = a["categories"].get(cat, {})
        for key, label in GATE_ROWS:
            gb, ga = mb["gates"].get(key), (ma.get("gates") or {}).get(key)
            if gb is None:
                continue
            L.append(f"| {cat} | {label} | {_fmt(ga['value']) if ga else 'n/a'} | {_fmt(gb['value'])} | {gb['threshold']} | {'yes' if gb['pass'] else 'NO'} |")
    return "\n".join(L) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seeds", default=",".join(DEFAULT_SEEDS))
    ap.add_argument("--categories", default="all")
    ap.add_argument("--turns", type=int, default=TURNS)
    ap.add_argument("--out", default="outcome_out")
    ap.add_argument("--save-sessions", action="store_true")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    a = ap.parse_args(argv)
    if a.compare:
        print(compare(*[json.loads(Path(p).read_text()) for p in a.compare]))
        return 0
    cats = list(PL.CATEGORIES) if a.categories == "all" else a.categories.split(",")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rep = run(a.seeds.split(","), cats, a.turns, out / "sessions" if a.save_sessions else None)
    (out / "outcome_report.json").write_text(json.dumps(rep, indent=1, sort_keys=True) + "\n")
    md = to_markdown(rep)
    (out / "outcome_report.md").write_text(md)
    print(md)
    return 0


if __name__ == "__main__":
    sys.exit(main())
