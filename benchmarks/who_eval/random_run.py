"""1000 randomized who-prompts (owner direction 2026-12-02: "26 tests do not prove anything").

Random scenes: many seeds and world presets; at each, a random cast gathered at the PC's place (3 to 6 people, a role
twice when the world has one twice, some names known, some people elsewhere). Prompts and their answers come from
generate.py, written independently of runtime/who.py. Each prompt is scored two ways:
  module: what runtime/who.py reads from the line;
  engine: what the game actually did when the line was played (whom the deed reached, to whom the words went).

    python3 -m benchmarks.who_eval.random_run [--n 1000] [--engine] [--seed 0]
"""
from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter, defaultdict


def random_scene(k: int):
    """(game, cast) for scene number k: a seeded world, a random cast at the PC's place."""
    import copy
    from runtime import llm, narration as N, security, turn, worlds as W
    security.SR["turns_per_minute"] = 10 ** 9
    turn.CONFIRM_RISKY_DEFAULT = False
    rng = random.Random(f"who-scene-{k}")
    preset = sorted(W.PRESETS)[k % len(W.PRESETS)]
    brief = W.build(preset) if hasattr(W, "build") else None
    from runtime.tests.test_survival_switch import make
    g = make(f"who{k}") if brief is None else turn.Game.create(":memory:", brief, f"who{k}", llm.ScriptedProvider(N.scripted_narrator))
    E = g.state["entities"]
    here = E[g.pc]["loc"]
    from runtime import discretion as D
    w0 = g.world()
    alive = [e for e in E.values() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
             and D.adult(g.state, e["id"], w0.seed, w0.now) is True]     # adults by the game's own reader (no "age" field is stored)
    by_role = defaultdict(list)
    for e in alive:
        by_role[e.get("role")].append(e)
    pool = list(alive)
    rng.shuffle(pool)
    present = pool[:rng.randint(3, 6)]
    dup = [r for r, es in by_role.items() if len(es) > 1]
    if dup and rng.random() < 0.5:                       # a role twice among the present (two guards)
        r = rng.choice(sorted(dup, key=str))
        for e in by_role[r][:2]:
            if e not in present:
                present.append(e)
    absent = [e for e in pool if e not in present][:3]
    others = [e["id"] for e in alive if e not in present]
    elsewhere = next((x for x, v in E.items() if v.get("type") == "loc" and x != here and v.get("parent")), here)
    for e in alive:
        e["loc"] = here if e in present else (elsewhere if e["loc"] == here else e["loc"])
    known = set(g.state.setdefault("names_known", {}).setdefault(g.pc, []))
    for e in present + absent:
        if rng.random() < 0.5:
            known.add(e["id"])
    g.state["names_known"][g.pc] = sorted(known)
    roles_in_world = {(e.get("role") or "").lower() for e in E.values() if e.get("type") == "npc"}
    nonexistent = [r for r in ["drover", "baker", "smith", "fisherman", "miller", "jester", "tanner"] if r not in roles_in_world]
    cast = {"present": [{"id": e["id"], "role": e.get("role"), "name": e["name"] if e["id"] in known else None,
                         "pronoun": e.get("pronoun", "they")} for e in present],
            "absent": [{"id": e["id"], "role": e.get("role"), "name": e["name"] if e["id"] in known else None} for e in absent],
            "nonexistent_roles": nonexistent}
    return g, cast


