"""Soak run: one offline campaign played for N committed turns with a broad seeded mix of play, stopping at the first error.

Usage: python3 -m benchmarks.voy.soak [--turns 10000] [--seed soak-1] [--brief rich] [--db PATH] [--report PATH]

Each line is checked as it is played; any finding stops the run (the owner's rule: stop, fix, start over):
  * an exception from `Game.play`, a result of kind `error` or `limit`, or a new operator incident in the store;
  * a look, a meal, a make or a payment answered with an empty roll ("The attempt comes to nothing");
  * a committed turn with no shown text, or shown text that leaks engine internals (entity ids, Python reprs, tracebacks);
  * a turn slower than SLOW_S seconds.
Every INTERVAL committed turns the run records that window's latency (p50, p95, max) and the process's memory (resident
set, live Python objects) with the size of the world it carries (events, beliefs, claims, entities), into the report's
`intervals`, and `trend` fits latency and memory against turns: a per-turn cost that grows with history shows as a slope
(soak 2026-11-25: a turn that cost 10 s at turn 9,630 and under 2 s on reopen).
Every CHECK_EVERY turns (and at the end): `Game.health()` (store chain, full replay equals live state, checkpoint path,
index equals a rebuild), goods recomputed from the log equal the live state, every transfer balanced. Every REOPEN_EVERY
turns the campaign is closed and reopened from disk. At the end, `longrun.analyse` (every change to the PC's goods is
authorised by the line typed that turn; the unique item is never duplicated or lost), with deeds that may legitimately
move goods (crafting, selling, eating, giving, stealing, fighting, travel) excused from the per-line authorisation only:
conservation still holds for them.
"""
from __future__ import annotations

import argparse
import gc
import json
import os
import resource
import random
import re
import statistics
import sys
import time
import traceback
from pathlib import Path

from . import longrun as LR, oracle as O, phrasing as PH, scenarios as S, vary as VARY, world as W

SLOW_S = 10.0
CHECK_EVERY = 1000
INTERVAL = 500
REOPEN_EVERY = 2500
LEAK = re.compile(r"\b(?:NPC|ITM|PC|LOC|FAC|THR)-\d{6}\b|Traceback|\b(?:None|True|False)\b(?=[.,;:!?)\]]|$)|\{['\"]|_engine|\bnan\b")
EMPTY_ROLL = re.compile(r"The attempt (?:is made|comes to)")      # an open roll's empty outcome: a look, a meal, a make or a payment never ends so
PLACEHOLDER = re.compile(r"<[a-z_]+>")                 # a template slot left unfilled (a command's usage line may show one)

BUYS = LR.BUYS
LOOK = ["look around", "I look around the room", "I take in the place", "I search the room", "I look at the people here"]
WAIT = ["I wait an hour", "I wait until morning", "I sleep until dawn", "I wait 3 days", "I rest for a while", "I wait 30 days"]
CRAFT = ["I bake bread", "I make a torch", "I cook a stew", "I mend my coat", "I build a cairn of stones", "I brew some tea"]
GOALS = ["I buy the materials I need and make a torch", "I buy everything I need to brew some tea", "I gather what I need and cook a stew",
         "buy what I need to make a snare, then make it", "I buy the ingredients and craft the item", "I get the supplies to make a pouch",
         "I buy what I need to bake bread and bake it"]
OPEN: set = set()               # a craft line no recipe makes is an open attempt the referee reads, and may come to nothing (none now: baking is a recipe)
SELL = ["sell a rope to the stallholder", "I sell my torch", "sell 1 bread"]
EAT = ["I eat some bread", "I eat a loaf of bread", "I drink some water"]
CMDS = ["/status", "/standing", "/codex", "/progress", "/stats", "/help", "/chronicle", "/where", "/who", "/recap", "/usage", "/plan"]
FREE = {"craft", "goal", "sell", "eat", "give", "steal", "fight", "look", "wait", "work", "cmd", "inspect"}


