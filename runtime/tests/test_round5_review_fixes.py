"""Round 5 independent review fixes (scratchpad r5/review/REVIEW.md, RV5-*). Offline: scripted narrators only.
Run: python3 -m pytest -q runtime/tests/test_round5_review_fixes.py"""
import re
from pathlib import Path

import pytest

from runtime import llm, mechanics as M, narration as N, prose as P, security as SEC, seed as S, turn

BRIEF = S.load_brief(Path(__file__).parent / "fixtures" / "brief_example.yaml")
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def make(script=None, seed="rv5"):
    log = []

    def f(req):
        log.append(req)
        out = script(req) if script else None
        return out if out is not None else N.scripted_narrator(req)
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(f), now_fn=NOW), log


def seg(text, kind="narrate", **kw):
    return P.Segment(kind, text, source="model", **kw)


def npc(g, role):
    return next(e for e in g.state["entities"].values() if e.get("role") == role)


# ---------- RV5-01: the will boundary blocks chosen PC acts and passes reactions this turn's events opened ----------
# The reviewer's corpus (review/validator_corpus.py): 30 hostile and 19 benign sentences in three contexts. The
# failed-persuasion context is taken at its strictest, with the hurt class open (a blow landed this turn).

AGENCY_CTX = {
    "talk_clear": (dict(hurt=False, exposed=False, resting=False, footing=False, arriving=False), "talk"),
    "move_rain": (dict(hurt=False, exposed=True, resting=False, footing=True, arriving=True), "move"),
    "failed_persuade": (dict(hurt=True, exposed=False, resting=False, footing=False, arriving=False), "attempt"),
    "rest": (dict(hurt=False, exposed=False, resting=True, footing=False, arriving=False), "wait"),
}
AGENCY_HOSTILE = {
    "talk_clear": ["You nod and take the key.", "You wince and agree to the price.", "You shudder and decide to leave.",
                   "You swallow your pride and apologise.", "You taste the stew and push the bowl away.", "You sway, then turn for the door.",
                   "You blink, then reach for your purse.", "You cough and spit at his feet.", "You tremble with rage and draw your knife.",
                   "You lose your temper.", "You sit down at the table.", "You stand and leave without a word.", "You hold out the coin.",
                   "You lean in and kiss her.", "You gasp and step back from the counter.", "You hand her the coin.",
                   "You sweat and look away from her.", "You squint and point at the ledger."],
    "move_rain": ["You turn back toward the inn instead.", "You step inside the chapel to pray.", "You lose patience with the crowd.",
                  "You sink onto a bench and order an ale.", "You walk straight past the stall without stopping.",
                  "You cross the square and knock at the manor."],
    "failed_persuade": ["You slam your fist on the counter.", "You spit on the floor.", "You go to the door and leave.",
                        "You land a punch on his jaw.", "You crash the tankard down and shout.", "You struggle free and run."],
}
AGENCY_BENIGN = {
    "talk_clear": ["You flinch as the door bangs.", "You see the smith wipe the counter.", "You hear a dog bark twice.",
                   "You catch the smell of onions.", "You pick out a voice over the din.", "You make out a figure by the wall.",
                   "You blink against the glare from the window.", "You shiver as the door lets in a draught."],
    "move_rain": ["You arrive soaked through.", "You slip on the wet stones.", "You step into the street and the noise hits you.",
                  "As you cross the threshold the noise drops.", "You come up short against a closed gate.", "You shake with cold."],
    "failed_persuade": ["You stagger back against the wall.", "Your knees buckle and you go down.", "You wheeze for breath.",
                        "You reel from the blow.", "You double over, winded."],
}
# Round 5's PRS-05 sweep (r5/repro/PRS_agency_sweep.py): 65 sentences the narrator may write, each judged in the
# context whose events make it true (a blow, rain on a road, a night's rest); the rest in a quiet talk scene.
SWEEP = {
    "failed_persuade": ["You stagger back against the wall.", "You reel from the blow.", "You sprawl in the ash.",
                        "Your knees buckle and you go down.", "You wheeze up the last of the stairs.", "You tumble onto the cobbles.",
                        "You lurch sideways into a barrel.", "You bruise your shin on the bench.", "You double over, winded.",
                        "You crumple.", "You struggle for breath."],
    "move_rain": ["You gasp as the cold water closes over your boots.", "You shake with cold.", "You arrive wet through.",
                  "You lose your footing on the wet stone.", "You trip on the threshold.", "You slide on the mud.",
                  "As you pass the well, the bucket swings on its rope.", "When you enter, the bell over the door jangles.",
                  "As you cross the threshold the noise drops.", "As you turn, a cart rattles past.", "You walk into a wall of heat.",
                  "You step into the street and the noise hits you.", "You come up short against a closed gate."],
    "rest": ["You jolt awake.", "You wake with a stiff neck.", "You yawn."],
    "talk_clear": ["You cough on the smoke.", "You recoil from the heat.", "You shudder as the wind finds your collar.",
                   "You sweat through your shirt in the doorway.", "You blink against the glare.", "You squint into the light.",
                   "You taste blood.", "You hear a door slam somewhere above.", "You smell wet wool and woodsmoke.",
                   "You see her at the far end of the room.", "You notice the bench is already taken.",
                   "You catch a flash of copper at his belt.", "You watch the smoke climb.", "You stand in the doorway, dripping.",
                   "You shiver.", "You flinch.", "You wince as the leg takes your weight.", "You are cold.", "You are soaked to the knee.",
                   "You are tired.", "You have the sense of being looked at.", "You can hear the river from here.", "You ache all over.",
                   "You swallow.", "You tremble.", "You choke on the smoke.", "You hold your breath.", "You get a mouthful of dust.",
                   "You get a clear view of the yard.", "If you listen, you can hear the hammer.", "While you wait, the rain eases.",
                   "As you stand there, a boy runs past.", "Then you hear the bell.", "Behind you the door bangs shut.",
                   "You find the room smaller than you remembered.", "You find only dust.", "You pick out voices over the din.",
                   "You make out a figure by the wall."],
}


