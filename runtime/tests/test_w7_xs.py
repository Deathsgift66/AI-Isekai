"""W7-R2 cross-system tests: the XS mutation survivor (M6) and the corrected false-assurance tests (FA-1 to FA-5).

Principles (SPECW 10): every death here is a real one (a lifecourse death off-screen, or the PC's confirmed-risk death), never a
status copied into a state; oracles come from the event log and canon, not from the code under test. Where the correct
outcome needs a fix that is not merged yet the test is xfail(strict=True) with the finding ID and its owner, so it turns
into a failure (and must be un-marked) the moment the fix lands. Owners: A-category items W7-R1, B-category items R7-W."""

import pytest

from runtime import calendar as cal, home as HOME, lifecourse as LIFE, llm, narration as N, project
from runtime import referee as RF, turn, watch as W
from runtime.tests import test_p39_watch as P39
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.world import _settlement


# ----------------------------------------------------------------------------- shared harness (also used by test_w7_invariants)

def game(seed="xs1", first="go to the market"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    if first:
        g.play(first)
    return g


def town(g, st=None):
    st = st or g.state
    return _settlement(g.region, st["entities"][g.pc]["loc"])


def commit(g, build):
    """Commit events as a real turn (build(state, t, turn) -> (state, events)), as the phase-41 tests do."""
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


def promise(g, holder, cp, wording, due_t=None):
    oid = f"OI-{1 + max([int(k.split('-')[1]) for k in g.state['open_items']] or [0]):06d}"
    p = {"id": oid, "holder": holder, "counterparty": cp, "wording": wording}
    if due_t is not None:
        p["due_t"] = due_t
    raw1(g, "promise", p, parts=[(holder, "actor"), (cp, "target")])
    return oid


def give_copper(g, frm, to, qty):
    a = g.state["entities"][frm].get("inventory", {}).get("copper", 0)
    b = g.state["entities"][to].get("inventory", {}).get("copper")
    return raw1(g, "transfer", {"itype": "copper", "qty": qty, "from": frm, "to": to}, parts=[(frm, "actor"), (to, "target")],
                changes=[(frm, "inventory.copper", "inc", a, a - qty), (to, "inventory.copper", "inc", b, (b or 0) + qty)])


def loan(g, npc, qty, days):
    """What psychology.decide('lend') stages: coin to the PC, then a 'Repay N' promise with a due date."""
    give_copper(g, npc, g.pc, qty)
    return promise(g, g.pc, npc, f"Repay {qty} copper to {g.state['entities'][npc]['name']}.", g.state["clock"] + days * 1440)


def make_dying(g, k):
    """A committed life event: k is dying, so the next off-screen day may be their last."""
    d = cal.day(g.state["clock"])
    before = g.state["entities"][k].get("illness")
    ill = {"name": "a failing heart", "remedy": None, "onset": d - 60, "stage": "dying", "dying_since": d - 1, "treated_until": None}
    raw1(g, "life", {"entity": k, "step": "dying"}, parts=[(k, "actor")], changes=[(k, "illness", "set", before, ill)])


@pytest.fixture
def certain_death(monkeypatch):
    """Deterministic death for whoever is dying (the phase-41 tests use the same patch); nobody else falls ill."""
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, death_daily=1.0, recover_daily=0.0, onset_yearly=0.0) for x in LIFE.LC["bands"]])


@pytest.fixture
def no_onsets(monkeypatch):
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, onset_yearly=0.0) for x in LIFE.LC["bands"]])


@pytest.fixture(autouse=True)
def _watch_sure(monkeypatch):
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)


def wait_days(g, n):
    out = []
    while n > 0:
        step = min(3, n)
        out.append(g.play(f"wait {step} days"))
        n -= step
    return out


def kill_pc(g, monkeypatch, target_name):
    """The PC dies of a confirmed risk (the path test_p41 uses): 2 hp left, a punch with the dice fixed at the floor."""
    def frail(st, t, n):
        hp = st["entities"][g.pc]["hp"]
        st, e = g._raw(st, "damage", {"entity": g.pc, "amount": hp - 2, "source": "a fever"}, t, t, n, parts=[(g.pc, "target")],
                       changes=[(g.pc, "hp", "inc", hp, 2)])
        return st, [e]
    commit(g, frail)
    old = g.pc
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [1, 1])
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    for _ in range(3):
        g.play(f"I punch {target_name}")
        g.play("yes")
        if g.state["entities"][old].get("status") == "dead":
            break
    assert g.state["entities"][old].get("status") == "dead" and g.pc != old, "the PC should have died and passed to an heir"
    return old


