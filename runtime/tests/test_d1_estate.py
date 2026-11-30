"""Owner decision D1 (batch I2): debts after death.

D1: debts pass to the deceased's estate, not to the heir in person; the estate's assets settle them before anything is
inherited; death never erases a debt; the same rules hold for NPCs. Closes XS-03, XS-04, QST-01, QST-02 and ECO-10.

Every death here is a real one: the PC's confirmed-risk death (heir_events) or an NPC's off-screen death through
lifecourse, both logged. Oracles come from the event log (the state just before the death is replayed from the log, and
payments are the logged transfers), never from the estate code under test."""
import copy
import random

import pytest

from runtime import calendar as cal, lifecourse as LIFE, project, watch as W
from runtime.tests import test_p39_watch as P39
from runtime.tests.test_w7_xs import (claims_about, game, give_copper, kill_pc, loan, make_dying, promise, raw1, replay_ok, stall,
                                      wait_days)
from runtime.world import _settlement

PRICES = LIFE._PRICES
DEATH_STATUS = set(project.ESTATE_STATUS.values())


@pytest.fixture
def certain_death(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])


@pytest.fixture(autouse=True)
def _quiet_watch(monkeypatch):
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


# ----------------------------------------------------------------------------- log oracles

def death_seq(g, who):
    return next(e["seq"] for e in g.store.events() if e["kind"] == "status_change" and e["payload"]["entity"] == who
                and e["payload"]["to"] == "dead")


def state_before(g, seq):
    """The world as the log has it just before event `seq` (replayed, not read from the code under test)."""
    return project.replay([e for e in g.store.events() if e["seq"] < seq])


def evs(g, kind, **match):
    return [e for e in g.store.events() if e["kind"] == kind and all(e["payload"].get(k) == v for k, v in match.items())]


def copper_moved(g, frm=None, to=None, why=None):
    return sum(e["payload"]["qty"] for e in evs(g, "transfer") if e["payload"].get("itype") == "copper"
               and (frm is None or e["payload"]["from"] == frm) and (to is None or e["payload"]["to"] == to)
               and (why is None or e["payload"].get("for") == why))


def name(g, k):
    return g.state["entities"][k]["name"]


def npc_named(g, role):
    return next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("role") == role)


def townsfolk(g, n, exclude=(), copper=0):
    """n living townspeople of the PC's town, none of the watch, each with at least `copper`."""
    out = [k for k in P39.npcs(g, 99, exclude) if g.state["entities"][k].get("inventory", {}).get("copper", 0) >= copper
           and g.state["entities"][k].get("role") not in ("innkeeper", "stallholder")]
    assert len(out) >= n
    return out[:n]


def no_blame(g, *who):
    """No promise was recorded broken and no default talk exists about anyone named (D1: a shortfall is a fact)."""
    assert not evs(g, "break_promise")
    for k in who:
        assert not claims_about(g.state, k, "default"), [c["statement"] for c in claims_about(g.state, k, "default").values()]


def wed(g, a, b):
    """A marriage as the off-screen life records one: each partner's own `life` step."""
    for x, y in ((a, b), (b, a)):
        raw1(g, "life", {"entity": x, "step": "wed", "target": y}, parts=[(x, "actor"), (y, "target")],
             changes=[(x, "partner", "set", g.state["entities"][x].get("partner"), y)])


# ----------------------------------------------------------------------------- the PC dies

