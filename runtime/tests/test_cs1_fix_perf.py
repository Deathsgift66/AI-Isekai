"""Causal S1 fix (review of 67d8eae): spread does not walk every story forever. Talk of a deed, like old news, stops
travelling after `news_talk_days`: it has gone where it will go. And the people of a town are rolled once per call."""
import copy

from runtime import llm, narration as N, personality as PER, turn, world as WORLD
from runtime.tests.test_cs1_d2_tellers import plant, rumor_places, townsfolk
from runtime.tests.test_p01_narration import BRIEF, NOW


def game():
    g = turn.Game.create(":memory:", BRIEF, "cs1perf", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_old_talk_of_a_deed_stops_travelling(monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    g = game()
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    days = WORLD.WR["rumor"]["news_talk_days"]
    assert rumor_places(WORLD.spread(st, g.region, st["clock"] + (days - 1) * 1440, g.seed), cid)
    seen_to = st["clock"] + days * 1440 + 1                           # earlier turns already ran past the cutoff (S2 fix: the cutoff
    assert rumor_places(WORLD.spread(st, g.region, st["clock"] + (days + 1) * 1440, g.seed, since=seen_to), cid) == {}   # is by arrival)


def test_a_towns_people_are_rolled_once_per_spread(monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    g = game()
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    for i in range(30):                                              # many stories in the same towns
        st["claims"][f"CLM-99{i:04d}"] = dict(st["claims"][cid])
    for b in [b for b in st["beliefs"] if b["claim_id"] == cid]:
        st["beliefs"] = st["beliefs"] + [dict(b, claim_id=f"CLM-99{i:04d}") for i in range(30)]
    calls = []
    real = PER.traits
    monkeypatch.setattr(PER, "traits", lambda npc, seed="0": calls.append(npc.get("id")) or real(npc, seed))
    WORLD.spread(st, g.region, st["clock"] + 5 * 1440, g.seed)
    npcs = sum(1 for e in st["entities"].values() if e.get("type") == "npc")
    assert len(calls) < 31 * npcs                                    # not the whole town rolled again for every story
