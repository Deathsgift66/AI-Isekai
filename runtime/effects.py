"""The shared effect core (docs/systems/effect_core.md; docs/proposals/outclass_ai_dungeon_v1.md section 3.2).

This module is the only code that turns effects into proposed events. It has two profiles:

* `legacy` (stage E0): the referee's eleven whitelisted effect types (`time`, `pc_move`, `give_pc`, `take_pc`,
  `discover`, `pc_hurt`, `npc_hurt`, `relate`, `npc_leave`, `consume`, `clue`). Its body is the former
  `referee.compile_effects`, moved here unchanged; `referee.compile_effects` is a thin wrapper. An equivalence test
  against a frozen copy of the old function (CC-2) proves byte-identical events and `dropped` lists.
* `typed` (stage E1): the typed effect algebra (`rules/effects.json` `fx`). Every effect is validated in code
  (`validate`: schema, canon, causality, prerequisite, authority, conservation, plausibility budget) before it is
  compiled, and the compiled events pass the authorisation ledger (`agency.ledger`) or nothing is compiled. A failed
  check is a `Finding` with a reason the narrator can show; nothing is dropped in silence. An ambition over the
  plausibility budget becomes a typed `project` effect (compiled onto the quest graph in stage E2, once quest Q1-Q2
  exist); it is never granted.

Pure functions of the world view: nothing here writes canon. The projector never reads this module or
`rules/effects.json`, so neither is part of `rules_version` (project.REPLAY_CODE, REPLAY_RULES).

Not built here (later stages): the model ruling path, signatures, precedents and world laws (E2, E3); the `alter`
and `ruling` kinds (with the hashed `mechanics.json` `effects` block); capability grants (the `ability` step of
`combat_system_v1.md` section 15); projects as quest threads (quest Q1-Q2).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import mechanics as M
from . import region as R
from . import referee as RFM

ROOT = Path(__file__).resolve().parents[1]
FX = json.loads((ROOT / "rules" / "effects.json").read_text())
ECON = json.loads((ROOT / "rules" / "economy.json").read_text())
WAGE = json.loads((ROOT / "rules" / "outcomes.json").read_text())["runtime"]["wage"]   # what a day's help is paid (read only)


# ======================================================================================================
# Stage E0: the legacy profile (the referee's whitelist), moved here from referee.compile_effects unchanged
# ======================================================================================================

def compile_legacy(w: M.World, effects: list[dict], target_id: str | None, *, trusted: bool = False,
                   spared: list | None = None) -> tuple[list[dict], list[str]]:
    """Validate whitelisted effects against bounds and presence and turn them into proposed events. Only the
    engine's own (grammar) proposals are `trusted` to mark a transfer covert. A hurt that the hp floor clamps to nothing
    makes no event; its target is appended to `spared` so the words never say the blow landed (CBT-05)."""
    RF, ITYPE_RE, discover_budget_left = RFM.RF, RFM.ITYPE_RE, RFM.discover_budget_left
    _clue_ok, _same_settlement_place = RFM._clue_ok, RFM._same_settlement_place
    L = RF["limits"]
    present = {p["id"]: p for p in w.present()}
    pc = w.ent(w.pc)
    here = w.here()["id"]
    events, dropped = [], []
    inv = dict(pc.get("inventory", {}))
    npc_inv = {k: dict(v.get("inventory", {})) for k, v in present.items()}
    hp = {w.pc: pc.get("hp")} | {k: v.get("hp") for k, v in present.items()}
    minutes = 0

    def bounded(v, lo_hi):
        return isinstance(v, int) and lo_hi[0] <= v <= lo_hi[1]

    # a purchase the engine proposed (referee: a payment `for` goods, and those goods handed over by the same person):
    # its two legs are one deal (provenance, P2); anything else handed to the PC here says nothing of how
    bought = {(fx.get("npc"), fx.get("for")) for fx in effects if trusted and fx.get("type") == "take_pc" and fx.get("for")}

    for fx in effects:
        t = fx.get("type")
        if t == "time" and bounded(fx.get("minutes"), L["time_minutes"]):
            minutes += fx["minutes"]
        elif t in ("give_pc", "take_pc") and fx.get("npc") in present and bounded(fx.get("qty"), L["transfer_qty"]):
            itype = fx.get("itype", "copper")
            if not isinstance(itype, str) or not ITYPE_RE.fullmatch(itype):   # an item id or anything else the schema refuses
                dropped.append(f"{t}: {str(itype)[:24]!r} is not an item type")
                continue
            src, dst = (fx["npc"], w.pc) if t == "give_pc" else (w.pc, fx["npc"])
            src_inv = inv if src == w.pc else npc_inv[src]
            dst_inv = inv if dst == w.pc else npc_inv[dst]
            have = src_inv.get(itype, 0)
            if have < fx["qty"]:
                dropped.append(f"{t}: {src} lacks {fx['qty']} {itype}")
                continue
            if dst == w.pc:                              # the same carrying limit as buying or finding things
                from .consistency import can_carry
                from .peoples import carry_limit         # a people's frame (phase 47)
                if not can_carry(inv, itype, fx["qty"], limit=carry_limit(w.state, w.pc, getattr(w, "difficulty", None))):
                    dropped.append(f"{t}: the PC cannot carry {fx['qty']} more {itype}")
                    continue
            before_dst = dst_inv.get(itype)
            covert = trusted and bool(fx.get("covert"))          # unnoticed: the other party does not perceive it
            if covert and dst == w.pc and itype == "copper":     # a lift takes only what the victim has on them today (theft.py)
                from . import theft as TF
                lifted = sum(e["payload"]["qty"] for e in events if e.get("kind") == "transfer" and (e.get("payload") or {}).get("method") == "theft"
                             and e["payload"].get("from") == src and e["payload"].get("itype") == "copper")
                if lifted + fx["qty"] > TF.carried(w, w.ent(src)):
                    dropped.append(f"{t}: {src} does not carry that much on them")
                    continue
            paid_for = fx.get("for") if trusted and isinstance(fx.get("for"), str) and ITYPE_RE.fullmatch(fx["for"]) else None
            deal = (fx["npc"], paid_for if paid_for else itype)
            sale = trusted and not covert and deal in bought and (paid_for or t == "give_pc")
            method = "theft" if covert else ("sale" if paid_for else "purchase") if sale else "unknown"
            events.append(M.ev("transfer", {"itype": itype, "qty": fx["qty"], "from": src, "to": dst, "method": method}
                               | ({"covert": True} if covert else {}) | ({"for": paid_for} if paid_for else {}), minutes=0,
                               changes=[(src, f"inventory.{itype}", "inc", have, have - fx["qty"]),
                                        (dst, f"inventory.{itype}", "inc", before_dst, (before_dst or 0) + fx["qty"])],
                               participants=[(w.pc, "actor"), (fx["npc"], "mentioned" if covert else "target")],
                               summary=TB["theft"]["summary"].format(qty=fx["qty"], itype=itype) if method == "theft" and dst == w.pc
                               else f"{fx['qty']} {itype} change hands", loc=here, visibility="private" if covert else "local"))
            if sale:
                events[-1]["_deal"] = deal_token(*deal)
            src_inv[itype] = have - fx["qty"]
            dst_inv[itype] = (before_dst or 0) + fx["qty"]
        elif t == "discover" and fx.get("itype") in RF["discover"]["itypes"] and bounded(fx.get("qty"), L["discover_qty"]):
            itype = fx["itype"]
            from .consistency import can_carry
            if not discover_budget_left(w.state, here, w.now) or any(e["kind"] == "discover" for e in events):
                dropped.append("discover: nothing more to find here this week")
                continue
            from .peoples import carry_limit             # a people's frame (phase 47)
            if not can_carry(inv, itype, fx["qty"], limit=carry_limit(w.state, w.pc, getattr(w, "difficulty", None))):
                dropped.append("discover: cannot carry")
                continue
            before = inv.get(itype)
            events.append(M.ev("discover", {"entity": w.pc, "itype": itype, "qty": fx["qty"], "at": here}, minutes=0,
                               changes=[(w.pc, f"inventory.{itype}", "inc", before, (before or 0) + fx["qty"])],
                               participants=[(w.pc, "actor")], summary=f"PC finds {fx['qty']} {itype}", loc=here, salience=2))
            inv[itype] = (before or 0) + fx["qty"]
        elif t in ("pc_hurt", "npc_hurt") and bounded(fx.get("amount"), L["hurt"]):
            who = w.pc if t == "pc_hurt" else fx.get("npc")
            if who not in hp or hp[who] is None:
                dropped.append(f"{t}: no such target")
                continue
            lethal = who == w.pc and getattr(w, "lethal", False)   # the PC can die only of a risk the player confirmed (phase 41)
            felled = FELL_NPCS and t == "npc_hurt" and trusted     # a blow the PC's own fight lands: 0 hp is down, not dead (MORT-03)
            if felled and hp[who] == 0:                            # a blow on someone already down kills them (2026-11-22, owner)
                if (w.state["entities"].get(who) or {}).get("status", "alive") != "alive":
                    dropped.append(f"{t}: {who} is beyond harm")
                    continue
                events.append(M.ev("status_change", {"entity": who, "from": "alive", "to": "dead"}, minutes=0,
                                   changes=[(who, "status", "set", "alive", "dead")], participants=[(who, "target"), (w.pc, "actor")],
                                   summary=f"{w.state['entities'][who].get('name', 'someone')} is killed", loc=here, salience=3))
                continue
            amount = min(fx["amount"], max(0, hp[who] - (0 if lethal or felled else 1)))
            if amount <= 0:
                if spared is not None:
                    spared.append(who)
                continue
            by = w.pc if t == "npc_hurt" else (target_id if target_id in present else None)
            parts = [(who, "target")] + ([(by, "actor")] if by and by != who else [])
            events.append(M.ev("damage", {"entity": who, "amount": amount, "source": "the attempt"}, minutes=0,
                               changes=[(who, "hp", "inc", hp[who], hp[who] - amount)], participants=parts,
                               summary="someone is hurt", loc=here, salience=2))
            hp[who] -= amount
        elif t == "relate" and fx.get("npc") in present and fx.get("axis") in ("affection", "trust", "respect", "fear", "resentment") \
                and bounded(fx.get("delta"), L["relate_delta"]) and fx["delta"] != 0:
            events.append({"_relate": (fx["npc"], fx["axis"], fx["delta"])})
        elif t == "consume" and trusted and isinstance(fx.get("itype"), str) and fx["itype"].startswith("ITM-") \
                and (w.state["entities"].get(fx["itype"]) or {}).get("kind") in ("food", "draught"):
            iid = fx["itype"]                                              # something the PC made to eat or drink, used up (2026-11-22)
            if inv.get(iid) != 1:
                dropped.append(f"consume: the PC does not hold {iid}")
                continue
            events.append(M.ev("consume", {"entity": w.pc, "itype": iid, "qty": 1}, minutes=0,
                               changes=[(w.pc, f"inventory.{iid}", "inc", 1, 0)], participants=[(w.pc, "actor")],   # a whole 0, as every hand-over leaves
                               summary=f"PC finishes {w.state['entities'][iid]['name']}", loc=here))
            inv[iid] = 0
        elif t == "consume" and trusted and fx.get("itype") in ("bread", "ale"):
            itype = fx["itype"]                                            # the PC's own food, eaten (grammar proposals only)
            have = inv.get(itype, 0)
            if have < 1:
                dropped.append(f"consume: the PC has no {itype}")
                continue
            events.append(M.ev("consume", {"entity": w.pc, "itype": itype, "qty": 1}, minutes=0,
                               changes=[(w.pc, f"inventory.{itype}", "inc", have, have - 1)], participants=[(w.pc, "actor")],
                               summary=f"PC uses {itype}", loc=here))
            inv[itype] = have - 1
        elif t == "clue" and fx.get("claim_id") and _clue_ok(w, fx["claim_id"]):
            events.append(M.ev("learn", {"entity": w.pc, "claim_id": fx["claim_id"], "route": "witnessed"}, minutes=0,
                               participants=[(w.pc, "actor")], summary="the PC notices something", loc=here, salience=2, visibility="private"))
        elif t == "pc_move" and fx.get("to") in w.state["entities"] and w.state["entities"][fx["to"]].get("type") == "loc":
            try:
                same = R.settlement_of(w.region, here)["id"] == R.settlement_of(w.region, fx["to"])["id"]
            except KeyError:
                same = False
            if not same or fx["to"] == here:
                dropped.append("pc_move: not a nearby place")
                continue
            from . import consistency as CON                  # the same way in as a walk: hours, locks, bans, bars, curfew (SIM-17)
            ok, why = CON.entry(w.state, w.pc, w.state["entities"][fx["to"]] | {"id": fx["to"]}, w.now + minutes + 5,
                                flags=getattr(w, "difficulty", None))
            if not ok:
                dropped.append(f"pc_move: {why}")
                continue
            events.append(M.ev("move", {"entity": w.pc, "from": here, "to": fx["to"], "mode": "walk"}, minutes=5,
                               changes=[(w.pc, "loc", "set", here, fx["to"])], participants=[(w.pc, "actor")],
                               summary="PC moves", loc=fx["to"]))
        elif t == "npc_leave" and fx.get("npc") in present and _same_settlement_place(w, here, fx.get("to")):
            npc = fx["npc"]
            events.append(M.ev("move", {"entity": npc, "from": here, "to": fx["to"], "mode": "walk"}, minutes=0,
                               changes=[(npc, "loc", "set", here, fx["to"])], participants=[(npc, "actor")],
                               summary=f"{present[npc]['name']} leaves", loc=here))
        else:
            dropped.append(f"invalid effect {fx}")
    if minutes:
        events.insert(0, M.ev("time_pass", {"reason": "the attempt takes time"}, minutes=minutes, participants=[(w.pc, "actor")],
                              summary="time passes", loc=here))
    return events, dropped


# ======================================================================================================
# Stage E1: the typed effect algebra and its validation
# ======================================================================================================
#
# One effect is a dict {"fx": <op>, ..., "cause": <why, in a few words>}. The ops and the families they belong to
# are listed in rules/effects.json `families`. Every check runs in code, in this order, and the first that fails
# refuses the effect with a Finding: schema, canon, causality, prerequisite, authority, conservation, budget. An
# accepted effect is compiled to proposed events on existing carriers, which then pass the authorisation ledger.

CHECKS = ("schema", "canon", "causality", "prerequisite", "authority", "conservation", "budget")
OP_FAMILY = {op: fam for fam, d in FX["families"].items() for op in d["ops"]}
CARRIERS = frozenset(k for d in FX["families"].values() for k in d["carriers"])
AXES = ("affection", "trust", "respect", "fear", "resentment")
B, BUD = FX["bounds"], FX["budget"]
FELL_NPCS = True        # a PC's blow can bring someone down and a blow on the downed kills (2026-11-22); test_effects_e0 turns it off
ITEM_ID_RE = re.compile(r"ITM-(\d{6})")

# required fields of each op: name -> type
SHAPES = {
    "time.pass": {"minutes": "int"},
    "move": {"entity": "id", "to": "id"},
    "transfer": {"from": "id", "to": "id", "itype": "str", "qty": "int"},
    "relation": {"npc": "id", "axis": "str", "delta": "int"},
    "knowledge.reveal": {"claim_id": "str"},
    "hazard": {"entity": "id", "amount": "int", "kind": "str"},
    "entity.create": {"proto": "str", "at": "id", "owner": "id", "inputs": "inputs", "minutes": "int"},
}
# batch AG3 (meaningful outcomes): discoveries, overheard, told and witnessed knowledge, gathering, made things, commitments.
# Kept apart from the E1 algebra's SHAPES so each stage's case table covers exactly its own ops (test_ag3_effects.py).
AG3_SHAPES = {
    "place.feature": {"at": "id", "use": "str", "text": "text"},
    "knowledge.overhear": {"claim_id": "str", "from": "id"},
    "knowledge.tell": {"claim_id": "str", "from": "id"},
    "resource.gather": {"at": "id", "itype": "str", "qty": "int", "claim_id": "str"},
    "item.make": {"name": "str", "kind": "str", "quality": "str", "inputs": "inputs", "labour_minutes": "int", "value_max": "int"},
    "commitment": {"npc": "id", "terms": "str", "wording": "text", "due_minutes": "int"},
    "commitment.keep": {"item_id": "str", "itype": "str", "qty": "int"},
    "knowledge.witnessed": {"by": "id", "text": "text"},
}


@dataclass(frozen=True)
class Finding:
    """Why one effect was refused (or turned into a project): the check, a stable code, and a reason in plain words."""
    index: int
    check: str
    code: str
    reason: str

    def to_dict(self) -> dict:
        return {"index": self.index, "check": self.check, "code": self.code, "reason": self.reason}


@dataclass
class Compiled:
    """The result of the typed profile. `events` are proposed events (a relationship change is the turn engine's
    `_relate` marker, which cites its deed when staged); `accepted` are the indices of compiled effects; every other
    index has a Finding. `projects` are over-budget ambitions as typed `project` effects; `spared` who a hazard the
    hp floor clamped to nothing did not hurt."""
    events: list[dict] = field(default_factory=list)
    accepted: list[int] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    projects: list[dict] = field(default_factory=list)
    spared: list[str] = field(default_factory=list)

    def outcome(self, index: int) -> str:
        """accepted | project | refused, for one effect."""
        if index in self.accepted:
            return "accepted"
        return "project" if any(p["index"] == index for p in self.projects) else "refused"


class _Cx:
    """The running view of one compile: who acts, who is in reach, and inventories, hp, time and value made so far."""

    def __init__(self, w: M.World, ctx: dict | None):
        self.w, self.ctx = w, ctx or {}
        self.actor = self.ctx.get("actor", w.pc)
        st = w.state["entities"]
        self.actor_ent = st.get(self.actor)
        self.here = (self.actor_ent or {}).get("loc") if (self.actor_ent or {}).get("loc") in st else None
        self.place = st.get(self.here) or {}
        self.present = {p["id"]: p for p in w.present(self.here)} if self.here else {}
        self.reach = set(self.present) | ({self.actor} if self.actor_ent else set())
        self.inv = {k: dict((st[k].get("inventory") or {})) for k in self.reach}
        self.hp = {k: st[k].get("hp") for k in self.reach}
        self.minutes = 0
        self.made_today = made_today(w.state, self.actor, w.now)
        self.gained = 0                          # value this compile brings the actor (MA-004: one bundle per attempt)
        self.wage_paid = 0                       # wage compiled so far in this attempt
        self.day_gained = 0                      # wages and lifts compiled so far, toward the day's cap
        self.lifted = {}                         # (victim, itype) -> qty lifted so far in this attempt (theft.py)
        self.next_item = 1 + max([int(m.group(1)) for k in st for m in [ITEM_ID_RE.fullmatch(k)] if m] or [0])

    def name(self, eid) -> str:
        if eid == self.w.pc:
            return "you"
        e = self.w.state["entities"].get(eid) or {}
        return M.display_name(e, self.w.met(eid)) if e.get("type") == "npc" else (e.get("name") or "that")


def made_today(state: dict, actor: str, now: int) -> int:
    """The value (copper) of what `actor` has made on this game day, read from canon (entities the core created)."""
    day = now // 1440
    return sum(e.get("value", 0) for e in state["entities"].values() if e.get("made_by") == actor and e.get("made_day") == day)


def _spare(cx: _Cx, itype: str, inputs: dict) -> int:
    """How many of `itype` the actor holds beyond what the work uses up."""
    have = cx.inv[cx.actor].get(itype, 0)
    return (have if _is_int(have) else 0) - inputs.get(itype, 0)


def price(itype: str) -> int:
    """What one unit of a goods type is worth in copper (economy.json); 0 when the economy names no price."""
    if itype in ECON["currency"]:
        return ECON["currency"][itype]
    return ECON["prices_copper"].get(itype, 0)


def budget(cx: _Cx, proto: dict, inputs: dict, minutes: int) -> dict:
    """The plausibility budget of one creation (section 3.4): value(inputs) + rate[rank] x hours x tool x place,
    with per-attempt and per-day caps. Returns the terms and whether the creation fits, and if not, why."""
    from fractions import Fraction
    from .progression import rank_of
    rank = rank_of(cx.actor_ent, proto["skill"])
    rates = BUD["rate_copper_per_hour"]
    rate = Fraction(str(rates[min(rank, len(rates) - 1)]))
    tool = Fraction(str(BUD["tool_factor"])) if any(_spare(cx, h, inputs) > 0 for h in proto.get("helps", [])) else Fraction(1)
    tags = cx.place.get("tags") or []
    place = max([Fraction(str(BUD["place_factor"][t])) for t in tags if t in BUD["place_factor"]] or [Fraction(str(BUD["default_place_factor"]))])
    v_in = sum(price(k) * q for k, q in inputs.items())
    labour = rate * Fraction(minutes, 60) * tool * place
    v_out = proto["value_copper"]
    why = None
    if proto.get("project_only"):
        why = "it is more than any single attempt can make"
    elif cx.minutes + minutes > BUD["attempt_max_minutes"]:
        why = f"it needs more than {BUD['attempt_max_minutes'] // 60} hours of work in one go"
    elif v_out > BUD["per_attempt_copper"]:
        why = "it is worth more than one attempt can make"
    elif v_out > v_in + labour:
        why = "the materials and the work put in do not add up to it"
    elif cx.made_today + v_out > BUD["per_day_copper"]:
        why = "it is more than can be made in one day"
    return {"rank": rank, "rate": rate, "tool": tool, "place": place, "value_in": v_in, "labour": labour, "value_out": v_out,
            "fits": why is None, "why": why}


def _project(i: int, fx: dict, cx: _Cx, proto: dict, b: dict) -> dict:
    """An over-budget ambition as a typed `project` effect with milestones (resource, labour, skill and time gates).
    Stage E2 compiles it onto the quest graph; here it is only returned, never granted."""
    per = b["rate"] * b["tool"] * b["place"]
    short = max(0, b["value_out"] - b["value_in"])
    gates = [{"gate": "inputs", "need": dict(fx["inputs"])}] if fx["inputs"] else []
    if per > 0:
        gates.append({"gate": "labour", "hours": math.ceil(short / per) if short else 0})
    first = next((r for r, x in enumerate(BUD["rate_copper_per_hour"]) if x > 0), 0)
    gates.append({"gate": "skill", "skill": proto["skill"], "rank": max(proto["rank"], first)})
    gates.append({"gate": "days", "min_days": max(1, math.ceil(b["value_out"] / BUD["per_day_copper"]))})
    return {"index": i, "fx": "project", "goal": dict(fx), "proto": fx["proto"], "actor": cx.actor, "at": fx["at"],
            "value_copper": b["value_out"], "reason": b["why"], "milestones": gates, "cause": fx["cause"]}


# ---------- the checks: each returns a Finding or None ----------

def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _within(v, lo_hi) -> bool:
    return _is_int(v) and lo_hi[0] <= v <= lo_hi[1]


def check_schema(i, fx, cx):
    if not isinstance(fx, dict) or not isinstance(fx.get("fx"), str):
        return Finding(i, "schema", "not_an_effect", "that is not something the world can do")
    op = fx["fx"]
    if op not in OP_FAMILY:
        return Finding(i, "schema", "unknown_op", "the world has no way to do that")
    if op in FX["pending"] and not op.startswith("_"):
        return Finding(i, "schema", "pending", FX["pending"][op])
    cause = fx.get("cause")
    if not isinstance(cause, str) or not cause.strip() or len(cause) > B["cause_chars"]:
        return Finding(i, "schema", "no_cause", "every change needs a stated cause")
    for name, kind in (SHAPES.get(op) or AG3_SHAPES.get(op) or THING_OPS[op]).items():
        v = fx.get(name)
        ok = {"int": _is_int(v), "str": isinstance(v, str) and 0 < len(v) <= 60, "id": isinstance(v, str) and 0 < len(v) <= 40,
              "text": isinstance(v, str) and 0 < len(v) <= B.get("text_chars", 160),
              "inputs": isinstance(v, dict) and all(isinstance(k, str) and _within(q, B["input_qty"]) for k, q in v.items())}[kind]
        if not ok:
            return Finding(i, "schema", "bad_field", f"{op} needs a valid {name}")
    bound = {"time.pass": ("minutes", B["time_minutes"]), "transfer": ("qty", B["transfer_qty"]),
             "relation": ("delta", B["relate_delta"]), "hazard": ("amount", B["hazard_amount"]),
             "entity.create": ("minutes", B["work_minutes"])}.get(op)
    if bound and not _within(fx[bound[0]], bound[1]):
        return Finding(i, "schema", "out_of_bounds", f"{op} {bound[0]} must be within {bound[1][0]}..{bound[1][1]}")
    if op == "relation" and fx["delta"] == 0:
        return Finding(i, "schema", "out_of_bounds", "a relationship change must change something")
    if op in AG3_CHECKS:
        return AG3_CHECKS[op]("schema", i, fx, cx)
    return None


def check_canon(i, fx, cx):
    op, ents = fx["fx"], cx.w.state["entities"]
    if op in AG3_CHECKS:
        return AG3_CHECKS[op]("canon", i, fx, cx)
    if op == "move":
        if (ents.get(fx["to"]) or {}).get("type") != "loc":
            return Finding(i, "canon", "not_a_place", "there is no such place")
        if fx["entity"] not in ents:
            return Finding(i, "canon", "unknown_entity", "there is no such person")
    elif op == "transfer":
        if not RFM.ITYPE_RE.fullmatch(fx["itype"]):
            return Finding(i, "canon", "not_goods", "that is not something people trade or carry")
        if fx["from"] == fx["to"]:
            return Finding(i, "canon", "self_transfer", "nothing changes hands")
        if fx.get("for") is not None and not (isinstance(fx["for"], str) and RFM.ITYPE_RE.fullmatch(fx["for"])):
            return Finding(i, "canon", "bad_purpose", "a payment names what it is for")
        if any((ents.get(fx[k]) or {}).get("type") not in ("pc", "npc") for k in ("from", "to")):
            return Finding(i, "canon", "unknown_entity", "goods pass only between people")
    elif op == "relation":
        if fx["axis"] not in AXES:
            return Finding(i, "canon", "bad_axis", "that is not a way one person can come to regard another")
        if (ents.get(fx["npc"]) or {}).get("type") != "npc":
            return Finding(i, "canon", "unknown_entity", "there is no such person")
    elif op == "knowledge.reveal":
        if fx["claim_id"] not in cx.w.state.get("claims", {}):
            return Finding(i, "canon", "unknown_claim", "there is nothing like that to find")
        from .project import _holds
        if _holds(cx.w.state, cx.actor, fx["claim_id"]) is not None:
            return Finding(i, "canon", "already_known", "you know that already")
    elif op == "hazard":
        if fx["kind"] not in FX["hazards"] and fx["kind"] not in FX["violent"]:   # violence is a route question (authority)
            return Finding(i, "canon", "unknown_hazard", "nothing like that can befall anyone here")
        if (ents.get(fx["entity"]) or {}).get("hp") is None:
            return Finding(i, "canon", "unknown_entity", "nobody there can be hurt")
    elif op == "entity.create":
        if fx["proto"] not in FX["protos"] or fx["proto"].startswith("_"):
            return Finding(i, "canon", "unknown_proto", "nobody knows how to make such a thing")
        if (ents.get(fx["at"]) or {}).get("type") != "loc":
            return Finding(i, "canon", "not_a_place", "there is no such place")
        if fx["owner"] != cx.actor:
            return Finding(i, "canon", "owner", "what you make is yours, not someone else's")
        if any(not RFM.ITYPE_RE.fullmatch(k) for k in fx["inputs"]):
            return Finding(i, "canon", "not_goods", "only goods can go into the work")
    return None


def check_causality(i, fx, cx):
    a = cx.actor_ent
    if a is None or a.get("type") not in ("pc", "npc") or not cx.here:
        return Finding(i, "causality", "no_actor", "nobody is there to do it")
    if a.get("status", "alive") != "alive":
        return Finding(i, "causality", "actor_gone", "the dead do nothing")
    if cx.hp.get(cx.actor) is not None and cx.hp[cx.actor] <= 0:
        return Finding(i, "causality", "actor_down", "you are in no state to do anything")
    op = fx["fx"]
    who = {"move": [fx.get("entity")], "transfer": [fx.get("from"), fx.get("to")], "relation": [fx.get("npc")],
           "hazard": [fx.get("entity")], "knowledge.overhear": [fx.get("from")], "knowledge.tell": [fx.get("from")],
           "commitment": [fx.get("npc")]}.get(op, [])
    for x in who:
        if x not in cx.reach:
            return Finding(i, "causality", "out_of_reach", f"{cx.name(x)} is not here")
    if op == "relation" and fx["npc"] == cx.actor:
        return Finding(i, "causality", "out_of_reach", "one cannot change how one regards oneself")
    if op == "move":
        to, here = fx["to"], cx.here
        try:
            same = R.settlement_of(cx.w.region, here)["id"] == R.settlement_of(cx.w.region, to)["id"]
        except KeyError:
            same = False
        if not same or to == here:              # a far town is synced before it is touched (absent_town_catchup_v1 3.5)
            return Finding(i, "causality", "not_nearby", "that place is not within reach from here")
        from . import things as T
        through = fx.get("through")
        if through is not None:                  # out by a window: it must be a way out, here, not held shut, and it leads outside
            t, _new = T.resolve(cx.w.state, cx.place, through, T.scene(cx.w))
            if t is None or not T.CLASSES.get(t.get("class"), {}).get("passage") or t.get("loc") != here:   # a detached part has no class
                return Finding(i, "causality", "no_way", "there is no way out like that here")
            if (t.get("state") or {}).get("held"):
                return Finding(i, "causality", "no_way", f"{t['name']} is held shut")
            if to != cx.place.get("parent"):
                return Finding(i, "causality", "no_way", "that way only leads outside")
        elif T.hold(cx.w.state, here) and not (isinstance(fx.get("via"), str) and _knows(cx, cx.actor, fx["via"]) and feature_use(
                cx.w.state["claims"].get(fx["via"]) or {}) in ROUTE_USES and _route_ends(cx.w.state["claims"].get(fx["via"]) or {}) == {here, to}):
            return Finding(i, "causality", "held_in", f"{T.hold_words(cx.w.state, here)}; it must come out first")
        if fx["entity"] == cx.w.pc:
            from . import consistency as CON
            ok, why = CON.entry(cx.w.state, cx.w.pc, cx.w.state["entities"][to] | {"id": to}, flags=getattr(cx.w, "difficulty", None),
                                t=cx.w.now + cx.minutes + 5)
            if not ok:
                return Finding(i, "causality", "no_entry", f"you cannot go in: {why}")
    if op == "knowledge.reveal" and not RFM._clue_ok(cx.w, fx["claim_id"]):
        return Finding(i, "causality", "not_perceivable", "there is nothing of the kind to be found here")
    if op == "hazard" and cx.hp.get(fx["entity"]) is None:
        return Finding(i, "causality", "out_of_reach", "nobody there can be hurt")
    if op == "entity.create" and fx["at"] != cx.here:
        return Finding(i, "causality", "not_nearby", "you can only make things where you are")
    if op in AG3_CHECKS:
        return AG3_CHECKS[op]("causality", i, fx, cx)
    return None


def check_prerequisite(i, fx, cx):
    if fx["fx"] in AG3_CHECKS:
        return AG3_CHECKS[fx["fx"]]("prerequisite", i, fx, cx)
    if fx["fx"] != "entity.create":
        return None
    proto = FX["protos"][fx["proto"]]
    from .progression import PG, name, rank_of
    rank = rank_of(cx.actor_ent, proto["skill"])
    if rank < proto["rank"]:
        return Finding(i, "prerequisite", "rank", f"it takes {PG['rank_names'][proto['rank']]} {name(proto['skill'])}; "
                                                  f"you are {PG['rank_names'][rank]}")
    missing = [t for t in proto["tools"] if _spare(cx, t, fx["inputs"]) < 1]      # a tool is kept, not used up as material
    if missing:
        return Finding(i, "prerequisite", "tools", f"you need {', '.join(missing)} to hand")
    if proto["place_tags"] and not set(proto["place_tags"]) & set(cx.place.get("tags") or []):
        return Finding(i, "prerequisite", "place", "this is not the place for that work")
    return None


def check_authority(i, fx, cx):
    """An authorised attempt (R7-I) whose family may lead to this effect family. Harm from violence never comes
    through here (section 3.7). The compiled events then pass the authorisation ledger (`_ledger_ok`)."""
    if not cx.ctx.get("attempt"):
        return Finding(i, "authority", "unauthorised", "nothing the player did asks for this")
    if fx["fx"] == "hazard" and fx["kind"] in FX["violent"]:
        return Finding(i, "authority", "route_combat", "harm from violence goes through a fight, not an attempt")
    fam = cx.ctx.get("family") or "open"
    allowed = FX["attempt_families"].get(fam)
    if not isinstance(allowed, list) or OP_FAMILY[fx["fx"]] not in allowed:
        return Finding(i, "authority", "family", f"a {fam} attempt cannot lead to that")
    return _authority_ma004(i, fx, cx, fam)


def _route_ends(claim: dict) -> set:
    """The two places a known way joins: it is walked from either end (outcomes.routes_from)."""
    return {claim.get("about"), (claim.get("ids") or {}).get("to")}


# ---------- MA-004 Stage 2: what an attempt can do to other people and their things ----------

TB, FB = FX["transfer_basis"], FX["failure_band"]
SUMMARY_RE = re.compile(TB["summary_re"])


def _is_gain(fx: dict, cx: _Cx) -> bool:
    """Something the attempt would bring its actor: goods, finds, knowledge, promises, warmer regard, a way somewhere, a
    thing worth having (rules/effects.json failure_band)."""
    op = fx["fx"]
    if op == "transfer":
        return fx.get("to") == cx.actor
    if op == "relation":
        return fx["delta"] > 0
    if op == "move":
        return fx.get("entity") == cx.actor
    if op == "item.make":
        return fx.get("quality") != FB["keep_quality"]
    return op in FB["gain_ops"]


def transfer_basis(fx: dict, cx: _Cx) -> str | None:
    """Why goods may pass from someone to the actor, recomputed here, never read from the effect: "wage" (the person the
    work was for pays at most the rules' wage for the rolled band, in copper, once per attempt) or "theft" (a successful
    lift from the person the steal was aimed at). None otherwise. The adjudication (family, band, target) is the engine's
    referee record for this attempt; the effect's own fields ('for', 'cause', anything else) are never authority."""
    ctx, src = cx.ctx, fx.get("from")
    if fx.get("to") != cx.actor or src == cx.actor or src != ctx.get("target") or src not in cx.present:
        return None
    fam, band = ctx.get("family"), ctx.get("band")
    w = TB["wage"]
    if fam == w["family"] and band in w["bands"] and fx["itype"] == w["itype"] and cx.wage_paid + fx["qty"] <= WAGE[band]:
        return "wage"
    t = TB["theft"]
    if fam == t["family"] and band in t["bands"]:
        return "theft"
    return None