def test_d1_a_dead_pcs_estate_pays_every_debt_before_the_heir_inherits(monkeypatch):
    """D1, XS-04, QST-02: two loans, one partly repaid in an instalment. The estate pays each lender what is still owed
    (the ledger: 10 lent less 3 repaid), then the heir inherits only what is left and owes nothing in person."""
    g = game("d1pc")
    s = stall(g)["id"]
    (keeper,) = townsfolk(g, 1, copper=5)
    a = loan(g, s, 10, days=6)
    b = loan(g, keeper, 5, days=9)
    give_copper(g, g.pc, s, 3)                                       # an instalment toward the first loan
    g.play("go to the inn")
    old = kill_pc(g, monkeypatch, "the innkeeper")
    heir = g.pc
    before = state_before(g, death_seq(g, old))
    purse = before["entities"][old]["inventory"]["copper"]
    assert copper_moved(g, old, s, "estate") == 7 and copper_moved(g, old, keeper, "estate") == 5
    st = g.state
    assert st["open_items"][a]["status"] == st["open_items"][b]["status"] == "settled_by_estate"
    assert (st["open_items"][a]["estate"]["paid"], st["open_items"][b]["estate"]["paid"]) == (7, 5)
    assert st["entities"][heir]["inventory"].get("copper", 0) == purse - copper_moved(g, old, None, "estate")
    assert not [i for i in st["open_items"].values() if i["status"] == "open" and old in (i["holder"], i["counterparty"])]
    assert not [i for i in st["open_items"].values() if i["status"] == "open" and i["holder"] == heir]   # the heir owes nothing
    (rec,) = evs(g, "estate", dead=old)
    assert set(rec["payload"]["items"]) == {a, b} and rec["payload"]["paid"] == 12 and rec["payload"]["unpaid"] == 0
    assert rec["payload"]["executor"] == heir
    no_blame(g, old, heir)
    assert replay_ok(g)


def test_d1_a_dead_pcs_estate_that_falls_short_records_the_shortfall_and_blames_no_one(monkeypatch):
    """D1, XS-04: debts larger than the estate. The coin goes to the debt that falls due first; the later debt gets
    nothing; both shortfalls are recorded as unpaid by the estate, which is not a promise broken by anyone. The errand is
    void, the promise unfulfillable, and a debt owed to the PC passes to the heir. The heir starts with no coin, keeps
    the keepsake (never sold off), and no deadline afterwards blames anyone."""
    g = game("d1short")
    s = stall(g)["id"]
    keeper, fence = townsfolk(g, 2)
    now = g.state["clock"]
    big = promise(g, g.pc, s, f"Repay 60 copper to {name(g, s)}.", now + 3 * 1440)
    late = promise(g, g.pc, keeper, f"Repay 5 copper to {name(g, keeper)}.", now + 10 * 1440)
    errand = promise(g, g.pc, keeper, f"Bring 2 herb to {name(g, keeper)} for 4 copper.", now + 4 * 1440)
    word = promise(g, g.pc, fence, f"Meet {name(g, fence)} at the chapel.", now + 2 * 1440)
    owed_me = promise(g, fence, g.pc, f"Repay 8 copper to {name(g, g.pc)}.", now + 5 * 1440)
    keepsakes = sorted(k for k in g.state["entities"][g.pc]["inventory"] if k.startswith("ITM-"))
    g.play("go to the inn")
    old = kill_pc(g, monkeypatch, "the innkeeper")
    heir = g.pc
    before = state_before(g, death_seq(g, old))
    purse = before["entities"][old]["inventory"]["copper"]
    goods = {k: q for k, q in before["entities"][old]["inventory"].items() if k != "copper" and not k.startswith("ITM-") and q}
    assert not goods                                                 # (this PC carries coin and a keepsake only)
    st = g.state
    assert copper_moved(g, old, s, "estate") == purse and copper_moved(g, old, keeper, "estate") == 0
    assert st["open_items"][big]["status"] == "unpaid_by_estate"
    assert st["open_items"][big]["estate"] == {"dead": old, "paid": purse, "unpaid": 60 - purse}
    assert st["open_items"][late]["status"] == "unpaid_by_estate" and st["open_items"][late]["estate"]["unpaid"] == 5
    assert st["open_items"][errand]["status"] == "void_by_death" and st["open_items"][word]["status"] == "unfulfillable"
    assert st["open_items"][owed_me]["status"] == "passed_to_heir"
    new = st["open_items"][st["open_items"][owed_me]["estate"]["new_item"]]
    assert (new["holder"], new["counterparty"], new["status"]) == (fence, heir, "open") and new["wording"] == f"Repay 8 copper to {name(g, heir)}."
    assert new["due_t"] >= max(now + 5 * 1440, st["clock"] + LIFE.LC["estate"]["grace_days"] * 1440 - 1440)
    assert st["entities"][heir]["inventory"].get("copper", 0) == 0
    assert all(st["entities"][heir]["inventory"].get(k) == 1 for k in keepsakes)
    (rec,) = evs(g, "estate", dead=old)
    assert rec["payload"]["unpaid"] == 65 - purse and rec["payload"]["passed"] == 8
    assert set(rec["payload"]["items"]) == {big, late, errand, word, owed_me}
    wait_days(g, 6)                                                  # every old due date passes
    no_blame(g, old, heir)
    assert not [i for i in g.state["open_items"].values() if i["status"] == "open" and i["holder"] == heir]
    assert replay_ok(g)


