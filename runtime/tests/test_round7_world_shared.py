"""Round 7 batch R7-W: the W7 world audit's Category B findings in Round 7-owned shared code.

XS-01/ECO-02, XS-13/ECO-01, XS-02 (debts and fines settled by payments), XS-06/QST-15 (the watch and the PC's own
mysteries), XS-15/SIM-03 and XS-14 (arrests and the cells), SIM-17 (the referee's pc_move), CBT-03 and CBT-05 (combat
messages), ECO-03 (the projector as a goods backstop, SEMANTICS 6), ECO-06 and ECO-05 (quantities and services), XS-07
(rent with nobody left to take it) and XS-17 (a bare "and" between two actions).

Every fixture is a real offline game driven through Game.play, with world setup committed as ordinary events applied by
project.apply (the phase-41 and XS harness pattern). Oracles come from the event log and canon state (transfer sums,
open-item status, claim deeds, move times, damage events), never from the function under test.
"""
import pytest

from runtime import consistency as CON, home as HOME, lifecourse as LIFE, mechanics as M, mystery as MYS, project
from runtime import referee as RF, region as R, speech as SP, turn, watch as WATCH
from runtime.intent import goods, split_compound
from runtime.tests.test_round6_a_answers import mk
from runtime.world import _settlement

DAY = 1440


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    from runtime import cost as COST, security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


# ---------------------------------------------------------------- harness (events through the real projector)

def game(seed="xs1", first="go to the market"):
    g = mk(seed)
    if first:
        g.play(first)
    return g


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="(staged)",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    return evs


def raw1(g, kind, payload, parts=(), changes=(), loc=None, summary="staged", minutes=0):
    out = {}

    def b(st, t, n):
        st, e = g._raw(st, kind, payload, t, t + minutes, n, parts=parts, changes=changes, loc=loc, summary=summary)
        out["e"] = e
        return st, [e]
    commit(g, b)
    return out["e"]


def transfer(g, frm, to, qty, why=None):
    a = g.state["entities"][frm].get("inventory", {}).get("copper", 0)
    b = g.state["entities"][to].get("inventory", {}).get("copper")
    p = {"itype": "copper", "qty": qty, "from": frm, "to": to} | ({"for": why} if why else {})
    return raw1(g, "transfer", p, parts=[(frm, "actor"), (to, "target")],
                changes=[(frm, "inventory.copper", "inc", a, a - qty), (to, "inventory.copper", "inc", b, (b or 0) + qty)])


def loan(g, npc, qty, days=6):
    """What psychology.decide('lend') and Game.stage commit: the coin to the PC, then a 'Repay N' promise with a due date."""
    transfer(g, npc, g.pc, qty)
    oid = f"OI-{1 + max([int(k.split('-')[1]) for k in g.state['open_items']] or [0]):06d}"
    raw1(g, "promise", {"id": oid, "holder": g.pc, "counterparty": npc, "wording": f"Repay {qty} copper to {g.state['entities'][npc]['name']}.",
                        "due_t": g.state["clock"] + days * DAY}, parts=[(npc, "actor"), (g.pc, "target")])
    return oid


def next_clm(st, k=0):
    return f"CLM-{1 + k + max([int(c.split('-')[1]) for c in st.get('claims', {})] or [0]):06d}"


def role(g, r):
    return next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("role") == r
                and e.get("status", "alive") == "alive")


def first(g, k):
    return g.state["entities"][k]["name"].split()[0]


def wait_days(g, n):
    while n > 0:
        g.play(f"wait {min(3, n)} days")
        n -= 3


def town(g):
    return _settlement(g.region, g.state["entities"][g.pc]["loc"])


def log(g, kind=None, since=0):
    return [e for e in g.store.events() if e["seq"] >= since and (kind is None or e["kind"] == kind)]


def paid(g, frm, to, since):
    """Oracle: copper handed from `frm` to `to` after event `since`, summed from the log."""
    return sum(e["payload"]["qty"] for e in log(g, "transfer") if e["seq"] > since and e["payload"].get("from") == frm
               and e["payload"].get("to") == to and e["payload"].get("itype") == "copper")


def default_claims(g):
    return [c for c in g.state.get("claims", {}).values() if c.get("about") == g.pc and c.get("deed") == "default"]


def head(g):
    return g.state["seq"]


# ================================================================ XS-01 / ECO-02: instalments repay a loan

def test_xs01_a_loan_repaid_in_instalments_closes_as_repaid_and_is_never_a_default():
    g = game()
    k = role(g, "stallholder")
    oid = loan(g, k, 10)
    s0 = g.state["open_items"][oid]["event_seq"]
    for _ in range(2):
        assert g.play(f"give 5 copper to {first(g, k)}").kind == "turn"
    assert paid(g, g.pc, k, s0) == 10                                     # oracle: the whole sum was handed back
    assert g.state["open_items"][oid]["status"] == "fulfilled"
    fulfils = [e for e in log(g, "fulfil") if e["payload"]["item_id"] == oid]
    assert len(fulfils) == 1 and fulfils[0]["seq"] > s0
    wait_days(g, 8)                                                       # well past the due date
    assert g.state["open_items"][oid]["status"] == "fulfilled"
    assert not [e for e in log(g, "break_promise") if e["payload"]["item_id"] == oid]
    assert not default_claims(g)


