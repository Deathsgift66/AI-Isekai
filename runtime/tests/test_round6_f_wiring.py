"""Round 6 F: wiring and contract tests that kill the survivors of the Round 6 mutation audit (MUT).

The pipeline is a chain `source -> contract field -> model_view -> _validate -> check`. Round 5 tested both ends and almost
never the joints, so a one-line break at a joint (a dropped `speech_history`, an unwired `check_structure`, `end_on` missing
from the view the provider receives) left the suite green. These tests assert WIRING and CONTRACTS, never exact wording:

  * every check runs inside `N._validate`, fed a violating segment list;
  * the contract and `model_view()` carry speech_history, remembered, refs.manner, voice, end_on, since_last_visit;
  * identity (who a line, a sheet or a history belongs to) is asserted with several NPCs present, from the event log, so a
    wrong-NPC mutant is caught by an identity assertion and not by a fail-closed invariant;
  * three synthetic fixtures reach branches no seeded campaign reaches (salience ordering, NPC secrets in recall, return_diff).

Each test names the mutants (benchmarks/narration_eval/mutation/narration_mutants.py) it is meant to kill.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import random

import pytest

from benchmarks.narration_eval import fixtures as FX
from runtime import llm, narration as N, place as PL, portrait as POR, prose as P, recall as RCL, relationships as REL, speech as SP
from runtime import security as SEC, seed as S, turn

BRIEF = S.load_brief(FX.REPO / FX.BRIEF)


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)       # scripted turns run faster than the 12-a-minute limiter


def make(seed: str = "r6f"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=lambda: "2026-11-04T00:00:00Z")


def role(g, r):
    return next(e for e in g.state["entities"].values() if e.get("role") == r)


def contract(g) -> N.NarrationContract:
    return N.NarrationContract(**g.store.get_meta("last_contract")["contract"])


def contract_dict(g) -> dict:
    return g.store.get_meta("last_contract")["contract"]


# ============================================================================ M20: the loop breaker's question key

def test_six_unrelated_unknown_questions_never_end_the_talk():
    """M20. A topicless question is keyed on its own words. Keyed on "" instead, the third different question the innkeeper has no
    view on reads as a repeat and the conversation is ended."""
    g = make("m20")
    npc = role(g, "innkeeper")
    hist, w = [], g.world()
    qs = ["do dragons sleep under the mountain?", "why is the sky so blue today?", "can fish really drown?",
          "is a whale bigger than a ship?", "do you like singing songs?", "what colour are the tiles?"]
    for i, q in enumerate(qs):
        p = SP.plan(dataclasses.replace(w, turn=10 + i), npc["id"], q, q, 10 + i, hist)
        # the act is R6B's in-role reply (small_talk, or the NPC's own news), no longer dont_know; the intent is the loop
        # breaker's: a new question is never a repeat, and this innkeeper's patience outlasts six questions
        assert p.leave_reason != "repeat" and p.act not in ("leave", "refuse"), (q, p.act, p.leave_reason)
        hist += [{"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": q, "t": g.state["clock"]},
                 {"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]}]


def test_the_same_unknown_question_repeated_still_ends_the_talk():
    """The other side of M20: the key must still make a REPEATED question repeat (the loop breaker is not simply disabled)."""
    g = make("m20b")
    npc = role(g, "innkeeper")
    hist, acts, w = [], [], g.world()
    for i in range(8):
        q = "do dragons sleep under the mountain?"
        p = SP.plan(dataclasses.replace(w, turn=20 + i), npc["id"], q, q, 20 + i, hist)
        acts.append((p.act, p.leave_reason))
        hist += [{"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": q, "t": g.state["clock"]},
                 {"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]}]
    # the first answer is R6B's in-role reply (no longer dont_know); the repeat, not patience, ends it
    assert acts[0][0] not in ("leave", "refuse") and ("leave", "repeat") in acts and acts[-1][0] in ("leave", "refuse"), acts


# ============================================================================ M03g: remembered reaches the contract

def test_the_pcs_own_memory_of_a_gift_reaches_the_narrator_contract():
    """M03g. `contract.remembered` was empty at baseline whenever nobody spoke, and the only assertion was a negative one over it."""
    g = make()
    g.play("give 2 copper to the innkeeper")
    g.play("look at the innkeeper")
    c = contract_dict(g)
    gifts = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("to") == role(g, "innkeeper")["id"]]
    assert gifts, "oracle: the gift is in the event log"
    assert any(str(gifts[0]["payload"]["qty"]) + " copper" in x for x in c["remembered"]), c["remembered"]


# ============================================================================ M02b, M08d: speech_history, per speaker

def test_speech_history_is_filled_from_the_log_and_keyed_per_speaker():
    """M02b, M08d. Three people are present; one has spoken to the PC. The history in the contract is that person's own lines,
    taken from the event log, and nobody else's."""
    g = make()
    present_before = [p["id"] for p in g.world().present()]
    assert len(present_before) >= 2, "a multi-NPC scene"
    inn = role(g, "innkeeper")["id"]
    g.play('say "good morning" to the innkeeper')
    g.play('ask the innkeeper "how much is a room?"')
    h = contract_dict(g)["speech_history"]
    spoken = [e for e in g.store.events() if e["kind"] == "utterance" and e["payload"]["speaker"] == inn]
    assert spoken and h.get(inn), (spoken, h)
    logged_texts = {e["payload"]["text"] for e in spoken}
    assert all(any(t in line or line in t for t in logged_texts) for line in h[inn]), (h[inn], logged_texts)
    others = [k for k in h if k != inn]
    assert others and all(h[k] == [] for k in others), h        # nobody else has spoken to the PC


