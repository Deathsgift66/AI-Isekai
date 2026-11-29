"""Phase 26 (Efficiency) acceptance tests: per-breakpoint caching model, prompt budget and trims, usage report."""
import dataclasses
import json

from runtime import efficiency as EFF, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

LINES = ["go to the market", "talk to the stallholder", '"How much is bread?"', '"Do you remember me?"', "look around",
         "wait an hour", "go to the inn", "talk to the innkeeper", '"Hello there."', "I search the room", "buy 1 bread"]


def game(seed="p26", provider=None):
    g = turn.Game.create(":memory:", BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_a_changed_scene_block_keeps_the_static_prompt_cached():
    p = llm.ScriptedProvider(lambda r: f"[stop b1] Quiet.\n{N.STOP}")
    mk = lambda scene: llm.ModelRequest("narration", "claude-haiku-5-5",  # noqa: E731
                                        [llm.Block("S" * 4000, cache="1h"), llm.Block(scene, cache="5m")],
                                        [{"role": "user", "content": "q"}], 50, [N.STOP])
    p.complete(mk("scene one " * 50))
    u = p.complete(mk("scene two " * 50)).usage
    assert u.cache_read_tokens == llm.estimate_tokens("S" * 4000) and u.cache_write_tokens > 0


def test_contract_is_trimmed_to_the_lane_budget_in_priority_order():
    g = game()
    g.play("talk to the stallholder")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    big = dataclasses.replace(c, lane="express", avoid={"words": ["x" * 40] * 200}, remembered=["y" * 200] * 20)
    view, trimmed = N.budgeted_view(big, 100)
    trimmed = [k for k in trimmed if k != "ambient"]            # offline ambient colour now exists and, being optional, goes first (B4)
    assert trimmed and trimmed[0] != "avoid" and "remembered" in trimmed    # round 5: variety hints are trimmed last (ARC-10)
    assert "avoid" not in trimmed[:-1]
    assert view["beats"] and view["stop"] == big.stop and view["already_shown"] == big.model_view()["already_shown"]
    assert llm.estimate_tokens(json.dumps(view)) + 100 <= N.EF["uncached_budget_tokens"]["express"] or "speech.remembers" in trimmed
    small, none = N.budgeted_view(c, 0)
    assert none == [] and small == c.model_view()


def test_requests_record_what_was_trimmed():
    g = game()
    g.play("talk to the stallholder")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    req = N.build_request(dataclasses.replace(c, lane="express", avoid={"w": ["z" * 50] * 300}))
    assert "avoid" in req.metadata["trimmed"]


def test_usage_report_and_command():
    g = game()
    for i in range(40):
        g.play(LINES[i % len(LINES)])
    rep = EFF.report(g.store)
    assert rep["turns"] >= 30 and 0 < rep["calls_per_turn"] <= 1.5
    assert rep["cache_read_share"] > 0.5                              # the static prompt is read from cache
    assert rep["cost_is_estimate"] and rep["est_cost_per_turn_usd"] > 0
    assert rep["repair_rate"] < 0.1
    assert "model calls per turn" in g.play("/usage").text
