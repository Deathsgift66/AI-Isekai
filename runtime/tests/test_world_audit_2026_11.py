"""World-simulation audit fixes (2026-11): role mix, caught theft, watch demand clock, meals, coin supply, work, XP."""
import collections
import math

from runtime import llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def play(g, line):
    r = g.play(line)
    if r.kind == "confirm":
        r = g.play("yes")
    return r


def npc_roles(g):
    return collections.Counter(e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("status", "alive") == "alive")


# 1. roles keep their mix
def test_waiting_does_not_turn_the_town_into_stallholders():
    g = game("w5")
    before = npc_roles(g)
    play(g, "I go outside.")
    for _ in range(30):
        play(g, "I wait a day.")
    after = npc_roles(g)
    assert after["stallholder"] <= 3
    for civic in ("crier", "midwife", "sexton"):          # an attendant may still open a stall: test_conv_initiative pins one who does (seed in3)
        assert after[civic] >= before[civic], civic


def market(g):
    es = g.state["entities"]
    town = es[es[g.pc]["loc"]]
    town = es[town["parent"]] if town.get("parent") in es and es[town["parent"]].get("type") == "loc" else town
    return next(e for e in es.values() if e.get("type") == "loc" and e.get("parent") == town["id"] and e.get("kind") == "market")


def cases(g, deed=None):
    return [k for k, e in g.state["entities"].items() if e.get("kind") == "case" and e.get("suspect") == g.pc
            and (deed is None or e.get("deed") == deed)]


def steal_until_caught(g):
    for _ in range(25):
        n = g.state["seq"]
        play(g, "I steal coins from the stallholder.")
        if any(e["kind"] == "attempt" and e["payload"].get("outcome") == "failure" for e in g.store.events(n + 1)):
            return True
    return False


# 2. a theft caught in front of witnesses opens a watch case
def test_caught_theft_opens_a_watch_case():
    g = game("w2")
    play(g, "I go outside.")
    play(g, f"I go to {market(g)['name']}.")
    assert steal_until_caught(g)
    for _ in range(3):
        play(g, "I wait an hour.")
    assert cases(g, "theft"), "a witnessed, caught theft must open a case"


# 3. an unpaid watch demand lapses and comes back harsher: never frozen
def test_unpaid_watch_demand_escalates(monkeypatch):
    from runtime import referee as RF
    g = game("w2")
    play(g, "I go outside.")
    play(g, f"I go to {market(g)['name']}.")
    with monkeypatch.context() as m:              # the assaults land (the premise: enough violence for a warrant), whatever the seeded world
        m.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
        for ln in ("I punch the stallholder.", "I hit the stallholder with my fist.", "I attack the porter."):
            play(g, ln)
    for ln in ("I wait until evening.", "I go to the west gate."):
        play(g, ln)
    (case,) = cases(g)
    assert g.state["entities"][case]["stage"] == "confronted"
    first = g.state["entities"][case]["demand"]["fine"]
    fines = [first]
    for _ in range(6):
        play(g, "I wait 3 days.")
        d = g.state["entities"][case].get("demand") or {}
        if g.state["entities"][case]["stage"] == "confronted":
            fines.append(d["fine"])
    assert max(fines) > first, fines
    assert any(e["kind"] == "thread_update" and e["payload"].get("note") == "the demand went unpaid" for e in g.store.events(1))


# 4. one meal, one charge
def coin(g):
    return g.state["entities"][g.pc]["inventory"].get("copper", 0)


def test_buying_a_meal_then_eating_it_is_one_charge():
    g = game("w2")
    play(g, "I go outside.")
    inn = next(e for e in g.state["entities"].values() if e.get("kind") == "inn" and e.get("parent") == g.state["entities"][g.state["entities"][g.pc]["loc"]].get("id"))
    play(g, f"I go to {inn['name']}.")
    c0 = coin(g)
    play(g, "I buy a meal.")
    c1 = coin(g)
    assert c1 < c0
    play(g, "I eat the meal.")
    assert coin(g) == c1, "the meal bought is the meal eaten"
    play(g, "I drink my ale.")                       # nothing was bought: this is a fresh sale, never a free one


# 5. coin supply: an explicit trade balance, so the town's copper plateaus
def town_copper(g):
    return sum(e.get("inventory", {}).get("copper", 0) for e in g.state["entities"].values() if e.get("type") == "npc")


