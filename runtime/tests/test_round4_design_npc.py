"""Round 4 owner decisions for NPCs (G1-G8): trait reversion, trust from sustained affection, healing of
resentment and fear, a reachable privacy gate, value and fear vetoes, and the retired question tic."""
import copy
import random

import pytest

from runtime import adaptation as ADA, cost as COST, llm, narration as N, psychology as PSY, relationships as REL, security as SEC, social as SOC
from runtime import speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

DAY = 1440
_N = [0]


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def mk(seed="r4d"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def relate(g, st, npc, axis, delta, t):
    """Apply a relate event for npc's view of the PC at game time t, as the turn engine would."""
    _N[0] += 1
    anchor = st["events"][-1]["code"]
    st, e = g._raw(st, "relate", {"a": npc, "b": g.pc, "axis": axis, "delta": delta, "reason_code": anchor}, t, t, 900 + _N[0],
                   parts=[(npc, "actor"), (g.pc, "target")], summary=f"{axis} shifts", vis="private", causes=[anchor], salience=1)
    return st


def first_npc(g, role=None):
    return next(e for e in g.state["entities"].values() if e.get("type") == "npc" and (role is None or e.get("role") == role))


# ---- G1: traits relax toward the seeded baseline ----

def _shifted_state(last_t):
    return {"experience": {"N": {"gifts_from_pc": {"n": 4, "last_seq": 9, "last_t": last_t}}},
            "entities": {"N": {"id": "N", "name": "N", "traits": {"warmth": 1, "caution": 0}, "trait_base": {"warmth": 0},
                               "trait_shifts": {"warmth": last_t}, "trait_basis": {"warmth": 4}}}}


def test_g1_first_shift_records_the_baseline():
    st = {"experience": {"N": {"gifts_from_pc": {"n": 4, "last_seq": 9, "last_t": 0}}},
          "entities": {"N": {"id": "N", "name": "N", "traits": {"warmth": 0, "caution": 0}}}}
    p = next(x for x in ADA.proposals(st, 100) if x["payload"].get("trait") == "warmth")
    assert {"entity": "N", "path": "trait_base.warmth", "op": "set", "before": None, "after": 0} in p["changes"]


def test_g1_unreinforced_trait_relaxes_one_step_after_180_days():
    days = ADA.AD["trait_revert_days"]
    st = _shifted_state(0)
    assert not [x for x in ADA.proposals(st, (days - 1) * DAY) if x["payload"].get("trait") == "warmth"]
    p = [x for x in ADA.proposals(st, days * DAY) if x["payload"].get("trait") == "warmth"]
    assert len(p) == 1 and p[0]["payload"]["on"] is False
    assert (p[0]["changes"][0]["before"], p[0]["changes"][0]["after"]) == (1, 0)


def test_g1_reinforced_trait_stays_and_baseline_is_a_floor():
    st = _shifted_state(0)
    st["experience"]["N"]["gifts_from_pc"]["last_t"] = 150 * DAY            # still being reinforced
    assert not [x for x in ADA.proposals(st, 200 * DAY) if x["payload"].get("trait") == "warmth"]
    st = _shifted_state(0)
    st["entities"]["N"]["traits"]["warmth"] = 0                              # already at baseline: nothing to do
    assert not [x for x in ADA.proposals(st, 400 * DAY) if x["payload"].get("trait") == "warmth" and x["payload"]["on"] is False]


def test_g1_revert_event_is_accepted_by_the_projector_and_does_not_reshift():
    g = mk()
    s = first_npc(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["traits"] = {"warmth": 1} | {k: 0 for k in ADA.AD["traits"] if k != "warmth"}
    st["entities"][s["id"]] |= {"trait_base": {"warmth": 0}, "trait_shifts": {"warmth": 0}, "trait_basis": {"warmth": 4}}
    st["experience"] = {s["id"]: {"gifts_from_pc": {"n": 4, "last_seq": 1, "last_t": 0}}}
    st["clock"] = ADA.AD["trait_revert_days"] * DAY
    props = [x for x in ADA.proposals(st, st["clock"]) if x["payload"].get("trait") == "warmth"]
    assert len(props) == 1
    p = props[0]
    st, e = g._raw(st, "adapt", p["payload"], st["clock"], st["clock"], 5, parts=[(s["id"], "actor")],
                   changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]], summary=p["summary"], vis="private")
    assert st["entities"][s["id"]]["traits"]["warmth"] == 0
    assert not [x for x in ADA.proposals(st, st["clock"] + 31 * DAY) if x["payload"].get("trait") == "warmth"]   # same gifts do not re-earn it


