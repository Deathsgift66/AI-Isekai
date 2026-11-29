"""Batch AG3: the effect core's outcome ops (runtime/effects.py AG3 section; docs/proposals/meaningful_outcomes_v1.md).

A labelled case table in the style of CC-4 (test_effects_e1.py), for the ops this batch adds: place.feature,
knowledge.overhear, knowledge.tell, knowledge.witnessed, resource.gather, item.make, commitment, commitment.keep. Each row
is a world set-up, typed effects whose last one is the subject, the turn's authorisation context and the expected outcome
(`accept` or `<check>:<code>`). Accepted rows are applied through the projector, so canon (not the core) judges the events.
Hand mutants of the AG3 checks must each make a row fail; the unmutated module passes every row (control).
"""
import copy

import pytest

from runtime import effects as FX
from runtime import project
from runtime.tests.test_effects_e1 import CTX, base, full_event, light, mutant_module, resolve  # noqa: F401 - `base` is a fixture

CTX2 = dict(CTX) | {f: {"attempt": True, "family": f, "roll": "EVT-ROLL"} for f in ("sneak", "persuade", "work", "flee", "perform")}
WORDING = "Owes Ren a good turn, and means to do it within 3 days."


def _apply(st, kind, payload, parts=(), changes=()):
    e = {"kind": kind, "payload": payload, "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
         "participants": [{"id": i, "role": r} for i, r in parts], "minutes": 0, "summary": "set-up", "visibility": "private", "salience": 1}
    return project.apply(st, full_event(st, e))


@pytest.fixture(scope="module")
def ag3(base):  # noqa: F811
    """The E1 market world plus, through the projector: a cache the PC knows here, a piece of talk the stallholder holds,
    a good turn the stallholder owes the PC, and a carving the PC made and carries."""
    st, m = base["state"], dict(base["marks"])
    pc, here, npc = m["$PC"], m["$HERE"], m["$NPC"]
    n = 1 + max(int(k.split("-")[1]) for k in st["claims"])
    cache, talk = f"CLM-{n:06d}", f"CLM-{n + 1:06d}"
    st = _apply(st, "claim", {"id": cache, "statement": "At the market: a bed of wild herbs", "truth": "true", "sensitivity": "private",
                              "about": here, "kind": "feature_cache"})
    st = _apply(st, "learn", {"entity": pc, "claim_id": cache, "route": "witnessed"}, [(pc, "actor")])
    st = _apply(st, "claim", {"id": talk, "statement": "The ferry runs late on market days", "truth": "true", "sensitivity": "local",
                              "about": here})
    st = _apply(st, "learn", {"entity": npc, "claim_id": talk, "route": "witnessed"}, [(npc, "actor")])
    st = _apply(st, "learn", {"entity": m["$ABSENT"], "claim_id": talk, "route": "witnessed"}, [(m["$ABSENT"], "actor")])
    oi = f"OI-{1 + max([int(k.split('-')[1]) for k in st['open_items']] or [0]):06d}"
    st = _apply(st, "promise", {"id": oi, "holder": npc, "counterparty": pc, "wording": WORDING, "due_t": st["clock"] + 3 * 1440},
                [(npc, "actor"), (pc, "target")])
    tool = "ITM-900002"
    st = _apply(st, "create_entity", {"entity": {"id": tool, "type": "item", "name": "a spoon", "kind": "carving", "quality": "fine",
                                                 "owner": pc, "made_by": pc, "loc": None, "value": 0}})
    st = _apply(st, "make", {"entity": pc, "item": tool}, [(pc, "actor")], [(pc, f"inventory.{tool}", "set", None, 1)])
    m |= {"$CACHE": cache, "$TALK": talk, "$FAVOUR": oi, "$TOOL": tool}
    return {"g": base["g"], "state": st, "marks": m}