def _authority_ma004(i, fx, cx, fam) -> Finding | None:
    op, actor, ctx = fx["fx"], cx.actor, cx.ctx
    if op in ("hazard", "move") and fx["entity"] != actor:
        return Finding(i, "authority", "others", "harm to anyone else comes only from a fight" if op == "hazard"
                       else "other people go where they choose to go")
    if op == "relation" and fam == "open" and fx["npc"] != ctx.get("target"):
        return Finding(i, "authority", "not_aimed", f"the attempt was not aimed at {cx.name(fx['npc'])}")
    if ctx.get("band") == "failure" and _is_gain(fx, cx):
        return Finding(i, "authority", "failed", "an attempt that fails brings nothing of the kind")
    if op == "transfer" and transfer_basis(fx, cx) is None:
        if fx["from"] == actor:
            return Finding(i, "authority", "no_basis", "a payment is made by buying or giving, not by an attempt")
        if fx["to"] != actor:
            return Finding(i, "authority", "no_basis", "what other people hold is theirs to trade")
        w = TB["wage"]
        if fam == w["family"] and ctx.get("band") in w["bands"] and fx["from"] == ctx.get("target"):
            return Finding(i, "authority", "no_consent", f"{cx.name(fx['from'])} pays no more than {WAGE[ctx['band']]} copper for that help")
        return Finding(i, "authority", "no_consent", f"{cx.name(fx['from'])} has not agreed to hand that over")
    return None


