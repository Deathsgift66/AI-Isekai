"""Faction strategy and politics (docs/systems/43_factions.md).

Factions are institutions with a treasury, influence per settlement, offices, laws and a standing with the PC. Once a
week of world time each faction picks one plan from a typed library (rules/factions.json). It scores the plans its
nature favours (goal weight x opportunity x (1 - risk), seeded) among those whose preconditions hold in canon.
Plans run step by step inside the same daily advance as everyone's lives (phase 40), so they also go on, and are
caught up, off-screen.

Every step announces itself before it acts. Its signal (talk at the faction's home) is made when the step starts and
its effect lands when the step ends, at least a day later. So nothing harmful ever arrives unforeshadowed.

Counters run through ordinary play:
* telling someone outside the faction what you have heard of the scheme exposes it and ends it;
* paying amends calms a faction that has turned against the PC;
* accepting an invitation makes the PC a member.

Offices are won by influence in a vote. Laws (a curfew, banned goods) are passed only through a plan step and are
enforced from that event on. The model narrates signals and visible steps; it never chooses a plan, target or effect.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path

from . import calendar as cal

ROOT = Path(__file__).resolve().parents[1]
FR = json.loads((ROOT / "rules" / "factions.json").read_text())
JOIN_RE, EXPOSE_RE = re.compile(FR["join_words"], re.I), re.compile(FR["expose_words"], re.I)
FIELDS = ("treasury", "plan", "influence", "pc_standing", "invited_pc", "last_done")


def _rand(seed, *k) -> float:
    from .world import _rand as r
    return r(seed, *k)


def defaults(f: dict, seed) -> dict:
    """A faction's state, with stable defaults for campaigns seeded before phase 43."""
    lo, hi = FR["start_treasury"]
    home_town = f.get("_town")
    return {"treasury": f["treasury"] if f.get("treasury") is not None else lo + int(_rand(seed, "treasury", f["id"]) * (hi - lo + 1)),
            "plan": f.get("plan"), "pc_standing": f.get("pc_standing") or 0, "invited_pc": f.get("invited_pc") or False,
            "last_done": f.get("last_done"),
            "influence": f.get("influence") if f.get("influence") is not None else ({home_town: FR["start_influence"]} if home_town else {})}


def members(state: dict, fid: str) -> list[str]:
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "npc" and e.get("faction") == fid and e.get("status", "alive") == "alive")


def homed(state: dict, region: dict, town: str) -> list[str]:
    from .world import _settlement
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "faction" and e.get("status", "active") == "active"
                  and _settlement(region, e.get("home_loc") or "") == town)


def rivals(state: dict, region: dict, a: str, b: str) -> bool:
    """QST-11: two factions homed in the same settlement contend for its council seat and its trade; one person cannot
    stand with both."""
    from .world import _settlement
    if a == b:
        return False
    ha = _settlement(region, state["entities"].get(a, {}).get("home_loc") or "")
    return ha is not None and ha == _settlement(region, state["entities"].get(b, {}).get("home_loc") or "")


def laws(state: dict, town: str | None, t: int) -> list[dict]:
    """Laws in force in a town at time t (never before the event that passed them)."""
    return [x for x in (state["entities"].get(town or "", {}).get("laws") or []) if x["from_t"] <= t]


def law_for(kind: str) -> dict:
    return FR["laws"].get(kind) or FR["laws"]["guild"]


def _fmt(text: str, cx, fid: str, law: dict | None = None) -> str:
    st = cx.state["entities"]
    f = st[fid]
    return text.format(faction=f["name"], home=st.get(f.get("home_loc"), {}).get("name", "their hall"),
                       town=st.get(cx.town, {}).get("name", "town"), pc=st.get(cx.pc, {}).get("name", "the stranger") if cx.pc else "the stranger",
                       law=(law or {}).get("text", ""))


def _feasible(cx, fid: str, f: dict, pid: str) -> bool:
    need = FR["plans"][pid]["needs"]
    town = cx.fac_town
    offices = town.get("offices") or {}
    if need.get("treasury", 0) > f["treasury"]:
        return False
    if "treasury_below" in need and f["treasury"] >= need["treasury_below"]:
        return False                                     # a full purse has no reason to squeeze the town again
    if "goods_sellers" in need:                          # rivals to lean on: sellers outside the faction
        from .offscreen import _sells
        if not any(_sells(cx.v["role"][k]) and cx.v["status"][k] == "alive" and cx.npc(k).get("faction") != fid
                   for k in cx.folk):
            return False
    if "no_office" in need and offices.get(need["no_office"]) == fid:
        return False
    if "office" in need:
        if offices.get(need["office"]) != fid:
            return False
        kind = cx.state["entities"][fid].get("kind", "guild")
        if any(x["id"] == law_for(kind)["id"] for x in town.get("laws") or []):
            return False
    if "pc_standing_at_most" in need and not (cx.pc and f["pc_standing"] <= need["pc_standing_at_most"]):
        return False
    if "pc_standing_at_least" in need and not (cx.pc and f["pc_standing"] >= need["pc_standing_at_least"] and not f["invited_pc"]
                                                and _pc_member(cx)[0] != fid
                                                and not (_pc_member(cx)[0] and rivals(cx.state, cx.region, _pc_member(cx)[0], fid))):
        return False                                     # no invitation to one who stands with a rival (QST-11)
    return True


