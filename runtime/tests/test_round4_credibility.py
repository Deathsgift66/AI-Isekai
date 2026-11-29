"""Round 4 / 01 credibility tests: each one kills a mutant that survived the earlier suite (mutant ids in the comments)."""
import copy
import json

import pytest

from runtime import calendar as cal, index, index as I, knowledge as KN, knows as K, llm, memory as MEM, narration as N, perception, project, recall as RCL, seed as S, turn
from runtime.tests import test_p39_watch as T
from runtime.tests import test_p40_offscreen as T40
from runtime.tests.test_audit_core import BRIEF, NOW, claim, npcs, raw


@pytest.fixture
def g():
    game = turn.Game.create(":memory:", BRIEF, "audit4", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    game._triples = []
    return game


def pc_loc(st, pc):
    return st["entities"][pc]["loc"]


# --- M08: a private event is perceived only by its named participants, even at the same place
def test_private_event_is_not_perceived_by_bystanders(g):
    st = g.state
    here = pc_loc(st, g.pc)
    a = npcs(st, 1)[0]
    st["entities"][a]["loc"] = here
    ev = {"participants": [{"id": a, "role": "actor"}], "visibility": "private", "location_id": here}
    seen = perception.perceivers(st, ev, ("npc", "pc"))
    assert g.pc not in seen and set(seen) == {a}
    ev["visibility"] = "secret"
    assert g.pc not in perception.perceivers(st, ev, ("npc", "pc"))
    ev["visibility"] = "local"
    assert seen.keys() <= perception.perceivers(st, ev, ("npc", "pc")).keys() and g.pc in perception.perceivers(st, ev, ("npc", "pc"))


# --- M16: the projector itself refuses a dead speaker
def test_dead_speaker_cannot_speak_at_projector_level(g):
    st = g.state
    a = npcs(st, 1)[0]
    st, _ = raw(g, st, "status_change", {"entity": a, "from": "alive", "to": "dead"},
                changes=[(a, "status", "set", st["entities"][a].get("status"), "dead")])
    with pytest.raises(project.ProjectError, match="dead_act"):
        raw(g, st, "utterance", {"speaker": a, "listener": g.pc, "text": "hello", "act": "greet"}, parts=[(a, "actor"), (g.pc, "target")])


# --- M23: the relationship clamp is a projector invariant
def test_relationship_clamp_in_projector(g):
    st = g.state
    a = npcs(st, 1)[0]
    clamp = project.MECH["relationship"]["clamp"]
    for _ in range(3):
        st, _ = raw(g, st, "relate", {"a": a, "b": g.pc, "axis": "trust", "delta": clamp, "reason_code": "test"}, parts=[(a, "actor")])
    assert st["relationships"][f"{a}|{g.pc}"]["trust"] == clamp
    for _ in range(4):
        st, _ = raw(g, st, "relate", {"a": a, "b": g.pc, "axis": "trust", "delta": -clamp, "reason_code": "test"}, parts=[(a, "actor")])
    assert st["relationships"][f"{a}|{g.pc}"]["trust"] == -clamp


# --- M14: at most one open belief per (holder, claim) after a re-learn
def test_relearning_closes_the_old_belief(g):
    st = claim(g, g.state, "CLM-880002")
    a = npcs(st, 1)[0]
    for _ in range(3):
        st, _ = raw(g, st, "learn", {"entity": a, "claim_id": "CLM-880002", "route": "saw"}, parts=[(a, "actor")])
    open_ = [b for b in st["beliefs"] if b["holder_id"] == a and b["claim_id"] == "CLM-880002" and b["valid_to"] is None]
    assert len(open_) == 1


# --- M18 / M19: payload and changes must agree (before, delta)
def test_move_payload_must_agree_with_change_before(g):
    st = g.state
    pc = g.pc
    here = pc_loc(st, pc)
    dest = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and k != here)
    other = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and k not in (here, dest))
    with pytest.raises(project.ProjectError, match="payload_change_mismatch"):
        raw(g, st, "move", {"entity": pc, "from": other, "to": dest}, parts=[(pc, "actor")], changes=[(pc, "loc", "set", here, dest)])


def test_transfer_delta_must_match_qty(g):
    st = g.state
    a = npcs(st, 1)[0]
    have = st["entities"][g.pc].get("inventory", {}).get("copper", 0)
    assert have >= 2
    ch = [(g.pc, "inventory.copper", "inc", have, have - 2), (a, "inventory.copper", "inc", st["entities"][a].get("inventory", {}).get("copper"),
                                                              (st["entities"][a].get("inventory", {}).get("copper") or 0) + 2)]
    with pytest.raises(project.ProjectError, match="payload_change_mismatch"):
        raw(g, st, "transfer", {"from": g.pc, "to": a, "itype": "copper", "qty": 1}, parts=[(g.pc, "actor"), (a, "target")], changes=ch)