def world(b, setup):
    m, pc = b["marks"], b["marks"]["$PC"]
    st = light(b["state"], pc, m["$NPC"], m["$HERE"])
    me = st["entities"][pc]
    for k, v in (setup or {}).items():
        if k == "inv":
            me["inventory"] = {**me.get("inventory", {}), **v}
        elif k == "npc_inv":
            st["entities"][m["$NPC"]]["inventory"] = {**st["entities"][m["$NPC"]].get("inventory", {}), **v}
        elif k == "tags":
            st["entities"][me["loc"]]["tags"] = list(v)
        elif k == "spent":                               # the place's finds for today already used
            st["discoveries"] = dict(st.get("discoveries", {})) | {f"{m['$HERE']}|{st['clock'] // 1440}": 9}
        else:
            raise KeyError(k)
    return b["g"].world(st)


FEAT = lambda use="hide", at="$HERE", **kw: {"fx": "place.feature", "at": at, "use": use, "text": "a gap behind the stalls", "cause": "a search"} | kw  # noqa: E731
MAKE = lambda **kw: {"fx": "item.make", "name": "a small figure", "kind": "carving", "quality": "fine", "inputs": {}, "labour_minutes": 60,  # noqa: E731
                     "value_max": 6, "cause": "carving"} | kw
COMMIT = lambda **kw: {"fx": "commitment", "npc": "$NPC", "terms": "favour", "wording": WORDING, "due_minutes": 1440, "cause": "won over"} | kw  # noqa: E731
KEEP = lambda **kw: {"fx": "commitment.keep", "item_id": "$FAVOUR", "itype": "bread", "qty": 1, "cause": "a promise kept"} | kw  # noqa: E731
GATHER = lambda **kw: {"fx": "resource.gather", "at": "$HERE", "itype": "herb", "qty": 1, "claim_id": "$CACHE", "cause": "a cache"} | kw  # noqa: E731
HEAR = lambda op="knowledge.overhear", **kw: {"fx": op, "claim_id": "$TALK", "from": "$NPC", "cause": "listening"} | kw  # noqa: E731
SEEN = lambda **kw: {"fx": "knowledge.witnessed", "by": "$NPC", "text": "Ren was seen poking about the market", "cause": "seen"} | kw  # noqa: E731

