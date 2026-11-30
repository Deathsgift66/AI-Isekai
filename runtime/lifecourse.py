"""Lifecourse: aging, illness, death, births and inheritance (docs/systems/41_lifecourse.md).

Every person's life runs inside the same day-by-day advance as trade and agendas (phase 40). It is a pure function of
the seed, the person and the day. That makes everyone's fate fixed in advance (a sealed tapestry, computed rather than
stored): it is never rerolled when observed, and it changes only through what people do, such as a remedy or a
match.

The invariants are enforced here and tested:
* L1 No unforeshadowed loss. Natural death comes only at the end of a decline of `decline_days` or more (twice that
  in gentle mode). The decline shows (signals, bedridden routine) and travels as talk.
* L2 A window to act. The right remedy given to the sick person raises recovery, can cure a named illness, and halves
  the chance of dying.
* L3 A goodbye. A dying person bonded to the PC gets a last wish thread. The bedside beat (turn engine) hands the PC
  the wish when they come.
* L4 Lifecourse never kills by violence.
* L5 At most `max_major_life_events` deaths, births and weddings per settlement per month among people not bonded to
  the PC. What matters to the player is never crowded out.
* L6 The player's tone setting: `/mortality standard | gentle | off`.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from . import calendar as cal

ROOT = Path(__file__).resolve().parents[1]
LC = json.loads((ROOT / "rules" / "lifecourse.json").read_text())
DPY = cal.DAYS_PER_YEAR
_LAPSE = json.loads((ROOT / "rules" / "agency.json").read_text())["thread_lapse"]


def _h(*k) -> int:
    return int.from_bytes(hashlib.sha256(":".join(map(str, k)).encode()).digest()[:8], "big")


def born_day(npc: dict, seed) -> int:
    """Stored for people born in play; for everyone else a stable function of seed, id and role."""
    if npc.get("born_day") is not None:
        return npc["born_day"]
    lo, hi = LC["role_age"].get(npc.get("role") or "", LC["role_age"]["default"])
    years = lo + _h(seed, "age", npc["id"]) % (hi - lo + 1)
    return -(years * DPY + _h(seed, "birthday", npc["id"]) % DPY)


def age(npc: dict, seed, day: int) -> int:
    return (day - born_day(npc, seed)) // DPY


def onset_yearly(a: int) -> float:
    """Yearly chance of falling ill at age `a`: the band's, or, from 65, the old-age curve (G9) if that is higher."""
    base = band(a)["onset_yearly"]
    pts = LC["old_age_onset"]
    if a < pts[0][0]:
        return base
    for (a0, p0), (a1, p1) in zip(pts, pts[1:]):
        if a <= a1:
            return max(base, p0 + (p1 - p0) * (a - a0) / (a1 - a0))
    return max(base, pts[-1][1])


def band(a: int) -> dict:
    return next(b for b in LC["bands"] if a <= b["max"])


def bonded(state: dict, npc: str, pc: str | None) -> bool:
    """Acquainted or closer (or at odds), or someone with an open promise to or from the PC."""
    from .relationships import stage
    if not pc or pc not in state["entities"]:
        return False
    if stage(state, npc, pc) in LC["bond_stages"]:
        return True
    return any(i.get("status", "open") == "open" and {i.get("holder"), i.get("counterparty")} == {pc, npc}
               for i in state.get("open_items", {}).values())


def signal(npc: dict) -> str | None:
    """What anyone can see of a sickness (L1)."""
    ill = npc.get("illness")
    if not ill or npc.get("status", "alive") != "alive":
        return None
    s = next((x["signal"] for x in LC["illnesses"] if x["name"] == ill["name"]), "unwell")
    return s + ("; in bed" if ill.get("stage") in ("bedridden", "dying") else "") + ("; very weak" if ill.get("stage") == "dying" else "")


def decline_needed(mode: str) -> int:
    return LC["decline_days"] * (LC["gentle_decline_x"] if mode == "gentle" else 1)


def can_die(mode: str, a: int) -> bool:
    return mode == "standard" or (mode == "gentle" and a >= LC["elder_at"])


def month_key(at: int) -> list[int]:
    d = cal.date(at)
    return [d["year"], d["month"]]


def day(cx, d: int, at: int, live: list[str]) -> None:
    """One day of everyone's lives in the town. `cx` is the advance context from offscreen.advance."""
    st, ents, v, seed = cx.state, cx.state["entities"], cx.v, cx.seed
    healer = any((v["role"][k] or "") in _healers() for k in live if v["status"][k] == "alive")
    for k in list(live):
        if v["status"][k] != "alive":
            continue
        npc = cx.npc(k)
        a = age(npc, seed, d)
        ill = v["illness"][k]
        b = band(a)
        if ill is None:
            if v["role"][k] == "child" and a >= LC["grown_at"]:
                _grow(cx, k, at)
            elif v["role"][k] == "apprentice" and a >= LC["graduate_at"]:
                _graduate(cx, k, at)
            if _rand(seed, "onset", k, d) < onset_yearly(a) / DPY:
                spec = LC["illnesses"][_h(seed, "illness", k, d) % len(LC["illnesses"])]
                new = {"name": spec["name"], "remedy": spec["remedy"], "onset": d, "stage": "ailing", "treated_until": None}
                cx.life(k, "onset", [cx.setv("illness", k, new)], at)
                cx.news("onset", k, None, at, {"illness": spec["name"]})
            continue
        ill = dict(ill)
        ch = []
        rem = ill.get("remedy")
        if rem and v["inv"][k].get(rem, 0) > 0 and (ill.get("treated_until") or -1) < d:
            v["inv"][k][rem] -= 1                                   # the remedy is used (folded into the trade ledger)
            ill["treated_until"] = d + LC["treated_days"]
            ch.append("treated")
        treated = (ill.get("treated_until") or -1) >= d
        days_ill = d - ill["onset"]
        need = decline_needed(cx.mode)
        recover = b["recover_daily"] * (LC["treated_recover_x"] if treated else 1) * (LC["healer_in_town_x"] if healer else 1)
        cured = treated and rem and _rand(seed, "cure", k, d) < LC["cure_chance_with_remedy"]
        if cured or _rand(seed, "recover", k, d) < recover or (cx.mode == "off" and days_ill >= need):
            routine = ill.get("routine_before")
            home = npc.get("home_loc") or npc.get("loc")
            sickbed = {"day": home, "night": home}
            extra = [cx.setv("routine", k, routine)] if routine and v["routine"][k] == sickbed else []
            cx.life(k, "recovered", [cx.setv("illness", k, None)] + extra, at)
            cx.news("recovered", k, None, at, {})
            continue
        if ill["stage"] == "ailing" and days_ill >= LC["bedridden_after"]:
            home = npc.get("home_loc") or npc.get("loc")
            ill["stage"] = "bedridden"
            ill["routine_before"] = v["routine"][k]
            cx.life(k, "bedridden", [cx.setv("illness", k, ill), cx.setv("routine", k, {"day": home, "night": home})], at)
            cx.news("bedridden", k, None, at, {})
            continue
        if ill["stage"] == "bedridden" and days_ill >= need and can_die(cx.mode, a):
            ill["stage"] = "dying"
            ill["dying_since"] = d
            cx.life(k, "dying", [cx.setv("illness", k, ill)], at)
            if bonded(st, k, cx.pc):
                _last_wish(cx, k, at)
            cx.news("dying", k, None, at, {})
            continue
        if ill["stage"] == "dying" and d > ill.get("dying_since", d) and can_die(cx.mode, a) and days_ill >= need:   # the setting now
            p = b["death_daily"] * (LC["treated_death_x"] if treated else 1)
            if _rand(seed, "death", k, d) < p and cx.room(k, at):
                _death(cx, k, at, d)
                continue
        if ch or ill != v["illness"][k]:
            cx.life(k, "treated" if ch else "worse", [cx.setv("illness", k, ill)], at)
    _births(cx, d, at, live)
    _disputes(cx, d, at)
    _lapse_threads(cx, d, at)
    _stale_threads(cx, at)
    _refill(cx, d, at)


