"""Efficiency: model calls and tokens per committed turn (docs/systems/26_efficiency.md).

Reads the usage ledger (every model call, committed or not) and scene metadata, and reports what a turn costs
in calls and tokens by purpose and lane: how much of the prompt was read from cache, how much repair and
regeneration added, and an estimated dollar cost from rules/pricing.json. Offline (scripted provider) the
token counts are estimates; live they are the API's own counts.
"""
from __future__ import annotations

from . import llm
from .narration import EF


def report(store, window: int | None = None) -> dict:
    window = window or EF["report_window_turns"]
    last = store.last_turn()
    since = max(0, last - window)
    turns = max(1, last - since)
    lanes: dict[str, int] = {}
    for sc in store.recent_scenes(window):
        if sc["turn"] > since:
            lane = sc["meta"].get("lane", "?")
            lanes[lane] = lanes.get(lane, 0) + 1
    by: dict[str, dict] = {}
    cost, estimated = 0.0, False
    for purpose, model, i, r, w, o, usd in store.db.execute(
            "SELECT purpose, model, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, cost_usd FROM usage "
            "WHERE turn IS NULL OR turn > ?", (since,)):
        d = by.setdefault(purpose, {"calls": 0, "input": 0, "cache_read": 0, "cache_write": 0, "output": 0})
        d["calls"] += 1
        d["input"] += i
        d["cache_read"] += r
        d["cache_write"] += w
        d["output"] += o
        if usd:
            cost += usd
        else:                                          # scripted or unpriced: estimate from list prices
            estimated = True
            try:
                cost += llm.price(model, llm.Usage(i, r, w, o))
            except KeyError:
                pass
    calls = sum(d["calls"] for d in by.values())
    prompt = sum(d["input"] + d["cache_read"] + d["cache_write"] for d in by.values())
    first = by.get("narration", {}).get("calls", 0)
    extra = sum(by.get(p, {}).get("calls", 0) for p in ("repair", "regenerate"))
    return {"turns": turns, "lanes": lanes, "calls_per_turn": round(calls / turns, 3),
            "uncached_input_per_turn": round(sum(d["input"] for d in by.values()) / turns, 1),
            "output_per_turn": round(sum(d["output"] for d in by.values()) / turns, 1),
            "cache_read_share": round(sum(d["cache_read"] for d in by.values()) / prompt, 3) if prompt else 0.0,
            "repair_rate": round(extra / first, 3) if first else 0.0,
            "est_cost_per_turn_usd": round(cost / turns, 6), "cost_is_estimate": estimated, "by_purpose": by}


def lines(rep: dict) -> str:
    lanes = ", ".join(f"{k} {v}" for k, v in sorted(rep["lanes"].items()))
    return (f"Last {rep['turns']} turns ({lanes}): {rep['calls_per_turn']} model calls per turn, "
            f"{rep['uncached_input_per_turn']:.0f} uncached prompt tokens and {rep['output_per_turn']:.0f} output tokens per turn, "
            f"{rep['cache_read_share']:.0%} of prompt read from cache, repair rate {rep['repair_rate']:.0%}, "
            f"{'about ' if rep['cost_is_estimate'] else ''}${rep['est_cost_per_turn_usd']:.5f} per turn"
            f"{' (estimated: offline token counts)' if rep['cost_is_estimate'] else ''}.")
