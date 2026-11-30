"""Phase 1 A3: tone and idiom are never executed as deeds.

"I jump for joy." was a climb (roll, time, progress, a learned rooftop route); "Scale-belly, go back to your swamp."
committed a roll and a fall; "Shoot." and "I hit the road." asked to fight; "Go away." was a move to nowhere; "I try to
lift the big table over my head." asked to steal. Rule (rules/interpret.json phase1.figure): an idiom at the head, an
imperative said to someone, a deed verb alone as an interjection and an address by epithet are the player's words;
lifting furniture is strength, not theft. Literal deeds with the same verbs do exactly what they did."""
import pytest

from runtime import agency as AGN
from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

FIGURES = [
    "I jump for joy.", "I leap for joy.", "Shoot.", "Oh, shoot!", "I hit the road.", "I shoot the breeze with the innkeeper.",
    "Scale-belly, go back to your swamp.", "Cut-purse, give me back my coin.", "Go away.", "Go jump in a lake.", "Get lost.", "Oh, go away.",
    "I nick a look at the room.", "I steal a glance at the innkeeper.", "I kill time.", "I break the ice.", "I kick myself.", "I punch the air.",
    "I jump to conclusions.", "I fight back tears.", "Bugger off.", "Leave me alone.", "I jump at the chance.", "I hit the roof.",
    "This pack is going to murder my back.", "These boots are killing my feet.", "Blast!",
]
# literal deeds with the same verbs: (line, what must still happen)
LITERAL = [
    ("I shoot the innkeeper.", "confirm"), ("I hit the innkeeper.", "confirm"), ("I strangle the innkeeper.", "confirm"),
    ("I steal the innkeeper's purse.", "confirm"), ("I climb the wall.", "roll"), ("I jump onto the table.", "roll"),
    ("Scale the wall, quickly.", "roll"), ("I go to the market.", "move"), ("I leave.", "move_or_ask"),
    ("I lift the ledger off the counter. The innkeeper told me I could have it.", "confirm"),
    ("I lift the stool and walk out with it.", "confirm"), ("I lift the coin purse from his belt.", "confirm"),
    ("I pocket the spoon.", "confirm"), ("I kick the innkeeper.", "confirm"),
]


@pytest.mark.parametrize("line", FIGURES)
def test_a_figure_of_speech_changes_nothing(line, at):
    r = play(at("inn"), line)
    assert r["kind"] == "turn" and nothing_done(r), (line, r["kind"], r["kinds"], r["rel"], r["text"][:120])
    assert "You will attempt" not in r["text"] and "no such place" not in r["text"]


@pytest.mark.parametrize("line,want", LITERAL)
def test_a_literal_deed_with_the_same_verb_is_unchanged(line, want, at):
    r = play(at("inn"), line)
    if want == "confirm":
        assert r["kind"] == "confirm" and not r["kinds"], (line, r["kind"], r["text"][:100])
    elif want == "roll":
        assert "roll" in r["kinds"], (line, r["kinds"])
    elif want == "move":
        assert r["moved"], line
    else:
        assert r["moved"] or r["kind"] in ("clarify", "confirm") or "move" in r["kinds"] or r["kind"] == "turn", line


@pytest.mark.parametrize("line", FIGURES)
def test_figure_words_names_a_reason(line):
    assert I.figure_words(line), line
    assert I.head_action(line) is None and AGN.risky_family(line) is None, line


@pytest.mark.parametrize("line", ["I shoot the innkeeper.", "I hit the table.", "I jump the fence.", "I climb the wall.", "I go away to the market.",
                                  "I steal a loaf.", "I kill the rat.", "Scale the wall, quickly.", "Search the crate, you fool.", "Quietly, I slide the bolt.",
                                  "I go to the gate.", "I murder the guard.", "I break the stool.", "Half-asleep, I climb the stairs.", "I leave the inn.",
                                  "I hit the road sign with a stone.", 'I say "go away" to the midwife.', "I jump for the rope.", "Shoot the lock."])
def test_near_misses_are_not_figures(line):
    assert I.figure_words(line) is None, line


def test_a_dismissal_is_only_an_imperative_never_the_pcs_own_move(at):
    assert I.figure_words("Go away.") and I.figure_words("I go away.") is None
    r = play(at("inn"), "Get out of here.")
    assert nothing_done(r) and not r["moved"]


def test_lifting_furniture_is_not_theft_but_taking_still_is(at):
    r = play(at("inn"), "I try to lift the big table over my head.")
    assert r["kind"] != "confirm" and "steal" not in r["text"].lower() and not r["inv"], (r["kind"], r["text"])
    assert I.head_action("I lift the stool.") is None
    assert I.head_action("I lift the stool and walk out with it.") == ("steal", False)
    assert I.head_action("I lift the ledger off the counter.") == ("steal", False)
    assert I.head_action("I lift a loaf from the stall into my pack.") == ("steal", False)
    assert I.head_action("I try to lift the big table over my head.") == (None, True)


def test_an_epithet_with_a_comma_is_one_remark_not_two_actions():
    assert I.split_compound("Scale-belly, go back to your swamp.") == ["Scale-belly, go back to your swamp."]
    assert len(I.split_compound("search the crate, smash the crate")) == 2


def test_with_nobody_here_an_idiom_asks_for_no_fight(at):
    g = at("inn")
    for line in ("Shoot.", "This pack is going to murder my back.", "I hit the road."):
        assert AGN.risky_family(line) is None
    assert AGN.risky_family("I murder the guard.") == "fight" and AGN.risky_family("I shoot him.") == "fight"
    g.store.db.close()


def test_breaking_a_leg_off_a_thing_is_a_deed_and_wishing_luck_is_not():
    """"break a leg" is the idiom only when nothing is broken off something: "I break a leg off the tabel" is a deed (the
    wide-input suite pins it), and "Break a leg!" / "I break a leg, mate." stay words."""
    assert I.figure_words("I break a leg off the table.") is None and I.figure_words("I break a leg from the stool.") is None
    assert I.figure_words("I break a leg out of the chair.") is None
    assert I.figure_words("I break a leg.") and I.figure_words("Break a leg!") and I.figure_words("I break a leg out there.")
