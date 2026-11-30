"""Causally grounded opportunities (docs/systems/03_creativity.md, part B).

The world does not invent drama to fill silence. Opportunities come only from pressures that already exist in
canon: promises and debts falling due, threads the player's own anchors started, people keeping something
back, a tradesperson short of coin, talk of distant places in gossiping rooms. Each candidate names its source,
must be perceivable from where the player stands, and is offered as an *optional* beat the narrator may show:
it never changes the world and never asks the player to act. Offers are remembered in scene metadata, so the
same hook is not pushed again inside its cooldown and ignored hooks lower the rate of new ones.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import emergence as EMG
from . import mechanics as M

OP = json.loads((Path(__file__).resolve().parents[1] / "rules" / "opportunity.json").read_text())


@dataclass
class Candidate:
    key: str                 # stable identity for cooldowns: motif + source ids
    motif: str               # reminder | thread_echo | guarded | asks_help | in_need | short_handed | far_talk
    sources: list[str]       # canon ids it rests on
    fact: str                # what the narrator may show (observable only)
    plain: str
    urgency: float = 0.0
    relevance: float = 0.0
    via: str | None = None   # NPC whose presence makes it perceivable


def candidates(w: M.World) -> list[Candidate]:
    out: list[Candidate] = []
    present = {p["id"]: p for p in w.present()}
    here = w.here()
    tags = set(here.get("tags", []))
    now = w.now
    for item in w.state["open_items"].values():
        if item["status"] != "open" or w.pc not in (item.get("holder"), item.get("counterparty")):
            continue
        other = item["counterparty"] if item["holder"] == w.pc else item["holder"]
        if other in present and item.get("due_t") is not None:
            left = item["due_t"] - now
            name = M.display_name(present[other], w.met(other))
            out.append(Candidate(f"reminder:{item['id']}", "reminder", [item["id"], other],
                                 f"{name} looks at the PC in a way that recalls the promise still open between them",
                                 f"{M.cap(name)} gives you a long look.", urgency=1.0 if left < 1440 else 0.5, relevance=1.0, via=other))
    for e in w.state["entities"].values():
        if e.get("type") != "thread" or e.get("stage") in OP["terminal_stages"]:      # a thread that has ended stops echoing (ARC-01)
            continue
        heat = e.get("heat", 1) / 5
        for pid in e.get("participants", []):
            if pid in present and pid != w.pc:
                name = M.display_name(present[pid], w.met(pid))
                out.append(Candidate(f"thread:{e['id']}:{pid}", "thread_echo", [e["id"], pid],
                                     f"{name} seems preoccupied with something weighing on them",
                                     f"{M.cap(name)} seems preoccupied.", urgency=heat, relevance=0.8, via=pid))
        if e.get("scope") == "regional" and tags & set(OP["gossip_tags"]):
            far = e.get("name", "").removeprefix("Word from ").strip()
            from .world import _settlement
            if far and w.ent(_settlement(w.region, here["id"]) or here["id"]).get("name") == far:
                far = ""                                         # "news from Satetton" is not far talk in Satetton itself
            if far and any(s["name"] == far and s["kind"] == "waypoint" for s in w.region["settlements"]):
                far = ""                                         # a shrine or a ford has nobody to send word
            if far:
                out.append(Candidate(f"far_talk:{e['id']}:{here['id']}", "far_talk", [e["id"], here["id"]],
                                     f"someone nearby mentions news from {far} in passing",
                                     f"Someone nearby mentions {far}.", urgency=heat, relevance=0.6))
    secret_holders = {c["about"] for c in w.claims if c.get("sensitivity") == "secret" and c.get("kind") != "mystery_truth"}
    for pid, p in present.items():
        name = M.display_name(p, w.met(pid))
        if pid in secret_holders:
            out.append(Candidate(f"guarded:{pid}", "guarded", [pid], f"{name} is guarded, as if keeping something back",
                                 f"{M.cap(name)} keeps their own counsel.", urgency=0.2, relevance=0.5, via=pid))
        if p.get("habits", {}).get("relies_on_pc"):
            out.append(Candidate(f"asks_help:{pid}", "asks_help", [pid], f"{name} looks over as if hoping the PC might lend a hand again",
                                 f"{M.cap(name)} glances your way, hopeful.", urgency=0.5, relevance=0.9, via=pid))
        need = EMG.hook_fact(w.state, pid, name)          # a need from the simulation (phase 24), perceivable here
        if need and need[0] == "supply":                  # how a shortage shows depends on who the seller is (ENV-06)
            how = shortage_response(w.state, p, w.seed)
            line = OP["shortage"]["hooks"].get(how)
            need = (need[0], line.format(name=name, item=EMG.need_of(w.state, pid)["itype"].replace("_", " "))) if line else (None if how == "make_do" else need)
        if need and need[0]:
            out.append(Candidate(f"in_need:{pid}:{need[0]}", "in_need", [pid], need[1], f"{M.cap(name)} looks troubled.",
                                 urgency=0.5, relevance=0.8, via=pid))
        ag = p.get("agenda") or {}
        if ag.get("kind") in OP["agenda_hooks"]:                 # what the person is quietly working at, from the off-screen simulation (ARC-19)
            other_id = ag.get("target")
            if ag["kind"] in ("court", "feud") and other_id not in present:
                pass                                              # their quarrel or courtship shows only when the other is in the room
            else:
                other = M.display_name(present[other_id], w.met(other_id)) if other_id in present else ""
                out.append(Candidate(f"agenda:{pid}:{ag['kind']}", "agenda", [pid] + ([other_id] if other_id in present else []),
                                     OP["agenda_hooks"][ag["kind"]].format(name=name, other=other),
                                     OP["agenda_plain"][ag["kind"]].format(name=M.cap(name), other=other),
                                     urgency=0.4, relevance=0.7, via=pid))
        from . import lifecourse as LIFE
        if LIFE.signal(p):
            out.append(Candidate(f"ill:{pid}", "ill", [pid], OP["ill_hook"].format(name=name, signal=LIFE.signal(p)),
                                 f"{M.cap(name)} looks unwell.", urgency=0.5, relevance=0.7, via=pid))
        if p.get("role") in OP["trades_that_hire"] and w.ent(w.pc).get("inventory", {}).get("copper", 0) < OP["low_coin"] and _real_job(p):
            out.append(Candidate(f"short_handed:{pid}", "short_handed", [pid], f"{name} is busy and could plainly use another pair of hands",
                                 f"{M.cap(name)} has more work than hands.", urgency=0.3, relevance=0.7, via=pid))
    if tags & set(OP["gossip_tags"]):                            # talk of real recent events in this town (ARC-19)
        from .world import _settlement
        town = _settlement(w.region, here["id"])
        rows = sorted(w.state.get("place_claims", {}).get(town, {}).items(), key=lambda kv: -kv[1]["arrived"])
        picked = 0
        for cid, row in rows:
            c = w.state["claims"].get(cid, {})
            if c.get("kind") != "news" or c.get("truth") != "true" or c.get("about") == w.pc or c.get("sensitivity") not in ("public", "local") \
                    or now - row["arrived"] > OP["news"]["max_age_days"] * 1440:
                continue
            from .codex import mask_names                    # talk overheard names nobody the PC has not met (RV5-02)
            said = mask_names(c["statement"], w.state, w.state.get("names_known", {}).get(w.pc, ()), w.pc)
            out.append(Candidate(f"news:{cid}", "news", [cid], OP["news_hook"].format(statement=said), "Someone nearby is talking.",
                                 urgency=0.4, relevance=0.6))
            picked += 1
            if picked >= OP["news"]["limit"]:
                break
    return out


def shortage_response(state: dict, npc: dict, seed) -> str:
    """What this seller does about an empty shelf, from goals and traits the NPC already has: `ask` the PC for an errand
    (the plain case), `share` (borrows from a neighbour), `hoard` (grumbles, guards the price), or `make_do` (says nothing,
    gets on). Read side only: nothing here is stored and no price, stock or errand changes (ENV-06)."""
    from . import personality as PER
    from . import psychology as PSY
    sc = OP["shortage"]["score"]
    goals = {g["kind"] for g in PSY.goals(npc, state)}
    tr = PER.traits(npc, seed)
    g = lambda k: 1 if k in goals else 0  # noqa: E731
    scores = {
        "ask": sc["ask_base"] + tr["sociability"] + sc["assertive"] * tr["assertiveness"],
        "share": tr["warmth"] + sc["goal"] * g("kindness") + g("belonging"),
        "hoard": -tr["warmth"] + tr["caution"] + sc["goal"] * g("standing") + g("independence"),
        "make_do": tr["pride"] + sc["goal"] * g("independence") + g("duty"),
    }
    order = OP["shortage"]["order"]
    return max(order, key=lambda k: (scores[k], -order.index(k)))


def _real_job(p: dict) -> bool:
    """Whether the tradesperson has work to hand out: stock running out, or their own plan keeping them busy."""
    from .world import ECON
    rj = OP["real_job"]
    stock = [i for i in ECON["role_sells"].get(p.get("role") or "", []) if i in ECON["stock_goods"]]
    if stock and any(p.get("inventory", {}).get(i, 0) <= rj["stock_max"] for i in stock):
        return True
    return (p.get("agenda") or {}).get("kind") in rj["busy_agendas"]


def _offers(m: dict) -> list[dict]:
    """Every hook a scene's contract carried, shown or not, once each (older scenes recorded shown hooks only)."""
    seen, out = set(), []
    for h in list(m.get("offered", [])) + list(m.get("hooks", [])):
        if h["key"] not in seen:
            seen.add(h["key"])
            out.append(h)
    return out


