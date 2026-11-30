"""Psychology: goals, motives and decisions (docs/systems/14_psychology.md).

Every NPC has goals, derived from canon: a livelihood from their role, safety, keeping their own secrets,
belonging (their faction and relationships), and the goals their ranked values imply. When the player asks for
something (to buy, to borrow, to keep a secret, for help), the NPC decides with a transparent utility: what the
request does for or against their goals, how they feel about the player (relationship axes and current
emotions), their temperament, the request's cost to them, and a small seeded variation so people are not
clockwork. The result is accept, accept with a condition, or decline, with a reason the NPC can state. A
decision that changes the world produces events (payment and goods, a loan and the debt it creates, a promise
to keep quiet). Feelings colour the decision but never decide it alone.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import affect as AFF
from . import personality as PER

ROOT = Path(__file__).resolve().parents[1]
PS = json.loads((ROOT / "rules" / "psychology.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
REQ = {k: re.compile(v, re.I) for k, v in PS["requests"].items()}


@dataclass
class Decision:
    request: str                 # sell | lend | keep_secret | help
    choice: str                  # accept | condition | decline
    score: float
    reasons: list[str]
    say: str
    conflicted: bool = False
    events: list[dict] = field(default_factory=list)   # proposed events (mechanics.ev shape)
    item: str | None = None
    qty: int = 0

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("events")
        return d


def goals(npc: dict, state: dict) -> list[dict]:
    out = [{"kind": "livelihood", "weight": 1.0 if ECON["role_sells"].get(npc.get("role"), []) else 0.5},
           {"kind": "safety", "weight": 0.8}]
    if any(c.get("about") == npc["id"] and c.get("sensitivity") == "secret" for c in state.get("claims", {}).values()):
        out.append({"kind": "keep_secret", "weight": 0.9})
    if npc.get("faction"):
        out.append({"kind": "belonging", "target": npc["faction"], "weight": 0.6})
    for i, v in enumerate(npc.get("psychology", {}).get("values", [])):
        g = PS["values_to_goals"].get(v)
        if g and g not in {x["kind"] for x in out}:
            out.append({"kind": g, "weight": round(0.9 - 0.2 * i, 2)})
    return out


GO_WHERE = re.compile(PS["go_look_where"], re.I)
GO_NOT_NOW = re.compile(PS["go_look_not_now"], re.I)


def request_kind(text: str) -> str | None:
    for k in ("rent", "treat", "teach", "buy", "sell", "lend", "keep_secret", "go_look", "help"):
        if REQ[k].search(text) and (k != "go_look" or GO_WHERE.search(text)):   # go and look: at something out of this room
            return k
    return None


def _noise(seed, npc_id: str, kind: str, sitting) -> float:
    """The small variation that keeps people from being clockwork, drawn once per (sitting, request kind): the same
    person asked the same thing in the same sitting answers the same way however it is worded, and on whatever turn
    (R7 BEH7-02/05: a per-turn draw let a refused request be re-rolled until it came up yes)."""
    h = int.from_bytes(hashlib.sha256(f"{seed}:decide:{npc_id}:{kind}:{sitting}".encode()).digest()[:4], "big")
    return (h / 2**32 - 0.5) * 2


def sitting_key(w, history: list[dict] | None = None) -> int:
    """Identifies the sitting a request is made in: the hour the conversation began (its first line, or now if this line
    opens it). A pause over the conversation gap starts a new sitting and so a new draw. Hour buckets keep the key steady
    when the first line was recorded a few minutes off the planning clock."""
    from . import willing as WILL
    sit = WILL.sitting(w, history or [])
    start = sit[0].get("t", w.now) if sit else w.now
    return start // PS["sitting_bucket_minutes"]


def _stolen_and_known(w, npc_id: str, key) -> str | None:
    """Why an honest trader will not buy `key` from the PC, or None: the PC came by it through theft and the trader would know,
    because it was stolen from them or they hold word of the PC as a thief (rules/theft.json `fence`)."""
    from .theft import TH as _TH
    acquired = getattr(w, "acquired", None)
    if not acquired or not isinstance(key, str):
        return None
    lifts = [r for r in acquired(w.pc, key) if r.method == "theft"]
    if not lifts:
        return None
    if any(r.frm == npc_id for r in lifts):
        return _TH["fence"]["theirs"]
    holds = getattr(w, "holds", None)
    thief = [cid for cid, c in (w.state.get("claims") or {}).items() if c.get("deed") == "theft" and c.get("about") == w.pc]
    if holds and any(holds(npc_id, cid) for cid in thief):
        return _TH["fence"]["known_thief"]
    return None


def decide(w, npc_id: str, kind: str, item: str | None = None, qty: int = 1, sitting=None) -> Decision:
    from . import mechanics as M
    st = w.state
    npc = st["entities"][npc_id]
    tr = PER.traits(npc, w.seed)
    rel = st["relationships"].get(f"{npc_id}|{w.pc}", {})
    felt = {e: i / 100 for e, i, t in AFF.felt(st, npc_id, w.now, w.pc) if t in (w.pc, None)}
    W = PS["weights"]
    gk = {g["kind"]: g["weight"] for g in goals(npc, st)}
    # The sign of each weight is fixed here, not left to the file: what goodwill adds, what ill-will and fear of the PC
    # take away. A threat leaves more fear and less respect, so it can never raise a score, whatever the magnitudes.
    up, down = (lambda k: abs(W[k])), (lambda k: -abs(W[k]))
    fear_of_pc = rel.get("fear", 0) + felt.get("fear", 0) * PS["felt_to_axis"]
    parts = {
        "trust": up("trust") * rel.get("trust", 0), "affection": up("affection") * rel.get("affection", 0),
        "respect": up("respect") * rel.get("respect", 0), "resentment": down("resentment") * max(0, rel.get("resentment", 0)),
        "fear": down("fear") * max(0, fear_of_pc),
        "warmth": W["warmth_trait"] * tr["warmth"], "gratitude": up("gratitude") * felt.get("gratitude", 0),
        "anger": down("anger") * felt.get("anger", 0), "suspicion": down("suspicion") * felt.get("suspicion", 0),
        "noise": W["noise"] * _noise(w.seed, npc_id, kind, sitting if sitting is not None else w.now // 1440)}
    from . import relationships as REL
    from . import social as SOC
    habits = npc.get("habits", {})
    if kind == "lend" and habits.get("wants_coin_first"):
        parts["burned"] = PS["burned"]
    if kind in ("lend", "keep_secret") and habits.get("trusts_pc_word"):
        parts["their_word"] = PS["their_word"]
    if REL.stage(st, npc_id, w.pc) in ("stranger", "acquaintance"):
        parts["rank"] = -SOC.SO["rank_gap_cost"] * max(0, SOC.rank(npc) - 1)
    from . import consequence as CQ
    rep = CQ.decision_part(st, w.region, npc_id, w.pc, w.now)       # what they have seen and heard of the PC (phase 22)
    if rep:
        parts["reputation"] = rep
    V = PS["veto"]                                   # what the NPC holds dear or dreads can outweigh even a close bond
    psy = npc.get("psychology", {})
    if set(psy.get("values", [])) & set(V["values"].get(kind, [])):
        parts["values"] = V["value_conflict"]
    if set(psy.get("fears", [])) & set(V["fears"].get(kind, [])):
        parts["fears"] = V["fear_conflict"]
    pc_inv = w.ent(w.pc).get("inventory", {})
    npc_inv = npc.get("inventory", {})
    events, condition, say_ok = [], "", ""
    if kind == "sell":
        sells = ECON["role_sells"].get(npc.get("role"), [])
        from .world import price as _price
        price = _price(npc, item or "") * qty
        if not item or item not in sells:
            return Decision(kind, "decline", -1, ["does not sell that"], f"does not sell {item or 'that'}", item=item, qty=qty)
        from .factions import laws
        from .world import _settlement
        town = _settlement(w.region, npc.get("loc") or "")
        if any(x["id"] == "banned_goods" and item in x.get("goods", []) for x in laws(st, town, w.now)):      # a law (phase 43)
            return Decision(kind, "decline", -1, ["the law forbids it"], f"will not sell {item}: the new law forbids it", item=item, qty=qty)
        if item in ECON["stock_goods"] and npc_inv.get(item, 0) < qty:
            return Decision(kind, "decline", -1, ["sold out"], f"has no {item.replace('_', ' ')} left to sell", item=item, qty=qty)
        from .consistency import can_carry
        from .peoples import carry_limit                 # the buyer's own frame, as the effect compiler holds it (phase 47)
        if item in ECON["stock_goods"] and not can_carry(pc_inv, item, qty, limit=carry_limit(w.state, w.pc, getattr(w, "difficulty", None))):
            return Decision(kind, "decline", -1, ["the PC cannot carry it"], "sees the PC cannot carry any more", item=item, qty=qty)
        if pc_inv.get("copper", 0) < price:
            return Decision(kind, "decline", -1, ["the PC cannot pay"], f"wants {price} copper, more than the PC has", item=item, qty=qty)
        parts["livelihood"] = W["livelihood"] * gk.get("livelihood", 0.5) * PS["livelihood_mult"]
        say_ok = f"sells {qty} {item.replace('_', ' ')} for {price} copper"
    elif kind == "lend":
        amount = qty
        have = npc_inv.get("copper", 0)
        if amount <= 0 or amount > have:
            return Decision(kind, "decline", -1, ["cannot spare it"], "cannot spare that much coin", item=item, qty=qty)
        if amount > have * PS["loan_max_share"]:
            parts["cost"] = W["cost"] * PS["over_share_cost_mult"]
        else:
            parts["cost"] = W["cost"] * amount / max(1, have)
        parts["caution"] = W["caution_trait"] * tr["caution"]
        say_ok = f"lends {amount} copper, to be repaid within {PS['loan_days']} days"
        condition = f"lends it only against the PC's word to repay within {PS['loan_days']} days"
    elif kind == "keep_secret":
        parts["honesty"] = W["honesty_trait"] * tr["honesty"]
        say_ok = "agrees to keep it quiet"
        condition = "will keep quiet, but only if nobody asks them under oath"
    elif kind == "rent":                               # phase 36: a room of one's own, paid by the week
        from . import home as HOME
        if (npc.get("role") or "") not in HOME.HM["landlord_roles"]:
            return Decision(kind, "decline", -1, ["has no rooms"], "has no rooms to let", item=item, qty=qty)
        rent = HOME.HM["rent_per_week"]
        if pc_inv.get("copper", 0) < rent:
            return Decision(kind, "decline", -1, ["the PC cannot pay"], f"wants {rent} copper a week, more than the PC has", item=item, qty=qty)
        parts["livelihood"] = W["livelihood"] * gk.get("livelihood", 0.5) * PS["livelihood_mult"]
        say_ok = f"lets the PC a room for {rent} copper a week"
    elif kind == "treat":                              # phase 32: a healer tends the PC's worst untreated wound
        from . import conditions as CDN
        if (npc.get("role") or "") not in CDN.CD["healer_roles"]:
            return Decision(kind, "decline", -1, ["is no healer"], "is no healer and says so", item=item, qty=qty)
        open_ = [(cid, c) for cid, c in sorted(CDN.active(w.ent(w.pc)).items()) if c["status"] == "active" and not c.get("treated")]
        if not open_:
            return Decision(kind, "decline", -1, ["nothing to tend"], "sees nothing that needs tending", item=item, qty=qty)
        order = [s["name"] for s in CDN.CD["severity"]]
        item = max(open_, key=lambda x: order.index(x[1]["kind"]))[0]
        parts["cost"] = W["cost"] * PS["treat_cost_share"]
        say_ok = "tends the PC's wound and says how long it will take to mend"
        condition = "will see to it once their own work is done"
    elif kind == "teach":                              # phase 23: a craft's basics, from someone who has it
        from . import progression as PROG
        skill = PROG.teaches(npc)
        T = PROG.PG["teach"]
        if not skill:
            return Decision(kind, "decline", -1, ["has nothing to teach"], "has no craft the PC could learn from them", item=item, qty=qty)
        pc = w.ent(w.pc)
        from .peoples import teach_extra                 # a master of a trade their people excel at teaches further (phase 47)
        if PROG.rank_of(pc, skill) >= T["below_rank"] + teach_extra(st, npc_id, skill):
            return Decision(kind, "decline", -1, ["taught all they can"], "says the PC knows the basics now; the rest comes with practice",
                            item=skill, qty=qty)
        if not PROG.rested(pc, skill, w.now):
            return Decision(kind, "decline", -1, ["too soon"], "says that is enough for one sitting; come back later", item=skill, qty=qty)
        item = skill
        parts["cost"] = W["cost"] * PS["teach_cost_share"]
        say_ok = f"teaches the PC the basics of {PROG.name(skill)} for an hour"
        condition = "will teach once their own work is done"
    elif kind == "buy":                                # phase 45: the PC offers something for sale; the price is the buyer's to name
        ents = st["entities"]
        thing = ents.get(item) if isinstance(item, str) and item.startswith("ITM-") else None
        from .theft import TH as _TH                   # a fence buys anything, stolen or not, for less (rules/theft.json `fence`)
        fence = npc.get("role") in _TH["fence"]["roles"]
        if not ECON["role_sells"].get(npc.get("role")) and not fence:
            return Decision(kind, "decline", -1, ["is no trader"], "is no trader and has no use for it", item=item, qty=qty)
        if thing is not None:
            if pc_inv.get(item) != 1:
                return Decision(kind, "decline", -1, ["nothing offered"], "sees nothing of the kind in the PC's hands", item=item, qty=qty)
            if thing.get("owner") == npc_id:
                return Decision(kind, "decline", -1, ["their own"], "says that is theirs already, and wants it back", item=item, qty=qty)
            price, what = int((thing.get("value") or 0) * (_TH["fence"]["rate"] if fence else PS["buy_made_rate"])), thing["name"]
        else:
            if not item or item not in ECON["stock_goods"] or not fence and item not in ECON["role_sells"].get(npc.get("role"), []):
                return Decision(kind, "decline", -1, ["does not deal in that"], "does not deal in that", item=item, qty=qty)
            if not isinstance(pc_inv.get(item), int) or pc_inv.get(item, 0) < qty:
                return Decision(kind, "decline", -1, ["nothing offered"], "sees the PC has none to sell", item=item, qty=qty)
            if fence:
                price, what = int(ECON["prices_copper"].get(item, 0) * qty * _TH["fence"]["rate"]), f"{qty} {item.replace('_', ' ')}"
            else:
                from .world import price as _price
                restocked = {**npc, "inventory": {**npc_inv, item: (npc_inv.get(item) or 0) + qty}}   # bid on the shelf as it will stand:
                price, what = int(_price(restocked, item) * qty * PS["buy_goods_rate"]), f"{qty} {item.replace('_', ' ')}"
        if not fence and (why := _stolen_and_known(w, npc_id, item)):
            return Decision(kind, "decline", -1, ["stolen goods"], why, item=item, qty=qty)
        if price < 1:
            return Decision(kind, "decline", -1, ["worth nothing"], "would not give a copper for it", item=item, qty=qty)
        if (npc_inv.get("copper") or 0) < price:
            return Decision(kind, "decline", -1, ["cannot afford it"], "cannot spare the coin for it just now", item=item, qty=qty)
        parts["livelihood"] = W["livelihood"] * gk.get("livelihood", 0.5) * PS["livelihood_mult"]
        say_ok = f"will give {price} copper for {what}"
    elif kind == "go_look":                            # phase 45: asked to go and see about something outside. Theirs to decide:
        from . import place as PL                      # their post, their caution and what they make of the PC all weigh
        from . import willing as WILL
        outside = st["entities"].get(st["entities"].get(npc.get("loc") or "", {}).get("parent") or "")
        if (npc.get("jailed_until") or 0) > w.now:       # confined: what they would like to do is not what they can
            return Decision(kind, "decline", -1, ["confined"], "cannot go anywhere: they are held in the cells", item=item, qty=qty)
        if not outside or PL.bedbound(npc):
            return Decision(kind, "decline", -1, ["cannot go"], "is in no position to go and look" if outside else "can see for themselves from here",
                            item=item, qty=qty)
        parts["cost"] = W["cost"] * PS["go_look_cost_share"]
        parts["caution"] = W["caution_trait"] * tr["caution"]
        if WILL.on_duty(npc, w.now):
            parts["duty"] = -PS["go_look_duty"]
        from . import effects as FXC
        if FXC.heard_nearby(st, npc["loc"], w.now, PS["go_look_heard_minutes"]):   # there really was something to hear
            parts["cause"] = PS["go_look_cause"]
        say_ok = f"goes out to have a look, into {outside['name']}"
        condition = "will have a look later, when their work allows; stays where they are for now"
    elif kind in ("intimate", "kiss", "close"):        # phase 48: closeness is theirs alone to give (runtime/discretion.py)
        from . import discretion as DISC
        early = DISC.decision_gate(w, npc_id, kind, tr)
        if early:
            return Decision(kind, "decline", -1, [early[0]], early[1], item=item, qty=qty)
        parts.update(DISC.decision_parts(w, npc_id, kind, tr))
        say_ok = "says yes"
    else:  # help
        parts["cost"] = W["cost"] * PS["help_cost_share"]
        say_ok = "agrees to help with what they know or can do here"
        condition = "will help once their own work is done"
    score = round(sum(parts.values()), 3)
    # the stated reasons are the largest contributors, biggest first (R7 BEH7-06): "do not trust the PC" is said only
    # when trust, not the cost of the loan, is what decided it
    pos = sorted((k for k, v in parts.items() if v > 0.05 and k != "noise"), key=lambda k: (-parts[k], k))
    neg = sorted((k for k, v in parts.items() if v < -0.05 and k != "noise"), key=lambda k: (parts[k], k))
    conflicted = bool(pos and neg)
    if kind in ("sell", "buy"):
        choice = "accept" if score >= PS["sell_floor"] else "decline"            # trade is the default unless feelings run hot
    elif kind in ("intimate", "kiss", "close"):        # phase 48: a yes or a no, never a condition
        from .discretion import accept_at
        choice = "accept" if score >= accept_at(kind) else "decline"
    elif score >= PS["accept_at"]:
        choice = "accept"
    elif score >= PS["accept_at"] - PS["condition_band"] and condition:
        choice = "condition"
    else:
        choice = "decline"
    reasons = (pos if choice != "decline" else neg)[:2] or ["their own judgement"]
    why = " and ".join((PS["reason_phrases_neg"] if choice == "decline" and r in PS["reason_phrases_neg"] else PS["reason_phrases"]).get(r, r)
                       for r in reasons)
    say = say_ok if choice == "accept" else (condition if choice == "condition" else f"declines, because they {why}")
    here = w.ent(w.pc)["loc"]
    if choice == "accept" and kind == "sell":
        from .world import price as _price
        price = _price(npc, item) * qty
        pc_c, npc_c = pc_inv.get("copper", 0), npc_inv.get("copper")
        events.append(M.ev("transfer", {"itype": "copper", "qty": price, "from": w.pc, "to": npc_id, "for": item, "method": "sale"}, minutes=1,
                           changes=[(w.pc, "inventory.copper", "inc", pc_c, pc_c - price),
                                    (npc_id, "inventory.copper", "inc", npc_c, (npc_c or 0) + price)],
                           participants=[(w.pc, "actor"), (npc_id, "target")], summary=f"PC pays {npc['name']} {price} copper", loc=here))
        if item in ECON["stock_goods"]:                 # goods and payment are one sale: the goods leg cites the payment (P2)
            from .effects import deal_token
            events[-1]["_deal"] = deal_token(npc_id, w.pc, item, qty, price)
            have_i, pc_i = npc_inv.get(item, 0), pc_inv.get(item)
            events.append(M.ev("transfer", {"itype": item, "qty": qty, "from": npc_id, "to": w.pc, "method": "purchase"}, minutes=0,
                               changes=[(npc_id, f"inventory.{item}", "inc", have_i, have_i - qty),
                                        (w.pc, f"inventory.{item}", "inc", pc_i, (pc_i or 0) + qty)],
                               participants=[(npc_id, "actor"), (w.pc, "target")], summary=f"{npc['name']} hands over {qty} {item}", loc=here))
            events[-1]["_deal"] = events[-2]["_deal"]
    elif choice == "accept" and kind == "buy":
        from . import effects as FXC
        events += FXC.sold(st, w.pc, npc_id, item, qty, price, here)
    elif choice == "accept" and kind == "go_look":
        from . import effects as FXC
        events += FXC.steps_out(st, npc_id, st["entities"][npc["loc"]]["parent"], FXC.STEPS_OUT)
    elif choice == "accept" and kind == "lend":
        have, pc_c = npc_inv.get("copper", 0), pc_inv.get("copper")
        events.append(M.ev("transfer", {"itype": "copper", "qty": qty, "from": npc_id, "to": w.pc, "method": "loan"}, minutes=1,
                           changes=[(npc_id, "inventory.copper", "inc", have, have - qty), (w.pc, "inventory.copper", "inc", pc_c, (pc_c or 0) + qty)],
                           participants=[(npc_id, "actor"), (w.pc, "target")], summary=f"{npc['name']} lends the PC {qty} copper", loc=here))
        events.append({"_debt": (npc_id, qty, w.now + PS["loan_days"] * 1440)})
    elif choice == "accept" and kind == "rent":
        from . import home as HOME
        rent = HOME.HM["rent_per_week"]
        pc_c, npc_c = pc_inv.get("copper", 0), npc_inv.get("copper")
        events.append(M.ev("transfer", {"itype": "copper", "qty": rent, "from": w.pc, "to": npc_id, "for": "rent", "method": "rent"}, minutes=1,
                           changes=[(w.pc, "inventory.copper", "inc", pc_c, pc_c - rent), (npc_id, "inventory.copper", "inc", npc_c, (npc_c or 0) + rent)],
                           participants=[(w.pc, "actor"), (npc_id, "target")], summary=f"PC pays {npc['name']} the rent", loc=here))
        cur = HOME.home(st, w.pc)
        start = cur["paid_until"] if cur and cur["loc"] == npc.get("home_loc") and cur["paid_until"] > w.now else w.now
        new = {"loc": npc.get("home_loc") or here, "landlord": npc_id, "status": "rented", "paid_until": start + HOME.HM["rent_days"] * 1440, "rent": rent}
        events.append(M.ev("tenancy", {"entity": w.pc, **new}, changes=[(w.pc, "home", "set", cur, new)], participants=[(w.pc, "actor"), (npc_id, "target")],
                           summary="the PC has a room", loc=here, salience=2))
        if not HOME.stash_id(st, w.pc):
            n = 1 + max([int(k.split("-")[1]) for k in st["entities"] if k.startswith("ITM-")] or [0])
            events.append(M.ev("create_entity", {"entity": {"id": f"ITM-{n:06d}", "type": "item", "name": "your stash", "stash_of": w.pc,
                                                            "loc": new["loc"], "inventory": {}}}, summary="a place to keep things",
                               visibility="private"))
    elif choice == "accept" and kind == "treat":
        from . import conditions as CDN
        c = w.ent(w.pc)["conditions"][item]
        new = CDN.treated(c, w.now)
        events.append(M.ev("condition", {"entity": w.pc, "cid": item, "status": new["status"], "kind": new["kind"], "site": new["site"],
                                         "why": "treated", "by": npc_id}, minutes=CDN.CD["treat_minutes"],
                           changes=[(w.pc, f"conditions.{item}", "set", c, new)], participants=[(w.pc, "target"), (npc_id, "actor")],
                           summary=f"{npc['name']} tends a {new['kind']}", loc=here, salience=2))
    elif choice == "accept" and kind == "teach":
        from . import progression as PROG
        events.append(PROG.event(w.ent(w.pc), item, PROG.PG["teach"]["gain"], "taught", w.now, teacher=npc_id,
                                 minutes=PROG.PG["teach"]["minutes"]))
    elif choice == "accept" and kind == "keep_secret":
        events.append({"_promise": (npc_id, w.pc, "Keeps quiet about what passed between them.")})
    return Decision(kind, choice, score, reasons, say, conflicted, events, item, qty)