def judge(case: dict, got: dict) -> tuple[bool, str]:
    """got: {targets, addressees, mentioned, other (bool), protected (bool)} in ids."""
    t, a, m = set(got["targets"]), set(got["addressees"]), set(got["mentioned"])
    if got.get("protected"):
        return True, "protected by the safety rules"
    if case.get("none"):
        return not (t - {"PC"}), f"targets={sorted(t)}"
    if case.get("actor") == "other":
        return bool(got["other"]) and t <= {"PC"}, f"other={got['other']} targets={sorted(t)}"
    if "target_ids" in case and t != set(case["target_ids"]):
        return False, f"targets {sorted(t)} != {sorted(case['target_ids'])}"
    if "target_any_of" in case and not (len(t) == 1 and t <= set(case["target_any_of"])):
        return False, f"targets {sorted(t)} not one of {sorted(case['target_any_of'])}"
    if "addressee_ids" in case:
        want = set(case["addressee_ids"])
        if want == {"room"}:
            if not (a <= {"room"} or len(a) == 1):
                return False, f"addressees {sorted(a)} for the room"
        elif not (want <= a or (len(want) > 1 and len(a) == 1 and a <= want)):
            return False, f"addressees {sorted(a)} != {sorted(want)}"
    if "mentioned_ids" in case and not set(case["mentioned_ids"]) <= (m | t | a) - set(case.get("addressee_ids", [])) and got.get("mode") != "engine":
        return False, f"mentioned {sorted(m)} != {sorted(case['mentioned_ids'])}"
    return True, f"t={sorted(t)} a={sorted(a)} m={sorted(m)}"


def module_who(g, line):
    from runtime import who as WHO
    w = g.world()
    r = WHO.read(line, w, g.scope(w))
    return {"targets": r.targets, "addressees": r.addressees, "mentioned": r.mentioned, "other": r.actor != "PC", "mode": "module"}


def engine_who(g, line):
    from benchmarks.who_eval import run as EV
    got = EV.engine_who(g, line)
    got["mode"] = "engine"
    return got


def main(n: int, engine: bool, seed: int, per_scene: int = 20, verbose: bool = False) -> dict:
    from benchmarks.who_eval import generate as GEN
    rows, k, t0 = [], seed, time.perf_counter()
    while len(rows) < n:
        g0, cast = random_scene(k)
        cases = GEN.generate(cast, per_scene, k)
        for c in cases:
            if len(rows) >= n:
                break
            g, cast2 = random_scene(k)                    # a fresh copy of the scene for every prompt (preludes change it)
            for p in c.get("prelude", []):
                g.play(p)
            mod_ok, mod_why = judge(c, module_who(g, c["line"]))
            row = {"id": c["id"], "cat": c.get("category"), "line": c["line"], "module": mod_ok, "module_why": mod_why}
            if engine:
                got = engine_who(g, c["line"])
                eng_ok, eng_why = judge(c, got)
                rec = got.get("recognised") or {}
                rec_ok, _ = judge(c, {"targets": rec.get("targets", []), "addressees": rec.get("addressees", []),
                                      "mentioned": rec.get("mentioned", []), "other": rec.get("actor", "PC") != "PC", "mode": "module"})
                row |= {"engine": eng_ok, "engine_why": eng_why + f" | shown: {got.get('shown', '')[:70]!r}", "recognised": rec_ok or eng_ok}
            rows.append(row)
        k += 1
    by_cat = defaultdict(Counter)
    for r in rows:
        by_cat[r["cat"]]["n"] += 1
        by_cat[r["cat"]]["module"] += r["module"]
        if engine:
            by_cat[r["cat"]]["engine"] += r["engine"]
            by_cat[r["cat"]]["recognised"] += r["recognised"]
    out = {"prompts": len(rows), "scenes": k - seed, "module_right": sum(r["module"] for r in rows),
           "secs": round(time.perf_counter() - t0)}
    if engine:
        out["engine_right"] = sum(r["engine"] for r in rows)
        out["engine_recognised"] = sum(r["recognised"] for r in rows)
    out["by_category"] = {c: dict(v) for c, v in sorted(by_cat.items(), key=str)}
    print(json.dumps(out, indent=1))
    fails = [r for r in rows if not r["module"] or (engine and not r["engine"])]
    for r in fails[:60] if verbose else fails[:25]:
        print("BAD", r["cat"], repr(r["line"]), "| module:", r["module_why"], *(["| engine:", r.get("engine_why")] if engine else []))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=1000)
    ap.add_argument("--engine", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("-v", action="store_true")
    a = ap.parse_args()
    main(a.n, a.engine, a.seed, verbose=a.v)