# --- M24: healing cannot exceed hp_max
def test_heal_cannot_exceed_hp_max(g):
    st = g.state
    a = g.pc
    e = st["entities"][a]
    hp, mx = e.get("hp"), e.get("hp_max")
    assert hp is not None and mx is not None
    with pytest.raises(project.ProjectError):
        raw(g, st, "heal", {"entity": a, "amount": mx - hp + 1}, parts=[(a, "target")], changes=[(a, "hp", "inc", hp, mx + 1)])


# --- M29: tampering with the LAST turn is detected by Store.verify
def test_verify_detects_tampering_with_the_final_turn(g):
    g.play("look around", "r1")
    g.play("wait an hour", "r2")
    assert g.store.verify()["ok"]
    last = g.store.last_turn()
    seq, body = g.store.db.execute("SELECT seq, body FROM event WHERE turn=? ORDER BY seq LIMIT 1", (last,)).fetchone()
    d = json.loads(body)
    d["summary"] = d.get("summary", "") + " tampered"
    g.store.db.execute("UPDATE event SET body=? WHERE seq=?", (project.canonical_json(d), seq))
    assert not g.store.verify()["ok"]


def test_verify_detects_tampering_with_the_final_scene_text(g):
    g.play("look around", "r1")
    last = g.store.last_turn()
    g.store.db.execute("UPDATE scene SET text = text || ' tampered' WHERE turn=?", (last,))
    assert not g.store.verify()["ok"]


# --- M31: the incremental index and a fresh rebuild agree on beliefs after a belief was superseded
def test_index_matches_rebuild_after_belief_supersession(g):
    st = claim(g, g.state, "CLM-880003")
    a = npcs(st, 1)[0]
    start = len(g._triples)
    for _ in range(3):                                      # a later, distinct minute each time
        t = st["clock"] + 5
        st, e = g._raw(st, "learn", {"entity": a, "claim_id": "CLM-880003", "route": "saw"}, t, t, 99, parts=[(a, "actor")])
    tail = [x[2] for x in g._triples]
    cur = project.replay(g.store.events())
    inc = index.open_db()
    index.rebuild(inc, cur, g.store.events())
    for ev in tail:
        nxt = project.apply(cur, ev)
        index.update(inc, cur, nxt, ev)
        cur = nxt
    full = index.open_db()
    index.rebuild(full, cur, g.store.events() + tail)
    assert index.checksums(full)["belief"] == index.checksums(inc)["belief"]


# --- M03 / M12: weak memories are dropped from the PC's recall; role weights order strength
def test_role_weight_orders_strength():
    s = {m: MEM.strength(m, 2, 3 * 1440, False) for m in ("actor", "witness", "present")}
    assert s["actor"] > s["witness"] > s["present"]


def test_packet_drops_faded_chatter_for_the_pc(g):
    g.play("go to the market")
    g.play("talk to the stallholder")
    g.play('"What news?"')
    for _ in range(6):
        g.play("wait 3 days")
    w = g.world()
    sid = next(k for k, e in w.state["entities"].items() if e.get("role") == "stallholder")
    pk = RCL.packet(g.memory, w, g.pc, RCL.cues(w, "", [sid]), 8)
    assert all(e.strength >= MEM.MR["recall_threshold"] for e in pk)
    assert not [e for e in pk if e.kind == "utterance"]       # 18 days of silence: small talk has faded from the PC's recall


# --- M35: town talk alone is weak evidence (rumor weight), never a warrant
def test_rumor_alone_is_weak_watch_evidence():
    from runtime import watch as W
    from runtime.tests import test_p39_watch as T
    g = T.game()
    cid = T.crime(g)                                           # nobody saw it
    tw = T.town(g)

    def build(st, t, n):
        st, e = g._raw(st, "rumor", {"claim_id": cid, "place": tw, "hops": 1}, t, t, n)
        return st, [e]
    T.commit(g, build)
    # causal S1, D1 (audit item 009, approved): talk about a stranger nobody in the watch can name is no evidence at all
    assert W.evidence(g.state, g.region, tw, g.pc) == 0
    m = W.members(g.state, g.region, tw)[0]

    def introduce(st, t, n):                                   # a watch member learns the PC's name: now talk can be matched
        st, e = g._raw(st, "utterance", {"speaker": g.pc, "listener": m, "act": "greet", "text": "I am the one.", "introduce": True},
                       t, t, n, parts=[(g.pc, "actor"), (m, "target")])
        return st, [e]
    T.commit(g, introduce)
    ev = W.evidence(g.state, g.region, tw, g.pc)
    assert ev == pytest.approx(W.WT["evidence_weights"]["rumor"]) and ev < W.WT["warrant_at"]
    ew = W.WT["evidence_weights"]
    assert ew["rumor"] < ew["inferred"] < ew["told_by"] < ew["witnessed"]


