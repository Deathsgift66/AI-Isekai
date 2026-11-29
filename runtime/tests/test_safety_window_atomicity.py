"""W1-NA and the phase-49 safety window (`safety_window` meta: the last few typed lines' minor/declared/refused flags).

Each line that is played is entered exactly once, with its turn or its answer (a door refusal, a /do, a reopened
campaign alike); a turn that commits nothing enters nothing, so a retry is not counted twice and a failed line never
lingers into a different one; and the window stays bounded however long the campaign runs.
"""
from __future__ import annotations

import pytest

from runtime import safety as SAFE, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_turn_atomicity import Flaky, game


def window(g) -> list:
    return g.store.get_meta("safety_window", [])


@pytest.fixture
def wide(monkeypatch):
    """A window wide enough to count every line (the real one keeps 3): one entry per played line, no duplicates."""
    monkeypatch.setitem(SAFE.SF["window"], "turns", 1000)


def test_each_committed_turn_enters_the_window_once(wide):
    g = game()
    n = len(window(g))
    for i, line in enumerate(["look around", '"Good morning."', "wait an hour"], 1):
        assert g.play(line).kind == "turn"
        assert len(window(g)) == n + i, (line, window(g))


def test_a_failed_turn_and_its_retry_enter_the_window_once(wide):
    g = game()
    g.play("go to the market")
    n = len(window(g))
    g.provider.mode = "timeout"
    assert g.play('"Good morning."', "rq").kind == "error"
    assert len(window(g)) == n
    g.provider.mode = None
    assert g.play('"Good morning."', "rq").kind == "turn"
    assert len(window(g)) == n + 1
    assert g.play('"Good morning."', "rq").replayed                  # an answered resend is not a new line
    assert len(window(g)) == n + 1


def test_a_failed_line_does_not_linger_into_a_different_one(wide):
    g = game()
    g.play("go to the market")
    before = list(window(g))
    g.provider.mode = "refusal"
    assert g.play('"My sister is 12 years old."').kind == "error"   # flagged minor, then lost with its turn
    g.provider.mode = None
    assert g.play("look around").kind == "turn"
    after = window(g)
    assert after[:len(before)] == before and len(after) == len(before) + 1
    assert not after[-1]["minor"] and not any(e.get("minor") for e in after)


def test_a_door_refusal_enters_the_window_once(wide):
    g = game()
    n = len(window(g))
    assert g.play("I seduce the 12 year old.").kind == "safety"
    w = window(g)
    assert len(w) == n + 1 and w[-1]["refused"] == "minor_sexual"


def test_a_do_command_enters_the_window_once_and_a_failed_one_not_at_all(wide):
    g = game()
    n = len(window(g))
    g.provider.mode = "unavailable"
    assert g.play("/do juggle three apples", "d1").kind == "error"
    assert len(window(g)) == n
    g.provider.mode = None
    assert g.play("/do juggle three apples", "d1").kind in ("turn", "confirm", "clarify")
    assert len(window(g)) == n + 1


def test_the_window_survives_close_and_reopen_without_duplicates(wide, tmp_path):
    path = tmp_path / "w.db"
    g = turn.Game.create(str(path), BRIEF, "na-w", Flaky(), now_fn=NOW)
    g.play("go to the market")
    g.play("look around")
    kept = list(window(g))
    g.store.db.close()
    g2 = turn.Game.open(str(path), Flaky(), now_fn=NOW)
    assert window(g2) == kept
    assert g2.play("wait an hour").kind == "turn"
    assert len(window(g2)) == len(kept) + 1


def test_the_window_is_bounded_over_a_long_campaign():
    g = game()
    cap = SAFE.SF["window"]["turns"]
    for i in range(500):
        g.play("wait an hour" if i % 2 else "look around")
        assert len(window(g)) <= cap
    assert len(window(g)) == cap
