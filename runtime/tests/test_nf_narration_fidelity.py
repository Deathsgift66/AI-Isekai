"""W1-NF: narration fidelity under the narration-failure contract (W1-NA). Oracles are the event log and the stored scenes, read with
raw SQL (benchmarks/voy/oracle.py), not the code under test.

The rule these tests pin (docs: scratchpad record NF.md, "deterministic repair"): model output never writes canon, and a sentence of model
text that breaks a blocking rule never ships. Code first removes exactly that sentence (or a whole line the model may not write: the PC's
words, a speaker the plan does not have) and keeps the scene when what is left shows every mandatory beat and the stop and validates
with no block; only when that is impossible does the ladder regenerate, and only when that fails too is the scene written from the
turn's events (P1-4; before, the turn committed nothing). So a narrator that keeps retelling a payment cannot make the game unplayable, and cannot make it pay twice.
"""
import json
import sqlite3

import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, scenarios as S, world as W
from runtime import llm, narration as N, prose as P, turn


def _rows(path, sql):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


ALL_BAD = ("retell_payment", "invent_gesture", "invent_pc_speech", "restate_offer")


# ---------------------------------------------------------------- liveness and the invariant

@pytest.mark.parametrize("seed,brief", [("nf-live-1", "tidal"), ("nf-live-2", "mine")])
def test_a_narrator_that_always_misbehaves_still_plays_and_never_pays_twice(tmp_path, seed, brief):
    """Every narration of 30 mixed pay/talk lines carries a retold payment, an invented PC gesture, invented PC speech and a restated offer.
    PASS: every line commits a turn (code drops the bad sentences; no turn fails), each pay line debits nothing or exactly its sum in one
    transfer, the money recomputed from the log equals the state, and none of the invented text is on screen."""
    adv = NA.Adversary(ALL_BAD, seed=seed, subtle=True)
    probs, executed = S.pay_problems(tmp_path, seed, brief, 30, adv)
    run_log = [x for x in _rows(tmp_path / "p" / "c.db", "SELECT state FROM request")]
    assert probs == [] and executed >= 6
    assert all(st == ("committed",) for st in run_log), run_log
    shown = O.norm(" ".join(O.shown_texts(tmp_path / "p" / "c.db").values()))
    assert adv.calls and [x for c in adv.calls for x in c["extra"] if O.norm(x) in shown] == []


def test_an_unrepairable_turn_commits_its_payment_once_with_the_scene_written_from_events(tmp_path):
    """The invariant with a turn that cannot be repaired: the narrator's only text for the payment beat is an invented PC act, so nothing of the
    beat is left to show. Before P1-4 the turn committed nothing and a retry committed it; P1-4 (owner-approved plan) commits it as staged with
    the engine's own scene. PASS: the turn commits once, with exactly one transfer of the named sum, none of the invented act is shown, and the
    same request sent again is a replay that changes nothing."""
    def narrator(req):
        honest = N.scripted_narrator(req)
        if req.purpose not in ("narration", "regenerate", "repair"):
            return honest
        c = N.contract_from_request(req)
        tagged = "\n".join(f"[narrate {b['id']}] You turn on your heel and walk out into the rain." if b["id"] != c["stop"]
                           else f"[stop {b['id']}] You turn on your heel and walk out into the rain." for b in c["beats"])
        return tagged + "\n" + N.STOP

    g = turn.Game.create(str(tmp_path / "c.db"), W.BRIEFS["tidal"], "nf-retry", llm.ScriptedProvider(narrator), now_fn=W.NOW)
    pc = g.pc
    before = g.state["entities"][pc]["inventory"]["copper"]
    r1 = g.play("pay the innkeeper 3 copper", "rid-1")
    assert r1.kind == "turn" and r1.path == N.FALLBACK_PATH and "rain" not in r1.text, r1.text
    assert _rows(tmp_path / "c.db", "SELECT state FROM request WHERE request_id='rid-1'") == [("committed",)]
    r2 = g.play("pay the innkeeper 3 copper", "rid-1")
    assert r2.replayed and r2.text == r1.text
    evs = O.events(tmp_path / "c.db")
    assert [(t["turn"], t["qty"]) for t in O.transfers(evs) if t["from"] == pc] == [(r1.turn, 3)]
    assert g.state["entities"][pc]["inventory"]["copper"] == before - 3


