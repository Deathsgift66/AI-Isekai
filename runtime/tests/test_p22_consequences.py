"""Phase 22 (Consequences) acceptance tests: reputation in decisions, overdue debts, covert thefts surfacing."""
import copy

from runtime import consequence as CQ, llm, narration as N, project, psychology as PSY, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p22"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def stall(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")


def _claim(g, st, deed, place_settlement=None, holder=None, route="witnessed"):
    """Plant talk about the PC through ordinary events."""
    n = 1 + max([int(k.split("-")[1]) for k in st.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    t = st["clock"]
    st, _ = g._raw(st, "claim", {"id": cid, "statement": f"the PC did {deed} {n}", "truth": "true", "sensitivity": "local",
                                 "about": g.pc, "kind": "incident", "deed": deed, "origin": {"place": st["entities"][g.pc]["loc"], "t": t}},
                   t, t, 99, summary="talk")
    if holder:
        st, _ = g._raw(st, "learn", {"entity": holder, "claim_id": cid, "route": route}, t, t, 99, parts=[(holder, "actor")])
    if place_settlement:
        st, _ = g._raw(st, "rumor", {"claim_id": cid, "place": place_settlement, "hops": 0}, t, t, 99, vis="public")
    return st


def test_reputation_weights_seen_over_heard_and_fades():
    g = game()
    s = stall(g)
    g.state = copy.deepcopy(g.state)                     # causal S1 (D1): she knows who the PC is, so town talk is about them
    g.state.setdefault("names_known", {}).setdefault(s["id"], []).append(g.pc)
    town = CQ._settlement(g.region, s["loc"])
    st = _claim(g, copy.deepcopy(g.state), "damage", place_settlement=town)
    heard, _ = CQ.reputation(st, g.region, s["id"], g.pc, st["clock"])
    st2 = _claim(g, copy.deepcopy(g.state), "damage", holder=s["id"])
    seen, deeds = CQ.reputation(st2, g.region, s["id"], g.pc, st2["clock"])
    assert seen < heard < 0 and deeds == ["damage"]
    later, _ = CQ.reputation(st2, g.region, s["id"], g.pc, st2["clock"] + 60 * 1440)
    assert seen < later < 0                                              # two half-lives later it still counts, less
    away = next(e["id"] for e in st["entities"].values() if e.get("type") == "loc" and CQ._settlement(g.region, e["id"]) not in (town, None))
    st["entities"][s["id"]]["loc"] = away
    # R7 MEM7-11: reputation reads the place layer through knows' one rule (talk of the town a person lives in or is in
    # now), so someone neither living nor standing in the town has not heard its talk; moving only `loc` encoded the old
    # second rule (current town only, home ignored), which disagreed with knows()
    st["entities"][s["id"]]["home_loc"] = away
    assert CQ.reputation(st, g.region, s["id"], g.pc, st["clock"])[0] == 0          # talk is local


def test_a_known_brawler_is_refused_service_and_a_good_payer_is_not():
    g = game()
    s = stall(g)
    assert PSY.decide(g.world(), s["id"], "sell", "bread", 1).choice == "accept"
    st = copy.deepcopy(g.state)
    for _ in range(3):
        st = _claim(g, st, "damage", holder=s["id"])
    d = PSY.decide(g.world(st), s["id"], "sell", "bread", 1)
    assert d.choice == "decline" and "reputation" in d.reasons and "heard" in d.say
    good = _claim(g, copy.deepcopy(g.state), "repaid", holder=s["id"])
    assert CQ.decision_part(good, g.region, s["id"], g.pc, good["clock"]) > 0


def test_overdue_debt_breaks_itself_and_becomes_talk():
    g = game()
    s = stall(g)
    st = copy.deepcopy(g.state)
    st["entities"][s["id"]]["inventory"]["copper"] = 40
    st["relationships"][f"{s['id']}|{g.pc}"] = {"affection": 2, "trust": 2, "respect": 1, "fear": 0, "resentment": 0,
                                                "reasons": {}, "first_seq": 0, "last_seq": 0, "count": 1}
    g.state = st
    g.play("talk to the stallholder")
    g.play('"Could you lend me 5 copper?"')
    g.play("yes")  # R7 AGN7-01/03: a request in talk only states terms; the PC's explicit yes on the next turn commits
    debt = next(i for i in g.state["open_items"].values() if i["wording"].startswith("Repay"))
    trust = g.state["relationships"][f"{s['id']}|{g.pc}"]["trust"]
    for _ in range(9):
        g.play("wait a day")
        if g.state["open_items"][debt["id"]]["status"] != "open":
            break
    assert g.state["open_items"][debt["id"]]["status"] == "broken"
    brk = next(e for e in g.store.events() if e["kind"] == "break_promise")
    assert brk["t_start"] == debt["due_t"] and brk["causes"] == [debt["code"]]
    talk = [c for c in g.state["claims"].values() if c.get("deed") == "default"]
    assert talk and any(b["holder_id"] == s["id"] for b in g.state["beliefs"] if b["claim_id"] in
                        {k for k, c in g.state["claims"].items() if c.get("deed") == "default"})
    assert g.state["relationships"][f"{s['id']}|{g.pc}"]["trust"] < trust
    assert CQ.reputation(g.state, g.region, s["id"], g.pc, g.state["clock"])[0] < 0
    assert "You owe" not in g.play("/standing").text


def _introduce(g, npc):
    """The PC gives `npc` their name, as a committed turn (a real introduction, so the log replays)."""
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    st, e = g._raw(st, "utterance", {"speaker": g.pc, "listener": npc, "act": "greet", "text": "Good day.", "introduce": True},
                   t, t, n, parts=[(g.pc, "actor"), (npc, "target")])
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="Time passes.", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def _lucky(monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn, index=0: [6, 6])


def test_covert_theft_surfaces_later_and_may_cast_suspicion(monkeypatch):
    _lucky(monkeypatch)
    outcomes = set()
    for seed in ("p22a", "p22b", "p22c", "p22d", "p22e", "p22g", "p22h"):     # p22f: the stallholder has no coin
        g = game(seed)
        s = stall(g)
        _introduce(g, s["id"])                           # causal S1 (D5): only a victim who knows the PC can suspect them
        g.play("I pickpocket the stallholder")
        assert g.state.get("covert"), "the lucky roll should leave an unnoticed taking"
        seq = int(next(iter(g.state["covert"])))
        g.play("wait 4 hours")
        assert not g.state.get("covert")                                   # surfaced exactly once
        cid, c = next((k, c) for k, c in g.state["claims"].items() if c.get("source_seq") == seq)
        if c["about"] == g.pc:
            outcomes.add("suspected")
            b = next(b for b in g.state["beliefs"] if b["holder_id"] == s["id"] and b["claim_id"] == cid)
            assert b["source_kind"] == "inferred" and b["confidence"] < 1
            assert c["deed"] == "theft"
        else:
            outcomes.add("unsuspected")
            assert c["about"] == s["id"] and "missing" in c["statement"]
        g.play("wait an hour")
        assert sum(1 for x in g.state["claims"].values() if x.get("source_seq") == seq) == 1
        assert project.records(project.replay(g.store.events())) == project.records(g.state)
    assert outcomes == {"suspected", "unsuspected"}
    # causal S1 (D5): a victim who never met the PC never suspects them by name, whatever the draw
    assert not any(CQ.suspects({}, seed, {"seq": n}, False, 0) for seed in ("p22a", "p22b", "p22c") for n in range(1, 60))


def test_surfacing_claim_must_name_an_open_covert_taking():
    g = game()
    st = copy.deepcopy(g.state)
    t = st["clock"]
    try:
        g._raw(st, "claim", {"id": "CLM-999999", "statement": "x", "truth": "true", "sensitivity": "local", "source_seq": 1}, t, t, 99)
    except project.ProjectError as e:
        assert "not_covert" in str(e)
    else:
        raise AssertionError("a surfacing claim needs an open covert taking")


def test_talk_reaches_scene_context_and_standing():
    g = game()
    s = stall(g)
    town = CQ._settlement(g.region, s["loc"])
    g.state = _claim(g, copy.deepcopy(g.state), "damage", place_settlement=town)
    assert "Talk here: the PC did damage" in g.play("/standing").text
    ctx = g.scene_context(g.world())
    assert ctx.talk_about_pc and any("Said about the PC" in x for x in ctx.lines())