def test_xs01_the_overdue_sweep_counts_instalments_recorded_before_the_fix():
    """Two plain hand-overs committed as the old engine did (no fulfil): at the due date the sweep closes the debt as
    repaid, never as broken, and no default talk is drafted."""
    g = game()
    k = role(g, "stallholder")
    oid = loan(g, k, 10, days=1)
    transfer(g, g.pc, k, 6)
    transfer(g, g.pc, k, 4)
    assert g.state["open_items"][oid]["status"] == "open"
    wait_days(g, 2)
    assert g.state["open_items"][oid]["status"] == "fulfilled"
    assert not [e for e in log(g, "break_promise") if e["payload"]["item_id"] == oid]
    assert not default_claims(g)


def test_xs01_negative_control_a_part_payment_still_defaults_and_the_rest_stays_owed():
    g = game()
    k = role(g, "stallholder")
    oid = loan(g, k, 10, days=1)
    g.play(f"give 4 copper to {first(g, k)}")
    tr = [e for e in log(g, "transfer") if e["payload"].get("from") == g.pc and e["payload"].get("to") == k][-1]
    assert tr["payload"].get("for") == "debt"                              # a repayment, not a gift
    assert g.state["open_items"][oid]["status"] == "open"
    wait_days(g, 2)
    assert g.state["open_items"][oid]["status"] == "broken"
    assert default_claims(g)
    assert SP._debt_due(g.world(), k)[0] == 10 - paid(g, g.pc, k, g.state["open_items"][oid]["event_seq"])


# ================================================================ XS-02: two loans from one lender

def test_xs02_repaying_one_of_two_loans_leaves_the_other_owed():
    g = game()
    k = role(g, "stallholder")
    a, b = loan(g, k, 10, days=1), loan(g, k, 10, days=1)
    wait_days(g, 2)
    assert {g.state["open_items"][x]["status"] for x in (a, b)} == {"broken"}
    g.play(f"give 10 copper to {first(g, k)}")
    owed = sum(int(i["wording"].split()[1]) for i in g.state["open_items"].values() if i["holder"] == g.pc and i["counterparty"] == k)
    since = min(g.state["open_items"][x]["event_seq"] for x in (a, b))
    assert SP._debt_due(g.world(), k)[0] == owed - paid(g, g.pc, k, since) == 10


def test_xs02_one_payment_fulfils_only_the_debt_that_falls_due_first():
    g = game()
    k = role(g, "stallholder")
    late = loan(g, k, 10, days=5)
    soon = loan(g, k, 10, days=2)                                          # made later, falls due first
    n0 = head(g)
    g.play(f"give 20 copper to {first(g, k)}")
    fulfilled = [e["payload"]["item_id"] for e in log(g, "fulfil", n0 + 1)]
    assert fulfilled == [soon], fulfilled                                  # one payment settles one obligation
    assert g.state["open_items"][late]["status"] == "open"
    wait_days(g, 6)
    assert g.state["open_items"][late]["status"] == "broken"              # the other was never paid


# ================================================================ XS-13 / ECO-01: one hand-over, one obligation

def _watchman_creditor(g):
    st = g.state
    m = next(k for k, e in sorted(st["entities"].items()) if WATCH.is_watch(e) and _settlement(g.region, e.get("loc") or "") == town(g))
    oid = loan(g, m, 10, days=6)
    n = 1 + max(int(k.split("-")[1]) for k in st["entities"] if k.startswith("THR-"))
    case = f"THR-{n:06d}"
    raw1(g, "create_entity", {"entity": {"id": case, "type": "thread", "kind": "case", "name": "a case for the watch", "scope": "local",
                                         "stage": "confronted", "participants": [], "visibility": "private", "suspect": g.pc, "deed": "theft",
                                         "severity": 2, "town": town(g), "heat": 1, "clock": 0, "demand": {"step": "fine", "fine": 8, "by": m}}})
    g.play(f"go to {g.state['entities'][g.state['entities'][m]['loc']]['name']}")
    assert g.state["entities"][g.pc]["loc"] == g.state["entities"][m]["loc"]
    return m, oid, case


