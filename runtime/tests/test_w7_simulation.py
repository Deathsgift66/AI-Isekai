"""W7-R1 (world simulation) regression tests: the dead and the bedridden stay out of the living world's routines, towns
first met late are peopled at their present ages, a prisoner released far from home walks back, factions of the dead
fall dormant, errands respect the law, a hurt townsperson can be helped, and threads that death leaves with nowhere to
go are closed. Every oracle is read from the event log or canon state; each test also has a control that shows the
behaviour it guards still happens where it should."""
import copy

import pytest

from runtime import (calendar as cal, conditions as CDN, consistency as CON, emergence as EMG, factions as FAC, lifecourse as LIFE,
                     mystery as MYS, offscreen as OFF, place as PL, project, referee as RF, region as R, relationships as REL,
                     scale as SCALE, watch as W)
from runtime.tests.test_p40_offscreen import game, run, town
from runtime.tests.test_p41_lifecourse import befriend, commit
from runtime.world import _settlement


def npcs(st):
    return {k: e for k, e in st["entities"].items() if e.get("type") == "npc"}


def plant(g, kind, payload, parts=(), changes=(), minutes=0, loc=None):
    """Commit one event of an existing kind through the real projector, as a turn of its own."""
    out = {}

    def build(st, t, n):
        st, e = g._raw(st, kind, payload, t, t + minutes, n, parts=list(parts), changes=list(changes), loc=loc, summary="planted")
        out["e"] = e
        return st, [e]
    commit(g, build)
    return out["e"]


def kill(g, k):
    """The status change lifecourse emits for a death, committed on its own (as the phase-41 and W7 repros do)."""
    return plant(g, "status_change", {"entity": k, "from": "alive", "to": "dead"}, parts=[(k, "target")],
                 changes=[(k, "status", "set", g.state["entities"][k].get("status", "alive"), "dead")])


def replay_ok(g):
    return project.records(project.replay(g.store.events())) == project.records(g.state)


def no_life_events(monkeypatch, **extra):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, onset_yearly=0.0, **extra) for b in LIFE.LC["bands"]])


# ---------- SIM-10, CBT-01, XS-09: the dead do not heal ----------

def _wounded(g, monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])           # the blow lands (as test_p41 fixes the dice)
    npc = next(p for p in g.world().present())
    g.play(f"I punch {npc['name']}")
    conds = g.state["entities"][npc["id"]].get("conditions") or {}
    assert conds, "the blow left no wound"
    return npc["id"], max(c["heals_t"] for c in conds.values())


@pytest.mark.parametrize("dies", [True, False])
def test_a_wound_on_the_dead_never_heals(monkeypatch, dies):
    g = game("w7heal")
    k, due = _wounded(g, monkeypatch)
    if dies:
        kill(g, k)
    seq0, hp0 = g.state["seq"], g.state["entities"][k]["hp"]
    while g.state["clock"] <= due:
        g.play("wait 3 days")
    after = [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] in ("heal", "condition")
             and k in {p["id"] for p in e["participants"]}]
    if dies:                                     # nothing happens to a body: no condition change, no hit points back
        assert after == [] and g.state["entities"][k]["hp"] == hp0
    else:                                        # control: the living heal on time, with their hit points back
        assert any(e["kind"] == "heal" for e in after) and g.state["entities"][k]["hp"] > hp0
    assert replay_ok(g)


def test_due_lists_only_the_living():
    g = game("w7due")
    k = next(iter(OFF.townsfolk(g.state, g.region, town(g))))
    st = copy.deepcopy(g.state)
    st["entities"][k]["conditions"] = {"c1": {"kind": "wound", "site": "left arm", "status": "active", "since": 0, "heals_t": 1,
                                              "amount": 2, "treated": False}}
    assert [x[0] for x in CDN.due(st, st["clock"])] == [k]
    for status in ("dead", "departed"):
        st["entities"][k]["status"] = status
        assert CDN.due(st, st["clock"]) == []


# ---------- SIM-12: a dead friend vouches for no one ----------