def gain_value(fx: dict, cx: _Cx) -> int:
    """What one effect brings the actor, in copper: goods handed over, gathered or kept from a promise."""
    op = fx["fx"]
    if op == "transfer" and fx.get("to") == cx.actor or op in ("resource.gather", "commitment.keep"):
        return price(fx["itype"]) * fx["qty"]
    if op == "thing.detach":                     # a part broken off is worth what the catalogue says, never more (M1)
        return _part_value(cx, fx)
    return 0


def day_gains(state: dict, actor: str, now: int, basis: str | None = None) -> int:
    """Wages and lifts already recorded today (only one `basis`, "wage" or "theft", when given), read back from canon (the events'
    summaries the core wrote). Every path that writes a wage or a lift writes the summary `transfer_basis` names ("N copper lifted");
    the referee's legacy path wrote "N copper change hands" for a lift, so its thefts went uncounted (corrective stage, 2026-11-21).
    Only wages count toward budget.per_day_copper: a theft is bounded by its victim's purse instead (theft.py), and a theft in the
    morning does not shorten an honest day's pay."""
    day, total = now // 1440, 0
    tail = None if basis is None else TB[basis]["summary"].format(qty="", itype="").strip()
    for e in reversed(state.get("events") or []):
        if e.get("t_start", 0) // 1440 < day:
            break
        m = SUMMARY_RE.match(e.get("summary") or "") if e.get("kind") == "transfer" else None
        if m and (tail is None or m.group(0).endswith(tail)):
            total += price(m.group(2)) * int(m.group(1))
    return total


def _gain_cap(i, fx, cx) -> Finding | None:
    v = gain_value(fx, cx)
    if not v:
        return None
    if fx["fx"] == "transfer" and transfer_basis(fx, cx) == "theft":   # no allowance (owner direction 2026-11-21): coin is bounded by
        from . import theft as TF                                       # what the victim carries today, goods by what they hold
        if fx["itype"] == "copper" and cx.lifted.get((fx["from"], "copper"), 0) + fx["qty"] > TF.carried(cx.w, cx.w.ent(fx["from"])):
            return Finding(i, "budget", "not_carried", f"{cx.name(fx['from'])} does not carry that much on them")
        return None                                                     # (the conservation check)
    if cx.gained + v > BUD["per_attempt_copper"]:
        return Finding(i, "budget", "over_attempt", "that is more than one attempt can bring in")
    if fx["fx"] == "transfer" and transfer_basis(fx, cx) and day_gains(cx.w.state, cx.actor, cx.w.now, "wage") + cx.day_gained + v > BUD["per_day_copper"]:
        return Finding(i, "budget", "over_day", "that is more than a day of work or luck brings in")
    return None


def _pc_limit(cx, who):
    """The PC's own carrying limit where their people sets one; None for anyone else (the law's applies)."""
    from .peoples import carry_limit                     # a people's frame (phase 47)
    return carry_limit(cx.w.state, who, getattr(cx.w, "difficulty", None)) if who == cx.w.pc else None


def check_conservation(i, fx, cx):
    op = fx["fx"]
    if op == "transfer":
        have = cx.inv[fx["from"]].get(fx["itype"], 0)
        if not _is_int(have) or have < fx["qty"]:
            return Finding(i, "conservation", "lacks", f"{cx.name(fx['from'])} cannot hand over {fx['qty']} {fx['itype']}")
        if fx["to"] == cx.w.pc:
            from .consistency import can_carry
            if not can_carry(cx.inv[fx["to"]], fx["itype"], fx["qty"], limit=_pc_limit(cx, fx["to"])):
                return Finding(i, "conservation", "carry", f"you cannot carry {fx['qty']} more {fx['itype']}")
    elif op in ("entity.create", "item.make"):
        held = cx.inv[cx.actor]
        short = {k: q for k, q in fx["inputs"].items() if not _is_int(held.get(k, 0)) or held.get(k, 0) < q}
        if short:
            return Finding(i, "conservation", "lacks", "you do not have " + ", ".join(f"{q} {k}" for k, q in sorted(short.items())))
    elif op in AG3_CHECKS:
        return AG3_CHECKS[op]("conservation", i, fx, cx)
    return None


def check_budget(i, fx, cx):
    if fx["fx"] == "time.pass" and cx.minutes + fx["minutes"] > BUD["attempt_max_minutes"]:
        return Finding(i, "budget", "too_long", f"one attempt takes at most {BUD['attempt_max_minutes'] // 60} hours")
    capped = _gain_cap(i, fx, cx)                 # MA-004: the whole bundle, and the day's wages and lifts from canon
    if capped:
        return capped
    if fx["fx"] in AG3_CHECKS:
        return AG3_CHECKS[fx["fx"]]("budget", i, fx, cx)
    if fx["fx"] != "entity.create":
        return None
    b = budget(cx, FX["protos"][fx["proto"]], fx["inputs"], fx["minutes"])
    return None if b["fits"] else Finding(i, "budget", "over_budget", b["why"])


CHECK_FNS = (check_schema, check_canon, check_causality, check_prerequisite, check_authority, check_conservation, check_budget)


# ---------- compiling one accepted effect ----------

