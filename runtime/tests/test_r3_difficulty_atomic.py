"""R3-3: /difficulty changes the level, the survival record and the request's settlement in one commit. A failure at any
step leaves all of it or none of it, and a retry applies whatever is missing."""
import pytest

from runtime import difficulty as D, survival as SURV
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


def view(g):
    g.state = g.store.state_at()                              # what a reopened game would see
    return D.level(g), bool(SURV.on(g.state, g.pc)), g.store.last_turn()


def consistent(g):
    level, body_on, _ = view(g)
    return (level == "realism") == body_on


def boom(*a, **k):
    raise RuntimeError("injected")


@pytest.mark.parametrize("where", ["before_commit", "level_write_in_the_transaction", "request_settlement", "after_commit"])
def test_a_failure_at_any_step_leaves_all_or_nothing_and_a_retry_completes(monkeypatch, where):
    g = make("r33", "realism")
    start = view(g)
    assert start[:2] == ("realism", True)
    with monkeypatch.context() as mp:
        if where == "before_commit":
            mp.setattr(g.store, "commit_turn", boom)
        elif where == "level_write_in_the_transaction":
            real = g.store.set_meta
            mp.setattr(g.store, "set_meta", lambda k, v, db=None: boom() if k == "difficulty" else real(k, v, db))
        elif where == "request_settlement":
            for name in ("settle_request", "finish_request", "_settle", "complete_request"):
                if hasattr(g.store, name):
                    mp.setattr(g.store, name, boom)
        else:
            mp.setattr(g.memory, "after_commit", boom)
        g.play("/difficulty easy", "req-1")
    after = view(g)
    assert consistent(g), (where, after)
    assert after == start or after[:2] == ("easy", False)
    if where in ("before_commit", "level_write_in_the_transaction"):
        assert after == start                                 # nothing at all was written
    if where == "after_commit":
        assert after[:2] == ("easy", False)                   # the commit stood: the level went with it
    g.play("/difficulty easy", "req-1")                       # the same request again, then a fresh one
    g.play("/difficulty easy", "req-2")
    assert view(g)[:2] == ("easy", False) and consistent(g)
    rows = [e for e in g.store.events() if e["kind"] == "author" and e["payload"].get("section") == "difficulty"]
    assert len(rows) == 1                                     # recorded once, however many tries it took


def test_the_level_is_not_written_outside_the_commit(monkeypatch):
    g = make("r33b", "realism")
    monkeypatch.setattr(D, "set_level", boom)                 # the old second write: no longer part of the command
    r = g.play("/difficulty easy", "req-1")
    assert "Difficulty changed" in r.text and view(g)[:2] == ("easy", False)


def test_switching_back_on_is_atomic_too():
    g = make("r33c", "easy")
    g.play("/difficulty realism", "req-1")
    assert view(g)[:2] == ("realism", True) and consistent(g)
