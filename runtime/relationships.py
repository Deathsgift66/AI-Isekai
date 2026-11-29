"""Relationships: directional bonds that change only through what happens (docs/systems/15_relationships.md).

The projector already keeps five clamped axes per directed pair with a recovery cap and top reasons. This
module decides which ordinary events move them (a gift, a promise kept or broken, a threat, an apology,
thanks), with a daily cap on positive gains so goodwill cannot be bought by repetition. It also reads
relationships for everyone else: the stage ("friend", "rival", "wary"), loyalty, and a shared-history summary
drawn from the index. Emotions never write relationships; events do.
"""
from __future__ import annotations

import json
from pathlib import Path

RL = json.loads((Path(__file__).resolve().parents[1] / "rules" / "relationships.json").read_text())
AXES = ("affection", "trust", "respect", "fear", "resentment")
_OC = json.loads((Path(__file__).resolve().parents[1] / "rules" / "outcomes.json").read_text())["runtime"]
CUSTOM_BONDS = [tuple(x) for x in _OC["custom_bonds"]]           # AG3: what a paid purchase does to how the seller sees the buyer
CUSTOM_GOODS = frozenset(json.loads((Path(__file__).resolve().parents[1] / "rules" / "economy.json").read_text())["prices_copper"])
HARM = ("fear", "resentment")                    # axes where a drop is the goodwill (an apology softens resentment)


def bond_triggers(state: dict, events: list[dict], pc: str) -> list[tuple[str, str, str, int, int]]:
    """(a, b, axis, delta, cause seq) relate proposals for this turn's events: a's view of b changes."""
    out = []
    paid_back = {e["payload"]["from"] for e in events if e["kind"] == "transfer" and e["payload"].get("to") == pc}
    repaid = {state["open_items"].get(e["payload"].get("item_id"), {}).get("counterparty") for e in events if e["kind"] == "fulfil"}
    for e in events:
        k, p = e["kind"], e.get("payload", {})
        rules = []
        if k == "transfer" and p.get("from") == pc and p.get("to") not in paid_back and p.get("to") != pc \
                and p.get("to") not in repaid \
                and e.get("visibility") != "private" and not p.get("for"):     # a payment for goods or a service is not a gift
            rules = [(p["to"], pc, "gift")]
        elif k == "transfer" and p.get("from") == pc and p.get("for") == "loan" and p.get("to") not in paid_back and p.get("to") != pc \
                and e.get("visibility") != "private":
            rules = [(p["to"], pc, "help")]                       # D9: a loan the PC makes costs them something real: it builds trust
        elif k == "transfer" and p.get("from") == pc and p.get("for") in CUSTOM_GOODS and p.get("to") != pc and e.get("visibility") != "private":
            rules = [(p["to"], pc, "custom")]                     # AG3: paying a seller for their goods makes a customer they know
        elif k == "heal" and p.get("entity") != pc and any(x["id"] == pc and x["role"] == "actor" for x in e.get("participants", [])):
            rules = [(p["entity"], pc, "rescue")]                 # D9: the PC treated or saved them (healing that is only time has no PC actor)
        elif k == "fulfil":
            item = state["open_items"].get(p.get("item_id"), {})
            if item.get("holder") == pc and item.get("counterparty"):
                rules = [(item["counterparty"], pc, "promise_kept")]
        elif k == "break_promise":
            item = state["open_items"].get(p.get("item_id"), {})
            if item.get("holder") == pc and item.get("counterparty"):
                rules = [(item["counterparty"], pc, "promise_broken")]
        elif k == "utterance" and p.get("speaker") == pc and p.get("act") in ("threat", "apology", "thanks", "insult", "flattery"):
            if p["act"] != "apology" or _to_forgive(state, p["listener"], pc):
                rules = [(p["listener"], pc, p["act"])]
            elif state["entities"].get(p["listener"], {}).get("type") == "npc" and axes(state, p["listener"], pc)["respect"] < 0:
                out.append((p["listener"], pc, "respect", 1, e["seq"]))     # nothing to forgive, but respect was lost: it is repaired
        elif k == "utterance" and p.get("listener") == pc and p.get("act") in ("doubt", "confront"):
            rules = [(p["speaker"], pc, "caught_lying" if p["act"] == "doubt" else "probing")]
        for a, b, rule in rules:
            if state["entities"].get(a, {}).get("type") != "npc":
                continue
            if rule == "promise_broken" and state["entities"][a].get("status", "alive") != "alive":
                continue                                          # D9/D1: a promise that lapsed with its other party's death was not broken
            for axis, delta in (broken_promise_bonds(state, a, b, p.get("item_id")) if rule == "promise_broken"
                                else CUSTOM_BONDS if rule == "custom" else RL["bonds"][rule]):
                if rule == "insult" and axis == "resentment" and not takes_offence(state, a, b):
                    continue                                      # a cushioned bond shrugs it off: respect still falls, no grudge
                out.append((a, b, axis, delta, e["seq"]))
            if rule == "apology" and axes(state, a, b)["respect"] < 0:
                out.append((a, b, "respect", 1, e["seq"]))        # an apology repairs the respect the quarrel cost
    return out


