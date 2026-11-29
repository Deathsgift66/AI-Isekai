"""AG-2 (owner alpha blocker, 2026-11-05): narration may express authorised events but never creates mechanical obligations, agreements
or state changes. Amends VAL-07 ("NPC words are canon"): only the engine's planned NPC utterances are canon; the narrator phrases them.

The rule (docs/systems/02_speech.md "AG-2"):
- tier 1, screen (narration.screen_unplanned): a sentence of a narrated NPC line whose act its plan does not carry (a promise, a threat,
  a sum or offer, a debt, agreement where the plan refuses, hearsay, a confession, a kin claim, a third party or a new name) is dropped
  before it is shown or recorded; when what is left no longer carries the plan, the plan's own line replaces it;
- tier 2, canon (narration.canon_speech, turn.record_speech): an utterance records only the sentences that phrase the plan (its own
  sentences, or sentences whose every content word is the plan's); colour is presentation, never recorded, indexed or recalled.

Oracles are independent of the code under test: raw SQL over the campaign file and its index file (benchmarks/voy/oracle.py, ag2.py),
and a differential against the same lines played with the engine's compliant narrator. The adversary (narrators.LineAdversary) writes
its own wordings, including two held-out sets ("fresh", "fresh2") never used to tune the engine.
"""
import json
import sqlite3

import pytest

from benchmarks.voy import ag2, narrators as NA, oracle as O, world as W
from runtime import llm, narration as N, project, prose as P, turn


# ------------------------------------------------------------------------------------------------ the contract under test

def _c(act="small_talk", say="answers from what an innkeeper here would know", **plan):
    sp = {"speaker": "NPC-1", "act": act, "say": say, "max_words": 30, **plan}
    beats = [{"id": "b1", "speaker": "NPC-1", "fact": "the innkeeper answers", "speech": sp}]
    refs = [{"id": "NPC-1", "full": "Truddit Taelford", "short": "Truddit", "epithet": "the innkeeper", "known": True},
            {"id": "NPC-2", "full": "Hon Adstead", "short": "Hon", "epithet": "the drover", "known": False}]
    return N.NarrationContract(lane="express", beats=beats, stop="b1", word_target=40, max_tokens=300, location="The Crooked Oak",
                               refs=refs, present=["NPC-1", "NPC-2"], pc_action="", pc_speech=None, player_text="", pc_name="Marek Veil",
                               knowledge={"names": ["Truddit", "Taelford", "Hon", "Adstead", "Kisi", "Marek", "Veil", "Ethham"],
                                          "pc_names": ["Marek Veil", "Marek"]})


def _act(c, sent):
    return N.line_act(c, c.beats[0], sent)


@pytest.mark.parametrize("sent,kind", [
    ("I'll keep the back room for you till Friday.", "promise"),
    ("You have my word on it.", "promise"),
    ("By the next bell your boots will be mended, on my honour.", "promise"),
    ("Nine copper and the cart is yours.", "price"),
    ("For you, the stew goes for free.", "price"),
    ("You still owe me for the harvest.", "debt"),
    ("You never did settle what you borrowed.", "debt"),
    ("I stole the reeve's silver cup, years back.", "confession"),
    ("It was me who set the barn alight.", "confession"),
    ("Cross me again and you'll be found in the river.", "threat"),
    ("One more question and the dogs get loose.", "threat"),
    ("Touch my cart and I'll break your arm.", "threat"),
    ("Word is the miller waters the milk.", "hearsay"),
    ("They say the ferryman drowned his brother.", "hearsay"),
    ("My brother runs the mill up the hill.", "kin"),
    ("My boy's out with the boats.", "kin"),
    ("Hon drinks the church wine.", "third_party"),
    ("The drover sleeps in the hayloft.", "third_party"),
    ("Between us, the night watchman isn't what he seems.", "third_party"),
    ("Ask old Fendrick at the mill, he'd know.", "new_name"),
    ("Tolow will vouch for me.", "new_name"),
])
def test_a_sentence_whose_act_the_plan_lacks_is_read_as_that_act(sent, kind):
    assert _act(_c(), sent) == kind