# --- M38 / M39 / M47: a trader's day cannot create coin, overfill stock, or pile up wealth forever
def test_trade_day_bounds(monkeypatch):
    from runtime import offscreen as OFF
    from runtime.world import WR
    items = OFF._sells("stallholder")
    top = WR["economy"]["max_stock"]
    cost = WR["economy"]["restock_cost"]
    for d in range(40):
        full = OFF.trade_day({"id": "N1"}, {"copper": 1000, **{i: top for i in items}}, "stallholder", d, "s")
        assert all(full.get(i, 0) <= top for i in items), "restock must respect max_stock"
        monkeypatch.setitem(WR["economy"], "daily_sales", [0, 0])      # no revenue: every unit restocked was paid for
        poor = OFF.trade_day({"id": "N1"}, {"copper": 3}, "stallholder", d, "s")
        bought = sum(poor.get(i, 0) for i in items)
        assert bought * cost <= 3 and poor["copper"] == 3 - bought * cost, "stock cannot be bought with coin the trader does not have"
        monkeypatch.undo()
        rich = OFF.trade_day({"id": "N1"}, {"copper": 5000, **{i: top for i in items}}, "stallholder", d, "s")
        assert rich["copper"] < 5000, "surplus above trader_wealth_cap is spent"


# --- M44: at rank 0 the PC understands only the courtesy acts
def test_rank0_understands_only_courtesies():
    from runtime import language as L
    assert L.understands_request("greet", 0) and L.understands_request("anything", 1)
    assert not L.understands_request("demand", 0)


# --- M25 / M43: store-level guards stand on their own (defence in depth)
def test_store_rejects_stale_base_and_gapped_events(g):
    from runtime.store import Conflict
    g.play("look around", "r1")
    st = g.store
    head, last = st.head()[0], st.last_turn()
    with pytest.raises(Conflict):
        st.commit_turn(request_id=None, turn=last + 1, base_seq=head - 1, events=[], scene_text="x", segments=[], scene_meta={}, usage=[], response={})
    s0 = g.state
    s1, e1 = g._raw(s0, "time_pass", {"minutes": 5}, s0["clock"], s0["clock"] + 5, last + 1)
    s2, e2 = g._raw(s1, "time_pass", {"minutes": 5}, s1["clock"], s1["clock"] + 5, last + 1)
    e2 = dict(e2, seq=e2["seq"] + 1)
    with pytest.raises(Conflict):
        st.commit_turn(request_id=None, turn=last + 1, base_seq=head, events=[e1, e2], scene_text="x", segments=[], scene_meta={}, usage=[], response={})


# --- M54: group knowledge ends when the membership ends
def test_group_knowledge_stops_when_membership_ends():
    db = I.open_db()
    db.executemany("INSERT INTO entity(id,type,home_loc,isolated) VALUES (?,?,?,?)", [("NPC41", "npc", "CITY9", 0)])
    db.execute("INSERT INTO claim VALUES ('C1','the seal is forged','true','secret',NULL,NULL)")
    db.execute("INSERT INTO membership VALUES ('NPC41','FAC2',0,1200)")                  # left the faction at t=1200
    db.execute("INSERT INTO group_claim VALUES ('FAC2','C1',1100,NULL)")
    assert K.knows(db, "NPC41", "C1", 1150).layer == 2
    assert K.knows(db, "NPC41", "C1", 1250).layer == 4                                  # no longer a member: no longer knows


