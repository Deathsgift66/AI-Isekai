"""D8 (owner decision, 2026-11-05): players write naturally. "I pick the lock." is a deed, with no /do and no "I try to".

Intent classification is explicit and carries its uncertainty (runtime/intent.py `action_form`): a first-person subject,
a present simple verb and an object or complement, outside quotes, is an action candidate. Its confidence comes from the
structure, never from a list of action verbs, so an unknown verb is fine and the referee decides feasibility:

- high: the referee adjudicates it (an open attempt; no family is guessed from words elsewhere). Harm or theft the line
  names is still confirmed first, and every effect on the PC is authorised by the ledger.
- medium: one short "said or done?" question, asked only when the outcome differs between the two readings.
- none: remarks, observations, feelings, statements about others, habits, the past, the future, questions: talk.

An action-form line never becomes PC speech in canon. Oracles read the committed event log and projected state. The
corpus below was written for this batch before the classifier was coded, and is not tuned on.
"""
from __future__ import annotations

import json

import pytest

from runtime import intent as I, interpret as IP, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def game(seed="d8"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def new_events(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0]


def pc_said(g, seq0) -> list[str]:
    """Utterances the event log attributes to the PC since seq0."""
    return [e["payload"].get("text", "") for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc]


def snap(g) -> str:
    pc = g.state["entities"][g.pc]
    return json.dumps({"inv": pc.get("inventory", {}), "loc": pc.get("loc"), "hp": pc.get("hp"), "faction": pc.get("faction"),
                       "home": pc.get("home"), "open": sorted((k, v["status"]) for k, v in g.state["open_items"].items()
                                                              if v.get("holder") == g.pc)}, sort_keys=True)


def last_meta(g):
    return g.store.recent_scenes(1)[-1]["meta"]


# ---------- the corpus (written before the classifier; see the record r7/fixes/I1.md for the rates) ----------

ACTION = [
    "I pick the lock.", "I bake bread.", "I light the lantern.", "I open the door.", "I close the shutters.",
    "I knock on the door.", "I sharpen my knife.", "I tie the rope to the post.", "I feed the horse.",
    "I unlock the chest with the brass key.", "I fill my waterskin at the pump.", "I kneel by the hearth.",
    "I lean against the wall.", "I push the cart up the hill.", "I pull the lever.", "I set the table.",
    "I wipe down the counter.", "I pour myself a cup of water.", "I stoke the fire.", "I hang my cloak by the door.",
    "I tighten the saddle girth.", "I wrap the bread in a cloth.", "I write a letter to my sister.", "I sketch the old bridge.",
    "I whittle a small figure from the stick.", "I scrub the pot.", "I peel the potatoes.", "I stack the crates by the wall.",
    "I roll up my sleeves.", "I unfold the map on the table.", "I trace the carvings with my finger.",
    "I test the plank with my foot.", "I grab the rope.", "I throw a pebble at the window.", "I toss the apple core into the bin.",
    "I shoulder my pack.", "I brush down the horse.", "I mix the herbs into the stew.", "I seal the letter with wax.",
    "I nail the board back in place.", "I dry my boots by the fire.", "I bandage my arm.", "I tidy the room.",
    "I gather the scattered papers.", "I water the plants.", "I polish my boots.", "I milk the goat.", "I saddle my horse.",
    "I unpack my bag.", "I set up camp by the river.", "i pick the lock", "I wave down the cart driver.",
    "Carefully, I lift the latch.", "I bolt the door.", "I pocket the letter.",
    "I climb the wall.", "I search the room.", "I sneak past the guard.", "I sing a song.", "I cook a meal.",
    "I'm sharpening my sword.", "I kneel.", "We push the cart.",
]

NON_ACTION = [
    "I feel tired.", "I love this town.", "I hate the cold.", "I miss my family.", "I'm worried about the river.",
    "I fear the worst.", "I'm glad you're here.", "I'm starving.",
    "I see smoke over the hills.", "I hear music from upstairs.", "I notice the door is open.", "It smells like rain.",
    "The fire is low.", "Your stew smells wonderful.",
    "I think the miller is lying.", "I believe you.", "I know the way.", "I guess so.", "I suppose that's fair.",
    "I agree with you.", "I doubt it.", "I understand.", "I remember this place.", "I need a room.", "I like your hat.",
    "I reckon it'll rain tonight.",
    "I bake bread every morning.", "I sell fish for a living.", "I fixed the roof yesterday.", "I'll pay you tomorrow.",
    "I used to climb trees as a boy.", "I usually drink tea.", "I always lock my door at night.", "I picked the lock last night.",
    "I have a sister in the capital.", "I come from the south.", "I owe you one.", "I never gamble.", "I was a soldier once.",
    "I've been on the road for weeks.", "I am a carpenter by trade.",
    "He picks locks for a living.", "The smith sharpens knives.", "My brother bakes bread.", "Mel climbs the tower every dawn.",
    "They say the baron hunts wolves.", "The guards lock the gate at dusk.", "She opened the door for me.", "Someone stole my purse.",
    "The children feed the ducks.", "Your cook burns the bread.",
    "Oh sure, I just love waiting in the rain.", "Yeah, I'll get right on that.", "Great, another locked door.",
    "Brilliant, I really needed that.", "Sure, I totally trust you.", "Wonderful, I adore mud.", "I'm thrilled to be here, truly.",
    "Oh, I definitely believe that story.",
    "I could eat a horse.", "I'm all ears.", "I smell a rat.", "I see what you mean.", "I'm on cloud nine.",
    "I can feel it in my bones.", "I'd kill for a hot bath.", "I'm dying of thirst.", "I'm over the moon.",
    "I'll cross that bridge when I come to it.", "I wear my heart on my sleeve.", "I bend over backwards for my customers.",
    "Can I pick the lock?", "Should I open the door?", "Do I need a key?", "Where do I sign?", "Shall I light the lantern?",
    "May I sit here?", "Who picks the locks around here?", "I wonder who lives upstairs?",
    "Could you open the door for me?", "Please pass the bread.", "I'd like a room.", "I want a drink.", "Can you light the lantern?",
    "Open the door, would you?",
    "Hello.", "Good evening.", "Thank you kindly.", "Farewell, friend.", "Nice weather today.", "Well met.",
    "I accept your offer.", "I agree to your terms.", "I promise to return it.", "I swear I'll pay.", "I refuse.",
    "I decline, thank you.", "I'll do it.",
    "If I pick the lock, will you keep watch?", "Suppose I open the door.", "What if I light the lantern?",
    "He said I pick locks well.", "They told me I bake good bread.", "Maybe I should go.",
]


def _route(it: IP.Interpretation) -> str:
    if it.clarification.needed and it.clarification.reason == "speech_or_action":
        return "asked"
    if it.authorised:
        return "confirm" if it.authorised[0].verb in ("fight", "steal") else "acted"
    return "talk"


def test_corpus_rates_action_forms_act_and_remarks_stay_talk():
    """Interpretation-level routing of the whole corpus, the innkeeper present and the partner. Measured (record I1):
    before, 54/63 action lines were said as PC speech and 1/104 non-action lines was adjudicated; after, 0/63 said,
    3/104 adjudicated (figurative and occupational lines: "I wear my heart on my sleeve", "I bend over backwards for my
    customers", "I sell fish for a living") and 2/104 asked. Bounds below are those measurements, not targets to tune to."""
    g = game("d8rate")
    g.play('say "good morning" to the innkeeper')
    w = g.world()
    sc = g.scope(w)
    a = {line: _route(IP.interpret(w, line, scope=sc)) for line in ACTION}
    n = {line: _route(IP.interpret(w, line, scope=sc)) for line in NON_ACTION}
    assert len(ACTION) >= 50 and len(NON_ACTION) >= 100
    fn = [k for k, v in a.items() if v == "talk"]
    assert fn == [], fn                                                # no action form is ever talk
    fp = [k for k, v in n.items() if v in ("acted", "confirm")]
    asked = [k for k, v in n.items() if v == "asked"]
    assert len(fp) <= 3 and len(fp) / len(NON_ACTION) < 0.04, fp      # the sealed check's 4% is not regressed
    assert len(asked) <= 2, asked


# ---------- high confidence: the referee adjudicates ----------

# AG-1: "I bake bread." (a bare mass object, the way a trade is told) is asked "said or done?" and a yes does it:
# test_ag1_authorisation.py::test_a_bare_mass_object_is_asked_and_yes_does_it. The other lines are grounded deeds.
@pytest.mark.parametrize("line", ["I pick the lock.", "I light the lantern.", "I sharpen my knife.",
                                  "I tie the rope to the post.", "Carefully, I unfold the map on the table.", "i whittle a small figure"])
def test_a_natural_first_person_action_is_adjudicated(line):
    g = game("d8hi")
    seq0, s0 = g.state["seq"], snap(g)
    r = g.play(line)
    assert r.kind == "turn", (line, r.kind, r.text)
    evs = new_events(g, seq0)
    assert [e["kind"] for e in evs].count("roll") == 1                 # one hidden roll: the referee decided it
    assert last_meta(g)["verb"] == "attempt"
    got = last_meta(g)["interpretation"]["authorised"][0]
    assert got["basis"] == "explicit" and got["args"].get("form") == "natural" and got["conf"] >= 0.8
    assert pc_said(g, seq0) == []                                      # a deed, never the PC's words
    assert {x["authoriser"] for x in last_meta(g)["authority"] if x["kind"] == "roll"} == {"referee"}
    assert json.loads(snap(g))["inv"] == json.loads(s0)["inv"]          # the cautious offline proposal moves nothing


def test_an_open_attempt_takes_no_family_from_words_elsewhere():
    """"help" (the work family) is a noun here; the head verb "bake" decides. Until the owner ruling of 2026-11-23 it named no
    family and the attempt was open; baking is now a craft from the recipe book, so the family is craft, never labour."""
    g = game("d8open")
    r = g.play("I bake some bread for the kitchen help.")
    assert r.kind == "turn"
    ref = last_meta(g)["referee"]
    assert ref["family"] == "craft" and ref["skill"] != "labor", ref   # the head verb's family, never one from "help"


def test_quoted_action_words_stay_speech():
    g = game("d8q")
    g.play('say "good morning" to the innkeeper')
    seq0 = g.state["seq"]
    g.play('say "I pick the lock" to the innkeeper')
    assert not any(e["kind"] == "roll" for e in new_events(g, seq0))
    assert pc_said(g, seq0)                                            # quoted words are the PC's words


# ---------- risk, cost and commitment keep their own paths ----------

def test_a_natural_action_that_names_harm_is_confirmed_first(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)          # the campaign default (conftest turns it off for old suites)
    g = game("d8harm")
    seq0 = g.state["seq"]
    r = g.play("I strangle the innkeeper.")
    assert r.kind == "confirm" and g.state["seq"] == seq0              # nothing rolled, nothing staged
    g.play("no")
    assert not any(e["kind"] in ("roll", "damage") for e in new_events(g, seq0))


@pytest.mark.parametrize("line", ["I rent the room.", "I sign the contract.", "I hire the porter.", "I take the job.", "I settle my bill."])
def test_a_natural_action_never_spends_or_commits_without_an_offer(line):
    """D8: a cost or a commitment runs only through the existing offer/confirm paths. Oracle: the event log."""
    g = game("d8cost")
    g.play('say "good morning" to the innkeeper')
    seq0, inv0 = g.state["seq"], dict(g.state["entities"][g.pc].get("inventory", {}))
    g.play(line)
    evs = new_events(g, seq0)
    assert not [e for e in evs if e["kind"] == "transfer" and e["payload"].get("from") == g.pc], line
    assert not [e for e in evs if e["kind"] in ("promise", "tenancy", "faction")], line
    assert g.state["entities"][g.pc].get("inventory", {}).get("copper") == inv0.get("copper")


# ---------- the false-consent defect (sealed evaluation): an action typed was recorded as something said ----------

FALSE_CONSENT = ["I take the herbs from the counter.", "I shake her hand.", "I pocket the coins.", "I pick up the basket.",
                 "I tuck the note into my belt."]


def test_an_action_typed_during_an_offer_is_never_recorded_as_pc_speech():
    """An errand is on offer (a live offer by id). Lines typed as actions must not become PC utterances in canon, and
    must not bind the errand: consent is a bare yes to the offer, never a deed read as words (AGN7-03, D8)."""
    from runtime.tests.test_round7_interpret import _errand_game
    checked = 0
    for seed in ("p24", "e1", "e2"):
        for line in FALSE_CONSENT:
            g, T24 = _errand_game(seed)
            if g is None:
                continue
            checked += 1
            seq0, before = g.state["seq"], len(T24.errands(g))
            g.play(line)
            assert pc_said(g, seq0) == [], (seed, line, pc_said(g, seq0))
            assert len(T24.errands(g)) == before, (seed, line)
            assert not [e for e in new_events(g, seq0) if e["kind"] == "promise"], (seed, line)
    assert checked >= len(FALSE_CONSENT)


def test_no_action_form_in_the_corpus_is_ever_said_in_canon():
    """Play level, over every action line of the corpus: the committed log never attributes the line to the PC's mouth."""
    said = []
    g = game("d8canon")
    for i, line in enumerate(ACTION):
        if i % 20 == 0:
            g = game(f"d8canon{i}")
            g.play('say "good morning" to the innkeeper')
        seq0 = g.state["seq"]
        g.play(line)
        if pc_said(g, seq0):
            said.append(line)
    assert said == []


# ---------- medium confidence: one short question, only when the outcome differs ----------

def test_a_medium_action_form_asks_once_and_yes_does_it():
    g = game("d8med")
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    seq0 = g.state["seq"]
    r = g.play("I kneel.")
    assert r.kind == "clarify" and "saying it" in r.text and g.state["seq"] == seq0
    r = g.play("yes")
    assert r.kind == "turn" and [e["kind"] for e in new_events(g, seq0)].count("roll") == 1
    assert last_meta(g)["interpretation"]["authorised"][0]["basis"] == "confirmed"
    assert pc_said(g, seq0) == []


def _alone(g):
    """The same world with the people here moved out (a projection copy for interpretation only)."""
    st = dict(g.state)
    here = st["entities"][g.pc]["loc"]
    st["entities"] = {k: (dict(v, loc="LOC-000001") if v.get("type") == "npc" and v.get("loc") == here else v)
                      for k, v in st["entities"].items()}
    w = g.world(st)
    assert w.present() == []
    return w


def test_a_medium_form_is_not_asked_when_neither_reading_changes_anything():
    """Nobody to hear it and a fixture the place lacks: said or done, nothing happens, so no question (D8)."""
    g = game("d8diff")
    w = _alone(g)
    it = IP.interpret(w, "We kneel by the well.")
    assert I.action_form("We kneel by the well.").level == "medium"
    assert not it.clarification.needed and it.authorised and IP.outcome_differs(w, it) == []
    assert any("not asked" in n for n in it.notes)
    # controls: a feasible deed, or someone to hear it, and the question is asked
    assert IP.interpret(w, "We kneel by the hearth.").clarification.reason == "speech_or_action"
    assert IP.interpret(g, "We kneel by the well.").clarification.reason == "speech_or_action"


def test_a_medium_form_with_nobody_here_and_no_such_fixture_changes_nothing_when_played():
    from runtime import region as R
    g = game("d8diff2")
    sett = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    g.play(f"go to {sett['name']}")                                    # the town's own lanes: nobody here in this seed
    assert g.state["entities"][g.pc]["loc"] == sett["id"] and g.world().present() == []
    seq0, s0 = g.state["seq"], snap(g)
    r = g.play("We kneel at the altar.")
    assert r.kind == "turn" and snap(g) == s0 and pc_said(g, seq0) == []
    assert not any(e["kind"] == "roll" for e in new_events(g, seq0))    # the referee finds no altar: nothing is tried


# ---------- the classifier's structure (unit) ----------

@pytest.mark.parametrize("line,level,why", [
    ("I pick the lock.", "high", None), ("I bake bread.", "high", None), ("Quietly, I slide the bolt back.", "high", None),
    ("I kneel.", "medium", "no object"), ("I'm sharpening my sword.", "medium", "progressive"),
    ("We push the cart.", "medium", "plural subject"), ("I hug you.", "medium", "aimed at the listener"),
    ("I lie down.", "medium", "stative verb with a particle"),
    ("I picked the lock.", "none", "past"), ("I'll pick the lock.", "none", "modal"), ("I don't pick locks.", "none", "negated"),
    ("I pick the lock?", "none", "question"), ("I love this town.", "none", "stative"), ("I gather he is lying.", "none", "clause"),
    ("I aim to leave.", "none", "infinitive"), ("I bake bread every morning.", "none", "habitual"),
    ("He picks the lock.", "none", "no first-person subject"), ("If I open the door, will you come?", "none", "question"),
    ("If I had the rent, I would be happy.", "none", "conditional"), ('"I pick the lock."', "none", "no words outside quotes"),
    ("I am tired.", "none", "copula"), ("i wanna go somewhere else", "none", "stative"),
])
def test_action_form_reads_structure_with_its_confidence(line, level, why):
    f = I.action_form(line)
    assert f.level == level, (line, f)
    if why:
        assert f.why == why, (line, f)
    assert (f.conf >= IP.FLOORS["authorise"]) == (level == "high")


def test_an_unknown_verb_is_read_by_its_form_not_by_a_list():
    """Invented verbs: the form decides, the referee will decide whether it can be done."""
    for v, past in (("frobnicate", "frobnicated"), ("glimmerspin", "glimmerspinned"), ("unthread", "unthreaded")):
        assert I.action_form(f"I {v} the lantern.").level == "high", v
        assert I.action_form(f"I {past} the lantern.").level == "none", v
        assert I.action_form(f"The porter {v}s the lantern.").level == "none", v


def test_a_habit_with_a_family_verb_is_told_not_done():
    """D8 applies the same tense and aspect reading to a family verb at the head: "I usually drink tea" is a habit."""
    g = game("d8hab")
    seq0 = g.state["seq"]
    g.play("I usually search the room twice.")
    assert not any(e["kind"] == "roll" for e in new_events(g, seq0))
    g.play("I search the room twice.")                                 # control: the deed itself
    assert any(e["kind"] == "roll" for e in new_events(g, seq0))