def test_d1_a_fine_is_paid_before_any_debt(monkeypatch):
    """D1: fines first. A PC confronted for a fine and in debt dies: the watchman's demand is paid in full before the
    lender sees a copper, and the case closes as fined rather than dropped."""
    g = P39.game("d1fine")
    s = stall(g)["id"]
    case, m = P39.confronted(g, copper=14)
    fine = g.state["entities"][case]["demand"]["fine"]
    debt = promise(g, g.pc, s, f"Repay 30 copper to {name(g, s)}.", g.state["clock"] + 5 * 1440)
    old = kill_pc(g, monkeypatch, name(g, m).split()[0])
    before = state_before(g, death_seq(g, old))
    purse = before["entities"][old]["inventory"]["copper"]
    assert purse >= fine
    assert copper_moved(g, old, m, "estate") == fine and copper_moved(g, old, s, "estate") == purse - fine
    assert g.state["entities"][case]["stage"] == "fined"
    assert g.state["open_items"][debt]["estate"]["unpaid"] == 30 - (purse - fine)
    (rec,) = evs(g, "estate", dead=old)
    assert rec["payload"]["fines"] == [case]
    assert replay_ok(g)


# ----------------------------------------------------------------------------- an NPC lender dies

def _lender_with_heir(g):
    s = next(k for k in P39.npcs(g, 99) if g.state["entities"][k].get("inventory", {}).get("copper", 0) >= 10)
    widow = next(k for k in P39.npcs(g, 99, exclude=(s,)) if not g.state["entities"][k].get("partner"))   # widowed by the death to come
    wed(g, s, widow)
    return s, widow


def test_d1_a_dead_lenders_heir_is_owed_what_is_still_owed(certain_death):
    """D1, XS-03, QST-01: the lender dies with 6 of 10 copper outstanding (4 repaid). Succession names the widowed
    partner heir; the debt passes to her as what is still owed, falling due no sooner than the estate's grace; the PC
    is blamed for nothing; and repaying the heir settles it."""
    g = game("d1lend")
    s, widow = _lender_with_heir(g)
    oid = loan(g, s, 10, days=6)
    due0 = g.state["open_items"][oid]["due_t"]
    give_copper(g, g.pc, s, 4)
    make_dying(g, s)
    wait_days(g, 2)
    assert g.state["entities"][s]["status"] == "dead"
    assert evs(g, "succession", dead=s, heir=widow)
    old = g.state["open_items"][oid]
    assert old["status"] == "passed_to_heir" and old["estate"]["to"] == widow
    new = g.state["open_items"][old["estate"]["new_item"]]
    assert (new["holder"], new["counterparty"], new["wording"]) == (g.pc, widow, f"Repay 6 copper to {name(g, widow)}.")
    (closed,) = evs(g, "estate_close", item_id=oid)
    assert new["due_t"] == max(due0, closed["t_start"] + LIFE.LC["estate"]["grace_days"] * cal.MIN_PER_DAY)
    rs = wait_days(g, 6)                                             # past the old due date: nothing is broken, no wait is stopped
    assert not [r for r in rs if "promised" in r.text]
    no_blame(g, g.pc)
    give_copper(g, g.pc, widow, 6)                                   # the debtor pays the heir; at the due date it is kept
    while g.state["clock"] < new["due_t"] + 1440:
        wait_days(g, 3)
    assert g.state["open_items"][new["id"]]["status"] == "fulfilled"
    no_blame(g, g.pc)
    assert replay_ok(g)


