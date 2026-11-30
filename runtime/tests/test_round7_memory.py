"""Round 7 batch R7-M: NPC memory and knowledge integrity (MEM7-01..14, CTX7-06).

Each finding has a regression test built from real play (Game.play, offline scripted narrator) or from staged events
applied by project.apply and committed as a turn (the /correct path), with positive and negative controls. Oracles are
the event log and canon state; questions are structured (contracts.MemoryQuery) so no wording is involved.
"""
from __future__ import annotations

import json

import pytest

from runtime import causality as CAU
from runtime import consequence as CQ
from runtime import contracts as C
from runtime import index as IDX
from runtime import knows as K
from runtime import memory as MEM
from runtime import portrait as POR
from runtime import project
from runtime import recall as RCL
from runtime import speech as SP
from runtime import world as WORLD
from runtime.tests.test_round6_a_answers import Stager, mk, say

DAY = 1440
ALNE, SAGREN, OLRO, HERE, TIDDU, WAEGE = "NPC-000001", "NPC-000002", "NPC-000003", "NPC-000004", "NPC-000009", "NPC-000010"
INSULT = C.MemoryQuery(classes=("insult",), roles={"pc": "speaker"})


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    from runtime import cost as COST, security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def ask(g, npc, q):
    w = g.world()
    return SP.plan(w, npc, "", None, g.store.last_turn() + 1, g.history(npc), query=q)


def body(g, seq):
    return json.loads(g.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0])


def last(g, kind, **match):
    for (b,) in g.store.db.execute("SELECT body FROM event WHERE json_extract(body,'$.kind')=? ORDER BY seq DESC", (kind,)):
        e = json.loads(b)
        if all(e["payload"].get(k) == v for k, v in match.items()):
            return e
    raise LookupError(kind)


def wait(g, days):
    st = Stager(g)
    st.add("time_pass", {"reason": "staged absence"}, parts=[(g.pc, "actor")], minutes=int(days * DAY), vis="private")
    st.commit()


def loan(g, lender, due_days=90):
    """The engine's lend pair: coin from the lender, then the PC's promise to repay (psychology.decide, turn.stage)."""
    st = Stager(g)
    a, b = st.staged["entities"][lender]["inventory"].get("copper", 0), st.staged["entities"][g.pc]["inventory"].get("copper", 0)
    t = st.add("transfer", {"itype": "copper", "qty": 5, "from": lender, "to": g.pc},
               changes=[(lender, "inventory.copper", "inc", a, a - 5), (g.pc, "inventory.copper", "inc", b, b + 5)],
               parts=[(lender, "actor"), (g.pc, "target")], summary=f"{g.state['entities'][lender]['name']} lends the PC 5 copper",
               loc=g.state["entities"][g.pc]["loc"], salience=1)
    n = 1 + max([int(x.split("-")[1]) for x in st.staged["open_items"]] or [0])
    p = st.add("promise", {"id": f"OI-{n:06d}", "holder": g.pc, "counterparty": lender, "wording": f"Repay 5 copper to {g.state['entities'][lender]['name']}.",
                           "due_t": st.cursor + due_days * DAY}, parts=[(g.pc, "target"), (lender, "actor")], summary="an obligation is made",
               loc=g.state["entities"][g.pc]["loc"], salience=2)
    st.commit()
    return t, p, f"OI-{n:06d}"


@pytest.fixture(scope="module")
def town():
    """mem7x: the PC greets and insults Alne at the inn (Tiddu the beggar is there); the talk is passed Tiddu -> Sagren ->
    Waege; Olro and Here hear nothing."""
    from runtime.tests.test_round6_a_answers import _module_patch
    mp = _module_patch()
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    g.play('say "you are a fool" to Alne')
    ins = last(g, "utterance", speaker=g.pc, act="insult")
    cid = next(k for k, c in g.state["claims"].items() if c.get("deed") == "insult" and c.get("about") == g.pc)
    st = Stager(g)
    for spk, lst in ((TIDDU, SAGREN), (SAGREN, WAEGE)):
        st.add("tell", {"speaker": spk, "listener": lst, "claim_id": cid, "stance_asserted": "true"},
               parts=[(spk, "actor"), (lst, "target")], summary="passes on some talk", vis="private", salience=1, minutes=5)
    st.commit()
    wait(g, 0.2)
    yield g, ins, cid
    mp.undo()