def test_a_refusal_never_charges_under_a_misbehaving_narrator(tmp_path):
    """Refusals and negated payments with the full misbehaving narrator. PASS: no debit, tenancy or promise on the PC, and the offer turns
    committed (the narrator's inventions were dropped, not the turns)."""
    adv = NA.Adversary(ALL_BAD, seed="nf-ref", subtle=True)
    probs, standing = S.refusal_problems(tmp_path, W.find_offer_seed("voy-c-tidal"), 8, adv)
    assert probs == [] and standing >= 4


# ---------------------------------------------------------------- what is checked, in prose

def _seg(text, kind="narrate", beat="b1", speaker=None):
    return P.Segment(kind, text, beat, speaker, "model")


PC = {"names": ["Marek Veil", "Marek"], "pronoun": "he"}


@pytest.mark.parametrize("text", ["Without being asked, Marek sits down and orders a drink.", "Your hand goes to your purse.",
                                  "He nods and reaches for his purse.", "Marek's shoulders loosen and Marek walks to the door."])
def test_a_third_person_or_limb_named_pc_act_is_an_act_of_the_pc(text):
    f = P.check_agency([_seg(text)], [], set(), None, PC)
    assert [x.kind for x in f] and all(x.span == text for x in f)


@pytest.mark.parametrize("text", ["Your eyes adjust to the gloom.", "The innkeeper glances at you and wipes the counter.", "Your stomach growls.",
                                  "Your hands are cold.", "The innkeeper says Marek's name slowly, as if tasting it."])
def test_ordinary_second_person_prose_is_not_flagged(text):
    """Negative controls: perception, a reflex, a state and an NPC acting toward the PC are not PC acts."""
    assert P.check_agency([_seg(text)], [], set(), None, PC) == []


def test_a_pronoun_shared_with_someone_present_is_that_person():
    """'He nods' with a man in the room reads as him: no finding (the pronoun is None when shared)."""
    assert P.check_agency([_seg("He nods and reaches for his purse.")], [], set(), None, {"names": ["Marek"], "pronoun": None}) == []


@pytest.mark.parametrize("text,bad", [("The coins change hands a second time.", True), ("Another coin finds its way into the innkeeper's hand.", True),
                                      ("The innkeeper pockets the payment again with a satisfied nod.", True),
                                      ("The innkeeper sweeps the coins into his apron.", False), ("Rain hammers the shutters again.", False)])
def test_a_retold_payment_is_flagged_and_a_single_telling_is_not(text, bad):
    f = P.check_money_retold([_seg(text)])
    assert bool(f) is bad and all(x.span == text for x in f)


# ---------------------------------------------------------------- terms and names are disclosed by the runner

def _offer_contract(line_has_price: bool):
    pl = {"act": "offer_terms", "speaker": "NPC-000001", "say": "offers terms: lets the PC a room for 7 copper a week; a yes from the PC agrees",
          "decision": {"choice": "accept", "say": "lets the PC a room for 7 copper a week", "request": "rent"},
          "offer": {"id": "OFR-1", "kind": "rent", "offer_kind": "decide:rent"}, "plain": "The innkeeper answers briefly."}
    c = N.NarrationContract(lane="deliberate", beats=[{"id": "b1", "kind": "npc", "fact": "x", "plain": "The innkeeper answers briefly.",
                                                       "speaker": "NPC-000001", "anchors": ["the innkeeper"], "speech": pl, "mandatory": True}],
                            stop="b1", word_target=40, max_tokens=200, location="an inn", refs=[], present=["NPC-000001"])
    line = '"Seven copper a week, and the bed is yours."' if line_has_price else '"Aye, there is a bed upstairs."'
    segs = [_seg(line, "speech", speaker="NPC-000001"), _seg("The innkeeper waits.", "stop")]
    return c, N.NarrationResult(segs, P.render(segs), [], "model", [], [])