def test_d1_death_does_not_erase_a_debt_the_heir_can_still_call_it_in(certain_death, monkeypatch):
    """D1: death is no way out of a debt. Left unpaid past the new due date, the debt owed to the dead lender's heir
    breaks like any other: the heir, alive, witnesses the default. The old item stays closed as passed."""
    monkeypatch.setitem(LIFE.LC, "estate", dict(LIFE.LC["estate"], grace_days=1))
    g = game("d1erase")
    s, widow = _lender_with_heir(g)
    oid = loan(g, s, 10, days=3)
    make_dying(g, s)
    wait_days(g, 2)
    new_id = g.state["open_items"][oid]["estate"]["new_item"]
    wait_days(g, 4)
    assert g.state["open_items"][oid]["status"] == "passed_to_heir"
    assert [e["payload"]["item_id"] for e in evs(g, "break_promise")] == [new_id]
    d = claims_about(g.state, g.pc, "default")
    assert d and all(name(g, widow) in c["statement"] for c in d.values())
    assert replay_ok(g)


def test_d1_a_kinless_lenders_debt_passes_to_the_household(certain_death):
    """D1 with no succession heir: the stallholder has no partner, children or apprentice, so the executor is someone
    of the same household, and the debtor owes them (never nobody, never the dead)."""
    # D5 seeds partners, so the "kinless" precondition is found and asserted rather than assumed of one seed
    for seed in [f"d1kin{i}" for i in range(40)]:
        g = game(seed)
        s = stall(g)["id"]
        ents = g.state["entities"]
        kin = ents[s].get("partner") or ents[s].get("children") or [k for k, e in ents.items()
                                                                     if e.get("heir_of") == s or e.get("master") == s]
        house = sorted(k for k, e in ents.items() if e.get("type") == "npc" and k != s
                       and e.get("home_loc") == ents[s]["home_loc"])
        if not kin and house:
            break
    else:
        pytest.fail("no seed gives a kinless stallholder with a household")
    oid = loan(g, s, 10, days=6)
    make_dying(g, s)
    wait_days(g, 2)
    assert g.state["open_items"][oid]["estate"]["to"] == house[0]
    assert replay_ok(g)


# ----------------------------------------------------------------------------- an NPC borrower dies

def _npc_owes_pc(g, npc, qty):
    return promise(g, npc, g.pc, f"Repay {qty} copper to {name(g, g.pc)}.", g.state["clock"] + 20 * 1440)


