"""The town watch: justice by people who only know what was seen or reported (docs/systems/39_watch.md).

Crimes become cases. Victims and witnesses may report what they know to a watch member (a `tell`); the watch also
hears the town's talk; investigators visit those who hold clues of an open mystery. Evidence is the watch's own
beliefs, weighted by how they were learned. At the threshold a warrant goes out. A watch member who meets a
suspect with a warrant acts: a warning, a fine, a night in the cells, banishment for repeat violence. The PC can
pay, argue, bribe, refuse or flee, each resolved by rules, never forced. NPC culprits are arrested too, so the
world has justice whether or not the player is looking. False reports are possible and can be found out.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WT = json.loads((ROOT / "rules" / "watch.json").read_text())
PAY_RE, ARGUE_RE, BRIBE_RE, REFUSE_RE = (re.compile(WT[k], re.I) for k in ("pay_words", "argue_words", "bribe_words", "refuse_words"))


def is_watch(e: dict) -> bool:
    return e.get("type") == "npc" and (e.get("role") or "") in WT["watch_roles"] and e.get("status", "alive") == "alive"


def members(state: dict, region: dict, town: str | None) -> list[str]:
    from .world import _settlement
    return sorted(k for k, e in state["entities"].items() if is_watch(e) and _settlement(region, e.get("home_loc") or e.get("loc") or "") == town)


def watch_house(state: dict, region: dict, town: str) -> str | None:
    from . import region as R
    try:
        sites = R.settlement_of(region, town).get("sites", [])
    except KeyError:
        return None
    gate = next((s["id"] for s in sites if s.get("kind") == "gate"), None)
    m = members(state, region, town)
    return gate or (state["entities"][m[0]].get("home_loc") if m else None) or town


def _holds(state: dict, who: str, cid: str):
    return next((b for b in state.get("beliefs", []) if b["holder_id"] == who and b["claim_id"] == cid and b["valid_to"] is None), None)


def crime_claims(state: dict, suspect: str | None = None) -> list[str]:
    return sorted(k for k, c in state.get("claims", {}).items()
                  if c.get("deed") in WT["crime_deeds"] and (suspect is None or c.get("about") == suspect) and c.get("about"))


def settled_until(state: dict, suspect: str, town: str | None) -> int | None:
    """The latest time a case against `suspect` in `town` was closed: crimes up to then have been dealt with. A ruling
    on a broken law (D6: a curfew, banned goods) settles that breach only, never a theft or a wound."""
    ts = [e["closed_t"] for e in state["entities"].values() if e.get("type") == "thread" and e.get("kind") == "case"
          and e.get("suspect") == suspect and e.get("town") == town and e.get("closed_t") is not None and not e.get("law")]
    return max(ts) if ts else None


# ---------- D6: laws bind townsfolk (exemptions, defiance, the curfew's hold on where people are, penalties) ----------

NL = WT["npc_law"]


def _h(*k) -> float:
    """A seedless draw, as the timetable's own (place._h): the timetable and the off-screen advance must agree on who
    defies a law on a given night without either knowing the campaign seed."""
    import hashlib
    return int.from_bytes(hashlib.sha256(":".join(map(str, k)).encode()).digest()[:4], "big") / 2**32


def exempt(npc: dict, law: dict) -> bool:
    """D6 exemptions: offices (the watch's own people enforce the curfew), licences (a midwife called out at night, the
    innkeeper in their own house) and faction rules (members of the faction whose law it is may sell its goods)."""
    ex = NL["exempt"].get(law["id"], {})
    role = npc.get("role") or ""
    return role in ex.get("offices", ()) or role in ex.get("licences", ()) or \
        bool(ex.get("members") and law.get("by") and npc.get("faction") == law["by"])


def night_of(t: int) -> int:
    """The night a moment belongs to, named by the day it began: 01:00 belongs to the night before."""
    return t // 1440 - (1 if t % 1440 < 720 else 0)


def defy_chance(npc: dict, tr: dict, law_id: str, record: int, copper: int) -> float:
    """D6: how likely a person is to break a law today, from traits (the careless, the dishonest, the bold), needs (a
    trade that works at night; a courtship; poverty, for contraband) and their record with the watch (deterrence)."""
    p = NL["defy_base"].get(law_id, 0.0) + sum(w * tr.get(t, 0) for t, w in NL["defy_trait"].items())
    p += NL["defy_role"].get(law_id, {}).get(npc.get("role") or "", 0.0)
    if (npc.get("agenda") or {}).get("kind") == "court":
        p += NL["defy_courting"].get(law_id, 0.0)
    if copper < NL["defy_poor"]["copper_below"]:
        p += NL["defy_poor"].get(law_id, 0.0)
    p += NL["defy_per_record"] * record
    return max(0.0, min(NL["defy_max"], p))


def defies(npc: dict, tr: dict, law_id: str, when: int, record: int, copper: int) -> bool:
    """Whether this person breaks this law on day (or night) `when`: one fixed draw per person, law and day."""
    return _h("defy", law_id, npc["id"], when) < defy_chance(npc, tr, law_id, record, copper)


def _open_air(kind: str | None) -> bool:
    from .place import PLC
    return (kind or "") in set(PLC.get("open_air_kinds", ()))


def abroad(state: dict, npc: dict, loc: str | None, law: dict) -> bool:
    """Out in the streets under a curfew: the settlement's lanes or an open-air place, or someone else's door. Shelter is
    an exempt house (the inn, the temple, the gate), or one's own roof."""
    site = state["entities"].get(loc or "", {})
    kind = site.get("kind")
    if kind in ("city", "town", "village", "waypoint"):
        return True
    if kind in law.get("exempt_kinds", ()):
        return False
    if loc in ((npc.get("routine") or {}).get("night"), npc.get("home_loc")) and not _open_air(kind):
        return False
    return True