def offered_history(recent_meta: list[dict]) -> tuple[dict[str, int], int, int]:
    """(last offer index per key, turns since any hook, ignored hooks in window) from recent scene metadata,
    oldest first. A hook that was offered to the narrator counts for its cooldown whether or not the text showed it
    (LIT-01); only a hook that was shown counts as the player's to ignore or take up."""
    last: dict[str, int] = {}
    since, ignored = len(recent_meta), 0
    for i, m in enumerate(recent_meta):
        for h in _offers(m):
            last[h["key"]] = i
        for h in m.get("hooks", []):
            since = len(recent_meta) - 1 - i
            if not h.get("engaged"):
                ignored += 1
    return last, since, ignored


def choose(w: M.World, recent_meta: list[dict], allowed: bool) -> Candidate | None:
    """Best grounded candidate, or None. Pacing decides whether a hook is allowed at all this turn."""
    if not allowed:
        return None
    last, _, ignored = offered_history(recent_meta)
    n = len(recent_meta)
    used_motifs = [h["motif"] for m in recent_meta[-OP["motif_window"]:] for h in _offers(m)]
    best, best_score = None, OP["min_score"]
    for c in candidates(w):
        if c.key in last and n - last[c.key] <= OP["cooldown_scenes"]:
            continue
        novelty = 1.0 - min(1.0, used_motifs.count(c.motif) / 2)
        score = (OP["weights"]["urgency"] * c.urgency + OP["weights"]["relevance"] * c.relevance
                 + OP["weights"]["novelty"] * novelty - OP["weights"]["burden"] * min(1.0, ignored / 4))
        if score > best_score or (score == best_score and best and c.key < best.key):
            best, best_score = c, score
    return best


def engaged(hook: dict, intent_targets: list[str]) -> bool:
    return hook.get("via") in intent_targets