def death_times(evs):
    return {e["payload"]["entity"]: e["t_start"] for e in evs if e["kind"] == "status_change" and e["payload"].get("to") == "dead"}


def acts_after_death(evs):
    """Oracle from the log alone: someone takes part as actor or witness, or learns, after the time of their death."""
    dt = death_times(evs)
    bad = []
    for e in evs:
        for p in e.get("participants", []):
            if p["id"] in dt and p["role"] in ("actor", "witness") and e["t_start"] > dt[p["id"]] and e["kind"] != "status_change":
                bad.append((e["seq"], e["kind"], p["id"], p["role"]))
        if e["kind"] == "learn" and e["payload"]["entity"] in dt and e["t_start"] > dt[e["payload"]["entity"]]:
            bad.append((e["seq"], "learn", e["payload"]["entity"], e["payload"].get("route")))
    return bad


def replay_ok(g):
    return project.records(project.replay(g.store.events())) == project.records(g.state)


def claims_about(st, who, deed=None):
    return {k: c for k, c in st.get("claims", {}).items() if c.get("about") == who and (deed is None or c.get("deed") == deed)}


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


# ----------------------------------------------------------------------------- FA-1: a lender who dies before the debt falls due

def _loan_then_lender_dies(g, certain=None):
    s = stall(g)
    oid = loan(g, s["id"], 10, days=6)
    make_dying(g, s["id"])
    wait_days(g, 2)                                            # the real off-screen death, through lifecourse
    assert g.state["entities"][s["id"]]["status"] == "dead"
    assert any(e["kind"] == "status_change" and e["payload"]["entity"] == s["id"] for e in g.store.events())
    return s, oid


def test_a_lender_who_dies_by_a_real_event_does_not_wedge_play(certain_death):
    """FA-1, the half that can pass today: the lender dies through lifecourse (a logged status_change, so replay and
    memory see it; the old test copied a state dict and logged nothing), and play, replay and the log stay consistent."""
    g = game()
    s, oid = _loan_then_lender_dies(g)
    for _ in range(4):
        r = g.play("wait a day")
        assert r.kind != "error", r.text
    assert g.state["open_items"][oid]["status"] != "open"
    assert g.play("wait a day").kind != "error"
    assert replay_ok(g)
    assert not [b for b in acts_after_death(g.store.events()) if b[2] == s["id"]]


# XS-03: fixed by owner decision D1 (batch I2): the debt passes to the lender's estate (test_d1_estate.py), so its marker is gone.
def test_a_debt_to_the_dead_is_not_blamed_on_the_pc(certain_death):
    """FA-1, the correct outcome (the old test accepted any non-open status, so it accepted 'broken'). Whether the debt is
    void or passes to an heir, the PC is not recorded as breaking a promise to a dead man and no wait is stopped for it."""
    g = game()
    s, oid = _loan_then_lender_dies(g)
    rs = wait_days(g, 6)
    bp = [e for e in g.store.events() if e["kind"] == "break_promise" and e["payload"]["item_id"] == oid]
    assert g.state["open_items"][oid]["status"] != "broken" and not bp
    assert not [r for r in rs if "promised" in r.text]
    assert not claims_about(g.state, g.pc, "default")


# ----------------------------------------------------------------------------- FA-2: a landlord who dies

def _rent_then_landlord_dies(g):
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"I would like to rent a room for the week."')
    g.play("yes")
    h = g.state["entities"][g.pc].get("home")
    assert h and h["status"] == "rented", "the PC should rent a room"
    land = h["landlord"]
    make_dying(g, land)
    g.play("go to the market")
    wait_days(g, 1)
    assert g.state["entities"][land]["status"] == "dead"
    return land


def test_a_landlord_who_dies_by_a_real_event_lets_the_room_lapse_and_play_goes_on(certain_death):
    """FA-2, the half that can pass today (the old test set status = 'dead' on a copied state): the lapse happens, play
    continues and the log replays."""
    g = game()
    land = _rent_then_landlord_dies(g)
    wait_days(g, 9)
    assert g.state["entities"][g.pc]["home"]["status"] == "lapsed"
    assert replay_ok(g)
    assert not [b for b in acts_after_death(g.store.events()) if b[2] == land]


def test_rent_that_nobody_alive_could_take_is_not_a_default_by_the_pc(certain_death):
    g = game()
    land = _rent_then_landlord_dies(g)
    heir = next((k for k, e in g.state["entities"].items() if e.get("heir_of") == land), None)
    keepers = [k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
               and e.get("role") in HOME.HM["landlord_roles"] and _settlement(g.region, e.get("home_loc") or e.get("loc") or "") == town(g)]
    wait_days(g, 9)
    d = claims_about(g.state, g.pc, "default")
    assert not (d and not keepers and not heir), [c["statement"] for c in d.values()]


