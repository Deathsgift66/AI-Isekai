"""The request ledger is total over any Python str: the fingerprint, the recorded reading, the receipt and the batch digest all use
ONE canonical byte encoding (`ledger.text_bytes`), so a lone surrogate, a NUL, a very long line or a non-BMP character typed into a
real turn neither crashes intake nor weakens the rule: the same id with the same typed text answers as a duplicate, and the same id
with any different typed text (even one that differs only in a surrogate) is rejected."""
from __future__ import annotations

import pytest

from runtime import ledger, store as ST
from runtime.tests.test_txn_ledger import new_game, table_digest

LONE = "I look \ud83d around"
TEXTS = {
    "lone_surrogate": LONE,
    "lone_low_surrogate": "I look \udc00 around",
    "nul": "I look \x00 around",
    "very_long": "I look around " + "and around " * 20000,
    "non_bmp": "I look \U0001F600 around \U0001F9D9",
    "only_surrogate": "\ud83d",
}


def test_text_bytes_is_total_and_injective_on_spelling():
    for t in ("\ud83d", "\udc00", "a" + chr(0xD83D) + chr(0xDE00) + "b", "\x00", "\U0001F600"):
        assert isinstance(ledger.text_bytes(t), bytes)
    pair = chr(0xD83D) + chr(0xDE00)                                                # two code points that spell one character
    assert len(pair) == 2 and ledger.text_bytes(pair) != ledger.text_bytes("\U0001F600")      # a spelled pair is not the character
    assert ledger.text_bytes("\ud83d") != ledger.text_bytes("\ud83e")
    assert ledger.text_bytes("abc") == b"abc"                                         # unchanged for ordinary text
    assert ST.payload_hash({"typed": "\ud83d"}) != ST.payload_hash({"typed": "\ud83e"})
    assert ledger.digest({"typed": "\ud83d"}) == ledger.digest({"typed": "\ud83d"})


@pytest.mark.parametrize("name", sorted(TEXTS))
def test_any_typed_text_goes_through_the_real_turn_path_and_resends_as_a_duplicate(name):
    g = new_game()
    typed = TEXTS[name]
    r = g.play(typed, "t1")
    assert r.kind in ("turn", "clarify"), (name, r.kind, r.text)
    before = table_digest(g)
    d = g.play(typed, "t1")                                         # a resend of the same typed text
    assert d.replayed and (d.kind, d.text, d.turn) == (r.kind, r.text, r.turn)
    assert d.receipt == r.receipt
    assert table_digest(g) == before                                # writes nothing
    other = g.play(typed + "\ud83e", "t1")                          # the same id, other typed text
    assert (other.kind, other.text) == ("error", "t1 reused with a different payload")
    assert table_digest(g) == before


def test_a_surrogate_differs_from_its_cleaned_text_in_the_fingerprint():
    g = new_game()
    assert g.play(LONE, "s1").kind == "turn"
    e = g.play("I look around", "s1")                              # cleaned alike, typed differently
    assert (e.kind, e.text) == ("error", "s1 reused with a different payload")
    e = g.play("I look \ud83e around", "s1")                       # a different lone surrogate
    assert e.kind == "error" and "different payload" in e.text
    assert g.play(LONE, "s1").replayed


def test_a_command_with_a_surrogate_and_a_receipt_survive_a_resend():
    g = new_game()
    r = g.play("/status \ud83d", "c1")
    assert r.kind != "error" or "different payload" not in r.text
    before = table_digest(g)
    assert g.play("/status \ud83d", "c1").text == r.text
    assert table_digest(g) == before


def test_a_surrogate_turn_commits_a_receipt_and_the_chain_verifies():
    g = new_game()
    r = g.play(LONE, "v1")
    assert r.kind == "turn" and r.receipt and r.receipt["event_ids"]
    assert g.store.receipt("v1")["batch_digest"] == r.receipt["batch_digest"]
    g2 = new_game()                                                # the same text cleaned by hand gives the same world
    r2 = g2.play("I look around", "v1")
    assert r2.receipt["batch_digest"] == r.receipt["batch_digest"]