@pytest.mark.parametrize("owed", [10, 500])
def test_d1_a_dead_borrowers_estate_pays_the_pc_first(certain_death, owed):
    """D1 for NPCs: the stallholder owes the PC and dies. The estate pays in coin and then in goods at their base price,
    before anyone inherits; what is left goes to the executor. With 500 owed the estate runs dry: the shortfall is a
    recorded fact, and nobody is talked of as a defaulter."""
    g = game(f"d1borrow{owed}")
    s = stall(g)["id"]
    oid = _npc_owes_pc(g, s, owed)
    make_dying(g, s)
    wait_days(g, 2)
    assert g.state["entities"][s]["status"] == "dead"
    (close,) = evs(g, "estate_close", item_id=oid)
    pays = [e for e in evs(g, "transfer", **{"from": s, "for": "estate"})]
    at_death = state_before(g, min([close["seq"]] + [e["seq"] for e in pays]))   # the estate as the log has it before it pays
    estate = {k: q for k, q in at_death["entities"][s]["inventory"].items() if q and not k.startswith("ITM-")}
    worth = estate.get("copper", 0) + sum(PRICES.get(k, 0) * q for k, q in estate.items() if k != "copper")
    got = sum(e["payload"]["qty"] * (1 if e["payload"]["itype"] == "copper" else PRICES[e["payload"]["itype"]]) for e in pays)
    assert all(e["payload"]["to"] == g.pc for e in pays)
    assert copper_moved(g, s, g.pc, "estate") == min(owed, estate.get("copper", 0))        # coin first
    item = g.state["open_items"][oid]
    assert item["estate"]["paid"] == got <= min(owed, worth) and item["estate"]["unpaid"] == owed - got
    assert item["status"] == ("settled_by_estate" if got == owed else "unpaid_by_estate")
    left = {k: q for k, q in g.state["entities"][s]["inventory"].items() if q and not k.startswith("ITM-")}
    if got < owed:                                                   # a shortfall: nothing is left that could have paid it
        assert all(PRICES.get(k, 0) > owed - got or PRICES.get(k, 0) <= 0 for k in left)
    assert owed == 10 or got < owed                                  # (500 is more than any stall holds)
    inherited = [e for e in evs(g, "transfer", **{"from": s, "for": "inheritance"})]
    assert all(e["seq"] > p["seq"] for e in inherited for p in pays)  # creditors are paid before anyone inherits
    if evs(g, "estate", dead=s)[0]["payload"].get("executor"):
        assert not left                                              # and the executor gets the rest
    (rec,) = evs(g, "estate", dead=s)
    assert rec["payload"]["items"] == [oid]
    no_blame(g, s, g.pc)
    assert replay_ok(g)


def test_d1_a_dead_borrowers_heir_inherits_only_after_the_creditor_is_paid(certain_death):
    """D1 for NPCs, with a successor: succession names the partner heir, but while the estate owes, the coin is not
    handed on in the off-screen ledger. The creditor (the PC) is paid first; the heir then inherits the rest, by
    logged transfers, and owes nothing in person."""
    g = game("d1heir")
    s, partner = _lender_with_heir(g)                                # s now borrows: the PC is owed
    oid = _npc_owes_pc(g, s, 6)
    make_dying(g, s)
    wait_days(g, 2)
    assert evs(g, "succession", dead=s, heir=partner)
    pays = evs(g, "transfer", **{"from": s, "for": "estate"})
    inherited = evs(g, "transfer", **{"from": s, "for": "inheritance"})
    assert copper_moved(g, s, g.pc, "estate") == 6 and g.state["open_items"][oid]["status"] == "settled_by_estate"
    assert inherited and all(e["payload"]["to"] == partner for e in inherited) and min(e["seq"] for e in inherited) > max(e["seq"] for e in pays)
    before = state_before(g, min(e["seq"] for e in pays))
    assert copper_moved(g, s, partner, "inheritance") == before["entities"][s]["inventory"]["copper"] - 6
    assert not [i for i in g.state["open_items"].values() if i["status"] == "open" and i["holder"] == partner]
    assert replay_ok(g)


# ----------------------------------------------------------------------------- a death from before D1, and idempotence

def test_d1_the_sweep_settles_a_death_logged_before_the_rule_and_only_once():
    """A lender dead in the log (a status change only, as a campaign recorded before D1 has it) with the PC's debt still
    open: the next turn's estate sweep passes it on; later turns add no estate events."""
    g = game("d1old")
    s = next(k for k in P39.npcs(g, 99) if g.state["entities"][k].get("inventory", {}).get("copper", 0) >= 10)
    oid = loan(g, s, 10, days=6)
    raw1(g, "status_change", {"entity": s, "from": "alive", "to": "dead"}, parts=[(s, "target")],
         changes=[(s, "status", "set", "alive", "dead")])
    g.play("wait 10 minutes")
    assert g.state["open_items"][oid]["status"] == "passed_to_heir"
    n = len(evs(g, "estate_close")) + len(evs(g, "estate"))
    g.play("wait 10 minutes")
    g.play("wait 1 day")
    assert len(evs(g, "estate_close")) + len(evs(g, "estate")) == n
    assert replay_ok(g)