# ======================================================================== MEM7-01 / MEM7-13: the knowledge pool

def test_mem7_01_a_hearer_answers_from_what_they_were_told(town):
    g, ins, cid = town
    for who, by in ((SAGREN, TIDDU), (WAEGE, SAGREN)):
        a = ask(g, who, INSULT).answer
        assert a["act"] == "heard" and a["claim_id"] == cid and a["route"] == "told" and a["by"] == by, (who, a)
        assert a["event_seq"] == ins["seq"]                      # the claim names the event it reports
    for who in (OLRO, HERE):                                      # negative controls: no route, no memory
        assert ask(g, who, INSULT).answer["act"] == "dont_know"


def test_mem7_01_lived_memory_outranks_the_talk_of_it(town):
    g, ins, cid = town
    for who, route in ((ALNE, "participant"), (TIDDU, "witnessed")):   # Tiddu also holds the claim (a witness learns it)
        a = ask(g, who, INSULT).answer
        assert a["act"] == "remembers" and a["event_seq"] == ins["seq"] and a["route"] == route, (who, a)


def test_mem7_01_portrait_and_memory_agree(town):
    """In one contract, 'has heard you insulted people' (the portrait) and the memory answer now say the same thing. Since
    causal S1 (D1) the portrait holds it against the PC only for someone who can tie the story to them; the story itself
    (`recognised_only=False`) still agrees with the memory answer for everyone."""
    g, _, cid = town
    for who in (SAGREN, WAEGE, OLRO):
        story = POR.heard(g.state, g.region, who, g.pc, g.state["clock"], recognised_only=False)
        against = POR.heard(g.state, g.region, who, g.pc, g.state["clock"])
        a = ask(g, who, INSULT).answer
        assert ("insult" in story) == (a["act"] == "heard"), (who, story, a)
        assert ("insult" in against) == (a["act"] == "heard" and WORLD.recognises(g.state, who, g.pc)), (who, against, a)


def test_mem7_01_rumour_reaches_a_resident_and_no_one_elsewhere(town):
    g, ins, cid = town
    st = Stager(g)
    res = st.add("create_entity", {"entity": dict(g.state["entities"][SAGREN], id="NPC-000900", name="Bera Holt", short="Bera",
                                                  loc="LOC-000014", home_loc="LOC-000014", secrets=[])}, summary="Bera Holt lives here", vis="public")
    away = st.add("create_entity", {"entity": dict(g.state["entities"][SAGREN], id="NPC-000902", name="Coll Brand", short="Coll",
                                                   loc="LOC-000019", home_loc="LOC-000019", secrets=[])}, summary="Coll Brand lives here", vis="public")
    st.add("rumor", {"claim_id": cid, "place": "LOC-000010", "hops": 2}, summary="talk spreads", vis="public")
    st.commit()
    a = ask(g, "NPC-000900", INSULT).answer
    assert a["act"] == "heard" and a["claim_id"] == cid and a["route"] == "rumour" and a["by"] == "LOC-000010", a
    assert ask(g, "NPC-000902", INSULT).answer["act"] == "dont_know"
    assert res and away


