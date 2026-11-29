"""Phase 41 (Lifecourse) acceptance tests: the invariants L1-L6 over simulated years, care, last wishes, succession,
births, seasons of rest, and the PC's heir."""
import collections
import copy

import pytest

from runtime import calendar as cal, lifecourse as LIFE, offscreen as OFF, project, referee as RF, turn
from runtime.tests.test_p40_offscreen import game, run, town, view


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def befriend(g, npc):
    def build(st, t, n):
        evs = []
        for axis in ("affection", "trust"):
            st, e = g._raw(st, "relate", {"a": npc, "b": g.pc, "axis": axis, "delta": 2, "reason_code": "test"}, t, t, n,
                           parts=[(npc, "actor"), (g.pc, "target")])
            evs.append(e)
        return st, evs
    commit(g, build)


def stress(monkeypatch, onset=0.6, births=6.0, death=None):
    bands = [dict(b, onset_yearly=onset, death_daily=death or b["death_daily"]) for b in LIFE.LC["bands"]]
    monkeypatch.setitem(LIFE.LC, "bands", bands)
    monkeypatch.setitem(LIFE.LC, "partner_births_yearly", births)


def deaths_and_onsets(props):
    onset, out = {}, []
    for p in props:
        if p.get("kind") == "life" and p["payload"]["step"] == "onset":
            onset[p["payload"]["entity"]] = p["at"]
        if p.get("kind") == "status_change":
            out.append((p["payload"]["entity"], onset.get(p["payload"]["entity"]), p["at"]))
    return out


@pytest.mark.parametrize("mode", ["standard", "gentle", "off"])
def test_invariants_hold_over_simulated_years(monkeypatch, mode):
    stress(monkeypatch)
    for seed in ("lc1", "lc2", "lc3"):
        g = game(seed)
        here = town(g)
        folk = OFF.townsfolk(g.state, g.region, here)
        for k in folk[:3]:
            befriend(g, k)
        d0 = cal.day(g.state["clock"])
        props, news = OFF.advance(g.state, g.region, here, d0, d0 + 2 * cal.DAYS_PER_YEAR, g.seed, mode=mode, pc=g.pc)
        died = deaths_and_onsets(props)
        need = LIFE.decline_needed(mode)
        for who, on, at in died:                                                 # L1: never without a long enough decline
            assert on is not None and (at - on) // cal.MIN_PER_DAY >= need
            if mode == "gentle":
                assert LIFE.age(g.state["entities"].get(who) or {"id": who, "born_day": 0}, g.seed, at // cal.MIN_PER_DAY) >= LIFE.LC["elder_at"]
        if mode == "off":
            assert not died
        dying = [p["payload"]["entity"] for p in props if p.get("kind") == "life" and p["payload"]["step"] == "dying"]
        for k in set(dying) & set(folk[:3]):                                    # L3: every bonded dying person has a last wish
            assert any(p.get("kind") == "create_entity" and p["payload"]["entity"].get("kind") == "last_wish"
                       and p["payload"]["entity"]["of"] == k for p in props)
        per_month = collections.Counter()
        for p in props:                                                          # L5: the soap-opera cap, for the unbonded
            major = (p.get("kind") == "life" and p["payload"]["step"] in ("death", "birth")) or \
                (p.get("kind") == "agenda" and p["payload"]["agenda"] == "court" and p["payload"]["step"] == "complete")
            if major and not ({p["payload"]["entity"], p["payload"].get("target")} & set(folk[:3])):
                per_month[tuple(LIFE.month_key(p["at"]))] += 1
        assert all(n <= LIFE.LC["max_major_life_events"] for n in per_month.values())
        assert all(not (p.get("kind") in ("damage",)) for p in props)            # L4: lifecourse never wounds anyone


def test_lives_advance_the_same_in_one_span_or_many(monkeypatch):
    stress(monkeypatch, onset=1.5, death=0.3)
    g = game("lc4")
    here = town(g)
    d0 = cal.day(g.state["clock"])
    whole, props, _ = run(g, g.state, d0, d0 + 300)
    kinds = {p.get("kind") for p in props} | {p["payload"].get("step") for p in props if p.get("kind") == "life"}
    assert {"status_change", "succession", "birth", "onset", "recovered"} <= kinds
    st = g.state
    for a, b in ((d0, d0 + 37), (d0 + 37, d0 + 38), (d0 + 38, d0 + 150), (d0 + 150, d0 + 300)):
        st, _, _ = run(g, st, a, b)
    folk = sorted(set(OFF.townsfolk(whole, g.region, here)) | set(OFF.townsfolk(st, g.region, here)))
    assert view(whole, g, here) == view(st, g, here)
    assert {k: whole["entities"][k].get("status") for k in folk} == {k: st["entities"][k].get("status") for k in folk}
    assert {k for k in whole["entities"] if k.startswith("NPC-")} == {k for k in st["entities"] if k.startswith("NPC-")}


def test_a_remedy_treats_and_can_cure(monkeypatch):
    g = game("lc5")
    here = town(g)
    k = OFF.townsfolk(g.state, g.region, here)[0]
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][k]["illness"] = {"name": "a wasting cough", "remedy": "herb", "onset": d, "stage": "ailing", "treated_until": None}
    st["entities"][k]["inventory"]["herb"] = 2
    monkeypatch.setitem(LIFE.LC, "cure_chance_with_remedy", 1.0)
    monkeypatch.setitem(LIFE.LC, "bands", [dict(b, recover_daily=0.0) for b in LIFE.LC["bands"]])
    st2, props, _ = run(g, st, d, d + 1)
    assert st2["entities"][k].get("illness") is None and st2["entities"][k]["inventory"]["herb"] == 1
    monkeypatch.setitem(LIFE.LC, "cure_chance_with_remedy", 0.0)
    st3, props, _ = run(g, st, d, d + 1)
    assert st3["entities"][k]["illness"]["treated_until"] == d + 1 + LIFE.LC["treated_days"]