def broken_promise_bonds(state: dict, a: str, b: str, item_id: str | None) -> list:
    """What a broken promise costs a's view of b (D9): the base (rules bonds.promise_broken), softened to
    `broken_promise.cushion_trust` for a first lapse by someone with a record of keeping their word (`cushion_kept` kept),
    and `repeat_trust` for one who has already broken a promise to a. The resentment step stays: a broken word is felt."""
    B = RL["broken_promise"]
    items = [i for i in state.get("open_items", {}).values()
             if i.get("kind") == "promise" and i.get("holder") == b and i.get("counterparty") == a and i.get("id") != item_id]
    kept = sum(1 for i in items if i.get("status") == "fulfilled")
    broken = sum(1 for i in items if i.get("status") == "broken")
    trust = B["repeat_trust"] if broken else B["cushion_trust"] if kept >= B["cushion_kept"] else None
    return [[axis, trust if axis == "trust" and trust is not None else delta] for axis, delta in RL["bonds"]["promise_broken"]]


def takes_offence(state: dict, a: str, b: str) -> bool:
    """Does one insult from b leave a grudge in a (a resentment step), or only cost some respect? Proportional to who a is
    and what the bond has banked (R7 BEH7-03): offence grows with a's temper and pride, and is cushioned by the affection
    and trust between them (less any respect already lost). A stranger with a temper takes offence; a proven friend does
    not at the first insult, only as insults wear the cushion down. Pure, from the NPC's stored traits and the axes."""
    O = RL["offence"]
    tr = state["entities"].get(a, {}).get("traits") or {}
    ax = axes(state, a, b)
    offence = O["base"] + O["temper"] * tr.get("temper", 0) + O["pride"] * tr.get("pride", 0)
    cushion = O["affection"] * max(0, ax["affection"]) + O["trust"] * max(0, ax["trust"]) + O["respect"] * ax["respect"]
    return offence > cushion


def time_bonds(state: dict, pc: str) -> list[tuple[str, str, str, int, int]]:
    """Slow, earned changes from time alone, as the same relate proposals bond_triggers gives (a's view of b):
    affection held at the top for hold_days earns trust +1 (up to trust_up_to); resentment or fear untouched for
    quiet_ease_days eases one step toward 0. Only the window since the cutoff is read, so the cost follows recent
    activity, not campaign length. The reasons and memories of the offence are not touched."""
    at, hold, up_to = RL["affection_trust"]["affection_at"], RL["affection_trust"]["hold_days"] * 1440, RL["affection_trust"]["trust_up_to"]
    ease = RL["quiet_ease_days"] * 1440
    now, suffix = state["clock"], f"|{pc}"
    want = []                                                 # (a, axis, kind)
    for key, r in state["relationships"].items():
        if not key.endswith(suffix):
            continue
        a = key[:-len(suffix)]
        if state["entities"].get(a, {}).get("type") != "npc" or state["entities"][a].get("status", "alive") != "alive":
            continue
        if r["affection"] >= at and r["trust"] < up_to:
            want.append((a, "trust", "hold"))
        for ax in HARM:
            if r[ax] > 0:
                want.append((a, ax, "ease"))
    out_secret = _secret_kept_bonds(state, pc)
    if not want:
        return out_secret
    window = {}                                               # (a, axis) -> [(t, applied delta)] newest first, within the longer period
    cutoff = now - max(hold, ease)
    for r in reversed(state.get("relate_log", [])):
        ev = state["events"][r["seq"]] if r["seq"] < len(state["events"]) else None
        if ev is None or ev["t_start"] <= cutoff:
            break
        if r["b"] == pc:
            window.setdefault((r["a"], r["axis"]), []).append((ev["t_start"], r["delta"]))
    out = []
    for a, axis, kind in want:
        rel = state["relationships"][f"{a}|{pc}"]
        seqs = [x[1] for x in rel["reasons"].get(axis if kind == "ease" else "affection", [])]
        cause = max(seqs) if seqs else rel["last_seq"]
        if cause is None:
            continue
        if kind == "ease":
            if not window.get((a, axis)):                      # no offence and no earlier easing in the quiet period
                out.append((a, pc, axis, -1, cause))
            continue
        v = low = rel["affection"]
        for t, d in window.get((a, "affection"), []):
            if t > now - hold:
                v -= d
                low = min(low, v)
        if low >= at and not any(t > now - hold and d > 0 for t, d in window.get((a, "trust"), [])):
            out.append((a, pc, "trust", 1, cause))
    return out + out_secret


