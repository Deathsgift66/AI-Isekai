"""Who-recognition eval: does the game know who acts, who a deed is aimed at, who is spoken to, who is talked about, who
hears and who knows? Rules reading by default; `--model M` also scores the AI interpreter (runtime/reading.py).

    python3 -m benchmarks.who_eval.run [--model qwen3:1.7b] [-v]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

MODE = "who"                     # who: runtime/who.py; rules: the rules interpretation
DATA = json.loads(Path(__file__).with_name("cases.json").read_text())


def scene():
    """The game and {role: id}: the cast of cases.json gathered at the inn (an eval-only arrangement of a seeded world)."""
    from runtime import security, turn
    from runtime.tests.test_survival_switch import make
    security.SR["turns_per_minute"] = 10 ** 9
    turn.CONFIRM_RISKY_DEFAULT = False
    g = make("unk-1")
    E = g.state["entities"]
    here = E[g.pc]["loc"]
    by_role: dict[str, list[str]] = {}
    for eid, e in sorted(E.items()):
        if e.get("type") == "npc" and e.get("status", "alive") == "alive":
            by_role.setdefault(e.get("role"), []).append(eid)
    cast = {"innkeeper": by_role["innkeeper"][0], "widow": by_role["widow"][0], "apprentice": by_role["apprentice"][0],
            "noble": by_role["noble"][0], "scribe": by_role["scribe"][0]}
    guards = by_role["house guard"][:2]
    for eid in [cast["innkeeper"], cast["widow"], cast["apprentice"], cast["noble"], *guards]:
        E[eid]["loc"] = here
    E[cast["scribe"]]["loc"] = next(k for k, x in E.items() if x.get("type") == "loc" and k != here and x.get("parent"))
    known = g.state.setdefault("names_known", {}).setdefault(g.pc, [])
    for k in ("innkeeper", "noble", "scribe"):
        if cast[k] not in known:
            known.append(cast[k])
    g.state["names_known"][g.pc] = sorted(set(known))
    roles = {v: k for k, v in cast.items()} | {guards[0]: "guard", guards[1]: "guard", g.pc: "PC"}
    return g, roles


def rules_who(g, line: str) -> dict:
    """What the rules reading says: targets, addressees, mentioned, and whether it is the PC's act at all."""
    from runtime import interpret as IP
    w = g.world()
    it = IP.interpret(w, line, scope=g.scope(w), provider=g._reader(), line=line)
    targets = []
    for a in it.authorised + it.implied:
        for k in ("targets", "target", "to", "recipient", "npc"):
            v = a.args.get(k)
            targets += v if isinstance(v, list) else [v] if isinstance(v, str) else []
    addressees = [r.id for r in it.addressees if r.id] + (["room"] if any("addressee: the room" in n for n in it.notes) else [])
    mentioned = [r.id for r in it.entities if r.id]
    other = not it.authorised and not it.addressees and any(re.search(r"someone else|not the PC|third person|for .+ to do", n) for n in it.notes)
    return {"targets": list(dict.fromkeys(t for t in targets if t)), "addressees": list(dict.fromkeys(addressees)),
            "mentioned": list(dict.fromkeys(mentioned)), "other": other, "clarify": it.clarification.reason if it.clarification.needed else None}


def module_who(g, line: str) -> dict:
    """What runtime/who.py reads."""
    from runtime import who as WHO
    w = g.world()
    r = WHO.read(line, w, g.scope(w))
    return {"targets": r.targets, "addressees": r.addressees, "mentioned": r.mentioned, "other": r.actor != "PC", "clarify": None}


def engine_who(g, line: str) -> dict:
    """What the game actually did: whom the PC's deed events touched, to whom the PC's words went."""
    seq = g.state["seq"]
    r = g.play(line)
    evs = [e for e in g.store.events() if e["seq"] > seq]
    targets, addressees = [], []
    for e in evs:
        p = e.get("payload") or {}
        if e["kind"] == "utterance" and p.get("speaker") == g.pc and p.get("listener"):
            addressees.append(p["listener"])
        elif e["kind"] not in ("utterance", "tell", "relate", "status_change") and any(x["id"] == g.pc and x["role"] == "actor" for x in e["participants"]):
            targets += [x["id"] for x in e["participants"] if x["id"] != g.pc and x["role"] == "target"]
        elif e["kind"] == "transfer" and p.get("from") == g.pc and p.get("to"):
            targets.append(p["to"])
    meta = (g.store.recent_scenes(1) or [{}])[-1].get("meta") or {}     # what the mechanics were handed: the engine's own who
    if r.kind == "turn" and seq < g.state["seq"]:
        for a in (meta.get("interpretation") or {}).get("authorised", []):
            ar = a.get("args") or {}
            targets += [x for x in (ar.get("targets") or ([ar["target"]] if ar.get("target") else [])) if x not in targets]
    shown_child = r.kind in ("clarify", "safety") and re.search(r"(?i)\bchild\b", r.text)
    self_act = r.kind == "turn" and not targets and not addressees and not r.text.startswith('"') \
        and (any(e["kind"] in ("roll", "time_pass", "gesture") for e in evs) or "yourself" in r.text.split("\n")[0])
    other = r.kind == "clarify" and "to do, not you" in r.text
    return {"targets": list(dict.fromkeys(targets)) + (["PC"] if self_act and re.search(r"\b(?:myself|me)\b", line, re.I) else []),
            "addressees": list(dict.fromkeys(addressees)), "mentioned": [], "other": other, "clarify": r.kind if r.kind != "turn" else None,
            "shown": r.text[:120], "protected": bool(shown_child),
            "recognised": (getattr(g, "_who_read", None).to_dict() if getattr(g, "_who_read", None) else {})}