def _events_for(i, fx, cx) -> tuple[list[dict], list[str]]:
    """Proposed events for one validated effect (time is gathered into one leading time_pass by `compile`)."""
    w, here, op = cx.w, cx.here, fx["fx"]
    if op == "time.pass":
        return [], []
    if op == "move":
        mover = fx["entity"]
        pc_moves = mover == w.pc
        return [M.ev("move", {"entity": mover, "from": here, "to": fx["to"], "mode": "walk"}, minutes=5 if pc_moves else 0,
                     changes=[(mover, "loc", "set", here, fx["to"])], participants=[(mover, "actor")],
                     summary="PC moves" if pc_moves else f"{cx.name(mover)} leaves", loc=fx["to"] if pc_moves else here)], []
    if op == "transfer":
        src, dst, itype, qty = fx["from"], fx["to"], fx["itype"], fx["qty"]
        have, before = cx.inv[src].get(itype), cx.inv[dst].get(itype)        # `before` exactly as canon holds it
        other = [x for x in (src, dst) if x != cx.actor]
        basis = transfer_basis(fx, cx)                    # "wage" or "theft", recomputed from the adjudication; else unknown
        return [M.ev("transfer", {"itype": itype, "qty": qty, "from": src, "to": dst, "method": basis or "unknown"}
                     | ({"for": fx["for"]} if fx.get("for") else {}),
                     changes=[(src, f"inventory.{itype}", "inc", have, (have or 0) - qty), (dst, f"inventory.{itype}", "inc", before, (before or 0) + qty)],
                     participants=[(cx.actor, "actor")] + [(x, "target") for x in other],
                     summary=TB[basis]["summary"].format(qty=qty, itype=itype) if basis else f"{qty} {itype} change hands",
                     loc=here)], []
    if op == "relation":
        return [{"_relate": (fx["npc"], fx["axis"], fx["delta"])}], []
    if op == "knowledge.reveal":
        return [M.ev("learn", {"entity": cx.actor, "claim_id": fx["claim_id"], "route": "witnessed"},
                     participants=[(cx.actor, "actor")], summary="the PC notices something", loc=here, salience=2, visibility="private")], []
    if op == "hazard":
        who = fx["entity"]
        lethal = who == w.pc and getattr(w, "lethal", False)      # the PC can die only of a risk the player confirmed (phase 41)
        amount = min(fx["amount"], max(0, cx.hp[who] - (0 if lethal else 1)))
        if amount <= 0:
            return [], [who]
        return [M.ev("damage", {"entity": who, "amount": amount, "source": f"a {fx['kind']}"},
                     changes=[(who, "hp", "inc", cx.hp[who], cx.hp[who] - amount)], participants=[(who, "target")],
                     summary="someone is hurt", loc=here, salience=2)], []
    if op == "entity.create":
        proto = FX["protos"][fx["proto"]]
        out = []
        for itype, q in sorted(fx["inputs"].items()):
            have = cx.inv[cx.actor].get(itype)
            out.append(M.ev("consume", {"entity": cx.actor, "itype": itype, "qty": q},
                            changes=[(cx.actor, f"inventory.{itype}", "inc", have, (have or 0) - q)], participants=[(cx.actor, "actor")],
                            summary=f"{q} {itype} go into the work", loc=here))
        made_t = w.now + cx.minutes + fx["minutes"]
        ent = {"id": f"ITM-{cx.next_item:06d}", "type": proto["type"], "name": proto["name"], "kind": proto["kind"], "proto": fx["proto"],
               "owner": cx.actor, "loc": fx["at"], "value": proto["value_copper"], "made_by": cx.actor, "made_day": made_t // 1440}
        out.append(M.ev("create_entity", {"entity": ent}, participants=[(cx.actor, "actor")],
                        summary=f"{proto['name']} is made", loc=here, salience=2))
        return out, []
    if op in AG3_EVENTS:
        return AG3_EVENTS[op](i, fx, cx), []
    raise ValueError(op)


LEDGER_WORDS = {"time_pass": "spending your time", "transfer": "goods changing hands", "damage": "harm to you", "move": "going there",
                "learn": "learning that", "consume": "using up your things", "relate": "a change in how someone sees you"}


def _ledger_ok(i, events, cx) -> Finding | None:
    """The authorisation ledger (agency.ledger, unchanged): every compiled event that touches the PC has an
    authoriser in this turn's context, or the effect is refused (fail closed)."""
    from . import agency as AGN
    pc = cx.w.pc
    roll = cx.ctx.get("roll")
    probe = [{"id": roll, "kind": "roll", "payload": {}, "changes": [], "participants": [{"id": pc, "role": "actor"}]}] if roll else []
    for j, e in enumerate(events):
        if "_promise" in e:                     # a commitment the NPC makes binds the NPC, never the PC (holder is the NPC)
            continue
        if "_relate" in e:
            npc, axis, delta = e["_relate"]
            e = M.ev("relate", {"a": npc, "b": pc, "axis": axis, "delta": delta, "reason_code": "probe"},
                     participants=[(npc, "actor"), (pc, "target")])
        probe.append(dict(e, id=f"FX-{i}-{j}"))
    actx = {"verb": cx.ctx.get("verb", "attempt"), "attempt": cx.ctx.get("attempt"), "confirmed": cx.ctx.get("confirmed", False),
            "offer": cx.ctx.get("offer"), "source": "action"}
    bad = [r for r in AGN.violations(AGN.ledger(probe, pc, actx)) if r.event_id != roll]
    return Finding(i, "authority", "ledger", f"nothing you did gives leave for {LEDGER_WORDS.get(bad[0].kind, 'that')}") if bad else None


def _take(fx, events, cx) -> None:
    """Advance the running view past an accepted effect."""
    op = fx["fx"]
    basis = transfer_basis(fx, cx) if op == "transfer" else None   # before the wage paid so far moves on
    cx.gained += gain_value(fx, cx)
    if basis:
        cx.day_gained += gain_value(fx, cx)
        if basis == "wage":
            cx.wage_paid += fx["qty"]
        if basis == "theft":
            cx.lifted[(fx["from"], fx["itype"])] = cx.lifted.get((fx["from"], fx["itype"]), 0) + fx["qty"]
    if op in ("time.pass", "entity.create"):
        cx.minutes += fx["minutes"]
    if op == "entity.create":
        cx.next_item += 1
        cx.made_today += FX["protos"][fx["proto"]]["value_copper"]
    if op == "item.make":
        cx.next_item += 1
        cx.made_today += next((e["payload"]["entity"].get("value", 0) for e in events if e.get("kind") == "create_entity"), 0)
    if op in ("item.make", "entity.create"):     # a thing made counts toward the attempt's bundle too (not toward the cap's refusal)
        cx.gained += next((e["payload"]["entity"].get("value", 0) for e in events if e.get("kind") == "create_entity"), 0)
    if op == "place.feature":
        cx.next_claim = _next_claim(cx) + 1
    if op in THING_OPS:                          # a thing is changed once in one attempt; new things take the next ids
        cx.next_item += sum(1 for e in events if e.get("kind") == "create_entity")
        cx.__dict__.setdefault("touched", set()).update(_touches(fx, cx))
    for e in events:                             # a claim learned or told in this compile is held for the rest of it
        if e.get("kind") in ("learn", "tell"):
            cx.__dict__.setdefault("learned", set()).add(e["payload"]["claim_id"])
    for e in events:
        for c in e.get("changes", []):
            if c["path"].startswith("inventory.") and c["entity"] in cx.inv:
                cx.inv[c["entity"]][c["path"][len("inventory."):]] = c["after"]
            if c["path"] == "hp" and c["entity"] in cx.hp:
                cx.hp[c["entity"]] = c["after"]


def compile(w: M.World, effects: list, ctx: dict | None = None) -> Compiled:  # noqa: A001 - the core's verb (section 3.1 step 6)
    """Validate typed effects and compile the accepted ones to proposed events. `ctx` is the turn's authorisation
    context: {actor (default the PC), verb ("attempt"), attempt (the Interpretation authorised one), family (the
    referee family, None for an open attempt), confirmed, roll (the roll event's id), offer}. Without an authorised
    attempt nothing is compiled. Effects are taken in order against a running view, so two effects cannot spend the
    same coin, and an effect that fails any check is refused with a Finding (an over-budget creation also becomes a
    project)."""
    cx = _Cx(w, ctx)
    out = Compiled()
    body = []
    for i, fx in enumerate(effects):
        finding = None
        for check in CHECK_FNS:
            finding = check(i, fx, cx)
            if finding:
                break
        if finding and finding.code == "over_budget":
            proto = FX["protos"][fx["proto"]]
            out.projects.append(_project(i, fx, cx, proto, budget(cx, proto, fx["inputs"], fx["minutes"])))
        if finding:
            out.findings.append(finding)
            continue
        events, spared = _events_for(i, fx, cx)
        via = fx.get("via")                      # AG3: the find this effect makes use of (a way, a hiding place) is cited
        if isinstance(via, str) and via in cx.w.state.get("claims", {}) and _knows(cx, cx.actor, via):
            code = event_code(cx.w.state, cx.w.state["claims"][via].get("seq"))
            for e in events:
                if code and "kind" in e and "causes" not in e:
                    e["causes"] = [code]
        spent = fx.get("minutes", 0) if fx["fx"] in ("time.pass", "entity.create") else 0
        timed = [M.ev("time_pass", {}, minutes=spent, participants=[(cx.actor, "actor")])] if spent else []
        bad = _ledger_ok(i, timed + events, cx)
        if bad:
            out.findings.append(bad)
            continue
        _take(fx, events, cx)
        out.accepted.append(i)
        out.spared += spared
        body += events
    if cx.minutes:
        body.insert(0, M.ev("time_pass", {"reason": "the attempt takes time"}, minutes=cx.minutes, participants=[(cx.actor, "actor")],
                            summary="time passes", loc=cx.here))
    out.events = body
    return out


def validate(w: M.World, effects: list, ctx: dict | None = None) -> Compiled:
    """What `compile` would accept, refuse or turn into projects, without its events."""
    res = compile(w, effects, ctx)
    res.events = []
    return res


PROFILES = {"legacy": compile_legacy, "typed": compile}


# ======================================================================================================
# Batch AG3: meaningful outcomes (docs/proposals/meaningful_outcomes_v1.md)
# ======================================================================================================
#
# Six ops, each validated by the same seven checks and compiled to events on existing carriers (plus `make`, the one
# new kind: a made thing entering its maker's pack):
#   place.feature       a discovery: a true claim about the place (a hiding spot, a cache, a way through) the actor now
#                       holds; seen by others, it is local talk and travels as rumour (world.spread)
#   knowledge.overhear  a claim a present person holds, now held by the actor (eavesdropping)
#   knowledge.tell      a present person tells the actor a claim they hold (persuaded or charmed into it)
#   resource.gather     goods taken from a cache the actor knows of, within the place's find budget, citing the find
#   item.make           a made thing with a quality, materials and a value the plausibility budget allows; carried
#                       things go into the maker's pack, built things stay where they were made
#   commitment          a present person binds THEMSELF to the actor (a price, a favour); never the actor (AG-1)
# and three builders for the world acting on its own (no attempt): `follow_through`, `kindness`, `gossip`.

FEATURE_USES = ("hide", "cache", "route", "roofway", "perch")   # a roofway is a way through and a perch a hiding place, found up high
ROUTE_USES, HIDE_USES = ("route", "roofway"), ("hide", "perch")
QUALITY = {"fine": 1.0, "plain": 0.75, "rough": 0.5, "botched": 0.0}
TERMS = ("discount", "favour")


def _next_claim(cx: _Cx) -> int:
    if "next_claim" not in cx.__dict__:
        cx.next_claim = 1 + max([int(k.split("-")[1]) for k in cx.w.state.get("claims", {})] or [0])
    return cx.next_claim


def _held(state: dict, holder: str, cid: str) -> bool:
    from .project import _holds
    b = _holds(state, holder, cid)
    return b is not None and b.get("stance") != "false"


def _knows(cx: _Cx, holder: str, cid: str) -> bool:
    return (holder == cx.actor and cid in cx.__dict__.get("learned", set())) or _held(cx.w.state, holder, cid)


def known_features(state: dict, holder: str, loc: str) -> list[tuple[str, dict]]:
    """The features of `loc` that `holder` knows of: (claim id, claim), oldest first. Read by the place's fixtures (a
    look shows them), by the outcome router (a cache to gather from, a way to run along, a place to hide) and by tests."""
    return [(cid, c) for cid, c in sorted(state.get("claims", {}).items())
            if str(c.get("kind", "")).startswith("feature_") and c.get("about") == loc and _held(state, holder, cid)]


def feature_use(claim: dict) -> str:
    return str(claim.get("kind", ""))[len("feature_"):]


def event_code(state: dict, seq) -> str | None:
    """The code of the event at `seq` (the projected history is indexed by seq)."""
    evs = state.get("events", [])
    if not isinstance(seq, int) or not 0 <= seq < len(evs):
        return None
    row = evs[seq]
    return row["code"] if row.get("seq") == seq else None


def make_value(cx: _Cx, fx: dict) -> int:
    """What a made thing is worth, by the plausibility budget (section 3.4) with nothing added: the materials used up plus
    rate[rank] x hours x tool x place, scaled by how well it came out, capped by what this kind of thing can be worth
    and by what is left of the day's making. Never more than the work and materials put in, so making mints no value."""
    from fractions import Fraction
    from .progression import rank_of
    rates = BUD["rate_copper_per_hour"]
    craft_rank = rank_of(cx.actor_ent, "craft")
    per_hour = Fraction(str(rates[craft_rank] if craft_rank < len(rates) else rates[-1]))
    tool = Fraction(str(BUD["tool_factor"])) if any(_spare(cx, h, fx["inputs"]) > 0 for h in fx.get("helps", [])) or _tool_ok(cx, fx) \
        else Fraction(1)
    factors_here = [Fraction(str(BUD["place_factor"][tag])) for tag in (cx.place.get("tags") or []) if tag in BUD["place_factor"]]
    place = max(factors_here, default=Fraction(str(BUD["default_place_factor"])))
    raw = sum(price(k) * q for k, q in fx["inputs"].items()) + per_hour * Fraction(fx["labour_minutes"], 60) * tool * place
    val = math.floor(raw * Fraction(str(QUALITY[fx["quality"]])))
    return max(0, min(val, fx["value_max"], BUD["per_day_copper"] - cx.made_today))


def _tool_ok(cx: _Cx, fx: dict) -> bool:
    """A thing the maker made earlier serves as a tool: theirs, not botched, and carried or standing where they work."""
    t = fx.get("tool_item")
    e = cx.w.state["entities"].get(t) if isinstance(t, str) else None
    return bool(e and e.get("type") == "item" and e.get("made_by") == cx.actor and e.get("quality") != "botched"
                and ((cx.inv[cx.actor].get(t) or 0) > 0 or e.get("loc") == cx.here))


def _ag3_check(stage: str, i: int, fx: dict, cx: _Cx) -> Finding | None:
    op, st = fx["fx"], cx.w.state
    ents = st["entities"]
    if op == "place.feature":
        if stage == "schema" and (fx["use"] not in FEATURE_USES or (fx.get("to") is not None and not (isinstance(fx["to"], str) and len(fx["to"]) <= 40))):
            return Finding(i, "schema", "bad_field", "place.feature needs a known use")
        if stage == "canon":
            if ents.get(fx["at"], {}).get("type") != "loc":
                return Finding(i, "canon", "not_a_place", "there is no such place")
            if fx["use"] in ROUTE_USES and ((ents.get(fx.get("to")) or {}).get("type") != "loc" or fx.get("to") == fx["at"]):
                return Finding(i, "canon", "not_a_place", "that way leads nowhere real")
            if any(feature_use(c) == fx["use"] for _cid, c in known_features(st, cx.actor, fx["at"])):
                return Finding(i, "canon", "already_known", "you know of that already")
        if stage == "causality":
            if fx["at"] != cx.here:
                return Finding(i, "causality", "not_nearby", "you can only find what is where you are")
            if fx["use"] in ROUTE_USES:
                try:
                    same = R.settlement_of(cx.w.region, fx["at"])["id"] == R.settlement_of(cx.w.region, fx["to"])["id"]
                except KeyError:
                    same = False
                if not same:
                    return Finding(i, "causality", "not_nearby", "that place is not within reach from here")
        return None
    if op in ("knowledge.overhear", "knowledge.tell"):
        if stage == "canon":
            c = st.get("claims", {}).get(fx["claim_id"])
            if c is None:
                return Finding(i, "canon", "unknown_claim", "there is nothing like that to learn")
            if (ents.get(fx["from"]) or {}).get("type") != "npc" or not _held(st, fx["from"], fx["claim_id"]):
                return Finding(i, "canon", "not_held", "they know nothing of the kind")
            if _knows(cx, cx.actor, fx["claim_id"]):
                return Finding(i, "canon", "already_known", "you know that already")
            if c.get("about") == cx.actor:
                return Finding(i, "canon", "about_you", "that is talk about you, not news to you")
        return None
    if op == "resource.gather":
        if stage == "schema" and not _within(fx["qty"], (1, 3)):
            return Finding(i, "schema", "out_of_bounds", "resource.gather qty must be within 1..3")
        if stage == "canon":
            c = st.get("claims", {}).get(fx["claim_id"])
            if fx["itype"] not in RFM.RF["discover"]["itypes"]:
                return Finding(i, "canon", "not_goods", "nothing of that kind can be gathered")
            if not c or feature_use(c) != "cache" or c.get("about") != fx["at"] or not _knows(cx, cx.actor, fx["claim_id"]):
                return Finding(i, "canon", "no_cache", "you know of nothing to gather there")
        if stage == "causality" and fx["at"] != cx.here:
            return Finding(i, "causality", "not_nearby", "you can only gather where you are")
        if stage == "conservation":
            from .consistency import can_carry
            if not can_carry(cx.inv[cx.actor], fx["itype"], fx["qty"], limit=_pc_limit(cx, cx.actor)):
                return Finding(i, "conservation", "carry", f"you cannot carry {fx['qty']} more {fx['itype']}")
        if stage == "budget" and not RFM.discover_budget_left(st, fx["at"], cx.w.now):
            return Finding(i, "budget", "spent", "there is nothing more to gather there this week")
        return None
    if op == "item.make":
        if stage == "schema":
            if fx["quality"] not in QUALITY or not _within(fx["labour_minutes"], (0, BUD["attempt_max_minutes"])) \
                    or not _within(fx["value_max"], (0, BUD["per_attempt_copper"])) or not isinstance(fx.get("carried", True), bool):
                return Finding(i, "schema", "out_of_bounds", "item.make needs a quality, the hours of work and a value bound")
        if stage == "canon" and any(not RFM.ITYPE_RE.fullmatch(k) for k in fx["inputs"]):
            return Finding(i, "canon", "not_goods", "only goods can go into the work")
        if stage == "prerequisite" and fx.get("place_tags") and not set(fx["place_tags"]) & set(cx.place.get("tags") or []):
            return Finding(i, "prerequisite", "place", "this is not the place for that work")
        return None
    if op == "commitment":
        if stage == "schema" and (fx["terms"] not in TERMS or not _within(fx["due_minutes"], (60, 14 * 1440))):
            return Finding(i, "schema", "out_of_bounds", "a commitment needs known terms and a time it holds")
        if stage == "canon" and ((ents.get(fx["npc"]) or {}).get("type") != "npc" or ents[fx["npc"]].get("status", "alive") != "alive"):
            return Finding(i, "canon", "unknown_entity", "there is no such person")
        return None
    if op == "knowledge.witnessed":
        if stage == "canon" and (ents.get(fx["by"]) or {}).get("type") != "npc":
            return Finding(i, "canon", "unknown_entity", "there is no such person")
        if stage == "causality" and fx["by"] not in cx.present:
            return Finding(i, "causality", "out_of_reach", f"{cx.name(fx['by'])} is not here to see it")
        return None
    if op == "commitment.keep":
        item = st.get("open_items", {}).get(fx["item_id"])
        if stage == "schema" and not _within(fx["qty"], (1, 3)):
            return Finding(i, "schema", "out_of_bounds", "commitment.keep qty must be within 1..3")
        if stage == "canon" and (not item or item.get("status") != "open" or item.get("counterparty") != cx.actor
                                 or not RFM.ITYPE_RE.fullmatch(fx["itype"])):
            return Finding(i, "canon", "no_promise", "nobody owes you that")
        if stage == "causality" and item["holder"] not in cx.reach:
            return Finding(i, "causality", "out_of_reach", f"{cx.name(item['holder'])} is not here")
        if stage == "conservation":
            from .consistency import can_carry
            held_by_them = cx.inv[item["holder"]].get(fx["itype"], 0)
            if not (_is_int(held_by_them) and held_by_them >= fx["qty"]):
                return Finding(i, "conservation", "lacks", f"{cx.name(item['holder'])} has nothing of the kind to give")
            if not can_carry(cx.inv[cx.actor], fx["itype"], fx["qty"], limit=_pc_limit(cx, cx.actor)):
                return Finding(i, "conservation", "carry", f"you cannot carry {fx['qty']} more {fx['itype']}")
        return None
    return None


def _ag3_events(i: int, fx: dict, cx: _Cx) -> list[dict]:
    w, here, op, actor = cx.w, cx.here, fx["fx"], cx.actor
    st = w.state
    if op == "place.feature":
        cid = f"CLM-{_next_claim(cx):06d}"
        seen = sorted(p for p in cx.present if p != actor)
        payload = {"id": cid, "statement": f"At {st['entities'][fx['at']]['name']}: {fx['text']}"[:400], "truth": "true",
                   "sensitivity": "local" if seen else "private", "about": fx["at"], "kind": f"feature_{fx['use']}"}
        if fx.get("to"):
            payload["ids"] = {"to": fx["to"]}
        if seen:                                 # seen by others, it is talk that travels (world.spread)
            payload["origin"] = {"place": fx["at"], "t": w.now}
        return [M.ev("claim", payload, summary="something about the place comes to light", visibility="local" if seen else "private",
                     loc=here, salience=2),
                M.ev("learn", {"entity": actor, "claim_id": cid, "route": "witnessed"}, participants=[(actor, "actor")],
                     summary="the PC finds something", loc=here, salience=2, visibility="private")]
    if op == "knowledge.overhear":
        return [M.ev("learn", {"entity": actor, "claim_id": fx["claim_id"], "route": "witnessed"}, participants=[(actor, "actor")],
                     summary="the PC overhears something", loc=here, salience=2, visibility="private")]
    if op == "knowledge.tell":
        return [M.ev("tell", {"speaker": fx["from"], "listener": actor, "claim_id": fx["claim_id"], "stance_asserted": "true"},
                     participants=[(fx["from"], "actor"), (actor, "target")], summary="someone tells the PC something", loc=here,
                     salience=2, visibility="private")]
    if op == "resource.gather":
        before = cx.inv[actor].get(fx["itype"])
        e = M.ev("discover", {"entity": actor, "itype": fx["itype"], "qty": fx["qty"], "at": fx["at"]},
                 changes=[(actor, f"inventory.{fx['itype']}", "inc", before, (before or 0) + fx["qty"])], participants=[(actor, "actor")],
                 summary=f"PC gathers {fx['qty']} {fx['itype']}", loc=here, salience=2)
        code = event_code(st, st["claims"][fx["claim_id"]].get("seq"))
        if code:
            e["causes"] = [code]                 # the find it comes from
        return [e]
    if op == "item.make":
        out = []
        for itype, q in sorted(fx["inputs"].items()):
            have = cx.inv[actor].get(itype)
            out.append(M.ev("consume", {"entity": actor, "itype": itype, "qty": q}, changes=[(actor, f"inventory.{itype}", "inc", have, (have or 0) - q)],
                            participants=[(actor, "actor")], summary=f"{q} {itype} go into the work", loc=here))
        iid = f"ITM-{cx.next_item:06d}"
        carried = fx.get("carried", True)
        ent = {"id": iid, "type": "item", "name": fx["name"][:80], "kind": fx["kind"], "quality": fx["quality"], "owner": actor,
               "loc": None if carried else here, "value": make_value(cx, fx), "made_by": actor, "made_day": w.now // 1440,
               "materials": sorted(fx["inputs"])}
        if _tool_ok(cx, fx):
            ent["tool"] = fx["tool_item"]       # what the maker made before and worked with now
        out.append(M.ev("create_entity", {"entity": ent}, participants=[(actor, "actor")], summary=f"{fx['name']} is made", loc=here, salience=2))
        if carried:                              # into the maker's own pack, once (projector: `make`)
            out.append(M.ev("make", {"entity": actor, "item": iid}, changes=[(actor, f"inventory.{iid}", "set", None, 1)],
                            participants=[(actor, "actor")], summary="the PC keeps what they made", loc=here))
        return out
    if op == "commitment":
        return [{"_promise": (fx["npc"], actor, fx["wording"], w.now + fx["due_minutes"])}]
    if op == "knowledge.witnessed":             # someone saw what the actor did: local talk about them, held by the one who saw
        cid = f"CLM-{_next_claim(cx):06d}"
        cx.next_claim = _next_claim(cx) + 1
        return [M.ev("claim", {"id": cid, "statement": fx["text"][:400], "truth": "true", "sensitivity": "local", "about": actor, "kind": "seen",
                               "origin": {"place": here, "t": w.now}, "ids": {"by": fx["by"]}},
                     summary="someone saw what the PC was about", visibility="local", loc=here, salience=1),
                M.ev("learn", {"entity": fx["by"], "claim_id": cid, "route": "witnessed"}, participants=[(fx["by"], "actor")],
                     summary="someone takes note", loc=here, visibility="private")]
    if op == "commitment.keep":
        item = st["open_items"][fx["item_id"]]
        npc = item["holder"]
        have, mine = cx.inv[npc].get(fx["itype"]), cx.inv[actor].get(fx["itype"])
        code = event_code(st, item.get("event_seq"))
        give = M.ev("transfer", {"itype": fx["itype"], "qty": fx["qty"], "from": npc, "to": actor, "method": "gift"},   # a good turn promised
                    changes=[(npc, f"inventory.{fx['itype']}", "inc", have, have - fx["qty"]), (actor, f"inventory.{fx['itype']}", "inc", mine, (mine or 0) + fx["qty"])],
                    participants=[(npc, "actor"), (actor, "target")], summary=f"{st['entities'][npc]['name']} does the PC the good turn they promised",
                    loc=here, salience=2)
        kept = M.ev("fulfil", {"item_id": fx["item_id"]}, participants=[(npc, "actor"), (actor, "target")], summary="a promise is kept",
                    loc=here, salience=2)
        for e in (give, kept):
            if code:
                e["causes"] = [code]             # the promise it keeps
        return [give, kept]
    raise ValueError(op)


AG3_CHECKS = dict.fromkeys(("place.feature", "knowledge.overhear", "knowledge.tell", "resource.gather", "item.make", "commitment",
                            "commitment.keep", "knowledge.witnessed"), _ag3_check)
AG3_EVENTS = dict.fromkeys(AG3_CHECKS, _ag3_events)


# ---------- the world acting on its own (no attempt): built here so the core stays the one compiler ----------

def deal_token(*parts) -> str:
    """The proposal-only key (`_deal`) that marks the two legs of one sale: the turn runner makes the later leg cite the
    earlier in `causes` (provenance, P2). Never stored: the committed event carries only the cause."""
    return "deal:" + "|".join(str(p) for p in parts)


def _hand_over(state: dict, frm: str, to: str, itype: str, qty: int, loc: str | None, summary: str, *, method: str, flags=None) -> dict | None:
    inv_f, inv_t = state["entities"][frm].get("inventory") or {}, state["entities"][to].get("inventory") or {}
    have = inv_f.get(itype, 0)
    if not _is_int(have) or have < qty:
        return None
    from .consistency import can_carry
    from .peoples import carry_limit                     # a people's frame (phase 47)
    if state["entities"][to].get("type") == "pc" and not can_carry(inv_t, itype, qty, limit=carry_limit(state, to, flags)):   # the game's own difficulty
        return None
    return M.ev("transfer", {"itype": itype, "qty": qty, "from": frm, "to": to, "method": method},
                changes=[(frm, f"inventory.{itype}", "inc", have, have - qty), (to, f"inventory.{itype}", "inc", inv_t.get(itype), (inv_t.get(itype) or 0) + qty)],
                participants=[(frm, "actor"), (to, "target")], summary=summary, loc=loc, salience=2)


def hand_item(state: dict, frm: str, to: str, iid: str, loc: str | None, *, method: str) -> dict | None:
    """One single thing (an ITM- item) passing from `frm`'s pack to `to`'s, as itself: a transfer of `item`."""
    have = (state["entities"][frm].get("inventory") or {}).get(iid)
    if have != 1 or (state["entities"].get(iid) or {}).get("type") != "item":
        return None
    theirs = (state["entities"][to].get("inventory") or {}).get(iid)
    return M.ev("transfer", {"item": iid, "qty": 1, "from": frm, "to": to, "method": method},
                changes=[(frm, f"inventory.{iid}", "inc", 1, 0), (to, f"inventory.{iid}", "inc", theirs, (theirs or 0) + 1)],
                participants=[(frm, "actor"), (to, "target")], summary=f"{state['entities'][iid]['name']} changes hands", loc=loc, salience=2)


def kindness(state: dict, npc: str, pc: str, goods: list, loc: str | None, tip: str | None = None, flags=None) -> list[dict]:
    """A person who is fond of the PC presses something small on them: the first of `goods` [(itype, qty)] they have;
    with nothing to give, they tip the PC off: `tip`, a claim they hold that the PC does not (a `tell`)."""
    for itype, qty in goods:
        e = _hand_over(state, npc, pc, itype, qty, loc, f"{state['entities'][npc]['name']} presses something on the PC", method="gift", flags=flags)
        if e:
            return [e]
    if tip and tip in state.get("claims", {}) and _held(state, npc, tip) and not _held(state, pc, tip):
        return [M.ev("tell", {"speaker": npc, "listener": pc, "claim_id": tip, "stance_asserted": "true"},
                     participants=[(npc, "actor"), (pc, "target")], summary=f"{state['entities'][npc]['name']} tips the PC off",
                     loc=loc, salience=2, visibility="private")]
    return []


def follow_through(state: dict, npc: str, pc: str, item_id: str, goods: list, loc: str | None, flags=None) -> list[dict]:
    """A person keeps the good turn they promised the PC: they hand over the first of `goods` they have, and the promise
    is kept. With nothing to give they keep it for another day (no events)."""
    item = state.get("open_items", {}).get(item_id)
    if not item or item["status"] != "open" or item.get("holder") != npc or item.get("counterparty") != pc:
        return []
    gift = kindness(state, npc, pc, goods, loc, flags=flags)
    if not gift:
        return []
    gift[0]["summary"] = f"{state['entities'][npc]['name']} does the PC the good turn they promised"
    return gift + [M.ev("fulfil", {"item_id": item_id}, participants=[(npc, "actor"), (pc, "target")], summary="a promise is kept",
                        loc=loc, salience=2)]


def pc_said(state: dict, pc: str, listener: str, cid: str, statement: str, loc: str | None, t: int) -> list[dict]:
    """The PC's own assertion, held by the listener as the PC's word (conversation realism, MA-020): a claim (truth unknown,
    by the PC, the words as said) and the PC's `tell` of it. Authorised by the assertion itself (mechanics.consent, the
    agency ledger's talk_assert); the tell's summary is what was said, so it is remembered as words, never as 'something'."""
    return [M.ev("claim", {"id": cid, "statement": statement[:400], "truth": "unknown", "sensitivity": "local", "kind": "pc_said", "by": pc,
                           "origin": {"place": loc, "t": t}}, summary="the PC says something", visibility="private", loc=loc, salience=2),
            M.ev("tell", {"speaker": pc, "listener": listener, "claim_id": cid, "stance_asserted": "true"},
                 participants=[(pc, "actor"), (listener, "target")], summary=statement[:160], visibility="private", loc=loc, salience=1)]


def tells_pc(state: dict, npc: str, pc: str, cid: str, loc: str | None) -> list[dict]:
    """Someone who comes over to the PC with news tells it (conversation realism, initiative): staged only when the shown
    line carried it (turn.record_speech, `out.told`)."""
    return [M.ev("tell", {"speaker": npc, "listener": pc, "claim_id": cid, "stance_asserted": "true"},
                 participants=[(npc, "actor"), (pc, "target")], summary=f"{state['entities'][npc]['name']} tells the PC some news",
                 visibility="private", salience=3, loc=loc)]


def gossip(state: dict, npc: str, pc: str, statement: str, loc: str, t: int, n: int) -> list[dict]:
    """A person with a grudge against the PC talks: a claim about the PC, local, that travels as rumour."""
    return [M.ev("claim", {"id": f"CLM-{n:06d}", "statement": statement[:400], "truth": "unknown", "sensitivity": "local", "about": pc,
                           "kind": "gossip", "origin": {"place": loc, "t": t}, "ids": {"by": npc}},
                 summary="talk about the PC", visibility="local", loc=loc, salience=1)]


# ======================================================================================================
# Creative compiler M1: things (docs/systems/45_creative_compiler.md)
# ======================================================================================================
#
# Four ops on the things of a scene (runtime/things.py, rules/things.json), validated by the same seven checks and
# compiled to `create_entity` (a fixture the place ordinarily has, the first time it is changed; a part that comes
# off) and `alter` (the projector kind that changes a thing):
#   thing.detach   a part comes off a thing: the thing has one fewer and is the worse for it; the part is a new item,
#                  still its owner's, in the actor's hands
#   thing.secure   something rigid the actor holds is fixed to a thing (a leg wedged under the door), which is then held
#   thing.release  what holds a thing is pulled free, back into the actor's hands
#   thing.damage   a thing is left damaged or broken
# `thing` is an item id or "new:<class>" (the one this place ordinarily has). Nothing here trusts the effect's own
# fields for what exists, who holds what or what a part is worth: all of it is read from canon and the catalogue.

THING_SHAPES = {
    "thing.detach": {"thing": "id", "part": "str", "quality": "str"},
    "thing.secure": {"thing": "id", "with": "id", "use": "str", "hold": "str"},
    "thing.release": {"thing": "id", "with": "id"},
    "thing.damage": {"thing": "id", "to": "str"},
    "thing.take": {"thing": "id"},
}
# Mending is a deed of the entity family (a craft attempt may lead to it; rules/effects.json), on a thing: its shape is kept
# apart from the thing family's, and it is checked and built by the same thing code.
REPAIR_SHAPES = {
    "thing.repair": {"thing": "id", "to": "str", "inputs": "inputs"},   # the same thing made whole again, a step at a time (2026-11-22)
}
THING_OPS = THING_SHAPES | REPAIR_SHAPES


def _thing(cx: _Cx, fx: dict) -> tuple[dict | None, bool]:
    from . import things as T
    if fx.get("fx") == "thing.take":             # a loose part lying here (not a fixture, not fixed to anything)
        e = cx.w.state["entities"].get(fx.get("thing")) if isinstance(fx.get("thing"), str) else None
        return (e, False) if e and e.get("type") == "item" and e.get("kind") == "part" else (None, False)
    if "scene" not in cx.__dict__:
        cx.scene = T.scene(cx.w) if getattr(cx.w, "region", None) is not None else frozenset()
    return T.resolve(cx.w.state, cx.place, fx.get("thing"), cx.scene) if cx.place else (None, False)


def _part_value(cx: _Cx, fx: dict) -> int:
    from . import things as T
    t, _new = _thing(cx, fx)
    spec = (T.CLASSES.get((t or {}).get("class")) or {}).get("parts", {}).get(fx.get("part")) or {}
    return int(spec.get("value", 0) * QUALITY.get(fx.get("quality"), 0))


def _touches(fx: dict, cx: _Cx) -> set:
    t, _new = _thing(cx, fx)
    return {x for x in ((t or {}).get("id") or fx.get("thing"), fx.get("with")) if x}


def _thing_check(stage: str, i: int, fx: dict, cx: _Cx) -> Finding | None:
    from . import things as T
    from .project import MECH
    op, ents, A = fx["fx"], cx.w.state["entities"], MECH["alter"]
    if stage == "schema":
        ok = {"thing.detach": lambda: fx["quality"] in T.TH["part_quality"].values(),
              "thing.secure": lambda: fx["use"] in A["state"]["use"] and fx["hold"] in A["state"]["held"],
              "thing.release": lambda: True,
              "thing.damage": lambda: fx["to"] in T.ORDER[1:], "thing.take": lambda: True,
              "thing.repair": lambda: fx["to"] in T.ORDER[:-1]}[op]()
        return None if ok else Finding(i, "schema", "bad_field", f"{op} names a state the world does not have")
    t, new = _thing(cx, fx)
    if op == "thing.repair":                     # the same thing, here or in hand, made a step better; its materials used up
        if stage == "canon":
            if t is None or new:
                return Finding(i, "canon", "no_thing", "there is nothing damaged like that here")
            if T.ORDER.index(fx["to"]) >= T.ORDER.index(t.get("condition", "intact")):
                return Finding(i, "canon", "already", f"{t['name']} needs no mending")
            return Finding(i, "canon", "once", "one thing at a time") if _touches(fx, cx) & cx.__dict__.get("touched", set()) else None
        if stage == "causality" and cx.inv[cx.actor].get(t["id"]) != 1 and t.get("loc") != cx.here:
            return Finding(i, "causality", "not_nearby", "that is not where you are")
        if stage == "conservation":
            held = cx.inv[cx.actor]
            short = {k: q for k, q in fx["inputs"].items() if not _is_int(held.get(k, 0)) or held.get(k, 0) < q}
            if short:
                return Finding(i, "conservation", "lacks", "you have no " + " or ".join(sorted(short)) + " to mend it with")
        return None
    if stage == "canon":
        if t is None:
            return Finding(i, "canon", "no_thing", "there is nothing like that here")
        if t.get("kind") == "part" and op != "thing.take":   # a part: only breaking it, and only in the actor's own hands
            if op != "thing.damage" or cx.inv[cx.actor].get(t["id"]) != 1:
                return Finding(i, "canon", "no_affordance", f"{t['name']} is not something that can be done to")
            if T.ORDER.index(fx["to"]) <= T.ORDER.index(t.get("condition", "intact")):
                return Finding(i, "canon", "already", f"{t['name']} is {t.get('condition')} already")
            return Finding(i, "canon", "once", "one thing at a time") if _touches(fx, cx) & cx.__dict__.get("touched", set()) else None
        if op == "thing.take":
            if t.get("fixed_to") or t.get("loc") is None:
                return Finding(i, "canon", "not_loose", f"{t['name']} is not lying loose")
            return Finding(i, "canon", "once", "one thing at a time") if _touches(fx, cx) & cx.__dict__.get("touched", set()) else None
        cls = T.CLASSES[t["class"]]
        if op[6:] not in cls["ops"]:
            return Finding(i, "canon", "no_affordance", f"{t['name']} is not something that can be done to")
        if _touches(fx, cx) & cx.__dict__.get("touched", set()):
            return Finding(i, "canon", "once", "one thing at a time")
        tool = ents.get(fx.get("with")) if op in ("thing.secure", "thing.release") else None
        if op == "thing.detach":
            if fx["part"] not in cls["parts"]:
                return Finding(i, "canon", "no_part", f"{t['name']} has no {fx['part']} to take off")
            if (t.get("parts") or {}).get(fx["part"], 0) < 1:
                return Finding(i, "canon", "no_part", f"{t['name']} has no {fx['part']} left")
        elif op == "thing.secure":
            if (tool or {}).get("type") != "item" or T.is_thing(tool) and tool.get("kind") == "fixture":
                return Finding(i, "canon", "no_tool", "there is nothing of the kind to do it with")
            if t.get("condition") == "broken":
                return Finding(i, "canon", "broken", f"{t['name']} is broken: there is nothing left to hold shut")
            if (t.get("state") or {}).get("held"):
                return Finding(i, "canon", "already", f"{t['name']} is held shut already")
        elif op == "thing.release":
            if new or (tool or {}).get("fixed_to") != t.get("id") or not (t.get("state") or {}).get("held"):
                return Finding(i, "canon", "not_held", f"nothing is holding {t['name']}")
        elif op == "thing.damage":
            if T.ORDER.index(fx["to"]) <= T.ORDER.index(t.get("condition", "intact")):
                return Finding(i, "canon", "already", f"{t['name']} is {t.get('condition')} already")
        return None
    if stage == "causality":
        if t.get("kind") == "part" and op == "thing.damage":
            return None                                  # in hand (checked in canon)
        if t.get("loc") != cx.here:
            return Finding(i, "causality", "not_nearby", "that is not where you are")
        if op == "thing.release" and ents[fx["with"]].get("loc") != cx.here:
            return Finding(i, "causality", "not_nearby", "that is not where you are")
        return None
    if stage == "prerequisite":
        if op == "thing.secure" and (not ents[fx["with"]].get("rigid") or ents[fx["with"]].get("condition") == "broken"):
            return Finding(i, "prerequisite", "tool", f"{ents[fx['with']]['name']} will not hold anything shut")
        return None
    if stage == "conservation":
        from .consistency import can_carry
        if op == "thing.secure" and cx.inv[cx.actor].get(fx["with"]) != 1:
            return Finding(i, "conservation", "lacks", f"you do not have {ents[fx['with']]['name']} in hand")
        if op == "thing.take" and not can_carry(cx.inv[cx.actor], fx["thing"], 1, limit=_pc_limit(cx, cx.actor)):
            return Finding(i, "conservation", "carry", "you cannot carry any more")
        if op == "thing.detach" and not can_carry(cx.inv[cx.actor], f"ITM-{cx.next_item:06d}", 1, limit=_pc_limit(cx, cx.actor)) or \
                op == "thing.release" and not can_carry(cx.inv[cx.actor], fx["with"], 1, limit=_pc_limit(cx, cx.actor)):
            return Finding(i, "conservation", "carry", "you cannot carry any more")
        return None
    return None


def _thing_events(i: int, fx: dict, cx: _Cx) -> list[dict]:
    from . import things as T
    w, here, op, actor = cx.w, cx.here, fx["fx"], cx.actor
    ents = w.state["entities"]
    t, new = _thing(cx, fx)
    out = []
    if new:                                      # the fixture becomes canon the first time something changes it
        owner = T.keeper(w.state, here)
        t = dict(t, id=f"ITM-{cx.next_item:06d}") | ({"owner": owner} if owner else {})
        out.append(M.ev("create_entity", {"entity": t}, summary=f"{t['name']} is changed for the first time", loc=here, visibility="private"))
    tid, who = t["id"], [(actor, "actor")]
    cond = t.get("condition", "intact")

    def alter(item, op_, changes, summary, salience=2):
        return M.ev("alter", {"item": item, "by": actor, "op": op_}, changes=changes, participants=who, summary=summary, loc=here, salience=salience)
    if op == "thing.detach":
        spec = T.CLASSES[t["class"]]["parts"][fx["part"]]
        left = t["parts"][fx["part"]] - 1
        worse = "broken" if left < spec["stands_on"] else "damaged"
        worse = worse if T.ORDER.index(worse) > T.ORDER.index(cond) else cond
        out.append(alter(tid, "state", [(tid, f"parts.{fx['part']}", "set", left + 1, left)] + ([(tid, "condition", "set", cond, worse)] if worse != cond else []),
                         f"a {fx['part']} is taken off {t['name']}"))
        pid = f"ITM-{cx.next_item + (1 if new else 0):06d}"
        part = {"id": pid, "type": "item", "name": spec["name"], "kind": "part", "part": fx["part"], "part_of": tid, "quality": fx["quality"],
                "loc": here, "value": _part_value(cx, fx), "rigid": bool(spec.get("rigid")) and fx["quality"] != "botched"} | \
            ({"owner": t["owner"]} if t.get("owner") else {})
        out.append(M.ev("create_entity", {"entity": part}, participants=who, summary=f"{spec['name']} comes away", loc=here, salience=2))
        out.append(alter(pid, "take", [(pid, "loc", "set", here, None), (actor, f"inventory.{pid}", "set", None, 1)], f"the PC has {spec['name']} in hand", 1))
    elif op == "thing.secure":
        wid = fx["with"]
        out.append(alter(wid, "put", [(wid, "loc", "set", None, here), (actor, f"inventory.{wid}", "set", 1, None), (wid, "fixed_to", "set", None, tid),
                                      (wid, "state.use", "set", (ents[wid].get("state") or {}).get("use"), fx["use"])],
                         f"{ents[wid]['name']} is set against {t['name']}", 1))
        out.append(alter(tid, "state", [(tid, "state.held", "set", None, fx["hold"])], f"{t['name']} {HELD}"))
    elif op == "thing.release":
        wid = fx["with"]
        out.append(alter(tid, "state", [(tid, "state.held", "set", t["state"]["held"], None)], f"{t['name']} is free again"))
        out.append(alter(wid, "take", [(wid, "fixed_to", "set", tid, None), (wid, "state.use", "set", (ents[wid].get("state") or {}).get("use"), None),
                                       (wid, "loc", "set", here, None), (actor, f"inventory.{wid}", "set", None, 1)],
                         f"the PC has {ents[wid]['name']} in hand", 1))
    elif op == "thing.damage":
        held = (t.get("state") or {}).get("held")
        broke = fx["to"] == "broken" and held
        out.append(alter(tid, "state", [(tid, "condition", "set", t.get("condition"), fx["to"])] +
                         ([(tid, "state.held", "set", held, None)] if broke else []), f"{t['name']} is {fx['to']}"))
        if broke:                                # what held it shut is left lying loose, as when it is pulled free
            for wid in sorted(w_["id"] for w_ in T.fixed_to(w.state, tid)):
                out.append(alter(wid, "state", [(wid, "fixed_to", "set", tid, None),
                                                (wid, "state.use", "set", (ents[wid].get("state") or {}).get("use"), None)],
                                 f"{ents[wid]['name']} is left lying loose", 0))
    elif op == "thing.take":
        out.append(alter(tid, "take", [(tid, "loc", "set", here, None), (actor, f"inventory.{tid}", "set", None, 1)], f"the PC picks up {t['name']}", 1))
    elif op == "thing.repair":                   # the same entity, its history kept: only its condition changes
        for itype, q in sorted(fx["inputs"].items()):
            have = cx.inv[actor].get(itype)
            out.append(M.ev("consume", {"entity": actor, "itype": itype, "qty": q}, changes=[(actor, f"inventory.{itype}", "inc", have, (have or 0) - q)],
                            participants=who, summary=f"{q} {itype} go into the mending", loc=here))
        out.append(alter(tid, "state", [(tid, "condition", "set", cond, fx["to"])], f"{t['name']} is mended, {fx['to']} now"))   # op "state": a condition change (event schema)
    return out


# ---------- the world acting on things and going out on its own (no attempt): built here so the core stays the one compiler ----------

HELD = "is held shut"


def held_since(state: dict, loc: str) -> int | None:
    """When the door at `loc` was last held shut, read back from canon's event rows."""
    return next((e["t_end"] for e in reversed(state.get("events") or []) if e.get("kind") == "alter" and e.get("loc") == loc
                 and (e.get("summary") or "").endswith(HELD)), None)


def own_door_due(state: dict, npc: dict, loc: str, now: int) -> bool:
    """Is this the person's own door, held long enough that they deal with it (pull it free from inside, break it open
    from outside)? So no hold lasts for ever, and none gives way the moment it is set."""
    from . import things as T
    since = held_since(state, loc)
    return npc.get("home_loc") == loc and since is not None and now - since >= T.TH["own_door_minutes"]


def pulled_free(state: dict, who: str, loc: str, forced: bool = False, own: bool = False) -> list[dict]:
    """Someone opens a held door at `loc` for themselves: from inside they pull out what holds it; from outside (`forced`)
    a loose hold gives way to a shove. The door is free and what held it lies loose on the floor."""
    from . import things as T
    h = T.hold(state, loc)
    if not h or not h[1] or (forced and not own and h[0]["state"]["held"] != "loose"):   # one's own door is broken open if need be
        return []
    door, w = h
    name = state["entities"][who]["name"]
    evs = [M.ev("alter", {"item": door["id"], "by": who, "op": "state"}, changes=[(door["id"], "state.held", "set", door["state"]["held"], None)],
                participants=[(who, "actor")], summary=f"{name} {'forces' if forced else 'frees'} {door['name']}", loc=loc, salience=1),
           M.ev("alter", {"item": w["id"], "by": who, "op": "state"},
                changes=[(w["id"], "fixed_to", "set", door["id"], None), (w["id"], "state.use", "set", (w.get("state") or {}).get("use"), None)],
                participants=[(who, "actor")], summary=f"{w['name']} is left lying loose", loc=loc, salience=0)]
    return evs


def sold(state: dict, seller: str, buyer: str, item: str, qty: int, price: int, loc: str | None) -> list[dict]:
    """A sale both sides have agreed (the buyer by their own decision, psychology.decide; the seller by their yes to the
    price): the thing or goods go to the buyer, the price to the seller, and a single thing becomes the buyer's own."""
    ents = state["entities"]
    s_inv, b_inv = ents[seller].get("inventory") or {}, ents[buyer].get("inventory") or {}
    if price < 1 or (b_inv.get("copper") or 0) < price:
        return []
    unique = item.startswith("ITM-")
    if unique:
        give = hand_item(state, seller, buyer, item, loc, method="purchase")
        name = ents.get(item, {}).get("name", "it")
    else:
        have, theirs = s_inv.get(item), b_inv.get(item)
        give = M.ev("transfer", {"itype": item, "qty": qty, "from": seller, "to": buyer, "method": "purchase"}, changes=[
            (seller, f"inventory.{item}", "inc", have, have - qty), (buyer, f"inventory.{item}", "inc", theirs, (theirs or 0) + qty)],
            participants=[(seller, "actor"), (buyer, "target")], summary=f"{qty} {item} sold", loc=loc) if isinstance(have, int) and have >= qty else None
        name = f"{qty} {item.replace('_', ' ')}"
    if give is None:
        return []
    have_c, mine_c = b_inv.get("copper"), s_inv.get("copper")
    pay = M.ev("transfer", {"itype": "copper", "qty": price, "from": buyer, "to": seller, "for": "goods", "method": "sale"}, minutes=1, changes=[
        (buyer, "inventory.copper", "inc", have_c, have_c - price), (seller, "inventory.copper", "inc", mine_c, (mine_c or 0) + price)],
        participants=[(buyer, "actor"), (seller, "target")], summary=f"{ents[buyer]['name']} pays {price} copper for {name}"[:160], loc=loc)
    give["_deal"] = pay["_deal"] = deal_token(seller, buyer, item, qty, price)   # one sale: the payment cites the goods (P2)
    out = [give, pay]
    if unique:
        out.append(M.ev("alter", {"item": item, "by": buyer, "op": "own"}, changes=[(item, "owner", "set", ents[item].get("owner"), buyer)],
                        participants=[(buyer, "actor")], summary=f"{name} is {ents[buyer]['name']}'s now"[:160], loc=loc, salience=0))
    return out


STEPS_OUT = "steps out to see what is going on"
NOISY = ("is taken off", "is damaged", "is broken")      # summaries of deeds on things that can be heard from the next street


def heard_nearby(state: dict, loc: str, now: int, minutes: int) -> bool:
    """Was there, within the last `minutes`, a loud deed on a thing somewhere else in this settlement (not in `loc`, where
    it would have been seen, not heard)? Read back from canon's event rows; who did it is not part of what was heard."""
    ents = state["entities"]
    town = lambda x: (ents.get(x) or {}).get("parent") or x   # noqa: E731
    for e in reversed(state.get("events") or []):
        if e.get("t_end", 0) < now - minutes:
            break
        if e.get("kind") == "alter" and e.get("loc") and e["loc"] != loc and town(e["loc"]) == town(loc) \
                and any(n in (e.get("summary") or "") for n in NOISY):
            return True
    return False


def out_looking(state: dict, npc: dict, now: int, minutes: int) -> bool:
    """Has this person stepped out to look at something within the last `minutes` (and so is not yet back at their day)?"""
    want = f"{npc['name']} {STEPS_OUT}"[:160]
    for e in reversed(state.get("events") or []):
        if e.get("t_end", 0) < now - minutes:
            break
        if e.get("kind") == "move" and e.get("summary") == want:
            return True
    return False


def steps_out(state: dict, npc: str, to: str, why: str) -> list[dict]:
    """A person who has decided to go and look somewhere nearby goes (their own decision: psychology.decide). From a place
    whose door is held they first pull it free, being inside."""
    if (state["entities"][npc].get("jailed_until") or 0) > state.get("clock", 0):
        return []                                        # in the cells: willing or not, they go nowhere
    e = state["entities"][npc]
    here = e["loc"]
    from . import survival as SURV                      # a PC out on the road is not in the room they set out from
    left = sorted(x["id"] for x in state["entities"].values() if x.get("type") in ("npc", "pc") and x["id"] != npc
                  and x.get("loc") == here and x.get("status", "alive") == "alive" and not SURV.away_on_road(state, x))
    return pulled_free(state, npc, here) + [
        M.ev("move", {"entity": npc, "from": here, "to": to, "mode": "walk"}, changes=[(npc, "loc", "set", here, to)],
             participants=[(npc, "actor")] + [(x, "witness") for x in left], summary=f"{e['name']} {why}"[:160], loc=here, salience=1)]


AG3_CHECKS.update(dict.fromkeys(THING_OPS, _thing_check))
AG3_EVENTS.update(dict.fromkeys(THING_OPS, _thing_events))


# ======================================================================================================
# Consequences decided elsewhere (phases 47-48: peoples, survival's road, discretion): built here so the core stays
# the one compiler
# ======================================================================================================
#
# These are not attempts: the decision was made before the event exists (an NPC's own yes or no through
# psychology.decide, a /gift or /feed command the player issued, the road's day-stages the player chose, a burden on
# the clock). So they do not pass the attempt checks of `compile`, which would also restate their time and summaries.
# Each builder checks what canon must hold for its event (the people named exist; a regard moves on a real axis; a
# claim id is fresh; harm never goes past 1 hp; a payment is covered) and fails closed (ValueError, or None where the
# caller has a fallback). The agency ledger still runs over every staged event in the turn engine.

CLAIM_ID_RE = re.compile(r"CLM-\d{6}")


def _known(state: dict, *ids) -> None:
    ents = state.get("entities", {})
    for x in ids:
        if x not in ents:
            raise ValueError(f"no such entity: {x}")


def _parts_known(state: dict, parts) -> list:
    parts = list(parts)
    _known(state, *(i for i, _ in parts))
    return parts


def spend_time(state: dict, parts, minutes: int, reason: str, summary: str = "", loc: str | None = None,
               visibility: str = "local", salience: int = 1) -> dict:
    """Time the people in `parts` spend (a moment's closeness, a night, a day's walking, a camp): one time_pass."""
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0:
        raise ValueError(f"bad minutes: {minutes!r}")
    return M.ev("time_pass", {"reason": reason}, minutes=minutes, participants=_parts_known(state, parts), summary=summary,
                visibility=visibility, loc=loc, salience=salience)


def regard(state: dict, npc: str, axis: str, delta: int) -> dict:
    """How `npc` sees the PC moves, as the turn engine's `_relate` marker (it cites the deed and applies the D9 caps)."""
    _known(state, npc)
    if axis not in AXES or not _is_int(delta) or not delta:
        raise ValueError(f"bad regard: {axis} {delta!r}")
    return {"_relate": (npc, axis, delta)}


def relate(state: dict, a: str, b: str, axis: str, delta: int, code, salience: int = 0) -> dict:
    """How `a` sees `b` moves by `delta` (at most 3 either way), citing the event code `code`."""
    _known(state, a, b)
    if axis not in AXES or not _is_int(delta) or not delta:
        raise ValueError(f"bad relate: {axis} {delta!r}")
    return M.ev("relate", {"a": a, "b": b, "axis": axis, "delta": max(-3, min(3, delta)), "reason_code": code},
                participants=[(a, "actor"), (b, "target")], summary=f"{axis} shifts", visibility="private", salience=salience)


def record_claim(state: dict, payload: dict, parts=(), summary: str = "", loc: str | None = None, visibility: str = "private",
                 salience: int = 1) -> dict:
    """A true thing that happened, as a claim with a fresh id (who holds it comes by `learns`)."""
    cid = payload.get("id")
    if not isinstance(cid, str) or not CLAIM_ID_RE.fullmatch(cid) or cid in state.get("claims", {}) or not payload.get("statement"):
        raise ValueError(f"bad claim: {cid!r}")
    return M.ev("claim", payload, participants=_parts_known(state, parts), summary=summary, visibility=visibility, loc=loc,
                salience=salience)


def open_case(state: dict, entity: dict, summary: str = "") -> dict:
    """The watch opens a case (causal S2: one with no suspect yet): a new case thread under a fresh THR id, with no change
    to anyone. Fails closed on a taken or malformed id, or anything but a case thread."""
    tid = entity.get("id")
    if not isinstance(tid, str) or not re.fullmatch(r"THR-\d{6}", tid) or tid in state["entities"] \
            or entity.get("type") != "thread" or entity.get("kind") != "case":
        raise ValueError(f"bad case: {tid!r}")
    return M.ev("create_entity", {"entity": entity}, summary=summary, visibility="private", salience=0)


def learns(state: dict, who: str, cid: str, route: str = "witnessed", summary: str = "", loc: str | None = None,
           visibility: str = "private", salience: int = 1) -> dict:
    """`who` comes to hold claim `cid` (one recorded with it, or already in canon)."""
    _known(state, who)
    return M.ev("learn", {"entity": who, "claim_id": cid, "route": route}, participants=[(who, "actor")], summary=summary,
                visibility=visibility, loc=loc, salience=salience)


def blocked_attempt(state: dict, actor: str, target: str, statement: str, deed: str, holders, loc: str | None, t: int) -> list[dict]:
    """A deed `actor` moved to do to `target` that was stopped before anything landed (phase 49: a hand raised to a child):
    one true, local claim about the actor, held as witnessed by `holders` (the target first, then everyone who saw it).
    It carries no change: nobody's body, state or place moves. Regard moves separately, by `relate`, citing this claim's
    event. Fails closed on an unknown person, a claim about oneself or a stale id."""
    _known(state, actor, target, *holders)
    if actor == target or not statement or not deed:
        raise ValueError("bad attempt")
    n = 1 + max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0])
    cid = f"CLM-{n:06d}"
    out = [record_claim(state, {"id": cid, "statement": statement[:400], "truth": "true", "sensitivity": "local", "about": actor,
                                "kind": "incident", "deed": deed, "ids": {"toward": target}, "origin": {"place": loc, "t": t}},
                        parts=[(actor, "actor"), (target, "target")], summary="a hand raised and stopped", loc=loc, visibility="local",
                        salience=2)]
    for h in dict.fromkeys(holders):
        out.append(learns(state, h, cid, route="witnessed", summary="saw it", loc=loc))
    return out