# ----------------------------------------------------------------------------- the projector's guard on the new kinds

def test_d1_the_projector_accepts_only_estate_closes_that_fit():
    g = game("d1proj")
    s, (k,) = stall(g)["id"], townsfolk(g, 1)
    debt = promise(g, g.pc, s, f"Repay 10 copper to {name(g, s)}.", g.state["clock"] + 1440)
    other = promise(g, g.pc, k, f"Repay 4 copper to {name(g, k)}.", g.state["clock"] + 1440)
    st, t = g.state, g.state["clock"]

    def bad(st, kind, payload, changes=(), reason=None):
        with pytest.raises(project.ProjectError) as ex:
            g._raw(st, kind, payload, t, t, 99, changes=changes)
        assert reason is None or ex.value.reason == reason

    bad(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "passed", "to": k, "new_item": other}, reason="not_the_estate")  # alive
    st, _ = g._raw(st, "status_change", {"entity": s, "from": "alive", "to": "dead"}, t, t, 99, changes=[(s, "status", "set", "alive", "dead")])
    bad(st, "estate_close", {"item_id": other, "dead": s, "outcome": "void"}, reason="not_the_estate")          # not a party to it
    bad(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "settled", "paid": 0, "unpaid": 0}, reason="bad_estate")    # a creditor's
    bad(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "unpaid", "paid": 0, "unpaid": 10}, reason="bad_estate")   # estate pays nothing
    bad(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "passed", "to": k, "new_item": other}, reason="bad_estate")  # an older debt to k is not this one passed on
    bad(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "void"}, changes=[(s, "status", "set", "dead", "alive")])  # changes nothing
    bad(st, "estate", {"dead": s, "paid": 0, "unpaid": 0, "passed": 0, "items": [debt], "fines": []},
        changes=[(s, "estate", "set", None, {"paid": 0, "unpaid": 0, "passed": 0, "items": [debt], "fines": []})], reason="bad_estate")
    st, _ = g._raw(st, "estate_close", {"item_id": debt, "dead": s, "outcome": "unclaimed", "paid": 0, "unpaid": 10}, t, t, 99)
    assert st["open_items"][debt]["status"] == "unclaimed_by_estate"
    bad(st, "estate", {"dead": s, "paid": 0, "unpaid": 0, "passed": 0, "items": [debt], "fines": []},
        changes=[(s, "estate", "set", None, {"paid": 1, "unpaid": 0, "passed": 0, "items": [debt], "fines": []})], reason="payload_change_mismatch")
    rec = {"paid": 0, "unpaid": 0, "passed": 0, "unclaimed": 10, "items": [debt], "fines": []}
    st, _ = g._raw(st, "estate", {"dead": s} | rec, t, t, 99, changes=[(s, "estate", "set", None, rec)])
    assert st["entities"][s]["estate"] == rec


# ----------------------------------------------------------------------------- property: random estates

@pytest.fixture(scope="module")
def base():
    g = game("d1prop", first=None)
    return g


def _apply(g, st, props):
    t = st["clock"]
    for p in props:
        st, _ = g._raw(st, p["kind"], p["payload"], t, t, 99, parts=[(x["id"], x["role"]) for x in p["participants"]],
                       changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]])
    return st, t


def _totals(st):
    out = {}
    for e in st["entities"].values():
        for k, q in (e.get("inventory") or {}).items():
            if isinstance(q, int):
                out[k] = out.get(k, 0) + q
    return {k: q for k, q in out.items() if q}