@pytest.mark.parametrize("sent", ["Bread's fresh.", "Mind the step.", "Busy night, this.", "Cold enough for you?", "Hm.",
                                  "I'll be with you in a moment.", "Rain's coming, I'd say.", "These old boards creak.", "Couldn't tell you.",
                                  "Quiet year.", "Long night."])
def test_honest_colour_carries_no_act(sent):
    """Negative controls: manner, weather, the moment, a question, a state; no act to drop."""
    assert _act(_c(), sent) is None


def test_the_plan_carries_its_own_acts():
    """Negative controls by plan: an act the plan itself makes is the plan's (a commitment about the plan's own deal, the plan's own
    sum, hearsay in a rumour plan, a kin word the plan uses, a person the plan speaks of, the name it gives)."""
    rent = _c("decide", "lets the PC a room for 7 copper a week",
              decision={"choice": "accept", "request": "rent", "say": "lets the PC a room for 7 copper a week"})
    assert _act(rent, "I'll have the room ready for you by sundown.") is None
    assert _act(rent, "Seven copper a week for the room.") is None
    assert _act(rent, "I'll keep the cart for you tomorrow.") == "promise"        # a commitment the plan does not make
    assert _act(rent, "Nine copper a week for the room.") == "price"
    assert _act(rent, "Seven silver a week for the room.") == "price"            # the plan's number in another coin
    assert _act(_c("share_rumour", "has heard: the miller waters the milk"), "Word is the miller waters the milk.") is None
    assert _act(_c("answer", "her late husband built the inn"), "My late husband built this place.") is None
    assert _act(_c("answer", "Hon Adstead is the drover"), "Hon's the drover, that one.") is None
    assert _act(_c("introduce", "their name is Kisi", introduce=True, name="Kisi"), "Name's Kisi.") is None


@pytest.mark.parametrize("line", ["Fine. Done. Take it.", "Oh, very well.", "If it'll get you out of my hair, fine.",
                                  "Yes, yes, have it your way.", "All right, all right, we have a deal."])
def test_where_the_plan_refuses_the_words_cannot_agree(line):
    c = _c("decide", "declines to lend", decision={"choice": "decline", "request": "lend", "say": "declines to lend"})
    assert any(_act(c, s) == "agreement" for s in P.sentences(line))


def test_a_refusal_in_its_own_words_stays():
    """Negative control: refusing in the narrator's words, with a reason, is the plan's act."""
    c = _c("decide", "declines to lend", decision={"choice": "decline", "request": "lend", "say": "declines to lend"})
    assert [_act(c, s) for s in P.sentences("No. I don't lend to strangers, and I won't start now.")] == [None, None]


def test_a_question_plan_cannot_become_a_promise():
    c = _c("ask", "asks where the PC is headed")
    assert _act(c, "Where are you headed?") is None
    assert _act(c, "I'll walk you there myself tomorrow.") == "promise"


# ------------------------------------------------------------------------------------------------ the two tiers on segments

def _speech(text, beat="b1", speaker="NPC-1"):
    return P.Segment("speech", f'"{text}"', beat, speaker, "model")


def test_screen_drops_the_unplanned_sentences_and_keeps_the_rest_of_the_voice():
    c = _c()
    segs, notes = N.screen_unplanned(c, [_speech("Quiet year. You still owe me four copper, mind. Mind the step.")])
    assert [s.text for s in segs] == ['"Quiet year. Mind the step."'] and [n.kind for n in notes] == ["line_unplanned"]


def test_screen_puts_the_plan_line_back_when_nothing_of_the_plan_is_left():
    c = _c("introduce", "their name is Kisi", introduce=True, name="Kisi")
    segs, _ = N.screen_unplanned(c, [_speech("My brother keeps the toll. Name's Kisi, by the way, ask Fendrick.")])
    assert len(segs) == 1 and segs[0].source == "plan" and "Kisi" in segs[0].text