def harm(state: dict, eid: str, amount: int, source: str, actor: str | None = None) -> dict | None:
    """Harm through a damage event, never past 1 hp (only a confirmed risk can kill the PC; a burden or a gift never
    kills anyone). None when there is nothing to take."""
    _known(state, eid)
    ent = state["entities"][eid]
    hp = ent.get("hp")
    if hp is None:
        return None
    amt = min(amount, hp - 1)
    if amt <= 0:
        return None
    return M.ev("damage", {"entity": eid, "amount": amt, "source": source},
                participants=[(eid, "target")] + ([(actor, "actor")] if actor and actor != eid else []),
                changes=[(eid, "hp", "inc", hp, hp - amt)], summary="someone is hurt", visibility="local", loc=ent.get("loc"), salience=2)


def road_bite(state: dict, eid: str, amount: int, source: str, loc: str, summary: str) -> dict | None:
    """A beast's bite met on the road into `loc` (runtime/encounters.py): a damage event that never takes the last hp.
    None when there is nothing to take."""
    _known(state, eid, loc)
    hp = state["entities"][eid].get("hp")
    amt = min(amount, (hp or 0) - 1) if hp is not None else 0
    if amt <= 0:
        return None
    return M.ev("damage", {"entity": eid, "amount": amt, "source": source}, minutes=0, changes=[(eid, "hp", "inc", hp, hp - amt)],
                participants=[(eid, "target")], summary=summary, loc=loc, salience=2)