def _secret_kept_bonds(state: dict, pc: str) -> list[tuple[str, str, str, int, int]]:
    """Trust +1 (bonds.secret_kept) for each secret an NPC confided to the PC that the PC has kept `hold_days` and not passed
    on (D9), granted once, in the `window_days` after the hold; once only because the telling's own seq is then a reason
    on the trust axis. The scan stops at the first belief older than the window, so it costs recent beliefs only."""
    from . import willing as WIL
    S = RL["secret_kept"]
    out, now = [], state["clock"]
    holders = set()
    for b in reversed(state.get("beliefs", [])):
        if now - b["valid_from"] > (S["hold_days"] + S["window_days"]) * 1440:
            break
        if b["holder_id"] == pc and b["source_kind"].startswith("told_by:"):
            holders.add(b["source_kind"][len("told_by:"):])
    for npc in sorted(holders):
        if state["entities"].get(npc, {}).get("type") != "npc" or state["entities"][npc].get("status", "alive") != "alive":
            continue
        kept, spread = WIL.secrets_kept(state, npc, pc, S["hold_days"], S["window_days"])
        rel = state["relationships"].get(f"{npc}|{pc}")
        if spread or not rel:
            continue
        cited = {x[2] for x in rel["reasons"].get("trust", [])}              # reasons are [size, relate seq, cause code]
        evs = state.get("events", [])
        for b in kept:
            seq = b.get("source_event")
            row = evs[seq] if seq is not None and seq < len(evs) and evs[seq]["seq"] == seq else None
            if row is not None and row["code"] not in cited:
                out.append((npc, pc, "trust", 1, seq))
    return out


def _to_forgive(state: dict, npc: str, pc: str) -> bool:
    """An apology means something only when there is a grudge or a live anger toward the PC."""
    from . import affect as AFF
    if axes(state, npc, pc)["resentment"] > 0:
        return True
    return any(e in ("anger", "resentment") and t in (pc, None) for e, _i, t in AFF.felt(state, npc, state["clock"], pc))


def capped(state: dict, a: str, b: str, axis: str, delta: int, t: int) -> bool:
    """True when a gain of this axis between a and b already happened today: a rise, or on a harm axis
    (resentment, fear) a fall toward neutral, shares the same daily budget."""
    relief = axis in HARM and delta < 0
    if delta == 0 or (delta < 0 and not relief):
        return False
    day = t // 1440
    n = 0
    for r in state.get("relate_log", []):
        if r["a"] == a and r["b"] == b and r["axis"] == axis and ((r["delta"] < 0) if relief else (r["delta"] > 0)):
            ev = state["events"][r["seq"]] if r["seq"] < len(state["events"]) else None
            if ev and ev["t_start"] // 1440 == day:
                n += 1
    return n >= RL["daily_cap_positive"]


def axes(state: dict, a: str, b: str) -> dict:
    r = state["relationships"].get(f"{a}|{b}")
    return {k: r[k] for k in AXES} | {"count": r["count"]} if r else dict.fromkeys(AXES, 0) | {"count": 0}


def stage(state: dict, a: str, b: str) -> str:
    ax = axes(state, a, b)
    for s in RL["stages"]:
        w = s["when"]
        if all(ax[k] >= v for k, v in w.get("min", {}).items()) and all(ax[k] <= v for k, v in w.get("max", {}).items()) \
                and ax["count"] >= w.get("min_count", 0):
            return s["name"]
    return "stranger"


