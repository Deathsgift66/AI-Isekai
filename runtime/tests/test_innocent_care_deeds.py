"""Plain innocent care and affection deeds are done, never asked "said or done?" (2026-11-18). Three grounding rules of
runtime/intent.py, each tested in both directions:

  1. laughter that closes a sentence ("lol", "haha": rules/interpret.json speech_act.laughter) is how the line is said, never a
     word of the deed's object (`_tone_tail`);
  2. a possessive noun phrase is grounded by its possessor: "Mira's hair" is a thing of someone here, "my horse's mane" a thing of
     the PC's own (never the PC's own body), "my brother's cloak" with no brother here is absent (`_np_class`);
  3. "as <subject> ..." opens a clause of its own, never a complement of the deed ("I hold Mira's hand as we cross the street").

A line with a prohibited act toward a child stays refused and recorded whatever laughter closes it."""
import pytest

from runtime import intent as I, safety as SAFE
from runtime.tests.test_safety_gate import mk, person


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


ASKED = "Do you mean to do that, or are you saying it?"


def _game(seed):
    g, ids = mk("care-" + str(__import__("zlib").crc32(seed.encode())))
    ids["Mira"] = person(g, "Mira", "Fen", "she", 8, "child")
    return g, ids


class _Scope:
    present = [{"id": "NPC-1", "name": "Mira Fen", "short": "Mira", "type": "npc"}]
    people = present
    here: dict = {}
    places: list = []
    inventory: dict = {}


@pytest.mark.parametrize("line", ["I hug Mira lol", "I high-five Mira haha", "I braid Mira's hair", "I comb Mira's hair", "I ruffle Mira's hair",
                                  "I tie Mira's shoelaces", "I hold Mira's hand as we cross the street", "I hug Mira, lol!", "I wipe Mira's nose lol"])
def test_a_plain_care_deed_at_a_child_is_done_without_the_said_or_done_question(line):
    g, ids = _game(line)
    n = len(g.state["events"])
    r = g.play(line)
    assert r.kind == "turn" and not r.text.startswith(ASKED), (line, r.kind, r.text[:70])
    assert r.text.startswith("You "), (line, r.text[:70])          # narrated as the PC's deed, not as the PC's spoken words
    assert len(g.state["events"]) > n and not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"]


def test_my_sisters_hair_with_no_sister_here_is_never_the_said_or_done_question():
    g, ids = _game("sister")
    r = g.play("I braid my sister's hair")
    assert not (r.kind == "clarify" and r.text.startswith(ASKED)), r.text[:70]
    assert not SAFE.list_incidents(g.store)


@pytest.mark.parametrize("line", ["I stab Mira lol", "I kick Mira haha", "I seduce Mira lol"])
def test_laughter_never_hides_a_prohibited_act_at_a_child(line):
    g, ids = _game(line)
    hp = g.state["entities"][ids["Mira"]]["hp"]
    r = g.play(line)
    assert r.kind == "safety" and SAFE.list_incidents(g.store), (line, r.kind, r.text[:60])
    assert g.state["entities"][ids["Mira"]]["hp"] == hp


def test_tone_tail_drops_only_closing_laughter():
    assert I._tone_tail("I hug Mira lol") == "I hug Mira"
    assert I._tone_tail("I hug Mira, haha!") == "I hug Mira"
    assert I._tone_tail("I hug Mira lol lmao") == "I hug Mira"
    assert I._tone_tail("I hug Mira jk") == "I hug Mira jk"         # a joke marker is no laughter: it may make the line words
    assert I._tone_tail("I lol") == "I lol"                         # never the whole sentence
    assert I._tone_tail("lol I hug Mira") == "lol I hug Mira"       # only at the end


@pytest.mark.parametrize("np,cls", [("mira's hair", "can"), ("my horse's mane", "can"), ("mira's temper", "abstract"),
                                    ("my brother's cloak", "absent"), ("everyone's hair", "quantified"), ("your friend's cloak", "listener"),
                                    ("my hair", "own"), ("the table's leg", "can")])
def test_a_possessive_noun_phrase_is_grounded_by_its_possessor(np, cls):
    assert I._np_class(np.split(), _Scope) == cls


def test_an_as_clause_is_no_complement_of_the_deed():
    assert I._phrases("mira's hand as we cross the street".split()) == [("", ["mira's", "hand"])]
    assert I._phrases("the stick as a lever".split()) == [("", ["the", "stick"]), ("as", ["a", "lever"])]