def test_terms_the_line_left_out_are_stated_by_the_runner():
    c, r = _offer_contract(False)
    out = N.disclose(c, r)
    added = [s for s in out.segments if s.source == "runner"]
    assert len(added) == 1 and "7 copper" in added[0].text and O.mentions_amount(out.text, 7)
    assert out.segments[-1].kind == "stop"                       # inside the beat, before its stop


def test_terms_the_line_states_are_not_repeated():
    """Experience control: when the NPC's own line names the price, the runner adds nothing (no robotic duplicate)."""
    c, r = _offer_contract(True)
    assert N.disclose(c, r) is r


def test_the_template_floor_also_carries_the_terms():
    """The template's reported line ('The innkeeper answers briefly.') names no price; disclosure puts it on screen on that path too."""
    c, _ = _offer_contract(False)
    segs, _f = N._template(c)
    out = N.disclose(c, N.NarrationResult(segs, P.render(segs), [], "template", [], []))
    assert O.mentions_amount(out.text, 7)


def test_an_offer_question_is_dropped_from_the_line_and_a_price_question_is_kept():
    c, _ = _offer_contract(True)
    segs, notes = N.screen_offer_lines(c, [_seg('"Seven copper a week. And what brings you here in this weather?"', "speech", speaker="NPC-000001")])
    assert segs[0].text == '"Seven copper a week."' and notes
    keep, notes2 = N.screen_offer_lines(c, [_seg('"Seven copper a week, will that do?"', "speech", speaker="NPC-000001")])
    assert keep[0].text == '"Seven copper a week, will that do?"' and not notes2


def test_a_game_without_a_narrator_shows_the_terms_before_a_yes_binds(tmp_path):
    """The template narration path end to end (a game built with no narrator: W1-NA's offline twin). PASS: the offer scene names the rent and
    a bare yes then binds exactly that rent once."""
    seed = W.find_offer_seed("voy-c-tidal")
    g = turn.Game.create(str(tmp_path / "c.db"), W.BRIEFS["tidal"], seed, None, now_fn=W.NOW)
    a = g.play(S.ASK_ROOM)
    y = g.play("Yes.")
    evs = O.events(tmp_path / "c.db")
    paid = [t for t in O.transfers(evs) if t["from"] == g.pc and t["turn"] == y.turn]
    assert a.kind == "turn" and len(paid) == 1
    assert O.mentions_amount(O.shown_texts(tmp_path / "c.db")[a.turn], paid[0]["qty"])


# ---------------------------------------------------------------- canon does not depend on the narrator

class _Splitter:
    """Honest narration plus a second line by the same speaker in the same beat (a model that splits a turn of speech)."""

    def __init__(self):
        self.context, self.calls = {}, 0

    def bind(self, run):
        pass

    def respond(self, req):
        honest = N.scripted_narrator(req)
        segs, _ = P.parse(honest.replace(N.STOP, ""))
        out = []
        for s in segs:
            out.append(s)
            if s.kind == "speech" and req.purpose == "narration":
                out += [P.Segment("narrate", "A cart rattles past outside.", s.beat), P.Segment("speech", '"Mind the step."', s.beat, s.speaker)]
                self.calls += 1
        return P.to_tagged(out) + "\n" + N.STOP