CASES = [
    # --- accepted: every AG3 op ---
    ("A1", "search", {}, [FEAT()], "accept"),
    ("A2", "search", {}, [FEAT("route", to="$NEAR")], "accept"),
    ("A3", "sneak", {}, [HEAR()], "accept"),
    ("A4", "persuade", {}, [HEAR("knowledge.tell")], "accept"),
    ("A5", "search", {}, [GATHER()], "accept"),
    ("A6", "craft", {}, [MAKE()], "accept"),
    ("A7", "craft", {"inv": {"rope": 2}}, [MAKE(inputs={"rope": 1}, helps=["rope"], kind="mending", name="a mended strap")], "accept"),
    ("A8", "persuade", {}, [COMMIT()], "accept"),
    ("A9", "work", {"npc_inv": {"bread": 3}}, [KEEP()], "accept"),
    ("A10", "search", {}, [SEEN()], "accept"),
    ("A11", "craft", {}, [MAKE(carried=False, kind="structure", name="a small shelter")], "accept"),
    ("A12", "craft", {}, [MAKE(quality="botched", name="a botched figure")], "accept"),
    ("A13", "sneak", {}, [FEAT("hide"), HEAR(via="$CACHE")], "accept"),
    # --- schema ---
    ("S1", "search", {}, [FEAT("tunnel")], "schema:bad_field"),
    ("S2", "search", {}, [GATHER(qty=5)], "schema:out_of_bounds"),
    ("S3", "craft", {}, [MAKE(quality="superb")], "schema:out_of_bounds"),
    ("S4", "craft", {}, [MAKE(value_max=500)], "schema:out_of_bounds"),
    ("S5", "persuade", {}, [COMMIT(terms="marriage")], "schema:out_of_bounds"),
    ("S6", "persuade", {}, [COMMIT(due_minutes=10)], "schema:out_of_bounds"),
    ("S7", "work", {}, [KEEP(qty=9)], "schema:out_of_bounds"),
    ("S8", "search", {}, [FEAT(text="x" * 300)], "schema:bad_field"),
    ("S9", "search", {}, [SEEN(cause="")], "schema:no_cause"),
    # --- canon ---
    ("C1", "search", {}, [FEAT(at="$NPC")], "canon:not_a_place"),
    ("C2", "search", {}, [FEAT("route", to="$HERE")], "canon:not_a_place"),
    ("C3", "search", {}, [FEAT("cache")], "canon:already_known"),
    ("C4", "sneak", {}, [HEAR(claim_id="CLM-999999")], "canon:unknown_claim"),
    ("C5", "sneak", {}, [HEAR(**{"from": "$NPC2"})], "canon:not_held"),
    ("C6", "sneak", {}, [HEAR(), HEAR()], "canon:already_known"),
    ("C7", "search", {}, [GATHER(claim_id="$TALK")], "canon:no_cache"),
    ("C8", "search", {}, [GATHER(itype="silver")], "canon:not_goods"),
    ("C9", "craft", {}, [MAKE(inputs={"ITM-000001": 1})], "canon:not_goods"),
    ("C10", "persuade", {}, [COMMIT(npc="$HERE")], "canon:unknown_entity"),
    ("C11", "work", {}, [KEEP(item_id="OI-999999")], "canon:no_promise"),
    ("C12", "search", {}, [SEEN(by="$HERE")], "canon:unknown_entity"),
    # --- causality ---
    ("K1", "search", {}, [FEAT(at="$NEAR")], "causality:not_nearby"),
    ("K2", "search", {}, [FEAT("route", to="$FAR")], "causality:not_nearby"),
    ("K3", "sneak", {}, [HEAR(**{"from": "$ABSENT"})], "causality:out_of_reach"),
    ("K4", "persuade", {}, [COMMIT(npc="$ABSENT")], "causality:out_of_reach"),
    ("K5", "search", {}, [SEEN(by="$ABSENT")], "causality:out_of_reach"),
    # --- prerequisite ---
    ("P1", "craft", {"tags": ["trade"]}, [MAKE(place_tags=["craft"])], "prerequisite:place"),
    # --- authority ---
    ("U1", "none", {}, [FEAT()], "authority:unauthorised"),
    ("U2", "fight", {}, [FEAT()], "authority:family"),
    ("U3", "climb", {}, [COMMIT()], "authority:family"),
    ("U4", "search", {}, [MAKE()], "authority:family"),
    ("U5", "craft", {}, [GATHER()], "authority:family"),
    # --- conservation ---
    ("N1", "craft", {}, [MAKE(inputs={"rope": 3})], "conservation:lacks"),
    ("N2", "work", {"npc_inv": {"horseshoe": 0}}, [KEEP(itype="horseshoe")], "conservation:lacks"),
    # --- budget ---
    ("B1", "search", {"spent": True}, [GATHER()], "budget:spent"),
]


def run(mod, b, case, built):
    cid, ctx, setup, fxs, expect = case
    if cid not in built:
        built[cid] = (world(b, setup), resolve(fxs, b["marks"]))
    w, effects = built[cid]
    res = mod.compile(w, copy.deepcopy(effects), dict(CTX2[ctx]))
    last = len(effects) - 1
    assert res.accepted[:last] == list(range(last)), f"{cid}: set-up effects refused {res.findings}"
    got = res.outcome(last)
    if got == "refused":
        f = next(f for f in res.findings if f.index == last)
        assert f"{f.check}:{f.code}" == expect, f"{cid}: {f}"
    else:
        assert {"accepted": "accept"}.get(got, got) == expect, f"{cid}: {got} {res.findings}"
        st = w.state                                      # the projector is the oracle for accepted events
        n = 1 + max([int(k.split("-")[1]) for k in st["open_items"]] or [0])
        for e in res.events:
            if "_promise" in e:                           # the turn engine's marker, as it stages it
                holder, cp, wording, due = e["_promise"]
                assert holder != w.pc and cp == w.pc, f"{cid}: a commitment binds the NPC, never the PC"
                e = {"kind": "promise", "payload": {"id": f"OI-{n:06d}", "holder": holder, "counterparty": cp, "wording": wording, "due_t": due},
                     "changes": [], "participants": [{"id": holder, "role": "actor"}, {"id": cp, "role": "target"}], "minutes": 0,
                     "summary": "x", "visibility": "private", "salience": 1}
                n += 1
            st = project.apply(st, full_event(st, e))
        assert all(q >= 0 for x in st["entities"].values() for q in (x.get("inventory") or {}).values() if isinstance(q, int)), cid
    return got, res