def _pc_member(cx) -> tuple[str | None, int | None]:
    """The PC's faction and rank as this advance has left them (an expulsion earlier in the span counts)."""
    if "pc_member" not in cx.__dict__:
        pc = cx.state["entities"].get(cx.pc or "", {})
        cx.pc_member = (pc.get("faction"), pc.get("faction_rank"))
    return cx.pc_member


def choose(cx, fid: str, f: dict, d: int) -> str | None:
    """The plan a faction takes up this week, or None. The PC's standing comes first; then the faction's nature."""
    for pid in ("retaliate", "recruit"):
        if _feasible(cx, fid, f, pid):
            return pid
    goals = FR["kind_goals"].get(cx.state["entities"][fid].get("kind", "guild"), {})
    scored = [(w * (0.5 + 0.5 * _rand(cx.seed, "opportunity", fid, pid, d)) * 0.9, pid) for pid, w in sorted(goals.items())
              if _feasible(cx, fid, f, pid)]
    return max(scored)[1] if scored else None


def _living(cx, fid: str) -> int:
    """Living members, as this advance knows them (deaths and newcomers so far included)."""
    return sum(1 for m in members(cx.state, fid) if cx.v["status"].get(m, "alive") == "alive") + \
        sum(1 for e in cx.new_people.values() if e.get("faction") == fid and cx.v["status"].get(e["id"]) == "alive")


def dormant(cx, fid: str) -> bool:
    """A faction with no living members is only a name (XS-10, QST-08): it plans nothing, pays and spends nothing, and
    holds no seat against a challenger. It wakes if someone of it lives again (a newcomer of the faction)."""
    return (_living(cx, fid) if fid in cx.fv else len(members(cx.state, fid))) == 0


def day(cx, d: int, at: int) -> None:
    """One day of the town's factions, inside the off-screen advance."""
    first = cal.date(at)["dom"] == 1
    for fid in cx.factions:
        f = cx.fv[fid]
        if dormant(cx, fid):
            continue
        if first:
            _dues(cx, fid, f, at)
        plan = f["plan"]
        if plan:
            spec = FR["plans"][plan["id"]]
            step = spec["steps"][plan["i"]]
            if d - plan["since"] < step["days"]:
                continue
            _effect(cx, fid, f, step, at)
            if plan["i"] + 1 < len(spec["steps"]):
                _start(cx, fid, f, plan["id"], plan["i"] + 1, d, at)
            else:
                cx.faction_ev(fid, "plan_done", {"plan": None, "last_done": d}, at, note=plan["id"])
                if plan["id"] in FR["news_on_done"]:      # offices and laws already make their own news
                    cx.news("plan_done", fid, None, at, {"text": _fmt(FR["news"]["plan_done"], cx, fid)})
            continue
        if d % FR["act_every_days"] or (f["last_done"] is not None and d - f["last_done"] < FR["rest_days"]):
            continue
        pid = choose(cx, fid, f, d)
        if pid:
            _start(cx, fid, f, pid, 0, d, at)


def _dues(cx, fid: str, f: dict, at: int) -> None:
    """G10: on the first of the month each living member pays a small due, so the treasury grows within its cap."""
    n = _living(cx, fid)
    gain = min(FR["treasury_cap"], f["treasury"] + n * FR["dues_per_member_monthly"])
    if n and gain != f["treasury"]:
        cx.faction_ev(fid, "dues", {"treasury": gain}, at, note="dues")


def _start(cx, fid, f, pid, i, d, at):
    """A step begins: its cost is paid and its signal goes out as talk at the faction's home."""
    step = FR["plans"][pid]["steps"][i]
    law = law_for(cx.state["entities"][fid].get("kind", "guild")) if pid == "pass_law" else None
    sig = cx.signal(fid, pid, step["id"], _fmt(step["signal"], cx, fid, law), at)
    cx.faction_ev(fid, "plan_start" if i == 0 else "plan_step", {"plan": {"id": pid, "i": i, "since": d, "signal": sig},
                                                                  "treasury": f["treasury"] - step["cost"]}, at, note=f"{pid}:{step['id']}")