def shelter(state: dict, region: dict, npc: dict, law: dict) -> str | None:
    """Where a law-abiding person waits out the curfew: their own roof if it is one, else the settlement's inn (or
    another exempt house), else wherever they were (there is nowhere else)."""
    from . import region as R
    for x in ((npc.get("routine") or {}).get("night"), npc.get("home_loc")):
        if x and not abroad(state, npc, x, law):
            return x
    try:
        sites = R.settlement_of(region, npc.get("home_loc") or npc.get("loc") or "")["sites"]
    except KeyError:
        return None
    return next((s["id"] for k in law.get("exempt_kinds", ()) for s in sites if s.get("kind") == k), None)


def curfew_law(state: dict, region: dict, place: str | None, t: int, laws=None) -> dict | None:
    """The curfew in force at `place` at time `t`, if any (`laws` overrides the town's stored laws)."""
    from .calendar import date
    from .world import _settlement
    town = _settlement(region, place or "")
    if laws is None:
        from .factions import laws as _laws
        laws = _laws(state, town, t)
    else:
        laws = [x for x in laws if x["from_t"] <= t]
    part = date(t)["part"]
    return next((x for x in laws if x["id"] == "curfew" and part in x.get("parts", ())), None)


def curfew_place(npc: dict, t: int, region: dict, state: dict, where: str | None, laws=None, record: int | None = None,
                 copper: int | None = None, seed="0") -> str | None:
    """D6: where the curfew leaves a person whose timetable says `where` at time `t`. The exempt and anyone who
    defies it tonight stay out; everyone else goes under a roof."""
    law = curfew_law(state, region, where or npc.get("loc"), t, laws)
    if not law or exempt(npc, law) or not abroad(state, npc, where, law):
        return where
    from .personality import traits
    rec = record if record is not None else (record_of(state, npc["id"]) if npc.get("id") in state["entities"] else 0)
    cop = copper if copper is not None else (npc.get("inventory") or {}).get("copper", 0)
    if defies(npc, traits(npc, seed), "curfew", night_of(t), rec, cop):
        return where
    return shelter(state, region, npc, law) or where


def record_of(state: dict, who: str) -> int:
    """Closed cases against anyone, NPC or PC (the PC's own is `record`)."""
    return record(state, who)


def npc_penalty(rec: int, law_id: str, copper: int) -> tuple[str, int]:
    """(step, fine) for a townsperson caught breaking a law: a warning first, then a fine that grows with the record,
    the cells for a habitual breaker or one who cannot pay."""
    if rec < NL["warning_if_record_below"]:
        return "warned", 0
    fine = int(NL["fines"].get(law_id, 3) * (1 + WT["record_multiplier"] * rec))
    if rec >= NL["jail_at_record"] or copper < fine:
        return "jailed", 0
    return "fined", fine


def live_claims(state: dict, suspect: str, town: str | None) -> list[str]:
    """Crime claims about `suspect` not yet dealt with by a closed case, and not exposed as false."""
    until, gone = settled_until(state, suspect, town), exposed(state)
    return [c for c in crime_claims(state, suspect) if c not in gone
            and (until is None or (state["claims"][c].get("origin") or {}).get("t", 0) > until)]