def test_ag3_case_table_is_complete():
    """Every AG3 op has an accepted row, every check has a refusal row, ids are unique; and the AG3 ops are kept apart
    from the E1 algebra so each stage's table covers exactly its own ops."""
    ids = [c[0] for c in CASES]
    assert len(ids) == len(set(ids))
    assert {c[4].split(":")[0] for c in CASES if ":" in c[4]} == set(FX.CHECKS)
    assert {c[3][-1]["fx"] for c in CASES if c[4] == "accept"} == set(FX.AG3_SHAPES)
    assert not set(FX.AG3_SHAPES) & set(FX.SHAPES)


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_ag3_labelled_cases(ag3, case):
    run(FX, ag3, case, {})


def test_ag3_events_are_typed_and_traceable(ag3):
    """What each accepted op leaves in canon, read from the projected state: the find is a true claim the PC holds (local
    talk with an origin only when someone saw it), gathering cites the find, a made thing is in the maker's pack with its
    quality and a value the budget allows, a kept promise is closed and cites the promise."""
    m = ag3["marks"]
    _, r = run(FX, ag3, ("x1", "search", {}, [FEAT("hide")], "accept"), {})
    claim = next(e for e in r.events if e["kind"] == "claim")["payload"]
    assert claim["kind"] == "feature_hide" and claim["about"] == m["$HERE"] and claim["truth"] == "true"
    assert claim["sensitivity"] == "local" and claim["origin"]["place"] == m["$HERE"]       # the stallholder saw it: talk
    _, r = run(FX, ag3, ("x2", "search", {}, [GATHER()], "accept"), {})
    find = ag3["state"]["claims"][m["$CACHE"]]
    assert r.events[0]["causes"] == [FX.event_code(ag3["state"], find["seq"])]
    _, r = run(FX, ag3, ("x3", "craft", {}, [MAKE(quality="botched", name="a botched figure")], "accept"), {})
    made = next(e for e in r.events if e["kind"] == "create_entity")["payload"]["entity"]
    assert made["quality"] == "botched" and made["value"] == 0 and made["made_by"] == m["$PC"]
    assert next(e for e in r.events if e["kind"] == "make")["payload"] == {"entity": m["$PC"], "item": made["id"]}
    _, r = run(FX, ag3, ("x4", "work", {"npc_inv": {"bread": 3}}, [KEEP()], "accept"), {})
    assert [e["kind"] for e in r.events] == ["transfer", "fulfil"]
    promise_code = FX.event_code(ag3["state"], ag3["state"]["open_items"][m["$FAVOUR"]]["event_seq"])
    assert all(e["causes"] == [promise_code] for e in r.events)


def test_ag3_made_value_is_the_budget_never_more(ag3):
    """A made thing is worth materials plus rate[rank] x hours x tool x place x quality, capped: recomputed here from the
    rules, the core never mints value (a botched piece is worth nothing; a thing over its kind's cap is capped)."""
    import json
    from fractions import Fraction
    from math import floor
    from pathlib import Path
    R = json.loads((Path(FX.__file__).resolve().parents[1] / "rules" / "effects.json").read_text())["budget"]
    E = json.loads((Path(FX.__file__).resolve().parents[1] / "rules" / "economy.json").read_text())["prices_copper"]
    for q, mult in (("fine", 1), ("plain", Fraction(3, 4)), ("rough", Fraction(1, 2)), ("botched", 0)):
        for inputs, helps, cap in (({}, [], 6), ({"rope": 1}, ["rope"], 4), ({"rope": 1}, [], 40)):
            setup = {"inv": {"rope": 2}, "tags": []}
            _, r = run(FX, ag3, (f"v{q}{len(inputs)}{cap}", "craft", setup, [MAKE(quality=q, inputs=inputs, helps=helps, value_max=cap)], "accept"), {})
            v = next(e for e in r.events if e["kind"] == "create_entity")["payload"]["entity"]["value"]
            tool = Fraction(str(R["tool_factor"])) if helps else 1
            want = floor((sum(E[k] * n for k, n in inputs.items()) + Fraction(str(R["rate_copper_per_hour"][0])) * tool) * mult)
            assert v == max(0, min(want, cap)), (q, inputs, v, want)


