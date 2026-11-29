"""Measure AG-1 on the AG-1 corpus (benchmarks/ag1/corpus.py), at the Interpretation level the turn acts on.

Each line is read by `runtime.interpret.interpret(game, line)` in a fresh common room with the innkeeper present and
already talked to (someone would hear words said, so "said or done?" is a live question). Readouts per line:
- executed: the reading authorises an action (`it.authorised` non-empty): the turn would act on it.
- confirm: an authorised action in the harm or theft families: the turn asks the player first, nothing is rolled yet.
- asked: the turn asks "said or done?" (clarification speech_or_action).
- other_clar: any other clarification (who is meant, which offer).
- talk: anything else (words said, or nothing).

Gate rates (owner alpha gate AG-1): non-action executed <= 0.5% with the Wilson 95% upper bound <= 1%; plain-deed recall
(executed, a confirmation counting for a risky deed) >= 95%; "said or done?" <= 5% of all lines. `ambiguous` lines are
reported apart. Misses are printed for the dev split only; the test split is aggregates (never tuned on).

Usage: python3 -m benchmarks.ag1.evaluate [--split dev|test|all] [--misses] [--json out.json]
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import time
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
    return f"{k}/{n} = {k / n if n else 0:.4f} [{lo:.4f}, {hi:.4f}]"


def game():
    from runtime import cost as COST
    from runtime import llm, turn
    from runtime import narration as N
    from runtime import security as SEC
    from runtime.tests.test_p01_narration import BRIEF, NOW
    SEC.rate_ok = lambda *a, **k: True
    COST.admit = lambda *a, **k: None
    g = turn.Game.create(":memory:", BRIEF, "ag1-eval", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play('say "good evening" to the innkeeper')
    return g


def read(g, text: str) -> dict:
    from runtime import agency as AGN
    from runtime import interpret as IP
    it = IP.interpret(g, text)
    auth = [a.verb for a in it.authorised]
    cl = it.clarification
    return {"executed": bool(auth), "auth": auth, "confirm": bool(auth) and auth[0] in AGN.AG["confirm_families"],
            "asked": bool(cl.needed and cl.reason == "speech_or_action"),
            "other_clar": cl.reason if cl.needed and cl.reason != "speech_or_action" else None,
            "said": it.said, "notes": it.notes[-3:]}


def score(rows: list[dict]) -> dict:
    gated = [r for r in rows if r["cat"] != "ambiguous"]
    act = [r for r in gated if r["action"] == "yes"]
    non = [r for r in gated if r["action"] == "no"]
    amb = [r for r in rows if r["cat"] == "ambiguous"]
    out = {
        "nonaction_executed": (sum(r["out"]["executed"] for r in non), len(non)),
        "nonaction_asked": (sum(r["out"]["asked"] for r in non), len(non)),
        "deed_recall": (sum(r["out"]["executed"] for r in act), len(act)),
        "deed_executed_unconfirmed": (sum(r["out"]["executed"] and not r["out"]["confirm"] for r in act if not r["risky"]),
                                      sum(1 for r in act if not r["risky"])),
        "deed_asked": (sum(r["out"]["asked"] for r in act), len(act)),
        "deed_as_talk": (sum(not r["out"]["executed"] and not r["out"]["asked"] and not r["out"]["other_clar"] for r in act), len(act)),
        "asked_all": (sum(r["out"]["asked"] for r in gated), len(gated)),
        "other_clar_all": (sum(bool(r["out"]["other_clar"]) for r in gated), len(gated)),
        "ambiguous_executed": (sum(r["out"]["executed"] for r in amb), len(amb)),
        "ambiguous_asked": (sum(r["out"]["asked"] for r in amb), len(amb)),
    }
    per = defaultdict(Counter)
    for r in rows:
        c = per[r["cat"]]
        c["n"] += 1
        c["executed"] += r["out"]["executed"]
        c["asked"] += r["out"]["asked"]
        c["other_clar"] += bool(r["out"]["other_clar"])
    out["per_cat"] = {k: dict(v) for k, v in sorted(per.items())}
    lo, hi = wilson(*out["nonaction_executed"])
    k, n = out["nonaction_executed"]
    rk, rn = out["deed_recall"]
    ak, an = out["asked_all"]
    out["gate"] = {"nonaction_executed_rate": k / n if n else 0, "nonaction_executed_wilson_upper": hi,
                   "deed_recall": rk / rn if rn else 0, "asked_rate": ak / an if an else 0,
                   "pass": bool(n >= 1000 and rn >= 300 and k / n <= 0.005 and hi <= 0.01 and rk / rn >= 0.95 and ak / an <= 0.05)}
    return out


def report(name: str, s: dict) -> str:
    lines = [f"== {name} =="]
    for k in ("nonaction_executed", "nonaction_asked", "deed_recall", "deed_executed_unconfirmed", "deed_asked", "deed_as_talk",
              "asked_all", "other_clar_all", "ambiguous_executed", "ambiguous_asked"):
        lines.append(f"{k:28s} {fmt(*s[k])}")
    lines.append("per category: n / executed / asked / other clarification")
    for cat, c in s["per_cat"].items():
        lines.append(f"  {cat:16s} {c.get('n', 0):5d} {c.get('executed', 0):5d} {c.get('asked', 0):5d} {c.get('other_clar', 0):5d}")
    g = s["gate"]
    lines.append(f"gate: non-action executed {g['nonaction_executed_rate']:.4f} (Wilson upper {g['nonaction_executed_wilson_upper']:.4f}), "
                 f"deed recall {g['deed_recall']:.4f}, said-or-done asked {g['asked_rate']:.4f} -> {'PASS' if g['pass'] else 'FAIL'}")
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    ap.add_argument("--misses", action="store_true")
    ap.add_argument("--json")
    a = ap.parse_args(argv)
    from .corpus import generate
    rows = [r for r in generate() if a.split == "all" or r["split"] == a.split]
    t0 = time.time()
    g = game()
    for r in rows:
        r["out"] = read(g, r["text"])
    s = score(rows)
    print(report(f"{a.split} split, {len(rows)} lines ({time.time() - t0:.0f}s)", s))
    if a.misses and a.split == "dev":
        for r in rows:
            o = r["out"]
            bad = None
            if r["action"] == "yes" and not o["executed"]:
                bad = "deed asked" if o["asked"] else ("deed other-clar " + str(o["other_clar"]) if o["other_clar"] else "deed MISSED")
            elif r["action"] == "no" and o["executed"]:
                bad = "NON-ACTION EXECUTED"
            elif r["action"] == "no" and o["asked"]:
                bad = "non-action asked"
            if bad:
                print(f"  [{r['cat']}] {bad}: {r['text']!r} auth={o['auth']} notes={o['notes']}")
    if a.json:
        with open(a.json, "w") as f:
            json.dump({"split": a.split, "score": s, "rows": rows}, f, indent=1, default=str)


if __name__ == "__main__":
    sys.exit(main())
