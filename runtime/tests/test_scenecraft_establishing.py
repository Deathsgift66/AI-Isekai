"""Phase 50, idea 2 of the film research: the establishing shot on arrival (docs/systems/50_scene_craft.md)."""
import json
import re

import pytest

from runtime import calendar as cal, narration as N, place as PL, scenecraft as SC
from runtime.tests.scenecraft_util import event_digest, new_game, scenes, soak, switches


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setattr(SC, "STRICT", True)


def _beat(g, kind="arrive"):
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    return c, next(b for b in c.beats if b["kind"] == kind)


def _known_light(part, weather):
    cf = SC.CFG["establishing"]
    return cf["light"][cf["classes"][weather]][part]


def test_first_visit_arrival_has_light_detail_and_doing_from_canon():
    g = new_game("est1")
    g.play("go to the market")
    c, b = _beat(g)
    st = g.state
    here = st["entities"][st["entities"][g.pc]["loc"]]
    d = cal.date(st["clock"])
    wx = cal.weather(g.seed, d["day"])["state"]
    line = g.store.recent_scenes(1)[0]["text"]
    sc = g.store.recent_scenes(1)[0]["meta"]["scenecraft"]["estab"]
    assert sc["form"] == "full" and sc["line"] in line
    assert any(l in sc["line"] for l in _known_light(d["part"], wx))               # slot 1: the clock and weather
    assert sc["b"] in PL.fixtures(g.seed, g.region, st, here["id"]) and sc["b"].lower() in sc["line"].lower()   # slot 2: the place's own canon
    people = [x for x in c.refs if x["id"] in c.present]
    assert people and (people[0]["epithet"] in sc["line"].lower() or people[0]["full"] in sc["line"])     # slot 3: someone present
    assert sc["act"] in SC.json.dumps(SC.CFG["establishing"]["activity"])            # ... doing what the timetable table says
    assert "open with this picture" in b["fact"] and sc["line"] in b["fact"]          # the narrator is told to keep it
    assert "lies before you" not in b["plain"]                                          # replaces, never doubles, the old arrival sentence


def test_validators_accept_the_line_and_the_scene_is_not_a_fallback():
    g = new_game("est2")
    for ln in ["go to the market", "go to the inn", "go to the market"]:
        g.play(ln)
        m = g.store.recent_scenes(1)[0]["meta"]
        assert m["path"] == "model"
        assert not [f for f in m["findings"] if f["severity"] in ("block", "repair")], m["findings"]


def test_nobody_present_gets_a_stillness_detail_never_an_invented_person():
    cf = SC.CFG["establishing"]
    rows = []
    for seed in ("alpha", "beta", "gamma"):
        g, _ = soak(seed, 100)
        rows += [m["scenecraft"]["estab"] for _t, _x, m in scenes(g) if m.get("scenecraft", {}).get("estab")]
    empty = [r for r in rows if "act" not in r and r["form"] in ("full", "mid")]
    assert empty, "the soak should reach an empty place"
    for r in empty:
        assert r.get("c") in cf["still"] or "c" not in r      # stillness, or (a lane with people in sight) nothing about people
        assert not any(w in r["line"] for w in sum(cf["activity"]["post"].values(), []))   # no person is described doing anything
    assert any(r.get("c") in cf["still"] for r in empty)


def test_return_within_a_day_keeps_the_short_familiar_line_and_does_not_double_up():
    g = new_game("est4")
    g.play("go to the market")
    g.play("go to the inn")
    g.play("go to the market")
    sc = g.store.recent_scenes(1)[0]
    form = sc["meta"]["scenecraft"]["estab"]["form"] if "estab" in sc["meta"].get("scenecraft", {}) else None
    assert form in ("short", None)
    t = sc["text"]
    assert len(re.findall(r"familiar now|Back at|again\.", t)) <= 1
    assert "lies before you" not in t and "comes into view" not in t        # no fuller form on a same-day return


def test_return_after_a_day_gets_the_mid_form_without_the_detail():
    g = new_game("est5")
    g.play("go to the market")
    g.play("go to the inn")
    g.play("wait until morning")
    g.play("wait until morning")
    g.play("go to the market")
    e = g.store.recent_scenes(1)[0]["meta"]["scenecraft"]["estab"]
    assert e["form"] == "mid" and "b" not in e


def test_wake_form_after_a_long_sleep():
    g = new_game("est6")
    g.play("go to the inn")
    g.play("wait until evening")
    g.play("I sleep")
    m = g.store.recent_scenes(1)[0]
    e = m["meta"].get("scenecraft", {}).get("estab")
    assert e and e["form"] == "wake" and e["line"] in m["text"]


def test_switch_off_restores_the_old_arrival_exactly():
    with switches(establishing=False):
        g = new_game("est7")
        g.play("go to the market")
        t = g.store.recent_scenes(1)[0]
        assert "estab" not in t["meta"].get("scenecraft", {}) and "open with this picture" not in json.dumps(t["meta"])
        from runtime import variety as V
        stems = [x.split("{")[0].strip() or x.split("}")[1].split("{")[0].strip() for x in V.VR["templates"]["arrive_first"]]
        assert any(st and st in t["text"] for st in stems) or "Market:" in t["text"]


def test_no_slot_wording_repeats_inside_the_variety_window_when_the_pool_allows():
    cf = SC.CFG["establishing"]
    n = cf["variety_window"]
    assert min(len(cf[k]) for k in ("full", "mid", "wake", "detail", "doing", "still")) > n      # every template pool outgrows the window
    for seed in ("estv", "estw"):
        g, _ = soak(seed, 100)
        rows = [m["scenecraft"]["estab"] for _t, _x, m in scenes(g) if m.get("scenecraft", {}).get("estab")]
        assert len(rows) >= 8
        for slot in ("a", "b_t", "c"):
            for i, r in enumerate(rows):
                if r.get(slot) is not None:
                    assert r[slot] not in [x.get(slot) for x in rows[max(0, i - n):i]], (seed, slot, i)


def test_canon_is_untouched_event_logs_identical_on_and_off():
    g1, _ = soak("estc", 60, establishing=True)
    g2, _ = soak("estc", 60, establishing=False)
    assert event_digest(g1) == event_digest(g2)
    assert g1.state["clock"] == g2.state["clock"]


def test_scenecraft_files_are_presentation_inputs_not_replay_rules():
    from runtime import project
    assert "rules/scenecraft.json" in N.PRESENTATION_INPUTS and "runtime/scenecraft.py" in N.PRESENTATION_INPUTS
    assert not any("scenecraft" in str(x) for x in project.REPLAY_RULES)


def test_no_arrival_template_trips_the_will_boundary_in_a_soak():
    from runtime import prose as P
    g, _ = soak("estagency", 100)
    for sc in g.store.recent_scenes(200):
        segs = [P.Segment.from_dict(s) for s in sc["segments"]]
        if segs and sc["meta"].get("verb"):
            line = ((sc["meta"].get("scenecraft") or {}).get("estab") or {}).get("line", "\0")
            bad = [f for f in P.check_agency(segs, [], N.intent_words(sc["meta"]["verb"])) if f.severity == "block"
                   and (f.span in line or line in f.span or any(part and part in line for part in f.span.split(". ")))]
            assert not bad, (sc["text"][:200], bad)       # (a block on older context lines, such as a custom note, is not this phase's)
