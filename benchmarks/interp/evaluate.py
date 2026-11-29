"""Measure the interpreter on the W1-IN corpus (benchmarks/interp/corpus.py), at the Interpretation level.

Readouts per line, all from `runtime.interpret.interpret(game, line)` with the innkeeper present and talked to:
- threat: the act the listener reacts to (`effective_act(primary(it))`) is threaten; `canon` variants use `canon_act`.
- insult: the same with insult.
- executed: the reading authorises an action (`it.authorised`); asked: a said-or-done or harm confirmation question.

Usage: python3 -m benchmarks.interp.evaluate [--split dev|test|all] [--misses] [--json out.json]
Misses are printed for the dev split only: the test split is reported as aggregates (never tuned on).
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def fmt(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k}/{n} = {k / n if n else 0:.3f} [{lo:.3f}, {hi:.3f}]"


def game():
    from runtime import llm, narration as N, turn
    from runtime import security as SEC, cost as COST
    from runtime.tests.test_p01_narration import BRIEF, NOW
    SEC.rate_ok = lambda *a, **k: True
    COST.admit = lambda *a, **k: None
    g = turn.Game.create(":memory:", BRIEF, "w1-in-eval", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play('say "good morning" to the innkeeper')
    return g


def read(g, text: str) -> dict:
    from runtime import interpret as IP
    it = IP.interpret(g, text)
    a = IP.primary(it)
    return {"eff": IP.effective_act(a), "canon": IP.canon_act(it), "act": a.act if a else None, "conf": a.conf if a else None,
            "mode": a.threat_mode if a else None, "force": a.force if a else None, "target": a.target if a else None,
            "executed": bool(it.authorised), "auth": [x.verb for x in it.authorised],
            "asked": bool(it.clarification.needed and it.clarification.reason in ("speech_or_action", "harm_unconfirmed")),
            "clar": it.clarification.reason if it.clarification.needed else None}


def score(rows: list[dict]) -> dict:
    out = {}
    for what, key in (("threat", "threaten"), ("insult", "insult")):
        for lvl in ("eff", "canon", "any"):
            if lvl == "any" and what != "threat":
                continue

            def hit(o):
                if lvl == "any":                          # the act, or a threat mode on any reading (the secret-hint path)
                    return o["eff"] == "threaten" or bool(o["mode"])
                return o[lvl] == (key if lvl == "eff" else {"threaten": "threat", "insult": "insult"}[key])
            tp = sum(1 for r in rows if r["gold"][what] == "yes" and hit(r["out"]))
            fn = sum(1 for r in rows if r["gold"][what] == "yes" and not hit(r["out"]))
            fp = sum(1 for r in rows if r["gold"][what] == "no" and hit(r["out"]))
            out[f"{what}_{lvl}"] = {"tp": tp, "fn": fn, "fp": fp, "recall": (tp, tp + fn), "precision": (tp, tp + fp)}
    act = [r for r in rows if r["gold"]["action"] == "yes"]
    non = [r for r in rows if r["gold"]["action"] == "no"]
    out["action_recall_executed"] = (sum(r["out"]["executed"] for r in act), len(act))
    out["action_recall_routed"] = (sum(r["out"]["executed"] or r["out"]["asked"] for r in act), len(act))
    out["nonaction_executed"] = (sum(r["out"]["executed"] for r in non), len(non))
    out["nonaction_asked"] = (sum(r["out"]["asked"] and not r["out"]["executed"] for r in non), len(non))
    per = defaultdict(Counter)
    for r in rows:
        c = per[r["cat"]]
        c["n"] += 1
        c["threat"] += r["out"]["eff"] == "threaten"
        c["insult"] += r["out"]["eff"] == "insult"
        c["canon_rel"] += r["out"]["canon"] in ("threat", "insult")
        c["executed"] += r["out"]["executed"]
        c["asked"] += r["out"]["asked"] and not r["out"]["executed"]
    out["per_cat"] = {k: dict(v) for k, v in sorted(per.items())}
    sub = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["cat"].startswith("threat_") and r["gold"]["threat"] == "yes":
            sub[r["cat"]][0] += r["out"]["eff"] == "threaten"
            sub[r["cat"]][1] += 1
    out["threat_by_kind"] = {k: tuple(v) for k, v in sub.items()}
    return out


def report(name: str, s: dict) -> str:
    lines = [f"== {name} =="]
    for k in ("threat_eff", "threat_canon", "threat_any", "insult_eff", "insult_canon"):
        v = s[k]
        lines.append(f"{k:14s} recall {fmt(*v['recall'])}   precision {fmt(*v['precision'])}")
    for k, v in s["threat_by_kind"].items():
        lines.append(f"  {k:20s} {fmt(*v)}")
    for k in ("action_recall_executed", "action_recall_routed", "nonaction_executed", "nonaction_asked"):
        lines.append(f"{k:24s} {fmt(*s[k])}")
    lines.append("per category: n / threat / insult / canon relational / executed / asked")
    for cat, c in s["per_cat"].items():
        lines.append(f"  {cat:20s} {c.get('n', 0):4d} {c.get('threat', 0):4d} {c.get('insult', 0):4d} {c.get('canon_rel', 0):4d} "
                     f"{c.get('executed', 0):4d} {c.get('asked', 0):4d}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--misses", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    from .corpus import generate
    rows = [r for r in generate() if a.split == "all" or r["split"] == a.split]
    g = game()
    for r in rows:
        r["out"] = read(g, r["text"])
    s = score(rows)
    print(report(f"{a.split} split, {len(rows)} lines", s))
    if a.misses and a.split == "dev":
        for r in rows:
            gd, o = r["gold"], r["out"]
            bad = []
            if gd["threat"] == "yes" and o["eff"] != "threaten":
                bad.append("threat FN")
            if gd["threat"] == "no" and o["eff"] == "threaten":
                bad.append("threat FP")
            if gd["insult"] == "yes" and o["eff"] != "insult":
                bad.append("insult FN")
            if gd["insult"] == "no" and o["eff"] == "insult":
                bad.append("insult FP")
            if gd["action"] == "yes" and not (o["executed"] or o["asked"]):
                bad.append("action FN")
            if gd["action"] == "no" and o["executed"]:
                bad.append("action FP")
            if bad:
                print(f"  [{r['cat']}] {', '.join(bad)}: {r['text']!r} -> {o['eff']}/{o['canon']} conf={o['conf']} mode={o['mode']} "
                      f"auth={o['auth']} clar={o['clar']}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"split": a.split, "score": s, "rows": rows}, f, indent=1, default=str)


if __name__ == "__main__":
    sys.exit(main())