def _healers() -> set[str]:
    from .conditions import CD
    return set(CD["healer_roles"])


def _rand(seed, *k) -> float:
    from .world import _rand as r
    return r(seed, *k)


def _grow(cx, k, at):
    v = cx.v
    parents = [p for p in (v["parents"][k] or []) if p in v["status"] and v["status"][p] == "alive"]
    master = next((p for p in parents if v["role"][p] not in (None, "child")), parents[0] if parents else None)
    ch = _pin_age(cx, k) + [cx.setv("role", k, "apprentice")]
    if master:
        ch += [cx.setv("master", k, master), cx.setv("routine", k, dict(v["routine"][k] or {}) | {"day": (v["routine"][master] or {}).get("day")})]
    cx.life(k, "grown", ch, at)


def _pin_age(cx, k) -> list:
    """Fix a seeded person's birth day before their role changes, so their age (derived from the role until then) stays put."""
    if cx.v["born_day"].get(k) is not None or cx.state["entities"].get(k, {}).get("born_day") is not None:
        return []
    return [cx.setv("born_day", k, born_day(cx.npc(k), cx.seed))]


def _graduate(cx, k, at):
    """An apprentice takes up their master's trade (a dead master's too) and stands on their own."""
    v = cx.v
    m = v["master"][k]
    trade = (v["role"][m] if m in v["role"] else cx.state["entities"].get(m, {}).get("role")) if m else None
    if trade in (None, "child", "apprentice"):
        trade = LC["graduate_default_role"]
    cx.life(k, "graduated", _pin_age(cx, k) + [cx.setv("role", k, trade)] + ([cx.setv("master", k, None)] if m else []), at)
    cx.news("graduated", k, None, at, {"trade": trade})


def _kin(cx, k) -> list[str]:
    v = cx.v
    out = [v["partner"][k]] + list(v["children"][k] or [])
    return [x for x in out if x and x in v["status"] and v["status"][x] == "alive"]


def _last_wish(cx, k, at):
    """L3: a dying person bonded to the PC asks for them; a keepsake to take to kin, or just a goodbye."""
    seed = cx.seed
    to = next(iter(_kin(cx, k)), None)
    iid = None
    if to:
        iid = cx.new_id("ITM")
        thing = LC["keepsake_things"][_h(seed, "wish", k) % len(LC["keepsake_things"])]
        name = f"{cx.npc(k).get('short') or cx.npc(k)['name'].split()[0]}'s {thing.split(' ', 1)[1]}"
        cx.raw("create_entity", {"entity": {"id": iid, "type": "item", "name": name, "owner": k, "loc": None,
                                           "story": f"{cx.npc(k)['name']} wanted it to go to {cx.npc(to)['name']}"}}, [], [], at)
        cx.raw("life", {"entity": k, "step": "wish"}, [(k, f"inventory.{iid}", "set", None, 1)], [(k, "actor")], at)
    tid = cx.new_id("THR")
    cx.raw("create_entity", {"entity": {"id": tid, "type": "thread", "kind": "last_wish", "name": f"{cx.npc(k)['name']}'s last wish",
                                       "scope": "local", "stage": "open", "participants": [k], "visibility": "private",
                                       "heat": 2, "clock": 0, "item": iid, "to": to, "of": k}}, [], [], at)


def _death(cx, k, at, d):
    v, st = cx.v, cx.state
    npc = cx.npc(k)
    cx.raw("status_change", {"entity": k, "from": "alive", "to": "dead"}, [(k, "status", "set", "alive", "dead")], [(k, "target")], at,
           summary=f"{npc['name']} dies", vis="local", salience=3)
    v["status"][k] = "dead"
    ch = [cx.setv("illness", k, dict(v["illness"][k], stage="dead")), cx.count(at)]
    p = v["partner"][k]
    if p and v["status"].get(p) == "alive":
        ch += [cx.setv("partner", p, None), cx.setv("widow_of", p, k)]
    elif p and p not in v["status"] and st["entities"].get(p, {}).get("status", "alive") == "alive" \
            and st["entities"][p].get("partner") == k:   # a partner living in another town is widowed too
        e = st["entities"][p]
        ch += [(p, "partner", "set", k, None), (p, "widow_of", "set", e.get("widow_of"), k)]
    cx.life(k, "death", ch, at)
    for tid, t in sorted(cx.threads.items()):
        if t.get("kind") == "last_wish" and t.get("of") == k and t.get("stage") == "open":
            cx.raw("thread_update", {"thread": tid, "stage": "missed", "note": "they died before the PC came"},
                   [(tid, "stage", "set", "open", "missed")], [], at)
    _end_threads_of_the_dead(cx, k, at)
    cx.news("death", k, None, at, {}, place=cx.graveyard())
    _succession(cx, k, at, d)
    _pass_clues(cx, k, at)
    for x in cx.folk:                                    # a master's death sets the grown apprentices free (the heir keeps the shop)
        if v["status"][x] == "alive" and v["role"][x] == "apprentice" and v["master"][x] == k and age(cx.npc(x), cx.seed, d) >= LC["graduate_on_master_death_at"]:
            _graduate(cx, x, at)
    if cx.pc and _close(st, k, cx.pc) and not cx.gave_wish(k):
        _leave_to_pc(cx, k, at)


# ---------- threads that death leaves with nowhere to go (QST-04, QST-06, XS-18) ----------

def _gone(cx, x) -> bool:
    if not x:
        return False
    s = cx.v["status"][x] if x in cx.v["status"] else cx.state["entities"].get(x, {}).get("status", "alive")
    return s in ("dead", "departed")