@pytest.mark.parametrize("dies", [True, False])
def test_a_dead_friend_vouches_for_no_one(dies):
    g = game("w7vouch")
    st = g.state
    site = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and e.get("access") in ("invited", "members"))
    host = next((k for k, e in npcs(st).items() if e.get("loc") == site), None)
    if host is None:
        pytest.skip("no one stands at a gated site in this world")
    open_at = next(t for t in range(st["clock"], st["clock"] + 1440, 30) if CON.open_now(st["entities"][site], t))
    assert not CON.entry(st, g.pc, st["entities"][site] | {"id": site}, open_at)[0]
    befriend(g, host)
    assert REL.stage(g.state, host, g.pc) in ("friend", "close friend")
    if dies:
        kill(g, host)
    ok, why = CON.entry(g.state, g.pc, g.state["entities"][site] | {"id": site}, open_at)
    assert ok is (not dies)                      # control: the living friend still lets the PC in
    if dies:
        assert "vouched" in why


# ---------- SIM-01, XS-05: the bedridden keep to their bed ----------

def _ill(g, k, stage):
    e = g.state["entities"][k]
    home = e["home_loc"]
    ill = {"name": "a fever of the lungs", "remedy": "herb", "onset": cal.day(g.state["clock"]) - 8, "stage": stage, "treated_until": None,
           "routine_before": e.get("routine")}
    ch = [(k, "illness", "set", e.get("illness"), ill)]
    if stage in ("bedridden", "dying"):         # what lifecourse does at the bedridden step: the sickbed becomes the routine
        ch.append((k, "routine", "set", e.get("routine"), {"day": home, "night": home}))
    plant(g, "life", {"entity": k, "step": stage}, parts=[(k, "actor")], changes=ch)
    return home


@pytest.mark.parametrize("stage", ["bedridden", "dying"])
def test_the_bedridden_keep_to_their_bed(monkeypatch, stage):
    no_life_events(monkeypatch, recover_daily=0.0, death_daily=0.0)
    g = game("sim")
    st = g.state
    k = next(k for k, e in npcs(st).items() if e.get("role") == "water carrier")   # evening at the inn, open post: leaves the most
    home = _ill(g, k, stage)
    d = cal.day(g.state["clock"]) + 1
    week = [PL.scheduled(g.state["entities"][k], (d + i) * 1440 + m, g.region, g.state) for i in range(7) for m in range(0, 1440, 30)]
    assert set(week) == {home}
    for cmd in ("wait until evening", "wait 2 hours", "wait until night", "wait until morning"):
        g.play(cmd)
        assert g.state["entities"][k]["loc"] == home
    moves = [e for e in g.store.events() if e["kind"] == "move" and e["payload"]["entity"] == k and e["payload"]["to"] != home]
    assert moves == []
    assert replay_ok(g)


def test_the_merely_ailing_still_keep_their_timetable():
    """Control: only the bedridden and the dying are kept in; an ailing person's day is the healthy timetable."""
    g = game("sim")
    k = next(k for k, e in npcs(g.state).items() if e.get("role") == "water carrier")
    healthy = copy.deepcopy(g.state["entities"][k])
    _ill(g, k, "ailing")
    d = cal.day(g.state["clock"]) + 1
    ts = [(d + i) * 1440 + m for i in range(7) for m in range(0, 1440, 30)]
    sick = [PL.scheduled(g.state["entities"][k], t, g.region, g.state) for t in ts]
    assert sick == [PL.scheduled(healthy, t, g.region, g.state) for t in ts]
    assert len(set(sick)) > 1


# ---------- SIM-02, XS-21: a stall shuts while its keeper is abed ----------

def _trade_moves(props, k):
    """Trade shows as coin moving (sales earn it, restocking spends it) and stock growing (restocking). A faction's
    squeeze may halve a stall's stock, which is not the keeper trading, so a fall in stock alone does not count."""
    goods = set(OFF._sells("stallholder"))
    return [c for p in props if p.get("kind") == "economy" and p["payload"]["entity"] == k for c in p["changes"]
            if c["path"] == "inventory.copper" or (c["path"].split(".", 1)[1] in goods and (c["after"] or 0) > (c["before"] or 0))]