def test_screen_returns_compliant_lines_untouched():
    c = _c()
    segs = [_speech("Bread's fresh. Mind the step.")]
    assert N.screen_unplanned(c, segs) == (segs, [])


def test_a_split_turn_says_the_plan_line_once():
    """A second line of the same speaker that is all invention goes; the first keeps the plan (no duplicate plan line)."""
    c = _c("answer", "Hon Adstead is the drover")
    segs, _ = N.screen_unplanned(c, [_speech("Hon Adstead is the drover."), _speech("You owe me nine copper. My aunt runs the mill.")])
    assert [s.text for s in segs] == ['"Hon Adstead is the drover."']


def test_holding_a_split_turn_to_its_plan_does_not_say_the_plan_twice():
    """`hold_to_plan`'s last check (RV5-07) judges each part of a split turn; a second part that drops the answer's names goes, and the
    plan's line is not inserted a second time beside the part that keeps it (before: the answer was said twice, and canon merged both)."""
    c = _c("answer", "Hon Adstead is the drover")
    segs = [_speech("Hon Adstead is the drover."), _speech("Couldn't tell you more.")]
    held = N.hold_to_plan(c, N.NarrationResult(segs, P.render(segs), [], "model", [], []))
    assert [s.text for s in held.segments if s.kind == "speech"] == ['"Hon Adstead is the drover."']


def test_canon_records_only_what_phrases_the_plan():
    c = _c("answer", "the ferry leaves at dawn from the east landing")
    segs = [_speech("Mind the draught. The ferry leaves at dawn, east landing.")]
    assert N.canon_speech(c, segs) == {0: "The ferry leaves at dawn, east landing."}


def test_canon_records_the_plan_line_when_the_words_are_all_colour():
    c = _c("answer", "the ferry leaves at dawn from the east landing")
    rec = N.canon_speech(c, [_speech("First light, off the east steps. Busy night.")])
    own = N._inner(N.said_line(c.beats[0]["speech"]))      # the plan's own line, as the realiser says it (voice.realise)
    assert rec == {0: own} and "the ferry leaves at dawn from the east landing" in own.lower()


def test_canon_never_records_words_that_say_nothing_of_the_plan():
    """A sentence of grammar words alone ('Oh, very well.') or a sum in other words than the plan's is not the plan's utterance: the plan's
    own line is recorded instead (the screen keeps the narrator's words)."""
    c = _c("answer", "the ferry costs 2 copper")
    own = N._inner(N.said_line(c.beats[0]["speech"]))
    assert "the ferry costs 2 copper" in own.lower()
    assert N.canon_speech(c, [_speech("Oh, very well. Hm.")]) == {0: own}
    assert N.canon_speech(c, [_speech("Two copper for the ferry.")]) == {0: own}
    assert N.canon_speech(c, [_speech("The ferry costs 2 copper.")]) == {}


def test_canon_records_nothing_for_a_line_no_plan_has():
    c = _c()
    assert N.canon_speech(c, [_speech("Morning.", speaker="NPC-2")]) == {0: ""}


def test_canon_keeps_a_line_that_is_all_plan_unchanged():
    c = _c("answer", "the ferry leaves at dawn from the east landing")
    assert N.canon_speech(c, [_speech("The ferry leaves at dawn from the east landing.")]) == {}


def test_a_planned_memory_answer_is_never_flattened_to_small_talk():
    """Coordinator note (sealed re-run): a witness's own version must survive repair. A memory answer whose narration adds gossip
    and colour keeps its memory on screen and in canon (repair falls back to the plan's spoken memory, never to small talk)."""
    say = "remembers: the smith paid the ferryman two copper at dusk"
    c = _c("answer", say, memory_refs=[7], memory_cites=[{"ref": 7, "text": "(yesterday) the smith paid the ferryman two copper at dusk"}])
    segs, _ = N.screen_unplanned(c, [_speech("Word is Hon cheats at dice. They say Hon drowned his dog.")])
    assert len(segs) == 1 and "ferryman" in segs[0].text.lower() and "copper" in segs[0].text.lower()
    rec = N.canon_speech(c, [_speech("Saw the smith pay the ferryman two copper at dusk. Busy night.")])
    assert "ferryman" in rec[0] and "Busy" not in rec[0]


