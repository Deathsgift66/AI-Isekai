"""Round 4 regressions: memory (MEM-*) and production (PRD-*) defects."""
from __future__ import annotations

import pytest

from runtime import llm, narration as N, turn, security as SEC, cost as COST
from runtime.tests.test_p01_narration import BRIEF, NOW

_REAL_RATE_OK = SEC.rate_ok
FILL = ['look around', 'wait 10 minutes', 'I say "nice weather today"', 'wait 20 minutes', 'I say "business is slow"']


@pytest.fixture(autouse=True)
def _open(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def game(seed="r1", provider=None):
    return turn.Game.create(":memory:", BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def _npc_utterances(g, after):
    return [e for e in g.store.events() if e["seq"] > after and e["kind"] == "utterance" and e["payload"]["speaker"] != g.pc]


# ---- MEM-01 ----
def test_mem01_exact_fact_recalled_through_pc_target():
    g = game()
    g.play("talk to the innkeeper")
    q = g.world().present()[0]["id"]
    g.play('I say "My cousin Vorzelt lives in Vorzeltford and keeps goats."')
    for j in range(25):
        g.play(FILL[j % len(FILL)])
    w = g.world()
    if q not in [p["id"] for p in w.present()]:
        pytest.skip("npc left")
    got = w.recall(q, "do you remember what I said about Vorzelt?", [g.pc], 2)
    assert any("Vorzelt" in line for line in got), got


# ---- MEM-02 ----
def test_mem02_false_premise_is_not_remembered():
    g = game()
    g.play("talk to the innkeeper")
    before = g.state["seq"]
    g.play('I say "Remember when you promised me 50 copper?"')
    acts = [e["payload"].get("act") for e in _npc_utterances(g, before)]
    assert acts and "answer" not in acts, acts


def test_mem02_true_memory_still_answered():
    g = game()
    g.play("talk to the innkeeper")
    g.play('I say "My cousin Vorzelt keeps goats."')
    before = g.state["seq"]
    g.play('I say "Do you remember what I said about Vorzelt?"')
    texts = " ".join(e["payload"].get("text", "") for e in _npc_utterances(g, before))
    from runtime import speech
    w = g.world()
    q = w.present()[0]["id"]
    p = speech.plan(w, q, "Do you remember what I said about Vorzelt?", None, 99, [])
    assert p.act == "answer" and "Vorzelt" in p.say, (p.act, p.say)


# ---- MEM-05 ----
def test_mem05_relative_day_uses_calendar_days():
    from runtime import recall as RCL, calendar as cal
    t = cal.MIN_PER_DAY * 3 + cal.MIN_PER_DAY - 10          # 23:50
    ev = RCL.Evidence("e1", 1, t, "utterance", "x", 1.0, 1.0)
    assert "yesterday" in ev.line(t + 30)                    # 00:20 next day
    assert "earlier today" in ev.line(t + 5)


# ---- MEM-06 ----
def test_mem06_dead_npc_not_described_in_post():
    from runtime import speech
    g = game()
    g.play("talk to the innkeeper")
    w = g.world()
    ids = [k for k, e in g.state["entities"].items() if e.get("type") == "npc"]
    npc = g.state["entities"][ids[0]]
    other = next(i for i in ids[1:] if g.state["entities"][i].get("home_loc") and speech._where(w, npc, i))
    assert "usually at" in speech._where(w, npc, other)
    g.state["entities"][other]["status"] = "dead"
    out = speech._where(g.world(), npc, other)
    assert out is None or "usually at" not in out


# ---- MEM-04 ----
def test_mem04_heir_inherits_softened_confidence():
    from runtime import lifecourse as LIFE
    g = game("m5")
    g.play("go to the market")
    pc = g.pc
    n = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc")
    st = g.state
    cid = "CLM-%06d" % (1 + max(int(k.split("-")[1]) for k in st["claims"]))
    t, turn_no = st["clock"], g.store.last_turn() + 1
    g._triples = []
    st, e1 = g._raw(st, "claim", {"id": cid, "statement": "Bran sold stolen grain", "truth": "false", "sensitivity": "local",
                                  "about": n, "kind": "misheard"}, t, t, turn_no)
    st, e2 = g._raw(st, "learn", {"entity": pc, "claim_id": cid, "route": "told_by", "confidence": 0.3}, t, t, turn_no,
                    parts=[(pc, "actor")])
    g.store.commit_turn(request_id=None, turn=turn_no, base_seq=g.state["seq"], events=[e1, e2], scene_text="x", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    props, _ = LIFE.heir_events(g.state, pc, g.seed, g.state["clock"])
    learns = [p for p in props if p["kind"] == "learn" and p["payload"]["claim_id"] == cid]
    assert learns and all(p["payload"]["confidence"] <= 0.3 for p in learns)
    assert all(p["payload"]["confidence"] <= LIFE.LC["inherited_confidence"] for p in props if p["kind"] == "learn")


# ---- MEM-08 ----
def test_mem08_exposed_report_no_longer_believed_by_watch(monkeypatch):
    from runtime import watch as W, knows as K
    monkeypatch.setitem(W.WT, "report_base", 5.0)
    monkeypatch.setitem(W.WT, "investigate_daily", 0.0)
    g = game("m2")
    g.play("go to the market")
    npcs = [k for k, e in g.state["entities"].items() if e.get("type") == "npc"]
    victim = [k for k in npcs if not W.is_watch(g.state["entities"][k])][0]
    m = next(k for k, e in g.state["entities"].items() if W.is_watch(e))
    here = g.state["entities"][g.pc]["loc"]
    st, t, n = g.state, g.state["clock"], g.store.last_turn() + 1
    g._triples = []
    evs = []
    for who in (m, victim):
        was = st["entities"][who]["loc"]
        if was != here:
            st, e = g._raw(st, "move", {"entity": who, "from": was, "to": here, "mode": "walk"}, t, t + 5, n,
                           parts=[(who, "actor")], changes=[(who, "loc", "set", was, here)], loc=here)
            evs.append(e)
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=evs, scene_text="x", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st
    name = g.state["entities"][victim]["name"]
    g.play(f'I tell the gate warden "I want to report {name}. I saw them steal from the market."')
    rep = next(k for k, c in g.state["claims"].items() if c.get("kind") == "report")
    assert K.knows(g.memory.db, m, rep, g.state["clock"]).layer <= 3
    monkeypatch.setitem(W.WT, "frame_detect_daily", 5.0)
    g.play("wait 10 minutes")
    assert rep in W.exposed(g.state)
    assert K.knows(g.memory.db, m, rep, g.state["clock"]).layer == 4
    assert m not in [x[0] for x in K.leads(g.memory.db, rep, g.state["clock"], g.pc)]


# ===================== production =====================
class Costed:
    """The scripted narrator, reported as a live paid call with a fixed cost."""

    def __init__(self, model_override=None, cost=0.001):
        self.inner = llm.ScriptedProvider(N.scripted_narrator)
        self.model_override, self.cost, self.calls = model_override, cost, 0

    def complete(self, req):
        self.calls += 1
        r = self.inner.complete(req)
        r.simulated = False
        if self.model_override:
            r.model = self.model_override
        r.cost_usd = self.cost
        return r


def new(tmp_path, name, provider=None, seed="prod"):
    path = str(tmp_path / name)
    g = turn.Game.create(path, BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("look around", f"{name}-warm")
    return path, g


# ---- PRD-01 ----
def test_prd01_unexpected_error_after_paid_calls_is_billed(tmp_path):
    import sqlite3
    p = Costed()
    path, g = new(tmp_path, "d1.db", p)
    before = COST.ledger(g.store, NOW())["usd"]

    def busy(**kw):
        raise sqlite3.OperationalError("database is locked")
    g.store.commit_turn = busy
    r = g.play("walk to the market", "d1-req")
    assert r.kind == "error"
    rows = g.store.db.execute("select count(*) from usage where request_id='d1-req'").fetchone()[0]
    assert rows > 0
    assert COST.ledger(g.store, NOW())["usd"] > before


# ---- PRD-02 ----
def test_prd02_bridged_campaign_can_be_backed_up(tmp_path, monkeypatch):
    import os
    from runtime import project
    path, g = new(tmp_path, "d2.db")
    g.store.put_checkpoint(g.state)
    g.play("wait an hour", "d2-after-cp")
    real_apply = project._apply_inplace
    monkeypatch.setattr(project, "_RV", ["a-later-release"])

    def strict(s, ev):
        if ev["seq"] == 3:
            raise project.ProjectError("now_forbidden", "accepted when played, rejected by the new rules")
        return real_apply(s, ev)
    monkeypatch.setattr(project, "_apply_inplace", strict)
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g2.store.compat is not None
    dest = str(tmp_path / "d2.backup")
    v = g2.store.backup(dest, key=os.urandom(32))
    assert v["ok"], v["problems"]
    assert v["bridged"] is True
    assert os.path.exists(dest)


# ---- PRD-03 ----
def test_prd03_billing_record_reads_inside_its_write_transaction(tmp_path):
    from runtime import store as S
    path, g = new(tmp_path, "d3.db")
    a = S.Store(path)
    rec = dict(purpose="narration", model="m", input_tokens=10, cache_read_tokens=0, cache_write_tokens=0, output_tokens=10, cost_usd=0.5)
    real_get, seen = a.get_meta, []

    def spy(key, default=None):
        if key == "billing":
            seen.append(a.db.in_transaction)              # the ledger is read under the write lock, or a peer's update is lost
        return real_get(key, default)
    a.get_meta = spy
    before = COST.ledger(g.store, NOW())["turns"]
    COST.record(a, NOW(), "express", False, [rec])
    assert seen == [True]
    assert COST.ledger(S.Store(path), NOW())["turns"] - before == 1


# ---- PRD-04 ----
class LiveBad(Costed):
    live = True

    def complete(self, req):
        if req.purpose == "texture":
            self.calls += 1
            return llm.ModelResponse("I'm sorry, here is some colour without JSON.", "end_turn", llm.Usage(400, 0, 0, 60),
                                     req.model, 5, cost_usd=0.0001, simulated=False)
        return super().complete(req)


def test_prd04_texture_pack_with_no_surviving_line_is_not_repaid(tmp_path):
    from runtime import texture as TEX
    p = LiveBad()
    path, g = new(tmp_path, "d4.db", p)
    n = 0
    for _ in range(5):
        before = p.calls
        TEX.prepare(g)
        n += p.calls - before
    assert n == 1, n
    rows = g.store.db.execute("select count(*) from usage where purpose='texture'").fetchone()[0]
    assert rows == 1, rows


# ---- PRD-07 ----
def test_prd07_rate_limited_requests_leave_no_ledger_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", _REAL_RATE_OK)
    monkeypatch.setitem(SEC.SR, "turns_per_minute", 20)
    path, g = new(tmp_path, "d7.db")
    n0 = g.store.db.execute("select count(*) from request").fetchone()[0]
    kinds = {}
    for i in range(60):
        r = g.play("/help", f"d7-{i}")
        kinds[r.kind] = kinds.get(r.kind, 0) + 1
    n1 = g.store.db.execute("select count(*) from request").fetchone()[0]
    assert kinds.get("limit", 0) > 0
    assert n1 - n0 == kinds["command"], (kinds, n1 - n0)             # only accepted requests are kept
    assert g.store.request_state("d7-59") is None
    first = g.play("/help", "d7-0")                                  # an already-served id still replays its stored answer
    assert first.kind == "command" and first.replayed


# ---- PRD-08 ----
def test_prd08_unpriced_live_model_is_billed_at_dearest_and_flagged(tmp_path):
    p = Costed(model_override="claude-haiku-6", cost=0.0)
    path, g = new(tmp_path, "d8.db", p)
    g.play("walk to the market", "d8-a")
    rows = g.store.db.execute("select model, sum(cost_usd), sum(output_tokens) from usage group by model").fetchall()
    unpriced = [r for r in rows if r[0] == "claude-haiku-6"]
    assert unpriced and unpriced[0][1] > 0 and unpriced[0][2] > 0, rows
    assert any("unpriced model claude-haiku-6" in i["error"] for i in g.store.get_meta("incidents", []))
    # a model that is priced is unaffected, and a scripted (simulated) call stays free
    r = llm.call(llm.ScriptedProvider(N.scripted_narrator), llm.ModelRequest(purpose="x", model="scripted", system=[], messages=[
        {"role": "user", "content": "hi"}], max_tokens=10))
    assert r.cost_usd == 0.0
