"""Causal S2 fix (review of be2904d): old talk stops travelling by when it would arrive, not by when the player stops.
A long turn that runs past the 60-day mark still delivers what arrives before it, as short turns would."""
import copy

from runtime import world as WORLD
from runtime.tests.test_cs1_d2_tellers import plant, rumor_places, townsfolk
from runtime.tests.test_cs1_fix_perf import game


def test_a_turn_past_the_cutoff_still_delivers_what_arrived_before_it(monkeypatch):
    monkeypatch.setitem(WORLD.RU["retell"], "base", 5.0)
    g = game()
    victim, witness = townsfolk(g, g.state)
    st, cid = plant(g, copy.deepcopy(g.state), holders=(witness,), victim=victim)
    t0 = st["clock"]
    days = WORLD.WR["rumor"]["news_talk_days"]
    short = rumor_places(WORLD.spread(st, g.region, t0 + 5 * 1440, g.seed, since=t0), cid)
    long_ = rumor_places(WORLD.spread(st, g.region, t0 + (days + 5) * 1440, g.seed, since=t0), cid)
    assert short and set(long_) == set(short) and all(long_[k]["at"] == short[k]["at"] for k in short)