def test_succession_keeps_the_shop_and_the_projector_checks_kin():
    g = game("lc6")
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    trader = next(k for k in folk if OFF._sells(g.state["entities"][k].get("role")))
    other = next(k for k in folk if k != trader and not OFF._sells(g.state["entities"][k].get("role")))
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][trader] |= {"partner": other, "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                                              "dying_since": d - 1, "treated_until": None}}
    st["entities"][other]["partner"] = trader
    stock = {i: q for i, q in st["entities"][trader]["inventory"].items() if q}
    import runtime.lifecourse as L
    bands = [dict(b, death_daily=1.0, recover_daily=0.0) for b in L.LC["bands"]]
    L.LC["bands"], saved = bands, L.LC["bands"]
    try:
        st2, props, news = run(g, st, d, d + 1)
    finally:
        L.LC["bands"] = saved
    e = st2["entities"]
    assert e[trader]["status"] == "dead" and e[other]["role"] == st["entities"][trader]["role"] and e[other]["heir_of"] == trader
    assert e[other]["widow_of"] == trader and e[other].get("partner") is None
    assert all(e[other]["inventory"].get(i, 0) >= 1 for i in stock if i != "herb")
    assert any(n["deed"] == "death" for n in news) and any(n["deed"] == "succession" for n in news)
    stranger = next(k for k in folk if k not in (trader, other))
    with pytest.raises(project.ProjectError):
        g._raw(st2, "succession", {"dead": trader, "heir": stranger, "basis": "child"}, st2["clock"], st2["clock"], 99,
               changes=[(stranger, "heir_of", "set", None, trader)])


def test_children_are_born_grow_up_and_learn_a_trade(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "partner_births_yearly", 400.0)
    g = game("lc7")
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    a, b = folk[0], folk[1]
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    for x, y in ((a, b), (b, a)):
        st["entities"][x] |= {"partner": y, "born_day": d - 25 * cal.DAYS_PER_YEAR}
    st2, props, news = run(g, st, d, d + 1)
    kid = next(k for k in st2["entities"] if k not in st["entities"] and k.startswith("NPC-"))
    c = st2["entities"][kid]
    assert c["parents"] == [a, b] and c["born_day"] == d + 1 and c["role"] == "child" and kid in st2["entities"][a]["children"]
    assert c["name"].split()[-1] == st["entities"][a]["name"].split()[-1]
    grown = LIFE.LC["grown_at"] * cal.DAYS_PER_YEAR
    monkeypatch.setitem(LIFE.LC, "partner_births_yearly", 0.0)
    st3 = copy.deepcopy(st2)
    st3["entities"][kid]["born_day"] = d + 1 - grown
    st4, props, _ = run(g, st3, d + 1, d + 2)
    assert st4["entities"][kid]["role"] == "apprentice" and st4["entities"][kid]["master"] in (a, b)


def test_two_grown_children_dispute_once_then_settle(monkeypatch):
    g = game("lc8")
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    trader = next(k for k in folk if OFF._sells(g.state["entities"][k].get("role")))
    k1, k2 = [k for k in folk if k != trader][:2]
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][trader] |= {"children": [k1, k2], "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                                                  "dying_since": d - 1, "treated_until": None}}
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])
    st2, props, news = run(g, st, d, d + LIFE.LC["dispute_settles_days"] + 2)
    disputes = [p for p in props if p.get("kind") == "create_entity" and p["payload"]["entity"].get("kind") == "inheritance"]
    assert len(disputes) == 1
    tid = disputes[0]["payload"]["entity"]["id"]
    assert st2["entities"][tid]["stage"] == "settled"


