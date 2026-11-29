"""Cost optimization: what a turn costs, what a plan earns, and routing that keeps both in bounds
(docs/systems/29_cost_optimization.md).

Billing is per committed turn (commands, clarifications, confirmations and failed turns are free). A small
ledger per calendar month (operator metadata, not canon) counts billable turns, premium (deliberate-lane)
turns, tokens and model spend. Routing reads it: a deliberate scene past the plan's premium allowance is
written by the express model instead; past the plan's turn allowance or token cap the turn is refused before
any model call. `economics` turns rules/pricing.json token profiles and lane mix into cost per turn and margin
per plan, so price changes and model changes are a rules edit with the margins recomputed.
"""
from __future__ import annotations

from . import llm

PR = llm.PRICING


def tier(config: dict) -> tuple[str, dict]:
    name = config.get("tier") or PR["default_tier"]
    return name, PR["tiers"].get(name, PR["tiers"][PR["default_tier"]])


def month_key(now_iso: str) -> str:
    return now_iso[:7]


def ledger(store, now_iso: str) -> dict:
    return store.get_meta("billing", {}).get(month_key(now_iso), {"turns": 0, "premium": 0, "tokens": 0, "usd": 0.0})


def record(store, now_iso: str, lane: str, premium: bool, usage: list[dict], turn: bool = True, db=None) -> dict:
    """Count one committed turn and its model usage. With turn=False only the usage is counted (a re-narration is not a
    gameplay turn, but its tokens are real). With `db` the caller holds the write transaction (Store.commit_turn counts
    the turn in the transaction that commits it, so a crash can neither lose nor double the count)."""
    if db is None:
        with store.tx() as db:                           # read-modify-write under one write lock: concurrent writers cannot lose an update
            return record(store, now_iso, lane, premium, usage, turn, db)
    bill = store.get_meta("billing", {})
    m = bill.setdefault(month_key(now_iso), {"turns": 0, "premium": 0, "tokens": 0, "usd": 0.0})
    m["turns"] += int(turn)
    m["premium"] += int(premium)
    m["tokens"] += sum(u["input_tokens"] + u["cache_read_tokens"] + u["cache_write_tokens"] + u["output_tokens"] for u in usage)
    m["usd"] = round(m["usd"] + sum(u["cost_usd"] for u in usage), 6)
    for k in sorted(bill)[:-13]:                         # keep about a year
        del bill[k]
    store.set_meta("billing", bill, db)
    return m


def admit(config: dict, month: dict) -> str | None:
    """None if the turn may run, else the reason it may not (before any model call)."""
    _, t = tier(config)
    if PR["over_allowance"] == "block" and month["turns"] >= t["turns"]:
        return "turns"
    if month["tokens"] >= t["token_cap"]:
        return "tokens"
    return None


def over_token_cap(config: dict, month: dict) -> bool:
    """The month's token safety cap is reached. Checked on its own wherever the turn cap is lifted or does not apply:
    `admit` returns "turns" before it looks at tokens."""
    return month["tokens"] >= tier(config)[1]["token_cap"]


def renarrate_left(store, game_day: int) -> int:
    """Re-narrations still allowed on this game day (a per-campaign cap that keeps the premium model from being a loop)."""
    used = store.get_meta("renarrate_days", {})
    return PR.get("renarrate_per_day", 10) - used.get(str(game_day), 0)


def route(config: dict, month: dict, lane: str, model: str, express_model: str) -> tuple[str, str]:
    """(model, reason): the premium model only while the plan's premium allowance lasts."""
    _, t = tier(config)
    if lane == "deliberate" and model != express_model and month["premium"] >= t["premium_turns"]:
        return express_model, "premium allowance used"
    return model, ""


def turn_cost(profile: list[dict]) -> float:
    return sum(llm.price(p["model"], llm.Usage(p["input"], p["cache_read"], p["cache_write"], p["output"])) for p in profile)


def economics() -> dict:
    """Expected model cost per billable turn and per-plan margins at full use of the allowance."""
    prof, mix = PR["turn_profiles"], PR["lane_mix"]
    per_lane = {"reflex": 0.0, "express": turn_cost(prof["express"]), "deliberate": turn_cost(prof["deliberate"])}
    model_turn = sum(mix[k] * per_lane[k] for k in mix) * (1 + prof["repair_overhead"])
    out = {"per_lane_usd": {k: round(v, 6) for k, v in per_lane.items()}, "model_usd_per_turn": round(model_turn, 6), "tiers": {}}
    for name, t in PR["tiers"].items():
        wanted = t["turns"] * mix["deliberate"]
        rich = min(t["premium_turns"], wanted)          # deliberate scenes past the allowance are written by the express model
        model = (t["turns"] * mix["express"] * per_lane["express"] + rich * per_lane["deliberate"]
                 + (wanted - rich) * per_lane["express"]) * (1 + prof["repair_overhead"])
        infra = t["turns"] * PR["infra_usd_per_turn"]
        fee = t["usd"] * PR["payment_fee"]["pct"] + PR["payment_fee"]["fixed_usd"]
        cost = model + infra + fee
        out["tiers"][name] = {"price": t["usd"], "turns": t["turns"], "model_usd": round(model, 2), "infra_usd": round(infra, 2),
                              "fees_usd": round(fee, 2), "margin_usd": round(t["usd"] - cost, 2),
                              "margin_pct": round((t["usd"] - cost) / t["usd"], 3)}
    return out


def plan_lines(config: dict, month: dict) -> str:
    name, t = tier(config)
    return (f"Plan {name}: {month['turns']} of {t['turns']} turns this month, {month['premium']} of {t['premium_turns']} "
            f"rich scenes, {month['tokens']:,} of {t['token_cap']:,} tokens.")
