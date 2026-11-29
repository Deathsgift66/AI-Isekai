"""Portrait: how a person behaves toward the PC, written by code (docs/systems/15_relationships.md, read side).

A relationship stage is a label; what the narrator needs is behaviour. `describe` turns the stage, the five axes,
the shared history and what the person has heard of the PC into a short descriptor: how they greet, what they offer
and what they will not do. It also reads richer stages than the projector keeps (estranged, betrayed, family,
partner, customer) from state that already exists, so nothing here is stored or replayed. Wording lives in
rules/narration.json ("portrait"), which is part of the presentation version.

`heard_of_pc` is the other half of how the town treats the PC: each present person's own, decaying view of the
talk about the PC (consequence.views), so a rumour stops showing once it has faded for everyone in the scene.
"""
from __future__ import annotations

from . import consequence as CQ
from . import relationships as REL
from .prose import NR

PR = NR["portrait"]
_BY_NAME = {s["name"]: s for s in PR["stages"]}


def _kin(state: dict, a: str, b: str) -> bool:
    ea, eb = state["entities"].get(a, {}), state["entities"].get(b, {})
    return (b in (ea.get("parents") or []) or b in (ea.get("children") or []) or a in (eb.get("parents") or [])
            or a in (eb.get("children") or []) or ea.get("kin_of") == b or eb.get("kin_of") == a)


def stage(state: dict, a: str, b: str, db=None) -> str:
    """The base stage, widened by what the state already says: a partner, kin, a broken promise, a bond gone sour,
    a regular customer. Only reads; the projector's own stage (REL.stage) is unchanged."""
    base = REL.stage(state, a, b)
    ea, eb = state["entities"].get(a, {}), state["entities"].get(b, {})
    if ea.get("partner") == b or eb.get("partner") == a:
        return "partner"
    if _kin(state, a, b):
        return "family"
    ax = REL.axes(state, a, b)
    if any(i.get("kind") == "promise" and i.get("status") == "broken" and i.get("holder") == b and i.get("counterparty") == a
           for i in state.get("open_items", {}).values()) and base not in ("enemy",):
        return "betrayed"
    if base in ("enemy", "rival"):
        return base
    if ax["affection"] >= 1 and (ax["trust"] <= -1 or ax["resentment"] >= 1):
        return "estranged"
    if base in ("friend", "close friend", "wary"):
        return base
    if ax["affection"] >= 2 and ax["trust"] <= 0:
        return "fond"                                      # warm, but the trust has not been earned (a run of gifts)
    if base in ("stranger", "acquaintance") and db is not None and ea.get("role") in PR["trade_roles"] and ax["affection"] <= 0:
        if REL.shared_history(db, a, b).get("transfer", 0) >= 2:
            return "customer"
    return base


def wronged(state: dict, a: str, b: str) -> list[dict]:
    """What `a` did to `b` and knows it (PIPE-02/03, read side): a's own broken promises to b, and what was b's to keep
    that a passed on to others. Something is b's to keep when b confided it to a (a's belief came `told_by:b`) and it
    is a private or secret matter, or when a passed it on while bound by a promise to b that is now broken. Talk of a
    public deed (a brawl everyone saw) is gossip, not betrayal (RV6-13). Newest first; nothing is stored."""
    out = []
    broken = []
    for i in state.get("open_items", {}).values():
        if i.get("kind") == "promise" and i.get("status") == "broken" and i.get("holder") == a and i.get("counterparty") == b:
            out.append({"kind": "broke_word", "what": i.get("wording", ""), "seq": i.get("event_seq") or 0, "to": None})
            broken.append(i.get("event_seq") or 0)
    claims, told = state.get("claims", {}), set()
    confided = {bl["claim_id"] for bl in state.get("beliefs", []) if bl["holder_id"] == a and bl.get("source_kind") == f"told_by:{b}"}
    for bl in state.get("beliefs", []):
        if bl.get("source_kind") != f"told_by:{a}" or bl["holder_id"] in (a, b) or bl["claim_id"] in told:
            continue
        c = claims.get(bl["claim_id"], {})
        if c.get("about") != b:
            continue
        mine = bl["claim_id"] in confided and c.get("sensitivity") in ("secret", "private")
        sworn = any(s <= (bl.get("source_event") or 0) for s in broken)      # passed on while under their word to b
        if mine or sworn:
            told.add(bl["claim_id"])
            out.append({"kind": "told", "what": c.get("statement", ""), "seq": bl.get("source_event") or 0, "to": bl["holder_id"],
                        "claim": bl["claim_id"]})
    return sorted(out, key=lambda x: -x["seq"])


