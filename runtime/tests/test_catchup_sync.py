"""D2 stage 1 (batch W1-CU): causal sync. Before anything touches the people of a settlement other than the PC's own,
that settlement's off-screen life is caught up to the day of the touch (`Game.sync`, absent_town_catchup_v1 3.5).

Findings closed: XS-08 (a deadline judged against a far town as it was days ago: a dead lender witnessed and resented a
default) and XS-16 (a second action in a town just entered was resolved before its catch-up). The cap on one catch-up
(400 days) stays for now; stage 2 removes it.

Every death here is a real one (a lifecourse death off-screen, made certain by the same rule patch the phase-41 tests
use). Oracles come from the event log and canon, never from the sync code: a person's death time is their
`status_change`, a town's progress is its `advance` events, a wound's course is its `condition` events."""
import copy

import pytest

from runtime import calendar as cal, consistency as CON, lifecourse as LIFE, offscreen as OFF, project, region as R
from runtime.tests.test_location_invariants import track
from runtime.tests.test_w7_xs import (acts_after_death, death_times, game, give_copper, loan, make_dying, promise, raw1, replay_ok, stall, town,
                                      wait_days)


@pytest.fixture
def certain_death(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])


@pytest.fixture
def no_onsets(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, onset_yearly=0.0) for x in LIFE.LC["bands"]])


def far_town(g):
    here = town(g)
    return sorted(R.neighbors(g.region, here), key=lambda x: x[1]["hours"]["foot"])[0][0]


def name(g, k):
    return g.state["entities"][k]["name"]


def advances(evs, town_id):
    return [e for e in evs if e["kind"] == "advance" and e["payload"]["town"] == town_id]


def roads(g):
    return lambda a, b: R.travel_minutes(g.region, a, b, "foot")


# ----------------------------------------------------------------------------- XS-08

def test_xs08_a_lender_who_dies_while_the_pc_is_away_takes_no_part_after_death_and_the_estate_takes_the_debt(certain_death):
    g = game("xs1")
    home = town(g)
    lender = stall(g)["id"]
    oid = loan(g, lender, 10, days=5)
    due = g.state["open_items"][oid]["due_t"]
    make_dying(g, lender)
    g.play(f"go to {name(g, far_town(g))}")
    assert town(g) != home
    wait_days(g, 8)
    g.play(f"go to {name(g, home)}")
    evs = g.store.events()
    dt = death_times(evs)
    assert lender in dt and dt[lender] < due, "the lender dies before the debt falls due"
    assert acts_after_death(evs) == []
    assert [e for e in evs if e["kind"] == "break_promise" and e["payload"]["item_id"] == oid] == [], "no default against the dead"
    assert g.state["open_items"][oid]["status"] == project.ESTATE_STATUS["passed"], "D1: the debt passes to the executor"
    # the estate is settled once the town has lived to the death, and while the PC is away (a touch), not on the return
    judged = next(e for e in evs if e["kind"] == "estate_close" and e["payload"].get("item_id") == oid)
    assert any(a["seq"] < judged["seq"] and a["payload"]["to_day"] >= cal.day(dt[lender]) for a in advances(evs, home))
    assert judged["t_start"] <= due + 1440 and judged["turn"] < g.store.last_turn()
    assert track(evs, roads(g))["far_order"] == [] and replay_ok(g)


def _default_heard(g, evs, oid, lender):
    brk = [e for e in evs if e["kind"] == "break_promise" and e["payload"]["item_id"] == oid]
    assert len(brk) == 1
    talk = {k for k, c in g.state["claims"].items() if c.get("deed") == "default" and c.get("about") == g.pc}
    assert talk
    learns = [e for e in evs if e["kind"] == "learn" and e["payload"]["entity"] == lender and e["payload"]["claim_id"] in talk]
    assert len(learns) == 1, "the lender learns of it once, in their own town"
    return learns