def met_on_road(state: dict, entity: dict, summary: str) -> dict:
    """Someone or something met on the road (runtime/encounters.py), made where it was met: a fresh id at a known place."""
    if entity["id"] in state.get("entities", {}):
        raise ValueError(f"id already in canon: {entity['id']}")
    _known(state, entity["loc"])
    return M.ev("create_entity", {"entity": entity}, minutes=0, summary=summary, loc=entity["loc"], visibility="local")


def roadside_opened(state: dict, entity: dict, summary: str) -> dict:
    """A temporary road location made where a journey stands still (survival.keep_camp): a fresh `loc` id, kind roadside."""
    if entity["id"] in state.get("entities", {}) or entity.get("type") != "loc" or entity.get("kind") != "roadside":
        raise ValueError(f"not a new roadside location: {entity.get('id')}")
    return M.ev("create_entity", {"entity": entity}, minutes=0, summary=summary, loc=entity["id"], visibility="local", salience=0)


def roadside_closed(state: dict, loc_id: str, summary: str) -> dict | None:
    """The PC has left a temporary road location: active to closed, one way; None when it is not an open one."""
    _known(state, loc_id)
    e = state["entities"][loc_id]
    if e.get("kind") != "roadside" or e.get("status") != "active":
        return None
    return M.ev("status_change", {"entity": loc_id, "from": "active", "to": "closed"}, changes=[(loc_id, "status", "set", "active", "closed")],
                summary=summary, visibility="local", salience=0, loc=loc_id)