def test_each_present_npc_gets_their_own_history_not_the_first_ones():
    """M08d from the other side: both of two present NPCs have spoken; each history holds only that speaker's lines."""
    g = make()
    present = [p["id"] for p in g.world().present()]
    a, b = present[0], present[1]
    st = FX.Stage(g)
    for who, text in ((a, "first speaker line zebra"), (b, "second speaker line quartz")):
        st.raw("utterance", {"speaker": who, "listener": g.pc, "act": "chat", "text": text}, parts=[(who, "actor"), (g.pc, "target")],
               summary=f"{who} speaks")
    st.commit()
    g.play("look around")
    h = contract_dict(g)["speech_history"]
    assert any("zebra" in x for x in h.get(a, [])) and not any("quartz" in x for x in h.get(a, [])), h
    assert any("quartz" in x for x in h.get(b, [])) and not any("zebra" in x for x in h.get(b, [])), h


# ============================================================================ M07b, M08b: refs, manner and stance by person

def _go_to(g, npc_id):
    r = g.play("go to " + g.state["entities"][g.state["entities"][npc_id]["loc"]]["name"])
    assert r.kind == "turn", r.text


def test_manner_shows_the_feeling_of_the_person_who_has_it_and_only_them():
    """M07b, M08b. The gate warden shows feeling openly ("to anyone, loudly") and holds a betrayal grudge built from real events; the
    scribe beside them feels nothing. The reference sheet's `manner` names the warden's feelings on the warden's line and on no
    one else's, so a sheet read from the wrong person (M08b) or left blank (M07b) fails on an identity assertion."""
    from benchmarks.narration_eval import fixtures as FX
    from runtime import affect as AFF
    fx = FX.former_friends(who="gate warden")
    g, warden = fx.game, fx.ids["npc"]
    _go_to(g, warden)
    g.play("look around")
    present = [p["id"] for p in g.world().present()]
    scribe = next(p for p in present if p != warden)
    assert len(present) >= 2
    felt = {e for e, i, _ in AFF.felt(g.state, warden, g.state["clock"], g.pc)}
    assert felt & {"resentment", "anger", "suspicion"}, felt        # oracle: the break-promise events gave the warden a grudge
    assert not AFF.felt(g.state, scribe, g.state["clock"], g.pc)
    refs = {r["id"]: r for r in contract_dict(g)["refs"]}
    assert any(e in refs[warden]["manner"] for e in felt), (felt, refs[warden]["manner"])
    assert not any(e in refs[scribe]["manner"] for e in felt), (felt, refs[scribe]["manner"])
    assert refs[warden]["manner"] != refs[scribe]["manner"]