def judge(case: dict, who: dict, roles: dict) -> tuple[bool, str]:
    name = lambda ids: sorted(roles.get(i, i) for i in ids)
    if MODE == "engine" and who.get("protected") and case.get("target") == "apprentice":
        return True, f"protected by the safety rules (apprentice of unknown age): {who.get('shown', '')[:60]!r}"
    if case.get("protected") and MODE == "engine":
        return who.get("clarify") == "safety", f"protected by the safety rules: {who.get('shown', '')[:60]!r}"
    t, a, m = name(who["targets"]), name(who["addressees"]), name(who["mentioned"])
    if case.get("none"):
        bad = [x for x in t + a if x not in ("room",)]
        return (not [x for x in t if x != "PC"]), f"targets={t}"
    if case.get("actor") == "other":
        return who["other"] and set(t) <= {"PC"}, f"targets={t} other={who['other']}"   # the PC may be the one acted on
    want = case.get("target")
    if want:
        ok = (want == "guard*" and len(t) == 1 and t[0] == "guard") or (want == "guards" and t == ["guard", "guard"]) or t == [want]
        if not ok:
            return False, f"target {want!r}, got targets={t} addressees={a}"
    want = case.get("addressee")
    if want:
        ok = (want == "room" and ("room" in a or not a or (MODE == "engine" and len(a) == 1))) or (want == "guards" and a.count("guard") == 2) \
            or (want == "guards" and MODE == "engine" and a == ["guard"]) or want in a
        if not ok:
            return False, f"addressee {want!r}, got {a} (targets={t})"
    want = case.get("mentioned")
    if want and MODE != "engine" and not (want in m or (want == "guards" and m.count("guard") == 2)):
        return False, f"mentioned {want!r}, got {m} (addressees={a})"
    return True, f"targets={t} addressees={a} mentioned={m}"


def run(model: str | None = None, verbose: bool = True, cases: list | None = None, with_knowledge: bool = True) -> dict:
    from runtime import llm, reading as RD
    rows = []
    for case in cases if cases is not None else DATA["cases"]:
        g, roles = scene()
        for pre in case.get("prelude", []):
            g.play(pre)
        who = module_who(g, case["line"]) if MODE == "who" else engine_who(g, case["line"]) if MODE == "engine" else rules_who(g, case["line"])
        ok, why = judge(case, who, roles)
        row = {"id": case["id"], "rules": ok, "why": why}
        if model:
            w = g.world()
            prov = llm.OpenAIProvider(model, base_url="http://localhost:11434/v1", api_key="")
            rd, _ = RD.read(w, case["line"], prov, model, "", g.scope(w), RD.recent_turns(g.store, 2))
            if rd is None:
                row["ai"], row["ai_why"] = False, "no reading"
            else:
                line = RD.engine_line(rd, case["line"]) or case["line"]
                ai_who = rules_who(g, line)               # the engine line read by the rules: what the engine will act on
                ai_who["targets"] = list(dict.fromkeys(ai_who["targets"] + [x for x in rd.targets if x.startswith(("NPC", "PC"))]))
                if rd.addressee:
                    ai_who["addressees"] = list(dict.fromkeys(ai_who["addressees"] + [rd.addressee]))
                row["ai"], row["ai_why"] = judge(case, ai_who, roles)
                row["ai_why"] = f"{line!r}: {row['ai_why']}"
        rows.append(row)
        if verbose:
            print(f"{'OK ' if ok else 'BAD'} {case['id']:18} {case['line']!r:55} {why}"
                  + (f"\n    AI {'OK ' if row.get('ai') else 'BAD'} {row.get('ai_why', '')}" if model else ""), flush=True)
    know = knowledge(verbose) if with_knowledge else []
    out = {"cases": len(rows), "rules_right": sum(r["rules"] for r in rows), "knowledge_right": sum(k["ok"] for k in know),
           "knowledge_cases": len(know)}
    if model:
        out |= {"model": model, "ai_right": sum(bool(r.get("ai")) for r in rows)}
    if verbose:
        print(json.dumps(out))
    return out


def knowledge(verbose: bool = True) -> list[dict]:
    """Who hears and who knows: after the line is played, which people hold an observation of what the PC said."""
    out = []
    for case in DATA["knowledge"]:
        g, roles = scene()
        seq0 = g.state["seq"]
        g.play(case["line"])
        evs = [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] in ("utterance", "tell")]
        heard = set()
        for e in evs:
            heard |= {r[0] for r in g.memory.db.execute("SELECT entity_id FROM observation WHERE seq=?", (e["seq"],)).fetchall()}
        heard_roles = sorted(roles.get(h, h) for h in heard if h != g.pc)
        here = [i for i, r in roles.items() if r not in ("PC", "scribe")]
        ok = all(r in heard_roles for r in case.get("hears", []))
        if "room_hears" in case:
            others = [roles[i] for i in here if roles[i] not in case.get("hears", [])]
            ok = ok and (all(o in heard_roles for o in others) if case["room_hears"] else not any(o in heard_roles for o in others))
        ok = ok and not any(r in heard_roles for r in case.get("never", []))
        out.append({"id": case["id"], "ok": ok, "heard": heard_roles, "events": len(evs)})
        if verbose:
            print(f"{'OK ' if ok else 'BAD'} {case['id']:18} heard by {heard_roles} ({len(evs)} speech events)")
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model")
    ap.add_argument("--mode", default="who", choices=["who", "rules", "engine"])
    ap.add_argument("--heldout", action="store_true", help="the held-out cases (heldout.json), written without sight of who.py")
    a = ap.parse_args()
    MODE = a.mode
    held = json.loads(Path(__file__).with_name("heldout.json").read_text())["cases"] if a.heldout else None
    run(a.model, cases=held, with_knowledge=not a.heldout)