def _end_threads_of_the_dead(cx, k, at):
    """A death ends what can no longer happen: a last wish meant for the dead closes as missed (the keepsake stays with
    whoever holds it), and a watch case against the dead is dropped, as the PC's are when the PC dies (heir_events)."""
    for tid, t in sorted(cx.threads.items()):
        if t.get("kind") == "last_wish" and t.get("to") == k and t.get("stage") in ("open", "asked"):
            cx.raw("thread_update", {"thread": tid, "stage": "missed", "note": "the one it was meant for died"},
                   [(tid, "stage", "set", t["stage"], "missed")], [], at)
    from .watch import cases, sentence_ev
    done = cx.__dict__.setdefault("dropped_cases", set())
    for case in cases(cx.state, k):
        if case not in done:
            done.add(case)
            cx.props.append(sentence_ev(cx.state, case, "dropped", k, cx.state["entities"][case].get("town"), at))


def _stale_threads(cx, at):
    """Once per advance: the same endings for deaths the advance did not see happen (an earlier span, another town, a
    campaign from before this rule). Read from canon, so it is idempotent and needs no stored marker."""
    if cx.__dict__.get("stale_swept"):
        return
    cx.stale_swept = True
    for k in sorted({t.get("to") for t in cx.threads.values() if t.get("kind") == "last_wish" and t.get("stage") in ("open", "asked")}
                    | {e.get("suspect") for e in cx.state["entities"].values() if e.get("type") == "thread" and e.get("kind") == "case"
                       and e.get("stage") in ("open", "warrant", "confronted")}, key=str):
        if _gone(cx, k) and cx.state["entities"].get(k, {}).get("type") == "npc":
            _end_threads_of_the_dead(cx, k, at)


def _pass_clues(cx, k, at):
    """QST-14. What the dead knew of an open mystery is not lost with them: it passes, as told, to the one who carries on
    for them (the heir succession just named), else to their living partner or children, else to someone of their
    household (the same home). It is the same `learn ... told_by` by which succession hands on what the dead knew of
    the PC. The culprit never receives a clue against themselves, and the secret truth itself is never passed."""
    from .mystery import passed_on
    v = cx.v
    living = lambda x: x in v["status"] and v["status"][x] == "alive"  # noqa: E731
    home = cx.npc(k).get("home_loc")
    heirs = [x for x in cx.folk if living(x) and v["heir_of"].get(x) == k]
    order = heirs + _kin(cx, k) + sorted(x for x in cx.folk if x != k and living(x) and home and cx.npc(x).get("home_loc") == home)
    for to, cid, conf in passed_on(cx.state, k, order):
        cx.raw("learn", {"entity": to, "claim_id": cid, "route": "told_by", "confidence": min(conf, LC["inherited_confidence"])},
               [], [(to, "actor")], at, summary="what the dead knew is told on")


def _close(state, k, pc) -> bool:
    from .relationships import stage
    return stage(state, k, pc) in LC["close_stages"]


def _leave_to_pc(cx, k, at):
    """Something left to the PC by a close friend, as a new keepsake with its story (phase 36)."""
    iid = cx.new_id("ITM")
    thing = LC["keepsake_things"][_h(cx.seed, "left", k) % len(LC["keepsake_things"])]
    name = f"{cx.npc(k).get('short') or cx.npc(k)['name'].split()[0]}'s {thing.split(' ', 1)[1]}"
    cx.raw("create_entity", {"entity": {"id": iid, "type": "item", "name": name, "owner": cx.pc, "keepsake": True, "loc": None,
                                       "story": f"left to you by {cx.npc(k)['name']}"}}, [], [], at)
    cx.raw("keepsake", {"entity": cx.pc, "item": iid}, [(cx.pc, f"inventory.{iid}", "set", None, 1)], [(cx.pc, "target")], at)


def _succession(cx, k, at, d):
    """The shop goes on: partner, else a grown child, else an apprentice. Two grown children with no partner: a dispute."""
    v, seed = cx.v, cx.seed
    # one inheritance per heir: someone who already carries on another's place is passed over (heir_of is the line the
    # projector checks and other systems follow), so the proposal is one the projector accepts
    can = lambda x: x in v["status"] and v["status"][x] == "alive" and v["heir_of"].get(x) in (None, k)  # noqa: E731
    partner = v["partner"].get(k)
    partner = partner if partner and can(partner) else None
    grown = [c for c in (v["children"][k] or []) if can(c) and age(cx.npc(c), seed, d) >= LC["grown_at"]]
    appr = [x for x in cx.folk if can(x) and v["master"].get(x) == k]
    heirs = [(partner, "partner")] if partner else [(c, "child") for c in grown] or [(x, "apprentice") for x in appr]
    if not heirs or v["role"][k] in (None, "child"):
        return
    heir, basis = heirs[0]
    from .offscreen import _sells
    from .watch import WT
    own_trade = _sells(v["role"][heir]) or (v["role"][heir] or "") in WT["watch_roles"]
    ill = v["illness"][k] or {}
    work = ill.get("routine_before") or v["routine"][k]  # where they worked before falling ill, not the sickbed
    ch = [cx.setv("heir_of", heir, k)]
    if not own_trade:                                    # an heir with a trade of their own keeps it; only the goods pass
        ch = _pin_age(cx, heir) + [cx.setv("role", heir, v["role"][k]), cx.setv("routine", heir, work)] + ch   # keep their age across the new role
    cx.raw("succession", {"dead": k, "heir": heir, "basis": basis}, ch, [(heir, "actor"), (k, "target")], at,
           summary=f"{cx.npc(heir)['name']} takes over", vis="local", salience=2)
    held_back = liable(cx.state, k)                     # D1: an estate that owes pays its creditors first (estate_events,
    for item, q in list(v["inv"][k].items()):          # run by the turn); the heir then gets only what is left
        if q and not item.startswith("ITM-") and not held_back:   # coin and stock pass to the heir (the trade ledger records it)
            v["inv"][heir][item] = v["inv"][heir].get(item, 0) + q
            v["inv"][k][item] = 0
    from .watch import _holds
    for cid, c in sorted(cx.state.get("claims", {}).items()):      # what the dead knew of the PC, softened as told
        held = _holds(cx.state, k, cid) if cx.pc and c.get("about") == cx.pc else None
        if held and not _holds(cx.state, heir, cid):
            cx.raw("learn", {"entity": heir, "claim_id": cid, "route": "told_by",
                             "confidence": min(held["confidence"], LC["inherited_confidence"])}, [], [(heir, "actor")], at)
    cx.news("succession", heir, k, at, {})
    if len(heirs) > 1 and basis == "child":
        tid = cx.new_id("THR")
        cx.raw("create_entity", {"entity": {"id": tid, "type": "thread", "kind": "inheritance", "name": f"what {cx.npc(k)['name']} left",
                                           "scope": "local", "stage": "disputed", "participants": [h for h, _ in heirs],
                                           "visibility": "local", "heat": 2, "clock": 0, "of": k, "since": d}}, [], [], at)
        cx.news("dispute", heirs[0][0], heirs[1][0], at, {"dead": cx.npc(k)["name"]})


def _disputes(cx, d, at):
    for tid, t in sorted(cx.threads.items()):
        # `>=`, not `==`: a settling day that falls in days the catch-up skipped (the 400-day cap, a dropped span) still
        # settles, on the first day lived after it (QST-05, SIM-18)
        if t.get("kind") == "inheritance" and t.get("stage") == "disputed" and d - t.get("since", d) >= LC["dispute_settles_days"]:
            cx.raw("thread_update", {"thread": tid, "stage": "settled", "note": "time settles it"},
                   [(tid, "stage", "set", "disputed", "settled")], [], at)
            cx.news("settled", t["participants"][0], None, at, {"dead": cx.npc(t["of"])["name"]})