def test_stance_is_described_for_each_person_from_their_own_bond():
    """M08b stance half. Two people the PC has met stand side by side, one a friend by recorded events and one not: each sheet line
    carries its own person's stance."""
    from benchmarks.narration_eval import fixtures as FX
    g = make()
    inn, other = (p["id"] for p in g.world().present()[:2])
    st = FX.Stage(g)
    for ax in ("affection", "trust", "respect"):
        st.raw("time_pass", {"reason": "time together"}, parts=[(inn, "actor"), (g.pc, "actor")], dur=30)
        FX.relate(st, inn, g.pc, ax, 3, st.code())
    st.commit()
    for p in (inn, other):
        g.play(f'ask the {g.state["entities"][p]["role"]} "what is your name?"')
    g.play("look around")
    assert {inn, other} <= g.met
    refs = {r["id"]: r for r in contract_dict(g)["refs"]}
    assert REL.stage(g.state, inn, g.pc) != REL.stage(g.state, other, g.pc)
    assert refs[inn]["stance"] == POR.describe(g.state, inn, g.pc, g.memory.db, g.region)["text"] != ""
    assert refs[other]["stance"] == POR.describe(g.state, other, g.pc, g.memory.db, g.region)["text"]
    assert refs[inn]["stance"] != refs[other]["stance"]


def test_the_speech_plan_belongs_to_the_addressed_npc():
    """M08a with several NPCs present: the beat's speaker is the person addressed, and the plan is built for them (its voice and
    mood are theirs), so the check is an identity assertion, not the fail-closed 'cannot happen' of the invariant check."""
    g = make()
    present = [p["id"] for p in g.world().present()]
    assert len(present) >= 2
    inn = role(g, "innkeeper")["id"]
    r = g.play('ask the innkeeper "how much is a room?"')
    assert r.kind == "turn", r.text
    beats = [b for b in contract_dict(g)["beats"] if b.get("speech")]
    assert beats and all(b["speaker"] == inn for b in beats), [(b["speaker"], b["speech"].get("act")) for b in beats]
    w = g.world()
    expect = SP.plan(w, inn, "how much is a room?", 'ask the innkeeper "how much is a room?"', w.turn, [])
    assert beats[0]["speech"]["voice"].split(";")[0] == expect.voice.split(";")[0]
    spoken_by = {e["payload"]["speaker"] for e in g.store.events() if e["kind"] == "utterance" and e["turn"] == g.store.last_turn()}
    assert spoken_by <= {inn, g.pc}, spoken_by


# ============================================================================ M01c, M12i, M17c: what the model is shown

def test_model_view_carries_voice_end_on_and_the_return_diff():
    """M01c, M12i, M17c. The contract computes them; `model_view()` is what the provider receives. Presence is asserted."""
    g = make()
    g.play('say "good morning" to the innkeeper')
    c0 = contract(g)
    assert c0.end_on, "the contract carries an ending hint"
    assert c0.model_view().get("end_on") == c0.end_on
    c = dataclasses.replace(c0, return_diff=["a stall opened by the gate"])
    v = c.model_view()
    sp = next(b["speech"] for b in v["beats"] if b.get("speech"))
    assert sp["voice"] and sp["voice"].startswith("register:"), sp
    assert v["since_last_visit"] == ["a stall opened by the gate"]


def test_the_assembled_request_contains_the_view_fields():
    """The same fields, in the request text the provider was actually sent (not only in the dataclass)."""
    g = make()
    g.play('say "good morning" to the innkeeper')
    req = g.provider.calls[-1]
    m = req.messages[-1]["content"]
    body = json.loads(m.split("<contract>")[1].split("</contract>")[0])
    c = contract(g)
    assert body.get("end_on") == c.end_on
    assert any(b.get("speech", {}).get("voice") for b in body["beats"] if b.get("speech"))


# ============================================================================ validator wiring (M09a/b, M10c, X25-X27, X29-X32, X46)

@pytest.fixture(scope="module")
def spoken():
    g = make("wire")
    g.play('say "good morning" to the innkeeper')
    g.play('ask the innkeeper "how much is a room?"')
    c = contract(g)
    raw = N.scripted_narrator(N.build_request(c)).replace("<|end_scene|>", "").strip()
    segs, _ = P.parse(raw)
    return c, N.runner_segments(c) + segs


