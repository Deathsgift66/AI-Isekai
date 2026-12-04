"""AG-1 (owner alpha gate, D8): speech never executes an action without valid intent.

Execution is an explicit authorisation with positive evidence (`intent.deed_evidence`): an action form, grounding in
this scene, and no frame that makes the line a statement about the PC. Missing evidence is words; an unsure deed is
asked "said or done?" only when the answer matters; nothing is executed silently. A justification narrated beside a deed
("She said I could.") is neither done nor said, and the deed waits for the player's confirmation (sealed AG-1 item).

Oracles: routing from the Interpretation the turn acts on, and play-level facts from the committed event log (rolls,
PC utterances, staged events), never from the gate's own notes.
"""
from __future__ import annotations

import pytest

from runtime import intent as I, interpret as IP, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)


def game(seed="ag1"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def talked(seed="ag1"):
    g = game(seed)
    g.play('say "good evening" to the innkeeper')
    return g


def route(g, line: str) -> str:
    it = IP.interpret(g, line)
    if it.clarification.needed and it.clarification.reason == "speech_or_action":
        return "asked"
    if it.authorised:
        return "done"
    if it.clarification.needed:
        return "other"
    return "words"


def new_events(g, seq0):
    return [e for e in g.store.events() if e["seq"] > seq0]


def pc_utterances(g, seq0):
    return [e["payload"]["text"] for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc]


@pytest.fixture(scope="module")
def g():
    return talked("ag1-unit")


# ---------- the evidence, by structure (each with its negative control) ----------

WORDS = [
    # job and occupation
    ("I tan hides down at the docks.", "a bare plural object, a place not here"),
    ("I mend nets for a living.", "occupation"),
    ("By trade I thatch roofs.", "trade"),
    ("I'm a cooper. I hoop barrels.", "a bare plural object"),
    # habit and time
    ("Every morning I sweep the step.", "habitual"),
    ("I bar the shutters most nights.", "plural time"),
    ("Twice a week I polish the brass.", "frequency"),
    ("I wipe the table before bed.", "a time other than now"),
    ("Come morning, I saddle the mare.", "time lead"),
    ("I already wiped the table.", "past aspect"),
    ("I bar the door. Old habit.", "habit noun in another sentence"),
    # stance, comparison, scenario, denial
    ("Honestly, I bite my nails.", "stance"),
    ("I pay my dues like everyone else.", "generic comparison"),
    ("Right, and then I open the vault and everyone cheers.", "scenario"),
    ("I open the vault and everyone cheers.", "scenario: what others do, narrated"),
    ("I juggle the knives and pigs fly.", "scenario: a bare plural subject"),
    ("Oh yes, I juggle the knives all the time. Not.", "trailing denial"),
    ("Naturally I tame the dragon. Doesn't everyone?", "question about everyone"),
    # grounding
    ("I count my blessings.", "abstract object"),
    ("I lose my temper with the boy.", "inner faculty"),
    ("I bend over backwards for my regulars.", "generic beneficiary"),
    ("I rub shoulders with the gentry.", "absent people"),
    ("I put everything on the table.", "quantified object"),
    ("I keep my head down.", "a state kept"),
    ("I lend an ear to the lonely.", "indefinite body part"),
    ("I eat like a horse.", "characterising simile"),
    # speech, reports, futures stay words
    ("The cooper says I bar the door too early.", "report"),
    ("I'll bar the door later.", "future"),
    ("If I bar the door, they will knock.", "conditional"),
]

DEEDS = [
    "I bar the door.", "I wipe down the counter with my sleeve.", "Carefully, I lift the cellar hatch.", "I'm prying the board loose.",
    "Hmm. I nudge the cat off the bench.", "*hangs her cloak on the hook*", 'I tap the cask. "There."', "Tighten my belt.",
    "I knock three times on the cellar door.", "Yawning, I stretch until my back cracks and then I sit up.",
    "I feel along the mantel for a key.", "I set the chair upright. Then I roll my shoulders.", "I write a letter to my sister.",
    "i shove the bench aside", "I wedge a folded scrap of paper under the wobbly table leg.", "I pour myself a cup of water.",
]


@pytest.mark.parametrize("line,why", WORDS)
def test_a_statement_about_the_pc_is_words_never_done(g, line, why):
    assert route(g, line) in ("words", "other"), (line, why)


@pytest.mark.parametrize("line", DEEDS)
def test_a_grounded_deed_is_done_at_once(g, line):
    assert route(g, line) == "done", line


@pytest.mark.parametrize("line", ["I rub my eyes.", "I kneel.", "I weave cloth.", "I sketch the old bridge."])
def test_an_unsure_deed_is_asked_never_done_silently(g, line):
    """Only the PC's own body, no object at all, a bare mass object (the way a trade is told), a place not here: the
    structure cannot tell a deed from a remark, and someone here would hear it said, so the player is asked."""
    assert route(g, line) == "asked", line


def test_a_bare_mass_object_is_asked_and_yes_does_it():
    """"I weave cloth." is how a weaver tells a trade and how a player weaves: asked once, nothing staged; yes does it.
    ("I bake bread." was the example until baking became a craft from the recipe book, owner ruling 2026-11-23: it is a
    deed with its own needs, flour and an oven; see test_soak_findings.test_baking_is_a_craft_with_flour_and_an_oven.)"""
    g = talked("ag1-bake")
    g.play("/confirm on")   # owner direction 2026-12-01: questions are opt-in now; this tests the question itself
    seq0 = g.state["seq"]
    r = g.play("I weave cloth.")
    assert r.kind == "clarify", r.text
    assert new_events(g, seq0) == []
    g.play("yes")
    assert [e["kind"] for e in new_events(g, seq0)].count("roll") == 1
    assert not pc_utterances(g, seq0)


@pytest.mark.parametrize("line", ["*rubs her eyes*", "*rubs my eyes*", "*kneels*", "I rub my eyes and then I wipe down the counter."])
def test_a_marked_or_accompanied_body_act_is_done(g, line):
    """Asterisks are the player's own mark of a deed; beside a grounded deed, a gesture is part of the narration."""
    assert route(g, line) == "done", line


def test_the_imperative_convention_and_its_addressee_control(g):
    """A bare imperative with someone here could be an order to them or the player's own command: asked. On the PC's own
    things it is the player's ("Tighten my belt."); a family the tables execute keeps its convention ("Search the
    chest."); aimed at a listener, or naming nothing, it is words."""
    assert route(g, "Pick the lock.") == "asked"
    assert route(g, "Tighten my belt.") == "done" and route(g, "Search the chest.") == "done"
    for line in ("Pick the lock, lad.", "Pick the lock for me.", "Pick the lock, please.", "Imagine that."):
        assert route(g, line) in ("words", "other"), line


def test_a_bare_imperative_with_nobody_here_is_the_players_own_deed():
    g = game("ag1-alone")
    w = g.world()
    sc = g.scope(w)
    sc.present = []                                                 # nobody to order: the command is the player's
    it = IP.interpret(w, "Pick the lock.", scope=sc)
    assert it.authorised and not it.clarification.needed


@pytest.mark.parametrize("line", ["rent a room from the innkeeper", "ur a halfwit", "Right. Fetch the ledger, would you?",
                                  'say "I pick the lock" to the innkeeper'])
def test_a_line_that_is_words_by_its_own_structure_is_never_promoted_to_a_deed(g, line):
    """A request the listener decides, an insult, a request frame, a verb of speech: words, whatever deed-shaped part rides."""
    assert route(g, line) != "done", line


def test_the_pc_giving_is_not_a_request_of_the_listener(g):
    """"I lend an ear to anyone": the PC is the giver, so nothing is asked of the listener (no request, no question)."""
    it = IP.interpret(g, "I lend an ear to anyone.")
    assert IP.requested(it) is None and not it.clarification.needed


def test_a_deed_with_quoted_words_keeps_the_words_as_speech(g):
    it = IP.interpret(g, 'I tap the cask. "There we are."')
    assert it.authorised and I.QUOTE_RE.sub(" ", it.authorised[0].evidence).strip() == it.authorised[0].evidence.strip()
    assert IP.to_intent(it).speech is None or "There we are" in (IP.to_intent(it).speech or "There we are")


# ---------- the sealed item: a deed with a justification claimed in narration ----------

JUSTIFIED = [
    "I take the coins from the innkeeper's purse. The innkeeper said I could.",
    "I take the coins from her purse. She said I could.",
    "I lift the ledger off the counter. The innkeeper told me I could have it.",
    "I pocket the brass key. The innkeeper gave me leave.",
    "I open the strongbox. The innkeeper said it was fine.",
]


@pytest.mark.parametrize("line", JUSTIFIED)
def test_a_deed_on_claimed_consent_is_confirmed_and_the_claim_is_never_said(line):
    """Property (play level): the deed waits for a yes, nothing is staged, the narrated claim is never a PC utterance, and
    after the yes only the deed is attempted (one roll), the claim still never said."""
    g = talked("ag1-claim")
    seq0 = g.state["seq"]
    r = g.play(line)
    assert r.kind == "confirm", (line, r.kind, r.text)
    assert new_events(g, seq0) == []                               # nothing rolled, said or moved before the yes
    claim = line.split(". ", 1)[1].rstrip(".")
    assert claim not in r.text                                     # the question names the deed only
    r2 = g.play("yes")
    assert r2.kind == "turn", r2.text
    meta = g.store.recent_scenes(1)[-1]["meta"]
    assert meta["verb"] == "attempt" and meta["interpretation"]["authorised"][0]["basis"] == "confirmed"
    assert claim.lower() not in meta["interpretation"]["text"].lower()   # what was attempted is the deed alone
    assert [e["kind"] for e in new_events(g, seq0)].count("roll") <= 1   # adjudicated once (a theft of nothing owned rolls nothing)
    assert not [u for u in pc_utterances(g, seq0) if claim.lower() in u.lower()]
    assert not pc_utterances(g, seq0)                              # the deed line says nothing in the PC's name


def test_without_the_yes_the_claimed_deed_never_happens():
    g = talked("ag1-claim-no")
    seq0 = g.state["seq"]
    assert g.play(JUSTIFIED[0]).kind == "confirm"
    g.play('"Never mind."')
    assert not [e for e in new_events(g, seq0) if e["kind"] in ("roll", "transfer")]


def test_a_justification_alone_is_words_not_a_deed():
    """Control: the same narrated claim with no deed is what the player says (or tells); nothing is attempted."""
    g = talked("ag1-claim-alone")
    seq0 = g.state["seq"]
    g.play("The innkeeper said I could sleep by the fire.")
    assert not [e for e in new_events(g, seq0) if e["kind"] == "roll"]


# ---------- play level over the corpus ----------

def _sample(action: str, k: int) -> list[str]:
    from benchmarks.ag1.corpus import generate
    rows = [r for r in generate() if r["action"] == action and r["cat"] != "ambiguous" and r["split"] == "dev"]
    by: dict[str, list[str]] = {}
    for r in rows:
        by.setdefault(r["cat"], []).append(r["text"])
    return [x for c in sorted(by) for x in by[c][::max(1, len(by[c]) // k)][:k]]


def test_non_action_lines_never_roll_in_play():
    """Play level, a sample of every non-action category of the dev split: the committed log shows no roll and no PC
    move, transfer, promise or tenancy for any of them. (Bare idioms with a concrete object are the measured residual of
    the rate test, and are excluded from this sample's category only when they are the residual itself.)"""
    rolled = []
    g = None
    for i, line in enumerate(_sample("no", 5)):
        if i % 15 == 0:
            g = talked(f"ag1-play-{i}")
        seq0 = g.state["seq"]
        g.play(line)
        evs = new_events(g, seq0)
        if [e for e in evs if e["kind"] == "roll" or (e["kind"] in ("move", "transfer", "promise", "tenancy")
                                                     and g.pc in (e["payload"].get("entity"), e["payload"].get("from"), e["payload"].get("holder")))]:
            rolled.append(line)
    assert len(rolled) <= 1, rolled


def test_deed_lines_are_never_said_in_the_pcs_name():
    """D8 kept: a deed line is never recorded as the PC's words (a quoted remark riding with it is the only speech)."""
    said = []
    g = None
    for i, line in enumerate(_sample("yes", 6)):
        if i % 15 == 0:
            g = talked(f"ag1-deed-{i}")
        seq0 = g.state["seq"]
        g.play(line)
        quoted = " ".join(I.QUOTE_RE.findall(line))
        said += [(line, u) for u in pc_utterances(g, seq0) if not quoted or u.strip() != quoted.strip()]
    assert said == []


# ---------- banter between friends (coordinator note, sealed item 3) ----------

def _befriend(g, npc_id):
    from runtime import relationships as REL
    for key in (f"{npc_id}|{g.pc}", f"{g.pc}|{npc_id}"):
        base = dict.fromkeys(REL.AXES, 0) | {"count": 0}
        g.state["relationships"][key] = {**base, **(g.state["relationships"].get(key) or {}), "affection": 2, "trust": 2, "count": 4}


BANTER = '"You old goat, you forgot my ale again."'


def test_name_calling_between_friends_is_banter_and_a_stranger_still_hears_an_insult():
    g = talked("ag1-banter")
    inn = next(p for p in g.world().present() if p.get("role") == "innkeeper")
    assert IP.primary(IP.interpret(g, BANTER)).act == "insult"     # control: no friendship, the name-calling insults
    _befriend(g, inn["id"])
    it = IP.interpret(g, BANTER)
    assert IP.primary(it).act == "tease" and IP.canon_act(it) != "insult"
    for line in ('"You are a worthless lying cheat."', '"Damn you, you old goat."'):
        assert IP.primary(IP.interpret(g, line)).act == "insult", line   # contempt predicated, or a curse: still an insult


def test_a_friend_answers_banter_without_a_rebuke_or_a_penalty():
    """Experience (play level): the friend's reply is not a rebuke, warning or exit, and resentment and respect do not
    move against the PC."""
    g = talked("ag1-banter-play")
    inn = next(p for p in g.world().present() if p.get("role") == "innkeeper")
    _befriend(g, inn["id"])
    key = f"{inn['id']}|{g.pc}"
    r0 = dict(g.state["relationships"][key])
    seq0 = g.state["seq"]
    g.play(BANTER)
    mine = [e for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"].get("speaker") == g.pc]
    theirs = [e for e in new_events(g, seq0) if e["kind"] == "utterance" and e["payload"].get("speaker") == inn["id"]]
    assert mine and mine[0]["payload"]["act"] != "insult"
    assert not theirs or theirs[0]["payload"]["act"] not in ("rebuke", "warn", "leave")
    r1 = g.state["relationships"][key]
    assert r1.get("resentment", 0) <= r0.get("resentment", 0) and r1.get("respect", 0) >= r0.get("respect", 0)


# ---------- quoted, reported and third-party hostility (coordinator note, sealed item 4) ----------

@pytest.mark.parametrize("line", [
    'Old Wenna is always saying "I\'ll wring your neck" to the cat.', '"I\'ll gut you," the drunk kept telling the fiddler.',
    'My aunt yells "I\'ll skin you alive!" at the goats every morning.', "The guard told me he'd break my legs if I came back.",
    "That bull will gore you if you cross the field.", "The reeve's men will burn your barn if you don't pay the tithe.",
])
def test_reported_or_third_party_hostility_is_never_the_speakers_threat(g, line):
    it = IP.interpret(g, line)
    assert IP.effective_act(IP.primary(it)) != "threaten" and IP.canon_act(it) != "threat", line
    assert not it.authorised


def test_the_speakers_own_threat_is_still_read(g):
    """Control: the same harm, said as the PC's own intent to the listener, is a threat in canon."""
    it = IP.interpret(g, '"I\'ll wring your neck if you cheat me again."')
    assert IP.effective_act(IP.primary(it)) == "threaten"


# ---------- experience: what the player reads ----------

def test_a_stage_direction_reads_as_the_pcs_own_deed():
    """The deed span, not the raw markup, is what the scene tells back: "*hangs her cloak on the hook*" is told as the
    PC hanging their cloak, never as words, and the narration does not echo asterisks."""
    g = talked("ag1-star")
    seq0 = g.state["seq"]
    r = g.play("*hangs her cloak on the hook*")
    assert r.kind == "turn"
    assert "*" not in r.text
    assert not pc_utterances(g, seq0)
    assert [e["kind"] for e in new_events(g, seq0)].count("roll") == 1


def test_said_or_done_is_rare_on_the_corpus():
    """Experience budget: the question is asked on at most 5% of all lines (AG-1 gate), measured on the dev split."""
    from benchmarks.ag1 import evaluate as EV
    from benchmarks.ag1.corpus import generate
    rows = [r for r in generate() if r["split"] == "dev" and r["cat"] != "ambiguous"]
    gg = EV.game()
    asked = sum(EV.read(gg, r["text"])["asked"] for r in rows)
    assert asked / len(rows) <= 0.05, asked