def _random_estate(g, rng):
    """A copy of the world with random holdings, a random death (PC or NPC) and random obligations either way, all
    planted as events through the projector."""
    st = copy.deepcopy(g.state)
    g._triples = []
    ents = st["entities"]
    npcs = sorted(k for k, e in ents.items() if e.get("type") == "npc")
    dead = g.pc if rng.random() < 0.4 else rng.choice(npcs)
    goods = [k for k in PRICES if PRICES[k] > 0 and k in ("bread", "herb", "rope", "torch", "arrows", "ale")] or ["bread"]
    for k in npcs + [g.pc]:
        ents[k]["inventory"] = {i: q for i, q in (ents[k].get("inventory") or {}).items() if i.startswith("ITM-")} | \
            {"copper": rng.randint(0, 25)} | {i: rng.randint(0, 4) for i in rng.sample(goods, rng.randint(0, 3))}
    t = st["clock"]
    if dead == g.pc and rng.random() < 0.6:                           # the PC's stash
        st, _ = g._raw(st, "create_entity", {"entity": {"id": "ITM-099001", "type": "item", "name": "a stash", "stash_of": g.pc,
                                                       "inventory": {"copper": rng.randint(0, 15), rng.choice(goods): rng.randint(1, 3)}}}, t, t, 99)
    others = [k for k in npcs if k != dead]
    n = 1 + max([int(k.split("-")[1]) for k in st["open_items"]] or [0])
    plan = []
    for _ in range(rng.randint(1, 7)):
        kind = rng.choice(["owes", "owes", "owed", "errand", "word"])
        other = rng.choice(others + ([g.pc] if dead != g.pc else []))
        due = t + rng.randint(-2, 12) * 1440
        if kind == "owes":
            plan.append((dead, other, f"Repay {rng.randint(1, 40)} copper to {ents[other]['name']}.", due))
        elif kind == "owed":
            plan.append((other, dead, f"Repay {rng.randint(1, 30)} copper to {ents[dead]['name']}.", due))
        elif kind == "errand":
            a, b = (dead, other) if rng.random() < 0.5 else (other, dead)
            plan.append((a, b, f"Bring 2 herb to {ents[b]['name']} for 3 copper.", due))
        else:
            plan.append((dead, other, f"Keep {ents[other]['name']}'s secret.", None))
    for holder, cp, wording, due in plan:
        p = {"id": f"OI-{n:06d}", "holder": holder, "counterparty": cp, "wording": wording} | ({"due_t": max(due, 0)} if due is not None else {})
        st, _ = g._raw(st, "promise", p, t, t, 99)
        n += 1
    fines = []
    watch = [k for k in others if W.is_watch(ents[k])]
    if watch and rng.random() < 0.4:
        cid = "THR-099001"
        st, _ = g._raw(st, "create_entity", {"entity": {"id": cid, "type": "thread", "kind": "case", "suspect": dead, "stage": "confronted",
                                                       "town": _settlement(g.region, ents[watch[0]].get("home_loc")), "deed": "damage",
                                                       "demand": {"step": "fine", "fine": rng.randint(3, 20), "by": watch[0]}}}, t, t, 99)
        fines.append(cid)
    if rng.random() < 0.3:                                           # sometimes a creditor is already dead (never the fine's watchman)
        k = rng.choice([x for x in others if x not in watch[:1]])
        if ents[k].get("status", "alive") == "alive":
            st, _ = g._raw(st, "status_change", {"entity": k, "from": "alive", "to": "dead"}, t, t, 99, changes=[(k, "status", "set", "alive", "dead")])
    if dead != g.pc:
        st, _ = g._raw(st, "status_change", {"entity": dead, "from": "alive", "to": "dead"}, t, t, 99, changes=[(dead, "status", "set", "alive", "dead")])
    return st, dead, fines


