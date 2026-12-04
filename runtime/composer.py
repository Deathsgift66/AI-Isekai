"""Event composer, slice 1 (owner direction: events grown from world state, not drawn from a fixed table; quiet stretches are
real; rules/composer.json, off by default). Offline and deterministic: no model call, no global random. `pick` is the road's
draw (same shape as `encounters.draw`: a kind or None); `scene` makes the events for it. The six road kinds of
rules/encounters.json stay as plans, so behaviour is a superset; three grounded plans (stranded, rumour_made_flesh,
want_meets_pc) are composed only when their ingredient exists in canon (emergence.need_of with a real, unforbidden source;
a claim consequence.talk_here reports). Code owns truth: the engine picks and validates, nothing here asks a model.

History lives in canon, not in scene metadata (that is written by turn.py): each composed person carries
`composed: {plan, key, motif, turn, source}` on the create_entity event, so replay and `history(w)` agree by construction.
Plans that leave no person (wolves) leave no trace, so repetition control does not see them (slice 2: scene meta)."""
from __future__ import annotations

import hashlib
import json
import random
from pathlib import Path

CFG = json.loads((Path(__file__).resolve().parents[1] / "rules" / "composer.json").read_text())


def enabled() -> bool:
    return bool(CFG.get("enabled"))


# ---------- ingredients (three sources only) ----------

def _town_npcs(w, town: str) -> list[str]:
    from . import emergence as EM
    return sorted(e["id"] for e in w.state["entities"].values()
                  if e.get("type") == "npc" and e.get("status", "alive") == "alive" and EM._town_of(w.state, e.get("loc")) == town)


def _real_sources(w, itype: str, qty: int, exclude: str) -> list[str]:
    """The need's sources, re-checked here: alive, stocked, and not forbidden to sell by a law in force where they stand."""
    from . import emergence as EM
    st, t = w.state, w.now
    return [s for s in EM._sources(st, itype, qty, exclude, t)
            if s in st["entities"] and not EM._forbidden(st, st["entities"][s], itype, t)]


def ingredients(w, origin: str, town: str) -> dict:
    """{needs: [{npc, role, need, source_role}], claims: [{key, text}], terrain}: need_of for the people of the destination
    town, what is said of the PC there (talk_here), and the town's terrain. Nothing else is read."""
    from . import emergence as EM, consequence as CQ
    needs = []
    for nid in _town_npcs(w, town):
        n = EM.need_of(w.state, nid, w.now)
        if not n:
            continue
        src = _real_sources(w, n["itype"], n["qty"], nid)
        if not src:
            continue
        needs.append({"npc": nid, "role": w.ent(nid).get("role") or "neighbour", "need": n | {"sources": src},
                      "source_role": w.ent(src[0]).get("role") or "trader"})
        if len(needs) >= CFG["max_ingredients"]:
            break
    claims = [{"key": hashlib.sha256(s.encode()).hexdigest()[:10], "text": s}
              for s in CQ.talk_here(w.state, w.region, w.pc, town, CFG["max_ingredients"])]
    return {"needs": needs, "claims": claims, "terrain": (w.ent(town) or {}).get("terrain")}


# ---------- history and repetition ----------

def history(w) -> list[dict]:
    """Composed events so far, oldest first: the `composed` marker canon keeps on the people they made, and any rows in
    `w.composed_meta` (the same {plan, key, motif, turn} kept in scene metadata beside `hooks`/`offered`, for plans that make
    nobody; turn.py does not write them yet, so today a wolf pack leaves no trace)."""
    rows = [dict(e["composed"], npc=e["id"]) for e in w.state["entities"].values() if isinstance(e.get("composed"), dict)]
    rows += [dict(r, npc="") for r in getattr(w, "composed_meta", None) or []]
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: (r["turn"], r["key"], r["npc"])):
        if (r["turn"], r["key"]) not in seen:             # one event may have made several people
            seen.add((r["turn"], r["key"]))
            out.append(r)
    return out


def _blocked(hist: list[dict], turn: int, ptype: str, key: str) -> bool:
    c, rep = CFG["history"], CFG["repetition"]
    if any(h["key"] == key and turn - h["turn"] < c["cooldown_turns"] for h in hist):
        return True
    recent = hist[-rep["window_events"]:]
    return sum(1 for h in recent if h["plan"] == ptype) >= rep["plan_cap"]


def _weight(hist: list[dict], turn: int, ptype: str, motif: str, base: float) -> float:
    rep = CFG["repetition"]
    in_win = [h for h in hist if turn - h["turn"] < CFG["history"]["motif_window_turns"]]
    wt = base * rep["motif_penalty"] ** sum(1 for h in in_win if h["motif"] == motif)
    run = 0
    for h in reversed(hist):
        if h["plan"] != ptype:
            break
        run += 1
    return wt * rep["run_penalty"] ** run


# ---------- quiet ----------

def tension_now(w) -> float:
    from . import affect as AFF
    return AFF.tension(w.state, [p["id"] for p in w.present()], w.pc, w.now)


def interrupt_pending(w) -> bool:
    from . import pacing as PACE
    return PACE.open_due_count(w.state, w.pc, w.now) > 0


def quiet_p(since: int, tension: float, interrupt: bool) -> float:
    """Chance this journey is let pass quietly. 0 while tension is at the peak or something due presses; otherwise high just
    after an event and falling to 0 as scenes pass without one (`since` = scenes since the last composed event)."""
    from . import pacing as PACE
    q = CFG["quiet"]
    if interrupt or tension >= PACE.PC_["peak_tension"]:
        return 0.0
    return round(q["max_quiet"] * (1 - min(1.0, max(0, since) / q["ramp_scenes"])), 6)