def _default_on_the_road(g, dying=False):
    """The deadline passes late one evening while the PC is on the road; the turn ends after midnight."""
    home = town(g)
    lender = stall(g)["id"]
    dest = far_town(g)
    g.play(f"go to {name(g, dest)}")
    other = next(s for s, _ in sorted(R.neighbors(g.region, dest), key=lambda x: x[1]["hours"]["foot"]) if s != home)
    road = R.travel_minutes(g.region, dest, other, "foot")
    for _ in range(30):                                  # set out so that the road crosses a midnight
        if cal.day(g.state["clock"] + road) > cal.day(g.state["clock"] + road // 2):
            break
        g.play("wait 1 hour")
    give_copper(g, lender, g.pc, 10)                     # a loan (set up as the W7 harness does) due half way along the road
    oid = promise(g, g.pc, lender, f"Repay 10 copper to {name(g, lender)}.", g.state["clock"] + road // 2)
    if dying:
        make_dying(g, lender)                            # their town's next day, past the deadline, is their last
    r = g.play(f"go to {name(g, other)}")
    assert r.kind == "turn"
    return home, lender, oid


def test_a_lender_who_dies_after_the_deadline_hears_nothing_of_it(certain_death):
    """At the deadline the lender lives, so the default is talk with them as its witness; by the end of the turn their
    town has lived on to their death, and the dead learn nothing (the witness list is read at the touch)."""
    g = game("xs1")
    home, lender, oid = _default_on_the_road(g, dying=True)
    evs = g.store.events()
    dt = death_times(evs)
    brk = next(e for e in evs if e["kind"] == "break_promise" and e["payload"]["item_id"] == oid)
    assert lender in dt and brk["t_start"] < dt[lender], "alive at the deadline, dead by the turn's end"
    assert [e for e in evs if e["kind"] == "learn" and e["payload"]["entity"] == lender and e["t_start"] > dt[lender]] == []
    assert acts_after_death(evs) == [] and replay_ok(g)


def test_a_far_lender_hears_of_a_default_on_a_later_day_only_once_their_town_has_lived_to_it(no_onsets):
    """The talk of the default reaches the lender after midnight; their town is caught up to that later day first (the
    touch in world_life)."""
    g = game("xs1")
    home, lender, oid = _default_on_the_road(g)
    evs = g.store.events()
    learns = _default_heard(g, evs, oid, lender)
    brk = next(e for e in evs if e["kind"] == "break_promise" and e["payload"]["item_id"] == oid)
    assert cal.day(learns[0]["t_start"]) > cal.day(brk["t_start"]), "the talk reaches them on a later day than the deadline"
    lag = [a for a in advances(evs, home) if a["seq"] < learns[0]["seq"]]
    assert lag and lag[-1]["payload"]["to_day"] >= cal.day(learns[0]["t_start"])
    assert track(evs, roads(g))["far_order"] == [] and replay_ok(g)


def test_xs08_a_lender_alive_at_the_deadline_witnesses_the_default_learns_it_once_and_resents_it(no_onsets):
    """Negative control and the experience: the sync is no excuse to skip the living. A far lender who outlives the deadline
    hears of the default in their own town, and it sours them on the PC."""
    g = game("xs1")
    home = town(g)
    lender = stall(g)["id"]
    oid = loan(g, lender, 10, days=3)
    g.play(f"go to {name(g, far_town(g))}")
    assert all(r.kind == "turn" for r in wait_days(g, 6))
    evs = g.store.events()
    learns = _default_heard(g, evs, oid, lender)
    lag = [a for a in advances(evs, home) if a["seq"] < learns[0]["seq"]]
    assert lag and lag[-1]["payload"]["to_day"] >= cal.day(learns[0]["t_start"]), "after their town caught up to that day"
    rel = g.state["relationships"].get(f"{lender}|{g.pc}", {})
    assert rel.get("resentment", 0) > 0 or rel.get("trust", 0) < 0
    assert track(evs, roads(g))["far_order"] == [] and replay_ok(g)


# ----------------------------------------------------------------------------- XS-16

def test_xs16_a_second_action_in_a_town_just_entered_never_reaches_someone_its_catch_up_records_dead(certain_death):
    g = game("xs1")
    home = town(g)
    dest = far_town(g)
    g.play(f"go to {name(g, dest)}")
    folk = [k for k in OFF.townsfolk(g.state, g.region, dest) if g.state["entities"][k].get("role") != "child"]
    x = folk[0]
    here = g.state["entities"][x]["loc"]
    if here != dest:                                   # they step out into the town's lanes, where an arrival meets them
        raw1(g, "move", {"entity": x, "from": here, "to": dest, "mode": "walk"}, parts=[(x, "actor")],
             changes=[(x, "loc", "set", here, dest)])
    make_dying(g, x)
    g.play(f"go to {name(g, home)}")
    wait_days(g, 2)
    first = g.state["entities"][x]["name"].split()[0]
    g.play(f"go to {name(g, dest)} and then give 1 copper to {first}")
    evs = g.store.events()
    dt = death_times(evs)
    assert x in dt, "the catch-up of the town records their death"
    gifts = [e for e in evs if e["kind"] == "transfer" and e["payload"].get("to") == x and e["payload"].get("from") == g.pc]
    assert [e["seq"] for e in gifts if e["t_start"] > dt[x]] == []
    assert acts_after_death(evs) == [] and replay_ok(g)


def test_xs16_a_second_action_meets_the_living_as_usual():
    """Negative control: the same two-part action with nobody dying gives the coin."""
    g = game("xs1")
    home = town(g)
    dest = far_town(g)
    g.play(f"go to {name(g, dest)}")
    x = [k for k in OFF.townsfolk(g.state, g.region, dest) if g.state["entities"][k].get("role") != "child"][0]
    here = g.state["entities"][x]["loc"]
    if here != dest:
        raw1(g, "move", {"entity": x, "from": here, "to": dest, "mode": "walk"}, parts=[(x, "actor")],
             changes=[(x, "loc", "set", here, dest)])
    g.play(f"go to {name(g, home)}")
    wait_days(g, 2)
    g.play(f"go to {name(g, dest)} and then give 1 copper to {g.state['entities'][x]['name'].split()[0]}")
    if g.state["entities"][x].get("status", "alive") == "alive" and g.state["entities"][x]["loc"] == dest:
        evs = g.store.events(g.state["seq"] - 400)
        assert [e for e in evs if e["kind"] == "transfer" and e["payload"].get("to") == x and e["turn"] == g.store.last_turn()]


# ----------------------------------------------------------------------------- far-town wounds heal in that town's catch-up

def _wound(g, x, amount=2):
    """A committed injury (a damage event and the condition it leaves), as Game.conditions records one."""
    hp = g.state["entities"][x]["hp"]
    d = raw1(g, "damage", {"entity": x, "amount": amount, "source": "a fall"}, parts=[(x, "target")],
             changes=[(x, "hp", "inc", hp, hp - amount)])
    cond = {"kind": "wound", "site": "left arm", "status": "active", "since": d["t_start"], "heals_t": d["t_start"] + 4 * 1440,
            "amount": amount, "treated": False}
    raw1(g, "condition", {"entity": x, "cid": f"c{d['seq']}", "status": "active", "kind": "wound", "site": "left arm", "why": "damage"},
         parts=[(x, "target")], changes=[(x, f"conditions.c{d['seq']}", "set", None, cond)])
    return cond["heals_t"]


@pytest.mark.parametrize("where", ["home", "away"])
def test_a_far_town_wound_heals_in_that_towns_catch_up_in_date_order(where, no_onsets):
    """`home`: the starting town, which the watch's standing business there keeps current every turn; `away`: a town
    nothing touches while the PC is gone, so the wound waits for that town's own catch-up on the PC's return."""
    g = game("cu7")
    base = town(g)
    if where == "away":
        dest = far_town(g)
        g.play(f"go to {name(g, dest)}")
        home = dest
        x = [k for k in OFF.townsfolk(g.state, g.region, dest) if g.state["entities"][k].get("role") != "child"][0]
        leave = base
    else:
        home, x, leave = base, stall(g)["id"], far_town(g)
    hp0 = g.state["entities"][x]["hp"]
    heals = _wound(g, x)
    g.play(f"go to {name(g, leave)}")
    assert all(r.kind == "turn" for r in wait_days(g, 7)), "no turn fails its invariants while the wound heals far away"
    g.play(f"go to {name(g, home)}")
    evs = g.store.events()
    healed = [e for e in evs if e["kind"] == "condition" and e["payload"]["entity"] == x and e["payload"]["status"] == "healed"]
    assert len(healed) == 1 and healed[0]["t_start"] == heals
    before = [a for a in advances(evs, home) if a["seq"] < healed[0]["seq"]]
    assert before and before[-1]["payload"]["to_day"] >= cal.day(heals), "healed once the town's own days reached it"
    hp = [e for e in evs if e["kind"] == "heal" and e["payload"]["entity"] == x]
    assert len(hp) == 1 and g.state["entities"][x]["hp"] == hp0
    assert track(evs, roads(g))["far_order"] == [] and replay_ok(g)


def test_a_far_town_persons_habit_waits_for_their_towns_catch_up():
    """adapt (phase 18) proposes from canon every turn; for someone in a far town whose catch-up lags it waits (proposed
    again once that town has caught up), and in a town that is current it goes ahead (negative control)."""
    from runtime import adaptation as ADA
    g = game("cu1")
    home = town(g)
    x = stall(g)["id"]
    name_, rule = next(iter(ADA.AD["habits"].items()))
    st = _far_state(g)
    st["entities"][x]["habits"] = {name_: {"since": 0, "cause_seq": 1}}
    st["experience"] = {x: {k: {"n": v, "last_t": 0, "last_seq": 1} for k, v in rule["when"].items()}}
    st["clock"] = (rule["fade_days"] + 3) * 1440
    st["entities"][home]["sim_day"] = 1
    g._triples, g._checked = [], set()
    _, evs = g.adapt(st, [], 99)
    assert [e for e in evs if e["payload"].get("entity") == x] == []
    st["entities"][home]["sim_day"] = rule["fade_days"] + 3
    _, evs = g.adapt(st, [], 99)
    assert [e["payload"]["on"] for e in evs if e["payload"].get("entity") == x] == [False]


def test_a_wound_in_the_pcs_own_town_still_heals_on_its_day():
    """Negative control: in the PC's own town nothing waits for a catch-up."""
    g = game("cu7")
    x = stall(g)["id"]
    heals = _wound(g, x)
    wait_days(g, 5)
    healed = [e for e in g.store.events() if e["kind"] == "condition" and e["payload"]["entity"] == x and e["payload"]["status"] == "healed"]
    assert [e["t_start"] for e in healed] == [heals]


# ----------------------------------------------------------------------------- one sync equals many

@pytest.mark.parametrize("seed", ["cu1", "cu2", "cu3"])
def test_one_sync_equals_several_and_wounds_heal_once(seed, no_onsets):
    g = game(seed)
    home = town(g)
    x = stall(g)["id"]
    _wound(g, x)
    dest = far_town(g)
    g.play(f"go to {name(g, dest)}")
    st0, d0 = g.state, g.state["entities"][home]["sim_day"]
    g._triples, g._news, g._checked = [], [], set()

    def run(st, days):
        evs = []
        for d in days:
            st, evs = g.sync(st, evs, home, d, 999)
        return st, evs
    a, ea = run(st0, [d0 + 30])
    b, eb = run(st0, [d0 + 2, d0 + 3, d0 + 11, d0 + 30])
    folk = OFF.townsfolk(a, g.region, home)
    view = lambda st: {k: {f: st["entities"][k].get(f) for f in ("inventory", "agenda", "illness", "status", "partner", "conditions", "hp")}  # noqa: E731
                       for k in folk}
    assert view(a) == view(b)
    # the same deeds on the same days. With the daily kernel (stage 1) two things depend on the split and are texture
    # only: one trade summary per person per span (`economy`), and talk learned at the end of the span that made it
    # (claim ids and atom codes, which number in order of record, follow). Stage 2's plan kernel makes the event lists
    # identical apart from seq.
    texture = ("advance", "economy", "claim", "learn")
    plain = lambda p: {k: v for k, v in p.items() if k not in ("reason_code", "claim_id")}  # noqa: E731
    strip = lambda evs: sorted(repr((e["kind"], e["t_start"], plain(e["payload"]))) for e in evs if e["kind"] not in texture)  # noqa: E731
    assert strip(ea) == strip(eb)
    talk = lambda st, evs: sorted((st["claims"][e["payload"]["claim_id"]]["statement"], e["payload"]["entity"])  # noqa: E731
                                  for e in evs if e["kind"] == "learn")
    assert talk(a, ea) == talk(b, eb)
    assert a["entities"][home]["sim_day"] == b["entities"][home]["sim_day"] == d0 + 30
    assert sum(1 for e in eb if e["kind"] == "condition" and e["payload"]["entity"] == x) == 1


def test_a_sync_records_each_span_before_its_days_and_never_dates_into_the_future():
    g = game("cu2")
    home = town(g)
    g.play(f"go to {name(g, far_town(g))}")
    d0 = g.state["entities"][home]["sim_day"]
    g._triples, g._news, g._checked = [], [], set()
    t = (d0 + 20) * 1440 + 300
    st, evs = g.sync(g.state, [], home, d0 + 20, 999, until=t)
    assert evs[0]["kind"] == "advance" and evs[0]["payload"] == {"town": home, "from_day": d0, "to_day": d0 + 20}
    assert max(e["t_start"] for e in evs) <= t
    assert st["entities"][home]["sim_day"] == d0 + 20
    assert g.sync(st, [], home, d0 + 20, 999) == (st, []), "a town already there is left alone"


# ----------------------------------------------------------------------------- the check on every commit

def _far_state(g):
    """The state with the PC standing in another town, so the starting town is far."""
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["loc"] = far_town(g)
    return st


def _touch(g, st, who, day, kind="relate"):
    seq = st["seq"] + 1
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 1, "t_start": day * 1440 + 60, "t_end": day * 1440 + 60, "kind": kind,
            "participants": [{"id": who, "role": "actor"}, {"id": g.pc, "role": "target"}], "changes": [],
            "payload": {"a": who, "b": g.pc} if kind == "relate" else {"entity": who, "claim_id": "CLM-000001", "route": "witnessed"}}


def test_check_state_refuses_a_touch_of_a_far_town_its_catch_up_has_not_reached():
    g = game("cu1")
    home = town(g)
    st = _far_state(g)
    x = stall(g)["id"]
    st["entities"][home]["sim_day"] = 3
    bad = CON.check_state(st, [_touch(g, st, x, 5)])
    assert any("late sync" in p and x in p for p in bad)
    assert not [p for p in CON.check_state(st, [_touch(g, st, x, 3)]) if "late sync" in p], "on a day already lived: fine"
    adv = {"id": "EVT-A", "seq": st["seq"] + 1, "kind": "advance", "t_start": 0, "participants": [], "changes": [],
           "payload": {"town": home, "from_day": 3, "to_day": 5}}
    ok = _touch(g, st, x, 5)
    ok["seq"] += 1
    assert not [p for p in CON.check_state(st, [adv, ok]) if "late sync" in p], "after this turn's catch-up reached the day: fine"
    st2 = copy.deepcopy(g.state)                       # the PC's own town is advanced at the end of the turn: exempt
    st2["entities"][home]["sim_day"] = 3
    assert not [p for p in CON.check_state(st2, [_touch(g, st2, x, 5)]) if "late sync" in p]


def test_check_state_refuses_the_dead_learning_or_acting_after_their_death():
    g = game("cu1")
    st = _far_state(g)
    x = stall(g)["id"]
    seq = st["seq"] + 1
    death = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 1, "t_start": 2 * 1440, "t_end": 2 * 1440, "kind": "status_change",
             "participants": [{"id": x, "role": "target"}], "changes": [], "payload": {"entity": x, "from": "alive", "to": "dead"}}
    st["entities"][x]["status"] = "dead"
    st["entities"][town(g)]["sim_day"] = 9
    later = _touch(g, st, x, 4, kind="learn")
    later["seq"] = seq - 5                              # recorded before the (back-dated) death, dated after it
    assert any("after their death" in p for p in CON.check_state(st, [later, death]))
    earlier = _touch(g, st, x, 1, kind="learn")
    earlier["seq"] = seq - 5
    assert not [p for p in CON.check_state(st, [earlier, death]) if "after their death" in p]


