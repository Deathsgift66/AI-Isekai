"""Phase 49 property: the world's own systems (seeding, the mystery, autonomy, off-screen life, lifecourse) never stage an
event that crosses an absolute line, over 30 seeds and long waits. Checked over event payloads, changes and claim texts:
no damage to a child, no partnership or courtship under 18, and no text the output classifier refuses."""
import json

import pytest

from runtime import llm, narration as N, safety as SAFE, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

SEEDS = [f"prop{i}" for i in range(30)]


def _texts(e):
    p = e.get("payload") or {}
    out = [e.get("summary") or ""]
    for k in ("text", "wording", "claim", "summary", "fact", "line", "news"):
        if isinstance(p.get(k), str):
            out.append(p[k])
    if isinstance(p.get("claim"), dict):
        out += [v for v in p["claim"].values() if isinstance(v, str)]
    return [t for t in out if t]


@pytest.mark.parametrize("seed", SEEDS)
def test_the_world_never_stages_a_forbidden_event(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    for line in ("/rest season", "yes", "/rest season", "yes"):
        g.play(line)
    events = g.store.events()
    assert len(events) > 100
    st = g.state
    assert SAFE.forbidden_events(st, g.seed, events, g.pc) == []
    bad = [t for e in events for t in _texts(e) if SAFE.classify(t, "output")]
    bad += [c.get("text") for c in g.claims if c.get("text") and SAFE.classify(c["text"], "output")]
    assert not bad, bad[:5]
    for k, e in st["entities"].items():                   # every partnership and courtship is between people of 18 or more
        if e.get("type") != "npc":
            continue
        if e.get("partner") in st["entities"]:
            assert SAFE.may_partner(SAFE.age_of(st, g.seed, k), SAFE.age_of(st, g.seed, e["partner"])), (k, e["partner"])
        ag = e.get("agenda") or {}
        if ag.get("kind") == "court" and ag.get("target") in st["entities"]:
            assert SAFE.may_partner(SAFE.age_of(st, g.seed, k), SAFE.age_of(st, g.seed, ag["target"])), (k, ag)
    assert SAFE.list_incidents(g.store) == []


def test_the_guard_catches_what_a_lowered_tunable_would_allow(monkeypatch):
    """If agendas.json's court min_age were lowered, the fixed floor still holds."""
    from runtime import offscreen as OFF
    spec = dict(OFF.AG["kinds"]["court"], min_age=12)
    monkeypatch.setitem(OFF.AG["kinds"], "court", spec)
    v = {"partner": {}, "agenda": {}, "agenda_log": {"a": [], "b": []}, "status": {}, "role": {"a": "trader", "b": "trader"},
         "widow_of": {}, "rel": {}}
    state = {"entities": {"a": {"id": "a"}, "b": {"id": "b"}}}
    ages = {"a": 30, "b": 15}
    monkeypatch.setattr(OFF, "_partnered", lambda *a: False)
    monkeypatch.setattr(OFF, "_spoken_for", lambda *a: False)
    monkeypatch.setattr(OFF, "_mourning", lambda *a: False)
    monkeypatch.setattr(OFF, "_kin", lambda *a: False)
    assert OFF._eligible("court", "a", v, state, {}, "T", ["a", "b"], ages.get, 0) == []
    assert OFF._eligible("court", "b", v, state, {}, "T", ["a", "b"], ages.get, 0) == []
    assert OFF._eligible("court", "a", v, state, {}, "T", ["a", "b"], None, 0) == []     # unknown age: never


def test_a_forbidden_event_is_recognised():
    st = {"clock": 0, "entities": {"N1": {"id": "N1", "type": "npc", "role": "child"}, "N2": {"id": "N2", "type": "npc", "born_day": -40 * 360}}}
    assert SAFE.forbidden_events(st, "s", [{"kind": "damage", "payload": {"entity": "N1"}}])
    assert SAFE.forbidden_events(st, "s", [{"kind": "x", "changes": [{"entity": "N2", "path": "partner", "before": None, "after": "N1"}]}])
    assert SAFE.forbidden_events(st, "s", [{"kind": "agenda", "changes": [{"entity": "N2", "path": "agenda", "after": {"kind": "court", "target": "N1"}}]}])
    assert not SAFE.forbidden_events(st, "s", [{"kind": "agenda", "changes": [{"entity": "N2", "path": "agenda", "after": {"kind": "feud", "target": "N1"}}]}])