# ----------------------------------------------------------------------------- FA-3 and FA-5: the heir

def _rented_and_in_debt(g):
    s = stall(g)
    oid = loan(g, s["id"], 10, days=6)
    g.play("go to the inn")
    g.play("talk to the innkeeper")
    g.play('"I would like to rent a room for the week."')
    g.play("yes")
    g.play("I put my keepsake away in my room")
    return s, oid


def test_the_heir_of_a_real_death_gets_purse_room_and_stash_and_the_old_pcs_cases_close(monkeypatch):
    """FA-5 and the half of FA-3 that holds: the heir inherits purse, room, stash; and the dead PC's open watch cases
    are dropped (kills XS mutation M6: heir_events keeps the old PC's cases open) while the heir starts with none."""
    g = game()
    s, oid = _rented_and_in_debt(g)
    sid = HOME.stash_id(g.state, g.pc)
    P39.crime(g, "damage", witnesses=P39.npcs(g, 2))
    g.play("wait 10 minutes")
    old = g.pc
    assert W.cases(g.state, old), "the old PC should have an open case"
    purse = g.state["entities"][old]["inventory"].get("copper", 0)
    kill_pc(g, monkeypatch, "the innkeeper")
    st = g.state
    assert st["entities"][g.pc]["heir_of"] == old
    # D1 (batch I2): the old assertion `== purse` let the heir keep coin the estate owed (XS-04); the 10-copper loan is paid first
    assert st["entities"][g.pc]["inventory"].get("copper", 0) == purse - 10
    assert st["open_items"][oid]["status"] == "settled_by_estate"
    assert st["entities"][sid]["stash_of"] == g.pc
    assert W.cases(st, old) == [] and W.cases(st, g.pc) == []                    # no open case for either
    assert any(st["entities"][k]["stage"] == "dropped" for k in W.cases(st, old, open_only=False))
    assert replay_ok(g)


# XS-04: fixed by owner decision D1 (batch I2): the dead PC's estate settles their obligations (test_d1_estate.py), so its marker is gone.
def test_a_dead_pcs_obligations_are_not_left_open_with_a_dead_holder(monkeypatch):
    """FA-3, the correct outcome: the heir test checked purse and stash and never open_items."""
    g = game()
    s, oid = _rented_and_in_debt(g)
    old = kill_pc(g, monkeypatch, "the innkeeper")
    zombie = {k: i for k, i in g.state["open_items"].items() if i["status"] == "open" and i["holder"] == old}
    assert not zombie, [(k, i["wording"]) for k, i in zombie.items()]


# ----------------------------------------------------------------------------- FA-4: level of detail crossed with consequences

def _far_town(g):
    from runtime import region as R
    here = town(g)
    near = sorted(R.neighbors(g.region, here), key=lambda x: x[1]["hours"]["foot"])[0][0]
    return near


# XS-08 fixed by D2 stage 1 (batch W1-CU, Game.sync before a deadline touches a far town): the strict xfail is removed
def test_nobody_acts_after_their_own_death_when_the_pc_was_away_from_their_town(certain_death):
    """FA-4: every off-screen equivalence test advanced one town in isolation; this crosses the level of detail with
    the debt/consequence system."""
    g = game()
    s = stall(g)
    loan(g, s["id"], 10, days=5)
    make_dying(g, s["id"])
    dest = _far_town(g)
    g.play(f"go to {g.state['entities'][dest]['name'] if dest in g.state['entities'] else dest}")
    assert town(g) != _settlement(g.region, g.state["entities"][s["id"]]["loc"])
    wait_days(g, 8)
    g.play(f"go to {g.state['entities'][s['loc']]['name']}")
    evs = g.store.events()
    assert s["id"] in death_times(evs), "the lender should have died in the catch-up"
    assert acts_after_death(evs) == []


# ----------------------------------------------------------------------------- XS-09: the dead do not heal

def test_a_dead_pcs_wounds_do_not_heal(monkeypatch):
    g = game("xs1")
    old = kill_pc(g, monkeypatch, g.world().present()[0]["name"].split()[0])
    wait_days(g, 12)
    evs = g.store.events()
    dt = death_times(evs)
    bad = [(e["seq"], e["kind"]) for e in evs if e["kind"] in ("heal", "condition") and e["payload"].get("entity") in dt
           and e["t_start"] > dt[e["payload"]["entity"]]]
    assert not bad and g.state["entities"][old].get("hp") in (0, None, g.state["entities"][old].get("hp"))