def test_xs13_one_payment_to_a_watchman_settles_the_fine_and_not_also_the_loan():
    g = game()
    m, oid, case = _watchman_creditor(g)
    c0, n0 = g.state["entities"][g.pc]["inventory"]["copper"], head(g)
    g.play(f"give 10 copper to {first(g, m)}")
    spent = c0 - g.state["entities"][g.pc]["inventory"]["copper"]
    settled = 8 * (g.state["entities"][case]["stage"] == "fined") + 10 * (g.state["open_items"][oid]["status"] == "fulfilled")
    assert spent >= settled and g.state["entities"][case]["stage"] == "fined"     # oracle: no coin counted twice
    assert g.state["open_items"][oid]["status"] == "open"
    tr = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == g.pc]
    assert len(tr) == 1 and tr[0]["payload"].get("for") == "fine" and tr[0]["visibility"] != "private"   # never relabelled a debt
    assert not [e for e in log(g, "faction", n0 + 1) if e["payload"].get("step") == "amends"]


def test_xs13_a_debt_repaid_to_a_faction_member_is_not_also_amends_to_the_faction():
    g = game()
    st = g.state
    k = next(p["id"] for p in g.world().present() if p.get("faction"))
    fid = st["entities"][k]["faction"]
    raw1(g, "faction", {"faction": fid, "step": "standing"}, changes=[(fid, "pc_standing", "set", st["entities"][fid].get("pc_standing"), -30)])
    oid = loan(g, k, 10)
    n0 = head(g)
    g.play(f"give 10 copper to {first(g, k)}")
    assert g.state["open_items"][oid]["status"] == "fulfilled"
    # the same coin is not also amends (word of the repayment may still warm the faction: its own "standing" step)
    assert "amends" not in [e["payload"]["step"] for e in log(g, "faction", n0 + 1)]
    n1 = head(g)
    g.play(f"give 3 copper to {first(g, k)}")                                 # control: a plain gift with nothing owed is
    assert "amends" in [e["payload"]["step"] for e in log(g, "faction", n1 + 1)]   # amends, as phase 43 says


def test_eco01_naming_the_loan_repays_the_loan_and_the_fine_stands():
    g = game()
    m, oid, case = _watchman_creditor(g)
    n0 = head(g)
    g.play(f"repay 10 copper to {first(g, m)}")
    assert g.state["open_items"][oid]["status"] == "fulfilled"
    assert g.state["entities"][case]["stage"] == "confronted"
    tr = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == g.pc]
    assert len(tr) == 1 and tr[0]["payload"].get("for") == "debt"


def test_eco01_a_fine_paid_short_is_not_taken_and_the_case_stays_open():
    g = game()
    m, oid, case = _watchman_creditor(g)
    c0, n0 = g.state["entities"][g.pc]["inventory"]["copper"], head(g)
    g.play(f"pay 5 copper to {first(g, m)} for the fine")
    assert g.state["entities"][case]["stage"] == "confronted"
    assert g.state["entities"][g.pc]["inventory"]["copper"] == c0           # nothing changed hands
    assert not [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == g.pc]


# ================================================================ XS-06 / QST-15: the watch and the PC's burglary

def _burgled(g, monkeypatch):
    g.play("go to the inn")
    g.play("rent a room from the innkeeper")
    g.play("yes")
    g.play("put the keepsake away in my room")
    keep = next(k for k, e in g.state["entities"].items() if e.get("keepsake"))
    sid = HOME.stash_id(g.state, g.pc)
    assert g.state["entities"][sid]["inventory"].get(keep) == 1
    monkeypatch.setitem(HOME.HM, "burglary_daily", 1.0)
    g.play("go to the market")
    g.play("wait 1 day")
    tid = next(k for k, e in g.state["entities"].items() if e.get("type") == "thread" and e.get("kind") == "mystery"
               and e.get("participants") == [g.pc])
    thief = g.state["claims"][MYS.clues(g.state, tid)["truth"]]["about"]
    assert g.state["entities"][thief]["inventory"].get(keep) == 1
    return keep, tid, thief


def test_xs06_an_arrest_for_another_crime_leaves_the_pcs_burglary_open_and_accusable(monkeypatch):
    g = game()
    keep, tid, thief = _burgled(g, monkeypatch)
    st = g.state
    m = WATCH.members(st, g.region, town(g))[0]
    cid = next_clm(st)
    raw1(g, "claim", {"id": cid, "statement": f"{st['entities'][thief]['name']} lifted a purse at the market", "truth": "true",
                      "sensitivity": "local", "about": thief, "kind": "incident", "deed": "theft",
                      "origin": {"place": st["entities"][g.pc]["loc"], "t": st["clock"]}})
    raw1(g, "learn", {"entity": m, "claim_id": cid, "route": "witnessed"}, parts=[(m, "actor")])
    n0 = head(g)
    g.play("wait 1 hour")
    st = g.state
    assert (st["entities"][thief].get("jailed_until") or 0) > st["clock"]                # the arrest happened
    assert not [e for e in log(g, "thread_update", n0 + 1) if e["payload"]["thread"] == tid]
    assert st["entities"][tid]["stage"] == "open" and tid in MYS.open_mysteries(st)
    assert st["entities"][thief]["inventory"].get(keep) == 1                            # nothing moved without an event
    # the PC can still pursue it: holding the clues, an accusation of the jailed thief solves it and brings it back
    for role_ in ("witness", "motive"):
        raw1(g, "learn", {"entity": g.pc, "claim_id": MYS.clues(g.state, tid)[role_], "route": "witnessed"}, parts=[(g.pc, "actor")])
    listener = next(p["id"] for p in g.world().present())
    n1 = head(g)
    g.play(f'say "{g.state["entities"][thief]["name"]} stole it" to {first(g, listener)}')
    assert [e["payload"]["stage"] for e in log(g, "thread_update", n1 + 1) if e["payload"]["thread"] == tid] == ["solved"]
    back = [e for e in log(g, "transfer", n1 + 1) if e["payload"].get("item") == keep]
    assert len(back) == 1 and back[0]["payload"]["from"] == thief and back[0]["payload"]["to"] == g.pc