def test_mem7_13_claims_name_people_by_id_and_a_twin_knows_nothing(town):
    g, ins, cid = town
    c = g.state["claims"][cid]
    assert c["ids"] == {"actor": g.pc, "target": ALNE} and c["event"] == ins["seq"]
    # causal S1, D1: the words name the doer only as the witnesses know them; ids stay exact either way
    label = WORLD.actor_label(g.state, g.pc, [p["id"] for p in ins["participants"] if p["id"] != g.pc] + [TIDDU], g.seed)
    assert c["statement"].startswith(label), (label, c["statement"])
    assert label.startswith("a stranger") == (g.state["entities"][g.pc]["name"] not in c["statement"])
    st = Stager(g)
    st.add("create_entity", {"entity": dict(g.state["entities"][ALNE], id="NPC-000901", loc="LOC-000019", home_loc="LOC-000019", secrets=[])},
           summary="Alne Gotham lives here", vis="public")
    st.commit()
    twin_q = C.MemoryQuery(classes=("insult",), roles={"pc": "speaker"}, entities={"listener": "NPC-000901"})
    real_q = C.MemoryQuery(classes=("insult",), roles={"pc": "speaker"}, entities={"listener": ALNE})
    assert ask(g, SAGREN, real_q).answer["act"] == "heard"
    assert ask(g, SAGREN, twin_q).answer["act"] == "dont_know"                # same name, another person: not what was heard
    assert ask(g, "NPC-000901", INSULT).answer["act"] == "dont_know"           # and the twin was never told


def test_mem7_01_a_false_detail_is_not_confirmed_by_hearsay(town):
    """A report carries no more than its words: a sum or a coin the question adds is not confirmed by it."""
    g, _, cid = town
    q = C.MemoryQuery(classes=("insult",), roles={"pc": "speaker"}, amount=10)
    assert ask(g, SAGREN, q).answer["act"] == "dont_know"


# ======================================================================== MEM7-02: the first meeting

def test_mem7_02_first_meeting_is_remembered_by_the_npc():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    intro = last(g, "utterance", speaker=ALNE, act="introduce")
    wait(g, 12)
    a = ask(g, ALNE, C.MemoryQuery(classes=("meeting",))).answer
    assert a["act"] == "remembers" and a["event_seq"] == intro["seq"], a
    assert intro["seq"] in {e.seq for e in RCL.shared(g.memory, g.world(), ALNE, 40)}
    assert "introduce" not in RCL.RC["own_lines"]["never"]
    # control: the NPC's own small talk is still not a memory of the PC
    st = Stager(g)
    small = say(st, ALNE, g.pc, "fine weather", act="small_talk")
    st.commit()
    wait(g, 0.2)
    assert small["seq"] not in {e.seq for e in RCL.shared(g.memory, g.world(), ALNE, 40)}


# ======================================================================== MEM7-03: what an act weighs

@pytest.mark.parametrize("cls,salience", [("utterance:insult", 3), ("utterance:threat", 3), ("transfer:give", 3), ("transfer:loan", 3),
                                          ("damage", 4), ("attempt:steal", 4), ("utterance:small_talk", 0)])
def test_mem7_03_class_salience_table(cls, salience):
    assert int(MEM.MR["class_salience"].get(cls, 0)) == salience


def test_mem7_03_an_insult_and_a_gift_are_kept_by_the_victim_and_recipient():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    g.play("give 2 copper to Alne")
    gift = last(g, "transfer", **{"from": g.pc, "to": ALNE})
    g.play('say "you are a fool" to Alne')
    ins = last(g, "utterance", speaker=g.pc, act="insult")
    assert ins["salience"] == 1 and gift["salience"] == 1                          # recorded as chatter by their call sites
    row = g.memory.db.execute("SELECT sal FROM memory_class WHERE seq=?", (ins["seq"],)).fetchone()
    assert row == (3,)
    wait(g, 60)
    assert ask(g, ALNE, INSULT).answer["event_seq"] == ins["seq"]
    assert ask(g, ALNE, C.MemoryQuery(classes=("gift",), roles={"pc": "giver"})).answer["event_seq"] == gift["seq"]
    # control: small talk of the same age is gone
    greet = last(g, "utterance", speaker=g.pc, act="greet")
    assert greet["seq"] not in {e.seq for e in RCL.shared(g.memory, g.world(), ALNE, 40)}


# ======================================================================== MEM7-04: held items do not decay

def test_mem7_04_an_open_debt_is_remembered_by_the_lender():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    t, p, iid = loan(g, ALNE, due_days=50)
    wait(g, 55)
    assert g.state["open_items"][iid]["status"] == "open"
    w = g.world()
    assert MEM.strength("actor", 2, w.now - p["t_start"], False) < MEM.MR["recall_threshold"]   # decayed, but held
    assert p["seq"] in RCL.held(g.memory, w, ALNE)
    a = ask(g, ALNE, C.MemoryQuery(classes=("debt",), roles={"npc": "lender", "pc": "borrower"})).answer
    assert a["act"] == "remembers" and a["event_seq"] in (t["seq"], p["seq"]), a


