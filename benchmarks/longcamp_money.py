"""The long-campaign "money" check, as a pure function over the event log (W7-R2, ECO-04).

benchmarks/longcamp.py runs as a script, so its scoring cannot be imported by a test. This module holds the check itself;
benchmarks/longcamp.py calls it and runtime/tests/test_w7_longcamp.py proves it, with positive controls (real play streams
pass and the check examines something) and negative controls (injected minting, duplication and over-giving each fail).

What is checked, per event, from the stored changes only (never from the code that produced them):
  * every inventory key on every entity, not just the PC's copper;
  * a kind that may not create or destroy goods (everything outside CREATORS) nets to zero per key across entities;
  * `discover` creates exactly its own itype and quantity, within the rules' per-quantity limit and per place-and-day budget;
  * `consume` destroys exactly its own itype and quantity and never creates;
  * `economy` (a trader's trade and spending over a span, and an heir's inheritance) is a bounded creator: per span the coin
    and goods a group of people gain beyond what moves between them cannot exceed what the rules let a day of trade earn,
    times the days since each of them last had a trade event;
  * `create_entity` and `keepsake`/`life` introduce goods only within the rules' stock ranges and, for unique items, once;
  * `make` puts exactly the one item it names into its maker's pack, once;
  * `alter` changes a pack only to take (+1) or put down (-1) the one item it names, by its bearer, and only as the item leaves
    or reaches the place (its `loc` change in the same event): a thing moves between the place and a pack, it is not made;
  * no inventory count is negative (an `after` below zero);
  * unique items (ITM-...) are held by at most one entity in the final state.
The result says how much it examined, so a vacuous pass (nothing looked at) can fail the gate."""
from __future__ import annotations

import json
import math
import pathlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
# One rule for every kind the projector lets change an inventory (project.INVENTORY_KINDS) and for create_entity (a new
# entity's own goods); test_s7_goods_ledger_kinds holds the two lists together. "moves" nets to zero per key across entities.
LEDGER = {"transfer": "moves", "economy": "bounded by a day of trade", "discover": "creates its find", "consume": "destroys its use",
          "keepsake": "creates one unique item", "life": "creates one unique item", "make": "creates the item made, for its maker",
          "alter": "moves an item between the place and a pack", "create_entity": "creates within stock ranges"}
CREATORS = {k for k, v in LEDGER.items() if v != "moves"}
MIN_PER_DAY = 1440


def tag(b: str) -> str:
    """The violation class of one entry of check()["bad"]: 'unbalanced', 'economy_coin', 'unique_two_holders', ..."""
    parts = b.split(":")
    return parts[2] if b.startswith("money@") and len(parts) > 2 else parts[0]


def load_rules(root: pathlib.Path = ROOT) -> dict:
    r = root / "rules"
    return {"referee": json.loads((r / "referee.json").read_text()), "agendas": json.loads((r / "agendas.json").read_text()),
            "economy": json.loads((r / "economy.json").read_text()), "world": json.loads((r / "world.json").read_text())}


def day_gain_caps(rules: dict) -> tuple[int, int]:
    """(most coin, most of any one good) a trader can gain in one simulated day, from the rules alone."""
    eco, wr = rules["economy"], rules["world"]["economy"]
    stock = set(eco["stock_goods"])
    best = 0
    for sells in eco["role_sells"].values():
        best = max(best, sum(math.ceil(eco["prices_copper"].get(i, 1) * wr["price_ceiling"]) * wr["daily_sales"][1] for i in sells if i in stock))
    return best, wr["restock_per_day"]


def _num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else (0 if v is None else None)


def _nets(e: dict) -> dict[str, dict[str, int]]:
    """{key: {entity: delta}} for every integer inventory change of the event, plus a created entity's own inventory."""
    out: dict[str, dict[str, int]] = {}
    for c in e.get("changes", []):
        if not c["path"].startswith("inventory."):
            continue
        a, b = _num(c["before"]), _num(c["after"])
        if a is None or b is None:
            continue
        key = c["path"][len("inventory."):]
        out.setdefault(key, {})
        out[key][c["entity"]] = out[key].get(c["entity"], 0) + (b - a)
    if e["kind"] == "create_entity":
        ent = e["payload"]["entity"]
        for k, v in (ent.get("inventory") or {}).items():
            if isinstance(v, int):
                out.setdefault(k, {})
                out[k][ent["id"]] = out[k].get(ent["id"], 0) + v
    return out