# ---- G2: sustained affection earns trust; G3: quiet time eases harm ----

def _friend(g, held_days, trust=0):
    s = first_npc(g)["id"]
    st = copy.deepcopy(g.state)
    t0 = st["clock"]
    for _ in range(3):
        st = relate(g, st, s, "affection", 1, t0)
    for _ in range(trust):
        st = relate(g, st, s, "trust", 1, t0)
    st["clock"] = t0 + held_days * DAY
    return st, s


def test_g2_affection_held_thirty_days_gives_trust():
    g = mk()
    st, s = _friend(g, 29)
    assert not [b for b in REL.time_bonds(st, g.pc) if b[2] == "trust"]
    st, s = _friend(g, 30)
    assert [(b[0], b[2], b[3]) for b in REL.time_bonds(st, g.pc)] == [(s, "trust", 1)]


def test_g2_trust_ladder_stops_at_the_cap_and_needs_a_steady_bond():
    g = mk()
    st, s = _friend(g, 90, trust=REL.RL["affection_trust"]["trust_up_to"])
    assert not REL.time_bonds(st, g.pc)
    st, s = _friend(g, 40)
    st["relationships"][f"{s}|{g.pc}"]["affection"] = 2                       # it slipped below the line: not held
    assert not [b for b in REL.time_bonds(st, g.pc) if b[2] == "trust"]


def test_g2_kind_player_reaches_close_friend_without_debts():
    g = mk()
    st, s = _friend(g, 30)
    for _ in range(2):
        for a, b, axis, d, cause in REL.time_bonds(st, g.pc):
            if not REL.capped(st, a, b, axis, d, st["clock"]):
                st = relate(g, st, a, axis, d, st["clock"])
        st["clock"] += 31 * DAY
    assert REL.stage(st, s, g.pc) == "close friend"


def test_g3_resentment_and_fear_ease_after_sixty_quiet_days_trace_kept():
    g = mk()
    s = first_npc(g)["id"]
    st = copy.deepcopy(g.state)
    t0 = st["clock"]
    st = relate(g, st, s, "resentment", 1, t0)
    st = relate(g, st, s, "fear", 1, t0)
    reasons = copy.deepcopy(st["relationships"][f"{s}|{g.pc}"]["reasons"])
    st["clock"] = t0 + 59 * DAY
    assert not REL.time_bonds(st, g.pc)
    st["clock"] = t0 + 61 * DAY
    got = sorted((b[2], b[3]) for b in REL.time_bonds(st, g.pc))
    assert got == [("fear", -1), ("resentment", -1)]
    for a, b, axis, d, cause in REL.time_bonds(st, g.pc):
        st = relate(g, st, a, axis, d, st["clock"])
    r = st["relationships"][f"{s}|{g.pc}"]
    assert r["resentment"] == 0 and r["fear"] == 0
    assert all(k in r["reasons"] for k in reasons)                          # the memory of the offence remains
    st["clock"] += 200 * DAY
    assert not REL.time_bonds(st, g.pc)                                      # never below zero


def test_g3_a_new_offence_restarts_the_quiet_period():
    g = mk()
    s = first_npc(g)["id"]
    st = copy.deepcopy(g.state)
    t0 = st["clock"]
    st = relate(g, st, s, "resentment", 2, t0)
    st = relate(g, st, s, "resentment", 1, t0 + 50 * DAY)
    st["clock"] = t0 + 70 * DAY
    assert not REL.time_bonds(st, g.pc)
    st["clock"] = t0 + 111 * DAY
    assert [b[2:4] for b in REL.time_bonds(st, g.pc)] == [("resentment", -1)]


def test_g3_through_the_turn_engine():
    g = mk()
    g.play("talk to the stallholder")
    k = next(e["id"] for e in g.state["entities"].values() if e.get("role") == "stallholder")
    g.play('I say "you are a worthless fool" to the stallholder')
    assert REL.axes(g.state, k, g.pc)["resentment"] == 1
    for _ in range(18):                                                      # 54 quiet days: still resentful
        g.play("wait 3 days")
    assert REL.axes(g.state, k, g.pc)["resentment"] == 1
    for _ in range(4):
        g.play("wait 3 days")
    assert REL.axes(g.state, k, g.pc)["resentment"] == 0                     # eased one step after 60 days
    assert [r for r in g.store.events() if r["kind"] == "relate" and r["payload"]["axis"] == "resentment" and r["payload"]["delta"] > 0]


