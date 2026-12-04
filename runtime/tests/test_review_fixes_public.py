"""Fixes from the public release review: a retried auto-confirmed request replays, the AI reader's paid call is billed,
and a new online story whose first save conflicts is not kept open."""
from runtime import llm, narration as N, reading as RD, turn
from runtime.tests.test_p21_natural_confirmations import BRIEF, NOW


def _game():
    g = turn.Game.create(":memory:", BRIEF, "p21", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    g.play("talk to the stallholder")
    return g


def test_a_retried_auto_confirmed_request_replays_and_never_acts_twice():
    g = _game()
    line = "We kneel by the well."                                      # "said or done?" is answered by an engine yes (/confirm off)
    r1 = g.play(line, request_id="req-1")
    assert r1.kind == "turn"
    seq, rows = g.state["seq"], g.store.db.execute("SELECT count(*) FROM request").fetchone()[0]
    r2 = g.play(line, request_id="req-1")                              # the client retries the same request
    assert g.state["seq"] == seq and (r2.kind, r2.text) == (r1.kind, r1.text)
    assert g.store.db.execute("SELECT count(*) FROM request").fetchone()[0] == rows   # no new request: the engine's yes replayed


def test_the_ai_readers_paid_call_is_in_the_usage_ledger(monkeypatch):
    g = _game()
    paid = llm.ModelResponse(text="{}", stop_reason="end_turn", usage=llm.Usage(input_tokens=321, output_tokens=7),
                             model="reader-model", latency_ms=5, cost_usd=0.0042)
    monkeypatch.setattr(RD, "read", lambda *a, **k: (None, paid))      # a paid call with no usable reading
    g.ai_interpreter = (llm.ScriptedProvider(N.scripted_narrator), "reader-model")
    g.play("I flirt with the stallholder")
    rows = g.store.db.execute("SELECT model, input_tokens FROM usage WHERE model = 'reader-model'").fetchall()
    assert rows == [("reader-model", 321)]


def test_a_new_online_story_whose_first_save_conflicts_is_not_kept_open(tmp_path, monkeypatch):
    from runtime import mcp_server as MCP, storage as STO
    srv = MCP.Server(tmp_path, storage="mem://", remote=STO.MemoryBackend())

    def conflict(self, db):
        raise STO.StorageConflict("story x was saved elsewhere since it was opened")
    monkeypatch.setattr(STO.Synced, "push", conflict)
    out = srv.new_game({"campaign": "x", "accept_terms": True, "age_confirmed": True, "world": "cozy"})
    assert "SAVE ERROR" in out and "x" not in srv.games


def test_a_side_call_such_as_the_cli_rephrase_is_billed_and_metered():
    g = _game()
    resp = llm.ModelResponse(text="ASK", stop_reason="end_turn", usage=llm.Usage(input_tokens=55, output_tokens=2),
                             model="rephrase-model", latency_ms=3, cost_usd=0.001)
    g.bill_side_call(resp, "rephrase")                                  # no turn follows an ASK: still paid
    rows = g.store.db.execute("SELECT purpose, model, input_tokens FROM usage WHERE model = 'rephrase-model'").fetchall()
    assert rows == [("rephrase", "rephrase-model", 55)]