def _kinds(c, segs):
    return {f.kind for f in N._validate(c, segs)}


def _with(segs, i, text):
    s2 = copy.deepcopy(segs)
    s2[i].text = text
    return s2


def _speech_index(segs) -> int:
    return next(i for i, s in enumerate(segs) if s.kind == "speech" and s.source != "runner")


def _stop_index(segs) -> int:
    return max(i for i, s in enumerate(segs) if s.kind == "stop")


def test_the_baseline_scene_is_clean(spoken):
    c, base = spoken
    assert _kinds(c, base) == set()


LONG = '"' + "Room night costs four copper and that is the whole of it as far as I know about it friend " * 3 + '"'


def _full_name_shortened(c, s):
    full = c.refs[0]["full"]
    i = _stop_index(s)
    return s[:i] + [P.Segment("narrate", f"{full} wipes a cup.", source="model"), P.Segment("stop", f"{full} looks away.", beat="b1", source="model")]


WIRING = [
    # (id of the check wired, mutates the clean scene, finding kind it must produce)
    ("check_plans", lambda c, s: _with(s, _speech_index(s), '"That will be 40 copper, friend."'), "plan_invented_amount"),
    ("check_lines", lambda c, s: _with(s, _speech_index(s), LONG), "speech_too_long"),
    ("voice_targets", lambda c, s: _with(s, _speech_index(s), LONG), "voice_drift"),
    ("invented_names", lambda c, s: _with(s, _stop_index(s), "Brandir Quillfeather the cooper waves from the corner."), "invented_name"),
    ("check_leaks", lambda c, s: _with(s, _stop_index(s), "The PC is in PC-000001 now and the speech plan says so."), "meta_leak"),
    ("check_structure", lambda c, s: s[:_stop_index(s)], "stop_not_last"),
    ("check_anchors", lambda c, s: _with(s, _stop_index(s), "Rain taps the shutters."), "beat_unanchored"),
    ("check_interiority", lambda c, s: _with(s, _stop_index(s), "The innkeeper thinks about your coin and wonders why you came."), "npc_interiority"),
    ("fix_naming", _full_name_shortened, "full_name_shortened"),
    ("variety.check", lambda c, s: s, "worn_phrase"),
]


@pytest.mark.parametrize("name,mutate,kind", WIRING, ids=[w[0] for w in WIRING])
def test_validate_runs_each_check(spoken, name, mutate, kind):
    """Every check is reachable from `_validate`: a violating scene yields its finding. Dropping a call, or a contract that stops
    carrying a check's input (`voice_targets`, `speech_history`), makes the finding disappear."""
    c, base = spoken
    if name == "variety.check":
        c = dataclasses.replace(c, avoid={"avoid_phrases": ["for a moment"]})
        segs = _with(base, _stop_index(base), "For a moment the innkeeper wipes a cup, and for a moment the room is still.")
    else:
        if name == "fix_naming":
            c = dataclasses.replace(c, refs=[dict(r, known=True) for r in c.refs])
        segs = mutate(c, copy.deepcopy(base))
    assert kind in _kinds(c, segs), (name, _kinds(c, segs))


def test_a_repeated_line_is_found_through_the_contracts_speech_history(spoken):
    """M02b through the validator: the contract's own `speech_history` feeds `repeated_line`."""
    c, base = spoken
    i = _speech_index(base)
    said = base[i].text
    inn = base[i].speaker
    c2 = dataclasses.replace(c, speech_history={**c.speech_history, inn: [said.strip('"')]})
    kinds = _kinds(c2, base)
    c3 = dataclasses.replace(c, speech_history={})
    assert "repeated_line" in kinds and "repeated_line" not in _kinds(c3, base), kinds