def dying_friend(g, monkeypatch, with_kin=True):
    """A friend of the PC, at the PC's side, at the end of a long decline; the next day they begin dying."""
    w = g.world()
    k = next(p["id"] for p in w.present())
    befriend(g, k)
    spouse = g.state["entities"][k].get("partner")         # D5: a seeded spouse is the dying person's nearest kin
    kin = spouse or next(x for x in OFF.townsfolk(g.state, g.region, town(g)) if x != k)
    d = cal.day(g.state["clock"])

    def build(st, t, n):
        ch = [(k, "illness", "set", None, {"name": "a failing heart", "remedy": None, "onset": d - 30, "stage": "bedridden",
                                           "treated_until": None, "routine_before": st["entities"][k].get("routine")})]
        if with_kin and not spouse:
            ch += [(k, "children", "set", None, [kin])]
        st, e = g._raw(st, "life", {"entity": k, "step": "bedridden"}, t, t, n, changes=ch)
        return st, [e]
    commit(g, build)
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=0.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])
    return k, kin


def test_a_dying_friend_gives_the_pc_a_last_wish_to_keep(monkeypatch):
    g = game("lc9")
    k, kin = dying_friend(g, monkeypatch)
    g.play("wait until morning")
    st = g.state
    tid = LIFE.wish_of(st, k)
    assert tid and st["entities"][tid]["stage"] == "asked"
    iid = st["entities"][tid]["item"]
    assert st["entities"][g.pc]["inventory"].get(iid) == 1                    # pressed into the PC's hand at the bedside
    assert LIFE.signal(st["entities"][k]) and "very weak" in LIFE.signal(st["entities"][k])
    def to_kin(st, t, n):
        here, there = st["entities"][kin]["loc"], st["entities"][g.pc]["loc"]
        if here == there:
            return st, []
        st, e = g._raw(st, "move", {"entity": kin, "from": here, "to": there, "mode": "walk"}, t, t + 5, n, parts=[(kin, "actor")],
                       changes=[(kin, "loc", "set", here, there)], loc=there)
        return st, [e]
    commit(g, to_kin)
    g.play(f"give 1 copper to {g.state['entities'][kin]['name']}")        # an unrelated gift never delivers the wish (review fix)
    assert g.state["entities"][tid]["stage"] == "asked" and g.state["entities"][g.pc]["inventory"].get(iid) == 1
    commit(g, to_kin)                                                    # people move about between turns
    word = st["entities"][iid]["name"].split()[-1]
    g.play(f"give the {word} to {g.state['entities'][kin]['name']}")
    assert g.state["entities"][tid]["stage"] == "fulfilled" and g.state["entities"][kin]["inventory"].get(iid) == 1
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_without_kin_it_is_a_goodbye_and_a_close_friend_leaves_a_keepsake(monkeypatch):
    g = game("lc10")
    k, _ = dying_friend(g, monkeypatch, with_kin=False)
    g.play("wait until morning")
    tid = LIFE.wish_of(g.state, k) or next(t for t, e in g.state["entities"].items() if e.get("kind") == "last_wish")
    assert g.state["entities"][tid]["stage"] == "farewell"
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0) for x in LIFE.LC["bands"]])
    before = set(g.state["entities"])
    r = g.play("wait until morning")
    assert g.state["entities"][k]["status"] == "dead" and "died" in r.text
    left = [i for i in set(g.state["entities"]) - before if g.state["entities"][i].get("keepsake")]
    assert not left                                                             # a goodbye was given: nothing is "left"
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_mortality_setting_and_a_season_of_rest(monkeypatch):
    g = game("lc11")
    assert g.mortality() == "standard"
    assert "gentle" in g.play("/mortality").text
    g.play("/mortality gentle")
    assert g.mortality() == "gentle"
    r = g.play("/rest season")
    assert r.kind == "command" and "only" in r.text                             # at the market: not a place to rest
    inn = next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")
    g.play(f"go to {g.state['entities'][inn['home_loc']]['name']}")
    r = g.play("/rest season")
    assert r.kind == "confirm" and str(LIFE.LC["season_days"]) in r.text
    t0 = g.state["clock"]
    r = g.play("yes")
    assert r.kind == "turn" and g.state["clock"] - t0 >= LIFE.LC["season_days"] * cal.MIN_PER_DAY
    assert "While you rested" in r.text or "quiet season" in r.text
    assert g.state["entities"][town(g)]["sim_day"] == cal.day(g.state["clock"])
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_the_pc_dies_only_of_a_confirmed_risk_and_play_goes_on_as_the_heir(monkeypatch):
    g = game("lc12")
    stall = next(p for p in g.world().present())
    old = g.pc

    def frail(st, t, n):
        hp = st["entities"][g.pc]["hp"]
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 2, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 2)])
        return st, [e]
    commit(g, frail)
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [1, 1])
    g.play(f"I punch {stall['name']}")                                         # unconfirmed (tests run with the gate off): no death
    assert g.state["entities"][old]["status"] == "alive" and g.state["entities"][old]["hp"] >= 1
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    copper = g.state["entities"][old]["inventory"]["copper"]
    assert g.state["entities"][old]["hp"] == 1                                 # the floor held
    assert g.play(f"I punch {stall['name']}").kind == "confirm"
    r = g.play("yes")
    st = g.state
    assert st["entities"][old]["status"] == "dead"
    assert g.pc != old and st["entities"][g.pc]["heir_of"] == old and g.store.get_meta("pc_id") == g.pc
    assert st["entities"][g.pc]["inventory"]["copper"] == copper and "takes up the story" in r.text
    assert LIFE.lineage(st, g.pc) == {g.pc: 1.0, old: 0.5}
    assert g.play("look around").kind == "turn"                                 # play goes on
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_changed_setting_holds_at_the_death_roll(monkeypatch):
    """Switching to gentle while a younger person is dying spares them (review fix)."""
    g = game("lc13")
    here = town(g)
    k = next(x for x in OFF.townsfolk(g.state, g.region, here) if LIFE.age(g.state["entities"][x], g.seed, cal.day(g.state["clock"])) < LIFE.LC["elder_at"])
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    st["entities"][k]["illness"] = {"name": "a failing heart", "remedy": None, "onset": d - 30, "stage": "dying", "dying_since": d - 1,
                                    "treated_until": None}
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])
    props, _ = OFF.advance(st, g.region, here, d, d + 5, g.seed, mode="gentle", pc=g.pc)
    assert not [p for p in props if p.get("kind") == "status_change" and p["payload"]["entity"] == k]
    props, _ = OFF.advance(st, g.region, here, d, d + 5, g.seed, mode="standard", pc=g.pc)
    assert [p for p in props if p.get("kind") == "status_change" and p["payload"]["entity"] == k]


def test_the_heir_keeps_the_rooms_stash():
    # W7-R2 FA-3: checks the room and the stash only. What happens to the dead PC's open debts and errands is asserted in
    # test_w7_xs.py (XS-04, fixed by D1) and test_d1_estate.py, and the dead PC's open watch cases in test_w7_xs.py too (XS M6).
    g = game("lc14")
    st = copy.deepcopy(g.state)
    landlord = next(k for k, e in st["entities"].items() if e.get("role") == "innkeeper")
    st["entities"][g.pc]["home"] = {"loc": st["entities"][landlord]["home_loc"], "landlord": landlord, "status": "rented", "paid_until": 10 ** 6, "rent": 2}
    st["entities"]["ITM-000900"] = {"id": "ITM-000900", "type": "item", "name": "a stash", "stash_of": g.pc}
    props, _ = LIFE.heir_events(st, g.pc, g.seed, st["clock"])
    tenancy = next(p for p in props if p["kind"] == "tenancy")
    heir = next(p["payload"]["entity"]["id"] for p in props if p["kind"] == "create_entity")
    assert {"entity": "ITM-000900", "path": "stash_of", "op": "set", "before": g.pc, "after": heir} in tenancy["changes"]