def since_last(w, hist: list[dict] | None = None) -> int:
    hist = history(w) if hist is None else hist
    return w.turn - hist[-1]["turn"] if hist else CFG["quiet"]["never_seen_since"]


# ---------- compose ----------

def _candidates(w, origin: str, town: str, hist: list[dict]) -> list[dict]:
    """Every plan open to this journey, each {type, key, motif, weight, ing}, grounded ones only on a real ingredient."""
    from . import encounters as ENC
    lvl, terrain = ENC._lvl(w), (w.ent(town) or {}).get("terrain")
    out = []
    for k, s in sorted(ENC.EN["kinds"].items()):
        if lvl in s["levels"] and (not s.get("terrain") or terrain in s["terrain"]):
            out.append({"type": k, "key": f"{k}@{town}", "motif": CFG["motif_of"][k], "base": s["weight"] * CFG["kind_scale"].get(k, 1.0), "ing": None})
    ing = ingredients(w, origin, town)
    p = CFG["plans"]
    for n in ing["needs"]:
        itype = n["need"]["itype"]
        out.append({"type": "stranded", "key": f"stranded:{itype}@{town}", "motif": p["stranded"]["motif"], "base": p["stranded"]["weight"],
                    "ing": {"item": itype.replace("_", " "), "source": n["source_role"]}})
        out.append({"type": "want_meets_pc", "key": f"want:{n['npc']}:{itype}", "motif": p["want_meets_pc"]["motif"], "base": p["want_meets_pc"]["weight"],
                    "ing": {"item": itype.replace("_", " "), "role": n["role"], "npc": n["npc"]}})
    for c in ing["claims"]:
        out.append({"type": "rumour_made_flesh", "key": f"rumour:{c['key']}", "motif": p["rumour_made_flesh"]["motif"], "base": p["rumour_made_flesh"]["weight"],
                    "ing": {"claim": c["text"]}})
    seen, uniq = set(), []
    for c in out:                                          # two people short of the same good make one `stranded` plan
        if c["key"] not in seen:
            seen.add(c["key"])
            uniq.append(c)
    return [c | {"weight": _weight(hist, w.turn, c["type"], c["motif"], c["base"])} for c in uniq
            if not _blocked(hist, w.turn, c["type"], c["key"])]


def compose(w, origin: str, town: str) -> dict | None:
    """The plan this journey's road brings, or None (a quiet road). Deterministic: the seed, the turn and the route."""
    from . import encounters as ENC
    rng = random.Random(f"{w.seed}:compose:{w.turn}:{origin}:{town}")
    hist = history(w)
    q = quiet_p(since_last(w, hist), tension_now(w), interrupt_pending(w))
    if rng.random() >= ENC.EN["chance"][ENC._lvl(w)] * (1 - q):
        return None
    cands = _candidates(w, origin, town, hist)
    total = sum(c["weight"] for c in cands)
    if not cands or total <= 0:
        return None
    x = rng.random() * total
    for c in cands:
        x -= c["weight"]
        if x < 0:
            return c
    return cands[-1]


def pick(w, origin: str, town: str) -> str | None:
    """The kind of scene that stops this journey, or None: the same shape as encounters.draw."""
    c = compose(w, origin, town)
    return c["type"] if c else None


# ---------- scene ----------

def meta_row(plan: dict, turn: int) -> dict:
    """What a scene's metadata should keep of a composed event (read back by `history` through `w.composed_meta`)."""
    return {"plan": plan["type"], "key": plan["key"], "motif": plan["motif"], "turn": turn, "source": "seeded"}


def _mark(events: list[dict], plan: dict, turn: int) -> None:
    for e in events:
        ent = (e.get("payload") or {}).get("entity")
        if e["kind"] == "create_entity" and isinstance(ent, dict) and ent.get("type") == "npc":
            ent["composed"] = meta_row(plan, turn)


def scene(w, kind: str, origin: str, town: str, minutes: int) -> tuple[list[dict], str]:
    """(events, fact) for `kind`: a road kind through encounters.scene, a grounded plan built here. Composed people are marked."""
    from . import effects as FX, encounters as ENC
    plan = next((c for c in _candidates(w, origin, town, history(w)) if c["type"] == kind), None) if kind in CFG["plans"] or kind in ENC.EN["kinds"] else None
    if plan is None:                                       # a kind the composer did not offer (a caller's own): the road's own scene
        return ENC.scene(w, kind, origin, town, minutes)
    chosen = compose(w, origin, town)                      # same inputs as pick: the very plan it chose, if it chose this kind
    if chosen and chosen["type"] == kind:
        plan = chosen
    if kind in ENC.EN["kinds"]:
        events, fact = ENC.scene(w, kind, origin, town, minutes)
        _mark(events, plan, w.turn)
        return events, fact
    spec = CFG["plans"][kind]
    rng = random.Random(f"{w.seed}:compose-people:{w.turn}:{origin}:{town}")
    nxt = [1 + max([int(k.split("-")[1]) for k in w.state["entities"] if k.startswith("NPC-")] or [0])]

    def ids():                                             # the same id helper as encounters.scene
        nxt[0] += 1
        return f"NPC-{nxt[0] - 1:06d}"
    p = spec["people"]
    party = [ENC._person(w, rng, ids, p["role"], p, town, w.now + minutes) for _ in range(rng.randint(*p["count"]))]
    events = [FX.met_on_road(w.state, n, f"met on the road: {n['role']}") | {"_engine": "encounter"} for n in party]
    _mark(events, plan, w.turn)
    fact = spec["fact"].format(town=(w.ent(town) or {}).get("name", "the town"), **plan["ing"])
    return events, fact