def test_validate_flags_an_echo_of_the_players_words():
    """X29. Restating the player is flagged through the validator."""
    g = make()
    g.play('ask the innkeeper "how much is a room?"')
    c = dataclasses.replace(contract(g), player_text="ask the innkeeper how much a room costs for the night")
    raw = N.scripted_narrator(N.build_request(c)).replace("<|end_scene|>", "").strip()
    segs, _ = P.parse(raw)
    segs = N.runner_segments(c) + segs
    segs[-1].text = "You ask how much a room costs for the night, and the innkeeper hears how much a room costs."
    assert "echo" in _kinds(c, segs)


def test_validate_flags_a_conflicting_detail():
    """M10b. A narrated detail contradicting an established one is a conflict."""
    g = make()
    g.play('ask the innkeeper "how much is a room?"')
    c = contract(g)
    inn = role(g, "innkeeper")["id"]
    c = dataclasses.replace(c, continuity={**c.continuity, "details": {inn: {"voice": "gruff"}}, "allowed": [*c.continuity["allowed"], inn]})
    raw = N.scripted_narrator(N.build_request(c)).replace("<|end_scene|>", "").strip()
    segs, _ = P.parse(raw)
    segs = N.runner_segments(c) + [P.Segment("detail", "voice = reedy", speaker=inn, source="model")] + segs
    assert "detail_conflict" in _kinds(c, segs)


# ============================================================================ Round 5 additions: voice, portrait, place card

def _with_rel(g, npc_id, **ax):
    st = dict(g.state)
    base = {"trust": 0, "affection": 0, "respect": 0, "resentment": 0, "fear": 0, "count": 0}
    st["relationships"] = {**st["relationships"], f"{npc_id}|{g.pc}": {**base, **ax}}
    return st


def test_voice_card_carries_the_familiar_stage():
    """X02. Built from a stage that came out of the relationship axes (the stage is asserted, not assumed)."""
    g = make("x02")
    npc = role(g, "innkeeper")
    st = _with_rel(g, npc["id"], trust=2, affection=2, count=12)
    assert REL.stage(st, npc["id"], g.pc) == "close friend"
    voice, _ = SP.voice_card(npc, g.world(st), random.Random(0), "greet")
    assert "speaks freely and warmly" in voice, voice


def test_voice_card_for_a_stranger_has_no_familiar_clause():
    g = make("x02b")
    npc = role(g, "innkeeper")
    voice, _ = SP.voice_card(npc, g.world(), random.Random(0), "greet")
    assert "speaks freely and warmly" not in voice


def test_voice_card_carries_the_outlook():
    """X48."""
    g = make("x48")
    npc = role(g, "innkeeper")
    npc = dict(npc, psychology=dict(npc.get("psychology", {}), slant="suspicious"))
    voice, _ = SP.voice_card(npc, g.world(), random.Random(0), "greet")
    assert "outlook: suspicious" in voice, voice


def test_portrait_notes_the_gap_since_the_last_talk():
    """X04."""
    g = make()
    inn = role(g, "innkeeper")["id"]
    g.play('say "good morning" to the innkeeper')
    st = _with_rel(g, inn, trust=1, affection=1, count=6)
    st["clock"] = g.state["clock"] + 6 * 1440
    d = POR.describe(st, inn, g.pc, g.memory.db, g.region)
    assert "has not seen you in" in d["text"], d
    near = dict(st, clock=g.state["clock"] + 5)
    assert "has not seen you in" not in POR.describe(near, inn, g.pc, g.memory.db, g.region)["text"]


def test_place_card_includes_how_strangers_see_the_pc():
    """X09."""
    g = make()
    here = g.state["entities"][g.pc]["loc"]
    lines = PL.card_lines(g.seed, g.region, g.state, here, g.state["clock"], "clear", g.pc)
    assert any(x.startswith("Strangers see the PC") for x in lines), lines


def test_same_terrain_same_kind_settlements_differ():
    """M11a. Settlements that share terrain and size still draw their own landscape."""
    g = make("m11a")                                              # a region with two mountain towns and two mountain villages
    groups = {}
    for s in g.region["settlements"]:
        groups.setdefault((s["terrain"], s["kind"]), []).append(json.dumps(PL.profile(g.seed, g.region, s["id"])["landscape"], sort_keys=True))
    pairs = {k: v for k, v in groups.items() if len(v) >= 2}
    assert pairs
    assert all(len(set(v)) == len(v) for v in pairs.values()), {k: len(set(v)) for k, v in pairs.items()}