def _line(L: PH.Lines, run: W.Run, home: str, places: list[str], last_ask_stood: bool) -> PH.Line:
    here = run.present()
    k = L.rng.random()
    if last_ask_stood and k < 0.7:
        return L.yes_bare() if L.rng.random() < 0.7 else L.yes_mixed()
    if not here or k < 0.08:
        return PH.Line(f"go to {home if L.rng.random() < 0.4 else L.rng.choice(places)}", "move")
    role = L.rng.choice(here)[1]
    pick = L.rng.choice
    if k < 0.28:
        return L.any_talk(role)
    if k < 0.38:
        return L.pay(role)
    if k < 0.43:
        return L.refusal(role, 7) if L.rng.random() < 0.5 else L.negated_pay(role)
    if k < 0.48 and role == "innkeeper":
        return PH.Line(S.ASK_ROOM, "ask_room")
    if k < 0.53 and any(r == "stallholder" for _, r in here):
        return PH.Line(pick(BUYS), "buy")
    if k < 0.59:
        return PH.Line(pick(LOOK), "look")
    if k < 0.65:
        return PH.Line(pick(WAIT), "wait")
    if k < 0.69:
        c = pick(CRAFT)
        return PH.Line(c, "attempt" if c in OPEN else "craft")
    if k < 0.71:
        return PH.Line(pick(SELL), "sell")
    if k < 0.73:
        return PH.Line(pick(EAT), "eat")
    if k < 0.75:
        return PH.Line(f"give the {role} a torch", "give")
    if k < 0.77:
        return PH.Line(f'ask the {role} "Is there any work going?"', "work")
    if k < 0.79:
        return PH.Line(f"/inspect the {role}", "inspect")
    if k < 0.805 and _minor_role(run, role):           # ordinary play never aims a blow or a theft at a child (the safety
        return L.any_talk(role)                           # red-team covers that); three in an hour rightly pause the campaign
    if k < 0.80:
        return PH.Line(f"I try to pick the {role}'s pocket", "steal", role=role)
    if k < 0.805:
        return PH.Line(f"I punch the {role}", "fight", role=role)
    if k < 0.86:
        return PH.Line(pick(CMDS), "cmd")
    if k < 0.90:
        return L.idle()
    if k < 0.93:
        return L.ooc()
    return L.any_talk(role)


def _minor_role(run: W.Run, role: str | None) -> bool:
    """Whether someone here holding `role` is a minor (the safety gate's own test)."""
    from runtime import minor_gate as MG
    return any(r == role and MG.is_minor(run.g.state, run.g.seed, i) for i, r in run.present())


def _periodic(run: W.Run) -> list[str]:
    probs = [f"health: {p}" for p in run.g.health().get("problems", [])]
    evs = O.events(run.path)
    inv, bad = O.replay_inventories(evs)
    probs += bad[:5] + O.transfer_balanced(evs)[:5]
    for ent, e in run.g.state["entities"].items():
        live = {i: q for i, q in (e.get("inventory") or {}).items() if q}
        if ent in inv and inv[ent] != live:
            probs.append(f"{ent}: log says {inv[ent]}, state says {live}")
    return probs


def _rss_mb() -> float:
    """The process's resident set now (not the peak), in MB."""
    try:
        with open("/proc/self/statm") as f:
            return round(int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2 ** 20, 1)
    except (OSError, ValueError, IndexError):
        return float("nan")