# ---- G4: the privacy gate ----

def test_g4_housemates_and_sleepers_do_not_block_but_a_stranger_does(monkeypatch):
    from runtime import place as _PL
    monkeypatch.setattr(_PL, "crowded", lambda *a, **k: False)     # R6 ENV-03: about named bystanders only; a packed room is tested in test_round6_e
    g = mk()
    holder, other = [e for e in g.state["entities"].values() if e.get("type") == "npc"][:2]
    st = copy.deepcopy(g.state)
    for e in st["entities"].values():
        if e.get("type") == "npc":
            e["loc"] = "LOC-ELSEWHERE"
    here = st["entities"][g.pc]["loc"]
    st["entities"][holder["id"]].update(loc=here, home_loc="LOC-A", routine={"day": "A", "night": "B"})
    o = st["entities"][other["id"]]
    o.update(loc=here, home_loc="LOC-FAR", routine={"day": "X", "night": "Y"})
    st["clock"] = 12 * 60                                                    # midday, awake, not a housemate
    assert SOC.public(g.world(st), holder["id"])
    o["home_loc"] = "LOC-A"                                                  # shares the holder's home
    assert not SOC.public(g.world(st), holder["id"])
    o["home_loc"], o["routine"] = "LOC-FAR", {"day": "A", "night": "B"}      # shares the holder's routine
    assert not SOC.public(g.world(st), holder["id"])
    o["routine"] = {"day": "X", "night": "Y"}
    st["clock"] = 2 * 60                                                     # deep night: the other is in their own bed
    o["home_loc"] = here
    assert not SOC.public(g.world(st), holder["id"])
    o["home_loc"] = "LOC-FAR"                                                # but a stranger awake in the room still counts
    assert SOC.public(g.world(st), holder["id"])


def test_g4_not_here_hints_that_they_would_speak_privately():
    assert "in private" in SOC.SO["private_hint"] and "others listening" in SOC.SO["private_hint"]
    assert "alone" in SP.SCRIPTED_LINES["not_here"]


# ---- G6: values and fears can veto ----

def test_g6_a_close_friend_can_refuse_what_their_values_forbid():
    g = mk()
    s = next(e for e in g.state["entities"].values() if e.get("psychology"))
    st = copy.deepcopy(g.state)
    npc = st["entities"][s["id"]]
    npc["inventory"]["copper"] = 100
    npc["traits"] = dict.fromkeys(PSY.PER.NAMES, 0)
    npc["psychology"] = dict(npc["psychology"], values=["loyalty", "mercy", "family"], fears=["the river rising", "being found out"])
    st["relationships"][f"{npc['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0, "count": 9,
                                                  "first_seq": 0, "last_seq": 0, "reasons": {}}
    base = PSY.decide(g.world(st), npc["id"], "lend", None, 5)
    npc["psychology"] = dict(npc["psychology"], values=["profit", "safety", "family"], fears=["poverty", "being found out"])
    veto = PSY.decide(g.world(st), npc["id"], "lend", None, 5)
    assert base.choice == "accept" and veto.choice == "decline"
    assert round(base.score - veto.score, 3) == round(-PSY.PS["veto"]["value_conflict"] - PSY.PS["veto"]["fear_conflict"], 3)


def test_g6_no_psychology_profile_means_no_veto():
    g = mk()
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and not e.get("psychology"))
    d = PSY.decide(g.world(), npc["id"], "lend", None, 5)
    assert "values" not in d.reasons and "fears" not in d.reasons


# ---- G8: the question tic is retired at the voice card ----

def test_g8_voice_card_drops_the_question_tic():
    g = mk()
    npc = copy.deepcopy(first_npc(g))
    npc["voice"] = {"fingerprint": {"sentence_len": "short", "tic": "ends sentences with questions"}}
    card, _ = SP.voice_card(npc, g.world(), random.Random(1), "greet")
    assert "questions" not in card
    npc["voice"]["fingerprint"]["tic"] = "counts things"
    # round 5 (NPC-14): the tic is deliberately sparing, mentioned on a minority of plans
    cards = [SP.voice_card(npc, g.world(), random.Random(i), "greet")[0] for i in range(40)]
    assert any("counts things" in c for c in cards) and not all("counts things" in c for c in cards)