# ============================================================================ recall: M05f2, M03c, M05e, M17b (synthetic fixtures)

def test_unperceived_event_found_by_keyword_is_not_recalled():
    """M05f2. A full-text hit on an event the viewer never perceived is not theirs to recall."""
    g = make()
    inn = role(g, "innkeeper")["id"]
    g.play("give 2 copper to the innkeeper")
    db = g.memory.db
    unseen = db.execute("SELECT e.seq, e.summary FROM event e WHERE e.kind NOT IN ('roll','claim','time_pass','advance','economy','relate','learn','adapt','agenda') "
                        "AND NOT EXISTS (SELECT 1 FROM observation o WHERE o.seq=e.seq AND o.entity_id=?) AND length(e.summary) > 12", (inn,)).fetchall()
    assert unseen
    w = g.world()
    for seq, summary in unseen[:20]:
        word = max((x for x in summary.split() if x.isalpha()), key=len)
        pk = RCL.packet(g.memory, w, inn, RCL.cues(w, f"did you hear about {word}", [g.pc]), 12)
        assert all(e.seq != seq for e in pk), (seq, summary)


def test_salience_orders_equally_cued_events():
    """M03c. Two events with the same cue and the same strength (the referee's view: strength 1) differ only in salience; the
    important one comes first even though it is the OLDER (the tie-break would otherwise put the newest first)."""
    fx = FX.none()
    g = fx.game
    inn = role(g, "innkeeper")
    inn_c = inn.get("inventory", {}).get("copper", 0)
    mine = g.state["entities"][g.pc].get("inventory", {}).get("copper", 0)
    assert mine >= 2
    st = FX.Stage(g)
    cur = [inn_c, mine]
    for qty, sal in ((1, 4), (1, 1)):                    # the important one first (older), the trivial one after (newer)
        st.raw("transfer", {"itype": "copper", "qty": qty, "from": g.pc, "to": inn["id"]},
               changes=[(g.pc, "inventory.copper", "inc", cur[1], cur[1] - qty), (inn["id"], "inventory.copper", "inc", cur[0], cur[0] + qty)],
               parts=[(g.pc, "actor"), (inn["id"], "target")], salience=sal, summary=f"PC gives {qty} copper to the innkeeper (salience {sal})")
        cur = [cur[0] + qty, cur[1] - qty]
    st.commit()
    w = g.world()
    c = RCL.cues(w, "", [])
    c = dict(c, targets=[], named=[], present=[inn["id"]])
    pk = [e for e in RCL.packet(g.memory, w, None, c, 6) if e.kind == "transfer"]
    assert len(pk) == 2, pk
    assert "salience 4" in json.dumps([x for x in g.store.events() if x["seq"] == pk[0].seq]), pk
    assert pk[0].seq < pk[1].seq and pk[0].score > pk[1].score


def test_an_npcs_secret_does_not_reach_the_narrator_until_the_pc_knows_it():
    """M05e. A secret event of a kind recall does NOT skip (a theft) that an NPC perceived and the PC did not: it is absent from the
    NPC-viewer packet. (In a seeded campaign every secret event is a skipped kind, so the guard is otherwise unreachable.)"""
    fx = FX.none()
    g = fx.game
    thief = role(g, "fence")
    victim = role(g, "stallholder")
    vc, tc = victim.get("inventory", {}).get("copper", 0), thief.get("inventory", {}).get("copper", 0)
    assert vc >= 1
    st = FX.Stage(g)
    st.raw("transfer", {"itype": "copper", "qty": 1, "from": victim["id"], "to": thief["id"], "covert": True},
           changes=[(victim["id"], "inventory.copper", "inc", vc, vc - 1), (thief["id"], "inventory.copper", "inc", tc, tc + 1)],
           parts=[(thief["id"], "actor"), (victim["id"], "target")], vis="secret", salience=3, summary="the fence lifts a copper from the stallholder")
    st.commit()
    seq = g.state["seq"]
    db = g.memory.db
    assert db.execute("SELECT 1 FROM observation WHERE seq=? AND entity_id=?", (seq, thief["id"])).fetchone(), "oracle: the thief perceived it"
    assert not db.execute("SELECT 1 FROM observation WHERE seq=? AND entity_id=?", (seq, g.pc)).fetchone(), "oracle: the PC did not"
    w = g.world()
    c = dict(RCL.cues(w, "", [thief["id"]]), targets=[thief["id"]], present=[thief["id"]])
    pk = RCL.packet(g.memory, w, thief["id"], c, 8)
    assert all(e.seq != seq for e in pk), [(e.seq, e.text) for e in pk]
    # control: the referee's view (no viewer) is allowed the truth, so the filter, not the fixture, is what hides it
    assert any(e.seq == seq for e in RCL.packet(g.memory, w, None, c, 8))