def reports_made(state: dict) -> set[tuple[str, str]]:
    """{(holder, claim)} already reported to the watch (any member, any town): a member holds it as told by them, or they
    gave a second witness's statement of it. One pass, for a turn's justice step."""
    ents = state["entities"]
    out = {(b["source_kind"].partition(":")[2], b["claim_id"]) for b in state.get("beliefs", [])
           if b["source_kind"].startswith("told_by:") and is_watch(ents.get(b["holder_id"]) or {})}
    return out | {(c["by"], c["of"]) for c in state.get("claims", {}).values() if c.get("kind") == "testimony" and c.get("by") and c.get("of")}


def reported(state: dict, holder: str, cid: str) -> bool:
    """Whether `holder` has already reported claim `cid` to the watch. A report is made once."""
    return (holder, cid) in reports_made(state)


def report_route(state: dict, region: dict, holder: str, ms: list[str], since: int, now: int, where: str | None = None,
                 houses: dict | None = None) -> tuple[str, int] | None:
    """(watch member, time the report reaches them) for a person who means to report something they learned at `since`,
    if it has reached the watch by `now` (causal S1, D6; S2 fix: read from history only). Where they learned it (`where`,
    else where they are now) decides: at a watch member's post, at once; elsewhere in the watch's town, after
    `report_delay_minutes` (the walk to the watch house and a statement), to the member whose post is the watch house
    (else the first). Someone who learned it out of town cannot report here; nothing reaches the watch from afar."""
    from .world import _settlement
    ents = state["entities"]
    place = where or ents.get(holder, {}).get("loc")
    near = [m for m in ms if place and ents.get(m, {}).get("home_loc") == place]
    if near:
        return (near[0], since) if since <= now else None
    town = _settlement(region, place or "")
    if not ms or town != _settlement(region, ents[ms[0]].get("home_loc") or ents[ms[0]].get("loc") or ""):
        return None
    at = since + WT["report_delay_minutes"]
    if at > now:
        return None
    if houses is not None and town in houses:
        house = houses[town]
    else:
        house = watch_house(state, region, town) if town else None
        if houses is not None:
            houses[town] = house
    return next((m for m in ms if ents[m].get("home_loc") == house), ms[0]), at


def report_to(state: dict, region: dict, holder: str, ms: list[str], since: int, now: int, where: str | None = None,
              houses: dict | None = None) -> str | None:
    """The member `report_route` reaches, or None."""
    r = report_route(state, region, holder, ms, since, now, where, houses)
    return r[0] if r else None


def evidence_since(state: dict, region: dict, town: str, suspect: str, claims=None) -> int | None:
    """The earliest time the watch of `town` held an account that identifies `suspect` (among `claims`, else their live
    crime claims): when evidence against them began, read from the beliefs' times (causal S2 fix)."""
    ms = members(state, region, town)
    cs = set(claims if claims is not None else live_claims(state, suspect, town))
    ts = [b["valid_from"] for b in state.get("beliefs", []) if b["claim_id"] in cs and b["valid_to"] is None and b["holder_id"] in ms
          and identifies(state, b["holder_id"], b, suspect)]
    return min(ts) if ts else None


def identifies(state: dict, member: str, belief: dict, suspect: str) -> bool:
    """Whether a watch member's belief points at `suspect` as a person they can find (causal S1, D1): they saw it, or an
    eyewitness (or someone who knows the suspect) told them and so could describe or name them, or the member knows the
    suspect themselves. Talk about a stranger's deed is not evidence against someone nobody can tie it to."""
    from .world import recognises
    kind, _, teller = belief["source_kind"].partition(":")
    if kind == "witnessed" or recognises(state, member, suspect):
        return True
    c = state.get("claims", {}).get(belief["claim_id"]) or {}
    teller = teller or c.get("by") or ""                 # a second witness's statement names who gave it
    if kind == "told_by" and teller:
        b = _holds(state, teller, (c.get("of") if c.get("kind") == "testimony" else None) or belief["claim_id"])
        return bool(b and b["source_kind"] == "witnessed") or recognises(state, teller, suspect)
    return False


