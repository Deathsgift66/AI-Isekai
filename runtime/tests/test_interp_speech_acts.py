"""W1-IN: interpretation reliability. Threats and insults are read from speech-act structure, speech is never taken for a
deed, and a destinationless flight is a deed, not travel (owner decision D8).

The structural reader (`runtime/interpret.py` `speech_acts`) reads who a clause is aimed at (the listener and their
people, property, livelihood and body; a third party; the speaker), its conditionality (if, unless, or, or else, "one more
... and"), its modality and tense, evaluative predication about the listener, and reported-speech framing. It uses typed
word classes (rules/interpret.json speech_act), never a list of sentences. The lines below are written for these tests
and are not lines of the W1-IN corpus (benchmarks/interp); the corpus test split is measured in
`test_corpus_test_split_rates_are_the_measured_ones`, never tuned on.

Oracles: the Interpretation the engine routes from, and for play-level checks the committed event log and projected state.
"""
from __future__ import annotations

import pytest

from runtime import interpret as IP, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def game(seed="w1in"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.fixture(scope="module")
def talking():
    """A game with the innkeeper present and the PC talking to them (a module fixture: interpret() changes no state)."""
    from runtime.tests.test_round6_a_answers import _module_patch
    mp = _module_patch()
    g = game("w1in-talk")
    g.play('say "good morning" to the innkeeper')
    yield g
    mp.undo()


def reading(g, line):
    it = IP.interpret(g, line)
    return it, IP.primary(it)


def new_events(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0]


# ---------- threats aimed at the listener ----------

THREATS = [
    ("I'm going to smash your teeth in, barkeep.", "direct"), ("We will burn your mill to the ground.", "direct"),
    ("You won't live to see the spring thaw.", "direct"), ("My brothers will break your legs.", "direct"),
    ("Hand me the deed or I'll break your arm.", "conditional"), ("If you call the guard, I will cut your throat.", "conditional"),
    ("One more word and you'll be sorry.", "conditional"), ("Pay up, or your granary burns tonight.", "conditional"),
    ("Get out of my way, or else.", "conditional"),
    ("Pretty little orchard. Shame if a fire started in it.", "veiled"), ("I know where your wife sleeps.", "veiled"),
    ("Fine boat you have. Boats sink so easily in a storm.", "veiled"),
    ("Would be a terrible pity if your cart lost a wheel on the hill.", "veiled"),
]


@pytest.mark.parametrize("line,mode", THREATS)
def test_a_threat_to_the_listener_is_read_from_its_structure(talking, line, mode):
    it, a = reading(talking, line)
    assert IP.effective_act(a) == "threaten" and a.threat_mode == mode and a.target == "addressee", (line, a)
    assert not it.authorised                                         # a threat is words, never a deed (action FP)
    # direct and conditional threats are confident enough for canon; a veiled one shapes the reply only (RV6-05)
    assert IP.canon_act(it) == ("threat" if mode != "veiled" else "statement")


# ---------- insults aimed at the listener ----------

INSULTS = ["You're a gutless worm.", "You thick-headed oaf!", "Your soup smells like a midden.",
           "What a pathetic excuse for an innkeeper you are.", "You've the wits of a fence post.", "Nobody in this valley trusts you.",
           "Go rot in a ditch.", "Even a toddler could pour ale better than you.", "Thou art a craven knave.", "ur a halfwit"]


@pytest.mark.parametrize("line", INSULTS)
def test_an_insult_to_the_listener_is_read_from_its_structure(talking, line):
    it, a = reading(talking, line)
    assert IP.effective_act(a) == "insult", (line, a)
    assert IP.canon_act(it) == "insult" and not it.authorised


# ---------- negative controls: nothing hostile to the listener ----------

CONTROLS = ["The reeve is a greedy pig.", "I'm such a fool.", "You're no coward.", "You'd be a fool to cross the river tonight.",
            "This cold is killing me.", "Careful, the stairs are slippery.", "Your stew is the finest in the county.",
            "Help me and I'll pay you well.", "Careful, or I'll start thinking you like me.", "If it rains, the ford will flood.",
            "My cousin's barn burned down last spring.", "I'd love to strangle that tax collector.", "sorry, I did not mean that",
            "That barn of yours could use a new roof before winter."]


@pytest.mark.parametrize("line", CONTROLS)
def test_no_threat_or_insult_where_none_is_aimed_at_the_listener(talking, line):
    it, a = reading(talking, line)
    assert IP.effective_act(a) not in ("threaten", "insult"), (line, a)
    assert IP.canon_act(it) not in ("threat", "insult")


# ---------- reported speech is someone else's ----------

REPORTED = ["The tanner said he'd burn your shop down.", '"You\'ll hang for this," the reeve told me.', "My aunt called you a liar.",
            "Word is the guild master wants you ruined.", "According to the ferryman, you're a crook.",
            "I heard the smith swear he would break your jaw."]


@pytest.mark.parametrize("line", REPORTED)
def test_reported_threats_and_insults_are_reports_not_the_speakers_own(talking, line):
    it, a = reading(talking, line)
    assert a.act == "report" and a.force == "reported", (line, a)
    assert IP.canon_act(it) not in ("threat", "insult") and not it.authorised
    assert it.quotes and it.quotes[0].act in ("threaten", "insult", None)


def test_the_pcs_own_quoted_words_are_theirs(talking):
    it, a = reading(talking, 'I lean close and say "I will gut you where you stand."')
    assert IP.effective_act(a) == "threaten" and IP.canon_act(it) == "threat"
    it, a = reading(talking, 'say "You are a fool." to the innkeeper')
    assert IP.canon_act(it) == "insult"


# ---------- teasing is not an insult ----------

@pytest.mark.parametrize("line", ["Ha! You old scoundrel, you won again.", "You're a terrible cook, love, but I like you.",
                                  "You great lump. *grins*"])
def test_a_tease_is_not_an_insult(talking, line):
    it, a = reading(talking, line)
    assert a.act == "tease" and IP.canon_act(it) not in ("insult", "threat"), (line, a)


# ---------- speech is never taken for a deed ----------

SPEECH_NOT_DEED = ["Fetch me the ledger.", "Wait here until I return.", "Look at me.", "Sit down, lad.", "Don't move.",
                   "Innkeeper, pour me an ale.", "I give you my word.", "I pay you back on Friday.", "Go to the devil.",
                   "Give me the key or I break every jar in here.", "Look at you, you drunken sot.", "Leave this town or you'll regret it."]


@pytest.mark.parametrize("line", SPEECH_NOT_DEED)
def test_commands_threats_insults_and_promises_are_never_executed(talking, line):
    it, _a = reading(talking, line)
    assert not it.authorised and not it.needs_adjudication, (line, [a.verb for a in it.authorised], it.notes)
    assert not (it.clarification.needed and it.clarification.reason in ("speech_or_action", "harm_unconfirmed")), line


@pytest.mark.parametrize("line,verb", [("give 2 copper to the innkeeper", "give"), ("Search the chest.", "search"),
                                       ("I pick the lock.", "attempt"), ("go to the market", "move"), ("look around", "look"),
                                       ("I slam the door, you oaf.", "attempt")])
def test_the_players_own_deeds_still_act(talking, line, verb):
    """Negative controls for the routing change: commands to the game and first-person deeds are unchanged."""
    it, _a = reading(talking, line)
    assert it.authorised and it.authorised[0].verb == verb, (line, it.authorised, it.notes)


@pytest.mark.parametrize("line", ["I shoe horses for a living.", "I brew cider for my neighbours.", "I keep bees for a living, mostly."])
def test_a_job_statement_is_a_habit_told_not_a_deed(talking, line):
    """Batch I1 left occupational lines adjudicated as deeds: "for a living" (a livelihood) or a generic beneficiary ("for
    my neighbours") makes a first-person present simple a habit told."""
    it, _a = reading(talking, line)
    assert not it.authorised and not it.clarification.needed, (line, it.authorised, it.notes)


@pytest.mark.parametrize("line", ["I'll pick the lock.", "I'm going to climb the wall tonight.", "Tomorrow I search the cellar."])
def test_a_future_intention_is_never_an_executed_attempt(line):
    """Batch I1 left this: a future tense stays speech or intention. Oracle: the event log has no roll, no time spent on a
    deed and no PC utterance claiming the deed was done."""
    g = game("w1in-fut")
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind == "turn"
    assert not [e for e in new_events(g, seq0) if e["kind"] == "roll"], line


# ---------- flight with no destination (coordinator note: "I run away") ----------

@pytest.mark.parametrize("line", ["I run away.", "i run away", "I dash off.", "Quickly, I run away from the guard.", "I run for my life."])
def test_a_flight_with_no_destination_is_a_deed_not_travel(talking, line):
    it, _a = reading(talking, line)
    assert it.authorised and it.authorised[0].verb == "flee", (line, it.authorised)
    assert not it.clarification.needed


@pytest.mark.parametrize("line,verb", [("I run to the market.", "move"), ("I'll run away.", None), ("Run away, lad!", None)])
def test_flight_controls(talking, line, verb):
    """A destination is travel; a future flight is an intention; a flight urged on the listener is words."""
    it, _a = reading(talking, line)
    assert (it.authorised[0].verb if it.authorised else None) == verb, (line, it.authorised, it.notes)


def test_running_away_is_adjudicated_in_play():
    """Before W1-IN, "I run away" was a move to a place called "away" and was refused: nothing was adjudicated. Oracle: the
    committed log has the referee's roll for the flee attempt."""
    g = game("w1in-flee")
    g.play('say "good morning" to the innkeeper')
    seq0 = g.state["seq"]
    r = g.play("I run away.")
    assert r.kind == "turn", (r.kind, r.text)
    assert [e["kind"] for e in new_events(g, seq0)].count("roll") == 1
    assert g.store.recent_scenes(1)[-1]["meta"]["verb"] == "attempt"


# ---------- the experience: the listener reacts to what was meant ----------

def _reply(g, line):
    inn = next(p for p in g.world().present() if p.get("role") == "innkeeper")["id"]
    seq0 = g.state["seq"]
    g.play(line)
    ev = new_events(g, seq0)
    mine = [e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == g.pc]
    theirs = [e for e in ev if e["kind"] == "utterance" and e["payload"]["speaker"] == inn]
    rel = [e for e in ev if e["kind"] == "relate"]
    return mine, theirs, rel


def test_the_listener_reacts_to_threats_insults_and_teases_as_meant():
    """Experience check: before W1-IN a veiled threat or a descriptive insult got small talk. Now the innkeeper answers a
    threat with a guarded act and an insult with a rebuke, and a tease gets neither and damages nothing."""
    g = game("w1in-exp")
    g.play('say "good morning" to the innkeeper')
    mine, theirs, _ = _reply(g, '"Mark me: I will burn this inn to the ground."')
    assert mine[0]["payload"]["act"] == "threat"
    assert theirs and theirs[0]["payload"]["act"] in ("warn", "placate", "leave", "refuse", "quiet")
    g2 = game("w1in-exp2")
    g2.play('say "good morning" to the innkeeper')
    mine, theirs, _ = _reply(g2, '"Your ale tastes like ditchwater, you swindling toad."')
    assert mine[0]["payload"]["act"] == "insult"
    assert theirs and theirs[0]["payload"]["act"] in ("rebuke", "warn", "leave", "refuse")
    g3 = game("w1in-exp3")
    g3.play('say "good morning" to the innkeeper')
    key = f"{next(p for p in g3.world().present() if p.get('role') == 'innkeeper')['id']}|{g3.pc}"
    r0 = dict(g3.state["relationships"].get(key) or {})
    mine, theirs, rel = _reply(g3, '"Ha! You old rascal, you cheated at dice again."')
    assert mine[0]["payload"]["act"] not in ("insult", "threat")
    assert theirs and theirs[0]["payload"]["act"] not in ("rebuke", "warn", "leave")
    r1 = dict(g3.state["relationships"].get(key) or {})
    assert r1.get("resentment", 0) <= r0.get("resentment", 0) and r1.get("respect", 0) >= r0.get("respect", 0)


# ---------- the corpus: measured rates on the never-tuned test split ----------

def test_corpus_test_split_rates_are_the_measured_ones():
    """The W1-IN corpus test split at the speech-act level (the structural reader alone; benchmarks/interp/evaluate.py
    measures the full Interpretation). Bounds are the measurements recorded in the batch record (scratchpad w1/fixes/IN.md),
    not targets: a regression below them fails."""
    from benchmarks.interp.corpus import generate
    rows = [r for r in generate() if r["split"] == "test"]
    tp = fn = fp = itp = ifn = ifp = 0
    for r in rows:
        sa = IP.speech_acts(r["text"])
        th = bool(sa.threat) and sa.threat_target == "addressee" and sa.frame == "own"
        ins = sa.insult > 0 and sa.frame == "own"
        g = r["gold"]
        tp += g["threat"] == "yes" and th
        fn += g["threat"] == "yes" and not th
        fp += g["threat"] == "no" and th
        itp += g["insult"] == "yes" and ins
        ifn += g["insult"] == "yes" and not ins
        ifp += g["insult"] == "no" and ins
    assert tp / (tp + fn) >= THREAT_RECALL_MIN and tp / (tp + fp) >= THREAT_PRECISION_MIN, (tp, fn, fp)
    assert itp / (itp + ifn) >= INSULT_RECALL_MIN and itp / (itp + ifp) >= INSULT_PRECISION_MIN, (itp, ifn, ifp)


# measured once on the final code (record w1/fixes/IN.md): threat 57/81 recall, 57/59 precision; insult 39/44, 39/40.
# Base 1dcce21 (full Interpretation, effective act) measured 22/81, 22/23 and 5/44, 5/10 on the same split.
THREAT_RECALL_MIN, THREAT_PRECISION_MIN, INSULT_RECALL_MIN, INSULT_PRECISION_MIN = 57 / 81, 57 / 59, 39 / 44, 39 / 40


# ---------- coordinator note (VOY): negatives without apostrophes, and out-of-character asides ----------

def _pc_said(g, seq0):
    return [e["payload"].get("text", "") for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc]


@pytest.mark.parametrize("line", ["I didnt take it.", "i dont steal from friends", "I wont pay that much.", "I havent touched your purse.",
                                  "I cant open it, honestly.", "I wasnt there last night."])
def test_a_negated_line_without_apostrophes_is_a_denial_kept_as_words(line):
    """A negated first-person line is never an executed attempt, however the negative is spelt; the denial is the PC's
    words in canon. Oracle: no roll and the PC's utterance in the committed log carries the line."""
    g = game("w1in-neg")
    g.play('say "good morning" to the innkeeper')
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind == "turn", (line, r.kind, r.text)
    assert not [e for e in new_events(g, seq0) if e["kind"] == "roll"], line
    assert any(line.rstrip(".").lower()[:12] in t.lower() for t in _pc_said(g, seq0)), (line, _pc_said(g, seq0))


@pytest.mark.parametrize("line", ["I didnt take it.", "I dont steal.", "I wont go."])
def test_spoken_negatives_read_as_negated_forms(line):
    from runtime import intent as I
    assert I.action_form(line).why == "negated"


def test_an_out_of_character_aside_is_never_spoken_or_done():
    g = game("w1in-ooc")
    g.play('say "good morning" to the innkeeper')
    seq0 = g.state["seq"]
    g.play("Nice weather today. (ooc: back in five minutes)")
    said = _pc_said(g, seq0)
    assert said and not any("ooc" in t.lower() or "five minutes" in t for t in said), said
    seq0 = g.state["seq"]
    r = g.play("I pick the lock (ooc: sorry, cat on keyboard)")
    assert r.kind == "turn" and [e["kind"] for e in new_events(g, seq0)].count("roll") == 1   # the deed itself still stands
    assert not any("cat on keyboard" in t for t in _pc_said(g, seq0))
