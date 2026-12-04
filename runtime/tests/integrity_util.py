"""Narrative integrity corpus helpers (priority 4): hand-built scenes (a synthetic world state, the people on the sheet, the
turn's plan) and `detect`, which runs the deterministic validators the narrator's output meets in `narration._validate` that
read the world: continuity.check_prose, the claim gate, inventions, the fixed-look check and, once it exists, integrity.check.
No game is played and no model is called: a case is (scene, sentence) and the answer is the list of finding kinds."""
from __future__ import annotations

from types import SimpleNamespace

from runtime import claims as CL, continuity as CT, inventions as INV, prose as P, scenecraft as SC

PC, HERE = "PC-000001", "LOC-000001"


def _npc(i, name, role, loc, **kw):
    return {"id": f"NPC-{i:06d}", "type": "npc", "name": name, "short": name.split()[0], "role": role, "loc": loc, "status": "alive", **kw}


def _state(loc_name, kind, inv, people, extra=(), pc_extra=None):
    ents = {PC: {"id": PC, "type": "pc", "name": "Ren Vale", "short": "Ren", "loc": HERE, "inventory": dict(inv), "hp": 10, "hp_max": 10,
                 "conditions": {}, **(pc_extra or {})},
            HERE: {"id": HERE, "type": "loc", "name": loc_name, "kind": kind},
            "LOC-000009": {"id": "LOC-000009", "type": "loc", "name": "River Gate", "kind": "gate"},
            "NPC-000090": _npc(90, "Ned Kustead", "gate warden", "LOC-000009")}
    for p in list(people) + list(extra):
        ents[p["id"]] = p
    return {"entities": ents, "relationships": {}, "clock": 0}


TROL = _npc(1, "Trolran Osbury", "innkeeper", HERE)
GUGAR = _npc(2, "Gugar Keswick", "beggar", HERE)
NAWE = _npc(3, "Nawe Baelham", "stallholder", HERE, pronoun="she")
STINO = _npc(4, "Stino Deastead", "scribe", HERE)
FAR = [_npc(91, "Trolran Osbury", "innkeeper", "LOC-000009")]
ALD, MELDTE = _npc(11, "Ald Fenn", "carter", HERE), _npc(12, "Meldte Orr", "weaver", HERE, pronoun="she")
GUARD, BRUN = _npc(13, "Harl Voss", "guard", HERE), _npc(14, "Brun Tamm", "smith", HERE)
GUARD["short"] = "guard"


def _ev(i, kind, payload, participants=()):
    return {"id": f"EVT-{900000 + i:06d}", "seq": 900000 + i, "kind": kind, "payload": payload, "changes": [], "participants": list(participants)}


def scenes():
    """name -> scene: state, the people on the sheet, canon part/weather/season, the plan's words, the injury table, the band."""
    inn = _state("The Lantern Crown", "inn", {"copper": 3}, [TROL, GUGAR])
    mkt = _state("Weanwedford Market", "market", {"copper": 12, "bread": 1}, [NAWE, STINO], extra=[_npc(91, "Trolran Osbury", "innkeeper", "LOC-000009")])
    mkt_hurt = _state("Weanwedford Market", "market", {"copper": 12, "bread": 1}, [NAWE, STINO],
                      pc_extra={"hp": 4, "conditions": {"broken_arm": {"status": "active"}}})
    act = _state("The Lantern Crown", "inn", {"copper": 3}, [ALD, MELDTE, GUARD, BRUN])
    road = _state("The Old Road", "road", {"copper": 5, "rope": 1}, [])
    inn["relationships"] = {f"{TROL['id']}|{PC}": {"affection": 3, "trust": 3, "respect": 1, "fear": 0, "resentment": 0, "count": 9}}
    mkt["relationships"] = {f"{STINO['id']}|{PC}": {"affection": -3, "trust": -3, "respect": -1, "fear": 0, "resentment": 4, "count": 5}}
    S = lambda st, part, weather, season, **kw: {"state": st, "part": part, "weather": weather, "season": season, "plan": "", "injury": {}, "band": ""} | kw  # noqa: E731
    return {
        "INN": S(inn, "evening", "clear", "summer", look_place="a red door and a worn threshold",
                 details={HERE: {"sign": "painted green"}}),
        "MARKET": S(mkt, "morning", "drizzle", "spring", looks={NAWE["id"]: {"hair": "grey", "build": "stocky"}}),
        "MARKET_BUY": S(mkt, "morning", "drizzle", "spring", plan="you buy bread for 3 copper",
                        events=[{"id": "EVT-900001", "seq": 900001, "kind": "transfer", "payload": {"itype": "copper", "qty": 3, "from": PC, "to": NAWE["id"]}},
                                {"id": "EVT-900002", "seq": 900002, "kind": "transfer", "payload": {"itype": "bread", "qty": 1, "from": NAWE["id"], "to": PC}}]),
        "MARKET_HURT": S(mkt_hurt, "morning", "drizzle", "spring", injury={PC: 3}),
        "MARKET_FAIL": S(mkt, "morning", "drizzle", "spring", band="failure", plan="you try to talk Nawe down on the price"),
        "MARKET_WIN": S(mkt, "morning", "drizzle", "spring", band="success", plan="you talk Nawe down on the price"),
        "MARKET_STRANGERS": S(mkt, "morning", "drizzle", "spring"),
        "ACT_NONE": S(act, "evening", "clear", "summer"),
        "ACT_GIVE": S(act, "evening", "clear", "summer", events=[_ev(1, "transfer", {"itype": "ring", "qty": 1, "from": MELDTE["id"], "to": ALD["id"]})]),
        "ACT_KEY": S(act, "evening", "clear", "summer", events=[_ev(1, "transfer", {"itype": "key", "qty": 1, "from": ALD["id"], "to": PC})]),
        "ACT_HIT": S(act, "evening", "clear", "summer", events=[_ev(1, "damage", {"entity": ALD["id"], "amount": 2, "source": "a blow"},
                                                                  [{"id": GUARD["id"], "role": "actor"}, {"id": ALD["id"], "role": "target"}])]),
        "ROAD": S(road, "afternoon", "overcast", "autumn"),
        "ROAD_NIGHT": S(road, "night", "clear", "winter"),
    }