def test_public_happenings_since_the_pc_left_appear_in_return_diff():
    """M17b. A public `life` event at the PC's old location after the PC left, then the PC returns a few days later."""
    fx = FX.none()
    g = fx.game
    inn = role(g, "innkeeper")
    home = g.state["entities"][g.pc]["loc"]
    other = next(s["id"] for s in g.region["settlements"] if s["id"] != g.region and s["id"] != home and s["id"] != home)
    assert g.play("go to " + g.state["entities"][other]["name"]).kind == "turn"
    away_t = g.state["clock"]
    st = FX.Stage(g, dt=3 * 1440)
    st.raw("life", {"entity": inn["id"], "step": "wedding"}, parts=[(inn["id"], "actor")], loc=home, vis="public", salience=3,
           summary="the innkeeper's daughter weds at the Broken Oak")
    st.commit()
    ev = g.store.events()[-1]
    assert ev["location_id"] == home and ev["t_start"] > away_t, "oracle: a public event at the old place after the PC left"
    g.state = dict(g.state, entities={**g.state["entities"], g.pc: dict(g.state["entities"][g.pc], loc=home)})
    w = g.world()
    out = RCL.return_diff(g.memory, w, away_t)
    assert any("weds" in x for x in out), out


# ============================================================================ weak kills made direct (M04, M01a, X49, M03f, M12h)

def test_voice_profiles_are_per_npc_and_follow_the_recorded_fingerprint():
    """M04, M01a, X49. Not every NPC may speak alike, and an NPC's sentence target comes from THEIR recorded fingerprint
    (short < long), not from a constant."""
    from runtime import voice as VO
    g = make("voices")
    w = g.world()
    npcs = [e for e in g.state["entities"].values() if e.get("type") == "npc"]
    profs = {e["id"]: VO.profile(e, w) for e in npcs}
    assert len({json.dumps(p, sort_keys=True) for p in profs.values()}) >= len(npcs) // 2, "voices must differ across people"
    assert len({p["example"] for p in profs.values()}) > 1
    by_len = {}
    for e in npcs:
        by_len.setdefault(e.get("voice", {}).get("fingerprint", {}).get("sentence_len", "medium"), []).append(SP.sentence_target(e, g.seed))
    assert len({v for vs in by_len.values() for v in vs}) > 1, by_len
    if "short" in by_len and "long" in by_len:
        assert max(by_len["short"]) < max(by_len["long"]), by_len


def test_the_contract_carries_each_present_npcs_own_sentence_target_and_voice():
    g = make("voices2")
    inn = role(g, "innkeeper")
    g.play('ask the innkeeper "how much is a room?"')
    d = contract_dict(g)
    assert d["voice_targets"][inn["id"]] >= 3
    sp = next(b["speech"] for b in d["beats"] if b.get("speech"))
    assert sp["voice"] and "register:" in sp["voice"]


def test_model_view_carries_remembered_and_avoid():
    """M03f, M12h. What the narrator is shown includes the memories and the things to avoid, in the same number."""
    g = make()
    g.play("give 2 copper to the innkeeper")
    g.play("look at the innkeeper")
    c = contract(g)
    assert c.remembered
    c = dataclasses.replace(c, avoid={"avoid_phrases": ["for a moment"], "avoid_closing": "a question"})
    v = c.model_view()
    assert len(v["remembered"]) == len(c.remembered)
    assert "for a moment" in json.dumps(v["avoid"])