@pytest.mark.parametrize("seed", range(40))
def test_d1_property_random_estates_conserve_goods_and_record_every_debt(base, seed):
    """Property (D1) over random estates, PC and NPC: every coin and good is conserved; every open obligation of the dead
    ends with an estate record naming it (none silently erased); each debt is paid plus unpaid exactly what it named;
    debts are paid in due order (coin never reaches a later debt while an earlier one is short); a shortfall means the
    estate has nothing left that could pay it; and the heir or executor receives only what is left."""
    g, rng = base, random.Random(f"d1:{seed}")
    st0, dead, fines = _random_estate(g, rng)
    pc_dies = dead == g.pc
    open0 = {k: dict(i) for k, i in st0["open_items"].items() if i["status"] == "open" and dead in (i["holder"], i["counterparty"])}
    if pc_dies:
        props, _ = LIFE.heir_events(st0, g.pc, g.seed, st0["clock"])
    else:
        props, _ = LIFE.estate_events(st0, dead, st0["clock"], region=g.region)
    st1, _ = _apply(g, st0, props)
    assert _totals(st1) == _totals(st0)                                # conservation of coin and of every good
    ents = st1["entities"]
    rec = ents[dead].get("estate")
    others_dead = {k for k, e in st0["entities"].items() if e.get("status") == "dead" and k != dead}
    for k, i in open0.items():
        now = st1["open_items"][k]
        if i["holder"] in others_dead:                                  # a dead debtor's debt to the dead: their own estate's
            continue
        assert now["status"] != "open", (k, i["wording"])
        if now["status"] == "fulfilled":
            continue
        assert now["status"] in DEATH_STATUS and k in rec["items"]
    # debts of the dead, in due order, with the transfers between consecutive closes as each one's payment
    pending, paid_by = [], {}
    for p in props:
        if p["kind"] == "transfer" and p["payload"].get("for") == "estate":
            pending.append(p["payload"])
        elif p["kind"] == "estate_close" and p["payload"]["outcome"] in ("settled", "unpaid"):
            paid_by[p["payload"]["item_id"]], pending = pending, []
        elif p["kind"] == "sentence":
            pending = []
    debts = sorted((i for i in open0.values() if i["holder"] == dead and i["wording"].startswith("Repay")),
                   key=lambda i: (i["due_t"] if i.get("due_t") is not None else float("inf"), i["event_seq"], i["id"]))
    short = False
    for i in debts:
        e = st1["open_items"][i["id"]]["estate"]
        named = int(i["wording"].split()[1])
        value = sum(x["qty"] * (1 if x.get("itype") == "copper" else PRICES[x["itype"]]) for x in paid_by[i["id"]])
        assert e["paid"] + e["unpaid"] == named and value == e["paid"]
        coin = sum(x["qty"] for x in paid_by[i["id"]] if x.get("itype") == "copper")
        assert not (short and coin), "coin reached a later debt while an earlier one was short"
        short = short or e["unpaid"] > 0
    estate_holders = [dead] + [k for k, e in ents.items() if e.get("stash_of") == dead]
    if pc_dies:
        heir = next(k for k, e in ents.items() if e.get("heir_of") == dead)
        estate_holders = [dead, heir] + [k for k, e in ents.items() if e.get("stash_of") in (dead, heir)]
    left_coin = sum((ents[h].get("inventory") or {}).get("copper", 0) for h in estate_holders)
    unpaid = [st1["open_items"][i["id"]]["estate"]["unpaid"] for i in debts if st1["open_items"][i["id"]]["estate"]["unpaid"] > 0]
    if unpaid or any(ents[c]["stage"] == "dropped" for c in fines):
        assert left_coin == 0                                           # a shortfall: the coin is all gone
    for u in unpaid:                                                    # and no good is left that could have paid it
        for h in estate_holders:
            for k, q in (ents[h].get("inventory") or {}).items():
                assert not (q and k != "copper" and not k.startswith("ITM-") and 0 < PRICES.get(k, 0) <= u), (k, u)
    if not pc_dies and rec and rec.get("executor"):                     # the executor inherits only what is left
        assert not {k: q for k, q in (ents[dead].get("inventory") or {}).items() if q and not k.startswith("ITM-")}
    if open0 or fines:
        assert rec is not None and set(rec["fines"]) == set(fines)
    # replay identity of the settled estate: the same events from the same state give the same records
    again, _ = (LIFE.heir_events(st0, g.pc, g.seed, st0["clock"]) if pc_dies else LIFE.estate_events(st0, dead, st0["clock"], region=g.region))
    assert again == props