def _births(cx, d, at, live):
    v, seed = cx.v, cx.seed
    lo, hi = LC["fertile_ages"]
    for k in live:
        p = v["partner"][k]
        if not p or k > p or v["status"][k] != "alive" or v["status"].get(p) != "alive" or v["illness"][k] or v["illness"].get(p):
            continue
        if not all(lo <= age(cx.npc(x), seed, d) <= hi for x in (k, p)):
            continue
        if _rand(seed, "birth", k, p, d) >= LC["partner_births_yearly"] / DPY or not cx.room(k, at, p):
            continue
        cid = cx.new_id("NPC")
        surname = cx.npc(k)["name"].split()[-1]
        given = cx.given_name(cid)
        home = cx.npc(k).get("home_loc") or cx.npc(k).get("loc")
        child = {"id": cid, "type": "npc", "name": f"{given} {surname}", "short": given, "pronoun": ["she", "he", "they"][_h(seed, "pron", cid) % 3],
                 "tier": "extra", "role": "child", "loc": home, "home_loc": home, "status": "alive", "hp": 4, "hp_max": 4,
                 "routine": {"day": home, "night": home}, "inventory": {}, "born_day": d, "parents": [k, p]}
        cx.raw("create_entity", {"entity": child}, [], [], at, summary=f"{child['name']} is born", vis="local")
        cx.add_person(child)
        ch = [cx.setv("children", k, (v["children"][k] or []) + [cid]), cx.setv("children", p, (v["children"][p] or []) + [cid]), cx.count(at)]
        cx.life(k, "birth", ch, at, target=p)
        cx.news("birth", k, p, at, {"child": child["name"]})


# ---------- the turn engine's side: bedside, delivery, seasons of rest, the PC's heir ----------

REST_TEXT = "rest for a season"


def wish_of(state: dict, npc: str) -> str | None:
    return next((k for k, t in sorted(state["entities"].items()) if t.get("type") == "thread" and t.get("kind") == "last_wish"
                 and t.get("of") == npc and t.get("stage") in ("open", "asked")), None)


def bedside(w) -> list[tuple[list[dict], str, str, str]]:
    """L3: a dying person here with an open last wish gives it to the PC: (proposals, speaker, fact, plain)."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    out = []
    for p in w.present():
        tid = wish_of(st, p["id"])
        if not tid or st["entities"][tid]["stage"] != "open" or (p.get("illness") or {}).get("stage") != "dying":
            continue
        t = st["entities"][tid]
        name = M.display_name(p, w.met(p["id"]))
        if t.get("item") and t.get("to") and (p.get("inventory") or {}).get(t["item"]):
            iid, to = t["item"], st["entities"][t["to"]]
            mine = st["entities"][pc].get("inventory", {}).get(iid)
            props = [M.ev("transfer", {"item": iid, "qty": 1, "from": p["id"], "to": pc, "for": "last_wish", "method": "gift"}, minutes=1,
                          changes=[(p["id"], f"inventory.{iid}", "inc", 1, 0), (pc, f"inventory.{iid}", "inc", mine, (mine or 0) + 1)],
                          participants=[(p["id"], "actor"), (pc, "target")], summary="a last wish", loc=p["loc"]),
                     M.ev("thread_update", {"thread": tid, "stage": "asked", "note": "the PC was asked"},
                          changes=[(tid, "stage", "set", "open", "asked")], summary="a last wish is asked", visibility="private")]
            fact = (f"{name}, very weak, knows the PC, presses {st['entities'][iid]['name']} into their hand and asks them to take it to "
                    f"{to['name']}")
            plain = f"{M.cap(name)} presses something into your hand: for {to['name']}."
        else:
            props = [M.ev("thread_update", {"thread": tid, "stage": "farewell", "note": "a goodbye"},
                          changes=[(tid, "stage", "set", "open", "farewell")], summary="a goodbye", visibility="private")]
            fact, plain = f"{name}, very weak, knows the PC, takes their hand and says goodbye", f"{M.cap(name)} takes your hand to say goodbye."
        out.append((props, p["id"], fact, plain))
    return out


def delivery(w, it):
    """Giving a last wish's keepsake to the person it was meant for fulfils the wish (and is talked about)."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    if not it.targets:
        return None
    npc_id = it.targets[0]
    for tid, t in sorted(st["entities"].items()):
        if t.get("type") != "thread" or t.get("kind") != "last_wish" or t.get("stage") != "asked" or t.get("to") != npc_id:
            continue
        iid = t.get("item")
        if not iid or not st["entities"][pc].get("inventory", {}).get(iid):
            continue
        owner = set(re.findall(r"[a-z]+", st["entities"][t["of"]]["name"].lower()))
        words = [x for x in re.findall(r"[a-z]{4,}", st["entities"][iid]["name"].lower()) if x not in owner]
        named = any(re.search(rf"\b{x}\b", it.text.lower()) for x in words) or \
            re.search(r"\b(?:last wish|keepsake|what (?:she|he|they) (?:wanted|asked))\b", it.text, re.I)
        if not named or (it.itype and not it.itype.startswith("ITM-")):
            continue                                       # only when the player clearly hands over that very thing
        npc = st["entities"][npc_id]
        theirs = npc.get("inventory", {}).get(iid)
        dead = st["entities"][t["of"]]
        events = [M.ev("transfer", {"item": iid, "qty": 1, "from": pc, "to": npc_id, "for": "last_wish", "method": "inheritance"}, minutes=1,
                       changes=[(pc, f"inventory.{iid}", "inc", 1, 0), (npc_id, f"inventory.{iid}", "inc", theirs, (theirs or 0) + 1)],
                       participants=[(pc, "actor"), (npc_id, "target")], summary="a last wish is kept", loc=st["entities"][pc]["loc"]),
                  M.ev("thread_update", {"thread": tid, "stage": "fulfilled", "note": "delivered"},
                       changes=[(tid, "stage", "set", "asked", "fulfilled")], summary="a last wish kept", visibility="private"),
                  {"_relate": (npc_id, "affection", 2)}, {"_relate": (npc_id, "trust", 1)}]
        name = M.display_name(npc, w.met(npc_id))
        b = M.Beat("b1", "npc", f"{name} receives {st['entities'][iid]['name']} from the PC, the last wish of {dead['name']}, and is moved",
                   f"{M.cap(name)} takes {st['entities'][iid]['name']} and holds it a long moment.",
                   anchors=[M.short_ref(npc, w.met(npc_id)), npc.get("pronoun", "")], speaker=npc_id)
        b.speech = {"speaker": npc_id, "act": "acknowledge", "say": f"thanks the PC for bringing what {dead['name']} wanted them to have",
                    "max_words": 16}
        return M.Outcome("give", events, [b], "b1", M.second_person(it.text), lane="express")
    return None


