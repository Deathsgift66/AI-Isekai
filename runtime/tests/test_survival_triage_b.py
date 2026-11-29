"""Phase 47 triage B: a road collapse claims no debt it did not record, the rest stage follows a collapse,
a resumed journey rolls fresh chances, and an explicit watch keeps a wait until morning awake."""
import itertools
import time
from types import SimpleNamespace

from runtime import calendar as cal, security, survival as SURV, turn
from runtime.tests.test_survival_road import FAR_SEED, journey, make, rec, stock_up


def _quiet(monkeypatch):
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    c, real = itertools.count(), time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(c))


def _road_collapse(monkeypatch):
    _quiet(monkeypatch)
    g = make(FAR_SEED, "realism")
    coin = g.state["entities"][g.pc]["inventory"].get("copper", 0)
    someone = next(e for e in g.world().present() if e.get("role") != "innkeeper")
    g.play(f"I give {coin} copper to the {someone['role']}")
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    r = None
    for _ in range(60):
        r = g.play("I wait 6 hours")
        if rec(g).get("collapses"):
            break
    assert rec(g).get("collapses")
    return g, r


def test_a_road_collapse_claims_no_debt_it_did_not_record(monkeypatch):
    g, r = _road_collapse(monkeypatch)
    assert "is owed" not in r.text and "owed" not in r.text
    assert not [o for o in g.state["open_items"].values() if o.get("holder") == g.pc]
    assert not [e for e in g.store.events() if e["kind"] == "promise"]


def test_a_town_collapse_still_records_the_debt_it_names(monkeypatch):
    _quiet(monkeypatch)
    g = make(FAR_SEED, "realism")
    coin = g.state["entities"][g.pc]["inventory"].get("copper", 0)
    someone = next(e for e in g.world().present() if e.get("role") != "innkeeper")
    g.play(f"I give {coin} copper to the {someone['role']}")
    for _ in range(80):
        r = g.play("I wait 6 hours")
        if rec(g).get("collapses"):
            break
    assert rec(g).get("collapses") and not SURV.on_road(g.state, g.pc)
    debts = [e for e in g.store.events() if e["kind"] == "promise"]
    assert ("is owed" in r.text) == bool(debts)
    if debts:
        assert "Repay" in debts[-1]["payload"]["wording"]


def test_the_rest_stage_follows_a_collapse(monkeypatch):
    g, _ = _road_collapse(monkeypatch)
    assert rec(g)["rest_stage"] == SURV.stage_of(rec(g)["rest"], SURV.F["stages"])
    assert rec(g)["rest_stage"] != "exhausted"


def test_a_resumed_journey_does_not_repeat_its_stage_rolls(monkeypatch):
    _quiet(monkeypatch)
    keys = []
    orig = SURV._road_event
    monkeypatch.setattr(SURV, "_road_event", lambda seed, key, t, wx: (keys.append(key), orig(seed, key, t, wx))[1])
    g = make(FAR_SEED, "realism")
    stock_up(g, 4)
    journey(g, "stages")
    for _ in range(4):
        if not SURV.on_road(g.state, g.pc):
            break
        g.play("I continue")
    assert len(keys) >= 3 and len(set(keys)) == len(keys)


def test_a_first_leg_keeps_its_plain_key(monkeypatch):
    _quiet(monkeypatch)
    keys = []
    orig = SURV._road_event
    monkeypatch.setattr(SURV, "_road_event", lambda seed, key, t, wx: (keys.append(key), orig(seed, key, t, wx))[1])
    g = make(FAR_SEED, "realism")
    journey(g, "yes")                                   # straight through: one call, stages 1..n
    assert keys and keys[0].endswith(":1:0") and "@" not in "".join(keys)


def _it(text, until):
    return SimpleNamespace(text=text, until_part=until)


def test_a_wait_until_morning_at_night_sleeps_unless_told_to_watch():
    at21 = 21 * 60
    assert SURV.is_sleep(_it("I wait until morning.", "morning"), at21)
    assert not SURV.is_sleep(_it("I wait until morning, staying awake on watch.", "morning"), at21)
    assert not SURV.is_sleep(_it("I keep watch until dawn.", "dawn"), at21)
    assert SURV.is_sleep(_it("I sleep until morning.", "morning"), at21)
    assert not SURV.is_sleep(_it("I wait until morning.", "morning"), 12 * 60)


def test_a_long_wait_kept_awake_on_watch_is_no_doze():
    """A wait of 12 hours or more dozes ('long', poor rest) unless the player kept it awake: the time event says which."""
    def seg(reason):
        e = {"kind": "time_pass", "payload": {"reason": reason}, "t_start": 0, "t_end": 13 * 60, "participants": [{"id": "PC-1", "role": "actor"}]}
        return SURV.pieces([e], "PC-1")[0]
    assert [s[2] for s in seg("the PC waits")] == ["long"]
    assert seg("the PC waits" + SURV.AWAKE_REASON) == []


def test_the_wait_marks_a_watch_kept_awake(monkeypatch):
    _quiet(monkeypatch)
    g = make(FAR_SEED, "realism")
    for line, awake in (("I wait 12 hours, staying awake on watch.", True), ("I wait 12 hours.", False)):
        n = len(g.store.events())
        g.play(line)
        reasons = [e["payload"].get("reason", "") for e in g.store.events()[n:] if e["kind"] == "time_pass"]
        assert reasons and reasons[0].endswith(SURV.AWAKE_REASON) is awake, reasons


def test_a_second_action_exit_waits_for_the_road(monkeypatch):
    """On an open journey a second action never moves the PC, a placeless exit ('go outside') included: the road is its own turn."""
    _quiet(monkeypatch)
    g = make(FAR_SEED, "realism")
    journey(g, "stages")
    assert SURV.on_road(g.state, g.pc)
    j0, loc0 = rec(g).get("journey"), g.state["entities"][g.pc]["loc"]
    r = g.play("I wait an hour and then go outside.")
    assert "The road goes on its own turn" in r.text, r.text
    assert SURV.on_road(g.state, g.pc) and rec(g).get("journey") == j0 and g.state["entities"][g.pc]["loc"] == loc0