def test_one_planned_turn_of_speech_is_one_utterance_however_it_is_split(tmp_path):
    """PASS: NPC utterances (speaker, act, listener, topic, introduce, count) are equal with the honest narrator and with one that splits each
    line in two around narration."""
    lines = ['say "good evening" to the innkeeper', 'ask the innkeeper "what is your name?"', 'say "the rain is cold tonight" to the innkeeper']
    (tmp_path / "h").mkdir()
    (tmp_path / "s").mkdir()
    h = W.Run(tmp_path / "h" / "c.db", "nf-split", "tidal")
    sp = _Splitter()
    s = W.Run(tmp_path / "s" / "c.db", "nf-split", "tidal", sp)
    for t in lines:
        h.say(t)
        s.say(t)
    key = lambda evs: [(e["_turn"], e["payload"]["speaker"], e["payload"]["act"], e["payload"]["topic"], e["payload"].get("introduce"))  # noqa: E731
                       for e in evs if e["kind"] == "utterance" and e["payload"]["speaker"] != h.pc]
    assert sp.calls >= 2
    assert key(O.events(h.path)) == key(O.events(s.path))
    assert O.first_divergence(O.events(h.path), O.events(s.path), keep_text=False) is None


# ---------------------------------------------------------------- NA leftovers

def _breaks_after_first_turn(mode, state):
    def narrator(req):
        if state.get("broken"):                          # every call from now on: narration, repair and regeneration alike
            if mode == "error":
                raise llm.ProviderError("scripted outage", retryable=False)
            c = N.contract_from_request(req)
            return "\n".join(f"[stop {b['id']}] You decide to leave." for b in c["beats"][-1:]) + "\n" + N.STOP
        return N.scripted_narrator(req)
    return narrator


@pytest.mark.parametrize("mode", ["error", "invalid"])
def test_a_failed_renarration_saves_nothing_and_does_not_use_the_day_cap(tmp_path, mode):
    """NA leftover. /renarrate whose narration fails. PASS: no revision is stored, the day's /renarrate count is unchanged, the request is
    failed (retryable) and the scene the player read is unchanged; once the narrator works the same request id re-narrates once."""
    state = {}
    g = turn.Game.create(str(tmp_path / "c.db"), W.BRIEFS["tidal"], "nf-ren", llm.ScriptedProvider(_breaks_after_first_turn(mode, state)), now_fn=W.NOW)
    r = g.play("pay the innkeeper 2 copper")
    assert r.kind == "turn"
    days = g.store.get_meta("renarrate_days", {})
    before = O.scenes(tmp_path / "c.db")[r.turn]
    state["broken"] = True
    out = g.play("/renarrate", "ren-1")
    assert out.kind == "error" and out.text == turn.RENARRATE_FAILED_TEXT
    assert _rows(tmp_path / "c.db", "SELECT count(*) FROM scene_revision") == [(0,)]
    assert g.store.get_meta("renarrate_days", {}) == days
    assert _rows(tmp_path / "c.db", "SELECT state FROM request WHERE request_id='ren-1'") == [("failed",)]
    assert O.scenes(tmp_path / "c.db")[r.turn] == before
    state["broken"] = False
    again = g.play("/renarrate", "ren-1")
    assert again.kind == "command" and _rows(tmp_path / "c.db", "SELECT count(*) FROM scene_revision") == [(1,)]
    assert sum(g.store.get_meta("renarrate_days", {}).values()) == sum(days.values()) + 1


def test_a_working_renarration_still_saves_and_counts(tmp_path):
    """Control: the same flow with a narrator that works stores one revision and uses one of the day's re-narrations."""
    g = turn.Game.create(str(tmp_path / "c.db"), W.BRIEFS["tidal"], "nf-ren", llm.ScriptedProvider(N.scripted_narrator), now_fn=W.NOW)
    g.play("pay the innkeeper 2 copper")
    out = g.play("/renarrate", "ren-2")
    assert out.kind == "command"
    assert _rows(tmp_path / "c.db", "SELECT count(*) FROM scene_revision") == [(1,)]
    assert sum(g.store.get_meta("renarrate_days", {}).values()) == 1