def identifies_from(state: dict, member: str, belief: dict, suspect: str, known_from) -> int | None:
    """The earliest time `belief` identifies `suspect` for `member` (as `identifies`, dated; causal S2 fix): from when it
    was held, but a route that needs someone to recognise the suspect counts only from when they first did
    (`known_from(who)`, None if they never have)."""
    from .world import recognises
    t = belief["valid_from"]
    kind, _, teller = belief["source_kind"].partition(":")
    if kind == "witnessed":
        return t
    out = []
    if recognises(state, member, suspect) and known_from(member) is not None:
        out.append(max(t, known_from(member)))
    c = state.get("claims", {}).get(belief["claim_id"]) or {}
    teller = teller or c.get("by") or ""
    if kind == "told_by" and teller:
        b = _holds(state, teller, (c.get("of") if c.get("kind") == "testimony" else None) or belief["claim_id"])
        if b and b["source_kind"] == "witnessed":
            out.append(t)
        elif recognises(state, teller, suspect) and known_from(teller) is not None:
            out.append(max(t, known_from(teller)))
    return min(out) if out else None


def identified_since(state: dict, region: dict, town: str, suspect: str, claims, known_from) -> int | None:
    """`evidence_since`, dated by `identifies_from`: the earliest time the watch of `town` held an account that identified
    `suspect` at that time."""
    ms = set(members(state, region, town))
    cs = set(claims)
    ts = [x for b in state.get("beliefs", []) if b["claim_id"] in cs and b["valid_to"] is None and b["holder_id"] in ms
          for x in (identifies_from(state, b["holder_id"], b, suspect, known_from),) if x is not None]
    return min(ts) if ts else None


def evidence(state: dict, region: dict, town: str, suspect: str) -> float:
    """What the watch of `town` holds against `suspect` for crimes not yet dealt with: its members' beliefs, plus town
    talk at a low weight; only what ties the deed to the suspect counts (causal S1, D1): a member's belief that `identifies`
    them, and town talk once the watch knows the suspect or already has an identifying account to match the talk to."""
    from .mystery import MY, clues, open_mysteries
    from .world import recognises
    ms = members(state, region, town)
    total, talk = 0.0, 0
    for cid in live_claims(state, suspect, town):
        best = 0.0
        for m in ms:
            b = _holds(state, m, cid)
            if b and identifies(state, m, b, suspect):
                best = max(best, WT["evidence_weights"].get(b["source_kind"].partition(":")[0], 0.5))
        if not best and cid in state.get("place_claims", {}).get(town, {}):
            talk += 1
        total += best
    if talk and (total or any(recognises(state, m, suspect) for m in ms)):
        total += talk * WT["evidence_weights"]["rumor"]   # talk is matched to someone the watch can already name or describe
    for tid in open_mysteries(state):                     # clues of a case the watch has gathered
        for role, cid in clues(state, tid).items():
            c = state["claims"][cid]
            if role in MY["weights"] and c.get("about") == suspect and any(_holds(state, m, cid) for m in ms):
                total += MY["weights"][role]
    return round(total, 3)


UC = WT["unknown_case"]
UNKNOWN_ACTIVE = ("open", "patrol", "bounty_signalled", "bounty")


def incident_claims(state: dict) -> list[str]:
    """Event claims of crimes (causal S2): what happened and to whom, naming no doer (a blow, a theft, a loss)."""
    from .world import event_deed
    return sorted(k for k, c in state.get("claims", {}).items() if event_deed(c) in WT["crime_deeds"])


def unknown_cases(state: dict, town: str | None = None, deed: str | None = None) -> list[str]:
    """Open cases with no suspect (causal S2): a crime the watch knows of, by a doer it cannot yet name."""
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "thread" and e.get("kind") == "case"
                  and e.get("suspect") is None and e.get("stage") in UNKNOWN_ACTIVE
                  and (town is None or e.get("town") == town) and (deed is None or e.get("deed") == deed))


def case_for_incident(state: dict, cid: str, town: str | None, deed: str | None, learned: int) -> str | None:
    """The case that covers crime `cid` (causal S2 fix: one case per event claim, ever): one opened for it, whatever has
    become of it since (named, closed); else a search for an unnamed doer of the same deed in that town that was open when
    the watch learned of it (`learned`), which it joined."""
    ents = state["entities"]
    own = next((k for k, e in sorted(ents.items()) if e.get("type") == "thread" and e.get("kind") == "case" and e.get("incident") == cid), None)
    if own:
        return own
    for k, e in sorted(ents.items()):
        if e.get("type") != "thread" or e.get("kind") != "case" or e.get("opened_t") is None:
            continue
        if e.get("town") == town and e.get("deed") == deed and e["opened_t"] <= learned and \
                (e.get("closed_t") is None or e["closed_t"] >= learned) and (e.get("named_t") is None or e["named_t"] >= learned):
            return k
    return None


