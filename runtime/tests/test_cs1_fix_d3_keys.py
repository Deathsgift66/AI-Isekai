"""Causal S1 fix (review of 67d8eae): a faction weighs each harm to a member once, by the harm's own key, counted from the
standing steps in history and never from what anyone knows now. Two members who share a name are two harms; a harm whose
only knower has died stays weighed, and a later harm is still weighed."""
from runtime import factions as FAC, llm, narration as N, turn, watch as W
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_cs1_d3_faction import commit, standing

CRIME = FAC.FR["standing"]["crime_against_member"]


def setup():
    g = turn.Game.create(":memory:", BRIEF, "p22", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    fid = "FAC-000002"                                               # five members in this seed
    ms = [m for m in FAC.members(g.state, fid) if not W.is_watch(g.state["entities"][m])]
    assert len(ms) >= 3
    return g, fid, ms


def blow(g, victim):
    """A blow by the PC on `victim` and its talk, nobody else told yet. Returns the claim id."""
    cid = f"CLM-{1 + max(int(x.split('-')[1]) for x in g.state['claims']):06d}"

    def build(st, t, n):
        hp = st["entities"][victim].get("hp")
        st, d = g._raw(st, "damage", {"entity": victim, "amount": 1}, t, t, n, parts=[(g.pc, "actor"), (victim, "target")],
                       changes=[(victim, "hp", "inc", hp, hp - 1)], loc=st["entities"][victim]["loc"], vis="public")
        st, c = g._raw(st, "claim", {"id": cid, "statement": "someone struck someone", "truth": "true", "sensitivity": "local",
                                     "about": g.pc, "kind": "incident", "deed": "damage", "event": d["seq"],
                                     "ids": {"actor": g.pc, "target": victim}, "origin": {"place": st["entities"][victim]["loc"], "t": t}}, t, t, n)
        return st, [d, c]
    commit(g, build)
    return cid


def learns(g, who, cid):
    def build(st, t, n):
        evs = []
        if g.pc not in st.get("names_known", {}).get(who, ()):
            st, e = g._raw(st, "utterance", {"speaker": g.pc, "listener": who, "act": "greet", "text": "Good day.", "introduce": True},
                           t, t, n, parts=[(g.pc, "actor"), (who, "target")])
            evs.append(e)
        st, e = g._raw(st, "learn", {"entity": who, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(who, "actor")])
        return st, evs + [e]
    commit(g, build)


def test_two_members_with_one_name_are_two_harms():
    g, fid, (a, b, knower, *_) = setup()
    g.state["entities"][b] = dict(g.state["entities"][b], name=g.state["entities"][a]["name"])   # namesakes
    learns(g, knower, blow(g, a))
    g.play("wait 10 minutes")
    assert standing(g, fid) == CRIME
    learns(g, knower, blow(g, b))
    g.play("wait 10 minutes")
    assert standing(g, fid) == 2 * CRIME


def test_a_harm_whose_knower_died_stays_weighed_and_a_new_one_counts():
    g, fid, (victim, knower, second, *_) = setup()
    learns(g, knower, blow(g, victim))
    g.play("wait 10 minutes")
    assert standing(g, fid) == CRIME

    def dies(st, t, n):
        st, e = g._raw(st, "status_change", {"entity": knower, "from": "alive", "to": "dead"}, t, t, n,
                       parts=[(knower, "target")], changes=[(knower, "status", "set", "alive", "dead")])
        return st, [e]
    commit(g, dies)
    g.play("wait 10 minutes")
    assert standing(g, fid) == CRIME                                # nothing is undone or redone
    learns(g, second, blow(g, victim))
    g.play("wait 10 minutes")
    assert standing(g, fid) == 2 * CRIME                            # the second blow is weighed


def test_a_harm_weighed_by_the_first_s1_wording_is_not_weighed_again():
    """Steps written by 67d8eae carried no key ("word reaches F that V was hurt"): each stands for the earliest such harm."""
    g, fid, (victim, knower, *_) = setup()
    cid = blow(g, victim)
    st = g.state
    note = f"word reaches {st['entities'][fid]['name']} that {st['entities'][victim]['name']} was hurt"

    def s1_step(st, t, n):
        st, e1 = g._raw(st, "utterance", {"speaker": g.pc, "listener": knower, "act": "greet", "text": "Good day.", "introduce": True},
                        t, t, n, parts=[(g.pc, "actor"), (knower, "target")])
        st, e2 = g._raw(st, "learn", {"entity": knower, "claim_id": cid, "route": "told_by"}, t, t, n, parts=[(knower, "actor")])
        st, e3 = g._raw(st, "faction", {"faction": fid, "step": "standing"}, t, t, n,
                        changes=[(fid, "pc_standing", "set", st["entities"][fid].get("pc_standing"), CRIME)], summary=note)
        return st, [e1, e2, e3]
    commit(g, s1_step)
    g.play("wait 10 minutes")
    assert standing(g, fid) == CRIME