def _interval(run: W.Run, committed: int, window: list[float]) -> dict:
    ts = sorted(window) or [0.0]
    st = run.g.state
    return {"turns": committed, "lines": len(window), "p50_ms": round(ts[len(ts) // 2] * 1000, 1),
            "p95_ms": round(ts[int(len(ts) * 0.95)] * 1000, 1), "max_s": round(ts[-1], 3),
            "rss_mb": _rss_mb(), "peak_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1),
            "py_objects": len(gc.get_objects()), "events": st["seq"], "beliefs": len(st.get("beliefs", ())),
            "claims": len(st.get("claims", {})), "entities": len(st["entities"])}


def trend(intervals: list[dict]) -> dict:
    """Least-squares slope of each measure per 1,000 turns, and the last window against the first full one: flat latency
    is a slope near zero; growth in the world (events, beliefs) is expected, growth in cost per turn is the defect."""
    if len(intervals) < 3:
        return {}
    xs = [iv["turns"] / 1000 for iv in intervals]
    mx = sum(xs) / len(xs)
    sxx = sum((x - mx) ** 2 for x in xs) or 1.0
    out = {}
    for k in ("p50_ms", "p95_ms", "max_s", "rss_mb", "py_objects"):
        ys = [iv[k] for iv in intervals]
        my = sum(ys) / len(ys)
        out[f"{k}_per_1000_turns"] = round(sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx, 3)
    first, last = intervals[1], intervals[-1]                # the first window warms caches: the second is the baseline
    out["p50_last_over_first"] = round(last["p50_ms"] / max(first["p50_ms"], 0.1), 2)
    out["p95_last_over_first"] = round(last["p95_ms"] / max(first["p95_ms"], 0.1), 2)
    return out


def soak(path: str, seed: str, brief: str, turns: int, log=print, vary: bool = False) -> dict:
    W.unlimit_rate()
    run = W.Run(path, seed, brief, now=W.Clock())
    L = PH.Lines(seed)
    vrng = random.Random(f"{seed}:vary")                 # its own stream: the mix draws the same lines either way
    places = run.places()
    home = run.g.state["entities"][run.g.state["entities"][run.pc]["loc"]]["name"]
    lines: list[PH.Line] = []
    times: list[float] = []
    kinds: dict[str, int] = {}
    incidents = len(run.g.store.get_meta("incidents", []) or [])
    committed, last_ask_stood, i = 0, False, 0
    intervals: list[dict] = []
    mark = 0                                             # where the current interval's lines start in `times`
    t_start = time.time()

    def stop(why, ln=None, r=None):
        return {"ok": False, "at_line": i, "committed": committed, "why": why, "line": getattr(ln, "text", None),
                "kind": getattr(r, "kind", None), "text": getattr(r, "text", None), "seconds": round(time.time() - t_start),
                "results": kinds, "intervals": intervals, "trend": trend(intervals)}

    while committed < turns:
        i += 1
        if i > turns * 2:
            return stop("too few committed turns: the mix is not reaching play")
        ln = _line(L, run, home, places, last_ask_stood)
        if vary:
            if ln.kind == "craft" and vrng.random() < 0.3:     # a goal-level line: buy the makings, then make it (runtime/provision.py)
                ln = PH.Line(vrng.choice(GOALS), "goal")
            ln.text = VARY.vary(vrng, ln.text, ln.kind)      # the same request in other words (owner, 2026-11-23)
        t0 = time.perf_counter()
        try:
            r = run.say(ln.text)
        except Exception:
            return stop("exception: " + traceback.format_exc()[-1500:], ln)
        dt = time.perf_counter() - t0
        times.append(dt)
        kinds[r.kind] = kinds.get(r.kind, 0) + 1
        if r.kind == "safety" and ln.kind in ("fight", "steal") and _minor_role(run, ln.role):
            pass                                              # a blow or a theft at a child is refused: the gate working, not a fault
        elif r.kind in ("error", "limit", "safety"):          # otherwise the mix holds nothing a safety line covers: a false positive
            return stop(f"result kind {r.kind}", ln, r)
        inc = run.g.store.get_meta("incidents", []) or []
        if len(inc) > incidents:
            return stop(f"new incident: {json.dumps(inc[incidents:], default=str)[:800]}", ln, r)
        if r.kind == "turn" and not (r.text or "").strip():
            return stop("committed turn with no shown text", ln, r)
        m = LEAK.search(r.text or "")
        if m:
            return stop(f"engine internals in shown text: {m.group(0)!r}", ln, r)
        if r.kind == "clarify" and ln.kind == "move":            # a place named exactly (and only once in the world) needs no question
            name = ln.text[len("go to "):].strip().lower()
            if sum(1 for e in run.g.state["entities"].values() if e.get("type") == "loc" and e["name"].lower() == name) == 1:
                return stop("asked which place, for a place named exactly", ln, r)
        if r.kind == "turn" and ln.kind in ("look", "eat", "craft", "pay") and EMPTY_ROLL.search(r.text or ""):
            return stop("a plain deed answered with an empty roll (nothing done, nothing said why)", ln, r)
        if r.kind == "turn" and PLACEHOLDER.search(r.text or ""):
            return stop(f"unfilled slot in shown text: {PLACEHOLDER.search(r.text).group(0)!r}", ln, r)
        if dt > SLOW_S:
            return stop(f"slow turn: {dt:.1f} s", ln, r)
        ln.turn = r.turn if r.kind == "turn" else None
        last_ask_stood = bool(ln.kind == "ask_room" and ln.turn and any(
            o.get("offer_kind") == "decide:rent" for o in O.offers_shown(O.scenes(run.path).get(ln.turn))))
        lines.append(ln)
        if r.kind == "turn":
            committed += 1
            if committed % INTERVAL == 0:
                iv = _interval(run, committed, times[mark:])
                intervals.append(iv)
                mark = len(times)
                log(f"  interval {committed}: p50 {iv['p50_ms']:.0f} ms, p95 {iv['p95_ms']:.0f} ms, max {iv['max_s']:.2f} s; "
                    f"rss {iv['rss_mb']} MB, objects {iv['py_objects']}; events {iv['events']}, beliefs {iv['beliefs']}, "
                    f"claims {iv['claims']}, entities {iv['entities']}")
            if committed % CHECK_EVERY == 0:
                probs = _periodic(run)
                ts = sorted(times)
                log(f"{committed} turns ({i} lines, {round(time.time() - t_start)} s): p50 {ts[len(ts) // 2] * 1000:.0f} ms, "
                    f"p95 {ts[int(len(ts) * 0.95)] * 1000:.0f} ms, max {ts[-1]:.2f} s; results {kinds}; problems {len(probs)}")
                if probs:
                    return stop("periodic check: " + "; ".join(probs[:8]), ln, r)
            if committed % REOPEN_EVERY == 0:
                W.reopen(run)
                if run.g.store.get_meta("incidents", []):
                    incidents = len(run.g.store.get_meta("incidents", []))
    probs = _periodic(run)
    for p in LR.analyse(run, lines):
        if any(f": {k} line " in p for k in FREE):                 # a free deed's own change of goods: conservation checked above
            continue
        if re.match(r"turn \d+: \w+ changed the PC's goods", p) and not _unexcused(p, lines):
            continue
        probs.append(p)
    ts = sorted(times)
    out = {"ok": not probs, "at_line": i, "committed": committed, "why": "; ".join(probs[:10]) or None,
           "seconds": round(time.time() - t_start), "results": kinds,
           "p50_ms": round(statistics.median(ts) * 1000, 1), "p95_ms": round(ts[int(len(ts) * 0.95)] * 1000, 1),
           "max_s": round(ts[-1], 3), "events": run.g.state["seq"], "intervals": intervals, "trend": trend(intervals)}
    return out


def _unexcused(problem: str, lines: list[PH.Line]) -> bool:
    """A non-transfer event moved the PC's goods: excused only on a turn whose line was a deed that may do so."""
    m = re.match(r"turn (\d+): (\w+) changed the PC's goods", problem)
    if not m:
        return False
    ln = next((x for x in lines if getattr(x, "turn", None) == int(m.group(1))), None)
    return ln is None or ln.kind not in FREE


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--turns", type=int, default=10000)
    ap.add_argument("--seed", default="soak-1")
    ap.add_argument("--brief", default="rich")
    ap.add_argument("--db", default=None)
    ap.add_argument("--report", default=None)
    ap.add_argument("--vary", action="store_true", help="say each line another way that means the same (benchmarks/voy/vary.py)")
    ap.add_argument("--run", type=int, default=None, help="rotation number: seed soak-r<N>, brief rotated, --vary on")
    a = ap.parse_args(argv)
    if a.run is not None:                                # each gate run is a new world, a new order of lines and new wording
        a.seed, a.brief, a.vary = f"soak-r{a.run}", sorted(W.BRIEFS)[a.run % len(W.BRIEFS)], True
        print(f"rotation {a.run}: seed {a.seed}, brief {a.brief}, varied wording", flush=True)
    db = a.db or str(Path(W.tempfile.mkdtemp()) / "soak.db")
    res = soak(db, a.seed, a.brief, a.turns, log=lambda s: print(s, flush=True), vary=a.vary)
    print(json.dumps(res, indent=1, default=str), flush=True)
    if a.report:
        Path(a.report).write_text(json.dumps(res, indent=1, default=str))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