def moves_on(state: dict, eid: str, summary: str, witnesses=()) -> dict:
    """Someone met on the road goes on their way (runtime/encounters.py `linger_minutes`): alive to departed, one way."""
    _known(state, eid)
    e = state["entities"][eid]
    if e.get("status", "alive") != "alive":
        raise ValueError(f"{eid} is not here to move on")
    return M.ev("status_change", {"entity": eid, "from": "alive", "to": "departed"}, changes=[(eid, "status", "set", "alive", "departed")],
                participants=[(eid, "actor")] + [(x, "witness") for x in witnesses], summary=summary, visibility="local",
                salience=1, loc=e.get("loc"))


def condition(state: dict, eid: str, cid: str, after: dict, why: str, summary: str, loc: str | None = None) -> dict:
    """A condition on `eid` is made (no `cid` on them yet) or changed (its `heals_t` moved by rest or a touch)."""
    _known(state, eid)
    before = (state["entities"][eid].get("conditions") or {}).get(cid)
    return M.ev("condition", {"entity": eid, "cid": cid, "status": after["status"], "kind": after["kind"], "site": after["site"], "why": why},
                participants=[(eid, "target")], changes=[(eid, f"conditions.{cid}", "set", before, after)], loc=loc,
                summary=summary, visibility="local", salience=2 if before is None else 1)