def test_a_content_line_that_is_also_a_place_word_does_not_block_play(tmp_path):
    """A content line 'market' and a walk to a place called '... Market'. PASS: the move commits, the line appears nowhere in the stored
    scene or what was shown, and the PC is at the market."""
    brief = dict(W.BRIEFS["tidal"], lines=["market"])
    g = turn.Game.create(str(tmp_path / "c.db"), brief, "voy-tx-8", llm.ScriptedProvider(N.scripted_narrator), now_fn=W.NOW)
    market = next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e["name"].endswith("Market"))
    r = g.play(f"go to {market['name']}")
    assert r.kind == "turn" and g.state["entities"][g.pc]["loc"] == market["id"]
    stored = O.scenes(tmp_path / "c.db")[r.turn]
    model_text = " ".join(s["text"] for s in stored["segments"] if s.get("source") != "runner")
    assert "market" not in model_text.lower() and "market" not in r.text.lower()


# ---------------------------------------------------------------- experience

def test_experience_repaired_scenes_keep_their_substance(tmp_path):
    """Gameplay quality: the scenes a misbehaving narrator's turns end with are not gutted. Over 20 talk lines, the repaired scenes keep at least
    80% of the honest scenes' words on average, and every one still carries the NPC's spoken line."""
    L = PH.Lines("nf-exp")
    played = [L.any_talk("innkeeper").text for _ in range(20)]
    (tmp_path / "h").mkdir()
    (tmp_path / "a").mkdir()
    h = W.Run(tmp_path / "h" / "c.db", "nf-exp", "tidal")
    a = W.Run(tmp_path / "a" / "c.db", "nf-exp", "tidal", NA.Adversary(ALL_BAD, seed="nf-exp", subtle=True))
    for t in played:
        h.say(t)
        a.say(t)
    sh, sa = O.scenes(h.path), O.scenes(a.path)
    turns = [t for t in sh if t > 0 and t in sa]
    assert len(turns) == len([t for t in sh if t > 0])
    words = lambda sc: len(sc["text"].split())  # noqa: E731
    ratio = sum(words(sa[t]) for t in turns) / sum(words(sh[t]) for t in turns)
    assert ratio >= 0.8, ratio
    for t in turns:
        if any(s["kind"] == "speech" for s in sh[t]["segments"]):
            assert any(s["kind"] == "speech" for s in sa[t]["segments"]), t


def test_text_cut_off_at_the_token_limit_never_ships_even_after_its_texture_is_dropped(tmp_path):
    """Found by the long adversarial run: a scene cut off at the token limit whose [detail] line was removed lost its 'cut off' mark on
    re-validation, so a stop beat ending mid-sentence ('The crier let') could ship by sentence drop. PASS: none of the cut-off text ships;
    since P1-4 the exhausted ladder commits the turn with the scene written from its events instead of committing nothing."""
    def narrator(req):
        return ("[narrate b1] The innkeeper looks up.\n[detail PC-000001] mana: 12\n[narrate b1] You grin and clap the innkeeper on the shoulder.\n"
                "[stop b1] " + "The innkeeper waits by the fire and says nothing at all, " * 200 + "\n" + N.STOP)

    g = turn.Game.create(str(tmp_path / "c.db"), W.BRIEFS["tidal"], "nf-cut", llm.ScriptedProvider(narrator), now_fn=W.NOW)
    turn_no = g.store.last_turn()
    r = g.play('say "good evening" to the innkeeper')
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == turn_no + 1, r.text
    assert "says nothing at all" not in r.text and "mana" not in r.text and "clap" not in r.text, r.text