def case_accounts(state: dict, region: dict, k: str, crimes: set | None = None) -> list[str]:
    """The accounts of who did the crimes a case covers (causal S2 fix): the attributions of its own crime and of those
    that joined it (by `of`, or the same event), and second witnesses' statements of them. Only these can name its
    suspect; nothing the suspect did elsewhere is absorbed into it."""
    from .world import _settlement
    e = state["entities"][k]
    claims = state.get("claims", {})
    ms = members(state, region, e.get("town"))
    mine = {e["incident"]} if e.get("incident") else set()
    for cid in (incident_claims(state) if crimes is None else []):
        c = claims[cid]
        if cid in mine or _settlement(region, (c.get("origin") or {}).get("place") or "") != e.get("town"):
            continue
        learned = [b["valid_from"] for m in ms for b in [_holds(state, m, cid)] if b]
        if learned and case_for_incident(state, cid, e.get("town"), e.get("deed"), min(learned)) == k:
            mine.add(cid)
    mine |= set(crimes or ())                              # the caller's own reckoning of what the case covers (a turn's)
    events = {claims[x].get("event") for x in mine if claims.get(x, {}).get("event") is not None}
    out = {x for x, a in claims.items() if a.get("kind") == "attribution" and (a.get("of") in mine or
                                                                            (a.get("event") is not None and a.get("event") in events))}
    out |= {x for x, a in claims.items() if a.get("kind") == "testimony" and a.get("of") in out}
    return sorted(out)


def account_evidence(state: dict, region: dict, town: str, suspect: str, accounts: list[str]) -> float:
    """What the watch of `town` holds against `suspect` among `accounts` alone: each, its members' best identifying belief."""
    ms = members(state, region, town)
    total = 0.0
    for cid in accounts:
        if state["claims"][cid].get("about") != suspect:
            continue
        best = 0.0
        for m in ms:
            b = _holds(state, m, cid)
            if b and identifies(state, m, b, suspect):
                best = max(best, WT["evidence_weights"].get(b["source_kind"].partition(":")[0], 0.5))
        total += best
    return round(total, 3)


def lapse_t(case: dict) -> int | None:
    """When a search for an unnamed culprit lapses (`lapse_days` after it opened; causal S2 fix)."""
    return case["opened_t"] + UC["lapse_days"] * 1440 if case.get("opened_t") is not None else None


def patrol_windows(state: dict, town: str | None) -> list[tuple[int, int]]:
    """(from, until) of the watch of `town` patrolling for an unnamed culprit: from a case's patrol time to its lapse."""
    out = []
    for k in unknown_cases(state, town):
        e = state["entities"][k]
        if e.get("patrol_t") is not None:
            out.append((e["patrol_t"], lapse_t(e) or 10 ** 12))
    return sorted(out)


def patrolling(state: dict, town: str | None, t: int, windows: list | None = None) -> bool:
    return any(a <= t < b for a, b in (windows if windows is not None else patrol_windows(state, town)))


def patrol_from(state: dict, town: str | None) -> int | None:
    """When the watch of `town` began patrolling for an unnamed culprit, if it is (the earliest such case's patrol time)."""
    ws = patrol_windows(state, town)
    return ws[0][0] if ws else None


def bounty_on(state: dict, town: str | None, deed: str | None, t: int) -> bool:
    """Whether a bounty for the unnamed doer of `deed` in `town` is in effect at `t`: announced, due, and not lapsed."""
    return any(state["entities"][k].get("bounty_t") is not None and state["entities"][k]["bounty_t"] <= t < (lapse_t(state["entities"][k]) or 10 ** 12)
               and state["entities"][k].get("stage") in ("bounty_signalled", "bounty") for k in unknown_cases(state, town, deed))


def bounty_from(state: dict, town: str | None, deed: str | None, since: int, until: int) -> int | None:
    """The first time in [since, until] a bounty for the unnamed doer of `deed` in `town` is in effect, else None. Read from
    the times fixed when each search opened (not its stage at the turn's end), so how a wait is split never changes it."""
    out = []
    for k in unknown_cases(state, town, deed):
        e = state["entities"][k]
        if e.get("bounty_t") is None:
            continue
        a, z = max(since, e["bounty_t"]), min(until, (lapse_t(e) or 10 ** 12) - 1)
        if a <= z:
            out.append(a)
    return min(out) if out else None


def cases(state: dict, suspect: str | None = None, open_only: bool = True) -> list[str]:
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "thread" and e.get("kind") == "case"
                  and (suspect is None or e.get("suspect") == suspect)
                  and (not open_only or e.get("stage") in ("open", "warrant", "confronted")))