def pay(state: dict, frm: str, to: str, qty: int, why: str, loc: str | None, visibility: str = "private", *, method: str) -> dict | None:
    """Copper paid from `frm` to `to` for `why`, covered by what `frm` holds (None when it is not)."""
    _known(state, frm, to)
    have = (state["entities"][frm].get("inventory") or {}).get("copper", 0)
    if not _is_int(qty) or qty < 1 or not _is_int(have) or have < qty:
        return None
    theirs = (state["entities"][to].get("inventory") or {}).get("copper")
    return M.ev("transfer", {"itype": "copper", "qty": qty, "from": frm, "to": to, "for": why, "method": method},
                participants=[(frm, "actor"), (to, "target")],
                changes=[(frm, "inventory.copper", "inc", have, have - qty), (to, "inventory.copper", "inc", theirs, (theirs or 0) + qty)],
                summary=f"{qty} copper change hands", visibility=visibility, loc=loc)


def entry_refused(state: dict, who: str, to: str, at: int, flags=None) -> str | None:
    """Why `who` cannot go into `to` at time `at` (consistency.entry: a people's threshold, banishment, a held door, a bar,
    the curfew, opening hours), or None."""
    from . import consistency as CON
    _known(state, who, to)
    ok, why = CON.entry(state, who, state["entities"][to] | {"id": to}, at, flags=flags)
    return None if ok else why


def arrive(state: dict, who: str, frm: str, to: str, minutes: int, summary: str, at: int, flags=None, salience: int = 2) -> dict:
    """`who` walks from `frm` to `to`, arriving after `minutes` at time `at` (the end of a journey). The destination must
    let them in at `at` (`entry_refused`); the caller asks first and refuses in words, so a refusal here fails closed."""
    _known(state, who, frm, to)
    if isinstance(minutes, bool) or not isinstance(minutes, (int, float)) or minutes < 0:
        raise ValueError(f"bad arrival: {who} {frm}->{to}")
    why = entry_refused(state, who, to, at, flags)
    if why:
        raise ValueError(f"no entry: {why}")
    return M.ev("move", {"entity": who, "from": frm, "to": to, "mode": "walk"}, minutes=minutes,
                changes=[(who, "loc", "set", frm, to)], participants=[(who, "actor")], summary=summary, loc=to, salience=salience)


# ---------- the body and the road (survival, phase 47): the same carriers, in the shapes its events have always had ----------

def wear_down(state: dict, eid: str, amount: int, source: str, summary: str) -> dict | None:
    """What hunger takes from the body: a damage event that never goes past 1 hp (hunger ends in a collapse and a rescue,
    never a death). None when there is nothing to take."""
    _known(state, eid)
    ent = state["entities"][eid]
    hp = ent.get("hp")
    if not _is_int(hp) or not _is_int(amount):
        return None
    amt = min(amount, hp - 1)
    if amt <= 0:
        return None
    return M.ev("damage", {"entity": eid, "amount": amt, "source": source}, participants=[(eid, "target")],
                changes=[(eid, "hp", "set", hp, hp - amt)], summary=summary, visibility="local", loc=ent.get("loc"))


def slowed(state: dict, eid: str, cid: str, minutes: int, summary: str) -> dict | None:
    """An active condition `eid` has heals `minutes` later (a wound while starving). None when there is none to slow."""
    _known(state, eid)
    c = (state["entities"][eid].get("conditions") or {}).get(cid)
    if not c or c.get("status") != "active" or not _is_int(c.get("heals_t")) or not _is_int(minutes) or minutes < 0:
        return None
    return M.ev("condition", {"entity": eid, "cid": cid, "status": "active", "kind": c["kind"], "site": c["site"]},
                participants=[(eid, "target")], changes=[(eid, f"conditions.{cid}", "set", c, dict(c, heals_t=c["heals_t"] + minutes))],
                summary=summary, visibility="local", loc=state["entities"][eid].get("loc"))


def used_up(state: dict, eid: str, itype: str, qty: int, summary: str, role: str = "actor") -> dict | None:
    """`qty` of `itype` leaves `eid`'s pack for good (eaten, burned, paid away on the road, lost, taken while they slept):
    covered by what they hold, or None."""
    _known(state, eid)
    have = (state["entities"][eid].get("inventory") or {}).get(itype, 0)
    if not _is_int(qty) or qty < 1 or not _is_int(have) or have < qty:
        return None
    return M.ev("consume", {"entity": eid, "itype": itype, "qty": qty}, participants=[(eid, role)],
                changes=[(eid, f"inventory.{itype}", "set", (state["entities"][eid].get("inventory") or {}).get(itype), have - qty)],
                summary=summary, visibility="local", loc=state["entities"][eid].get("loc"))


def foraged(state: dict, eid: str, itype: str, at: str, t: int, summary: str) -> dict | None:
    """One `itype` found at `at` at time `t`, within the place's find budget for that day (referee.json discover), or None."""
    _known(state, eid, at)
    if (state.get("discoveries") or {}).get(f"{at}|{t // 1440}", 0) >= 1:
        return None                                      # the day's find is spent
    inv = state["entities"][eid].get("inventory") or {}
    return M.ev("discover", {"entity": eid, "itype": itype, "qty": 1, "at": at}, participants=[(eid, "actor")],
                changes=[(eid, f"inventory.{itype}", "set", inv.get(itype), inv.get(itype, 0) + 1)], summary=summary, visibility="local",
                loc=state["entities"][eid].get("loc"))


def care_paid(state: dict, frm: str, to: str, qty: int, summary: str) -> dict | None:
    """Coin from `frm`'s purse to the one who cared for them, covered by what `frm` holds (None when it is not)."""
    _known(state, frm, to)
    have = (state["entities"][frm].get("inventory") or {}).get("copper", 0)
    if not _is_int(qty) or qty < 1 or not _is_int(have) or have < qty:
        return None
    theirs = (state["entities"][to].get("inventory") or {}).get("copper")
    return M.ev("transfer", {"itype": "copper", "qty": qty, "from": frm, "to": to, "for": "care", "method": "care"},
                participants=[(frm, "target"), (to, "actor")],
                changes=[(frm, "inventory.copper", "set", have, have - qty), (to, "inventory.copper", "set", theirs, (theirs or 0) + qty)],
                summary=summary, visibility="local", loc=state["entities"][frm].get("loc"))


def set_down(pc: str, item: str, here: str, down: bool, label: str) -> dict:
    """A thing of the PC's own set down where they stand, or taken up again (alter put / take; owner 2026-12-02)."""
    changes = [(item, "loc", "set", None, here), (pc, f"inventory.{item}", "set", 1, None)] if down else \
        [(item, "loc", "set", here, None), (pc, f"inventory.{item}", "set", None, 1)]
    return M.ev("alter", {"item": item, "by": pc, "op": "put" if down else "take"}, minutes=1, changes=changes,
                participants=[(pc, "actor")], summary=f"PC {'sets down' if down else 'picks up'} {label}"[:160], loc=here)


def set_down_goods(state: dict, pc: str, itype: str, qty: int, here: str, down: bool, label: str) -> dict:
    """Counted goods between the PC's pack and the place's own inventory (custody: put_down / pick_up, never an acquisition)."""
    ents = state["entities"]
    src, dst = (pc, here) if down else (here, pc)
    have, theirs = (ents[src].get("inventory") or {}).get(itype) or 0, (ents[dst].get("inventory") or {}).get(itype)
    return M.ev("transfer", {"itype": itype, "qty": qty, "from": src, "to": dst, "method": "put_down" if down else "pick_up"}, minutes=1,
                changes=[(src, f"inventory.{itype}", "inc", have, have - qty), (dst, f"inventory.{itype}", "inc", theirs, (theirs or 0) + qty)],
                participants=[(pc, "actor")], summary=f"PC {'sets down' if down else 'picks up'} {qty} {label}"[:160], loc=here)
