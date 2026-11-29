"""Outcome metrics: does an adjudicated action of each major category leave a meaningful mark (batch AG3)?

Pure functions over the plain-JSON session record that `session.py` writes (this module never imports the runtime), so
every metric is unit-tested on crafted sessions. Definitions and gates: docs/proposals/meaningful_outcomes_v1.md;
thresholds and per-category effect kinds: rules/outcomes.json `harness`.

For each act the player tagged `cat:<category>:<family>`:
  adjudicated   the engine answered with a turn that is not a refusal (a roll, a sale, a hand-over, a reply)
  band          the roll's band; an act with no roll is a success when it left an effect, else a failure
  effects       events of this turn of the category's effect kinds that are the PC's own doing: the PC takes part, or
                the event follows (causes) from one that does, or it is a claim the PC learns this turn, or a commitment
                made to the PC. Bookkeeping and ambient world ticks (rules `ambient_kinds`) never count.
  failure_marks a failed act whose effects go beyond time spent
  used          a later turn holds an event that cites one of the effects (causes), names one of its ids (a claim, an
                item, an open item), uses goods it gave the PC, or in which a person whose regard it changed, or who
                made the PC a commitment, acts toward the PC (gives, tells, promises, keeps a promise)
  referenced    a later turn's engine facts (the contract the narrator gets, not its prose) name the outcome again: the
                feature in a look, the item in the pack, the person speaking to the PC in a stance the bond gave them
  reversal      an effect that silently vanished by the end: a made or gained item gone from the pack with no event that
                moved it, knowledge the PC no longer holds, an open item that no longer exists
Every rate carries a Wilson 95% interval. A proxy can fail a build; it cannot pass quality on its own.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from benchmarks.quality.metrics import _q, rate

REPO = Path(__file__).resolve().parents[2]
OUTCOME_VERSION = 1
ID_RE = re.compile(r"^(?:CLM|ITM|OI|THR)-\d{6}$")
WORD_RE = re.compile(r"[a-z]+")
STOP = frozenset("a an the and or of to in on at for with from by as is are it its this that there here you your pc".split())


def config() -> dict:
    return json.loads((REPO / "rules" / "outcomes.json").read_text())["harness"]


def gates_for(cfg: dict, cat: str) -> dict:
    g = dict(cfg["gates"]["default"])
    g.update({k: v for k, v in cfg["gates"].get(cat, {}).items() if not k.startswith("_")})
    return g


def _ids(x) -> set[str]:
    """Every canon id (claim, item, open item, thread) in a payload, at any depth."""
    if isinstance(x, str):
        return {x} if ID_RE.match(x) else set()
    if isinstance(x, dict):
        return set().union(*[_ids(v) for v in x.values()]) if x else set()
    if isinstance(x, list):
        return set().union(*[_ids(v) for v in x]) if x else set()
    return set()


def _parts(e: dict) -> dict[str, str]:
    return {p[0]: p[1] for p in e.get("participants", [])}


def _band(t: dict) -> str | None:
    return next(((e.get("pl") or {}).get("band") for e in t["events"] if e["kind"] == "roll"), None)


def _mine(e: dict, pc: str, codes: set[str], learned: set[str]) -> bool:
    """Is this event the PC's own doing (or done to the PC because of it) rather than the world ticking on?"""
    pl = e.get("pl") or {}
    if pc in _parts(e) or pc in (pl.get("entity"), pl.get("from"), pl.get("to"), pl.get("b"), pl.get("a"), pl.get("listener")):
        return True
    if e["kind"] == "promise" and pl.get("counterparty") == pc:
        return True
    if e["kind"] == "claim" and pl.get("id") in learned:
        return True
    if e["kind"] == "create_entity" and pc in ((pl.get("entity") or {}).get("made_by"), (pl.get("entity") or {}).get("owner")):
        return True
    return bool(set(e.get("causes") or []) & codes)


def _etype(e: dict, pc: str) -> str:
    pl, k = e.get("pl") or {}, e["kind"]
    if k == "claim":
        return f"claim:{pl.get('kind', '?')}"
    if k == "learn":
        return f"learn:{pl.get('route', '?')}"
    if k == "make":
        return "make:item" if pl.get("item") else "make:goods"
    if k == "create_entity":
        return f"create:{(pl.get('entity') or {}).get('type', '?')}"
    if k == "promise":
        return "promise:by_pc" if pl.get("holder") == pc else "promise:to_pc"
    if k == "transfer":
        return f"transfer:{'in' if pl.get('to') == pc else 'out'}:{'item' if pl.get('item') or str(pl.get('itype', '')).startswith('ITM-') else 'goods'}"
    if k == "relate":
        return f"relate:{pl.get('axis', '?')}{'+' if (pl.get('delta') or 0) > 0 else '-'}"
    return k