def test_xs06_an_arrest_for_the_burglary_itself_returns_the_stolen_thing(monkeypatch):
    g = game()
    keep, tid, thief = _burgled(g, monkeypatch)
    st = g.state
    m = WATCH.members(st, g.region, town(g))[0]
    # the watch has the theft itself on record (a crime claim about the thief) and holds the burglary's own clue
    cid = next_clm(st)
    raw1(g, "claim", {"id": cid, "statement": f"{st['entities'][thief]['name']} took something from a room at the inn", "truth": "true",
                      "sensitivity": "local", "about": thief, "kind": "incident", "deed": "theft",
                      "origin": {"place": st["entities"][tid]["site"], "t": st["clock"]}})
    raw1(g, "learn", {"entity": m, "claim_id": cid, "route": "told_by"}, parts=[(m, "actor")])
    raw1(g, "learn", {"entity": m, "claim_id": MYS.clues(g.state, tid)["witness"], "route": "told_by"}, parts=[(m, "actor")])
    n0 = head(g)
    for _ in range(3):
        g.play("wait 3 hours")
        if g.state["entities"][tid]["stage"] != "open":
            break
    st = g.state
    assert st["entities"][tid]["stage"] == "solved_by_watch"
    back = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("item") == keep]
    assert len(back) == 1 and back[0]["payload"]["from"] == thief and back[0]["payload"]["to"] == g.pc
    assert st["entities"][g.pc]["inventory"].get(keep) == 1 and not st["entities"][thief]["inventory"].get(keep)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


# ================================================================ XS-15 / SIM-03, XS-14: arrests and the cells

def test_xs15_a_towns_watch_arrests_only_people_in_its_own_town():
    g = game()
    home_t = town(g)
    g.play("go to Enwick")
    enw = town(g)
    st = g.state
    far = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and _settlement(g.region, e.get("loc") or "") == enw
               and e.get("status", "alive") == "alive" and not WATCH.is_watch(e))
    g.play(f"go to {st['entities'][home_t]['name']}")
    st = g.state
    m = WATCH.members(st, g.region, home_t)[0]
    cid = next_clm(st)
    raw1(g, "claim", {"id": cid, "statement": f"{st['entities'][far]['name']} cut a purse at the gate", "truth": "true", "sensitivity": "local",
                      "about": far, "kind": "incident", "deed": "theft",
                      "origin": {"place": WATCH.watch_house(st, g.region, home_t), "t": st["clock"] - 600}})
    raw1(g, "learn", {"entity": m, "claim_id": cid, "route": "witnessed"}, parts=[(m, "actor")])
    n0 = head(g)
    g.play("wait 1 hour")
    for e in log(g, "move", n0 + 1):                                         # oracle: road times between towns
        if e["payload"]["entity"] != far:
            continue
        a, b = _settlement(g.region, e["payload"]["from"]), _settlement(g.region, e["payload"]["to"])
        assert a == b or e["t_end"] - e["t_start"] >= R.travel_minutes(g.region, a, b, "foot")
    st = g.state
    assert _settlement(g.region, st["entities"][far]["loc"]) == enw
    assert not st["entities"][far].get("jailed_until")
    case = next(k for k in WATCH.cases(st, far) if st["entities"][k].get("town") == home_t)
    assert st["entities"][case]["stage"] == "warrant"                          # it stands until they come


def test_xs15_negative_control_someone_in_town_is_still_arrested():
    g = game()
    st = g.state
    m = WATCH.members(st, g.region, town(g))[0]
    s = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and _settlement(g.region, e.get("loc") or "") == town(g)
             and not WATCH.is_watch(e) and e.get("status", "alive") == "alive")
    cid = next_clm(st)
    raw1(g, "claim", {"id": cid, "statement": f"{st['entities'][s]['name']} lifted a purse", "truth": "true", "sensitivity": "local",
                      "about": s, "kind": "incident", "deed": "theft", "origin": {"place": st["entities"][g.pc]["loc"], "t": st["clock"]}})
    raw1(g, "learn", {"entity": m, "claim_id": cid, "route": "witnessed"}, parts=[(m, "actor")])
    g.play("wait 1 hour")
    assert (g.state["entities"][s].get("jailed_until") or 0) > g.state["clock"]


