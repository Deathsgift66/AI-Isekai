"""Causal S1, D5 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): a victim who never met the PC cannot suspect them by name
when a covert theft is noticed, and "others about" is counted when the thing was taken, not when it was missed."""
import pytest

from runtime import consequence as CQ, llm, narration as N, referee as RF, turn, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def test_no_by_name_suspicion_without_having_met():
    for seq in range(1, 200):
        assert not CQ.suspects({}, "cs1d5", {"seq": seq}, False, 0)
    assert any(CQ.suspects({}, "cs1d5", {"seq": seq}, True, 0) for seq in range(1, 200))   # someone who knows the PC still may


@pytest.mark.parametrize("seed", ["p22a", "p22b", "p22c", "p22d", "p22e", "p22g", "p22h"])
def test_a_stranger_pickpocket_leaves_a_loss_not_a_name(seed, monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = game(seed)
    s = stall(g)
    assert not WORLD.recognises(g.state, s["id"], g.pc)
    g.play("I pickpocket the stallholder")
    seq = int(next(iter(g.state["covert"])))
    assert not WORLD.recognises(g.state, s["id"], g.pc)
    g.play("wait 4 hours")
    c = next(c for c in g.state["claims"].values() if c.get("source_seq") == seq)
    assert c["about"] == s["id"] and c["deed"] == "loss"
    assert not any(b["holder_id"] == s["id"] and b["source_kind"] == "inferred" for b in g.state["beliefs"])


def test_others_present_are_counted_at_the_theft(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = game("p22a")
    s = stall(g)
    g.play("I pickpocket the stallholder")
    seq = int(next(iter(g.state["covert"])))
    loc = g.state["covert"][str(seq)]["loc"]
    there = sorted(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("loc") == loc and k != s["id"]
                   and e.get("status", "alive") == "alive")
    assert g._present_at(g.state, [], loc, seq, exclude=(s["id"],)) == len(there)
    away = next(e["id"] for e in g.state["entities"].values() if e.get("type") == "loc" and e["id"] != loc
                and WORLD._settlement(g.region, e["id"]) == WORLD._settlement(g.region, loc))
    newcomer = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("loc") != loc
                    and e.get("status", "alive") == "alive")

    def build(st, t, n):                                       # afterwards everyone about leaves and a stranger walks in
        evs = []
        for k in there:
            st, e = g._raw(st, "move", {"entity": k, "from": loc, "to": away, "mode": "walk"}, t, t + 5, n, parts=[(k, "actor")],
                           changes=[(k, "loc", "set", loc, away)], loc=away)
            evs.append(e)
        frm = st["entities"][newcomer]["loc"]
        st, e = g._raw(st, "move", {"entity": newcomer, "from": frm, "to": loc, "mode": "walk"}, t, t + 5, n, parts=[(newcomer, "actor")],
                       changes=[(newcomer, "loc", "set", frm, loc)], loc=loc)
        evs.append(e)
        return st, evs
    commit(g, build)
    now_there = sum(1 for k, e in g.state["entities"].items() if e.get("type") == "npc" and e.get("loc") == loc and k != s["id"])
    assert now_there == 1
    assert g._present_at(g.state, [], loc, seq, exclude=(s["id"],)) == len(there)
