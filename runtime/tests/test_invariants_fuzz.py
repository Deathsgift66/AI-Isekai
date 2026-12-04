"""Property tests (hypothesis, dev-only; cleared 2026-12-02, MPL-2.0, never shipped): random runs of ordinary play keep the
engine's own promises. Coin moves between people and places but is never made or lost by trade, gifts, set-downs and
pick-ups; replaying the event log rebuilds exactly the state the turns left; and no line ends in an engine error.
"""
import pytest

hyp = pytest.importorskip("hypothesis")
from hypothesis import HealthCheck, given, settings, strategies as st  # noqa: E402

from runtime.tests.test_survival_switch import make  # noqa: E402
from runtime import project  # noqa: E402

LINES = ["go to the market", "buy a rope", "buy bread", "look around", "wait an hour", "rest for a while", "drop my rope", "pick up the rope", "drop 2 bread", "pick up the bread",
         "buy bread", "buy a rope", "I sell my rope to the stallholder", "give the stallholder 2 copper", "eat my bread",
         "what do I have?", "how long until dark?", "go back", "I buy bread for the chapel keeper", "check my purse",
         "drink my ale", "throw away my candle", "pick up the candle", "Smile.", "go to the market", "wait 1.5 hours"]


def coin(state) -> int:
    return sum((e.get("inventory") or {}).get("copper", 0) for e in state["entities"].values())


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow], derandomize=True)
@given(k=st.integers(min_value=0, max_value=40), lines=st.lists(st.sampled_from(LINES), min_size=1, max_size=6))
def test_ordinary_play_keeps_coin_and_replays_exactly(k, lines):
    g = make(f"fuzz-{k}")                                 # a clean seeded world: every change below goes through play()
    before = coin(g.state)
    for line in lines:
        r = g.play(line)
        assert r.kind != "error", (line, r.text)
    assert coin(g.state) == before, lines
    assert project.records(project.replay(g.store.events())) == project.records(g.state), lines