@pytest.mark.parametrize("stage", ["bedridden", "dying", "ailing", None])
def test_a_bedridden_trader_keeps_no_stall(monkeypatch, stage):
    no_life_events(monkeypatch, recover_daily=0.0, death_daily=0.0)
    g = game("w7stall")
    st = copy.deepcopy(g.state)
    k = next(k for k, e in npcs(st).items() if e.get("role") == "stallholder")
    d0 = cal.day(st["clock"])
    if stage:
        st["entities"][k]["illness"] = {"name": "a failing heart", "remedy": None, "onset": d0 - 2, "stage": stage, "treated_until": None,
                                        "dying_since": d0 - 1}
    props, _ = OFF.advance(st, g.region, town(g), d0, d0 + 10, g.seed, mode="standard", pc=g.pc)
    assert not [p for p in props if p.get("kind") == "life" and p["payload"]["entity"] == k and p["payload"]["step"] == "recovered"]
    moved = _trade_moves(props, k)
    if stage in ("bedridden", "dying"):
        assert moved == []                       # no restock and no sales over ten days in bed
    else:
        assert moved                             # controls: the healthy and the merely ailing keep trading


# ---------- SIM-11: a town met late is peopled at its present ages ----------

def test_a_town_first_met_late_is_peopled_at_present_ages():
    g = game("w7ages")
    home = town(g)
    far = next(s for s in g.region["settlements"] if s["id"] != home and s.get("sites"))
    st0 = g.state
    late = copy.deepcopy(st0)
    years = 20
    late["clock"] = st0["clock"] + years * cal.DAYS_PER_YEAR * cal.MIN_PER_DAY
    early_people, late_people = SCALE.populate(st0, far, g.seed), SCALE.populate(late, far, g.seed)
    assert [p["name"] for p in early_people] == [p["name"] for p in late_people]       # the same people (seeded by place, not day)
    d0, d1 = cal.day(st0["clock"]), cal.day(late["clock"])
    a0 = [LIFE.age(p, g.seed, d0) for p in early_people]
    a1 = [LIFE.age(p, g.seed, d1) for p in late_people]
    assert a0 == a1                                                                         # met in year 20, they are the ages they would be on day 0
    for p, a in zip(late_people, a1):
        lo, hi = LIFE.LC["role_age"].get(p["role"], LIFE.LC["role_age"]["default"])
        assert lo <= a <= hi, (p["role"], a)
        assert LIFE.age(p, g.seed, d1 + 5 * cal.DAYS_PER_YEAR) == a + 5                   # and they age from then on


def test_a_town_first_met_late_in_play():
    g = game("w7ages2")
    home = town(g)
    far = min((s for s in g.region["settlements"] if s["id"] != home and s.get("sites")),
              key=lambda s: R.travel_minutes(g.region, home, s["id"]) or 10 ** 9)
    years = 20
    plant(g, "time_pass", {"reason": "the years go by"}, minutes=years * cal.DAYS_PER_YEAR * cal.MIN_PER_DAY)
    g.play(f"go to {far['name']}")
    d = cal.day(g.state["clock"])
    folk = [e for e in npcs(g.state).values() if _settlement(g.region, e.get("home_loc") or "") == far["id"]]
    assert folk
    for e in folk:
        lo, hi = LIFE.LC["role_age"].get(e["role"], LIFE.LC["role_age"]["default"])
        assert lo <= LIFE.age(e, g.seed, d) <= hi, (e["role"], LIFE.age(e, g.seed, d))
    assert replay_ok(g)


# ---------- SIM-03, XS-15b: a prisoner released far from home walks back ----------

def _first_light(t):
    """Independent of the code under test: the next minute at or after t outside the night parts (calendar.json)."""
    parts = cal.CAL["day_parts"]
    while True:
        mod = t % cal.MIN_PER_DAY
        part = [name for start, name in parts if mod >= start][-1]
        if part not in ("night", "deep night"):
            return t
        t += 1


def _jail_away(g, s, house, days, at_minute=None):
    """A case, a carried move to another town's watch house and a jail term: the events the watch's arrest commits.
    With `at_minute`, the term ends at that minute of the day `days` from now."""
    st = g.state
    n = 1 + max([int(k.split("-")[1]) for k in st["entities"] if k.startswith("THR-")] or [0])
    tid = f"THR-{n:06d}"
    plant(g, "create_entity", {"entity": {"id": tid, "type": "thread", "kind": "case", "name": "a case for the watch", "scope": "local",
                                          "stage": "warrant", "participants": [], "visibility": "private", "suspect": s, "deed": "theft",
                                          "severity": 1, "town": town(g), "heat": 1, "clock": 0}})
    plant(g, "move", {"entity": s, "from": g.state["entities"][s]["loc"], "to": house, "mode": "carried"}, parts=[(s, "actor")],
          changes=[(s, "loc", "set", g.state["entities"][s]["loc"], house)], loc=house)
    until = g.state["clock"] + days * cal.MIN_PER_DAY
    if at_minute is not None:
        until = (cal.day(g.state["clock"]) + days) * cal.MIN_PER_DAY + at_minute
    e = W.sentence_ev(g.state, tid, "jailed", s, town(g), g.state["clock"], until)
    plant(g, e["kind"], e["payload"], parts=[(s, "target")], changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in e["changes"]])
    return until


