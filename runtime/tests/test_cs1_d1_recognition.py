"""Causal S1, D1 (docs/working/CAUSAL_WORLD_AUDIT_2026-11-20.md): recognition before attribution. Talk of a deed is tied to
the PC only by someone who saw it, has met the PC, or holds their name; to anyone else it is a stranger's deed, told by
the stranger's look. Reputation (`consequence.views`) and the watch's evidence (`watch.evidence`) follow the same rule."""
import copy

import pytest

from runtime import consequence as CQ, llm, narration as N, scenecraft as SC, turn, watch as W, world as WORLD
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(scope="module")
def base():
    g = turn.Game.create(":memory:", BRIEF, "cs1d1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def knows_pc(st, k, pc):
    rel = st.get("relationships", {})
    return f"{k}|{pc}" in rel or f"{pc}|{k}" in rel or pc in st.get("names_known", {}).get(k, ())


def stranger_here(g, st, exclude=()):
    town = WORLD._settlement(g.region, st["entities"][g.pc]["loc"])
    return next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "npc" and not W.is_watch(e) and k not in exclude
                and WORLD._settlement(g.region, e.get("home_loc") or "") == town and not knows_pc(st, k, g.pc))


def talk(g, st, holder=None, route="witnessed", rumor=True):
    """A blow by the PC that is talk in the PC's town (and, with `holder`, a belief that holder has)."""
    n = 1 + max(int(k.split("-")[1]) for k in st["claims"])
    cid, t = f"CLM-{n:06d}", st["clock"]
    here = st["entities"][g.pc]["loc"]
    st, _ = g._raw(st, "claim", {"id": cid, "statement": "a stranger struck someone", "truth": "true", "sensitivity": "local",
                                 "about": g.pc, "kind": "incident", "deed": "damage", "origin": {"place": here, "t": t}}, t, t, 99)
    if holder:
        st, _ = g._raw(st, "learn", {"entity": holder, "claim_id": cid, "route": route}, t, t, 99, parts=[(holder, "actor")])
    if rumor:
        st, _ = g._raw(st, "rumor", {"claim_id": cid, "place": WORLD._settlement(g.region, here), "hops": 0}, t, t, 99, vis="public")
    return st, cid


def rep(g, st, npc):
    return CQ.reputation(st, g.region, npc, g.pc, st["clock"])[0]


def test_town_talk_does_not_touch_the_pc_for_someone_who_never_met_them(base):
    g = base
    st, _ = talk(g, copy.deepcopy(g.state))
    npc = stranger_here(g, st)
    assert rep(g, st, npc) == 0                                        # a story about a stranger
    named = copy.deepcopy(st)
    named.setdefault("names_known", {}).setdefault(npc, []).append(g.pc)
    assert rep(g, named, npc) < 0                                      # holds the name: the story is about the PC
    met = copy.deepcopy(st)
    met["relationships"][f"{npc}|{g.pc}"] = {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0,
                                             "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    assert rep(g, met, npc) < 0                                        # has met the PC


def test_hearsay_needs_recognition_but_what_was_seen_does_not(base):
    g = base
    npc = stranger_here(g, g.state)
    told, _ = talk(g, copy.deepcopy(g.state), holder=npc, route="told_by", rumor=False)
    assert rep(g, told, npc) == 0
    seen, _ = talk(g, copy.deepcopy(g.state), holder=npc, route="witnessed", rumor=False)
    assert rep(g, seen, npc) < 0                                       # they saw the face that did it


def test_a_deed_nobody_can_name_is_told_as_a_stranger_by_their_look(base):
    g = base
    st = copy.deepcopy(g.state)
    victim = stranger_here(g, st)
    here = st["entities"][g.pc]["loc"]
    ev = {"seq": st["seq"] + 1, "kind": "damage", "visibility": "public", "location_id": here, "t_start": st["clock"],
          "participants": [{"id": g.pc, "role": "actor"}, {"id": victim, "role": "target"}], "payload": {"entity": victim}}
    (d,) = WORLD.notable(st, [ev], g.pc, g.seed)
    name = st["entities"][g.pc]["name"]
    look = SC.look_text(SC.look(g.seed, st["entities"][g.pc]))
    assert name not in d["statement"] and d["parts"]["actor"] == f"a stranger ({look})" and d["about"] == g.pc
    st.setdefault("names_known", {}).setdefault(victim, []).append(g.pc)    # the victim knows who it was
    (d,) = WORLD.notable(st, [ev], g.pc, g.seed)
    assert d["parts"]["actor"] == name and d["statement"].startswith(name)


def test_the_watch_counts_only_what_ties_the_deed_to_the_pc(base):
    g = base
    st = copy.deepcopy(g.state)
    town = WORLD._settlement(g.region, st["entities"][g.pc]["loc"])
    ms = W.members(st, g.region, town)
    assert ms and not any(knows_pc(st, m, g.pc) for m in ms)
    rumored, _ = talk(g, copy.deepcopy(st))
    assert W.evidence(rumored, g.region, town, g.pc) == 0              # town talk of a stranger is no case against the PC
    hearsay = stranger_here(g, st)
    told, cid = talk(g, copy.deepcopy(st), holder=hearsay, route="told_by", rumor=False)
    t = told["clock"]
    told, _ = g._raw(told, "tell", {"speaker": hearsay, "listener": ms[0], "claim_id": cid, "stance_asserted": "true"}, t, t, 99,
                     parts=[(hearsay, "actor"), (ms[0], "target")])
    assert W.evidence(told, g.region, town, g.pc) == 0                 # passed on by someone who neither saw it nor knows the PC
    eye = stranger_here(g, st, exclude=(hearsay,))
    seen, cid = talk(g, copy.deepcopy(st), holder=eye, route="witnessed", rumor=False)
    seen, _ = g._raw(seen, "tell", {"speaker": eye, "listener": ms[0], "claim_id": cid, "stance_asserted": "true"}, t, t, 99,
                     parts=[(eye, "actor"), (ms[0], "target")])
    assert W.evidence(seen, g.region, town, g.pc) == pytest.approx(W.WT["evidence_weights"]["told_by"])   # an eyewitness can point them out
