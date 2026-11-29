"""Integration of W7 with Round 7: the cross-team patches W7-R1 and R7-W proposed for each other's files (W7-R1 record,
"Shared or other-owner items"; R7-W record section 2, remaining risk). Each test was written failing first against the
merged tree; oracles come from the event log and canon state.

- SIM-12 (B half): the dead are not bystanders to a theft (turn.unnoticed thefts) and are not the pronoun focus (turn._focus).
- SIM-12 (A half, inspection): /inspect offers nothing to do with a dead person (no "buy from them" from a dead trader).
- R7-W risk: the PC's true report of the burglary of their own room was recorded as false, so the watch could charge the PC
  with a false report. The world's record of a theft includes the hidden truth of a mystery (every mystery is a theft).
CBT-02b (the remedy heals a seeded NPC who carries no hp_max) is tested in test_p24_emergence (the errand delivery test)."""
import copy

import pytest

from runtime import consequence as CQ, inspection as INS, mystery as MYS, project, referee as RF, watch as WATCH
from runtime.tests.test_round7_world_shared import _burgled, first, game, head, log, next_clm, raw1, town


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    from runtime import cost as COST, security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def kill(g, k):
    """The status change lifecourse emits for a death, committed through the projector (death never moves the body)."""
    return raw1(g, "status_change", {"entity": k, "from": "alive", "to": "dead"}, parts=[(k, "target")],
                changes=[(k, "status", "set", g.state["entities"][k].get("status", "alive"), "dead")])


def alive(e):
    return e.get("status", "alive") == "alive"


def here_npcs(g):
    loc = g.state["entities"][g.pc]["loc"]
    return sorted(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("loc") == loc and alive(e))


# ---------- SIM-12 (turn.py): the dead are not bystanders to a theft ----------

@pytest.mark.parametrize("dies", [True, False])
def test_a_body_at_the_scene_is_not_a_bystander_to_a_theft(monkeypatch, dies):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])           # the taking goes unnoticed (as test_p22 fixes the dice)
    g = game("p22a")
    victim = next(k for k, e in sorted(g.state["entities"].items()) if e.get("role") == "stallholder")
    other = next(k for k in here_npcs(g) if k != victim)
    if dies:
        kill(g, other)
    g.play(f"I pickpocket {first(g, victim)}")
    assert g.state.get("covert"), "the lucky roll should leave an unnoticed taking"
    seen = []
    real = CQ.suspects

    def spy(state, seed, theft, met, others_present):
        ents = state["entities"]
        living = sum(1 for x in ents.values() if x.get("type") == "npc" and x.get("loc") == theft["loc"] and x["id"] != theft["victim"]
                     and alive(x))
        seen.append((others_present, living, ents[other].get("loc") == theft["loc"]))
        return real(state, seed, theft, met, others_present)
    monkeypatch.setattr(CQ, "suspects", spy)
    g.play("wait 4 hours")
    assert len(seen) == 1
    counted, living, body_there = seen[0]
    if dies:
        assert body_there                                   # the body is still at the scene, so the old count included it
    assert counted == living                                # only the living present make the PC harder to pick out
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


# ---------- SIM-12 (turn.py): "her" never means a corpse ----------

def _staged(alive_here: int, dead_here: int):
    """A state with exactly the given people at the PC's place. `_focus` is a pure read of the state it is handed, so the
    situation is staged on a copy (the others are put somewhere else, the dead marked as lifecourse marks them)."""
    g = game("p22a")
    st = copy.deepcopy(g.state)
    here = st["entities"][g.pc]["loc"]
    away = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "loc" and k != here)
    ks = here_npcs(g)
    assert len(ks) >= alive_here + dead_here
    for k in ks[alive_here + dead_here:]:
        st["entities"][k]["loc"] = away
    for k in ks[alive_here:alive_here + dead_here]:
        st["entities"][k]["status"] = "dead"
    return g, st, ks[:alive_here], ks[alive_here:alive_here + dead_here]


def test_with_one_living_person_and_a_body_the_pronoun_is_the_living():
    g, st, living, dead = _staged(1, 1)
    focus = g._focus(st, [], [])
    assert focus.get(st["entities"][living[0]].get("pronoun", "they")) == living[0]
    assert set(focus.values()) == {living[0]}


def test_with_only_a_body_present_no_pronoun_points_at_it():
    g, st, living, dead = _staged(0, 1)
    assert g._focus(st, [], []) == {}