@pytest.mark.parametrize("released", ["by day", "at night"])
def test_a_prisoner_released_far_from_home_walks_home(released):
    from runtime.mechanics import WITHIN_SETTLEMENT_MIN
    g = game("w7home")
    home = town(g)
    far = min((s for s in g.region["settlements"] if s["id"] != home and s.get("sites")),
              key=lambda s: R.travel_minutes(g.region, home, s["id"]) or 10 ** 9)
    g.play(f"go to {far['name']}")                                       # its people come into canon
    s = next(k for k, e in npcs(g.state).items() if _settlement(g.region, e.get("home_loc") or "") == far["id"] and not W.is_watch(e))
    g.play(f"go to {g.state['entities'][home]['name']}")
    house = W.watch_house(g.state, g.region, home)
    assert house != g.state["entities"][g.pc]["loc"]
    until = _jail_away(g, s, house, 2, None if released == "by day" else 22 * 60)
    assert (_first_light(until) == until) is (released == "by day")
    road = R.travel_minutes(g.region, home, far["id"], "foot")
    seq0 = g.state["seq"]
    while g.state["clock"] < until + road + 2 * cal.MIN_PER_DAY:        # short waits: the arrival must not slip with them
        g.play("wait 5 hours")
        x = g.state["entities"][s]
        walked = [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "move" and e["payload"]["entity"] == s]
        if not walked:
            assert x["loc"] == house                                     # in the cells, then on the road: no one is home early
    (mv,) = walked
    dest = mv["payload"]["to"]
    assert _settlement(g.region, dest) == far["id"] and mv["payload"]["mode"] == "walk"
    expected = _first_light(until) + road + (WITHIN_SETTLEMENT_MIN if dest != far["id"] else 0)
    assert mv["t_end"] == expected                                       # set out at first light, the road's own hours
    assert mv["t_end"] - until >= road
    assert replay_ok(g)


def test_a_prisoner_released_at_home_takes_no_road():
    """Control: someone jailed in their own town goes back to their ordinary day, with no journey."""
    g = game("w7home2")
    here = town(g)
    s = next(k for k, e in npcs(g.state).items() if _settlement(g.region, e.get("home_loc") or "") == here and not W.is_watch(e)
             and e["loc"] != g.state["entities"][g.pc]["loc"])
    house = W.watch_house(g.state, g.region, here)
    until = _jail_away(g, s, house, 1)
    seq0 = g.state["seq"]
    for _ in range(3):
        g.play("wait 1 day")
    walks = [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] == "move" and e["payload"]["entity"] == s]
    assert walks and all(_settlement(g.region, e["payload"]["to"]) == here for e in walks)
    assert all(e["t_end"] >= until for e in walks)                      # nobody leaves the cells before release


# ---------- QST-18: faction plans see who joined during the span ----------

def test_a_newcomer_of_the_faction_is_no_rival_seller():
    g = game("w7fac")
    here = town(g)
    fid = next(iter(FAC.homed(g.state, g.region, here)), None)
    if fid is None:
        pytest.skip("no faction homed here")
    st = copy.deepcopy(g.state)
    for k in OFF.townsfolk(st, g.region, here):                          # every trader of the town belongs to the faction
        if OFF._sells(st["entities"][k].get("role")):
            st["entities"][k]["faction"] = fid
    cx = OFF.Cx(st, g.region, here, g.seed, "standard", g.pc, "harrow")
    f = cx.fv[fid] | {"treasury": 100}
    assert not FAC._feasible(cx, fid, f, "corner_market")               # nobody outside the faction to lean on
    newcomer = SCALE.newcomer(st, R.settlement_of(g.region, here), g.seed, "NPC-900001", cal.day(st["clock"]), "stallholder", None,
                              "harrow", [], [])
    cx.add_person(newcomer | {"faction": fid})
    assert not FAC._feasible(cx, fid, f, "corner_market")               # a member who arrived this span is still a member
    cx.add_person(newcomer | {"id": "NPC-900002", "faction": None})
    assert FAC._feasible(cx, fid, f, "corner_market")                   # control: an outsider who arrived is a rival