def _effect(cx, fid, f, step, at):
    from .offscreen import _sells
    eff = step["effect"]
    town = cx.town
    if eff == "squeeze":
        for k in cx.folk:
            if _sells(cx.v["role"][k]) and cx.v["status"][k] == "alive" and cx.npc(k).get("faction") != fid:
                for item in _sells(cx.v["role"][k]):
                    cx.v["inv"][k][item] = cx.v["inv"][k].get(item, 0) // 2
    elif eff == "profit":
        cx.faction_ev(fid, "profit", {"treasury": min(FR["treasury_cap"], f["treasury"] + step.get("gain", 0))}, at)
    elif eff == "influence":
        inf = dict(f["influence"])
        inf[town] = min(100, inf.get(town, 0) + step.get("influence", 0))
        cx.faction_ev(fid, "influence", {"influence": inf}, at)
    elif eff == "vote":
        mine = f["influence"].get(town, 0)
        rivals = [cx.fv[o]["influence"].get(town, 0) if o in cx.fv else (cx.state["entities"][o].get("influence") or {}).get(town, 0)
                  for o in sorted(k for k, e in cx.state["entities"].items() if e.get("type") == "faction" and k != fid)
                  if not dormant(cx, o)]                    # a faction of the dead casts no vote
        holder = (cx.fac_town.get("offices") or {}).get(step["office"])
        if holder and holder in cx.state["entities"] and dormant(cx, holder):
            holder = None                                    # nor keeps a seat: it stands open (XS-10)
        held = (cx.fv[holder]["influence"].get(town, 0) if holder in cx.fv else
                (cx.state["entities"].get(holder, {}).get("influence") or {}).get(town, 0)) if holder and holder != fid else None
        if (mine > held) if held is not None else mine >= max(rivals or [0]):     # a sitting holder keeps the seat on a tie
            offices = dict(cx.fac_town.get("offices") or {})
            offices[step["office"]] = fid
            cx.town_ev(fid, "office", {"offices": offices}, at)
            cx.news("office", fid, None, at, {"text": _fmt(FR["news"]["office"], cx, fid)})
    elif eff == "law":
        law = dict(law_for(cx.state["entities"][fid].get("kind", "guild")), by=fid, from_t=at)
        cx.town_ev(fid, "law", {"laws": list(cx.fac_town.get("laws") or []) + [law]}, at)
        cx.news("law", fid, None, at, {"text": _fmt(FR["news"]["law"], cx, fid, law)})
    elif eff == "warn" and cx.pc:
        cx.tell_pc(fid, f"word from {cx.state['entities'][fid]['name']}: {cx.state['entities'][cx.pc]['name']} should keep out of their affairs", at)
    elif eff == "shun" and cx.pc:
        for m in members(cx.state, fid):
            if cx.v["status"].get(m, "alive") == "alive":
                cx.props.append({"_relate": (m, cx.pc, "resentment", 1), "at": at})
    elif eff == "bar" and cx.pc:
        home = cx.state["entities"][fid].get("home_loc")
        bars = cx.__dict__.setdefault("pc_bars", dict(cx.state["entities"][cx.pc].get("barred") or {}))   # within one advance
        until = at + step.get("bar_days", 30) * 1440
        cx.pc_ev(fid, "bar", [(cx.pc, f"barred.{home}", "set", bars.get(home), until)], at)
        bars[home] = until
        fac, rank = _pc_member(cx)
        if fac == fid:                                   # QST-10: a faction that bars the PC from its hall puts them out
            cx.pc_ev(fid, "expel", [(cx.pc, "faction", "set", fid, None), (cx.pc, "faction_rank", "set", rank, None)], at)
            cx.pc_member = (None, None)
            cx.tell_pc(fid, f"word from {cx.state['entities'][fid]['name']}: {cx.state['entities'][cx.pc]['name']} is no longer one of them", at)
    elif eff == "invite" and cx.pc:
        cx.faction_ev(fid, "invite", {"invited_pc": True}, at)
        cx.tell_pc(fid, f"word from {cx.state['entities'][fid]['name']}: {cx.state['entities'][cx.pc]['name']} would be welcome among them", at)


# ---------- the PC's side: exposing a scheme, joining, amends, standing ----------

def active_signal(state: dict, fid: str) -> str | None:
    p = state["entities"][fid].get("plan")
    return p.get("signal") if p else None