def copper_capacity(g):
    """The most copper the town can hold under the trade balance (rules/agendas.json `_trade_balance`). A trader's day
    adds at most I (each good they sell, its best day of sales at its own asking price, rules/world.json economy) and
    then spends rate r of the surplus above the cap, so the surplus settles at most at I(1 - r) / r: a trader holds at
    most max(start, cap + I(1 - r) / r). Nobody else earns off-screen, so their copper is counted as it starts."""
    from runtime import offscreen as O, world as W
    cap, r, hi = O.AG["trader_wealth_cap"], O.AG["surplus_spend_rate"], W.WR["economy"]["daily_sales"][1]
    total = 0
    for e in g.state["entities"].values():
        if e.get("type") != "npc":
            continue
        coin = e.get("inventory", {}).get("copper", 0)
        goods = O._sells(e.get("role"))
        inflow = sum(max(s * W.price({"inventory": {item: s}}, item) for s in range(1, hi + 1)) for item in goods)
        total += max(coin, cap + math.ceil(inflow * (1 - r) / r)) if goods else coin
    return total


def test_town_copper_plateaus_over_two_years():
    """Owner ruling 2026-11-22: the bound is the town's capacity under the trade balance, not a multiple of its start
    (a town that starts poor, as w3 does at 83 copper, fills to its traders' capacity and stays there)."""
    for seed in ("w3", "w6"):
        g = game(seed)
        play(g, "I go outside.")
        cap, seen = copper_capacity(g), []
        for _ in range(24):
            play(g, "I wait 30 days.")
            seen.append(town_copper(g))
        assert max(seen) <= cap, (seed, cap, seen)
        assert seen[-1] <= max(seen[:12]) * 1.1, (seed, seen)


# 6. a newcomer asking for work is given a real, recorded, payable job
def open_jobs(g):
    return [i for i in g.state["open_items"].values() if i["status"] == "open" and i["wording"].startswith("Bring ")]


def ask_around(g):
    """Ask each person here for work, saying yes to the first offer."""
    for p in list(g.world().present()):
        play(g, f'I ask the {p["role"]} "Is there any work going?"')
        play(g, "yes")
        if open_jobs(g):
            return open_jobs(g)[0]
    return None


def site_of(g, kind):
    es = g.state["entities"]
    town = es[es[g.pc]["loc"]]
    town = es[town["parent"]] if town.get("parent") in es and es[town["parent"]].get("type") == "loc" else town
    return next((e for e in es.values() if e.get("type") == "loc" and e.get("parent") == town["id"] and e.get("kind") == kind), None)


def find_job(g, days=15):
    """A newcomer asks at the inn and the market every few days; returns the first job offered."""
    for _ in range(days // 3 + 1):
        for kind in ("inn", "market"):
            site = site_of(g, kind)
            if site:
                play(g, f"I go to {site['name']}.")
                if (job := ask_around(g)):
                    return job
        play(g, "I wait 3 days.")
    return None


def test_a_newcomer_asking_for_work_gets_a_payable_job_on_most_seeds():
    got = 0
    for seed in [f"wk{i}" for i in range(8)]:
        g = game(seed)
        play(g, "I go outside.")
        if (job := find_job(g)):
            got += 1
            assert g.state["entities"][job["counterparty"]].get("inventory", {}).get("copper", 0) >= 2     # the wage is real and payable
    assert got >= 7, got


def test_the_job_can_be_done_and_pays():
    g = game("w2")
    play(g, "I go outside.")
    job = find_job(g)
    assert job
    from runtime import emergence as EMG
    qty, want, reward = EMG.terms(job)
    boss = g.state["entities"][job["counterparty"]]
    play(g, f"I go to {market(g)['name']}.")
    for _ in range(qty):
        play(g, f"I buy {want}.")
    before = coin(g)
    play(g, f"I go to {g.state['entities'][boss['loc']]['name']}.")
    play(g, f"I give the {boss['role']} {qty} {want}.")
    assert g.state["open_items"][job["id"]]["status"] != "open"
    assert coin(g) > before


# 7. an attempt that changes nothing teaches nothing
def test_a_no_effect_roll_gives_no_knack():
    g = game("w2")
    for ln in ("I pick the lock of the door.", "I pick the lock of the door.", "I take the keepsake from the room."):
        play(g, ln)
    assert not g.state["entities"][g.pc].get("skills", {}).get("other")