# ---------- XS-10, QST-08: a faction of the dead goes dormant ----------

@pytest.mark.parametrize("dead", [True, False])
def test_a_faction_with_no_living_members_does_nothing(monkeypatch, dead):
    no_life_events(monkeypatch)
    g = game("xs1")
    here = town(g)
    facs = FAC.homed(g.state, g.region, here)
    if dead:
        for fid in facs:
            for m in FAC.members(g.state, fid):
                kill(g, m)
        assert all(not FAC.members(g.state, f) for f in facs)
    d0 = cal.day(g.state["clock"])
    props, news = OFF.advance(g.state, g.region, here, d0, d0 + 120, g.seed, pc=g.pc)
    acts = [p for p in props if p.get("kind") == "faction" and p["payload"]["faction"] in facs]
    if dead:
        # a newcomer of the faction (lifecourse refill, G7) wakes it: from their arrival on it may act again, never before
        woke = {f: min([p["at"] for p in props if p.get("kind") == "create_entity" and p["payload"]["entity"].get("faction") == f],
                       default=10 ** 12) for f in facs}
        assert not [p for p in acts if p["at"] < woke[p["payload"]["faction"]]]
        assert not [n for n in news if n["about"] in facs and n["t"] < woke[n["about"]]]
        assert any(w > (d0 + 30) * cal.MIN_PER_DAY for w in woke.values())     # some faction stays dormant a month or more
    else:
        assert acts                                                      # control: the living plot as before


def test_a_dormant_faction_holds_no_seat():
    g = game("w7seat")
    here = town(g)
    facs = sorted(k for k, e in g.state["entities"].items() if e.get("type") == "faction")
    if len(facs) < 2:
        pytest.skip("needs two factions")
    holder, challenger = facs[0], facs[1]
    for alive in (True, False):
        st = copy.deepcopy(g.state)
        for k, e in npcs(st).items():
            if e.get("faction") == holder and not alive:
                e["status"] = "dead"
        if alive and not FAC.members(st, holder):
            st["entities"][next(iter(OFF.townsfolk(st, g.region, here)))]["faction"] = holder
        st["entities"][here]["offices"] = {"council seat": holder}
        st["entities"][holder]["influence"] = {here: 90}
        st["entities"][challenger]["influence"] = {here: 40}
        if not FAC.members(st, challenger):
            st["entities"][next(k for k in OFF.townsfolk(st, g.region, here) if st["entities"][k].get("faction") != holder)]["faction"] = challenger
        st["entities"][challenger]["home_loc"] = st["entities"][holder].get("home_loc") or here
        cx = OFF.Cx(st, g.region, here, g.seed, "standard", g.pc, "harrow")
        f = cx.fv[challenger] if challenger in cx.fv else FAC.defaults(st["entities"][challenger] | {"_town": here}, g.seed)
        f["influence"] = {here: 40}
        FAC._effect(cx, challenger, f, {"effect": "vote", "office": "council seat"}, st["clock"])
        won = [p for p in cx.props if p["kind"] == "faction" and p["payload"]["step"] == "office"]
        assert bool(won) is (not alive)          # the dead hold no seat; control: a living holder keeps it on more influence


# ---------- XS-12: no errand for goods no one may lawfully sell ----------

def _hurt(g, k, by=3):
    """A blow, as play records it: the damage event and the wound conditions.from_damage makes of it (the turn's
    conditions step). Seeded townsfolk have no hp_max, so this is the production world (CBT-02)."""
    def build(st, t, n):
        hp = st["entities"][k]["hp"]
        st, dmg = g._raw(st, "damage", {"entity": k, "amount": by, "source": "a fall"}, t, t, n, parts=[(k, "target")],
                         changes=[(k, "hp", "inc", hp, hp - by)])
        made = CDN.from_damage(st, dmg, g.seed)
        c = made["condition"]
        st, cond = g._raw(st, "condition", {"entity": k, "cid": made["cid"], "status": c["status"], "kind": c["kind"], "site": c["site"],
                                            "why": "damage"}, t, t, n, parts=[(k, "target")],
                          changes=[(k, f"conditions.{made['cid']}", "set", None, c)])
        return st, [dmg, cond]
    commit(g, build)