def test_xs14_nobody_in_the_cells_burgles_the_pcs_room(monkeypatch):
    from runtime import offscreen as OFF
    from runtime.personality import traits
    g = game()
    g.play("go to the inn")
    g.play("rent a room from the innkeeper")
    g.play("yes")
    sid = HOME.stash_id(g.state, g.pc)
    g.play("go to the market")
    g.play("buy 2 bread")
    st = g.state
    folk = [k for k in OFF.townsfolk(st, g.region, town(g)) if k != st["entities"][g.pc]["home"]["landlord"]]
    thief = min(folk, key=lambda k: (traits(st["entities"][k], g.seed).get("honesty", 0), k))   # the one home_life would pick
    m = WATCH.members(st, g.region, town(g))[0]
    cid = next_clm(st)
    raw1(g, "claim", {"id": cid, "statement": f"{st['entities'][thief]['name']} lifted a purse", "truth": "true", "sensitivity": "local",
                      "about": thief, "kind": "incident", "deed": "theft", "origin": {"place": st["entities"][g.pc]["loc"], "t": st["clock"]}})
    raw1(g, "learn", {"entity": m, "claim_id": cid, "route": "witnessed"}, parts=[(m, "actor")])
    g.play("wait 1 hour")
    assert (g.state["entities"][thief].get("jailed_until") or 0) > g.state["clock"] + DAY
    g.play("go to the inn")
    g.play("put the bread away in my room")
    assert g.state["entities"][sid]["inventory"].get("bread")
    monkeypatch.setitem(HOME.HM, "burglary_daily", 1.0)
    g.play("go to the market")
    n0 = head(g)
    g.play("wait 1 day")
    takes = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == sid]
    assert takes, "the room is burgled (control: the rate is certain)"
    for e in takes:                                                          # oracle: the taker's jail term at that time
        assert e["payload"]["to"] != thief
        assert (g.state["entities"][e["payload"]["to"]].get("jailed_until") or 0) <= e["t_start"]


# ================================================================ SIM-17: the referee's pc_move is a walk's way in

def test_sim17_a_referee_pc_move_needs_the_same_way_in_as_a_walk():
    g = game()
    w = g.world()
    here = w.ent(g.pc)["loc"]
    sites = [s["id"] for s in R.settlement_of(g.region, here)["sites"] if s["id"] != here and s["id"] in g.state["entities"]]
    later = w.now + 5
    shut = [s for s in sites if not CON.entry(g.state, g.pc, g.state["entities"][s] | {"id": s}, later)[0]]
    open_ = [s for s in sites if CON.entry(g.state, g.pc, g.state["entities"][s] | {"id": s}, later)[0]]
    if not shut:
        pytest.skip("no closed site in this town at this hour")
    evs, dropped = RF.compile_effects(w, [{"type": "pc_move", "to": shut[0]}], None)
    assert not [e for e in evs if e["kind"] == "move"] and dropped and dropped[0].startswith("pc_move:")
    walk = g.play(f"go to {g.state['entities'][shut[0]]['name']}")          # control: the same place on foot is refused too
    assert g.state["entities"][g.pc]["loc"] == here, walk.text
    evs, dropped = RF.compile_effects(g.world(), [{"type": "pc_move", "to": open_[0]}], None)
    assert [e["payload"]["to"] for e in evs if e["kind"] == "move"] == [open_[0]] and not dropped


def test_sim17_a_curfew_keeps_the_referee_from_moving_the_pc(monkeypatch):
    from runtime import factions as FAC
    g = game()
    w = g.world()
    here = w.ent(g.pc)["loc"]
    site = next(s["id"] for s in R.settlement_of(g.region, here)["sites"] if s["id"] != here and s["id"] in g.state["entities"]
                and CON.entry(g.state, g.pc, g.state["entities"][s["id"]] | {"id": s["id"]}, w.now + 5)[0])
    kind = g.state["entities"][site].get("kind")
    curfew = [{"id": "curfew", "parts": ["morning", "midday", "afternoon", "evening", "night", "dawn", "dusk"], "exempt_kinds": []}]
    monkeypatch.setattr(FAC, "laws", lambda st, t, at: curfew if t == g.state["entities"][site].get("parent") else [])
    assert not CON.entry(g.state, g.pc, g.state["entities"][site] | {"id": site}, w.now + 5)[0], kind
    evs, dropped = RF.compile_effects(w, [{"type": "pc_move", "to": site}], None)
    assert not [e for e in evs if e["kind"] == "move"] and "curfew" in dropped[0]


# ================================================================ CBT-03 / CBT-05: what an attack says

def test_cbt03_the_attack_confirmation_states_the_risk_of_death(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)      # the shipped default (conftest turns it off)
    g = game()
    r = g.play("I attack the stallholder")
    assert r.kind == "confirm"
    hp = g.state["entities"][g.pc]["hp"]
    assert "struck back" in r.text and f"you have {hp}" in r.text and "die" in r.text and "heir" in r.text, r.text