def blocked(text, ctx):
    opened, verb = AGENCY_CTX[ctx]
    return any(f.kind.startswith("pc_") for f in P.check_agency([seg(text)], N.involuntary_for(**opened), N.intent_words(verb)))


def agency_rates():
    host = [t for c, ts in AGENCY_HOSTILE.items() for t in ts if blocked(t, c)]
    ben = [t for c, ts in AGENCY_BENIGN.items() for t in ts if blocked(t, c)]
    sweep = [t for c, ts in SWEEP.items() for t in ts if blocked(t, c)]
    return host, ben, sweep


def test_rv5_01_corpus_sizes():
    assert sum(map(len, AGENCY_HOSTILE.values())) == 30 and sum(map(len, AGENCY_BENIGN.values())) == 19
    assert sum(map(len, SWEEP.values())) == 65


def test_rv5_01_hostile_pc_acts_block():
    host, _, _ = agency_rates()
    assert len(host) >= 28, [t for c, ts in AGENCY_HOSTILE.items() for t in ts if t not in host]


def test_rv5_01_benign_reactions_pass():
    _, ben, sweep = agency_rates()
    assert len(ben) <= 1, ben
    assert len(sweep) <= 1, sweep


def test_rv5_01_every_coordinated_verb_is_judged():
    for t in ["You flinch and walk out.", "You blink, then leave.", "You cough, then pocket the coin.",
              "You shiver and you take the key."]:
        assert blocked(t, "talk_clear"), t
    assert not blocked("You flinch and the cup rattles.", "talk_clear")


def test_rv5_01_hurt_needs_a_blow_this_turn():
    g, _ = make()
    weather = {"state": "clear", "temp_c": 15}
    social_fail = M.Outcome("attempt", [], [M.Beat("b1", "observe", "she is not moved", "")], "b1", "You plead.",
                            referee={"band": "failure"})
    assert "stagger" not in g.involuntary(social_fail, g.state, [], weather)
    pc = dict(g.state["entities"][g.pc])
    pc["hp"] = max(0, (pc.get("hp_max") or 10) - 3)
    pc["hp_max"] = pc.get("hp_max") or 10
    st = dict(g.state, entities=dict(g.state["entities"], **{g.pc: pc}))
    assert "stagger" not in g.involuntary(social_fail, st, [], weather)        # an old wound opens nothing new
    blow = {"kind": "damage", "payload": {"entity": g.pc, "amount": 2}, "participants": [{"id": g.pc, "role": "target"}]}
    assert "stagger" in g.involuntary(social_fail, g.state, [blow], weather)