PRAG = json.loads((Path(__file__).resolve().parents[1] / "rules" / "interpret.json").read_text())["pragmatics"]


def conventions(state: dict, a: str, b: str, history: list[dict] | None = None) -> dict:
    """The conversational conventions between a (the listener) and b (the speaker), MA-016: a banter licence, formality and
    the shared references (running jokes). Read from canon only: the relationship axes and the talk log the projector keeps
    of the pair (`project._h_utterance`), where the PC's jokes and the listener's replies to them are recorded as ordinary
    utterance events. `history` (the pair's recent utterances with their text) only adds the words of the running jokes.
    Pure. rules/interpret.json pragmatics holds the tunables and the rule."""
    P = PRAG
    ax = axes(state, a, b)
    stages = {stage(state, a, b), stage(state, b, a)}
    log = state.get("talk", {}).get("|".join(sorted((a, b))), [])
    joking, replies, rebuked, after_joke = 0, 0, False, False
    for row in log:
        if row["speaker"] == b:
            after_joke = row.get("act") in P["joking_acts"]
            joking += after_joke
        elif row["speaker"] == a and after_joke:
            replies += row.get("act") in P["banter_replies"]
            rebuked = row.get("act") in P["rebuke_replies"]
            after_joke = False
    grudge = ax["resentment"] >= 1 or ax["fear"] >= 1
    warm = bool(stages & set(P["licence_stages"]))
    reciprocal = joking >= 1 and replies >= P["reciprocal_min"] and ax["affection"] >= 0
    licence = not grudge and not rebuked and (warm or reciprocal)
    why = ("a grudge" if grudge else "the last joke was rebuked" if rebuked else "a warm bond" if warm else
           "joking answered in kind" if reciprocal else "no shared history of joking")
    hostile = bool({stage(state, a, b)} & set(P["hostile_stages"])) or (grudge and not warm)
    npc = state.get("entities", {}).get(a, {})
    from . import social as SOC
    formal = not licence and stage(state, a, b) in ("stranger", "acquaintance") and SOC.rank(npc) >= P["formal_rank"] if npc else False
    shared: set[str] = set()
    if licence and history:
        import re
        from .prose import STOP
        names = {x for e in (state["entities"].get(a, {}), state["entities"].get(b, {}))
                 for x in re.findall(r"[a-z']+", f"{e.get('name', '')} {e.get('short', '')}".lower())}   # a name is no shared joke
        prev = None
        for h in history:
            if h.get("speaker") == a and prev is not None and h.get("act") in P["banter_replies"]:
                shared |= {w for w in re.findall(r"[a-z']+", (prev.get("text") or "").lower())
                           if len(w) >= P["shared_min_len"] and w not in STOP and w not in names}
            prev = h if h.get("speaker") == b and h.get("act") in P["joking_acts"] else None
    return {"licence": licence, "why": why, "hostile": hostile, "formality": "familiar" if licence else "formal" if formal else "neutral",
            "shared": shared, "joking": joking, "replies": replies}


def loyalty(state: dict, a: str, b: str) -> int:
    ax = axes(state, a, b)
    return round((ax["affection"] + ax["trust"]) / 2)


def shared_history(db, a: str, b: str) -> dict:
    """Counts of events involving both a and b, by kind, from the index."""
    rows = db.execute("SELECT e.kind, count(*) FROM event e WHERE e.seq IN (SELECT seq FROM event_entity WHERE entity_id=?) "
                      "AND e.seq IN (SELECT seq FROM event_entity WHERE entity_id=?) GROUP BY e.kind", (a, b)).fetchall()
    return {k: n for k, n in rows if k not in ("roll", "time_pass")}


def history_line(h: dict) -> str:
    parts = []
    if h.get("utterance"):
        parts.append(f"{h['utterance']} exchange{'s' if h['utterance'] != 1 else ''}")
    if h.get("transfer"):
        parts.append("coin or goods changing hands once" if h["transfer"] == 1 else f"coin or goods changing hands {h['transfer']} times")
    if h.get("damage"):
        parts.append("someone hurt once" if h["damage"] == 1 else f"someone hurt {h['damage']} times")
    if h.get("promise"):
        parts.append(f"{h['promise']} promise{'s' if h['promise'] != 1 else ''}")
    return "; ".join(parts)
