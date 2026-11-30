"""Phase 29 (Cost Optimization) acceptance tests: billing ledger, premium routing, allowances, plan economics."""
from runtime import cost as COST, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p29"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_only_committed_turns_are_billed():
    g = game()
    m0 = COST.ledger(g.store, NOW())["turns"]
    g.play("look around")
    g.play("/help")
    g.play("")
    assert COST.ledger(g.store, NOW())["turns"] == m0 + 1


def test_premium_scenes_fall_back_to_the_express_model_past_the_allowance():
    month = {"turns": 10, "premium": 0, "tokens": 0, "usd": 0}
    cfg = {"tier": "adventurer"}
    deluxe, cheap = N.NR["models"]["deliberate"], N.NR["models"]["express"]
    assert COST.route(cfg, month, "deliberate", deluxe, cheap) == (deluxe, "")
    month["premium"] = COST.PR["tiers"]["adventurer"]["premium_turns"]
    assert COST.route(cfg, month, "deliberate", deluxe, cheap) == (cheap, "premium allowance used")
    assert COST.route(cfg, month, "express", cheap, cheap) == (cheap, "")


def test_turn_allowance_and_token_cap_refuse_before_any_model_call():
    g = game()
    t = COST.PR["tiers"]["adventurer"]
    bill = g.store.get_meta("billing", {})
    bill[COST.month_key(NOW())] = {"turns": t["turns"], "premium": 0, "tokens": 0, "usd": 0}
    with g.store.tx() as db:
        g.store.set_meta("billing", bill, db)
    seq, calls = g.state["seq"], len(g.provider.calls)
    r = g.play("talk to the stallholder")
    assert r.kind == "limit" and g.state["seq"] == seq and len(g.provider.calls) == calls
    assert "turns" in g.play("/plan").text
    bill[COST.month_key(NOW())] = {"turns": 0, "premium": 0, "tokens": t["token_cap"], "usd": 0}
    with g.store.tx() as db:
        g.store.set_meta("billing", bill, db)
    assert g.play("look around").kind == "limit"


def test_every_plan_keeps_a_healthy_margin_at_full_use():
    e = COST.economics()
    assert 0 < e["per_lane_usd"]["express"] < e["per_lane_usd"]["deliberate"]
    for name, t in e["tiers"].items():
        assert t["margin_pct"] > 0.7, name
    turns = [COST.PR["tiers"][k]["turns"] for k in ("adventurer", "hero", "legend", "extreme")]
    assert turns == sorted(turns)


def test_ledger_counts_tokens_and_keeps_about_a_year():
    g = game()
    g.play("talk to the stallholder")
    m = COST.ledger(g.store, NOW())
    assert m["turns"] >= 2 and m["tokens"] > 0
    bill = {f"2025-{i:02d}": {"turns": 1, "premium": 0, "tokens": 0, "usd": 0} for i in range(1, 13)}
    bill.update({f"2024-{i:02d}": {"turns": 1, "premium": 0, "tokens": 0, "usd": 0} for i in range(1, 13)})
    with g.store.tx() as db:
        g.store.set_meta("billing", bill, db)
    g.play("look around")
    assert len(g.store.get_meta("billing")) <= 13


def test_renarration_is_capped_and_billed_without_counting_a_turn():
    """/renarrate respects the token cap and its tokens reach the ledger, but it is not a gameplay turn (review fix)."""
    g = game()
    g.play("I juggle")
    before = COST.ledger(g.store, NOW())
    assert g.play("/renarrate").kind == "command"
    after = COST.ledger(g.store, NOW())
    assert after["turns"] == before["turns"] and after["tokens"] >= before["tokens"]
    t = COST.PR["tiers"]["adventurer"]
    bill = g.store.get_meta("billing", {})
    bill[COST.month_key(NOW())] = dict(after, tokens=t["token_cap"])
    with g.store.tx() as db:
        g.store.set_meta("billing", bill, db)
    calls = len(g.provider.calls)
    assert g.play("/renarrate").kind == "limit" and len(g.provider.calls) == calls