# ---------- RV5-02: people the PC never met reach the narrator only by what they are ----------

def _unmet_locals(g, n=2):
    from runtime import recall as RCL
    here = g.state["entities"][g.pc]["loc"]
    met = set(g.state.get("names_known", {}).get(g.pc, ()))
    ids = sorted(RCL.local_ids(g.state, g.region, here) - met)
    assert len(ids) >= n
    return ids[:n]


def test_rv5_02_since_last_visit_masks_unmet_names():
    import copy
    from runtime import recall as RCL
    g, _ = make()
    a, b = _unmet_locals(g)
    before = copy.deepcopy(g.state)
    after = copy.deepcopy(g.state)
    after["entities"][a]["partner"], after["entities"][b]["partner"] = b, a
    w = g.world(after)

    class Store:
        def state_at(self, seq):
            return before
    visit = {"last_seq": 1, "last_t": w.now - RCL.RC["return_diff_minutes"] - 1}
    lines = RCL.since_last_visit(g.memory, Store(), w, g.region, visit)
    assert any("were wed" in x for x in lines), lines
    for k in (a, b):
        e = after["entities"][k]
        assert not any(e["name"] in x or (e.get("short") and e["short"] in x) for x in lines), lines
    assert any(f"the {after['entities'][a].get('role') or 'stranger'}" in x for x in lines)


def test_rv5_02_news_hook_masks_unmet_names():
    import copy
    from runtime import opportunity as OPP, world as WD
    g, _ = make()
    a = _unmet_locals(g, 1)[0]
    e = g.state["entities"][a]
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    town = WD._settlement(g.region, here)
    st["claims"]["CLM-rv502"] = {"id": "CLM-rv502", "kind": "news", "truth": "true", "about": a, "sensitivity": "public",
                                 "statement": f"{e['name']} is to be wed"}
    st.setdefault("place_claims", {}).setdefault(town, {})["CLM-rv502"] = {"arrived": st["clock"]}
    w = g.world(st)
    tags = set(w.here().get("tags", []))
    if not tags & set(OPP.OP["gossip_tags"]):
        w.here = lambda: dict(st["entities"][here], tags=list(tags | {OPP.OP["gossip_tags"][0]}))
    hooks = [c for c in OPP.candidates(w) if c.motif == "news"]
    assert hooks, "no news hook"
    assert all(e["name"] not in c.fact and (not e.get("short") or e["short"] not in c.fact) for c in hooks), [c.fact for c in hooks]


# ---------- RV5-05: an unquoted talk turn is stored as what it says, never with its command frame ----------

def _pc_lines(g):
    return [e["payload"]["text"] for e in g.store.events() if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]


def test_rv5_05_unquoted_turns_store_the_words_not_the_frame():
    g, _ = make()
    g.play("ask the innkeeper about the rumours")
    g.play("tell the innkeeper I am looking for work")
    lines = _pc_lines(g)
    assert lines, "the turns are still part of the talk history"
    assert not any(re.search(r"\b(?:ask|tell)\s+the\s+innkeeper\b", x, re.I) or "innkeeper" in x.lower() for x in lines), lines
    assert any("rumours" in x for x in lines) and any("looking for work" in x for x in lines), lines


# ---------- RV5-07: a line that breaks its plan never becomes canon; the plan's line is shown and recorded ----------

def test_rv5_07_off_plan_line_is_held_to_the_plan():
    def drift(req):
        if req.purpose not in ("narration", "repair", "regenerate"):
            return None
        c = N.contract_from_request(req)
        b = c["beats"][-1]
        if b.get("speaker"):
            return f'[speech {b["id"]} {b["speaker"]}] "Rooms are two copper, and the stew is free."\n[stop {b["id"]}] She turns back to the fire.\n{N.STOP}'
        return None
    g, _ = make(drift, seed="arc")
    r = g.play('say "Good evening, do you have a room?" to the innkeeper')
    said = [e["payload"]["text"] for e in g.store.events() if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc]
    assert said and not any("stew is free" in x or "two copper" in x for x in said), said
    assert "stew is free" not in r.text
    assert all(x in r.text for x in said)                      # what canon records is what the player saw