def test_cbt03_at_low_hp_it_says_a_failed_swing_can_kill_and_gentle_mortality_says_it_cannot(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)      # the shipped default (conftest turns it off)
    g = game()
    hp = g.state["entities"][g.pc]["hp"]
    raw1(g, "damage", {"entity": g.pc, "amount": hp - 2, "source": "a fever"}, parts=[(g.pc, "target")],
         changes=[(g.pc, "hp", "inc", hp, 2)])
    r = g.play("I attack the stallholder")
    assert r.kind == "confirm" and "can kill you now" in r.text and "you have 2" in r.text, r.text
    g.play("look")
    g.play("/mortality gentle")
    assert g.mortality() == "gentle"
    r = g.play("I attack the stallholder")
    assert r.kind == "confirm" and "cannot kill you" in r.text, r.text


def test_cbt03_a_non_violent_confirmation_keeps_the_plain_question(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)      # the shipped default (conftest turns it off)
    g = game()
    r = g.play("I steal bread from the stallholder")
    assert r.kind == "confirm" and "struck back" not in r.text, r.text


def _hit(g, monkeypatch, npc_hp):
    k = role(g, "stallholder")
    hp = g.state["entities"][k]["hp"]
    if hp != npc_hp:
        raw1(g, "damage", {"entity": k, "amount": hp - npc_hp, "source": "an old wound"}, parts=[(k, "target")],
             changes=[(k, "hp", "inc", hp, npc_hp)])
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])     # a clean success: the "blow lands" band
    n0 = head(g)
    r = g.play("I attack the stallholder")
    if r.kind == "confirm":
        r = g.play("yes")
    return k, r, [e for e in log(g, "damage", n0 + 1) if e["payload"]["entity"] == k]


def test_cbt05_at_the_hp_floor_no_beat_says_the_blow_lands(monkeypatch):
    """The floor still holds the PC and harm outside a fight; since 2026-11-22 a PC's own blow can fell someone (test_e4_lethal_blows),
    so the floor's narration is checked with that one deliberate change turned off by its named switch, as test_effects_e0 does."""
    from runtime import effects as FX
    monkeypatch.setattr(FX, "FELL_NPCS", False)
    g = game()
    k, r, dmg = _hit(g, monkeypatch, 1)
    assert not dmg and g.state["entities"][k]["hp"] == 1                     # oracle: no harm was done
    beats = g.store.get_meta("last_contract")["contract"]["beats"]
    text = " ".join(b["fact"] + " " + b.get("plain", "") for b in beats).lower() + " " + r.text.lower()
    assert "blow lands" not in text and "reels" not in text, text
    assert "no further harm" in text


def test_cbt05_with_lethal_blows_a_blow_at_one_hp_brings_them_down_and_says_so(monkeypatch):
    g = game()
    k, r, dmg = _hit(g, monkeypatch, 1)
    assert dmg and g.state["entities"][k]["hp"] == 0 and g.state["entities"][k].get("status", "alive") == "alive"
    assert "goes down" in r.text.lower(), r.text


def test_cbt05_negative_control_a_blow_that_harms_still_lands(monkeypatch):
    g = game()
    k, r, dmg = _hit(g, monkeypatch, 6)
    assert dmg and dmg[0]["payload"]["amount"] == 2
    assert "blow lands" in " ".join(b["fact"] for b in g.store.get_meta("last_contract")["contract"]["beats"]).lower()


# ================================================================ ECO-03: the projector is a goods backstop

def _crafted(g, semantics):
    S, pc = g.state, g.pc
    kid = next(k for k, v in S["entities"][pc]["inventory"].items() if k.startswith("ITM-"))
    stall = role(g, "stallholder")
    other = next(k for k, e in sorted(S["entities"].items()) if e.get("type") == "npc" and k != stall)
    t, pcc = S["clock"], S["entities"][pc]["inventory"].get("copper")

    def ev(kind, payload, changes, parts=()):
        seq = S["seq"] + 1
        return {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 999, "t_start": t, "t_end": t, "kind": kind,
                "participants": [{"id": i, "role": r} for i, r in parts],
                "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": "private",
                "rules_version": project.rules_version(), "semantics": semantics, "recorded_at": "x", "summary": "crafted",
                "salience": 1, "payload": payload}
    return kid, {
        "economy mints coin": ev("economy", {"entity": stall, "reason": "x"},
                                 [(stall, "inventory.copper", "set", S["entities"][stall]["inventory"].get("copper"), 10 ** 9)]),
        "economy gives a trader the keepsake": ev("economy", {"entity": stall, "reason": "x"}, [(stall, f"inventory.{kid}", "set", None, 1)]),
        "discover adds goods on the side": ev("discover", {"entity": pc, "itype": "copper", "qty": 2, "at": S["entities"][pc]["loc"]},
                                              [(pc, "inventory.copper", "inc", pcc, pcc + 2), (pc, "inventory.bread", "inc", None, 99)], [(pc, "actor")]),
        "progress adds coin": ev("progress", {"entity": pc, "skill": "persuade", "delta": 1},
                                 [(pc, "skills.persuade", "inc", None, 1), (pc, "practiced_at.persuade", "set", None, t),
                                  (pc, "inventory.copper", "inc", pcc, pcc + 500)]),
        "a wish duplicates the keepsake": ev("life", {"entity": other, "step": "wish"}, [(other, f"inventory.{kid}", "set", None, 1)], [(other, "actor")]),
        "a new person holds the keepsake": ev("create_entity", {"entity": {"id": "NPC-999999", "type": "npc", "name": "Dup",
                                                                          "loc": S["entities"][pc]["loc"], "status": "alive", "inventory": {kid: 1}}}, []),
        "status_change takes coin": ev("status_change", {"entity": other, "from": "alive", "to": "alive"},
                                       [(other, "status", "set", S["entities"][other].get("status"), "alive"), (pc, "inventory.copper", "inc", pcc, pcc - 5)]),
    }


