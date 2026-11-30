"""Causal S1, D3 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): a faction's standing with the PC moves for harm to a
member only once a member other than the victim holds the news and can tie it to the PC, not straight from the blow."""
import pytest

from runtime import factions as FAC, llm, narration as N, referee as RF, turn, watch as W
from runtime.tests.test_p01_narration import BRIEF, NOW


def standing(g, fid):
    return FAC.defaults(g.state["entities"][fid], g.seed)["pc_standing"]


def commit(g, build):
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, evs = build(st, t, n)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="Time passes.",
                        segments=[], scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


@pytest.fixture
def struck(monkeypatch):
    """A lucky blow on a faction member with no fellow member about (seed as in the audit's probe 5)."""
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g = turn.Game.create(":memory:", BRIEF, "cw5a", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    k, e = next((k, e) for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("faction") and not W.is_watch(e))
    fid = e["faction"]
    g.play(f"go to {g.state['entities'][e['loc']]['name']}")
    assert g.state["entities"][g.pc]["loc"] == g.state["entities"][k]["loc"]
    n0 = len(g.store.events())
    for _ in range(4):
        g.play(f"I punch {e['name']}")
        if any(x["kind"] == "damage" and x["payload"]["entity"] == k for x in g.store.events()[n0:]):
            break
    assert any(x["kind"] == "damage" and x["payload"]["entity"] == k for x in g.store.events()[n0:]), "no blow landed"
    here = g.state["entities"][g.pc]["loc"]
    others = [m for m in FAC.members(g.state, fid) if m != k]
    assert others and not any(g.state["entities"][m].get("loc") == here for m in others)    # nobody of the faction saw it
    return g, fid, k, others


def test_a_blow_no_fellow_member_knows_of_leaves_the_standing(struck):
    g, fid, victim, others = struck
    assert standing(g, fid) == 0
    assert not [x for x in g.store.events() if x["kind"] == "faction" and x["payload"].get("step") == "standing"]


def test_the_standing_moves_once_a_member_holds_the_news_and_only_once(struck):
    g, fid, victim, others = struck
    cid = next(k for k, c in g.state["claims"].items() if c.get("deed") == "damage" and (c.get("ids") or {}).get("target") == victim)
    other = others[0]

    def tell(st, t, n):                                              # a fellow member is told, and knows the PC by name
        st, e1 = g._raw(st, "utterance", {"speaker": g.pc, "listener": other, "act": "greet", "text": "I am Ren.", "introduce": True},
                        t, t, n, parts=[(g.pc, "actor"), (other, "target")])
        st, e2 = g._raw(st, "learn", {"entity": other, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(other, "actor")])
        return st, [e1, e2]
    commit(g, tell)
    g.play("wait 10 minutes")
    assert standing(g, fid) == FAC.FR["standing"]["crime_against_member"]
    g.play("wait 10 minutes")
    assert standing(g, fid) == FAC.FR["standing"]["crime_against_member"]       # the same blow is weighed once


def test_a_blow_weighed_by_the_old_rule_is_not_weighed_again():
    """A campaign from before causal S1: the blow's own turn holds the old standing step (-15). A member learning of it
    later must not cost the PC a second -15."""
    g = turn.Game.create(":memory:", BRIEF, "cw5a", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    k, e = next((k, e) for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("faction") and not W.is_watch(e))
    fid = e["faction"]
    other = next(m for m in FAC.members(g.state, fid) if m != k)
    cid = f"CLM-{1 + max(int(x.split('-')[1]) for x in g.state['claims']):06d}"
    crime = FAC.FR["standing"]["crime_against_member"]

    def old_turn(st, t, n):                                          # damage, its talk, and the old same-turn standing step
        hp = st["entities"][k].get("hp")
        st, d = g._raw(st, "damage", {"entity": k, "amount": 1}, t, t, n, parts=[(g.pc, "actor"), (k, "target")],
                       changes=[(k, "hp", "inc", hp, hp - 1)], loc=st["entities"][k]["loc"], vis="public")
        st, c = g._raw(st, "claim", {"id": cid, "statement": "someone struck someone", "truth": "true", "sensitivity": "local",
                                     "about": g.pc, "kind": "incident", "deed": "damage", "event": d["seq"],
                                     "ids": {"actor": g.pc, "target": k}, "origin": {"place": st["entities"][k]["loc"], "t": t}}, t, t, n)
        st, f = g._raw(st, "faction", {"faction": fid, "step": "standing"},
                       t, t, n, changes=[(fid, "pc_standing", "set", st["entities"][fid].get("pc_standing"), crime)],
                       summary="a faction takes note of the PC")
        return st, [d, c, f]
    commit(g, old_turn)
    assert standing(g, fid) == crime

    def learns(st, t, n):                                            # later a fellow member, who knows the PC's name, hears of it
        st, e1 = g._raw(st, "utterance", {"speaker": g.pc, "listener": other, "act": "greet", "text": "I am Ren.", "introduce": True},
                        t, t, n, parts=[(g.pc, "actor"), (other, "target")])
        st, e2 = g._raw(st, "learn", {"entity": other, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(other, "actor")])
        return st, [e1, e2]
    commit(g, learns)
    g.play("wait 10 minutes")
    assert standing(g, fid) == crime                                 # weighed once, by the old rule