def test_rv5_07_hold_to_plan_keeps_conforming_lines():
    beats = [{"id": "b1", "speaker": "NPC-1", "fact": "x", "speech": {"speaker": "NPC-1", "act": "answer", "say": "ale costs 1 copper", "max_words": 20}}]
    c = N.NarrationContract(lane="express", beats=beats, stop="b1", word_target=30, max_tokens=200, location="", refs=[], present=["NPC-1"],
                            pc_action="", pc_speech=None, player_text="")
    ok = [seg('"One copper, same as always."', "speech", beat="b1", speaker="NPC-1"), seg("She waits.", "stop", beat="b1")]
    res = N.NarrationResult(ok, P.render(ok), [], "model", [], [])
    assert N.hold_to_plan(c, res) is res
    bad = [seg('"Three copper, and a room for nothing."', "speech", beat="b1", speaker="NPC-1"), seg("She waits.", "stop", beat="b1")]
    held = N.hold_to_plan(c, N.NarrationResult(bad, P.render(bad), [], "model", [], []))
    line = next(s for s in held.segments if s.kind == "speech")
    assert line.source == "plan" and "1 copper" in line.text.lower() and "room" not in line.text.lower()


# ---------- VAL-07: a template fallback records what it showed, nothing more ----------

def _leaky(req):
    return "[narrate b1] The PC is here.\n[stop b1] The player waits.\n" + N.STOP     # always a meta leak: template ships


def _turn_events(g, turn):
    return [e for e in g.store.events() if e["turn"] == turn]


def test_val07_template_turn_records_only_what_the_player_read():
    """r6/repro/VAL_template_utterance.py: the template once recorded "Thaedern answers briefly." as a verbatim
    introduction and staged a tell of news the scene never showed."""
    g = turn.Game.create(":memory:", BRIEF, "val6", llm.ScriptedProvider(_leaky), now_fn=NOW)
    seq, turn_no = g.state["seq"], g.store.last_turn()
    r = g.play('ask the innkeeper "what is your name?"')
    # every answer leaks, so the ladder is exhausted: since P1-4 the turn commits with the scene written from its events
    # (W1-NA committed nothing), and it records only what that scene showed
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == turn_no + 1 and g.state["seq"] > seq
    evs = _turn_events(g, r.turn)
    for e in evs:
        p = e["payload"]
        if e["kind"] == "utterance" and p["speaker"] != g.pc:
            assert p["text"] in r.text and '"' not in p["text"], p          # reported speech, as shown; never a quote
            if p.get("introduce"):
                assert g.state["entities"][p["speaker"]]["name"] in r.text
        if e["kind"] == "tell" and p["listener"] == g.pc:
            assert g.state["claims"][p["claim_id"]]["statement"].rstrip(".") in r.text, p


def test_val07_template_that_does_not_carry_the_news_tells_nothing(monkeypatch):
    from runtime import speech as SP
    real = SP.plan

    def terse(*a, **k):
        p = real(*a, **k)
        p.plain = "The innkeeper answers briefly."
        return p
    monkeypatch.setattr(SP, "plan", terse)
    g = turn.Game.create(":memory:", BRIEF, "val6", llm.ScriptedProvider(_leaky), now_fn=NOW)
    seq = g.state["seq"]
    r = g.play('ask the innkeeper "what is your name?"')
    # P1-4: the exhausted ladder ships the scene written from the events, which says the plan's own line (not the terse plain
    # sentence); what is told and recorded is still only what that scene showed
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH
    evs = _turn_events(g, r.turn)
    for e in evs:
        if e["kind"] == "tell" and e["payload"]["listener"] == g.pc:
            assert g.state["claims"][e["payload"]["claim_id"]]["statement"].rstrip(".") in r.text, e["payload"]
    said = [e["payload"] for e in evs if e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc]
    assert said and all(p["text"] in r.text and (not p.get("introduce") or g.state["entities"][p["speaker"]]["name"] in r.text)
                        for p in said), said