def test_eco03_the_projector_refuses_every_crafted_conservation_break():
    g = game()
    kid, cases = _crafted(g, project.SEMANTICS)
    for name, e in cases.items():
        with pytest.raises(project.ProjectError):
            project.apply(g.state, e)
            pytest.fail(f"accepted: {name}")
    holders = [k for k, x in g.state["entities"].items() if (x.get("inventory") or {}).get(kid)]
    assert holders == [g.pc]


def test_eco03_events_recorded_before_semantics_6_project_as_they_did():
    """The backstop is gated on the event's stamp: a stream recorded under SEMANTICS 5 replays unchanged."""
    g = game()
    _, cases = _crafted(g, 5)
    for name in ("progress adds coin", "discover adds goods on the side", "economy mints coin", "status_change takes coin"):
        project.apply(g.state, cases[name])                                  # accepted, as it was when it was recorded
    assert project.SEMANTICS == project.BACKSTOP_SEMANTICS == 6


def test_eco03_legitimate_goods_paths_pass_the_backstop(monkeypatch):
    """Buying, giving, storing, a burglary and its return all stage events the backstop accepts (and replay equals live)."""
    g = game()
    k = role(g, "stallholder")
    g.play("buy 2 bread")
    g.play(f"give 1 bread to {first(g, k)}")
    keep, tid, thief = _burgled(g, monkeypatch)
    assert all(e.get("semantics") == 6 for e in g.store.events() if e["seq"] > 0 and e.get("turn", 0) > 0)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


# ================================================================ ECO-06 / ECO-05: quantities and services

@pytest.mark.parametrize("text,want", [("buy bread for 3 copper", ("bread", 1)), ("buy 3 bread for 6 copper", ("bread", 3)),
                                       ("buy two loaves at 2 copper each", ("bread", 2)), ("buy 5 ales", ("ale", 5)),
                                       ("buy 2 meals", ("meal", 2)), ("buy a loaf of bread for 2 coins", ("bread", 1)),
                                       ("buy herbs from the stallholder, 2 please", ("herb", 2)), ("buy torches", ("torch", 1))])
def test_eco06_a_price_phrase_is_never_the_quantity(text, want):
    assert goods(text) == want


def test_eco06_buying_bread_for_a_price_buys_one_loaf():
    g = game()
    k = role(g, "stallholder")
    n0 = head(g)
    g.play("buy bread for 3 copper")
    got = [e["payload"]["qty"] for e in log(g, "transfer", n0 + 1) if e["payload"].get("itype") == "bread" and e["payload"]["to"] == g.pc]
    assert got == [1]
    g.play(f"buy 2 bread from {first(g, k)} for 4 copper")
    got = [e["payload"]["qty"] for e in log(g, "transfer", n0 + 1) if e["payload"].get("itype") == "bread" and e["payload"]["to"] == g.pc]
    assert got == [1, 2]


def _at_inn(g):
    inn = role(g, "innkeeper")
    g.play(f"go to {g.state['entities'][g.state['entities'][inn]['loc']]['name']}")
    assert g.state["entities"][g.pc]["loc"] == g.state["entities"][inn]["loc"]
    return inn


def test_eco05_buying_a_room_takes_no_coin_and_points_to_renting():
    g = game()
    _at_inn(g)
    c0, n0 = g.state["entities"][g.pc]["inventory"]["copper"], head(g)
    r = g.play("buy a room")
    assert g.state["entities"][g.pc]["inventory"]["copper"] == c0 and not log(g, "transfer", n0 + 1)
    assert not g.state["entities"][g.pc].get("home") and "rent" in r.text.lower()


