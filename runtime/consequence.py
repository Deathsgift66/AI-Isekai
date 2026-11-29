"""Consequences: deeds outlive the scene (docs/systems/22_consequences.md).

Phases 3-20 give every act an immediate effect (a bruise, a shifted bond, a feeling) and let public incidents
travel as talk. This module closes the loop so that what the player did keeps mattering afterwards:

* Reputation. Each NPC's view of the PC is computed, never stored, from the talk about the PC they hold: what
  they saw (full weight), what they suspect (most weight), and what is said in their town (half weight), fading
  with age. It enters every decision the NPC makes (phase 14), so a known brawler is refused service and a
  person who repays debts finds lenders.
* Obligations fall due. A promise the PC made with a deadline breaks on its own when the deadline passes; the
  existing bond and feeling rules react, and the creditor's account of it becomes talk.
* Covert acts can surface. A theft that went unnoticed is noticed later; whether the PC is suspected depends on
  whether the victim knew them and how many others were about. A suspicion is a belief, not a fact.

Everything here proposes ordinary events (break_promise, claim, learn, relate) with causes pointing at the deed,
so causality (phase 11) can always answer "why does she refuse to sell to me".
"""
from __future__ import annotations

import json
from pathlib import Path

from .world import _rand, _settlement, recognises

CQ = json.loads((Path(__file__).resolve().parents[1] / "rules" / "consequences.json").read_text())


def _decay(age_min: int) -> float:
    return 0.5 ** (max(0, age_min) / (CQ["half_life_days"] * 1440))


def views(state: dict, region: dict, npc_id: str, pc: str, now: int, recognised_only: bool = True) -> list[tuple[str, float]]:
    """(deed, weight) for each piece of talk about the PC this NPC has: held beliefs or talk in their town. Talk counts
    against the PC only for someone who can tie it to them (causal S1, D1): they saw the deed, or they have met the PC or
    hold their name (`world.recognises`). To anyone else it is a story about a stranger (`recognised_only=False` reads
    every story they have heard, tied or not: what is being said in a scene, not what they think of the PC)."""
    from .lifecourse import lineage
    line = lineage(state, pc)                           # an heir carries the family name at half weight (phase 41)
    claims = state.get("claims", {})
    knows_who = {who: not recognised_only or recognises(state, npc_id, who) for who in line}
    out, seen = [], set()
    from .knows import held
    for b in held(state, npc_id):                       # this person's rows, in log order (not every belief in the world)
        c = claims.get(b["claim_id"])
        if b["holder_id"] != npc_id or b["valid_to"] is not None or not c or c.get("about") not in line or not c.get("deed") \
                or c.get("kind") == "testimony":             # a second witness corroborates evidence, not a second deed
            continue
        if b["source_kind"] != "witnessed" and not knows_who[c["about"]]:
            continue                                     # heard of a stranger's deed: nothing ties it to the PC
        w = CQ["suspicion_weight"] if b["source_kind"] == "inferred" else CQ["witness_weight"]
        out.append((c["deed"], w * line[c["about"]] * _decay(now - b["valid_from"])))
        seen.add(b["claim_id"])
    from .knows import place_layer                      # the one place-layer rule knows() uses (MEM7-11)
    for cid, row in place_layer(state, npc_id).items():
        c = claims.get(cid)
        if cid not in seen and c and c.get("about") in line and c.get("deed") and knows_who[c["about"]]:
            from .world import RU                       # talk from further away, or retold, counts for less (phase 35)
            cred = c.get("credibility", 1.0) * RU["credibility_per_hop"] ** row.get("hops", 0)
            out.append((c["deed"], CQ["hearsay_weight"] * cred * line[c["about"]] * _decay(now - row["arrived"])))
    return out


def reputation(state: dict, region: dict, npc_id: str, pc: str, now: int) -> tuple[float, list[str]]:
    """Score (negative is bad) and the deeds behind it, worst first."""
    vs = views(state, region, npc_id, pc, now)
    score = sum(CQ["deeds"].get(d, 0) * w for d, w in vs)
    ranked = sorted({d for d, _ in vs}, key=lambda d: CQ["deeds"].get(d, 0))
    return round(score, 3), ranked


