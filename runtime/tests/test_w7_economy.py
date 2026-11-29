"""W7-R2 economy test harness validity (ECO-14, SPECW 10).

Each test below exists because a real economic protection was mutated away in the W7 audit and no test failed. Every
test says which mutation (ECO_findings.md, section 3) it kills. Oracles come from the event log and canon state, not
from the code under test. Where a test stages a situation with a crafted event it goes through project.apply, the
production projector, so the backstop itself is what is under test."""
import copy

import pytest

from runtime import emergence as EMG, home as HOME, lifecourse as LIFE, llm, narration as N, offscreen as OFF
from runtime import calendar as cal, project, turn, watch as W
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_p24_emergence import hurt
from runtime.tests.test_p39_watch import confronted
from runtime.tests.test_p40_offscreen import game as offgame, run as offrun, town


def game(seed="w7eco"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def role(g, r):
    return next(e for e in g.state["entities"].values() if e.get("role") == r)


def inv(g, eid, state=None):
    return dict(((state or g.state)["entities"][eid].get("inventory")) or {})


def raw_ev(state, kind, payload, changes, parts=(), t=None):
    """A crafted event in the stored shape, for the projector alone (what a buggy producer could emit)."""
    seq = state["seq"] + 1
    t = state["clock"] if t is None else t
    return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 999, "t_start": t, "t_end": t, "kind": kind,
            "participants": [{"id": i, "role": r} for i, r in parts],
            "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
            "visibility": "private", **project.stamp(), "recorded_at": "x", "summary": "crafted", "salience": 1, "payload": payload}


# ---------- M04: the projector's own discover budget (backstop behind the referee's weekly check) ----------

def test_projector_refuses_a_second_discovery_in_one_place_on_one_day():
    """Kills ECO M04 (projector discover budget removed)."""
    g = game()
    st, pc = g.state, g.pc
    here = st["entities"][pc]["loc"]
    c0 = inv(g, pc).get("copper", 0)

    def find(state, n, copper_before, t):
        return raw_ev(state, "discover", {"entity": pc, "itype": "copper", "qty": 1, "at": here},
                      [(pc, "inventory.copper", "inc", copper_before, copper_before + 1)], [(pc, "actor")], t=t)
    s1 = project.apply(st, find(st, 1, c0, st["clock"]))
    assert inv(g, pc, s1)["copper"] == c0 + 1                       # the first find of the day is allowed
    with pytest.raises(project.ProjectError) as ei:
        project.apply(s1, find(s1, 2, c0 + 1, st["clock"]))
    assert ei.value.reason == "discover_budget"
    s2 = project.apply(s1, find(s1, 3, c0 + 1, st["clock"] + 1440))  # control: the next day is a new budget
    assert inv(g, pc, s2)["copper"] == c0 + 2


# ---------- M07: no sale beyond the seller's stock ----------

def test_a_stall_sells_out_and_then_refuses_cleanly():
    """Kills ECO M07 (sale stock check removed). The seller's stock is run to zero through real purchases; the next
    request must be a refusal in the story, never an engine error, and stock never goes below zero."""
    g = game("p14")
    s = role(g, "stallholder")["id"]
    last = None
    for _ in range(12):
        last = g.play("buy bread")
        assert inv(g, s).get("bread", 0) >= 0
        if inv(g, s).get("bread", 0) == 0:
            break
    assert inv(g, s).get("bread", 0) == 0, "the stall should sell out within the PC's purse"
    # the PC still has coin for another loaf, so only the empty shelf can stop the sale
    pc_coin = inv(g, g.pc).get("copper", 0)
    n_before = len(g.store.events())
    last = g.play("buy bread")
    assert last.kind == "turn", (last.kind, last.text)
    assert "no bread left" in last.text
    assert inv(g, g.pc).get("copper", 0) == pc_coin and inv(g, s).get("bread", 0) == 0
    assert not [e for e in g.store.events(n_before + 1) if e["kind"] == "transfer"]


def test_sale_decision_is_sold_out_when_stock_is_short_not_when_it_is_enough():
    """Kills ECO M07 at the decision level, with a negative control (stock exactly enough sells)."""
    from runtime import psychology as PSY
    g = game()
    s = role(g, "stallholder")["id"]
    rich = copy.deepcopy(g.state)
    rich["entities"][g.pc]["inventory"]["copper"] = 500
    rich["entities"][s]["inventory"]["bread"] = 2
    short = PSY.decide(g.world(rich), s, "sell", "bread", 3)
    assert short.choice == "decline" and "no bread left" in short.say
    assert not short.events
    enough = PSY.decide(g.world(rich), s, "sell", "bread", 2)
    assert enough.choice != "decline" and enough.events


# ---------- M09: only what the stash holds can be taken out ----------