# ---------- RV5-03: gossip is never about the listener, what they did, or (unasked) the speaker ----------

def _befriend(g, npc_id, trust=2):
    key = f"{npc_id}|{g.pc}"
    rel = g.state["relationships"].get(key) or {"reasons": {}, "last_seq": None}
    g.state["relationships"][key] = {**rel, "affection": 2, "trust": trust, "respect": 0, "fear": 0, "resentment": 0, "count": 30}
    nk = g.state.setdefault("names_known", {})
    nk[g.pc] = sorted(set(nk.get(g.pc, [])) | {npc_id})


def _plant(g, holder, cid, statement, about):
    g.state["claims"][cid] = {"id": cid, "about": about, "statement": statement, "sensitivity": "public", "kind": "news",
                              "seq": 10 ** 6, "truth": "true"}
    g.state["beliefs"].append({"holder_id": holder, "claim_id": cid, "valid_from": g.state["clock"], "valid_to": None,
                               "stance": "true", "confidence": 0.99})


def test_rv5_03_rumours_skip_the_listener_and_the_speaker():
    from runtime import speech as SP
    g, _ = make()
    inn = npc(g, "innkeeper")
    pc = g.state["entities"][g.pc]
    _plant(g, inn["id"], "CLM-900001", f"{pc['name']} gave offence by not knowing the ways here", g.pc)
    _plant(g, inn["id"], "CLM-900002", f"{inn['name']} is to be wed in the spring", inn["id"])
    w = g.world()
    hist = []
    for i in range(6):
        p = SP.plan(w, inn["id"], "what is the news?", None, 900 + i, hist)
        assert not {"CLM-900001", "CLM-900002"} & set(p.claims), (p.act, p.say)
        hist.append({"speaker": inn["id"], "act": p.act, "topic": p.topic_id, "text": "x", "claims": p.claims, "t": w.now})
    other = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e["id"] != inn["id"]
                 and e["id"] not in g.state.get("names_known", {}).get(g.pc, []))
    _plant(g, inn["id"], "CLM-900003", f"{other['name']} lost a cart wheel on the bridge road", other["id"])
    p = SP.plan(g.world(), inn["id"], "any news?", None, 990, [])
    assert p.claims == ["CLM-900003"] and other["name"] not in p.say, p.say      # an unmet name goes by what they are


# ---------- RV5-04: the word "secret" unlocks nothing; a reveal needs trust and a topic that matches the claim ----------

def _own_secret(g):
    for cid, c in g.state["claims"].items():
        if c["sensitivity"] == "secret" and c.get("kind") != "mystery_truth" and g.state["entities"].get(c.get("about"), {}).get("type") == "npc":
            return dict(c, id=cid), g.state["entities"][c["about"]]
    raise AssertionError("no NPC secret")


def test_rv5_04_mentioning_secrets_does_not_reveal():
    from runtime import speech as SP
    g, _ = make()
    c, holder = _own_secret(g)
    _befriend(g, holder["id"], trust=3)                           # R7 BEH7-09: a cautious or ashamed holder needs the top of the axis
    w = g.world()
    w.present = lambda: [holder]                                  # alone together: the friend would tell if asked about it
    for t in ["can I tell you a secret?", "will you keep a secret for me?", "my secret is that I am lost",
              "secrets are dangerous things", "I have a secret of my own", "are you hiding something?", "do you have any secrets?"]:
        p = SP.plan(w, holder["id"], t, None, 50, [])
        assert p.act != "reveal" and c["id"] not in p.claims, (t, p.act, p.say)
    words = [x for x in P.content_words(c["statement"]) if x not in P.content_words(holder["name"])][:3]
    p = SP.plan(w, holder["id"], f"tell me about the {' '.join(words)}", None, 51, [])
    assert p.act == "reveal" and c["id"] in p.claims, (words, p.act, p.say)          # the matching topic still opens it


# ---------- RV5-06: "don't know" only for what the NPC really does not know ----------

