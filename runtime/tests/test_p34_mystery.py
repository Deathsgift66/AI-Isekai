"""Phase 34 (Real mysteries) acceptance tests."""
import copy

from runtime import codex as CDX, llm, mystery as MYS, narration as N, project, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p34"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def case(g):
    tid = MYS.open_mysteries(g.state)[0]
    cl = MYS.clues(g.state, tid)
    culprit = g.state["claims"][cl["truth"]]["about"]
    return tid, cl, culprit


def holders(g, cid):
    return {b["holder_id"] for b in g.state["beliefs"] if b["claim_id"] == cid and b["valid_to"] is None}


def put_pc_with(g, npc_id):
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["loc"] = st["entities"][npc_id]["loc"]
    g.state = st


def test_every_campaign_has_a_fixed_answer_known_only_to_the_culprit():
    g = game()
    tid, cl, culprit = case(g)
    assert set(cl) == {"announce", "truth", "witness", "motive", "physical", "connector", "alibi"}
    assert holders(g, cl["truth"]) == {culprit} and g.state["claims"][cl["truth"]]["sensitivity"] == "secret"
    assert g.pc not in holders(g, cl["witness"]) and len(holders(g, cl["witness"])) == 1
    assert culprit not in g.state["entities"][tid]["participants"]          # nothing on the thread names the culprit
    again = turn.Game.create(":memory:", BRIEF, "p34", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert case(again)[2] == culprit                                         # same seed, same answer
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_search_at_the_scene_finds_the_trace(monkeypatch):
    g = game()
    tid, cl, culprit = case(g)
    site = g.state["entities"][tid]["site"]
    st = copy.deepcopy(g.state)
    st["entities"][g.pc]["loc"] = site
    g.state = st
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])
    g.play("I search the place carefully")
    assert g.pc in holders(g, cl["physical"])


def test_witnesses_share_what_they_know_when_asked():
    g = game()
    tid, cl, culprit = case(g)
    witness = next(iter(holders(g, cl["witness"])))
    put_pc_with(g, witness)
    w = g.world()
    from runtime import speech as SP
    item = g.state["entities"][tid]["item"]
    plan = SP.plan(w, witness, f'"Do you know who stole the {item}?"', f"Do you know who stole the {item}?", 50, [])
    assert plan.act == "share_clue" and plan.claims == [cl["witness"]]


def _give_pc(g, *cids, commit=False):
    """The PC hears these clues as talk; with commit=True it is a real committed turn (for tests that keep playing)."""
    st, evs = g.state, []
    t = st["clock"]
    turn_no = g.store.last_turn() + 1
    g._triples = []
    for cid in cids:
        st, e = g._raw(st, "learn", {"entity": g.pc, "claim_id": cid, "route": "rumor"}, t, t, turn_no, parts=[(g.pc, "actor")])
        evs.append(e)
    if commit:
        g.store.commit_turn(request_id=None, turn=turn_no, base_seq=g.state["seq"], events=evs, scene_text="You overhear talk.",
                            segments=[], scene_meta={}, usage=[], response={})
        g.memory.after_commit(g._triples)
    g.state = st


def test_verdicts_wrong_unproven_and_solved():
    g = game()
    tid, cl, culprit = case(g)
    victim = g.state["entities"][tid]["participants"][0]
    innocent = g.state["claims"][cl["alibi"]]["about"]
    w = g.world()
    a, b = MYS.judge(w, victim, tid, innocent), MYS.judge(w, victim, tid, culprit)
    shape = lambda v: (v["verdict"], v["say"].replace(g.state["entities"][innocent]["name"], "X").replace(  # noqa: E731
        g.state["entities"][culprit]["name"], "X"), [sorted(e) for e in v["events"]])
    assert shape(a) == shape(b) and a["verdict"] == "unproven"      # without proof, guilty and innocent get the same answer
    _give_pc(g, cl["witness"], cl["connector"])                                    # 1.0 + 0.5 = enough
    solved = MYS.judge(g.world(), victim, tid, culprit)
    kinds = [e.get("kind") for e in solved["events"]]
    assert solved["verdict"] == "solved" and "thread_update" in kinds and any(
        e.get("payload", {}).get("claim_id") == cl["truth"] for e in solved["events"])


def test_an_accusation_in_play_solves_the_case():
    g = game()
    tid, cl, culprit = case(g)
    victim = g.state["entities"][tid]["participants"][0]
    v = g.state["entities"][victim]
    g.play(f"go to {g.state['entities'][v['loc']]['name']}")
    _give_pc(g, cl["witness"], cl["motive"], commit=True)
    g.play(f"talk to the {v.get('role')}")
    item = g.state["entities"][tid]["item"]
    g.play(f'"{g.state["entities"][culprit]["name"]} stole your {item}."')
    assert g.state["entities"][tid]["stage"] == "solved"
    assert g.pc in holders(g, cl["truth"]) and any(c.get("deed") == "solved" for c in g.state["claims"].values())


def test_the_model_cannot_move_the_answer():
    g = game()
    tid, cl, culprit = case(g)
    w = g.world()
    ev, dropped = RF.compile_effects(w, [{"type": "clue", "claim_id": cl["truth"]}, {"type": "clue", "claim_id": cl["witness"]}], None)
    assert not any(e.get("kind") == "learn" for e in ev) and len(dropped) == 2
    assert MYS.shareable_clue(g.state, culprit, g.pc, "who stole it?") != cl["truth"]


def test_the_codex_shows_clues_never_the_truth_before_it_is_solved():
    g = game()
    tid, cl, culprit = case(g)
    _give_pc(g, cl["witness"])
    text = CDX.render_thread(CDX.thread(g, tid))
    assert g.state["claims"][cl["witness"]]["statement"] in text and g.state["claims"][cl["truth"]]["statement"] not in text
    assert tid in CDX.known_threads(g)