def _rented(g):
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"I would like to rent a room for the week."')
    g.play("yes")
    sid = HOME.stash_id(g.state, g.pc)
    assert sid, "the PC should have a room"
    return sid


def test_taking_out_more_than_the_stash_holds_moves_only_what_is_there():
    """Kills ECO M09 (stash quantity clamp removed): without it the transfer is for more than the stash holds and the
    projector rejects the turn as an engine error."""
    g = game("p36")
    g.play("buy 3 bread")
    sid = _rented(g)
    g.play("I put two bread away in my room")
    assert inv(g, sid).get("bread") == 2
    held = inv(g, g.pc).get("bread", 0)
    r = g.play("I take 5 bread from my room")
    assert r.kind == "turn", (r.kind, r.text)
    assert inv(g, sid).get("bread", 0) == 0 and inv(g, g.pc).get("bread", 0) == held + 2
    tr = [e for e in g.store.events() if e["kind"] == "transfer" and e["payload"].get("from") == sid]
    assert tr and tr[-1]["payload"]["qty"] == 2
    again = g.play("I take 5 bread from my room")                      # nothing left: a plain refusal, no change
    assert again.kind == "turn" and inv(g, g.pc).get("bread", 0) == held + 2


# ---------- M11: an economy event may touch only its own trader ----------

def test_an_economy_event_cannot_touch_anyone_elses_holdings():
    """Kills ECO M11 (economy_scope removed). Crafted through the projector: a trader's daily event that also takes the
    PC's coin is refused; the trader's own stock change is accepted (control)."""
    g = game()
    s = role(g, "stallholder")["id"]
    c_s, c_pc = inv(g, s)["copper"], inv(g, g.pc)["copper"]
    own = raw_ev(g.state, "economy", {"entity": s, "reason": "trade"}, [(s, "inventory.copper", "set", c_s, c_s + 1)])
    assert inv(g, s, project.apply(g.state, own))["copper"] == c_s + 1
    steal = raw_ev(g.state, "economy", {"entity": s, "reason": "trade"},
                   [(s, "inventory.copper", "set", c_s, c_s + 5), (g.pc, "inventory.copper", "set", c_pc, c_pc - 5)])
    with pytest.raises(project.ProjectError):
        project.apply(g.state, steal)
    other = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and k != s)
    c_o = inv(g, other).get("copper", 0)
    cross = raw_ev(g.state, "economy", {"entity": s, "reason": "trade"}, [(other, "inventory.copper", "set", c_o or None, c_o + 3)])
    with pytest.raises(project.ProjectError):
        project.apply(g.state, cross)


# ---------- M12: an errand pays once ----------

def test_an_errand_is_paid_once_and_a_later_delivery_pays_nothing():
    """Kills ECO M12 (errand lookup no longer limited to open errands): a second delivery of the same goods after the
    errand closed would fulfil it again, which the projector refuses as an engine error."""
    g = game()
    inn = role(g, "innkeeper")
    g.play("buy 2 herb")
    hurt(g, inn["id"])                                # a real blow (test_p24.hurt); CBT-02 is fixed, see test_w7_combat
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"Do you need anything?"')
    g.play('"Yes, I\'ll do it."')
    (e,) = [i for i in g.state["open_items"].values() if i["wording"].startswith("Bring ")]
    n0 = len(g.store.events())
    g.play("give 1 herb to the innkeeper")
    assert g.state["open_items"][e["id"]]["status"] == "fulfilled"
    first = [x for x in g.store.events(n0 + 1) if x["kind"] == "transfer" and "pays the PC" in x["summary"]]
    assert len(first) == 1
    coin = inv(g, g.pc).get("copper", 0)
    n1 = len(g.store.events())
    r = g.play("give 1 herb to the innkeeper")           # the same errand again: nothing is owed, nothing is paid
    assert r.kind == "turn", (r.kind, r.text)
    later = g.store.events(n1 + 1)
    assert not [x for x in later if x["kind"] in ("fulfil",) or "pays the PC" in x.get("summary", "")]
    assert inv(g, g.pc).get("copper", 0) == coin
    assert EMG.open_errand(g.state, g.pc, inn["id"]) is None


# ---------- M13: giving more than you hold ----------

def test_giving_more_than_you_hold_is_refused_and_changes_nothing():
    """Kills ECO M13 (give needs goods): without the check a negative holding is staged and the turn errors."""
    g = game()
    g.play("go to the inn")
    held = inv(g, g.pc).get("copper", 0)
    n0 = len(g.store.events())
    r = g.play(f"give {held + 30} copper to the innkeeper")
    assert r.kind == "turn", (r.kind, r.text)
    assert f"only {held} copper" in r.text
    assert inv(g, g.pc).get("copper", 0) == held
    assert not [e for e in g.store.events(n0 + 1) if e["kind"] == "transfer"]
    r2 = g.play("give 5 rope to the innkeeper")                       # goods the PC never had
    assert r2.kind == "turn" and "You have no rope." in r2.text      # goods none of: "no", not "only 0" (soak finding 2026-11-23)
    ok = g.play(f"give {held} copper to the innkeeper")               # control: exactly the purse is allowed
    assert inv(g, g.pc).get("copper", 0) == 0 and ok.kind == "turn"