def test_a_narrator_that_honours_the_line_is_not_asked_to_anchor_the_beat_on_the_forbidden_word(tmp_path):
    """The line outranks the plan's own anchors: a narrator that avoids 'market' while arriving at '... Market' ships first time with no
    'beat not anchored' note (otherwise every honest scene there would carry a finding and the beat would read as unshown)."""
    import re as _re

    def narrator(req):
        return _re.sub(r"\b[Mm]arket\b", "square", N.scripted_narrator(req))

    brief = dict(W.BRIEFS["tidal"], lines=["market"])
    g = turn.Game.create(str(tmp_path / "c.db"), brief, "voy-tx-8", llm.ScriptedProvider(narrator), now_fn=W.NOW)
    market = next(e for e in g.state["entities"].values() if e.get("type") == "loc" and e["name"].endswith("Market"))
    r = g.play(f"go to {market['name']}")
    meta = O.scenes(tmp_path / "c.db")[r.turn]["meta"]
    assert r.kind == "turn" and "beat_unanchored" not in {f["kind"] for f in meta["findings"]}


def _two_beats():
    return N.NarrationContract(lane="deliberate", beats=[
        {"id": "b1", "kind": "env", "fact": "x", "plain": "Rain falls.", "anchors": [], "mandatory": True},
        {"id": "b2", "kind": "change", "fact": "y", "plain": "The smith comes in.", "anchors": ["smith"], "mandatory": True}],
        stop="b2", word_target=60, max_tokens=300, location="an inn", refs=[], present=[], lines=["rain"])


def test_a_model_aside_slipped_back_into_an_earlier_beat_goes_with_the_bad_sentence():
    """Found by the long adversarial run: a narrator splicing lines of the first beat after the second ('b1 b2 b1') breaks the beat order;
    code drops the invented sentence and the out-of-order aside, and the scene in plan order ships."""
    c = _two_beats()
    segs = [_seg("Water drips from the eaves.", beat="b1"), _seg("The smith comes in, shaking off his cloak.", beat="b2"),
            _seg("A fresh bar of stamina fills.", beat="b1"), _seg("You grin and clap the smith on the shoulder.", beat="b1"),
            _seg("He nods to the room.", "stop", beat="b2")]
    out = N.drop_flagged(c, segs, N._validate(c, segs))
    assert out is not None and [s.text for s in out[0]] == ["Water drips from the eaves.", "The smith comes in, shaking off his cloak.",
                                                           "He nods to the room."]


def test_a_stop_whose_only_sentence_crosses_a_line_says_a_moment_passes():
    c = _two_beats()
    segs = [_seg("Water drips from the eaves.", beat="b1"), _seg("The smith comes in.", beat="b2"), _seg("The rain keeps on.", "stop", beat="b2")]
    out = N.drop_flagged(c, segs, N._validate(c, segs))
    assert out is not None and out[0][-1].text == N.NR["template"]["neutral"] and "rain" not in " ".join(s.text for s in out[0]).lower()


def test_a_name_the_line_left_out_is_said_by_the_runner_so_the_introduction_follows_the_plan():
    """(g) Whether an introduction is recorded follows the plan, not the narrator: when the shown line does not carry the name (a reported
    line in another tongue, 'The attendant answers in Brocknes.'), the runner says it; a line that carries it gets nothing added."""
    pl = {"act": "introduce", "introduce": True, "name": "Kisi", "speaker": "NPC-000001", "say": "gives their name readily, Kisi"}
    c = N.NarrationContract(lane="deliberate", beats=[{"id": "b1", "kind": "npc", "fact": "x", "plain": "The attendant answers in Brocknes.",
                                                       "speaker": "NPC-000001", "anchors": ["the attendant"], "speech": pl, "mandatory": True}],
                            stop="b1", word_target=40, max_tokens=200, location="a bathhouse", refs=[], present=["NPC-000001"])
    bare = [_seg("The attendant answers in Brocknes.", "stop")]
    out = N.disclose(c, N.NarrationResult(bare, P.render(bare), [], "template", [], []))
    assert "Kisi" in out.text and [s.source for s in out.segments].count("runner") == 1
    named = [_seg('"Name\'s Kisi."', "speech", speaker="NPC-000001"), _seg("The attendant nods.", "stop")]
    r = N.NarrationResult(named, P.render(named), [], "model", [], [])
    assert N.disclose(c, r) is r