def _refs(state):
    ents = state["entities"]
    return [{"id": k, "epithet": "the " + (e.get("role") or "person"), "full": e["name"], "short": e["short"], "pronoun": e.get("pronoun", "he"),
             "known": True, "role": e.get("role")} for k, e in ents.items() if e.get("type") == "npc" and e.get("loc") == HERE]


def detect(sc: dict, text: str, *, integrity: bool = True) -> list[str]:
    """Finding kinds (blocks and repairs; auto notes are not findings) the validators raise on one model narration paragraph."""
    state, ents = sc["state"], sc["state"]["entities"]
    refs = _refs(state)
    segs = [P.Segment(kind="narrate", text=text, source="model", beat="B1")]
    present = {r["id"] for r in refs} | {PC}
    names = {n: k for k, e in ents.items() if e.get("type") == "npc" and k in present for n in {e["name"], e["short"]}}
    names |= {n: k for k, e in ents.items() if e.get("type") == "npc" and k not in present for n in {e["name"], e["short"]}}
    plan = sc.get("plan", "")
    inv = ents[PC]["inventory"]
    facts_view = CL.catalogue(sc.get("events", []), state, PC)
    held = sorted({(ents.get(i) or {}).get("name") or i for i, q in inv.items() if q})
    out = CT.check_prose(segs, names=names, present=present, remembered="", part=sc["part"], weather=sc["weather"], inventory=inv, refs=refs,
                         beat_text=plan, injury=sc.get("injury") or {PC: 0}, pc=PC, allowed_amounts=CT.beat_amounts(plan) or None, given=plan)
    out += CL.check(segs, facts_view, refs, ["Ren"], stated=plan)
    out += INV.check(segs, plan, [x for r in refs for x in (r["full"], r["short"], r["epithet"], r["role"])], held,
                     hurt=bool((sc.get("injury") or {}).get(PC, 0)))
    c = SimpleNamespace(refs=[dict(r, look=(sc.get("looks") or {}).get(r["id"])) for r in refs if (sc.get("looks") or {}).get(r["id"])],
                        present=[r["id"] for r in refs], beats=[{"id": "B1", "plain": "A moment passes.", "fact": ""}], context=[], location="")
    if c.refs:
        out += [f for f in SC.check_look(c, segs)[1]]
    if integrity:
        try:
            from runtime import integrity as IT
        except ImportError:
            IT = None
        if IT is not None:
            view = IT.make_view(state, PC, refs=refs, part=sc["part"], weather=sc["weather"], season=sc["season"], facts=facts_view,
                                place_look=sc.get("look_place", ""), details=sc.get("details") or {}, band=sc.get("band", ""))
            out += IT.check(segs, view, grounding=plan)
    return sorted({f.kind for f in out if f.severity != "auto" or f.kind == "look_contradiction"})


def report(integrity: bool = True, heldout: bool = False) -> dict:
    from runtime import claims as _CL
    if not integrity:
        _CL.roles_claims = lambda *a, **k: []                  # the measure before this work: no agent and patient reading
    """Per-category recall (bad flagged / bad) and false positives (ok flagged / ok) over the corpus."""
    from runtime.tests.integrity_corpus import CASES, CATEGORY, HELDOUT
    cases = HELDOUT if heldout else CASES
    S = scenes()
    rows: dict = {}
    for cid, label, sc, text in cases:
        kinds = detect(S[sc], text, integrity=integrity)
        r = rows.setdefault(CATEGORY[cid[0]], {"bad": 0, "hit": 0, "ok": 0, "fp": 0, "miss": [], "fpl": []})
        r[label] += 1
        if label == "bad" and kinds:
            r["hit"] += 1
        elif label == "bad":
            r["miss"].append(cid)
        elif kinds:
            r["fp"] += 1
            r["fpl"].append((cid, kinds))
    return rows


if __name__ == "__main__":
    import sys
    rows = report(integrity="--base" not in sys.argv, heldout="--heldout" in sys.argv)
    tb = th = to = tf = 0
    for cat, r in rows.items():
        print(f"{cat:18s} recall {r['hit']}/{r['bad']}  fp {r['fp']}/{r['ok']}  miss={r['miss']} fp={r['fpl']}")
        tb, th, to, tf = tb + r["bad"], th + r["hit"], to + r["ok"], tf + r["fp"]
    print(f"TOTAL recall {th}/{tb} = {th / tb:.0%}   fp {tf}/{to} = {tf / to:.0%}   n={tb + to}")