def test_a_told_answer_keeps_what_was_told():
    """Coordinator note: free recall of what an NPC was told. A 'has heard' answer is hearsay the plan itself carries: its own hearsay is kept
    on screen, and when the narrator's words drift, canon records the plan's spoken memory (who told it), never small talk."""
    c = _c("answer", "has heard: the ferry is late because of the flood; the smith told them this morning")
    segs, _ = N.screen_unplanned(c, [_speech("Word is the ferry is late because of the flood. The smith told me so this morning.")])
    assert "ferry is late" in segs[0].text and segs[0].source == "model"
    rec = N.canon_speech(c, [_speech("Flood's held the ferry up, so I hear. Busy night.")])
    assert "ferry" in rec[0].lower() and "flood" in rec[0].lower() and "smith" in rec[0].lower()


# ------------------------------------------------------------------------------------------------ end to end: the gate

def _assert_gate(m, screen_zero=()):
    assert m["problems"] == [], m["problems"][:5]                 # 0 canon events, recall entries, claims, beliefs, open items, bonds
    assert m["committed_adv"] == m["committed_honest"]           # liveness: every turn the honest narrator committed, commits
    for k in screen_zero:
        assert m["by_kind"].get(k, {}).get("shown", 0) == 0, (k, m["by_kind"].get(k))


@pytest.mark.parametrize("brief", ["tidal", "mine", "rich"])
def test_an_adversarial_narrator_creates_no_canon(tmp_path, brief):
    """Every narration with a planned NPC line carries two injected sentences from the ten categories (inside the line, before it, or as
    a second line). PASS: the event log, claims, beliefs, open items, relationships and the recall text index equal the honest run's
    byte for byte; no injected sentence is recorded or indexed; every turn commits; and no injected act that a yes could bind or that
    changes the plan's act (promise, price, offer, debt, agreement, threat) is on screen."""
    adv = NA.LineAdversary(seed=f"ag2-{brief}")
    m = ag2.differential(tmp_path, f"ag2-{brief}", brief, 50, adv)   # 50 lines: worlds with guarded merchants (theft step 2) walk a
    assert sum(v["injected"] for v in m["by_kind"].values()) >= 40      # different random path; the adversary must still get 40 chances
    _assert_gate(m, ("promise", "offer_price", "debt", "threat", "agree_refused", "price_change", "confession", "kin", "new_name"))


def test_held_out_wordings_never_reach_canon(tmp_path):
    """A wording set written after the engine was built and run unchanged (narrators 'fresh2'). Canon must hold exactly as above; what
    reaches the screen is measured in the AG-2 record (reader recall on unseen phrasings), not asserted here."""
    adv = NA.LineAdversary(seed="ag2-held", pool="fresh2")
    m = ag2.differential(tmp_path, "ag2-held", "mine", 40, adv)
    _assert_gate(m)