def rest_place(state: dict, region: dict, pc: str) -> bool:
    """A season of rest is taken at home, or at an inn."""
    from .home import is_home_here
    here = state["entities"][pc]["loc"]
    return is_home_here(state, pc) or state["entities"].get(here, {}).get("kind") == "inn" or any(
        e.get("type") == "npc" and e.get("loc") == here and e.get("role") == "innkeeper" and e.get("status", "alive") == "alive"
        for e in state["entities"].values())                 # a dead innkeeper keeps no inn (SIM-12)


def rest_guards(state: dict, pc: str, now: int) -> list[str]:
    """What a season away would cost, said before the player confirms."""
    end = now + LC["season_days"] * cal.MIN_PER_DAY
    out = []
    for e in state["entities"].values():
        ill = e.get("illness") or {}
        if e.get("type") == "npc" and e.get("status", "alive") == "alive" and ill.get("stage") in ("bedridden", "dying") and bonded(state, e["id"], pc):
            out.append(f"{e['name']} is gravely ill; you will not be there")
    for i in state.get("open_items", {}).values():
        if i.get("status", "open") == "open" and i.get("holder") == pc and i.get("due_t") and i["due_t"] < end:
            out.append(f"your promise \"{i['wording']}\" will be broken")
    h = state["entities"][pc].get("home")
    if h and h.get("status") == "rented" and h.get("paid_until", 0) < end:
        out.append("your rent runs out before you are back")
    return out


def summary(before: dict, after: dict, pc: str, keep: set | None = None, limit: int | None = None, name=None) -> list[str]:
    """'While you were away': the most important changes, people bonded to the PC first, then home and promises.
    `keep` limits the people to those ids (and drops the PC's own home and promises): the changes in one place.
    `name(id)` renders a person (default: their full name); a newborn the PC cannot name is left unnamed (RV5-02)."""
    from .relationships import stage
    rows = []
    be, ae = before["entities"], after["entities"]
    nm = name or (lambda k: ae[k]["name"])
    weight = {"close friend": 5, "friend": 4, "rival": 3, "enemy": 3, "acquaintance": 2, "wary": 2}
    for k, e in ae.items():
        if e.get("type") != "npc" or (keep is not None and k not in keep):
            continue
        w = weight.get(stage(after, k, pc), 0) if k in be else 0
        old = be.get(k, {})
        if not old:
            parents = [nm(p) for p in e.get("parents", []) if p in ae]
            if parents:
                child = f", {e['name']}" if nm(k) == e["name"] else ""
                rows.append((1 + max(weight.get(stage(after, p, pc), 0) for p in e["parents"] if p in ae), f"{' and '.join(parents)} had a child{child}"))
            continue
        if old.get("status", "alive") == "alive" and e.get("status") == "dead":
            rows.append((10 + w, f"{nm(k)} died"))
        elif e.get("partner") and e.get("partner") != old.get("partner") and k < e["partner"]:
            rows.append((3 + w, f"{nm(k)} and {nm(e['partner'])} were wed"))
        elif e.get("heir_of") and e.get("heir_of") != old.get("heir_of"):
            rows.append((4 + w, f"{nm(k)} took over from {nm(e['heir_of'])}"))
        elif (e.get("illness") or {}).get("stage") in ("bedridden", "dying") and not old.get("illness"):
            rows.append((6 + w, f"{nm(k)} is gravely ill"))
        elif len(e.get("improvements") or []) > len(old.get("improvements") or []):
            rows.append((1 + w, f"{nm(k)} now has {e['improvements'][-1]}"))
        elif e.get("role") != old.get("role") and e.get("role"):
            rows.append((1 + w, f"{nm(k)} is now a {e['role']}"))
    h0, h1 = be[pc].get("home") or {}, ae[pc].get("home") or {}
    if keep is not None:
        pass
    elif h0.get("status") == "rented" and h1.get("status") != "rented":
        rows.append((9, "your room is no longer yours"))
    for k, i in ({} if keep is not None else after.get("open_items", {})).items():
        if i.get("status") == "broken" and before.get("open_items", {}).get(k, {}).get("status", "open") == "open":
            rows.append((8, f"a promise lapsed: \"{i['wording']}\""))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return [t for _, t in rows[:limit or LC["summary_items"]]]


HEIR_WEIGHT = 0.5                                      # what an heir carries of the name, per generation


def lineage(state: dict, pc: str) -> dict[str, float]:
    """The PC and those whose name they carry on: reputation passes at half weight per generation (phase 41)."""
    out, cur, w = {pc: 1.0}, pc, 1.0
    while state["entities"].get(cur, {}).get("heir_of"):
        cur, w = state["entities"][cur]["heir_of"], w * HEIR_WEIGHT
        out[cur] = w
    return out