def test_mem7_04_a_relationship_reason_outlives_its_salience(monkeypatch):
    """A low-weight line (flattery: no class weight, salience 1) that is the cause of a current relationship reason stays
    recallable while it is held; without the held exemption it is gone in a month (this kills the mutant the acceptance
    suite cannot: there, every class it asks about has a floor that keeps it for participants anyway)."""
    g = mk("mem7x")
    st = Stager(g)
    fl = say(st, g.pc, ALNE, "your stew is the best in the whole valley", act="flattery")
    st.bonds([fl])                                           # the engine's own bond rule: flattery warms the listener
    st.commit()
    assert any(r[1] for rs in g.state["relationships"][f"{ALNE}|{g.pc}"]["reasons"].values() for r in rs)
    wait(g, 30)
    q = C.MemoryQuery(classes=("said",), roles={"pc": "speaker"})
    assert fl["seq"] in RCL.held(g.memory, g.world(), ALNE)
    a = ask(g, ALNE, q).answer
    assert a["act"] == "remembers" and a["event_seq"] == fl["seq"], a
    monkeypatch.setattr(RCL, "held", lambda *a, **k: set())  # the mutant: no held exemption
    assert ask(g, ALNE, q).answer["act"] == "dont_know"


def test_mem7_04_a_settled_debt_is_no_longer_held():
    g = mk("mem7x")
    t, p, iid = loan(g, ALNE)
    st = Stager(g)
    st.add("fulfil", {"item_id": iid, "note": "paid"}, parts=[(g.pc, "actor"), (ALNE, "target")], summary="a promise is kept",
           loc=g.state["entities"][g.pc]["loc"], salience=2)
    st.commit()
    assert p["seq"] not in RCL.held(g.memory, g.world(), ALNE)


# ======================================================================== MEM7-05: retrieval by class, not recency

def test_mem7_05_a_loan_survives_hundreds_of_exchanges():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    t, p, iid = loan(g, ALNE)
    st = Stager(g)
    for i in range(400):
        say(st, g.pc, ALNE, f"nice weather today, number {i}", act="small_talk", at=st.cursor)
        say(st, ALNE, g.pc, "it is", act="small_talk", at=st.cursor)
    st.commit()
    wait(g, 0.2)
    q = C.MemoryQuery(classes=("debt",), roles={"npc": "lender", "pc": "borrower"})
    a = ask(g, ALNE, q).answer
    assert a["act"] == "remembers" and a["event_seq"] in (t["seq"], p["seq"]), a
    assert g.memory.db.execute("SELECT cls FROM memory_class WHERE seq=?", (t["seq"],)).fetchone() == ("transfer:give",)


# ======================================================================== MEM7-06: this conversation

def test_mem7_06_something_said_just_now_is_answered_as_just_now():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    g.play('say "you are a fool" to Alne')
    ins = last(g, "utterance", speaker=g.pc, act="insult")
    p = ask(g, ALNE, INSULT)
    assert p.act == "answer" and p.answer["act"] == "recalls_now" and p.answer["event_seq"] == ins["seq"], (p.act, p.say, p.answer)
    assert p.say.startswith("recalls it from just now")
    # control: a premise that did not happen in this conversation is still not remembered
    assert ask(g, ALNE, C.MemoryQuery(classes=("threat",), roles={"pc": "speaker"})).answer["act"] == "dont_know"


# ======================================================================== MEM7-07 / MEM7-08: attempts and real causes