def check(events, rules: dict, state: dict | None = None, prev: dict | None = None) -> dict:
    """Check a window of events (in seq order). `prev` carries per-entity last trade time between windows and is updated.
    Returns {"bad": [...], "examined": n_events_with_inventory_changes, "transfers": n, "pc_gains": n, "prev": {...}}."""
    prev = {} if prev is None else prev
    last_econ: dict[str, int] = prev.setdefault("last_econ", {})
    finds: dict = prev.setdefault("finds", {})
    ref, ag, wr = rules["referee"], rules["agendas"], rules["world"]["economy"]
    day_coin, day_goods = day_gain_caps(rules)
    qty_hi = ref["limits"]["discover_qty"][1]
    budget = ref["discover"]["per_location_per_day"]
    new_coin_cap = ag["trader_wealth_cap"]
    new_goods_cap = wr["max_stock"] + 4
    bad: list[str] = []
    examined = transfers = pc_gains = 0
    groups: dict[tuple, list] = {}                                   # economy events of one span: same time

    def flag(e, why):
        bad.append(f"money@{e['seq']}:{e['kind']}:{why}")

    for e in events:
        nets = _nets(e)
        for c in e.get("changes", []):                               # a count never goes below zero
            if c["path"].startswith("inventory.") and isinstance(c["after"], int) and c["after"] < 0:
                flag(e, f"negative:{c['entity']}.{c['path']}")
        if not nets:
            continue
        examined += 1
        kind, p = e["kind"], e["payload"]
        if kind == "transfer":
            transfers += 1
        if kind == "economy":
            groups.setdefault((e["t_start"], e["turn"]), []).append((e, nets))
            continue
        for key, per in nets.items():
            total = sum(per.values())
            if kind in CREATORS and kind != "create_entity":
                if kind == "discover":
                    ok = key == p.get("itype") and total == p.get("qty") and 0 < total <= qty_hi and set(per) == {p.get("entity")}
                    if ok:
                        k2 = f"{p.get('at')}|{e['t_start'] // MIN_PER_DAY}"
                        finds[k2] = finds.get(k2, 0) + 1
                        ok = finds[k2] <= budget
                    if not ok:
                        flag(e, f"discover:{key}:{total}")
                elif kind == "consume":
                    if not (key == p.get("itype") and total == -p.get("qty", 0) and set(per) == {p.get("entity")}):
                        flag(e, f"consume:{key}:{total}")
                elif kind in ("keepsake", "life"):
                    if not (key.startswith("ITM-") and total == 1):
                        flag(e, f"{kind}:{key}:{total}")
                elif kind == "make":
                    if not (key.startswith("ITM-") and key == p.get("item") and per == {p.get("entity"): 1}):
                        flag(e, f"make:{key}:{total}")
                elif kind == "alter":
                    op, step = p.get("op"), {"take": 1, "put": -1}.get(p.get("op"))
                    loc = [c for c in e.get("changes", []) if c["entity"] == key and c["path"] == "loc"]
                    moved = len(loc) == 1 and (loc[0]["before"] is not None, loc[0]["after"] is not None) == ((True, False) if op == "take" else (False, True))
                    if not (step and key == p.get("item") and per == {p.get("by"): step} and moved):
                        flag(e, f"alter:{key}:{total}")
            elif kind == "create_entity":
                lim = new_coin_cap if key == "copper" else (1 if key.startswith("ITM-") else new_goods_cap)
                if total > lim or total < 0:
                    flag(e, f"create:{key}:{total}")
            elif total != 0:                                          # every other kind moves goods, it does not make them
                flag(e, f"unbalanced:{key}:{total}")
        if kind != "transfer":
            pc = next((x["id"] for x in e.get("participants", []) if x["role"] == "actor" and x["id"].startswith("PC-")), None)
            if pc and nets.get("copper", {}).get(pc, 0) > 0:
                pc_gains += 1
    for (t, _turn), items in sorted(groups.items(), key=lambda kv: kv[0][0]):
        coin_gain = {}                                                # the span as a whole: what is gained beyond what moves between people
        goods_gain: dict[str, int] = {}
        allowed_days = 0.0
        for e, nets in items:
            ent = e["payload"]["entity"]
            days = max(1.0, (t - last_econ.get(ent, 0)) / MIN_PER_DAY)
            allowed_days += days
            for key, per in nets.items():
                if any(x != ent for x in per):
                    flag(e, f"economy_scope:{key}")
                d = sum(per.values())
                if key == "copper":
                    coin_gain[ent] = d
                elif not key.startswith("ITM-"):
                    goods_gain[key] = goods_gain.get(key, 0) + d
            last_econ[ent] = t
        total = sum(coin_gain.values())
        if total > allowed_days * day_coin:
            flag(items[0][0], f"economy_coin:{total}>{round(allowed_days * day_coin)}")
        for key, d in goods_gain.items():
            if d > allowed_days * day_goods:
                flag(items[0][0], f"economy_goods:{key}:{d}")
    if state is not None:
        held: dict[str, list[str]] = {}
        for eid, ent in state["entities"].items():
            for k, v in (ent.get("inventory") or {}).items():
                if k.startswith("ITM-") and v:
                    held.setdefault(k, []).append(eid)
                    if v > 1:
                        bad.append(f"unique_count:{k}x{v}@{eid}")
        for k, who in sorted(held.items()):
            if len(who) > 1:
                bad.append(f"unique_two_holders:{k}:{','.join(sorted(who))}")
    return {"bad": bad, "examined": examined, "transfers": transfers, "pc_gains": pc_gains, "prev": prev}