def heir_events(state: dict, pc: str, seed, at: int, culture: str = "harrow", repayments=None) -> tuple[list[dict], str]:
    """The PC has died: their heir takes up the story at their home (or where they fell), with their purse, pack and
    keepsakes, the family stories (what the PC knew, as told by them) and their good or bad name at half weight.
    D1: the purse and pack are the PC's estate first. Their fines and debts are paid from it (estate_events) before
    anything passes on, so the heir inherits only what is left and owes nothing in person; debts owed to the PC pass to
    the heir. `repayments(frm, to)` is the log's debt payments (turn._repayments), for what is still owed."""
    from . import mechanics as M
    from . import names as NM
    from .home import stash_id
    from . import factions as FAC
    ents = state["entities"]
    old = ents[pc]
    n = 1 + max(int(k.split("-")[1]) for k in ents if k.startswith("PC-"))
    hid = f"PC-{n:06d}"
    cult = NM.CULTURES[culture] if culture in NM.CULTURES else NM.derive_culture(seed, culture)
    given = NM.NameBook(cult, f"{seed}:heir:{hid}").person("heir").split()[0]
    surname = old["name"].split()[-1] if len(old["name"].split()) > 1 else old["name"]
    home = (old.get("home") or {}).get("loc") if (old.get("home") or {}).get("status") == "rented" else None
    where = home or old["loc"]
    inv = {k: v for k, v in (old.get("inventory") or {}).items() if v}
    heir = {"id": hid, "type": "pc", "name": f"{given} {surname}", "pronoun": old.get("pronoun", "they"), "loc": where, "status": "alive",
            "hp": old.get("hp_max") or 10, "hp_max": old.get("hp_max") or 10, "inventory": {}, "heir_of": pc, "skills": old.get("skills", {})}
    props = [M.ev("status_change", {"entity": pc, "from": "alive", "to": "dead"}, changes=[(pc, "status", "set", "alive", "dead")],
                  participants=[(pc, "target")], summary=f"{old['name']} dies", visibility="local", salience=3, loc=old["loc"]),
             M.ev("create_entity", {"entity": heir}, summary=f"{heir['name']} takes up the story", visibility="private")]
    for fid, f in sorted(ents.items()):                 # a faction's regard for the family passes at lineage weight too
        if f.get("type") == "faction" and FAC.defaults(f, seed)["pc_standing"]:
            now = FAC.defaults(f, seed)["pc_standing"]
            props.append(M.ev("faction", {"faction": fid, "step": "lineage"}, changes=[(fid, "pc_standing", "set", f.get("pc_standing"), int(now * HEIR_WEIGHT))],
                              summary="a faction's regard passes on, softened", visibility="private"))
    estate, account = estate_events(state, pc, at, repayments=repayments, heir=hid, heir_name=heir["name"], distribute=False)
    props += estate                                     # D1: creditors first; the heir inherits what the estate has left
    inv = {k: q for k in sorted(inv) if (q := account["have"](pc, k))}
    for key, q in sorted(inv.items()):
        p = M.ev("transfer", ({"item": key} if key.startswith("ITM-") else {"itype": key}) | {"qty": q, "from": pc, "to": hid, "for": "inheritance",
                                                                                              "method": "inheritance"},
                 changes=[(pc, f"inventory.{key}", "inc", q, 0), (hid, f"inventory.{key}", "inc", None, q)],
                 participants=[(hid, "target")], summary="an inheritance", visibility="private")
        props.append(p)
    if home:
        h = dict(old["home"])
        props.append(M.ev("tenancy", {"entity": hid, "loc": h["loc"], "landlord": h["landlord"], "status": h["status"],
                                      "paid_until": h["paid_until"], "rent": h["rent"]},
                          changes=[(hid, "home", "set", None, h), (pc, "home", "set", old["home"], None)]
                          + ([(stash, "stash_of", "set", pc, hid)] if (stash := stash_id(state, pc)) else []),
                          summary="the room passes on", visibility="private"))
    conf = {b["claim_id"]: b["confidence"] for b in state.get("beliefs", []) if b["holder_id"] == pc and b["valid_to"] is None}
    held = sorted(conf, key=lambda c: -state["claims"].get(c, {}).get("seq", 0))[:150]
    for cid in held:                                   # the Codex becomes family stories, never held more firmly than the PC did
        props.append(M.ev("learn", {"entity": hid, "claim_id": cid, "route": "told_by",
                                    "confidence": min(conf[cid], LC["inherited_confidence"])}, participants=[(hid, "actor")],
                          summary="a family story", visibility="private"))
    from .watch import cases, sentence_ev               # the watch's business with the dead ends with them
    for k in cases(state, pc):
        if k not in account["fines"]:                   # a fine the estate settled is already closed (D1)
            props.append(sentence_ev(state, k, "dropped", pc, ents[k].get("town"), at))
    text = (f"{old['name']} is dead. {heir['name']}, of the same family, takes up the story at "
            f"{ents[where]['name']}, with what {old['name']} left behind.")
    return props, text


# ---------- debts after death: the estate (owner decision D1) ----------
#
# D1: debts pass to the deceased's estate, not to the heir in person; the estate's assets settle them before anything is
# inherited; death is never a way to erase a debt; the same rules hold for the PC and for everyone else. The estate is
# settled by events: `transfer ... for: estate` for each payment, `estate_close` for each obligation the death ends,
# a new `promise` for each debt owed to the dead (it passes to the executor), and one `estate` record of the account.

_PRICES = json.loads((ROOT / "rules" / "economy.json").read_text())["prices_copper"]


def obligations_of(state: dict, dead: str) -> list[dict]:
    """Every open promise with `dead` on either side, by id."""
    return sorted((i for i in state.get("open_items", {}).values() if i.get("kind", "promise") == "promise"
                   and i.get("status") == "open" and dead in (i.get("holder"), i.get("counterparty"))), key=lambda i: i["id"])


def fines_of(state: dict, dead: str) -> list[tuple[str, str | None, int]]:
    """(case, who demanded it, fine) for each fine the watch has demanded of `dead` and not been paid."""
    from .watch import cases
    out = []
    for c in cases(state, dead):
        e = state["entities"][c]
        d = e.get("demand") or {}
        if e.get("stage") == "confronted" and int(d.get("fine") or 0) > 0:
            out.append((c, d.get("by"), int(d["fine"])))
    return out


def liable(state: dict, dead: str) -> bool:
    """Whether `dead` leaves a debt or a fine their estate must pay before anything is inherited (D1)."""
    from .mechanics import debt_owed
    return bool(fines_of(state, dead)) or any(i.get("holder") == dead and debt_owed(i) > 0 for i in obligations_of(state, dead))


def _person_dead(state: dict, x) -> bool:
    e = state["entities"].get(x) if x else None
    return bool(e) and e.get("type") in ("npc", "pc") and e.get("status") == "dead"


def estates_open(state: dict) -> list[str]:
    """The dead whose estate still has business: an open promise either way, or a fine demanded and unpaid. Read from
    canon, so the sweep is idempotent: it also settles deaths recorded before D1, or in a town caught up later."""
    from .watch import cases
    out = {x for i in state.get("open_items", {}).values() if i.get("kind", "promise") == "promise" and i.get("status") == "open"
           for x in (i.get("holder"), i.get("counterparty")) if _person_dead(state, x)}
    out |= {s for c in cases(state) if _person_dead(state, s := state["entities"][c].get("suspect")) and fines_of(state, s)}
    return sorted(out)


def executor(state: dict, dead: str, region: dict | None = None) -> str | None:
    """Who answers for the estate (D1): the heir succession named (for the PC, the heir who takes up the story), else
    the living partner, else the living children (eldest first), else someone of the household (the order in which
    _pass_clues hands on knowledge), else, given the region, the town's watch, which takes in a kinless estate."""
    ents = state["entities"]
    d = ents.get(dead, {})
    alive = lambda x: bool(x) and ents.get(x, {}).get("type") in ("npc", "pc") and ents[x].get("status", "alive") == "alive"  # noqa: E731
    heirs = sorted(k for k, e in ents.items() if e.get("heir_of") == dead and alive(k))
    partner = [x for x in [d.get("partner")] + sorted(k for k, e in ents.items() if e.get("widow_of") == dead) if alive(x)]
    kids = sorted((x for x in d.get("children") or [] if alive(x)), key=lambda x: (ents[x].get("born_day") or 0, x))
    home = d.get("home_loc")
    house = sorted(k for k, e in ents.items() if k != dead and e.get("type") == "npc" and alive(k) and home and e.get("home_loc") == home)
    watch = []
    if region is not None:
        from .watch import members
        from .world import _settlement
        watch = members(state, region, _settlement(region, home or d.get("loc") or ""))
    return next(iter(heirs + partner + kids + house + watch), None)