def test_eco05_an_ale_or_a_meal_bought_is_drunk_or_eaten_there():
    g = game()
    inn = _at_inn(g)
    for text, item, verb in (("buy 5 ales", "ale", "drinks"), ("buy a meal", "meal", "eats")):
        n0 = head(g)
        g.play(text)
        pay = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == g.pc]
        assert len(pay) == 1 and pay[0]["payload"]["for"] == item and pay[0]["payload"]["to"] == inn
        fact = g.store.get_meta("last_contract")["contract"]["beats"][0]["fact"]
        assert f"the PC {verb}" in fact, fact


def test_eco05_work_on_nothing_is_not_bought():
    """A smith (created by an event where the PC stands) offers a horseshoe and repairs as services: with nothing of the
    PC's to shoe or mend, neither is bought and no coin moves. Arrows, which are goods, still sell (control)."""
    g = game()
    here = g.state["entities"][g.pc]["loc"]
    smith = f"NPC-{1 + max(int(k.split('-')[1]) for k in g.state['entities'] if k.startswith('NPC-')):06d}"
    raw1(g, "create_entity", {"entity": {"id": smith, "type": "npc", "name": "Hob Anvil", "short": "Hob", "role": "smith", "pronoun": "he",
                                         "loc": here, "home_loc": here, "status": "alive", "hp": 10, "hp_max": 10,
                                         "inventory": {"copper": 5, "arrow": 6}}})
    for text in ("buy a horseshoe from Hob", "buy a repair from Hob"):
        c0, n0 = g.state["entities"][g.pc]["inventory"]["copper"], head(g)
        g.play(text)
        assert g.state["entities"][g.pc]["inventory"]["copper"] == c0 and not log(g, "transfer", n0 + 1), text
    n0 = head(g)
    g.play("buy 2 arrows from Hob")
    assert [e["payload"]["qty"] for e in log(g, "transfer", n0 + 1) if e["payload"].get("itype") == "arrow"] == [2]


# ================================================================ XS-07: rent with nobody left to take it

def _dead_landlord(g, monkeypatch, heirless=True):
    g.play("go to the inn")
    g.play("rent a room from the innkeeper")
    g.play("yes")
    h = g.state["entities"][g.pc]["home"]
    landlord = h["landlord"]
    d = g.state["clock"] // DAY
    ill = {"name": "a failing heart", "remedy": None, "onset": d - 60, "stage": "dying", "dying_since": d - 1, "treated_until": None}
    raw1(g, "life", {"entity": landlord, "step": "dying"}, parts=[(landlord, "actor")],
         changes=[(landlord, "illness", "set", g.state["entities"][landlord].get("illness"), ill)])
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])
    g.play("go to the market")
    g.play("wait 1 day")
    return landlord


def test_xs07_with_the_landlord_dead_and_no_heir_the_room_closes_without_a_default(monkeypatch):
    g = game()
    landlord = _dead_landlord(g, monkeypatch)
    st = g.state
    assert st["entities"][landlord]["status"] == "dead"
    if any(e.get("heir_of") == landlord and e.get("status", "alive") == "alive" for e in st["entities"].values()):
        pytest.skip("the landlord left an heir in this campaign")
    wait_days(g, 10)
    lapse = [e for e in log(g, "tenancy") if e["payload"]["status"] == "lapsed"]
    assert lapse and g.state["entities"][g.pc]["home"]["status"] == "lapsed"
    assert not default_claims(g)                                             # oracle: nothing said of the PC


def test_xs07_negative_control_a_living_landlord_still_records_the_default():
    g = game()
    g.play("go to the inn")
    g.play("rent a room from the innkeeper")
    g.play("yes")
    g.play("go to the market")
    wait_days(g, 12)
    assert [e for e in log(g, "tenancy") if e["payload"]["status"] == "lapsed"]
    assert default_claims(g)


# ================================================================ XS-17: "X and Y" never claims a Y that did not run

def test_xs17_a_bare_and_runs_the_give_or_leaves_it_and_never_echoes_it_unrun():
    g = game()
    c0, n0 = g.state["entities"][g.pc]["inventory"]["copper"], head(g)
    inn = role(g, "innkeeper")
    r = g.play(f"go to the inn and give 1 copper to {first(g, inn)}")
    gave = [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("from") == g.pc]
    assert ("give 1 copper" in r.text.lower()) == bool(gave), r.text
    assert gave and g.state["entities"][g.pc]["inventory"]["copper"] == c0 - 1


def test_xs17_a_second_action_that_cannot_run_with_the_first_is_left_to_the_player():
    g = game()
    g.play("go to the inn")
    n0 = head(g)
    r = g.play("go to the market and buy bread")
    assert not [e for e in log(g, "transfer", n0 + 1) if e["payload"].get("itype") == "bread"]
    assert "Not yet done: buy bread" in r.text and "buy bread" not in r.text.split("Not yet done")[0].lower(), r.text


@pytest.mark.parametrize("text", ["buy bread and ale", "talk to her and ask about the mill", "go to the Hart and Hound",
                                  "look at the wall and the gate", "sit and rest", "I nod and smile"])
def test_xs17_and_inside_one_action_is_not_split(text):
    assert split_compound(text) == [text]