def test_a_seeded_townsperson_who_is_hurt_needs_a_remedy():
    """CBT-02: the remedy errand arises in the world the seed builds, with no hp_max set by hand."""
    g = game("p24")
    inn = next(k for k, e in npcs(g.state).items() if e.get("role") == "innkeeper")
    stall = next(k for k, e in npcs(g.state).items() if e.get("role") == "stallholder")
    assert g.state["entities"][inn].get("hp_max") is None and EMG.need_of(g.state, inn) is None
    _hurt(g, inn)
    assert g.state["entities"][inn].get("hp_max") is None
    n = EMG.need_of(g.state, inn)
    assert n and n["kind"] == "remedy" and n["sources"] == [stall]
    st = copy.deepcopy(g.state)                                          # control: once the wound has healed, nothing is needed
    for c in st["entities"][inn]["conditions"].values():
        c["status"] = "healed"
    st["entities"][inn]["hp"] += 3
    assert EMG.need_of(st, inn) is None


def test_a_seeded_townsperson_hurt_in_play_needs_a_remedy(monkeypatch):
    """CBT-02 through the turn engine: a real blow at the inn, the turn's own conditions step."""
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = game("p24")
    inn = next(k for k, e in npcs(g.state).items() if e.get("role") == "innkeeper")
    g.play("go to the inn")
    g.play("I punch the innkeeper")
    e = g.state["entities"][inn]
    assert e.get("hp_max") is None and CDN.active(e)
    assert (EMG.need_of(g.state, inn) or {}).get("kind") == "remedy"


def _ban(g, town_id, goods):
    """A banned-goods law, passed by a law step (in force from that event, as the projector requires)."""
    fid = next(k for k, e in g.state["entities"].items() if e.get("type") == "faction")
    laws = g.state["entities"][town_id].get("laws")
    law = {"id": "banned_goods", "text": f"no {goods[0]} sold", "goods": goods, "by": fid, "from_t": g.state["clock"]}
    plant(g, "faction", {"faction": fid, "step": "law"}, changes=[(town_id, "laws", "set", laws, (laws or []) + [law])])


def test_no_errand_for_goods_the_law_forbids_to_sell():
    from runtime import psychology as PSY
    g = game("p24")
    inn = next(k for k, e in npcs(g.state).items() if e.get("role") == "innkeeper")
    _hurt(g, inn)
    n = EMG.need_of(g.state, inn)
    assert n and n["itype"] == "herb"
    _ban(g, town(g), ["rope"])                                           # control: a law on other goods changes nothing
    assert EMG.need_of(g.state, inn) == n
    before = g.state["clock"]
    plant(g, "time_pass", {"reason": "an hour"}, minutes=60)
    _ban(g, town(g), ["herb"])
    assert EMG.need_of(g.state, inn) is None                             # nobody may sell it here now
    assert EMG.need_of(g.state, inn, before) == n                        # control: before the law passed, the errand stood
    w = g.world()                                                         # the oracle: the would-be source refuses the sale by law
    d = PSY.decide(w, n["sources"][0], "sell", "herb", 1)
    assert d.choice != "accept" and "law" in " ".join(d.reasons + [d.say])


# ---------- QST-14: a clue is told on when its holder dies ----------

def _wed(g, a, b):
    for x, y in ((a, b), (b, a)):
        plant(g, "life", {"entity": x, "step": "wed"}, parts=[(x, "actor")], changes=[(x, "partner", "set", g.state["entities"][x].get("partner"), y)])


def _dying(g, k):
    d = cal.day(g.state["clock"])
    plant(g, "life", {"entity": k, "step": "dying"}, parts=[(k, "actor")],
          changes=[(k, "illness", "set", g.state["entities"][k].get("illness"),
                    {"name": "a failing heart", "remedy": None, "onset": d - 60, "stage": "dying", "dying_since": d - 1, "treated_until": None})])


def _holders(st, cid):
    return [b["holder_id"] for b in st["beliefs"] if b["claim_id"] == cid and b["valid_to"] is None]