def _label_words(text: str) -> set[str]:
    return {w for w in WORD_RE.findall((text or "").lower()) if w not in STOP and len(w) > 2}


def _handles(effects: list[dict], pc: str) -> dict:
    """What later play could use or mention of these effects."""
    h = {"codes": set(), "ids": set(), "goods": set(), "npcs": set(), "labels": [], "items": set(), "claims": set(), "promises": set(),
         "trust_npcs": set(), "atoms": set(), "cids": set()}
    for e in effects:
        pl, k = e.get("pl") or {}, e["kind"]
        if e.get("code"):
            h["codes"].add(e["code"])
        if k == "claim" and pl.get("id"):
            h["ids"].add(pl["id"])
            st = str(pl.get("feature") or pl.get("statement") or "").split(": ", 1)[-1]
            if st:
                h["labels"].append(st)
        if k in ("learn", "tell") and pl.get("claim_id"):
            h["ids"].add(pl["claim_id"])
            if (pl.get("entity") == pc or pl.get("listener") == pc):
                h["claims"].add(pl["claim_id"])
        if k == "make":
            if pl.get("item"):
                h["ids"].add(pl["item"])
                h["items"].add(pl["item"])
            elif pl.get("itype"):
                h["goods"].add(pl["itype"])
        if k == "create_entity":
            ent = pl.get("entity") or {}
            if ent.get("id"):
                h["ids"].add(ent["id"])
            if ent.get("name"):
                h["labels"].append(ent["name"])
        if k == "promise" and pl.get("id"):
            h["ids"].add(pl["id"])
            h["promises"].add(pl["id"])
            if pl.get("holder") and pl.get("holder") != pc:
                h["npcs"].add(pl["holder"])
        if k == "transfer" and pl.get("to") == pc:
            key = pl.get("item") or pl.get("itype")
            if key and ID_RE.match(str(key)):
                h["ids"].add(key)
                h["items"].add(key)
            elif key and key not in ("copper", "silver", "gold"):
                h["goods"].add(key)
        if k == "transfer" and pl.get("from") == pc and pl.get("to") not in (None, pc):
            h["npcs"].add(pl["to"])
        if k == "discover" and pl.get("itype") not in (None, "copper"):
            h["goods"].add(pl["itype"])
        if k == "relate" and pl.get("b") == pc:
            h["npcs"].add(pl["a"])
            if pl.get("axis") == "trust":
                h["trust_npcs"].add(pl["a"])
        if k == "condition" and pl.get("atom"):
            h["atoms"].add(pl["atom"])
        if k == "condition" and pl.get("cid") and pl.get("entity") == pc:
            h["cids"].add(pl["cid"])
    return h


def _used(u: dict, h: dict, pc: str, cfg: dict) -> str | None:
    """How later turn `u` uses what the act left, or None."""
    mine = {e["code"] for e in u["events"] if e.get("code") and _parts(e).get(pc) == "actor"}
    for e in u["events"]:
        if set(e.get("causes") or []) & h["codes"]:
            return "cause"
        if e["kind"] == "condition" and (e.get("pl") or {}).get("cid") in h["cids"]:
            return "id"                              # the injury it left is tended, worsens, heals or scars
        if e["kind"] == "roll":
            pl = e.get("pl") or {}
            if {m.get("src_code") for m in pl.get("mods") or [] if isinstance(m, dict)} & h["atoms"]:
                return "cause"                       # an injury it left weighs on a later attempt (the roll's audited modifier)
            if h["trust_npcs"] & set(u.get("targets") or []) and re.search(r"\b(?:trusted|distrusted)\b", str(pl.get("check", ""))):
                return "bond"                        # the trust it moved changes the odds of a later attempt on that person
        if _ids(e.get("pl")) & h["ids"]:
            return "id"
        pl = e.get("pl") or {}
        if h["goods"] and ((e["kind"] == "consume" and pl.get("entity") == pc and pl.get("itype") in h["goods"]) or
                           (e["kind"] == "transfer" and pl.get("from") == pc and pl.get("itype") in h["goods"])):
            return "goods"
        if h["npcs"] and e["kind"] in cfg["bond_reference_kinds"] and not (set(e.get("causes") or []) & mine):
            parts = _parts(e)                        # their own doing, not a reply inside the PC's own act this turn
            actor = next((x for x, r in parts.items() if r == "actor"), pl.get("speaker") or pl.get("holder") or pl.get("from"))
            toward = pc in (pl.get("to"), pl.get("listener"), pl.get("counterparty")) or parts.get(pc) == "target"
            if actor in h["npcs"] and actor != pc and toward:
                return "bond"
    return None