def test_control_one_living_person_alone_is_the_pronoun_and_two_leave_it_open():
    g, st, living, dead = _staged(1, 0)
    assert set(g._focus(st, [], []).values()) == {living[0]}
    g, st, living, dead = _staged(2, 0)
    assert g._focus(st, [], []) == {}


# ---------- SIM-12 (inspection.py): nothing to do with the dead ----------

@pytest.mark.parametrize("dies", [True, False])
def test_inspecting_a_dead_trader_offers_no_trade(dies):
    g = game("p22a")
    trader = next(k for k, e in sorted(g.state["entities"].items()) if e.get("role") == "stallholder")
    assert g.state["entities"][trader]["loc"] == g.state["entities"][g.pc]["loc"]
    if dies:
        kill(g, trader)
    text = INS.person(g, trader)
    if dies:
        assert "buy from them" not in text and "ask if they need anything" not in text and "You could" not in text
    else:                                               # control: the living trader still sells
        assert "buy from them" in text


# ---------- R7-W risk: the PC's true report of their own burglary is true ----------

def _report(g, monkeypatch, pick):
    st = g.state
    tid = next(k for k, e in st["entities"].items() if e.get("type") == "thread" and e.get("kind") == "mystery" and e.get("participants") == [g.pc])
    raw1(g, "learn", {"entity": g.pc, "claim_id": MYS.clues(st, tid)["witness"], "route": "witnessed"}, parts=[(g.pc, "actor")])
    m = next(k for k in WATCH.members(g.state, g.region, town(g)))
    g.play(f"go to {g.state['entities'][g.state['entities'][m]['loc']]['name']}")
    assert g.state["entities"][m]["loc"] == g.state["entities"][g.pc]["loc"]
    accused = pick(g, m)
    n0 = head(g)
    g.play(f'say "I saw {g.state["entities"][accused]["name"]} steal my keepsake" to {first(g, m)}')
    made = [e for e in log(g, "claim", n0 + 1) if e["payload"].get("kind") == "report" and e["payload"].get("by") == g.pc]
    assert len(made) == 1, [e["payload"] for e in log(g, None, n0 + 1)]
    return made[0]["payload"]


def _charged(g, report_id):
    exposed = [c for c in g.state["claims"].values() if c.get("exposes") == report_id]
    cases = [k for k in WATCH.cases(g.state, g.pc, open_only=False) if g.state["entities"][k].get("deed") == "false_report"]
    return exposed, cases


def test_the_pcs_true_report_of_their_own_burglary_is_true_and_never_charged(monkeypatch):
    g = game()
    keep, tid, thief = _burgled(g, monkeypatch)
    rep = _report(g, monkeypatch, lambda g_, m: thief)
    truth = g.state["claims"][MYS.clues(g.state, tid)["truth"]]
    assert truth["about"] == thief and truth["truth"] == "true"      # the world's record: the thief took it
    assert rep["about"] == thief and rep["truth"] == "true"
    monkeypatch.setitem(WATCH.WT, "frame_detect_daily", 1.0)          # every false report comes out at once
    g.play("wait 1 day")
    assert _charged(g, rep["id"]) == ([], [])


def test_control_a_report_against_someone_innocent_is_false_and_comes_out(monkeypatch):
    g = game()
    keep, tid, thief = _burgled(g, monkeypatch)
    chosen = []

    def innocent(g_, m):
        st = g_.state
        k = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and k not in (thief, m) and alive(e)
                 and not WATCH.is_watch(e))
        cid = next_clm(st)                               # the PC has heard of them (so the watch knows whom the PC names)
        raw1(g_, "claim", {"id": cid, "statement": f"{st['entities'][k]['name']} keeps a stall", "truth": "true", "sensitivity": "local",
                           "about": k, "kind": "incident"})
        raw1(g_, "learn", {"entity": g_.pc, "claim_id": cid, "route": "told_by"}, parts=[(g_.pc, "actor")])
        chosen.append(k)
        return k
    rep = _report(g, monkeypatch, innocent)
    innocent = chosen[0]
    assert rep["about"] == innocent and rep["truth"] == "false"
    monkeypatch.setitem(WATCH.WT, "frame_detect_daily", 1.0)
    g.play("wait 1 day")
    exposed, cases = _charged(g, rep["id"])
    assert exposed and cases