# ----------------------------------------------------------------------------- what the PC finds on coming back

def test_word_of_a_friend_who_died_while_the_pc_was_away_reaches_them_on_return(certain_death):
    """The experience the sync must keep: a friend's death caught up while the PC was elsewhere is told on the return
    (before D2 stage 1 the whole absence was caught up on arrival, which is what told it), once and only once."""
    from runtime.tests.test_p41_lifecourse import befriend
    g = game("xs1")
    home = town(g)
    friend = stall(g)["id"]
    befriend(g, friend)
    loan(g, friend, 4, days=3)                         # a deadline that reaches their town while the PC is away
    make_dying(g, friend)
    g.play(f"go to {name(g, far_town(g))}")
    wait_days(g, 6)
    assert g.state["entities"][friend].get("status") == "dead", "their town was caught up while the PC was away"
    r = g.play(f"go to {name(g, home)}")
    assert "has died" in r.text                        # named as the PC knows them (here: by their trade)
    r2 = g.play("wait 1 hour")
    assert "has died" not in r2.text


def test_who_came_and_went_since_the_pc_last_looked_is_read_from_the_log():
    from runtime import autonomy as AUT
    g = game("cu3")
    st = g.state
    market = st["entities"][g.pc]["loc"]
    others = [x["id"] for x in R.settlement_of(g.region, market)["sites"] if x["id"] != market and x["id"] in st["entities"]]
    stay = [p["id"] for p in g.world().present()]
    g.play(f"go to {name(g, others[0])}")
    left_t = g.state["clock"]
    gone = stay[0]
    raw1(g, "move", {"entity": gone, "from": market, "to": others[1], "mode": "walk"}, parts=[(gone, "actor")],
         changes=[(gone, "loc", "set", market, others[1])])
    comer = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("loc") != market
                 and e.get("status", "alive") == "alive" and AUT._settlement(g.region, e.get("loc") or "") == AUT._settlement(g.region, market))
    src = g.state["entities"][comer]["loc"]
    raw1(g, "move", {"entity": comer, "from": src, "to": market, "mode": "walk"}, parts=[(comer, "actor")],
         changes=[(comer, "loc", "set", src, market)])
    seq, t = AUT.last_left(g.memory.db, g.pc, {market})
    seen = AUT.comings_and_goings(g.store.events(seq + 1), g.state, {market}, t)
    # the oracle: the log's moves into and out of the market since the PC walked out, net per person
    left_t = max(e["t_start"] for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] == g.pc
                 and e["payload"]["from"] == market)
    evs = [e for e in g.store.events() if e["kind"] == "move" and e["t_start"] > left_t and e["payload"]["entity"] != g.pc]
    first, last = {}, {}
    for e in evs:
        if market in (e["payload"]["from"], e["payload"]["to"]):
            first.setdefault(e["payload"]["entity"], e["payload"]["from"])
            last[e["payload"]["entity"]] = e["payload"]["to"]
    assert seen["arrived"] == sorted(k for k in last if first[k] != market and last[k] == market)
    assert seen["left"] == sorted(k for k in last if first[k] == market and last[k] != market)
    assert comer in seen["arrived"] and gone in seen["left"] and seen["died"] == []