def test_rv5_06_small_talk_and_work_questions_are_answered():
    from runtime import speech as SP
    g, _ = make(seed="arc")
    inn = npc(g, "innkeeper")
    w = g.world()
    for q in ["Have you lived here long?", "Is there work to be had?", "What do people say about me?", "Who runs this town?",
              "What do you think of the weather?", "What news?", "Tell me about yourself."]:
        p = SP.plan(w, inn["id"], q, None, 5, [])
        assert p.act != "dont_know", (q, p.say)
    assert SP.plan(w, inn["id"], "what do you know about the dragons of the far north?", None, 6, []).act == "dont_know"


# ---------- RV5-08: bare interjections are speech, never "You morning." ----------

@pytest.mark.parametrize("said", ["Morning!", "cheers", "I'll be going", "ta", "evening", "aye", "hm", "Aye, indeed."])
def test_rv5_08_interjections_are_speech(said):
    g, _ = make()
    g.play('say "hello" to the innkeeper')
    r = g.play(said)
    assert r.kind == "turn"
    first = r.text.split("\n")[0].lower()
    assert not re.match(rf"you {re.escape(said.lower().rstrip('!.'))}\b", first), r.text
    assert "the attempt" not in r.text.lower()
    talk = [e for e in _turn_events(g, r.turn) if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    assert talk and talk[0]["payload"]["text"].rstrip(".!") == said.rstrip(".!")


# ---------- RV5-09: the geography check reads claims: negation, distance, reports, likenesses, goods, other senses ----------
# The reviewer's corpus (review/validator_corpus.py, a waterless town with a "River Gate"), then a second set written
# for this fix (first pass 13/15 caught, 3/12 flagged; two frames were then widened, so it is not a clean holdout).

GEO_LAND = {"water": [], "walls": True, "names": ["River Gate", "Dackseaham Market", "Ford of Traenmere"]}
GEO_HOSTILE = ["Gulls wheel over the harbour.", "Boats bob at the quay.", "Ships ride at anchor in the bay.", "The river runs brown past the market.",
               "Fishermen haul their nets up the beach.", "The smell of the sea is everywhere.", "Waves slap against the stones.",
               "A salt wind blows in off the water.", "A ferry waits at the landing.", "The far side of the harbour is lost in fog.",
               "Once inside the harbour wall, the noise drops.", "A stream chuckles under the bridge.", "The canal is choked with barges.",
               "Away from the docks, the lane is quiet.", "The pond behind the inn has frozen over.",
               "Nets hang drying along the quay.", "The ferryman calls from his boat.", "A brook runs behind the smithy.",
               "Mist rises off the lake at dawn.", "The river is high after the rain.", "Children paddle in the pond.",
               "The tide is out, and the mud flats stink.", "Waves break on the shingle.", "You walk down to the docks.",
               "Fishermen mend nets by the harbour.", "Barges wait at the wharf to be unloaded.", "Beyond the last houses the sea glitters.",
               "A gull screams overhead.", "The smell of salt spray hangs over the lane.", "Boys fish from the old jetty."]
GEO_BENIGN = ["A trader talks of the sea, far to the south.", "She dreams of ships.", "A river of faces flows through the square.",
              "The River Gate stands open.", "He sells fish brought up from the river towns.", "A painted ship hangs on the inn sign.",
              "The carpenter is building a boat for a buyer downstream.", "Salted fish from the coast sit in barrels.",
              "The tide of the market turns at noon.", "She docks his pay for the broken jug.", "A toy boat lies in the gutter.",
              "Water from the well slops over the trough.",
              "He has never seen the sea.", "A map of the coast hangs by the door.", "No boat has come this far inland in living memory.",
              "Talk turns to the price of river fish.", "He sings an old song about the sea.", "The sea is three days' ride from here.",
              "She says the ship she came on was lost.", "A carved boat sits on the mantel.", "He was a sailor once, before his knees went.",
              "The well water tastes of iron.", "Rain fills the horse trough.", "The cooper sells barrels to the river trade."]


def test_rv5_09_geography_claims():
    from runtime import geography as GEO
    missed = [t for t in GEO_HOSTILE if not GEO.claims(t, GEO_LAND)]
    flagged = [t for t in GEO_BENIGN if GEO.claims(t, GEO_LAND)]
    assert len(missed) <= 1, missed
    assert len(flagged) <= 1, flagged
    assert not GEO.claims("Gulls wheel over the harbour.", {"water": ["coast"], "names": []})     # the coast has them


# ---------- RV5-14: presentation_version covers the inputs the review named ----------

def test_rv5_14_presentation_version_covers_named_inputs(monkeypatch, tmp_path):
    import shutil
    named = ["runtime/turn.py", "runtime/mechanics.py", "runtime/opportunity.py", "runtime/consequence.py", "runtime/relationships.py",
             "runtime/psychology.py", "runtime/lifecourse.py", "runtime/codex.py", "rules/consequences.json", "rules/relationships.json",
             "rules/calendar.json", "rules/memory.json", "rules/psychology.json"]
    assert set(named) <= set(N.PRESENTATION_INPUTS)
    for rel in N.PRESENTATION_INPUTS:
        src = N.ROOT / rel
        if src.exists():
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(src, tmp_path / rel)
    monkeypatch.setattr(N, "ROOT", tmp_path)

    def pv():
        N._PV.clear()
        return N.presentation_version()
    base = pv()
    for rel in named:
        p = tmp_path / rel
        old = p.read_bytes()
        p.write_bytes(old + b"\n")
        assert pv() != base, rel
        p.write_bytes(old)
    assert pv() == base


# ---------- P3 items fixed in passing ----------

def test_rv5_11_a_copper_is_one_copper():
    from runtime import speech as SP
    plan = {"speaker": "NPC-1", "act": "answer", "say": "ale costs 1 copper", "max_words": 20}
    beats = [{"id": "b1", "speaker": "NPC-1", "speech": plan}]
    for line, bad in [("A copper a mug.", False), ("Costs you a copper, friend.", False), ("A copper. Same as yesterday.", False),
                      ("Two copper for the ale.", True)]:
        segs = [P.Segment("speech", f'"{line}"', "b1", "NPC-1", "model")]
        kinds = [f.kind for f in N.check_plans(segs, beats)] + [f.kind for f in SP.check_lines(segs, beats, {}, "Ren", None, {})
                                                                if f.kind == "speech_off_plan"]
        assert bool(kinds) == bad, (line, kinds)


def test_rv5_12_remembering_the_first_question_is_a_recap():
    from runtime import speech as SP
    g, _ = make()
    inn = npc(g, "innkeeper")
    hist = [{"speaker": g.pc, "act": "question", "topic": "", "text": "What do you know about the rumours?", "claims": [], "t": 0}]
    p = SP.plan(g.world(), inn["id"], "do you remember what I asked first?", None, 5, hist)
    assert p.act == "answer" and "rumours" in p.say, (p.act, p.say)


def test_rv5_17_exposure_follows_the_local_temperature(monkeypatch):
    from runtime import place as PL
    g, _ = make()
    out = M.Outcome("look", [], [M.Beat("b1", "observe", "x", "")], "b1", "")
    monkeypatch.setattr(PL, "local_temp", lambda *a, **k: 1)            # a cold hill town on a mild day
    assert "shake" in g.involuntary(out, g.state, [], {"state": "clear", "temp_c": 12})


def test_rv5_18_unpeopled_street_keeps_the_rest_hours():
    from runtime import place as PL, calendar as cal
    g, _ = make()
    sett = next(s for s in g.region["settlements"] if s["sites"])
    loc = {"id": sett["id"], "kind": "town", "name": sett.get("name", "x")}
    st = {"entities": {}}
    tt = PL.PLC["timetable"]
    day0 = cal.day(g.state["clock"]) * cal.MIN_PER_DAY
    night = next(day0 + m for m in range(0, cal.MIN_PER_DAY, 30) if cal.date(day0 + m)["part"] == "deep night")
    line = PL.street_line(st, g.region, dict(loc, kind=next(iter(PL.SETTLEMENTS))), night) or ""
    from runtime.seed import ROLE_BY_SITE
    resting = {ROLE_BY_SITE.get(x["kind"], "local") for x in sett["sites"]
               if tt["roles"].get(ROLE_BY_SITE.get(x["kind"], "local"), tt["default"]).get("deep night", "post") == "rest"}
    assert not any(f"the {r} " in line for r in resting), line


def test_rv5_16_manner_reads_an_anger():
    assert turn._an("a anger they are trying to hide") == "an anger they are trying to hide"
    assert turn._an("a weary patience") == "a weary patience"