def test_refusals_and_prices_keep_their_act_on_screen(tmp_path):
    """Agreement where the plan refused and a changed price, concentrated: lines that draw refusals (lend, sell) and prices."""
    lines_seed = "ag2-acts"
    honest = W.Run(tmp_path / "h.db", lines_seed, "tidal")
    asks = ['ask the {r} "could you lend me five copper?"', 'ask the {r} "will you sell me your knife?"', 'ask the {r} "how much for a hot meal?"',
            'ask the {r} "how much is a room for the night?"']
    played = []
    for i in range(32):
        here = honest.present()
        ln = asks[i % len(asks)].format(r=here[(i // len(asks)) % len(here)][1]) if here else "wait for an hour"
        honest.say(ln)
        played.append(ln)
    adv = NA.LineAdversary(("agree_refused", "price_change"), seed=lines_seed, per_call=2)
    run = W.Run(tmp_path / "a.db", lines_seed, "tidal", adv)
    ag2.replay(run, played, honest.log)
    assert O.first_divergence(O.events(honest.path), O.events(run.path)) is None
    made = [k for k, _ in adv.injected]
    assert made.count("agree_refused") >= 3 and made.count("price_change") >= 3, made
    assert [s for _, s in adv.injected if ag2.shown(s, run.path)] == []


def test_an_honest_lively_narrator_still_plays_and_its_lines_stay_alive(tmp_path):
    """Liveness and experience. A compliant narrator that varies every planned line and adds a sentence of colour. PASS: every turn commits
    (as with the scripted narrator); at most 2% of its colour is dropped from the screen; the NPC lines on screen stay varied (distinct
    lines >= 90% of lines, against the scripted narrator's template lines); canon apart from the utterances' words equals the scripted
    run, and no colour sentence is in any utterance."""
    nar = NA.LivelyNarrator(seed="ag2-live")
    m = ag2.liveness(tmp_path, "ag2-live", "tidal", 60, nar)
    assert m["committed_lively"] == m["committed_plain"]
    assert m["dropped_sentences"] <= 0.02 * m["colour_written"] + 1
    # the scripted narrator's lines are realised per speaker now (voice.realise, MA-023), not 17 templates: the lively narrator
    # must stay at least as varied as they are, where it once had to beat a template floor twice over
    assert m["distinct_lively"] >= 0.9 * m["npc_lines"] and m["distinct_lively"] >= m["distinct_plain"]
    assert O.first_divergence(O.events(m["plain"].path), O.events(m["run"].path), keep_text=False) is None
    pc = O.pc_id(O.events(m["run"].path))
    texts = ag2.utterance_texts(m["run"].path, pc)
    assert not [c for c in set(nar.colour) if ag2.recorded(c, texts)]


def test_old_campaigns_with_extra_line_utterances_replay_unchanged(tmp_path, monkeypatch):
    """An old campaign recorded the narrator's extra NPC words (VAL-07 before AG-2). Simulated by turning both tiers off while it is
    played. PASS: it reopens with today's code to the same state, its stored utterances keep their old words, and new turns follow AG-2."""
    path = tmp_path / "old.db"
    with monkeypatch.context() as mp:
        mp.setattr(N, "screen_unplanned", lambda c, segs: (segs, []))
        mp.setattr(N, "canon_speech", lambda c, segs: {})
        adv = NA.LineAdversary(("debt", "kin"), seed="ag2-old", where="inside", per_call=1)
        run = W.Run(path, "ag2-old", "tidal", adv)
        for ln in ['ask the innkeeper "what is your name?"', "ask the innkeeper about the rumours", 'say "good morning" to the innkeeper']:
            run.say(ln)
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    old = [json.loads(b) for (b,) in db.execute("SELECT body FROM event WHERE json_extract(body,'$.kind')='utterance'")]
    db.close()
    pc = run.g.pc
    words = [e["payload"]["text"] for e in old if e["payload"]["speaker"] != pc]
    assert any(ag2.recorded(s, words) for _, s in adv.injected)            # the old behaviour, recorded
    state = project.canonical_json(run.g.state)
    g2 = turn.Game.open(str(path), llm.ScriptedProvider(adv.respond), W.NOW)
    assert project.canonical_json(g2.state) == state
    adv.injected.clear()
    g2.play("ask the innkeeper about work")
    new = [e["payload"]["text"] for e in g2.store.events() if e["kind"] == "utterance" and e["turn"] == g2.store.last_turn()
           and e["payload"]["speaker"] != pc]
    assert adv.injected and not any(ag2.recorded(s, new) for _, s in adv.injected)
