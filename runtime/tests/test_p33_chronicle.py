"""Phase 33 (Chronicle) acceptance tests: the PC's own story, day by day, every line cited and perceived."""
import re

from runtime import chronicle as CHR, codex as CDX
from runtime.tests.test_p31_codex import game, meet_and_hear_of_ash


def test_the_chronicle_tells_the_pcs_story_with_citations():
    g = game()
    meet_and_hear_of_ash(g)
    g.play("buy 1 bread")
    text = g.play("/chronicle").text
    assert text.startswith("Day 1") and "You met" in text and "black cat named Ash" in text and "You pay" in text
    ids = re.findall(r"\[(EVT-\d{6})\]", text)
    known = {e["id"] for e in g.store.events()}
    assert ids and set(ids) <= known                             # every line cites a real event


def test_off_screen_events_appear_only_when_learned(monkeypatch):
    g = game()
    s = meet_and_hear_of_ash(g)
    g.play("go to the inn")
    monkeypatch.setitem(CDX.CX, "creature_daily_mortality", 1.0)
    g.play("wait 2 days")
    monkeypatch.setitem(CDX.CX, "creature_daily_mortality", 0.0)
    assert "died" not in g.play("/chronicle all").text           # the PC was not there
    g.play("go to the market")
    g.play("talk to the stallholder")
    g.play('"Hello again."')
    rows = [r for r in CHR.entries(g) if "died" in r["text"]]
    assert rows and f"from {s['short']}" in rows[0]["text"] and rows[0]["day"] == CDX.day(g.state["clock"])


def test_day_filters_and_free_reading():
    g = game()
    g.play("wait a day")
    g.play("go to the inn")
    turns = g.store.last_turn()
    assert "Day 1" not in g.play("/chronicle day 2").text
    assert g.play("/chronicle day x").text.startswith("Use")
    assert g.store.last_turn() == turns
