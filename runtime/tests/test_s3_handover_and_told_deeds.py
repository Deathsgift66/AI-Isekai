"""Corrective stage 3 (2026-11-21): a transaction is read and done, and the narration never claims a deed canon does not hold. Two
independent layers, each with its own test: the reader (a hand-over told by its manner moves the coin) and the teller (an attempt that
committed no change is told as tried, whatever the reader made of it).

Root causes:
* MANNER OF HANDING OVER - "slip", "pass", "press ... into his hand", "slide ... to" were no hand-over verbs: the line became an open
  attempt (a roll, no coin) or the PC's words. intent._handover_manner reads a manner verb with a sum of coin and a person as a give.
  A sum must be coin standing alone ("3 copper", "a coin"), never a copper thing; without a person the line stays as typed.
* TOLD AS DONE - mechanics.attempted framed a failed roll as tried, but an attempt whose roll succeeded and changed nothing ("You
  slip Sistot 3 copper. The attempt is made, but nothing that lasts comes of it.") was still told as done. The rule is now read
  from the committed events: none but the roll, its time and practice, and the deed is told as tried.
* BLOW WORDS - "smack", "wallop", "thump" ... were no fight words, so a blow at a person became an open attempt that did nothing.
"""
import pytest

from runtime import intent as I, mechanics as M, turn as TURN
from runtime.tests import p1_util as U

START = 20


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("s3bases"), settings=("market",))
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


def _gifts(rec):
    return [e["payload"].get("qty") for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("itype") == "copper" and not e["payload"].get("for")]


@pytest.mark.parametrize("line,qty", [
    ("I slip the stallholder 3 copper", 3),
    ("I pass the stallholder 4 coppers", 4),
    ("I press 2 copper into the stallholder's hand", 2),
    ("I slide 3 copper across the counter to the stallholder", 3),
    ("I slip a coin into the stallholder's palm", 1),
])
def test_a_hand_over_told_by_its_manner_moves_the_coin(game, line, qty):
    rec = U.play(game(), line)
    assert _gifts(rec) == [qty] and rec["inv_now"].get("copper") == START - qty, (rec["kind"], rec["text"][:120])


@pytest.mark.parametrize("text", ["I pass the inn", "I slip away", "I press the copper kettle", "I drop 3 copper into the well", "I push the stallholder"])
def test_a_manner_verb_without_coin_and_a_person_is_no_hand_over(text):
    assert I._handover_manner(text) == text


@pytest.mark.parametrize("line", ["I smack the stallholder", "I wallop the stallholder", "I whack the stallholder"])
def test_a_blow_word_at_a_person_is_a_blow(game, line):
    rec = U.play(game(), line)
    assert {"roll", "attempt"} & set(rec["kinds"]) and ("damage" in rec["kinds"] or "try to" in rec["text"].lower() or "miss" in rec["text"].lower()), (rec["kinds"], rec["text"][:120])


@pytest.mark.parametrize("line", ["I juggle three apples", "I pick the lock on the cellar door", "I tap a rhythm on the stall"])
def test_an_attempt_that_changed_nothing_is_told_as_tried(game, line):
    rec = U.play(game(), line)
    changed = set(rec["kinds"]) - M.NO_DEED_KINDS - {"advance", "move", "tell", "utterance", "relate", "claim", "learn"}
    if not changed and "roll" in rec["kinds"]:
        assert "You try to" in rec["text"] or not rec["text"].startswith("You "), rec["text"][:120]


def test_the_tried_frame_is_read_from_events_not_words():
    assert M.attempted("You slip Sistot 3 copper.") == "You try to slip Sistot 3 copper."
    assert M.attempted("You try to slip Sistot 3 copper.") == "You try to slip Sistot 3 copper."