def decision_part(state: dict, region: dict, npc_id: str, pc: str, now: int) -> float:
    """The reputation term added to an NPC's decision score (phase 14 `decide`)."""
    score, _ = reputation(state, region, npc_id, pc, now)
    lo, hi = CQ["reputation_clamp"]
    return round(max(lo, min(hi, CQ["reputation_weight"] * score)), 3)


def label(claim: dict, source_kind: str | None = None, confidence: float | None = None, knows_truth: bool = False) -> str:
    """The epistemic standing of a piece of talk, derived when it is read, never stored (causal S2): `mistaken` when the
    reader knows it is false (`knows_truth`: the PC reading talk about their own deeds), `factual` when seen with near
    certainty, `speculative` when inferred or held with little confidence, else `alleged` (heard, told, town talk)."""
    lc = CQ["label_confidence"]
    kind = (source_kind or "rumor").partition(":")[0]
    if knows_truth and claim.get("truth") == "false":
        return "mistaken"
    if kind == "witnessed" and (confidence is None or confidence >= lc["factual_at"]):
        return "factual"
    if kind == "inferred" or (confidence is not None and confidence < lc["speculative_below"]):
        return "speculative"
    return "alleged"


def label_word(lbl: str) -> str:
    return CQ["labels"][lbl]


def talk_here(state: dict, region: dict, pc: str, loc: str, k: int = 3) -> list[str]:
    """What is said about the PC in this town, newest first (the PC can overhear it; no hidden beliefs), each marked with
    its epistemic label as the PC reads it: talk is heard, so unconfirmed, or untrue when it is not what the PC did
    (causal S2)."""
    town = _settlement(region, loc)
    rows = [(row["arrived"], cid) for cid, row in state.get("place_claims", {}).get(town, {}).items()
            if state.get("claims", {}).get(cid, {}).get("about") == pc]
    return [f"{state['claims'][cid]['statement']} ({label_word(label(state['claims'][cid], 'rumor', None, knows_truth=True))})"
            for _, cid in sorted(rows, reverse=True)[:k]]


def overdue(state: dict, pc: str, t0: int, t1: int) -> list[dict]:
    """PC promises whose deadline passed in (t0, t1]: proposals {item, at}."""
    return [{"item": i, "at": i["due_t"]} for i in sorted(state["open_items"].values(), key=lambda i: (i.get("due_t") or 0, i["id"]))
            if i["kind"] == "promise" and i["status"] == "open" and i.get("holder") == pc and i.get("due_t") is not None
            and t0 < i["due_t"] <= t1]


def unnoticed_thefts(state: dict, pc: str, t1: int) -> list[dict]:
    """Covert takings from living NPCs whose notice time has come (the projector keeps them open until surfaced)."""
    out = []
    for seq, c in sorted(state.get("covert", {}).items(), key=lambda kv: int(kv[0])):
        victim = state["entities"].get(c["from"])
        if c["to"] != pc or not victim or victim.get("type") != "npc" or victim.get("status") == "dead":
            continue
        at = c["t"] + CQ["theft_notice_minutes"]
        if at <= t1:
            out.append(c | {"seq": int(seq), "victim": c["from"], "at": at})
    return out


def suspects(state: dict, seed, theft: dict, met: bool, others_present: int) -> bool:
    """Whether the victim of a covert theft suspects the PC by name when they notice the loss. Only someone who knows who the
    PC is can (causal S1, D5): a victim who never met them has no one to put the loss on. `others_present` is how many
    others were about when it was taken."""
    if not met:
        return False
    s = CQ["suspicion"]
    chance = s["base"] + (s["met"] if met else 0) + s["per_other_present"] * others_present
    chance = max(s["floor"], min(s["ceiling"], chance))
    return _rand(seed, "suspect", theft["seq"]) < chance


def statement(deed: str, actor: str, target: str, place: str, qty: int = 0, itype: str = "copper") -> str:
    return CQ["statements"][deed].format(actor=actor, target=target, place=place, qty=qty, item=itype.replace("_", " "))