def record(state: dict, pc: str) -> int:
    return sum(1 for k in cases(state, pc, open_only=False) if state["entities"][k]["stage"] in ("fined", "jailed", "banished", "warned"))


def demand(state: dict, case: dict, pc: str) -> tuple[str, int]:
    """(step, fine) for a confronted PC: warning, fine, or a fine that becomes banishment if refused."""
    rec = record(state, pc)
    late = min(WT["max_escalations"], (case.get("demand") or {}).get("escalated", 0))      # an earlier demand went unpaid and lapsed (see `lapsed`)
    if rec < WT["warning_if_record_below"] and case.get("severity", 1) <= 1 and not late:
        return "warning", 0
    base = WT["fines"].get(case.get("deed"), 8)
    fine = int(base * (1 + WT["record_multiplier"] * rec) * (1 + WT["escalation_fine_growth"] * late))
    return ("banish" if rec >= WT["banish_at_record"] - 1 or late >= WT["escalate_to_banish_at"] else "fine"), fine


def lapsed(state: dict, pc: str, now: int) -> list[tuple[str, dict, dict]]:
    """Demands left unpaid past `demand_lapse_days` (docs/systems/39_watch.md section 4): the case goes back to a warrant,
    marked one step more escalated, so the next watchman who meets the PC asks for more (and, after
    `escalate_to_banish_at` lapses, for banishment). Only demands stamped with their day (`at`) can lapse. Returns
    (case, old demand, new demand)."""
    out = []
    for k in cases(state, pc):
        e = state["entities"][k]
        d = e.get("demand") or {}
        if e["stage"] == "confronted" and d.get("at") is not None and now - d["at"] >= WT["demand_lapse_days"] * 1440:
            out.append((k, d, dict(d, escalated=d.get("escalated", 0) + 1, lapsed_at=now)))
    return out


def is_banned(state: dict, pc: str, town: str, now: int) -> bool:
    return (state["entities"][pc].get("banned") or {}).get(town, -1) > now


def classify(said: str) -> str | None:
    for kind, rx in (("refuse", REFUSE_RE), ("bribe", BRIBE_RE), ("argue", ARGUE_RE), ("pay", PAY_RE)):
        if rx.search(said or ""):
            return kind
    return None


# ---------- proposals (applied by the turn engine as ordinary events) ----------

def sentence_ev(state: dict, case_id: str, step: str, entity: str, town: str, at: int, until: int | None = None) -> dict:
    """The outcome of a case: closes it and, for banishment or jail, sets how long."""
    from . import mechanics as M
    changes = [(case_id, "stage", "set", state["entities"][case_id]["stage"], step),
               (case_id, "closed_t", "set", state["entities"][case_id].get("closed_t"), at)]    # what it settled (review fix)
    payload = {"entity": entity, "case": case_id, "step": step, "town": town}
    if step == "banished":
        before = (state["entities"][entity].get("banned") or {}).get(town)
        changes.append((entity, f"banned.{town}", "set", before, until))
        payload["until"] = until
    if step == "jailed" and state["entities"][entity].get("type") == "npc":
        changes.append((entity, "jailed_until", "set", state["entities"][entity].get("jailed_until"), until))
        payload["until"] = until
    e = M.ev("sentence", payload, changes=changes, participants=[(entity, "target")], summary=f"the watch: {step}", visibility="local", salience=2)
    e["at"] = at
    return e


def confronted(state: dict, pc: str, npc_id: str | None = None) -> str | None:
    for k in cases(state, pc):
        e = state["entities"][k]
        if e["stage"] == "confronted" and (npc_id is None or (e.get("demand") or {}).get("by") == npc_id or is_watch(state["entities"].get(npc_id, {}))):
            return k
    return None


def _close(state, case, step, pc, at, until=None):
    e = sentence_ev(state, case, step, pc, state["entities"][case]["town"], at, until)
    return {"kind": e["kind"], "payload": e["payload"], "changes": e["changes"], "participants": e["participants"],
            "summary": e["summary"], "visibility": e["visibility"], "minutes": 0, "salience": 2}


