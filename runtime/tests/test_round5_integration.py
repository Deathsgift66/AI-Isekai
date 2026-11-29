"""Round 5 integration: where the five batches meet (player words, conversation, memory and returns, world,
narrator context). Each test pins one interaction that broke, or could break, when the batches were merged."""
import copy

from runtime import llm, narration as N, place as PL, portrait as POR, prose as P, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="r5i"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def role(g, r):
    return next(e for e in g.state["entities"].values() if e.get("role") == r)


# ---------- B3 x B5: recall's cumulative history line reaches the narrator's memory rewrite ----------

def test_npc_history_line_survives_the_narrator_memory_rewrite():
    g = game()
    g.play("go to the market")
    g.play("give 2 copper to the stallholder")
    g.play("talk to the stallholder")
    seen = []
    orig = g.contract
    g.contract = lambda *a, **k: (seen.append(orig(*a, **k)), seen[-1])[1]
    r = g.play('"Do you remember me?"')
    assert r.path != "error"
    plans = [b["speech"] for b in seen[-1].beats if b.get("speech")]
    assert plans and plans[0]["act"] == "answer"
    lines = [x for p in plans for x in p.get("remembers", [])]
    hist = [x for x in lines if " have had " in x]
    assert hist and all("this stranger" not in x and " you " in f" {x} " for x in hist)   # one viewpoint: the PC is "you"


# ---------- B4 x off-screen life: the timetable's hold never makes someone flicker in and out ----------

def test_someone_the_timetable_put_here_stays_while_the_player_does():
    g = game("b5")
    for t in ["ask the innkeeper about work", "ask the innkeeper about the rumours", "ask the innkeeper about the road",
              "ask the innkeeper about the weather"]:
        g.play(t)
    moves = [e for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] != g.pc]
    by = {}
    for e in moves:
        by.setdefault(e["payload"]["entity"], []).append((e["payload"]["from"], e["payload"]["to"]))
    for who, legs in by.items():
        back_and_forth = sum(1 for a, b in zip(legs, legs[1:]) if a == (b[1], b[0]))
        assert back_and_forth == 0, (who, legs)


def test_hold_keeps_the_timetable_place_and_still_defers_departures():
    g = game("b5")
    w = role(g, "night watchman")
    r = w["routine"]
    from runtime import autonomy as AU
    t = g.state["clock"] + 1
    base = AU.routine_loc(w, t)
    shaped = PL._shaped(w, t, g.region, g.state, base, r)
    assert shaped != base                                              # this hour the timetable overrides the routine
    here = dict(w, loc=shaped)
    assert PL.scheduled(here, t, g.region, g.state, hold=shaped) == shaped          # already there: stays
    away = dict(w, loc=base)
    assert PL.scheduled(away, t, g.region, g.state, hold=base) == base              # with the player: departure waits


# ---------- B4 x B5: the presentation version follows its inputs, cached ----------

def test_presentation_version_is_cached_but_follows_an_edited_input():
    v = N.presentation_version()
    assert N.presentation_version() == v and N._PV.get("stamp")
    p = N.ROOT / "rules" / "place.json"
    orig = p.read_bytes()
    try:
        p.write_bytes(orig + b"\n")
        assert N.presentation_version() != v
    finally:
        p.write_bytes(orig)
    assert N.presentation_version() == v


# ---------- (a) B2 x B3: the speech plan greets and stands by the portrait's stage ----------

def test_speech_plan_greeting_and_stance_follow_the_portrait_stage():
    g = game("int-a")
    g.play("go to the market")
    s = role(g, "stallholder")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"] = {}                             # no keepsake to notice instead of greeting
    p = SP.plan(g.world(st), s["id"], 'Hello!', 'Hello!', 5, [])
    assert p.act == "greet" and p.say == "returns the greeting" and p.stance == ""
    st["entities"][s["id"]]["partner"] = g.pc                          # a stage only the portrait reads (not REL.stage)
    w = g.world(st)
    por = POR.describe(st, s["id"], g.pc, g.memory.db, g.region)
    p = SP.plan(w, s["id"], 'Hello!', 'Hello!', 5, [])
    assert por["stage"] == "partner" and p.stance == "partner"
    assert p.act == "greet" and p.say == por["greet"].replace("you", "the PC")


def test_a_friend_who_was_never_told_the_name_does_not_greet_by_name():
    g = game("int-a")
    g.play("go to the market")
    s = role(g, "stallholder")
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["inventory"] = {}
    friend = next(x for x in POR.PR["stages"] if x["name"] == "friend")
    assert ", by name" in friend["greet"]
    w = g.world(st)
    w.portrait = lambda npc: {"stage": "friend", **{k: friend[k] for k in ("greet", "offer", "refuse")}, "text": ""}
    st.setdefault("names_known", {})[s["id"]] = []
    p = SP.plan(w, s["id"], 'Hello!', 'Hello!', 5, [])
    assert p.act == "greet" and "by name" not in p.say and "warmly" in p.say and p.stance == "friend"
    st["names_known"][s["id"]] = [g.pc]
    assert "by name" in SP.plan(w, s["id"], 'Hello!', 'Hello!', 5, []).say


# ---------- (b) ARC-07d: a habitual tic is identity, not a repeated line ----------

def _check(line, old, habit=""):
    beats = [{"id": "b1", "speaker": "NPC-1", "speech": {"act": "small_talk", "max_words": 20, "habit": habit, "say": ""}}]
    seg = P.Segment("speech", f'"{line}"', "b1", "NPC-1", "model")
    return [f.kind for f in SP.check_lines([seg], beats, {"NPC-1": [old]}, "Ren", None, {})]


def test_arc07d_a_voice_tic_does_not_trip_repeated_line():
    old, new = "Ah, friend. Good day, friend. Ale, friend?", "Ah, friend. Good day, friend. Bread, friend?"
    assert "repeated_line" in _check(new, old)                         # without the habit the tic words look like a repeat
    assert "repeated_line" not in _check(new, old, "calls everyone 'friend'")
    same = "Bread is two copper a loaf today, friend."                 # a real repeat is still caught, tic or not
    assert "repeated_line" in _check(same, "Bread is two copper a loaf, friend.", "calls everyone 'friend'")


def test_the_habit_field_never_reaches_the_narrator():
    assert "habit" in N.VIEW_DROP_SPEECH
    g = game()
    g.play("go to the market")
    g.play("talk to the stallholder")
    sent = []
    orig = g.provider.script
    g.provider.script = lambda req: (sent.append(req.messages[-1]["content"]), orig(req))[1]
    g.play('"Good morning!"')
    assert sent and not any('"habit"' in m for m in sent)


# ---------- (d) the merged contract keeps both batches' steps ----------

def test_merged_contract_keeps_place_refinement_habit_and_selected_context():
    g = game()
    seen = []
    orig = g.contract
    g.contract = lambda *a, **k: (seen.append(orig(*a, **k)), seen[-1])[1]
    g.play("go to the market")
    c = seen[-1]
    assert any(x.startswith("Place:") for x in c.context)              # B4 card, on arrival (B5 selection)
    assert "Familiarity:" not in c.location and " C." in c.location
    assert all("epithet" in r for r in c.refs)                         # B4 refine_refs post-step ran
    g.play("look around")
    assert not any(x.startswith("Place:") for x in seen[-1].context)   # not repeated within the visit (ARC-02)