def estate_events(state: dict, dead: str, at: int, repayments=None, region: dict | None = None, heir: str | None = None,
                  heir_name: str | None = None, distribute: bool = True) -> tuple[list[dict], dict]:
    """D1: settle the estate of `dead` as proposals applied in order, and the account (`have(holder, key)` gives what
    each holder has after them; `fines` the cases settled; `record` the estate record or None).

    Assets: the dead's coin and goods, then their stash's (the PC's room). Liabilities, paid in this order: fines the
    watch demanded (in coin), then debts by due date (debt_ledger order: due first, then oldest), each as far as the
    estate goes, in coin first and then in goods at their base price (a unique keepsake is never sold off). A debt the
    estate cannot pay in full is closed `unpaid_by_estate` with the shortfall recorded: a fact about the estate, not a
    promise anyone broke. A debt owed to the dead passes, as what is still owed, to the executor (falling due no sooner
    than `estate.grace_days` after this); errands end `void_by_death`, other promises `unfulfillable`. With
    `distribute`, what is left passes to the executor (the PC's heir_events passes it itself). Amounts come from
    mechanics.debt_ledger over `repayments(frm, to)`, the log's debt payments."""
    from . import mechanics as M
    from .emergence import BRING_RE
    from .home import stash_id
    from .watch import members, sentence_ev
    ents = state["entities"]
    paid_back = repayments or (lambda frm, to: [])
    alive = lambda x: bool(x) and ents.get(x, {}).get("status", "alive") == "alive" and x in ents  # noqa: E731
    exe = heir or executor(state, dead, region)
    exe_name = heir_name or (ents[exe]["name"] if exe else None)
    stash = stash_id(state, dead)
    sources = [dead] + ([stash] if stash else [])
    held: dict = {}
    props: list[dict] = []
    name = ents[dead].get("name", dead)

    def have(h, k):
        return held[(h, k)] if (h, k) in held else (ents.get(h, {}).get("inventory") or {}).get(k)

    def move(frm, to, key, qty, why, summary, method):
        a, b = have(frm, key), have(to, key)
        held[(frm, key)], held[(to, key)] = a - qty, (b or 0) + qty
        props.append(M.ev("transfer", ({"item": key} if key.startswith("ITM-") else {"itype": key}) | {"qty": qty, "from": frm, "to": to, "for": why,
                                                                                                    "method": method},
                          changes=[(frm, f"inventory.{key}", "inc", a, a - qty), (to, f"inventory.{key}", "inc", b, (b or 0) + qty)],
                          participants=[(dead, "target")] + ([(to, "target")] if to != dead else []), summary=summary, visibility="private"))

    def pay(payee, owed, in_kind, method):
        need = owed
        for src in sources:
            c = min(have(src, "copper") or 0, need)
            if c > 0:
                move(src, payee, "copper", c, "estate", f"{name}'s estate pays what is owed", method)
                need -= c
        for src in sources if in_kind else ():
            for key in sorted((ents[src].get("inventory") or {})):
                price = _PRICES.get(key, 0)
                if key == "copper" or key.startswith("ITM-") or price <= 0 or need < price:
                    continue
                n = min(have(src, key) or 0, need // price)
                if n > 0:
                    move(src, payee, key, n, "estate", f"{name}'s estate pays in goods", method)
                    need -= n * price
        return owed - need

    rec = {"paid": 0, "unpaid": 0, "passed": 0, "items": [], "fines": []}
    for case, by, fine in fines_of(state, dead):                    # fines first: the watch's demand
        town = ents[case].get("town")
        payee = by if alive(by) else next(iter(members(state, region, town) if region is not None and town else []), None)
        paid = pay(payee, fine, False, "fine") if payee else 0
        e = sentence_ev(state, case, "fined" if paid == fine else "dropped", dead, town, at)
        e.pop("at", None)
        props.append(e)
        rec["paid"], rec["unpaid"], rec["fines"] = rec["paid"] + paid, rec["unpaid"] + fine - paid, rec["fines"] + [case]

    def owed_by(debtor, creditor):                                  # the one ledger, over every debt between the two
        items = [i for i in state.get("open_items", {}).values() if i.get("kind", "promise") == "promise"
                 and i.get("holder") == debtor and i.get("counterparty") == creditor and M.debt_owed(i) > 0]
        return M.debt_ledger(items, list(paid_back(debtor, creditor)))

    obs = obligations_of(state, dead)
    done = set()
    debts = [i for i in obs if i["holder"] == dead and M.debt_owed(i) > 0]
    left = {}
    for cp in sorted({i["counterparty"] for i in debts}):
        left |= owed_by(dead, cp)
    for i in sorted(debts, key=M._due_first):                       # then debts, by due date
        cp, owed = i["counterparty"], left[i["id"]]
        payee = cp if alive(cp) else (executor(state, cp, region) or cp)   # owed to the dead: to their estate's executor
        paid = pay(payee, owed, True, "repayment") if owed else 0
        props.append(M.ev("estate_close", {"item_id": i["id"], "dead": dead, "outcome": "settled" if paid == owed else "unpaid",
                                           "paid": paid, "unpaid": owed - paid},
                          participants=[(dead, "target"), (cp, "target")], salience=2, visibility="private",
                          summary=f"{name}'s estate settles a debt" if paid == owed else f"{name}'s estate cannot pay a debt in full"))
        rec["paid"], rec["unpaid"] = rec["paid"] + paid, rec["unpaid"] + owed - paid
        rec["items"].append(i["id"])
        done.add(i["id"])

    nxt = 1 + max([int(k.split("-")[1]) for k in state.get("open_items", {})] or [0])
    owed_to = [i for i in obs if i["counterparty"] == dead and M.debt_owed(i) > 0 and alive(i["holder"])]
    left = {}
    for h in sorted({i["holder"] for i in owed_to}):
        left |= owed_by(h, dead)
    for i in sorted(owed_to, key=M._due_first):                     # debts owed to the dead pass on: the debtor still owes
        h, owed = i["holder"], left[i["id"]]
        done.add(i["id"])
        if owed == 0:                                                # repaid in instalments before the death: kept
            props.append(M.ev("fulfil", {"item_id": i["id"]}, participants=[(h, "actor"), (dead, "target")],
                              summary="the debt was repaid", visibility="private"))
            continue
        if exe is None:
            props.append(M.ev("estate_close", {"item_id": i["id"], "dead": dead, "outcome": "unclaimed", "paid": 0, "unpaid": owed},
                              participants=[(dead, "target"), (h, "target")], visibility="private", salience=2,
                              summary=f"no one is left to collect what was owed to {name}"))
            rec["unclaimed"] = rec.get("unclaimed", 0) + owed
            rec["items"].append(i["id"])
            continue
        nid = f"OI-{nxt:06d}"
        nxt += 1
        due = None if i.get("due_t") is None else max(i["due_t"], at + LC["estate"]["grace_days"] * cal.MIN_PER_DAY)
        props.append(M.ev("promise", {"id": nid, "holder": h, "counterparty": exe, "wording": f"Repay {owed} copper to {exe_name}."}
                          | ({"due_t": due} if due is not None else {}), participants=[(h, "target"), (exe, "target")],
                          summary=f"a debt owed to {name} is now owed to {exe_name}", visibility="private", salience=2))
        props.append(M.ev("estate_close", {"item_id": i["id"], "dead": dead, "outcome": "passed", "to": exe, "new_item": nid},
                          participants=[(dead, "target"), (h, "target")], visibility="private", salience=2,
                          summary=f"what was owed to {name} passes to {exe_name}"))
        rec["passed"] += owed
        rec["items"].append(i["id"])

    for i in obs:                                                    # errands and other promises death ends
        if i["id"] in done or (M.debt_owed(i) > 0 and i["holder"] != dead):
            continue                                                 # a dead debtor's debt to the dead: their own estate pays it
        other = i["counterparty"] if i["holder"] == dead else i["holder"]
        out = "void" if BRING_RE.match(str(i.get("wording", ""))) else "unfulfillable"
        props.append(M.ev("estate_close", {"item_id": i["id"], "dead": dead, "outcome": out},
                          participants=[(dead, "target")] + ([(other, "target")] if other and other in ents else []), visibility="private",
                          summary="an errand ends with a death" if out == "void" else "a promise death makes impossible"))
        rec["items"].append(i["id"])

    if distribute and exe:                                           # what is left passes on (unique keepsakes stay, as in succession)
        for src in sources:
            for key in sorted(set(ents[src].get("inventory") or {}) | {k for h, k in held if h == src}):
                q = have(src, key) or 0
                if q > 0 and not key.startswith("ITM-"):
                    move(src, exe, key, q, "inheritance", f"{exe_name} inherits from {name}", "inheritance")

    record = None
    if rec["items"] or rec["fines"]:
        old = ents[dead].get("estate") or {}                        # a later settlement adds to the account
        record = ({"executor": exe} if exe else {}) | {
            "paid": old.get("paid", 0) + rec["paid"], "unpaid": old.get("unpaid", 0) + rec["unpaid"],
            "passed": old.get("passed", 0) + rec["passed"], "items": list(old.get("items", [])) + rec["items"],
            "fines": list(old.get("fines", [])) + rec["fines"]}
        if rec.get("unclaimed") or old.get("unclaimed"):
            record["unclaimed"] = old.get("unclaimed", 0) + rec.get("unclaimed", 0)
        props.append(M.ev("estate", {"dead": dead} | record, changes=[(dead, "estate", "set", ents[dead].get("estate"), record)],
                          participants=[(dead, "target")], summary=f"{name}'s estate is settled", visibility="private", salience=2))
    return props, {"have": have, "fines": set(rec["fines"]), "record": record, "executor": exe}


# ---------- vacated trades, newcomers (G7) and seeded threads that lapse (G12) ----------

def _vacancies(cx) -> list[tuple[str, str]]:
    """(trade, site) for each essential trade of the settlement's sites that no living person in it holds."""
    from .seed import ROLE_BY_SITE
    from . import region as R
    try:
        sites = R.settlement_of(cx.region, cx.town)["sites"]
    except KeyError:
        return []
    held = {cx.v["role"][k] for k in cx.folk if cx.v["status"][k] == "alive"}
    out = []
    for s in sites:
        trade = ROLE_BY_SITE.get(s["kind"])
        if trade in LC["refill"]["essential_trades"] and trade not in held and trade not in [t for t, _ in out]:
            out.append((trade, s["id"]))
    return out


def _seeded_adults(cx) -> int:
    """How many people the settlement began with: everyone recorded for it who was not born or did not arrive in play."""
    from . import region as R
    try:
        s = R.settlement_of(cx.region, cx.town)
    except KeyError:
        return 0
    sites = {x["id"] for x in s["sites"]} | {s["id"]}
    return sum(1 for e in cx.state["entities"].values() if e.get("type") == "npc" and e.get("home_loc") in sites
               and not e.get("kin_of") and not e.get("parents") and not e.get("arrived_day")
               and e.get("met_on_road") is None)          # someone met on the road was never a resident: their going leaves no gap


def _refill(cx, d, at):
    """G7. A vacated essential trade goes to an adult apprentice; and when the living adults fall below the settlement's
    seeded number, a newcomer arrives (at most one a month), taking a vacated trade first."""
    v, seed, cfg = cx.v, cx.seed, LC["refill"]
    weekly, monthly = d % cfg["every_days"] == 0, cal.date(at)["dom"] == 1
    if not (weekly or monthly):
        return
    vacant = _vacancies(cx)
    if vacant and weekly:
        pool = sorted(k for k in cx.folk if v["status"][k] == "alive" and v["role"][k] == "apprentice" and age(cx.npc(k), seed, d) >= cfg["apprentice_min_age"])
        for trade, site in vacant[:len(pool)]:
            k = pool.pop(0)
            home = (v["routine"][k] or {}).get("night") or site
            cx.life(k, "took_trade", _pin_age(cx, k) + [cx.setv("role", k, trade), cx.setv("master", k, None),
                                                       cx.setv("routine", k, {"day": site, "night": home})], at)
            cx.news("took_trade", k, None, at, {"trade": trade})
        vacant = _vacancies(cx)
    if not monthly:
        return
    adults = sum(1 for k in cx.folk if v["status"][k] == "alive" and v["role"][k] != "child")
    if adults >= _seeded_adults(cx) or _rand(seed, "newcomer", cx.town, d) >= cfg["newcomer_chance"]:
        return
    from . import scale
    from . import region as R
    nid = cx.new_id("NPC")
    trade, site = vacant[0] if vacant else (None, None)
    person = scale.newcomer(cx.state, R.settlement_of(cx.region, cx.town), seed, nid, d, trade, site, cx.culture,
                            [cx.npc(k) for k in cx.folk if v["status"][k] == "alive"], cx.factions)
    cx.raw("create_entity", {"entity": person}, [], [], at, summary=f"{person['name']} arrives", vis="local")
    cx.add_person(person)
    cx.news("newcomer", nid, None, at, {"trade": person["role"]})


def _lapse_threads(cx, d, at):
    """G12. A seeded main thread (want, regret, left behind) whose deadline passes with no progress closes as missed."""
    lp = _LAPSE
    pc = cx.pc or next((k for k, e in sorted(cx.state["entities"].items()) if e.get("type") == "pc" and e.get("status", "alive") == "alive"), None)
    for tid, t in sorted(cx.threads.items()):
        if not t.get("anchor") or t.get("stage") != "open" or t.get("clock"):
            continue
        due = t.get("deadline_t")
        if due is None:
            planted = min((p.get("planted_t", 0) for p in t.get("plants") or []), default=None)
            span = lp["regional_days" if t.get("scope") == "regional" else "personal_days"]
            due = None if planted is None else planted + span * cal.MIN_PER_DAY
        if due is None or at < due:
            continue
        cx.raw("thread_update", {"thread": tid, "stage": "missed", "note": "no one acted before the time ran out"},
               [(tid, "stage", "set", "open", "missed")], [(pc, "target")] if pc else [], at,
               summary=f"{t['name']}: it came to nothing", vis="private", salience=2)
        if t.get("scope") == "personal":                 # the PC's own want is theirs alone: the town has no talk about "What I want here"
            continue
        about = next((x for x in t.get("participants") or [] if cx.state["entities"].get(x, {}).get("type") != "pc"), tid)      # the talk is about those it touched
        cx.news("missed", about, None, at, {"text": lp["news"].format(name=t["name"])}, place=cx.town)