def custody(w, case: str, banish: bool) -> list[dict]:
    """The cells (and, for a repeat offender, banishment): the watch carries the PC off. Never the PC's own act."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    town = st["entities"][case]["town"]
    house = watch_house(st, w.region, town) or town
    here = st["entities"][pc]["loc"]
    out = []
    if house != here:
        out.append(M.ev("move", {"entity": pc, "from": here, "to": house, "mode": "carried"}, changes=[(pc, "loc", "set", here, house)],
                        participants=[(pc, "target")], summary="the watch takes the PC to the cells", loc=house))
    out.append(M.ev("time_pass", {"reason": "a night in the cells"}, minutes=WT["cell_minutes"], participants=[(pc, "target")],
                    summary="a night in the cells", loc=house))
    if banish:
        until = w.now + WT["cell_minutes"] + WT["banish_days"] * 1440
        out.append(_close(st, case, "banished", pc, w.now, until))
        from . import region as R
        near = sorted(((R.travel_minutes(w.region, town, n) or 10 ** 6, n) for n, _ in R.neighbors(w.region, town)))
        if near:                                       # escorted along the road to the nearest town
            mins, dest = near[0]
            out.append(M.ev("move", {"entity": pc, "from": house, "to": dest, "mode": "carried"}, minutes=min(mins, 1440),
                            changes=[(pc, "loc", "set", house, dest)], participants=[(pc, "target")],
                            summary="the watch escorts the PC out of the town", loc=dest))
    else:
        out.append(_close(st, case, "jailed", pc, w.now))
    return out


def pay(w, case: str, member: str, amount: int) -> list[dict]:
    from . import mechanics as M
    st, pc = w.state, w.pc
    mine, theirs = st["entities"][pc].get("inventory", {}).get("copper", 0), st["entities"][member].get("inventory", {}).get("copper")
    return [M.ev("transfer", {"itype": "copper", "qty": amount, "from": pc, "to": member, "for": "fine", "method": "fine"}, minutes=1,
                 changes=[(pc, "inventory.copper", "inc", mine, mine - amount), (member, "inventory.copper", "inc", theirs, (theirs or 0) + amount)],
                 participants=[(pc, "actor"), (member, "target")], summary="the PC pays the fine", loc=st["entities"][pc]["loc"]),
            _close(st, case, "fined", pc, w.now)]


def respond(w, npc_id: str, said: str) -> tuple[str, str, list[dict]] | None:
    """The PC's answer to a watch member who has confronted them: pay, argue, bribe or refuse."""
    from .personality import traits
    from .progression import rank_of
    from .world import _rand
    st, pc = w.state, w.pc
    case = confronted(st, pc, npc_id)
    if not case or not is_watch(st["entities"].get(npc_id, {})):
        return None
    kind = classify(said)
    if not kind:
        return None
    d = st["entities"][case].get("demand") or {}
    fine, step = d.get("fine", 0), d.get("step", "fine")
    copper = st["entities"][pc].get("inventory", {}).get("copper", 0)
    if kind == "pay":
        if copper >= fine:
            return "fine_paid", f"takes the {fine} copper and closes the matter", pay(w, case, npc_id, fine)
        kind = "refuse"
    if kind == "argue":
        ev_ = evidence(st, w.region, st["entities"][case]["town"], pc)
        p = WT["argue_base"] + WT["argue_per_evidence"] * ev_ + WT["argue_per_persuade_rank"] * rank_of(st["entities"][pc], "persuade")
        if _rand(w.seed, "argue", case, w.turn) < p:
            return "charge_dropped", "is not sure enough of the charge and lets it go", [_close(st, case, "dropped", pc, w.now)]
        return "charge_stands", f"is unmoved: the charge stands, and the fine is still {fine} copper", []
    if kind == "bribe":
        cost = max(1, fine // 2)
        if traits(st["entities"][npc_id], w.seed).get("honesty", 0) <= WT["bribe_honesty_at_most"] and copper >= cost:
            from . import mechanics as M
            mine, theirs = copper, st["entities"][npc_id].get("inventory", {}).get("copper")
            return "bribe_taken", f"pockets {cost} copper and looks the other way", [
                M.ev("transfer", {"itype": "copper", "qty": cost, "from": pc, "to": npc_id, "for": "bribe", "method": "bribe"}, minutes=1,
                     changes=[(pc, "inventory.copper", "inc", mine, mine - cost), (npc_id, "inventory.copper", "inc", theirs, (theirs or 0) + cost)],
                     participants=[(pc, "actor"), (npc_id, "target")], summary="money changes hands quietly", visibility="private",
                     loc=st["entities"][pc]["loc"]),
                _close(st, case, "bribed", pc, w.now)]
        from . import mechanics as M
        new = dict(d, fine=fine * 2)
        return "bribe_refused", f"refuses the bribe flatly; the fine is now {fine * 2} copper", [
            M.ev("thread_update", {"thread": case, "stage": "confronted", "note": "a bribe was offered"},
                 changes=[(case, "stage", "set", "confronted", "confronted"), (case, "demand", "set", d, new)], summary="a bribe refused")]
    # refuse
    return "arrest", "has the PC taken to the cells" + (" and then out of the town" if step == "banish" else ""), custody(w, case, step == "banish")


REPORT_RE = re.compile(WT["report_words"], re.I)
DEED_RES = {k: re.compile(v, re.I) for k, v in WT["report_deeds"].items()}


def exposed(state: dict) -> set[str]:
    """Reports the watch has found to be false: they no longer count as evidence."""
    return {c["exposes"] for c in state.get("claims", {}).values() if c.get("exposes")}


def _named(w, npc_id: str, low: str) -> str | None:
    """The person the PC names: present, met, or heard of. Longest name wins, and never the listener."""
    present = {p["id"] for p in w.present()}
    heard = {w.state["claims"][b["claim_id"]].get("about") for b in w.state.get("beliefs", [])
             if b["holder_id"] == w.pc and b["valid_to"] is None and b["claim_id"] in w.state.get("claims", {})}
    cands = {}
    for eid, e in w.state["entities"].items():
        if e.get("type") == "npc" and eid != npc_id and (eid in present or w.met(eid) or eid in heard):
            for n in {e["name"].lower(), (e.get("short") or "").lower()}:
                if len(n) > 2:
                    cands[n] = eid
    for n, eid in sorted(cands.items(), key=lambda kv: -len(kv[0])):
        if re.search(rf"\b{re.escape(n)}\b", low):
            return eid
    return None


def report(w, npc_id: str, said: str) -> tuple[str, str, list[dict]] | None:
    """The PC reports a crime to a watch member. What the PC actually knows is passed on as it is; anything else
    becomes the PC's own report, true or false by the world's record. False reports can be found out later."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    if not is_watch(st["entities"].get(npc_id, {})) or not REPORT_RE.search(said or ""):
        return None
    low = said.lower()
    deed = next((k for k, rx in DEED_RES.items() if rx.search(low)), None)
    target = _named(w, npc_id, low)
    if not deed or not target:
        return None
    name = st["entities"][target]["name"]
    known = [cid for cid in crime_claims(st, target) if st["claims"][cid]["deed"] == deed and _holds(st, pc, cid)
             and cid not in exposed(st)]
    if known:
        if _holds(st, npc_id, known[0]):
            return "report_known", f"already has that on record about {name}", []
        return "report_taken", f"takes down what the PC says about {name} and will look into it", [
            M.ev("tell", {"speaker": pc, "listener": npc_id, "claim_id": known[0], "stance_asserted": "true"}, minutes=1,
                 participants=[(pc, "actor"), (npc_id, "target")], summary="the PC reports a crime to the watch", visibility="private")]
    if [cid for cid in crime_claims(st, target) if st["claims"][cid].get("kind") == "report" and st["claims"][cid].get("by") == pc
            and st["claims"][cid]["deed"] == deed]:
        return "report_known", f"already has the PC's report about {name}", []
    from .mystery import DEED as MYSTERY_DEED, culprits
    true = any(st["claims"][cid].get("truth") == "true" and st["claims"][cid]["deed"] == deed and st["claims"][cid].get("kind") != "report"
               for cid in crime_claims(st, target)) or (deed == MYSTERY_DEED and target in culprits(st))   # a mystery's own truth is
    # the world's record of its theft too: the PC's true report of the burglary of their room is not a false report (R7-W risk)
    nc = 1 + max([int(k.split("-")[1]) for k in st.get("claims", {})] or [0])
    cid = f"CLM-{nc:06d}"
    here = st["entities"][pc]["loc"]
    stmt = WT["statements"]["report"].format(actor=st["entities"][pc]["name"], target=name, deed=deed)
    return "report_taken", f"takes down what the PC says about {name} and will look into it", [
        M.ev("claim", {"id": cid, "statement": stmt, "truth": "true" if true else "false", "sensitivity": "private", "about": target,
                       "kind": "report", "deed": deed, "by": pc, "origin": {"place": here, "t": w.now}},
             summary="a report to the watch", visibility="private"),
        M.ev("tell", {"speaker": pc, "listener": npc_id, "claim_id": cid, "stance_asserted": "true"}, minutes=1,
             participants=[(pc, "actor"), (npc_id, "target")], summary="the PC reports a crime to the watch", visibility="private")]