def heard(state: dict, region: dict, npc: str, pc: str, now: int, recognised_only: bool = True) -> list[str]:
    """Deeds of the PC this person has heard of and still weighs, worst first (decayed like their reputation). By default
    only talk they can tie to the PC (causal S1, D1); `recognised_only=False` also counts stories of a stranger."""
    vs = CQ.views(state, region, npc, pc, now, recognised_only)
    live = {d for d, w in vs if abs(CQ.CQ["deeds"].get(d, 0)) * w >= PR["heard_min"]}
    return sorted(live, key=lambda d: CQ.CQ["deeds"].get(d, 0))


def _gap_days(db, a: str, b: str, now: int) -> int:
    from . import calendar as cal
    row = db.execute("SELECT max(e.t_start) FROM event e JOIN event_entity x ON x.seq=e.seq AND x.entity_id=? "
                     "JOIN event_entity y ON y.seq=e.seq AND y.entity_id=? WHERE e.kind='utterance'", (a, b)).fetchone()
    return cal.day(now) - cal.day(row[0]) if row and row[0] is not None else 0


def describe(state: dict, a: str, b: str, db=None, region: dict | None = None) -> dict:
    """{stage, greet, offer, refuse, text} for a's behaviour toward b."""
    name = stage(state, a, b, db)
    rule = _BY_NAME[name]
    role = state["entities"].get(a, {}).get("role")
    parts = [rule["greet"], rule["offer"], rule["refuse"]]
    if db is not None and name not in ("stranger",):
        gap = _gap_days(db, a, b, state["clock"])
        if gap >= PR["gap_days"]:
            parts.insert(1, f"has not seen you in {gap} days and notices it")
    if region is not None:
        words = [PR["deed_words"].get(d, d.replace("_", " ")) for d in heard(state, region, a, b, state["clock"])][:2]
        if words:
            parts.append(f"has heard you {' and '.join(words)}")
    wrongs = wronged(state, a, b)
    if wrongs:                                              # the NPC's own side of a betrayal (PIPE-03)
        from .codex import mask_names
        what = mask_names(wrongs[0]["what"].rstrip(".")[:80], state, state.get("names_known", {}).get(b, ()), b)
        parts.append(PR["wronged"][wrongs[0]["kind"]].format(what=what))
    text = "; ".join(parts) + (f" (the {role})" if role else "")
    return {"stage": name, "greet": rule["greet"], "offer": rule["offer"], "refuse": rule["refuse"], "text": text}


def heard_claims(state: dict, region: dict, pc: str, loc: str, present: list[str], now: int, k: int = 2) -> list[tuple[str, str]]:
    """(claim id, statement) of what is said about the PC in this town that someone in the scene still weighs, newest first.
    Nobody in the scene, or a rumour faded for all of them, means none (the old global line never aged)."""
    alive: set[str] = set()
    for npc in present:
        if state["entities"].get(npc, {}).get("type") == "npc":
            alive.update(heard(state, region, npc, pc, now, recognised_only=False))   # said in the room, tied to the PC or not
    if not alive:
        return []
    claims = state.get("claims", {})
    town = CQ._settlement(region, loc)
    rows = sorted(((row["arrived"], claims[cid]["statement"], cid) for cid, row in state.get("place_claims", {}).get(town, {}).items()
                   if claims.get(cid, {}).get("about") == pc and claims[cid].get("deed") in alive), reverse=True)
    return [(cid, s) for _, s, cid in rows[:k]]


def heard_lines(state: dict, region: dict, pc: str, loc: str, present: list[str], now: int, k: int = 2) -> list[str]:
    """`heard_claims` as lines, each marked unconfirmed (the raw statement: names are masked where it is rendered for the PC)."""
    return [f"{s} (unconfirmed)" for _, s in heard_claims(state, region, pc, loc, present, now, k)]