def expose(w, npc_id: str, said: str):
    """Telling someone outside a faction what you have heard of its scheme ends the scheme."""
    from . import mechanics as M
    from .codex import faction_matcher
    st, pc = w.state, w.pc
    if not EXPOSE_RE.search(said or ""):
        return None
    listener = st["entities"][npc_id]
    for fid, f in sorted(st["entities"].items()):
        if f.get("type") != "faction" or not f.get("plan") or listener.get("faction") == fid:
            continue
        sig = active_signal(st, fid)
        held = sig and any(b["holder_id"] == pc and b["claim_id"] == sig and b["valid_to"] is None for b in st.get("beliefs", []))
        if not held or not faction_matcher(st, fid).search(said):
            continue
        d = defaults(f, w.seed)
        events = [M.ev("tell", {"speaker": pc, "listener": npc_id, "claim_id": sig, "stance_asserted": "true"}, minutes=1,
                       participants=[(pc, "actor"), (npc_id, "target")], summary="the PC exposes a scheme", visibility="local"),
                  M.ev("faction", {"faction": fid, "step": "exposed"},
                       changes=[(fid, "plan", "set", f["plan"], None), (fid, "pc_standing", "set", f.get("pc_standing"),
                                                                       d["pc_standing"] + FR["standing"]["exposed"])],
                       summary="a scheme is exposed", visibility="local")]
        for o, of in sorted(st["entities"].items()):              # rivals are pleased
            if of.get("type") == "faction" and o != fid:
                events.append(M.ev("faction", {"faction": o, "step": "standing"},
                                   changes=[(o, "pc_standing", "set", of.get("pc_standing"), defaults(of, w.seed)["pc_standing"] + FR["standing"]["rival_exposed"])],
                                   summary="a rival is pleased", visibility="private"))
        return "expose_scheme", f"listens closely: so that is what {f['name']} has been up to; word of it will get about", events
    return None


def join(w, npc_id: str, said: str):
    """Accepting a faction's invitation, said to one of its members."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    fid = st["entities"][npc_id].get("faction")
    f = st["entities"].get(fid or "", {})
    if not fid or not f.get("invited_pc") or not JOIN_RE.search(said or "") or st["entities"][pc].get("faction") == fid:
        return None
    me = st["entities"][pc]
    if (me.get("barred") or {}).get(f.get("home_loc"), -1) > w.now:    # QST-10: not while barred from its hall
        return "refuse", f"will not take in someone {f['name']} has barred from its hall", []
    cur, rank = me.get("faction"), me.get("faction_rank")
    out = []
    if cur and cur in st["entities"]:                   # QST-11: one faction at a time
        old = st["entities"][cur]
        if rivals(st, w.region, cur, fid):
            return "refuse", f"will not take one of {old['name']}'s people into {f['name']}", []
        out.append(M.ev("faction", {"faction": cur, "step": "leave"},                  # leaving costs standing with the old one
                        changes=[(pc, "faction", "set", cur, None), (pc, "faction_rank", "set", rank, None),
                                 (cur, "pc_standing", "set", old.get("pc_standing"),
                                  max(-100, defaults(old, w.seed)["pc_standing"] + FR["standing"]["deserted"]))],
                        participants=[(pc, "actor")], summary="the PC leaves a faction", visibility="local"))
        cur, rank = None, None
    d = defaults(f, w.seed)
    return "welcome", f"welcomes the PC into {f['name']}", out + [
        M.ev("faction", {"faction": fid, "step": "join"},
             changes=[(fid, "invited_pc", "set", True, False), (fid, "pc_standing", "set", f.get("pc_standing"), d["pc_standing"] + FR["standing"]["joined"]),
                      (pc, "faction", "set", cur, fid), (pc, "faction_rank", "set", rank, 1)],
             participants=[(pc, "actor"), (npc_id, "target")], summary="the PC joins a faction", visibility="local"),
        {"_relate": (npc_id, "trust", 1)}]


def amends(w, npc_id: str, qty: int) -> list[dict]:
    """Coin given to a member of a faction that has turned against the PC raises its standing (and may end a reprisal)."""
    from . import mechanics as M
    st = w.state
    fid = st["entities"][npc_id].get("faction")
    f = st["entities"].get(fid or "", {})
    if not fid or defaults(f, w.seed)["pc_standing"] >= 0:
        return []
    new = min(0, defaults(f, w.seed)["pc_standing"] + qty * FR["standing"]["amends_per_copper"])
    ch = [(fid, "pc_standing", "set", f.get("pc_standing"), new)]
    if (f.get("plan") or {}).get("id") == "retaliate" and new > FR["standing"]["retaliate_at"]:
        ch.append((fid, "plan", "set", f["plan"], None))
    return [M.ev("faction", {"faction": fid, "step": "amends"}, changes=ch, summary="amends are made", visibility="local")]


def standing_label(v: int) -> str:
    return "hostile" if v <= FR["standing"]["retaliate_at"] else "wary" if v < 0 else "well disposed" if v >= FR["standing"]["recruit_at"] \
        else "neutral" if v == 0 else "warming"
