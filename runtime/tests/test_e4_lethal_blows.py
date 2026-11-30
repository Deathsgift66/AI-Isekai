"""Lethal blows (owner direction 2026-11-22; DECISIONS.md MORT-03, SAF-10 stage 2). The cross-system audit found that the PC
could not kill anyone: every NPC was held at 1 hp, so the death chain (estate, debts, talk, the watch) ran only on illness
or old age. Now a fight's blow can bring someone down (0 hp: down, not dead), and a blow on someone already down kills them.
The narration says which; the killing is seen and talked of as a killing, and the watch can hear of it."""
import pytest

from runtime import project, referee as RF, turn
from runtime.tests import test_things_m1 as TM


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    game = TM.new_game()
    game.play("go to the market")
    return game


def mark(g):
    return next(p for p in g.world().present() if p.get("role") == "stallholder")


def beat_down(g, npc, most=8):
    for _ in range(most):
        r = g.play("I punch the stallholder")
        if (g.state["entities"][npc].get("hp") or 0) <= 0:
            return r
    raise AssertionError("never went down")


def test_a_fight_brings_someone_down_without_killing_them(g):
    npc = mark(g)["id"]
    r = beat_down(g, npc)
    e = g.state["entities"][npc]
    assert e["hp"] == 0 and e.get("status", "alive") == "alive"
    assert "goes down" in r.text, r.text


def test_a_blow_on_someone_down_kills_them_and_says_so(g):
    npc = mark(g)["id"]
    beat_down(g, npc)
    r = g.play("I punch the stallholder")
    assert g.state["entities"][npc]["status"] == "dead"
    assert "does not move again" in r.text, r.text
    assert project.records(project.replay(g.store.events())) == project.records(g.state)   # all of it from the log


def test_a_killing_is_talked_of_as_a_killing_and_named_to_the_watch(g):
    npc = mark(g)["id"]
    beat_down(g, npc)
    g.play("I punch the stallholder")
    deeds = {(c.get("kind"), c.get("deed")) for c in g.state["claims"].values() if (c.get("ids") or {}).get("target") == npc}
    assert ("incident", "killed") in deeds and ("attribution", "killing") in deeds, deeds


def test_the_dead_are_beyond_harm(g):
    npc = mark(g)["id"]
    beat_down(g, npc)
    g.play("I punch the stallholder")
    seq = g.state["seq"]
    g.play("I punch the stallholder")
    assert not [e for e in g.store.events(seq + 1) if e["kind"] in ("damage", "status_change")]