# --- candidate bug: same-minute re-learn wedged the index
def test_same_minute_relearn_does_not_wedge_the_index():
    g = T.game()
    holder = T.npcs(g, 1)[0]
    cid = T.crime(g)

    def build(st, t, n):
        evs = []
        for _ in range(2):                                   # the same claim reaches the same person twice in one minute
            st, e = g._raw(st, "learn", {"entity": holder, "claim_id": cid, "route": "told"}, t, t, n, parts=[(holder, "actor")])
            evs.append(e)
        return st, evs
    T.commit(g, build)
    r = g.play("wait an hour")                               # forces the index to catch up
    assert r.kind != "error", r.text
    assert g.store.verify()["ok"]
    full = index.open_db()                                   # the incremental index equals a from-scratch rebuild
    index.rebuild(full, project.replay(g.store.events()), g.store.events())
    assert index.checksums(g.memory.db)["belief"] == index.checksums(full)["belief"]


# --- M57: the turn sanitises referee beats before the narrator sees them (wiring, not just the function)
def _secret_of(g):
    cid, c = next((k, v) for k, v in sorted(g.state["claims"].items())
                  if v["sensitivity"] == "secret" and project._holds(g.state, g.pc, k) is None)
    return cid, c, set(KN.distinctive(c["statement"]))


def test_turn_sanitises_referee_beats_before_the_narrator(g, monkeypatch):
    from runtime import mechanics as M
    cid, c, words = _secret_of(g)
    orig = M.resolve
    seen = []

    def resolve(w, parsed, provider):
        out = orig(w, parsed, provider)
        out.referee = {"source": "model", "band": "success"}
        out.lane = "deliberate"
        out.beats.insert(0, M.Beat("b9", "observe", "Something is known: " + c["statement"], "A hush falls."))
        return out
    monkeypatch.setattr(M, "resolve", resolve)

    def script(req):
        con = N.contract_from_request(req)
        if con:
            seen.append(" ".join(b.get("fact", "") + " " + b.get("plain", "") for b in con["beats"]))
        return N.scripted_narrator(req)
    g.provider.script = script
    g.play("look around now")
    assert seen
    assert not any(c["statement"] in s or "Something is known" in s for s in seen), "the narrator was shown a secret the PC does not hold"


# --- M58: an NPC's spoken line is checked against what that NPC knows (turn wiring)
def test_npc_speech_secret_is_filtered_in_the_turn(g):
    from runtime import prose as P
    g.play("go to the market")
    cid, c, words = _secret_of(g)
    stall = next(e for e in g.state["entities"].values() if e.get("role") == "stallholder")
    assert project._holds(g.state, stall["id"], cid) is None, "fixture changed: pick an NPC that does not hold this secret"
    calls = []

    def script(req):
        con = N.contract_from_request(req)
        calls.append(con)
        b = next((b for b in (con or {}).get("beats", []) if b.get("speaker") == stall["id"]), None)
        if b:
            segs = [P.Segment("speech", f'"{c["statement"]}"', b["id"], stall["id"]), P.Segment("stop", "They wait.", con["stop"])]
            return P.to_tagged(segs) + "\n" + N.STOP
        return N.scripted_narrator(req)
    g.provider.script = script
    turn_no = g.store.last_turn()
    r = g.play("talk to the stallholder")
    # every answer leaks, so the ladder is exhausted: since P1-4 the turn commits with the scene written from its events (no model
    # word, so no leak); before, W1-NA committed nothing
    assert r.kind == "turn" and r.path == N.FALLBACK_PATH and g.store.last_turn() == turn_no + 1, r.text
    assert any(b.get("speaker") == stall["id"] for x in calls for b in (x or {}).get("beats", [])), "the NPC never got a speech beat"
    assert not KN.leaks(r.text, {cid: words}, set()), r.text


# --- M08 / M01 / M02 on the index and recall directly (independent of the p06/p07 tests that caught them by accident)
def test_pc_observations_and_recall_follow_raw_perception(stream500, indexed):
    res, events, final = stream500
    pc = next(k for k, e in final["entities"].items() if e.get("type") == "pc")
    covert = {e["seq"] for e in events if e.get("visibility") in ("private", "secret")
              and not any(p["id"] == pc and p["role"] in ("actor", "target", "witness") for p in e.get("participants", []))}
    assert covert, "the stream has no covert events the PC is outside of"
    seen = {r[0] for r in indexed.execute("SELECT seq FROM observation WHERE entity_id=?", (pc,))}
    assert not (seen & covert), "the PC is indexed as having perceived a private event it was not part of"
    bystanders = {r[0] for r in indexed.execute("SELECT DISTINCT entity_id FROM observation WHERE seq IN (%s)" % ",".join(map(str, sorted(covert))))}
    named = {p["id"] for e in events if e["seq"] in covert for p in e.get("participants", [])}
    assert bystanders <= named, "a bystander is recorded as perceiving a covert event"