def _referenced(u: dict, h: dict) -> bool:
    """The engine's own facts in later turn `u` show the outcome again: its label (a feature, an item), or a person whose
    regard it changed acting in a stance or with a bond phrase (rules harness.bond_phrases) the bond gave them."""
    facts = " ".join(u.get("facts") or []).lower()
    if facts:
        for lab in h["labels"]:
            words = _label_words(lab)
            if lab.lower() in facts or (len(words) >= 3 and len(words & _label_words(facts)) >= max(3, (2 * len(words)) // 3)):
                return True
        for f in (u.get("facts") or []):
            low = f.lower()
            if any(p in low for p in h.get("bond_phrases", ())) and any(n and n in low for n in h.get("npc_words", ())):
                return True
    return any(spk in h["npcs"] and stance for spk, _act, stance in (u.get("speech") or []))


def _later_moved(turns: list[dict], idx: int, key: str, pc: str) -> bool:
    """A later event took `key` out of the PC's pack (given, sold, stolen, used, stored)."""
    for u in turns[idx + 1:]:
        for e in u["events"]:
            pl = e.get("pl") or {}
            if e["kind"] in ("transfer", "consume") and (pl.get("item") == key or pl.get("itype") == key) and pc in (pl.get("from"), pl.get("entity")):
                return True
    return False


def analyse(sess: dict, cfg: dict | None = None) -> list[dict]:
    """One row per category act in the session."""
    cfg = cfg or config()
    pc, turns = sess["pc"], sess["turns"]
    ambient = set(cfg["ambient_kinds"])
    final = sess.get("final") or {}
    rows = []
    for idx, t in enumerate(turns):
        tag = t.get("tag", "")
        if not tag.startswith("cat:"):
            continue
        _, cat, fam = (tag.split(":") + ["", ""])[:3]
        kinds = set(cfg["categories"].get(cat, {}).get("effect_kinds", [])) - ambient
        roll = _band(t)
        # misread: the player meant an attempt of a referee family, and the engine took the line as something else (talk);
        # unresolved: an open attempt only the offline placeholder answered. Neither is an adjudication of this category:
        # both are counted and listed, and belong to interpretation (AG-1) and the referee model (paid, not run).
        misread = fam in cfg["attempt_families"] and roll is None and t["result"] == "turn" and not t["refused"]
        unresolved = bool(t.get("unresolved"))
        adjudicated = t["result"] == "turn" and not t["refused"] and not misread and not unresolved
        codes = {e["code"] for e in t["events"] if e.get("code") and pc in _parts(e)}
        learned = {(e.get("pl") or {}).get("claim_id") for e in t["events"] if e["kind"] in ("learn", "tell")}
        effects = [e for e in t["events"] if e["kind"] in kinds and _mine(e, pc, codes, learned)] if adjudicated else []
        band = roll or ("success" if effects else "failure")
        marks = [e for e in effects if e["kind"] != "time_pass"]
        h = _handles(effects, pc)
        ents = sess.get("entities") or {}
        h["npc_words"] = [x.lower() for n in h["npcs"] for x in (ents.get(n, {}).get("name"), ents.get(n, {}).get("role")) if x]
        h["bond_phrases"] = [v.lower() for k, v in cfg.get("bond_phrases", {}).items() if not k.startswith("_")]
        first_used = first_ref = None
        if effects:
            for j in range(idx + 1, len(turns)):
                if first_used is None and _used(turns[j], h, pc, cfg):
                    first_used = j
                if first_ref is None and _referenced(turns[j], h):
                    first_ref = j
                if first_used is not None and first_ref is not None:
                    break
        firsts = [x for x in (first_used, first_ref) if x is not None]
        gone = []
        for key in h["items"]:                       # gained into the pack, and gone at the end with no event that moved it
            if final and not (final.get("inventory") or {}).get(key) and not _later_moved(turns, idx, key, pc):
                gone.append(key)
        gone += [c for c in h["claims"] if final and c not in (final.get("beliefs") or [])]
        gone += [p for p in h["promises"] if final and p not in (final.get("open_items") or {})]
        rows.append({"i": idx, "category": cat, "family": fam, "input": t["input"], "adjudicated": adjudicated, "band": band,
                     "misread": misread, "unresolved": unresolved,
                     "rolled": roll is not None, "effects": len(effects), "types": sorted({_etype(e, pc) for e in effects}),
                     "failure_marked": bool(marks), "used": first_used is not None, "referenced": first_ref is not None,
                     "used_how": _used(turns[first_used], h, pc, cfg) if first_used is not None else None,
                     "turns_to_first": (min(firsts) - idx) if firsts else None, "reversed": sorted(gone),
                     "observable_now": _referenced(t, h) or any(b in ("change", "npc", "consequence", "arrive") for b in t.get("beats", []))})
    return rows


def summarise(rows: list[dict], cat: str, cfg: dict | None = None) -> dict:
    """The category's measures and its gate verdicts over pooled rows."""
    cfg = cfg or config()
    g = gates_for(cfg, cat)
    mine = [r for r in rows if r["category"] == cat]
    adj = [r for r in mine if r["adjudicated"]]
    eff = [r for r in adj if r["effects"]]
    fails = [r for r in adj if r["band"] == "failure"]
    types = sorted({x for r in eff for x in r["types"]})
    out = {"attempted": len(mine), "adjudicated": rate(len(adj), len(mine)), "effect_rate": rate(len(eff), len(adj)),
           "misread": sum(r["misread"] for r in mine), "unresolved": sum(r["unresolved"] for r in mine),
           "failure_marks": rate(sum(r["failure_marked"] for r in fails), len(fails)),
           "used_or_referenced": rate(sum(r["used"] or r["referenced"] for r in eff), len(eff)),
           "used": rate(sum(r["used"] for r in eff), len(eff)), "referenced": rate(sum(r["referenced"] for r in eff), len(eff)),
           "observable_now": rate(sum(r["observable_now"] for r in eff), len(eff)),
           "distinct_types": len(types), "types": types,
           "reversal": rate(sum(bool(r["reversed"]) for r in eff), len(eff)),
           "median_turns_to_first": _q([r["turns_to_first"] for r in eff if r["turns_to_first"] is not None], 0.5),
           "bands": {b: sum(1 for r in adj if r["band"] == b) for b in ("success", "partial", "failure")},
           "used_how": {k: sum(1 for r in eff if r["used_how"] == k) for k in ("cause", "id", "goods", "bond")},
           "by_family": {f: rate(sum(1 for r in adj if r["family"] == f and r["effects"]), sum(1 for r in adj if r["family"] == f))
                         for f in sorted({r["family"] for r in mine})}}
    out["gates"] = verdicts(out, g)
    out["status"] = g.get("status") or ("pass" if out["gates"] and all(v["pass"] for v in out["gates"].values()) else "fail")
    return out


def verdicts(m: dict, g: dict) -> dict:
    """Each gate: the measured value, the threshold, and pass or fail. A rate needs its point estimate at or above `min`
    and its Wilson 95% lower bound at or above `lb_min`; too few adjudicated acts fails the sample gate."""
    if g.get("status") == "pending":
        return {}
    out = {"sample": {"value": m["adjudicated"]["k"], "threshold": f">= {g['min_adjudicated']}", "pass": m["adjudicated"]["k"] >= g["min_adjudicated"]}}
    for key in ("effect_rate", "failure_marks", "used_or_referenced", "used"):
        th = g.get(key)
        if th is None:
            continue
        r = m[key]
        ok = r["rate"] is not None and r["rate"] >= th["min"] and (th.get("lb_min") is None or r["wilson95"][0] >= th["lb_min"])
        out[key] = {"value": r, "threshold": f">= {th['min']}" + (f" (lower bound >= {th['lb_min']})" if th.get("lb_min") is not None else ""), "pass": ok}
    out["distinct_types"] = {"value": m["distinct_types"], "threshold": f">= {g['distinct_types']}", "pass": m["distinct_types"] >= g["distinct_types"]}
    rv = m["reversal"]
    out["reversal"] = {"value": rv, "threshold": f"<= {g['reversal']['max']}", "pass": (rv["rate"] or 0.0) <= g["reversal"]["max"]}
    mt = m["median_turns_to_first"]
    out["median_turns_to_first"] = {"value": mt, "threshold": f"<= {g['median_turns_to_first']['max']}",
                                    "pass": mt is not None and mt <= g["median_turns_to_first"]["max"]}
    return out