def _failed_steal(g, victim):
    """A failed steal through the engine's own staging (the referee's failure outcome for steal, then Game.stage)."""
    from runtime import mechanics as M
    out = M.Outcome("steal", [M.ev("roll", {"check": "sleight (crowd_cover)", "difficulty": "hard", "mods": [], "dice": [5, 1], "band": "failure",
                                                 "seed": "62f17296961a585c"},
                                   participants=[(g.pc, "actor")], summary="stealth check"),
                              M.ev("time_pass", {"reason": "the attempt"}, minutes=2, participants=[(g.pc, "actor")]),
                              {"_relate": (victim, "trust", -2)}], [], "", "", success=False)
    t = g.store.last_turn() + 1
    staged, events = g.stage(out, t)
    g.store.commit_turn(request_id=None, turn=t, base_seq=g.state["seq"], events=events, scene_text="", segments=[],
                        scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
    g.memory.after_commit(g._triples)
    g.state = staged
    return events


def test_mem7_07_a_failed_theft_leaves_the_victim_a_memory():
    g = mk("mem7x")
    events = _failed_steal(g, ALNE)
    att = next(e for e in events if e["kind"] == "attempt")
    assert att["payload"] == {"verb": "steal", "target": ALNE, "outcome": "failure"}
    assert {"id": ALNE, "role": "target"} in att["participants"] and att["visibility"] == "local"
    assert g.memory.witnessed(ALNE, att["seq"]) == "target"
    assert g.memory.witnessed(TIDDU, att["seq"]) == "present"                  # the beggar at the inn saw it too
    wait(g, 0.2)
    a = ask(g, ALNE, C.MemoryQuery(classes=("theft",), roles={"pc": "actor", "npc": "target"})).answer
    assert a["act"] == "remembers" and a["event_seq"] == att["seq"], a
    # control: nobody elsewhere knows of it
    assert ask(g, HERE, C.MemoryQuery(classes=("theft",), roles={"pc": "actor"}, entities={"target": ALNE})).answer["act"] == "dont_know"


def test_mem7_07_real_play_failed_steal_records_an_attempt():
    """Real play: 'steal from Alne', confirmed. Whatever the roll, a relationship change in Alne cites a deed of the action
    (never the time_pass), and a failure leaves Alne an attempt event she perceived."""
    g = mk("mem7x")
    s0 = g.state["seq"]
    g.play("steal from Alne")
    g.play("yes")
    new = [body(g, s) for s in range(s0 + 1, g.state["seq"] + 1)]
    rel = [e for e in new if e["kind"] == "relate" and e["payload"]["a"] == ALNE]
    codes = {e["code"]: e for e in g.state["events"]}
    for r in rel:
        cause = codes[r["payload"]["reason_code"]]
        assert cause["kind"] not in RCL.RC["skip_kinds"] or cause["kind"] == "roll", cause
        assert cause["kind"] != "time_pass"
    assert rel                                                   # this seed's roll fails: Alne catches the hand
    att = [e for e in new if e["kind"] == "attempt"]
    assert att and att[0]["payload"]["verb"] == "steal" and g.memory.witnessed(ALNE, att[0]["seq"]) == "target"
    assert codes[rel[0]["payload"]["reason_code"]]["seq"] == att[0]["seq"]


def test_mem7_08_the_grudge_cites_the_attempt():
    g = mk("mem7x")
    events = _failed_steal(g, ALNE)
    att = next(e for e in events if e["kind"] == "attempt")
    rel = next(e for e in events if e["kind"] == "relate")
    codes = {e["seq"]: e["code"] for e in g.state["events"]}
    assert rel["payload"]["reason_code"] == codes[att["seq"]]
    why = CAU.reasons(g.state, g.memory.db, ALNE, g.pc)
    assert why and "time passes" not in " ".join(why) and "steal" in why[0], why


def test_mem7_08_a_relate_with_no_deed_in_the_action_is_not_staged():
    from runtime import mechanics as M
    g = mk("mem7x")
    out = M.Outcome("persuade", [{"_relate": (ALNE, "trust", 1)}], [], "", "")
    staged, events = g.stage(out, g.store.last_turn() + 1)
    assert not [e for e in events if e["kind"] == "relate"]


# ======================================================================== MEM7-09: purpose read from the record

def test_mem7_09_a_taking_is_not_a_gift_and_theft_is_reachable():
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    st = Stager(g)
    a, b = st.staged["entities"][ALNE]["inventory"].get("copper", 0), st.staged["entities"][g.pc]["inventory"].get("copper", 0)
    take = st.add("transfer", {"itype": "copper", "qty": 3, "from": ALNE, "to": g.pc},       # referee give_pc: no purpose, PC acts
                  changes=[(ALNE, "inventory.copper", "inc", a, a - 3), (g.pc, "inventory.copper", "inc", b, b + 3)],
                  parts=[(g.pc, "actor"), (ALNE, "target")], summary="3 copper change hands", loc="LOC-000002")
    st.commit()
    wait(g, 0.2)
    assert IDX.memory_class(take) == "transfer:take"
    assert ask(g, ALNE, C.MemoryQuery(classes=("gift",), roles={"npc": "giver"})).answer["act"] == "dont_know"
    a2 = ask(g, ALNE, C.MemoryQuery(classes=("taking",), roles={"pc": "actor"})).answer
    assert a2["act"] == "remembers" and a2["event_seq"] == take["seq"], a2
    assert "theft" in RCL.RC["typed_classes"]["attempt:steal"]


# ======================================================================== MEM7-10: bridged rebuilds keep perceivers

def test_mem7_10_bridged_rebuild_keeps_observations_and_rumour_reach(town):
    g, ins, cid = town
    mid = g.state["seq"]
    base = g.store.state_at(mid)
    st = Stager(g)
    st.add("rumor", {"claim_id": cid, "place": "LOC-000008", "hops": 1}, summary="talk spreads", vis="public")
    st.commit()
    wait(g, 0.1)
    full = g.memory.db.execute("SELECT entity_id, seq, mode FROM observation WHERE seq<=? ORDER BY 1, 2", (mid,)).fetchall()
    assert full and len(g.store.perceivers(mid)) > 0
    db2 = IDX.open_db(":memory:")
    IDX.rebuild(db2, g.state, g.store.events(), base=(mid, base), perceivers=g.store.perceivers(mid))
    bridged = db2.execute("SELECT entity_id, seq, mode FROM observation WHERE seq<=? ORDER BY 1, 2", (mid,)).fetchall()
    assert bridged == full
    assert db2.execute("SELECT count(*) FROM place_claim").fetchone() == g.memory.db.execute("SELECT count(*) FROM place_claim").fetchone()
    old = g.memory.db
    g.memory.db = db2
    try:
        assert ask(g, ALNE, INSULT).answer["event_seq"] == ins["seq"]
    finally:
        g.memory.db = old
    # control: without the stamped perceivers the bridge loses them (the defect MEM7-10 measured)
    db3 = IDX.open_db(":memory:")
    IDX.rebuild(db3, g.state, g.store.events(), base=(mid, base))
    assert db3.execute("SELECT count(*) FROM observation WHERE seq<=?", (mid,)).fetchone()[0] == 0


def test_mem7_10_full_rebuild_equals_incremental(town):
    g, _, _ = town
    before = IDX.checksums(g.memory.db)
    db2 = IDX.open_db(":memory:")
    assert MEM.rebuild(db2, g.store) == "full"
    assert IDX.checksums(db2) == before                         # memory_class included (TABLES)
    assert "memory_class" in IDX.TABLES


# ======================================================================== MEM7-11: one place-layer rule

def test_mem7_11_knows_and_reputation_agree_for_everyone(town):
    g, _, cid = town
    st = Stager(g)
    if cid not in g.state.get("place_claims", {}).get("LOC-000010", {}):
        st.add("rumor", {"claim_id": cid, "place": "LOC-000010", "hops": 1}, summary="talk spreads", vis="public")
    loc0 = g.state["entities"][SAGREN]["loc"]
    st.add("move", {"entity": SAGREN, "from": loc0, "to": "LOC-000014"}, changes=[(SAGREN, "loc", "set", loc0, "LOC-000014")],
           parts=[(SAGREN, "actor")], summary="Sagren goes to Winham", loc="LOC-000014", vis="private")
    st.commit()
    w = g.world()
    for k, e in sorted(g.state["entities"].items()):
        if e.get("type") != "npc":
            continue
        layer = K.knows(g.memory.db, k, cid, w.now).layer
        place = cid in K.place_layer(g.state, k)
        if layer >= 3:                                         # no personal belief: the place layer decides, one rule
            assert (layer == 3) == place, (k, layer, place)
        hears = any(d == "insult" for d, _ in CQ.views(g.state, g.region, k, g.pc, w.now, recognised_only=False))
        assert hears == (layer < 4), (k, layer, hears)
        held = any(d == "insult" for d, _ in CQ.views(g.state, g.region, k, g.pc, w.now))   # causal S1, D1
        tied = WORLD.recognises(g.state, k, g.pc) or any(b["holder_id"] == k and b["claim_id"] == cid and b["valid_to"] is None
                                                         and b["source_kind"] == "witnessed" for b in g.state["beliefs"])
        assert held == (layer < 4 and tied), (k, layer, held)


# ======================================================================== MEM7-12: deaths travel by routes

def test_mem7_12_a_death_is_not_known_by_sharing_a_town():
    g = mk("mem7x")
    st = Stager(g)
    st.add("move", {"entity": HERE, "from": g.state["entities"][HERE]["loc"], "to": "LOC-000013"},
           changes=[(HERE, "loc", "set", g.state["entities"][HERE]["loc"], "LOC-000013")], parts=[(HERE, "actor")],
           summary="Here goes to Winham Square", loc="LOC-000013", vis="private", minutes=600)
    st.add("status_change", {"entity": HERE, "from": "alive", "to": "dead"}, changes=[(HERE, "status", "set", "alive", "dead")],
           parts=[(HERE, "target")], summary="Here dies", loc="LOC-000013", vis="local", salience=5)
    st.commit()
    w = g.world()
    line = SP._where(w, g.state["entities"][SAGREN], HERE) or ""
    assert "gone" not in line                                  # no belief, no sighting, no talk yet
    # positive: someone who saw it knows; and once the news is talk in their town, so does Sagren
    st = Stager(g)
    seer = st.add("create_entity", {"entity": dict(g.state["entities"][SAGREN], id="NPC-000903", name="Ivo Lark", short="Ivo",
                                                   loc="LOC-000013", home_loc="LOC-000013", secrets=[])}, summary="x", vis="public")
    st.commit()
    st = Stager(g)
    st.add("status_change", {"entity": "NPC-000903", "from": "alive", "to": "alive"}, parts=[("NPC-000903", "target")], summary="",
           loc="LOC-000013", vis="private") if False else None
    n = 1 + max([int(k.split("-")[1]) for k in g.state.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    st.add("claim", {"id": cid, "statement": "Here Galmere has died", "truth": "true", "sensitivity": "local", "about": HERE, "kind": "news",
                     "deed": "death", "origin": {"place": "LOC-000013", "t": st.cursor}}, summary="word of it gets about", vis="public")
    town_of_sagren = K.town_of(g.state, g.state["entities"][SAGREN]["home_loc"])
    st.add("rumor", {"claim_id": cid, "place": town_of_sagren, "hops": 2}, summary="talk spreads", vis="public")
    st.commit()
    w = g.world()
    assert "gone" in (SP._where(w, g.state["entities"][SAGREN], HERE) or "")
    assert seer


def test_mem7_12_a_death_seen_happen_is_known():
    g = mk("mem7x")
    here = g.state["entities"][g.pc]["loc"]
    st = Stager(g)
    st.add("move", {"entity": HERE, "from": g.state["entities"][HERE]["loc"], "to": here},
           changes=[(HERE, "loc", "set", g.state["entities"][HERE]["loc"], here)], parts=[(HERE, "actor")], summary="x", loc=here, vis="local")
    st.add("status_change", {"entity": HERE, "from": "alive", "to": "dead"}, changes=[(HERE, "status", "set", "alive", "dead")],
           parts=[(HERE, "target")], summary="Here dies", loc=here, vis="local", salience=5)
    st.commit()
    w = g.world()
    assert "gone" in (SP._where(w, g.state["entities"][ALNE], HERE) or "")


# ======================================================================== MEM7-14 / CTX7-06: answers and lines carry refs

def test_mem7_14_plan_answer_carries_ids_and_lines_carry_refs(town):
    g, ins, cid = town
    p = ask(g, SAGREN, INSULT)
    assert p.answer == {"act": "heard", "event_seq": ins["seq"], "claim_id": cid, "route": "told", "by": TIDDU, "confidence": p.answer["confidence"]}
    assert len(p.remembers_refs) == len(p.remembers)
    assert p.remembers_refs[0] == cid and "heard" in p.remembers[0]
    p2 = ask(g, ALNE, INSULT)
    assert p2.remembers_refs[0] == f"E{ins['seq']}"
    assert C.MemoryAnswer("remembers", 5).ref() == "E5" and C.MemoryAnswer("heard", 5, "CLM-000001").ref() == "CLM-000001"
    with pytest.raises(ValueError):
        C.MemoryAnswer("remembers")                            # a remembered answer must cite its event
    with pytest.raises(ValueError):
        C.MemoryAnswer("heard", 3)                             # a hearsay answer must cite its claim


def test_ctx7_06_every_memory_line_in_the_contract_is_traceable():
    """Real play: every memory line the narrator receives has a reference in the contract's validation-only
    `knowledge.memory_refs`; every event ref is one the speaker (or the PC) perceived; no ids reach the model view."""
    g = mk("mem7x")
    g.play('say "good evening" to Alne')
    g.play("give 2 copper to Alne")
    g.play('say "you are a fool" to Alne')
    wait(g, 1)
    from runtime.tests.test_round6_a_answers import go_to
    go_to(g, ALNE)
    g.play('say "do you remember me?" to Alne')
    c = g.store.get_meta("last_contract")["contract"]
    refs = c["knowledge"]["memory_trace"]
    lines = [ln for spk, items in refs["speech"].items() for it in items for ln in it["lines"]]
    shown = [x for b in c["beats"] for x in ((b.get("speech") or {}).get("remembers") or [])]
    assert shown and len(lines) == len(shown)
    for spk, items in refs["speech"].items():
        for it in items:
            for ln in it["lines"]:
                assert ln["ref"], ln
                if ln["ref"].startswith("E"):
                    assert g.memory.witnessed(spk, int(ln["ref"][1:])), ln
    for ln in refs["narrator"]:
        assert ln["ref"] and (not ln["ref"].startswith("E") or g.memory.witnessed(g.pc, int(ln["ref"][1:])))
    for b in c["beats"]:                                       # the plan's ids stay out of the speech the narrator is shown
        assert not {"remembers_refs", "answer"} & set(b.get("speech") or {}), b
    from runtime import narration as N
    view = json.dumps([N._beat_view(b) for b in c["beats"]])
    assert "memory_refs" not in view and "CLM-" not in view and "event_seq" not in view


# ======================================================================== replay safety of the new kind

def test_attempt_is_a_new_kind_only():
    """A new event kind accepted only in new events: no SEMANTICS bump; the golden guards are unchanged."""
    # the attempt kind added no bump; 6 is R7-W's goods backstop (ECO-03), a separate gated change
    assert project.SEMANTICS == 6 and project.BACKSTOP_SEMANTICS == 6
    assert "attempt" in project.HANDLERS and "attempt" in project.POST_M1_KINDS
    g = mk("mem7x")
    st = Stager(g)
    with pytest.raises(project.ProjectError):                  # the target must be the attempt's target participant
        st.add("attempt", {"verb": "steal", "target": ALNE, "outcome": "failure"}, parts=[(g.pc, "actor")], loc="LOC-000002")
    with pytest.raises(project.ProjectError):                  # an attempt changes nothing by itself
        hp = st.staged["entities"][ALNE].get("hp", 8)
        st.add("attempt", {"verb": "fight", "target": ALNE, "outcome": "failure"}, parts=[(g.pc, "actor"), (ALNE, "target")],
               changes=[(ALNE, "hp", "inc", hp, hp - 1)], loc="LOC-000002")
