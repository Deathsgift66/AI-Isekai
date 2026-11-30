"""Corrective stage 2 (2026-11-21): the whole message is resolved to the player's FINAL intent before anything is committed, and a
clear yes to a pending question carries out the pending deed once. Played through the real offline game; judged on coin, place and
events only.

Root causes (each a class, not a sentence):
* PUNCTUATED CORRECTION - the reader knew "no wait" and "scratch that" only inside one piece; typed with their own stops ("I buy ale.
  Wait, no. I hit him instead.") the correction was a sentence of its own that took nothing back, and the first deed was done.
  assertion._sentence_corrections reads three shapes across sentences: interjections with a no in them, a later deed ending in
  "instead", and a revision with no verb of its own.
* REVISION - "make it 2", "I mean three", "No, 2 instead", "No, the widow instead" have no verb, so nothing read them: the first deed
  was done as typed. assertion.revised_deed puts the new amount or the new person, thing or place into the deed it revises.
* WITHDRAWN - a line whose every deed is taken back with nothing in its place was spoken aloud as the PC's words (and claimed); now
  nothing is done and nothing is said.
* CONFIRMATION - only a narrow list of yes-words confirmed ("sure" did, "sure thing", "right", "very well", "aye aye" did not), so a
  plain yes was spoken aloud and the pending deed never happened. The yes-class is wider; anything more than a yes is still no yes.
"""
import pytest

from runtime import agency as AGN, turn as TURN
from runtime.tests import p1_util as U

START = 20


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("s2bases"), settings=("market",))
    finally:
        mp.undo()


@pytest.fixture
def game(bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    n = [0]

    def new():
        n[0] += 1
        return U.fresh(bases["market"], str(tmp_path / f"g{n[0]}.db"))
    return new


def _coin(rec):
    return rec["inv_now"].get("copper", 0)


def _gifts(rec):
    return [(e["payload"].get("to"), e["payload"].get("qty")) for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("itype") == "copper"
            and not e["payload"].get("for")]


MARKERS = [". Wait, no. ", ". Hmm, no. ", ". No, no. ", ". Nope. ", ". Oops, no. "]


@pytest.mark.parametrize("marker", MARKERS)
def test_a_punctuated_correction_takes_the_first_deed_back_and_does_the_last(game, marker):
    g = game()
    rec = U.play(g, f"I give the stallholder 3 copper{marker}I walk to the inn instead.")
    assert not _gifts(rec) and _coin(rec) == START, (rec["kind"], rec["text"][:120])


@pytest.mark.parametrize("line", [
    "I give the stallholder 3 copper. I give the widow 3 copper instead.",
    "I give the stallholder 3 copper, but give the widow 3 copper instead.",
])
def test_a_later_deed_ending_in_instead_replaces_the_one_before(game, line):
    g = game()
    rec = U.play(g, line)
    gifts = _gifts(rec)
    who = {e["id"]: e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc"}
    assert len(gifts) == 1 and who.get(gifts[0][0]) == "widow" and gifts[0][1] == 3, (gifts, rec["text"][:120])


@pytest.mark.parametrize("line,qty", [
    ("I give the stallholder 3 copper. Actually, make it 2.", 2),
    ("I give the stallholder 5 copper. I mean three.", 3),
    ("I give the stallholder 3 copper. No, 2 instead.", 2),
    ("I give the stallholder 4 copper. Hmm, make that 1.", 1),
])
def test_a_revised_amount_gives_the_amount_settled_on_once(game, line, qty):
    g = game()
    rec = U.play(g, line)
    assert [q for _, q in _gifts(rec)] == [qty] and _coin(rec) == START - qty, (_gifts(rec), rec["text"][:120])


def test_a_revised_recipient_gives_to_the_one_settled_on(game):
    g = game()
    rec = U.play(g, "I give the stallholder 3 copper. No, the widow instead.")
    who = {e["id"]: e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc"}
    assert [who.get(t) for t, _ in _gifts(rec)] == ["widow"], (_gifts(rec), rec["text"][:120])


@pytest.mark.parametrize("line", [
    "I give the stallholder 3 copper. Hmm, nope.",
    "I give the stallholder 3 copper. Scratch that.",
    "I give the stallholder 3 copper. Wait, no.",
])
def test_a_line_whose_every_deed_is_taken_back_does_and_says_nothing(game, line):
    g = game()
    rec = U.play(g, line)
    assert U.nothing_done(rec) and not rec["pc_said"] and not rec["kinds"], (rec["kinds"], rec["text"][:120])


def test_a_correction_never_reverses_a_deed_committed_on_an_earlier_turn(game):
    g = game()
    U.play(g, "I give the stallholder 3 copper.")
    rec = U.play(g, "Wait, no. Scratch that.")
    assert _coin(rec) == START - 3 and not _gifts(rec), rec["text"][:120]


def test_words_said_to_someone_are_never_read_as_a_correction(game):
    g = game()
    rec = U.play(g, "I tell the stallholder: no, wait.")
    assert rec["kind"] != "clarify" and rec["pc_said"], (rec["kind"], rec["text"][:120])


YES = ["yes", "sure thing", "right", "very well", "aye", "of course", "yes sir", "sure thing, friend", "right then, do it", "uh huh",
       "you bet", "go for it", "Very well, then.", "correct"]
NOT_YES = ["yes but later", "right, I leave", "no", "maybe", "yes and I also hit him", "do it later", "I do not", "friend"]


@pytest.mark.parametrize("yes", YES)
def test_a_plain_yes_to_the_question_gives_exactly_once(game, yes):
    g = game()
    asked = U.play(g, "I want to give the stallholder 3 copper")
    assert asked["kind"] == "clarify" and not asked["kinds"], asked["text"][:120]
    rec = U.play(g, yes)
    assert [q for _, q in _gifts(rec)] == [3] and _coin(rec) == START - 3, (yes, rec["kind"], rec["text"][:120])
    again = U.play(g, yes)
    assert not _gifts(again) and _coin(again) == START - 3, (yes, again["text"][:120])      # the question is spent: a second yes does nothing


@pytest.mark.parametrize("answer", NOT_YES)
def test_anything_more_than_a_yes_never_carries_the_pending_deed_out(game, answer):
    g = game()
    U.play(g, "I want to give the stallholder 3 copper")
    rec = U.play(g, answer)
    assert not _gifts(rec) and _coin(rec) == START, (answer, rec["text"][:120])


@pytest.mark.parametrize("text", YES)
def test_the_yes_class(text):
    assert AGN.is_confirmation(text)


@pytest.mark.parametrize("text", NOT_YES)
def test_not_the_yes_class(text):
    assert not AGN.is_confirmation(text)