@pytest.mark.parametrize("with_partner", [True, False])
def test_a_witness_who_dies_tells_what_they_saw(monkeypatch, with_partner):
    no_life_events(monkeypatch, death_daily=1.0, recover_daily=0.0)
    # a seed whose witness is unwed (w7clue's became a bodyguard wed to their fellow guard when the wealthy and their guards
    # were seeded, 2026-11-22: then the partner, not the household, hears it, which the True case already covers)
    g = game("w7clue1")
    st = g.state
    tid = MYS.open_mysteries(st)[0]
    cl = MYS.clues(st, tid)
    culprit = st["claims"][cl["truth"]]["about"]
    here = town(g)
    (w,) = [h for h in _holders(st, cl["witness"]) if h != g.pc]
    if _settlement(g.region, st["entities"][w].get("home_loc") or "") != here:
        pytest.skip("the witness lives elsewhere")
    assert not st["entities"][w].get("partner"), "the premise: the witness has no partner of their own"
    folk = OFF.townsfolk(st, g.region, here)
    p = next(k for k in folk if k not in (w, culprit) and k not in _holders(st, cl["witness"]) and not st["entities"][k].get("partner")
             and st["entities"][k].get("home_loc") != st["entities"][w].get("home_loc"))
    if with_partner:
        _wed(g, w, p)
    _dying(g, w)
    d = cal.day(g.state["clock"])
    st2, props, _ = run(g, g.state, d, d + 2)
    assert st2["entities"][w]["status"] == "dead"
    told = [x for x in _holders(st2, cl["witness"]) if x not in (g.pc,) and st2["entities"][x].get("status", "alive") == "alive"]
    if with_partner:
        assert p in told and culprit not in told
        assert MYS.shareable_clue(st2, p, g.pc, "who stole it?") is not None    # the widow(er) can tell the PC
    else:
        housemates = [k for k in folk if k != w and st["entities"][k].get("home_loc") == st["entities"][w].get("home_loc") and k != culprit]
        assert sorted(told) == sorted(housemates[:1])                    # no kin: only the household could have heard it


def test_the_culprit_is_never_told_a_clue_against_themselves():
    st = {"entities": {}, "claims": {}, "beliefs": []}
    st["entities"]["THR-1"] = {"type": "thread", "kind": "mystery", "stage": "open"}
    for role, about in (("truth", "C"), ("witness", "C")):
        st["claims"][role] = {"about": about, "reveal": {"mystery": "THR-1", "role": role}}
    st["beliefs"].append({"holder_id": "D", "claim_id": "witness", "valid_to": None, "confidence": 0.9})
    for x in ("C", "H"):
        st["entities"][x] = {"type": "npc"}
    assert MYS.passed_on(st, "D", ["C", "H"]) == [("H", "witness", 0.9)]
    assert MYS.passed_on(st, "D", ["C"]) == []


# ---------- QST-04, XS-18, QST-06, QST-05: threads death leaves with nowhere to go ----------

def _thread(g, ent):
    n = 1 + max([int(k.split("-")[1]) for k in g.state["entities"] if k.startswith("THR-")] or [0])
    tid = f"THR-{n:06d}"
    plant(g, "create_entity", {"entity": {"id": tid, "type": "thread", "scope": "local", "visibility": "private", "heat": 1, "clock": 0,
                                          "participants": [], **ent}})
    return tid


@pytest.mark.parametrize("how", ["dies_in_the_span", "died_before"])
def test_threads_about_the_dead_close(monkeypatch, how):
    no_life_events(monkeypatch, death_daily=1.0, recover_daily=0.0)
    g = game("w7thr")
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    x, giver, other = folk[0], folk[1], folk[2]
    wish = _thread(g, {"kind": "last_wish", "name": "a wish", "stage": "asked", "of": giver, "to": x, "item": None})
    wish_ok = _thread(g, {"kind": "last_wish", "name": "a wish", "stage": "asked", "of": giver, "to": other, "item": None})
    case = _thread(g, {"kind": "case", "name": "a case", "stage": "warrant", "suspect": x, "deed": "theft", "severity": 1, "town": here})
    case_ok = _thread(g, {"kind": "case", "name": "a case", "stage": "open", "suspect": other, "deed": "theft", "severity": 1, "town": here})
    if how == "dies_in_the_span":
        _dying(g, x)
    else:
        kill(g, x)
    d = cal.day(g.state["clock"])
    st2, props, _ = run(g, g.state, d, d + 2)
    assert st2["entities"][x]["status"] == "dead"
    assert st2["entities"][wish]["stage"] == "missed" and st2["entities"][case]["stage"] == "dropped"
    assert st2["entities"][case]["closed_t"] is not None
    assert st2["entities"][wish_ok]["stage"] == "asked" and st2["entities"][case_ok]["stage"] == "open"   # controls: the living's stand
    st3, props3, _ = run(g, st2, d + 2, d + 4)                           # once closed, nothing is closed twice
    assert not [p for p in props3 if p.get("kind") in ("thread_update", "sentence")]