def test_ag3_a_tool_made_earlier_helps_and_is_cited(ag3):
    """Something the PC made earlier (the spoon), named as the work's tool, gives the tool factor and is recorded on the
    new thing; a thing someone else made, or one not carried, is no tool (negative control)."""
    m = ag3["marks"]
    _, with_tool = run(FX, ag3, ("t1", "craft", {}, [MAKE(tool_item=m["$TOOL"], value_max=6)], "accept"), {})
    made = next(e for e in with_tool.events if e["kind"] == "create_entity")["payload"]["entity"]
    assert made["tool"] == m["$TOOL"]
    _, without = run(FX, ag3, ("t2", "craft", {}, [MAKE(tool_item="ITM-000001", value_max=6)], "accept"), {})
    assert "tool" not in next(e for e in without.events if e["kind"] == "create_entity")["payload"]["entity"]


MUTANTS = [
    ("canon", 'if any(feature_use(c) == fx["use"] for _cid, c in known_features(st, cx.actor, fx["at"])):', "if False:"),
    ("canon", 'if _knows(cx, cx.actor, fx["claim_id"]):', "if False:"),
    ("canon", 'if not c or feature_use(c) != "cache" or c.get("about") != fx["at"] or not _knows(cx, cx.actor, fx["claim_id"]):', "if not c:"),
    ("canon", 'if (ents.get(fx["from"]) or {}).get("type") != "npc" or not _held(st, fx["from"], fx["claim_id"]):', "if False:"),
    ("causality", 'if stage == "causality" and fx["by"] not in cx.present:', "if False:"),
    ("causality", '"commitment": [fx.get("npc")]}', '"commitment": []}'),
    ("budget", 'if stage == "budget" and not RFM.discover_budget_left(st, fx["at"], cx.w.now):', "if False:"),
    ("schema", 'if stage == "schema" and (fx["terms"] not in TERMS', 'if stage == "schema" and (False'),
    ("conservation", "if not (_is_int(held_by_them) and held_by_them >= fx[\"qty\"]):", "if False:"),
    ("prerequisite", 'if stage == "prerequisite" and fx.get("place_tags")', 'if False and fx.get("place_tags")'),
    ("authority", 'return [{"_promise": (fx["npc"], actor, fx["wording"], w.now + fx["due_minutes"])}]',
     'return [{"_promise": (actor, fx["npc"], fx["wording"], w.now + fx["due_minutes"])}]'),
    ("budget", 'val = math.floor(raw * Fraction(str(QUALITY[fx["quality"]])))', "val = math.floor(raw)"),
]


@pytest.mark.parametrize("mutant", MUTANTS, ids=[f"{m[0]}-{i}" for i, m in enumerate(MUTANTS)])
def test_ag3_hand_mutants_are_killed(ag3, mutant):
    _check, old, new = mutant
    mod = mutant_module(old, new)
    failed = []
    for case in CASES:
        try:
            run(mod, ag3, case, {})
        except AssertionError:
            failed.append(case[0])
    if not failed:                                        # the value and tool checks live outside the table
        for test in (test_ag3_made_value_is_the_budget_never_more, test_ag3_events_are_typed_and_traceable):
            try:
                _swap(mod, test, ag3)
            except AssertionError:
                failed.append(test.__name__)
    assert failed, f"mutant survived: {new!r}"


def _swap(mod, test, b):
    real = FX.compile
    FX.compile = mod.compile
    try:
        test(b)
    finally:
        FX.compile = real


def test_ag3_unmutated_module_passes_through_the_harness(ag3):
    mod = mutant_module("TERMS = (\"discount\", \"favour\")", "TERMS = (\"discount\", \"favour\")")
    for case in CASES:
        run(mod, ag3, case, {})