# ---------- M17: succession moves the dead's coin, it does not copy it ----------

def test_succession_moves_coin_and_stock_to_the_heir_without_copying_them():
    """Kills ECO M17 (the dead keep their goods after inheritance): coin and stock would exist twice."""
    g = offgame("lc6")
    folk = OFF.townsfolk(g.state, g.region, town(g))
    sellers = [k for k in folk if OFF._sells(g.state["entities"][k].get("role"))]
    dead = sellers[0]
    heir = next(k for k in folk if k not in sellers[:1] and not OFF._sells(g.state["entities"][k].get("role")))
    d = cal.day(g.state["clock"])
    st = copy.deepcopy(g.state)
    home = st["entities"][dead].get("home_loc")
    st["entities"][dead] |= {"partner": heir, "routine": {"day": home, "night": home},
                             "illness": {"name": "a failing heart", "remedy": None, "onset": d - 40, "stage": "dying",
                                         "dying_since": d - 1, "treated_until": None, "routine_before": st["entities"][dead]["routine"]}}
    st["entities"][heir]["partner"] = dead
    before_dead = {k: v for k, v in st["entities"][dead]["inventory"].items() if not k.startswith("ITM-")}
    before_heir = dict(st["entities"][heir].get("inventory") or {})
    assert before_dead.get("copper", 0) > 0
    saved = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(b, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for b in saved]
    try:
        st2, props, _ = offrun(g, st, d, d + 1)
    finally:
        LIFE.LC["bands"] = saved
    assert st2["entities"][dead]["status"] == "dead" and any(p["kind"] == "succession" for p in props)
    left = {k: v for k, v in (st2["entities"][dead].get("inventory") or {}).items() if v and not k.startswith("ITM-")}
    assert left == {}, f"the dead still hold {left}"                                    # moved, not copied
    assert st2["entities"][heir]["inventory"].get("copper", 0) >= before_dead["copper"]   # and the heir has it


# ---------- M19: only a full fine closes the case ----------

def test_an_underpaid_fine_leaves_the_case_open_and_a_full_fine_closes_it():
    """Kills ECO M19 (any copper payment closes the fine)."""
    g = offgame_watch()
    case, m = confronted(g)
    fine = g.state["entities"][case]["demand"]["fine"]
    assert fine >= 2
    stage0 = g.state["entities"][case]["stage"]
    g.play(f"give {fine - 1} copper to {g.state['entities'][m]['name']}")
    assert g.state["entities"][case]["stage"] == stage0 != "fined"
    assert not [e for e in g.store.events() if e["kind"] == "sentence" and e["payload"].get("step") == "fined"]
    g.play(f"give 1 copper to {g.state['entities'][m]['name']}")      # still short of the whole fine in one payment
    assert g.state["entities"][case]["stage"] == stage0
    from runtime.tests.test_p39_watch import set_copper
    set_copper(g, fine)                                                # control: a whole fine in one hand-over closes it
    g.play(f"give {fine} copper to {g.state['entities'][m]['name']}")
    assert g.state["entities"][case]["stage"] == "fined"


def offgame_watch():
    from runtime.tests.test_p39_watch import game as wgame
    return wgame("w7fine")


@pytest.fixture(autouse=True)
def _watch_sure(monkeypatch):
    """As test_p39_watch: witnesses always report, the seeded mystery stays out of the way."""
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


# ---------- M20: a keepsake enters the pack once ----------

def test_the_projector_refuses_a_keepsake_added_twice():
    """Kills ECO M20 (keepsake must go from nothing to one)."""
    g = game()
    pc = g.pc
    kid = next(k for k in inv(g, pc) if k.startswith("ITM-"))
    dup = raw_ev(g.state, "keepsake", {"entity": pc, "item": kid}, [(pc, f"inventory.{kid}", "set", 1, 2)], [(pc, "target")])
    with pytest.raises(project.ProjectError) as ei:
        project.apply(g.state, dup)
    fresh = copy.deepcopy(g.state)
    del fresh["entities"][pc]["inventory"][kid]
    once = raw_ev(fresh, "keepsake", {"entity": pc, "item": kid}, [(pc, f"inventory.{kid}", "set", None, 1)], [(pc, "target")])
    assert inv(g, pc, project.apply(fresh, once))[kid] == 1             # control: the first entry is accepted