def test_an_inheritance_dispute_settles_after_a_skipped_settling_day(monkeypatch):
    no_life_events(monkeypatch)
    g = game("w7disp")
    folk = OFF.townsfolk(g.state, g.region, town(g))
    d = cal.day(g.state["clock"])
    tid = _thread(g, {"kind": "inheritance", "name": "what was left", "stage": "disputed", "participants": folk[:2], "of": folk[2],
                      "since": d - LIFE.LC["dispute_settles_days"] - 300})       # its day fell in days the catch-up never lived
    st2, props, _ = run(g, g.state, d, d + 1)
    assert st2["entities"][tid]["stage"] == "settled"
    assert len([p for p in props if p.get("kind") == "thread_update"]) == 1
    tid2 = _thread(g, {"kind": "inheritance", "name": "what was left", "stage": "disputed", "participants": folk[:2], "of": folk[2],
                       "since": d - 3})                                  # control: a young dispute is not settled early
    st3, _, _ = run(g, g.state, d, d + 1)
    assert st3["entities"][tid2]["stage"] == "disputed"


# ---------- SIM-05: a saving plan given up is not started again at once ----------

def test_a_dropped_saving_plan_is_not_taken_up_again_at_once(monkeypatch):
    no_life_events(monkeypatch)
    g = game("w7save")
    here = town(g)
    st = copy.deepcopy(g.state)
    k = next(k for k in OFF.townsfolk(st, g.region, here) if OFF._sells(st["entities"][k].get("role")))
    d0 = cal.day(st["clock"])
    st["entities"][k]["agenda"] = {"kind": "save_for", "since": d0 - OFF.AG["abandon_after_days"], "thing": "a handcart", "cost": 10 ** 6}
    st["entities"][k]["inventory"]["copper"] = 0
    monkeypatch.setitem(OFF.AG, "choose_daily", 1.0)                      # they would take up a plan every day they could
    st2, props, _ = run(g, st, d0, d0 + 30)
    mine = [(p["payload"]["agenda"], p["payload"]["step"]) for p in props if p.get("kind") == "agenda" and p["payload"]["entity"] == k]
    assert mine[0] == ("save_for", "abandon")
    assert ("save_for", "start") not in mine
    assert OFF.DROPPED_SAVE in st2["entities"][k]["agenda_log"]
    folk = OFF.townsfolk(st2, g.region, here)
    v = OFF._view(st2, folk)
    assert OFF._eligible("save_for", k, v, st2, g.region, here, folk) == []
    v["agenda_log"][k] = ["save_for"]                                     # control: a plan completed does not bar the next one,
    assert OFF._eligible("save_for", k, v, st2, g.region, here, folk) == [None]
    v["agenda_log"][k] = [OFF.DROPPED_SAVE] + ["court:x"] * 6              # and the drop is forgotten once it leaves the short log
    v["agenda_log"][k] = v["agenda_log"][k][-6:]
    assert OFF._eligible("save_for", k, v, st2, g.region, here, folk) == [None]


# ---------- rest: a dead innkeeper keeps no inn ----------

def test_a_dead_innkeeper_makes_no_place_to_rest():
    g = game("w7rest")
    st = copy.deepcopy(g.state)
    inn = next(k for k, e in npcs(st).items() if e.get("role") == "innkeeper")
    yard = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and e.get("kind") not in ("inn",) and k != st["entities"][inn]["loc"]
                and _settlement(g.region, k) == town(g) and e.get("kind") not in ("city", "town", "village"))
    st["entities"][g.pc]["loc"] = yard
    st["entities"][inn]["loc"] = yard
    assert LIFE.rest_place(st, g.region, g.pc)                           # control: a living innkeeper here takes guests
    st["entities"][inn]["status"] = "dead"
    assert not LIFE.rest_place(st, g.region, g.pc)
