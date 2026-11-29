"""Meaningful outcomes: an adjudicated attempt leaves a typed, persistent mark (batch AG3; docs/proposals/meaningful_outcomes_v1.md).

The referee rolls the band and its family's grammar proposal says what the band does in words; for the families below that
used to end in time spent and a sentence, this router adds what the band changes in canon, as typed effects compiled by the
effect core (`effects.compile`: schema, canon, causality, prerequisite, authority, conservation, budget, then the
authorisation ledger). Nothing here writes canon or builds an event: an effect the core refuses leaves the referee's own
outcome standing, said honestly.

  search   a find at the place (a hiding spot, a cache, a way through), held as a true claim; a known cache yields goods
           within the place's find budget; a watched failure leaves suspicion
  climb    a way across the roofs or a high perch; a failure is the referee's fall
  sneak    what someone present knows, overheard (from a known hiding place, cited), else a hiding place found
  flee     away along a known way (cited), else to another place nearby; a failure is a stumble
  craft    a made thing with a quality, materials and a budgeted value (carried things into the pack, built things stay);
           a failure leaves a botched piece and, for edged or hot work, a cut or a burn
  persuade a price or a good turn the other binds themself to, or what they know told; failure is the referee's lost respect
  work     paid for the help on success, goodwill on a partial, lost respect when the work goes badly
  perform  more of the room warms to a good performance; one listener to a passable one

The PC's own state changes only through the core and the ledger (D7), and a commitment binds the NPC who makes it, never
the PC (AG-1). Read side: `discount_for` and `favour_due` (trade and autonomy use what persuasion bound).
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from . import effects as FXC
from . import mechanics as M

OC = json.loads((Path(__file__).resolve().parents[1] / "rules" / "outcomes.json").read_text())["runtime"]
_WORN = re.compile(r"\b(?:" + "|".join(OC["worn_words"]) + r")\s+")
_STOPS = r"from|with|out|for|of|on|into|onto|in|at|to|using|as|by|against|near|beside|behind|under|over|along|so|and|then|while"


def _verb(text: str, fam: str) -> str | None:
    """The family's own verb the player used (the matched alternative of the family's pattern in referee.json)."""
    from . import referee as RF
    rx = next((r for f, r in RF.FAMILIES if f["name"] == fam), None)
    m = rx.search(text) if rx else None
    return m.group(1).lower() if m else None


def object_phrase(text: str, verb: str) -> tuple[str, str] | None:
    """(determiner, noun phrase) of what the verb is done to: "carve a small figure from wood" -> ("a", "small figure")."""
    m = re.search(rf"\b{re.escape(verb)}\w*\s+(?:(?:myself|me|yourself|ourselves|us|him|her|them)\s+)?(a|an|the|my|some|this|that|your)\s+((?:[a-z'-]+\s+){{0,2}}?[a-z'-]+)(?=\s+(?:{_STOPS})\b|\s*[.,!?;]|\s*$)",
                  text.lower())
    return (m.group(1), m.group(2)) if m else None


def _an(phrase: str) -> str:
    return ("an " if phrase[:1] in "aeiou" else "a ") + phrase


def _who(w: M.World, eid: str) -> str:
    """The person as the PC knows them; by their role when their name shares a word with the PC's (kin share a family
    name, and the narration's agency check reads the PC's name as 'you')."""
    name = M.display_name(w.ent(eid), w.met(eid))
    pc_words = set(re.findall(r"[A-Za-z']{2,}", w.ent(w.pc).get("name", "")))
    if pc_words & set(re.findall(r"[A-Za-z']{2,}", name)) and w.ent(eid).get("role"):
        return f"the {w.ent(eid)['role']}"
    return name


BOND_PHRASES = {k: v for k, v in json.loads((Path(__file__).resolve().parents[1] / "rules" / "outcomes.json").read_text())["harness"]["bond_phrases"].items()
                if not k.startswith("_")}


def _who_b(w: M.World, eid: str) -> str:
    return _who(w, eid)


def bond_note(w: M.World, eid: str) -> str | None:
    """How the person stands with the PC when it is more than acquaintance, as a clause the beat ends on: what the player
    did before shows in how they act now ("...; the stallholder has grown fond by now"). Its own clause, never an
    appositive: the agency check reads a subjectless clause after a comma as the PC acting."""
    from . import relationships as REL
    ax = REL.axes(w.state, eid, w.pc)
    phrase = BOND_PHRASES.get(REL.stage(w.state, eid, w.pc)) or (BOND_PHRASES["fond"] if ax["affection"] >= 1 else
                                                                  BOND_PHRASES["distrust"] if ax["trust"] <= -1 else
                                                                  BOND_PHRASES["cool"] if ax["respect"] <= -1 else None)
    return f"{_who(w, eid)} {phrase}" if phrase else None


def _beat(fact: str, kind: str = "change", speaker: str | None = None) -> dict:
    return {"kind": kind, "fact": fact, "speaker": speaker}


# ---------- what a place holds ----------

def feature_table(w: M.World, loc: dict, family: str) -> dict:
    return OC["features"]["high"] if family == "climb" else OC["features"].get(loc.get("kind", ""), OC["features"]["default"])


def next_feature(w: M.World, loc: dict, family: str) -> dict | None:
    """The next thing this kind of search, climb or creeping turns up here, in the family's order, that the PC does not
    know of yet: {use, text, to}. A way through names another public place of the same settlement, chosen from the seed."""
    from . import region as R
    known = {FXC.feature_use(c) for _cid, c in FXC.known_features(w.state, w.pc, loc["id"])}
    table = feature_table(w, loc, family)
    for use in OC["find_order"].get(family, []):
        if use in known or use not in table:
            continue
        entry = table[use]
        text = entry["text"] if isinstance(entry, dict) else entry
        to = None
        if use in FXC.ROUTE_USES:
            try:
                sites = [s for s in R.settlement_of(w.region, loc["id"])["sites"] if s["id"] != loc["id"] and s["id"] in w.state["entities"]
                         and s.get("access", "public") == "public"]
            except KeyError:
                sites = []
            if not sites:
                continue
            dest = random.Random(f"{w.seed}:feature:{loc['id']}:{family}").choice(sorted(sites, key=lambda s: s["id"]))
            to = dest["id"]
            text = text.format(to=w.state["entities"][to]["name"])
        return {"use": use, "text": text, "to": to}
    return None


def cache_itype(w: M.World, claim: dict) -> str:
    loc = w.state["entities"].get(claim.get("about"), {})
    entry = OC["features"].get(loc.get("kind", ""), OC["features"]["default"]).get("cache") or OC["features"]["default"]["cache"]
    return entry["itype"]


def _feature_fx(w: M.World, f: dict, why: str) -> dict:
    fx = {"fx": "place.feature", "at": w.here()["id"], "use": f["use"], "text": f["text"], "cause": why}
    return fx | ({"to": f["to"]} if f["to"] else {})


def routes_from(w: M.World, loc: str) -> list[tuple[str, str]]:
    """(claim id, the other end) of every way the PC knows that starts or ends here."""
    out = []
    for cid, c in sorted(w.state.get("claims", {}).items()):
        if FXC.feature_use(c) not in FXC.ROUTE_USES or not FXC._held(w.state, w.pc, cid):
            continue
        to = (c.get("ids") or {}).get("to")
        if c.get("about") == loc and to:
            out.append((cid, to))
        elif to == loc and c.get("about"):
            out.append((cid, c["about"]))
    return out


def _overheard(w: M.World, partial: bool) -> tuple[str, str] | None:
    """(claim id, holder) of the newest thing someone present holds that the PC does not: talk worth overhearing. Never
    talk about the PC, and on a partial only what is already common talk (public or local)."""
    present = {p["id"] for p in w.present()}
    if not present:
        return None
    claims = w.state.get("claims", {})
    seen = set()
    for b in reversed(w.state.get("beliefs", [])):
        cid = b["claim_id"]
        if b["holder_id"] not in present or b["valid_to"] is not None or b.get("stance") == "false" or cid in seen:
            continue
        seen.add(cid)
        c = claims.get(cid)
        if not c or c.get("about") == w.pc or FXC._held(w.state, w.pc, cid) or (partial and c.get("sensitivity") not in ("public", "local")):
            continue
        if c.get("sensitivity") == "secret" and partial:
            continue
        return cid, b["holder_id"]
    return None


def _gist(w: M.World, cid: str) -> str:
    """What a claim is about, for a beat: who or what it concerns, not its sentence. The narration validators read a
    retold sentence as the PC's own doings or sums ("their hands", "5 copper"), so the content stays in canon (the PC now
    holds the claim: recall, the codex) and the beat names its subject."""
    c = w.state["claims"][cid]
    about = w.state["entities"].get(c.get("about") or "", {})
    if about.get("type") == "npc":
        return f"talk about {M.display_name(about, w.met(about['id']))}"
    return f"talk about {about['name']}" if about.get("name") else "talk of local matters"


def _told(w: M.World, npc: str, partial: bool) -> str | None:
    return tellable(w.state, npc, w.pc, partial)


def tellable(state: dict, npc: str, pc: str, partial: bool = False) -> str | None:
    """The newest thing `npc` holds, not about the PC or themself, that the PC does not, and that they would tell: never
    a secret, and on a partial only common talk."""
    claims = state.get("claims", {})
    for b in reversed(state.get("beliefs", [])):
        if b["holder_id"] != npc or b["valid_to"] is not None or b.get("stance") == "false":
            continue
        c = claims.get(b["claim_id"])
        if not c or c.get("about") in (pc, npc) or c.get("sensitivity") == "secret" or FXC._held(state, pc, b["claim_id"]):
            continue
        if partial and c.get("sensitivity") not in ("public", "local"):
            continue
        return b["claim_id"]
    return None


# ---------- the families ----------

def _search(w, it, res, out, band):
    here = w.here()
    legacy = any(e.get("kind") in ("discover", "learn") for e in out.events)      # the referee's own find (coin, a clue) stands
    if band == "failure":
        watcher = next(iter(sorted(p["id"] for p in w.present())), None)
        if watcher is None:
            return None
        return [({"fx": "relation", "npc": watcher, "axis": "trust", "delta": -1, "cause": "seen poking about"},
                 _beat(f"the search turns up nothing, and {_who_b(w, watcher)} watches the PC poking about with open suspicion", "consequence", watcher)),
                (_seen(w, watcher, "poking about"), None)], True
    f = next_feature(w, here, "search")
    if f:
        return [(_feature_fx(w, f, "a search"), _beat(f"the search turns up {f['text']}"))], not legacy
    cache = next(((cid, c) for cid, c in FXC.known_features(w.state, w.pc, here["id"]) if FXC.feature_use(c) == "cache"), None)
    if cache and not legacy:
        itype, qty = cache_itype(w, cache[1]), OC["gather_qty"][band]
        what = cache[1]["statement"].split(": ", 1)[-1]
        return [({"fx": "resource.gather", "at": here["id"], "itype": itype, "qty": qty, "claim_id": cache[0], "cause": "a known cache"},
                 _beat(f"back at {what}: {qty} {itype if qty == 1 else itype + 's'} gathered"))], True
    return None


def _climb(w, it, res, out, band):
    if band == "failure":
        return None                                                    # the referee's fall: a bruise, an injury
    from . import things as T
    here = w.here()
    way = T.passage(w.state, here, it.text, T.scene(w))             # out by a window (phase 45): it leads outside, into the lanes
    outside = w.state["entities"].get(here.get("parent") or "")
    if way and outside:
        return exit_pairs(w, way, band), True
    f = next_feature(w, w.here(), "climb")
    if not f:
        return None
    return [(_feature_fx(w, f, "a climb"), _beat(f"from up there the PC makes out {f['text']}"))], False


def exit_pairs(w: M.World, way: str, band: str) -> list:
    """Out by a window (phase 45): it leads outside, into the lanes. Held shut it is no way out; a partial is a bad landing;
    a failure goes nowhere and bruises."""
    from . import things as T
    here = w.here()
    outside = w.state["entities"].get(here.get("parent") or "")
    t, _new = T.resolve(w.state, here, way, T.scene(w))
    if not t or not outside:
        return []
    if (t.get("state") or {}).get("held"):
        return [({"fx": "time.pass", "minutes": 1, "cause": f"trying {t['name']}"},
                 _beat(f"{t['name']} is held shut and will not open; there is no way out by it until what holds it comes out", "consequence"))]
    if band == "failure":
        return [({"fx": "hazard", "entity": w.pc, "amount": 1, "kind": "fall", "cause": "a slip at the sill"},
                 _beat(f"the PC slips at {t['name']} and falls back into the room, bruised", "consequence"))]
    move = {"fx": "move", "entity": w.pc, "to": outside["id"], "through": way, "cause": f"out through {t['name']}"}
    if band == "success":
        return [(move, _beat(f"the PC is out through {t['name']} and down into the lanes of {outside['name']}"))]
    return [(move, _beat(f"the PC is out through {t['name']}, with a bad landing in the lane outside, in {outside['name']}")),
            ({"fx": "hazard", "entity": w.pc, "amount": 1, "kind": "fall", "cause": "a bad landing"}, None)]


def _seen(w: M.World, by: str, doing: str) -> dict:
    """What someone who caught the PC at it will say about it: local talk, held by them, that travels (world.spread)."""
    return {"fx": "knowledge.witnessed", "by": by, "cause": f"seen {doing}",
            "text": f"{w.ent(w.pc)['name']} was seen {doing} at {w.here()['name']}, where they had no business"}


def _sneak(w, it, res, out, band):
    if band == "failure":                              # the referee's suspicion stands; the one who noticed talks about it
        watcher = next((e["_relate"][0] for e in out.events if "_relate" in e), None)
        return ([(_seen(w, watcher, "sneaking about"), None)], False) if watcher else None
    here = w.here()["id"]
    hide = next((cid for cid, c in FXC.known_features(w.state, w.pc, here) if FXC.feature_use(c) in FXC.HIDE_USES), None)
    heard = _overheard(w, band == "partial")
    if heard:
        cid, who = heard
        what = M.display_name(w.ent(who), w.met(who))
        fx = {"fx": "knowledge.overhear", "claim_id": cid, "from": who, "cause": "eavesdropping"} | ({"via": hide} if hide else {})
        return [(fx, _beat(f"unnoticed{' from a known hiding place' if hide else ''}, {what} can be overheard: {_gist(w, cid)}", "observe"))], True
    f = next_feature(w, w.here(), "sneak")
    if f:
        return [(_feature_fx(w, f, "keeping out of sight"), _beat(f"keeping out of sight, the PC finds {f['text']}", "observe"))], True
    return None


def _flee(w, it, res, out, band):
    from . import region as R
    here = w.here()["id"]
    if band == "failure":
        return [({"fx": "hazard", "entity": w.pc, "amount": 1, "kind": "fall", "cause": "running blind"},
                 _beat("the uneven ground trips the PC up before the run gets far, and the fall hurts", "consequence"))], True
    from . import consistency as CON
    ways = [(cid, to) for cid, to in routes_from(w, here) if to in w.state["entities"]
            and CON.entry(w.state, w.pc, w.state["entities"][to] | {"id": to}, w.now + 10, flags=getattr(w, "difficulty", None))[0]]
    if ways:
        cid, to = ways[0]
        how = w.state["claims"][cid]["statement"].split(": ", 1)[-1]
        return [({"fx": "move", "entity": w.pc, "to": to, "via": cid, "cause": "a known way out"},
                 _beat(f"a way out the PC knows: {how}; it comes out at {w.ent(to)['name']}"))], True
    from . import consistency as CON
    try:
        sites = sorted((s for s in R.settlement_of(w.region, here)["sites"] if s["id"] != here and s.get("access", "public") == "public"
                        and s["id"] in w.state["entities"]), key=lambda s: s["id"])
    except KeyError:
        sites = []
    sites = [s for s in sites if CON.entry(w.state, w.pc, w.state["entities"][s["id"]] | {"id": s["id"]}, w.now + 10,
                                       flags=getattr(w, "difficulty", None))[0]]
    parent = w.here().get("parent")                    # only somewhere the PC can get into now (a market shut at night is no
    if not sites and parent in w.state["entities"] and parent != here:   # refuge); with nowhere open, out into the streets
        sites = [{"id": parent}]
    if not sites:
        return None
    to = random.Random(f"{w.seed}:flee:{w.turn}").choice(sites)["id"]
    seen = "; someone sees which way" if band == "partial" and w.present() else ""
    return [({"fx": "move", "entity": w.pc, "to": to, "cause": "getting away"},
             _beat(f"a clean getaway{seen}; the run ends at {w.ent(to)['name']}"))], True


def _craft(w, it, res, out, band):
    verb = _verb(it.text, "craft") or "craft"
    spec = OC["crafts"].get(verb) or OC["crafts"]["craft"]
    obj = object_phrase(it.text, verb)
    from . import recipes as RCP
    bare = None if obj else RCP.bare_product(it.text, verb)
    det, noun = obj if obj else ("a", bare)
    carried = spec.get("carried", True) and det not in ("the", "this", "that")
    base = _WORN.sub("", noun) if noun else None
    named = RCP._recipe(verb, base) if base else None
    if named and named.get("as"):                       # "a loaf of bread", not "a bread"
        base = named["as"]
    quality = OC["quality"][band]
    if base is None:
        name = spec["default"]
    elif band == "failure":
        name = _an(f"botched {base}")
    elif spec["made"]:
        name = ("the " if not carried else "a ") + f"{spec['made']} {base}" if det != "my" else f"your {spec['made']} {base}"
    else:
        name = _an(base) if det != "my" else f"your {base}"
    if band == "failure" and base is None:
        name = "a botched " + spec["default"].split(" ", 1)[1]
    from . import recipes as RCP                        # what it needs is real goods, used up (rules/recipes.json, economy step 2)
    rp = RCP.plan(w, it.text)
    if rp["needs"] is None:                             # lacking since the referee checked: the work never starts, nothing is claimed
        why = rp["why"] or "nothing to work with"
        out.beats = [M.Beat("b1", "refusal", f"the work cannot start: {why}", RF_plain(f"it cannot be done: {why}"))]
        out.stop = "b1"
        return None
    inputs = dict(rp["needs"])
    used = " and ".join(k.replace("_", " ") for k in inputs) or None
    if rp.get("repair"):                                 # the same thing mended (thing.repair): its id, maker and history kept
        from . import things as T
        t = w.state["entities"][rp["repair"]]
        cond = t.get("condition", "intact")
        to = T.ORDER[max(0, T.ORDER.index(cond) - (1 if band == "partial" or cond == "damaged" else 2))] if band != "failure" else cond
        if band == "failure":
            if RCP._profile(w).get("keep_on_failure"):
                return [], True
            fx = {"fx": "time.pass", "minutes": 1, "cause": f"the PC's {verb}ing"}
            return [(fx, _beat(f"the mending goes wrong; {t['name']} is still {cond}", "consequence"))], True
        fx = {"fx": "thing.repair", "thing": t["id"], "to": to, "inputs": inputs, "cause": f"the PC's {verb}ing"}
        return [(fx, _beat(f"{t['name']} is mended{', using up the ' + used if used else ''}: it is {to} now"))], True
    from . import referee as RF
    fam_min = next((f["minutes"] for f, _r in RF.FAMILIES if f["name"] == "craft"), 60)
    tool = _tool_for(w, spec)
    make = {"fx": "item.make", "name": name, "kind": rp["kind"] or spec["kind"], "quality": quality, "inputs": inputs,
            "labour_minutes": fam_min, "value_max": rp["value_max"] or spec["value_max"], "helps": spec.get("helps", []), "carried": carried,
            "place_tags": (rp["place_tags"] or spec.get("place_tags", [])) if RCP._profile(w)["workplace"] else [],   # Easy: work anywhere
            "cause": f"the PC's {verb}ing"} | ({"tool_item": tool} if tool else {})
    where = ("and the PC keeps it" if carried else "and it stays where it was made") + \
        (f"; {w.state['entities'][tool]['name']} made earlier is a help" if tool and band != "failure" else "")
    if band == "failure" and RCP._profile(w).get("keep_on_failure") and inputs:   # Easy: a failure costs the time, not the goods
        return [], True
    if band == "failure":
        plan = [(make, _beat(f"the work goes wrong{', the ' + used + ' wasted' if used else ''}; all there is to show for it is {name}", "consequence"))]
        if spec.get("risk"):
            plan.append(({"fx": "hazard", "entity": w.pc, "amount": 1, "kind": spec["risk"], "cause": "the work went wrong"},
                         _beat(f"the work leaves the PC with a {'cut' if spec['risk'] == 'cut' else 'burn'} for the trouble", "consequence")))
        return plan, True
    word = "well" if band == "success" else "serviceably, nothing more"
    return [(make, _beat(f"the work comes out {word}: {name}{', using up the ' + used if used else ''}, {where}"))], True


def _tool_for(w: M.World, spec: dict) -> str | None:
    """Something the PC made earlier that helps with this work: of a kind the work can use, not botched, carried or
    standing here. The newest first."""
    inv = w.ent(w.pc).get("inventory") or {}
    here = w.here()["id"]
    cands = [k for k, e in w.state["entities"].items() if e.get("type") == "item" and e.get("made_by") == w.pc
             and e.get("kind") in spec.get("tool_kinds", []) and e.get("quality") != "botched" and ((inv.get(k) or 0) > 0 or e.get("loc") == here)]
    return max(cands) if cands else None


def _keep_favour(w: M.World, npc: str) -> tuple[dict, dict] | None:
    """A good turn `npc` promised the PC on an earlier turn, kept now that the PC comes to them: (effect, beat)."""
    from . import autonomy as AUT
    for item in favours_due(w.state, w.pc, w.now):
        if item["holder"] != npc or not AUT.promised_before(w.state, item, w.now):
            continue
        inv = w.ent(npc).get("inventory") or {}
        for itype, qty in [x for x in OC["gift_goods"] if x[0] != "copper"]:   # goods, never coin
            if isinstance(inv.get(itype), int) and inv[itype] >= qty:
                return ({"fx": "commitment.keep", "item_id": item["id"], "itype": itype, "qty": qty, "cause": "a promise kept"},
                        _beat(f"{_who_b(w, npc)} remembers the good turn owed and presses {qty} {itype} on the PC", "npc", npc))
    return None


def _persuade(w, it, res, out, band):
    tid = res.proposal.get("target")
    if band == "failure" or not tid or tid not in {p["id"] for p in w.present()}:
        return None                                                    # the referee's lost respect
    npc = w.ent(tid)
    who = _who_b(w, tid)
    aim = OC["persuade_aims"].get(_verb(it.text, "persuade") or "", "favour")
    from .world import ECON
    if aim == "price" and not set(ECON["role_sells"].get(npc.get("role") or "", [])) & set(ECON["stock_goods"]):
        aim = "favour"                                                  # nothing to sell: a price becomes a good turn
    if aim == "information":
        cid = _told(w, tid, band == "partial")
        if cid:
            return [({"fx": "knowledge.tell", "claim_id": cid, "from": tid, "cause": "won over"},
                     _beat(f"{who} warms to the PC and lets something slip: {_gist(w, cid)}", "npc", tid))], True
        aim = "favour"
    terms = "discount" if aim == "price" else "favour"
    T = OC["commitments"][terms]
    t = T[band]
    pc_name = w.ent(w.pc)["name"]
    wording = T["wording"].format(pc=pc_name, off=t.get("off", 0), days=t["days"])
    when = "in the next few days" if t["days"] > 1 else "today"       # no sums in the words: the promise holds the terms
    say = (f"agrees to let the PC have the next thing bought from them a little cheaper, if it is {when}"
           if terms == "discount" else f"promises to do the PC a good turn {'soon' if t['days'] > 1 else 'today, if they can'}")
    return [({"fx": "commitment", "npc": tid, "terms": terms, "wording": wording, "due_minutes": t["days"] * 1440, "cause": "won over"},
             _beat(f"{who} {'is won over and ' if band == 'success' else 'half-agrees and '}{say}", "npc", tid))], True


def _work(w, it, res, out, band):
    tid = res.proposal.get("target")
    if not tid or tid not in {p["id"] for p in w.present()}:
        return None
    who = _who_b(w, tid)
    if band == "failure":
        return [({"fx": "relation", "npc": tid, "axis": "respect", "delta": -1, "cause": "the work went badly"},
                 _beat(f"{who} lets the PC try, but the help goes badly; better to do it alone, by the look of it", "npc", tid))], True
    W = OC["wage"]
    purse = (w.ent(tid).get("inventory") or {}).get("copper", 0)
    pay = W[band] if isinstance(purse, int) and purse >= W["min_purse"] else 0
    plan = []
    if pay:
        plan.append(({"fx": "transfer", "from": tid, "to": w.pc, "itype": "copper", "qty": pay, "for": "work", "cause": "wages"},
                     _beat(f"{who} {'is glad of the help and ' if band == 'success' else 'lets the PC help a little and '}pays the PC a little coin for it", "npc", tid)))
    elif band == "success":                                            # nothing to pay with: they owe the PC one
        T = OC["commitments"]["favour"]
        plan.append(({"fx": "commitment", "npc": tid, "terms": "favour", "wording": T["wording"].format(pc=w.ent(w.pc)["name"], days=T["success"]["days"]),
                      "due_minutes": T["success"]["days"] * 1440, "cause": "help that could not be paid"},
                     _beat(f"{who} cannot pay for the help, and says they owe the PC a good turn for it", "npc", tid)))
    if band == "partial":
        plan.append(({"fx": "relation", "npc": tid, "axis": "affection", "delta": 1, "cause": "a helping hand"},
                     _beat(f"{who} is glad of the hand" if not pay else "", "npc", tid)))
    if band == "success":                                              # D9: help well given builds trust (daily cap applies)
        plan.append(({"fx": "relation", "npc": tid, "axis": "trust", "delta": 1, "cause": "help well given"}, None))
    return (plan, False) if plan else None


def _perform(w, it, res, out, band):
    if band == "failure":
        return None
    listeners = sorted(p["id"] for p in w.present())
    warmed = {(e.get("_relate") or (None,))[0] for e in out.events}
    rest = [x for x in listeners if x not in warmed]
    if not rest:
        return None
    x = rest[0]
    return [({"fx": "relation", "npc": x, "axis": "affection", "delta": 1, "cause": "a good performance" if band == "success" else "a passable one"},
             _beat(f"{_who_b(w, x)} {'stops to listen and smiles at the end' if band == 'partial' else 'is taken with it too'}", "npc", x))], False


def thing_fx(w: M.World, plan: dict, band: str) -> list[tuple[dict, dict | None]]:
    """The typed effects and beats of a plan on things (things.plan) for a rolled band (creative compiler M1). Success does
    the deed; a partial does it poorly (a splintered part, a loose hold); a failure changes nothing. Whoever is there sees
    damage done to what is not the PC's, and its owner thinks the less of them."""
    from . import things as T
    op, st = plan["op"], w.state
    if op == "exit":
        return exit_pairs(w, plan["thing"], band)
    if op == "take":                                    # picking up what lies loose is not a matter of luck
        e = st["entities"].get(plan["thing"]) or {}
        return [({"fx": "thing.take", "thing": plan["thing"], "cause": f"the PC's deed: {plan['evidence']}"[:80]},
                 _beat(f"the PC picks up {e.get('name', 'it')}"))]
    t, _new = T.resolve(st, w.here(), plan["thing"], T.scene(w))
    if t is None:
        return []
    if t.get("kind") == "part":                         # a part in hand, broken as itself: nothing else is touched
        cause = f"the PC's deed: {plan['evidence']}"[:80]
        if band == "failure" or t.get("condition") == "broken":
            return [({"fx": "time.pass", "minutes": 1, "cause": cause}, _beat(
                f"{t['name']} is broken already" if t.get("condition") == "broken" else f"{t['name']} bends but does not break", "consequence"))]
        to = "broken" if band == "success" or t.get("condition") == "damaged" else "damaged"
        return [({"fx": "thing.damage", "thing": plan["thing"], "to": to, "cause": cause},
                 _beat(f"{t['name']} in the PC's hands {'snaps; it is broken and will hold nothing now' if to == 'broken' else 'cracks but holds together'}"))]
    name, cause = t["name"], f"the PC's deed: {plan['evidence']}"[:80]
    tool = (st["entities"].get(plan.get("with")) or {}).get("name", "it")
    if band == "failure":
        why = {"detach": f"{name} holds; nothing comes away", "secure": f"{tool} will not bite, and {name} is as free as before",
               "release": f"{tool} is jammed fast and does not shift", "damage": f"{name} takes it without a mark"}[op]
        return [({"fx": "time.pass", "minutes": 1, "cause": cause}, _beat(why, "consequence"))]
    part = plan.get("part")
    if op == "detach":
        spec = T.CLASSES[t["class"]]["parts"][part]
        left = (t.get("parts") or {}).get(part, 0) - 1
        stands = f"{name} is left with {T.count_word(max(left, 0))} {part}{'' if left == 1 else 's'}" + (" and will not stand" if left < spec["stands_on"] else "")
        how, mark = ("comes away cleanly", "") if band == "success" else ("tears loose", ", splintered at the break")
        fx = {"fx": "thing.detach", "thing": plan["thing"], "part": part, "quality": T.TH["part_quality"][band], "cause": cause}
        beat = _beat(f"{_an(part)} {how} from {name}{mark}, and the PC has {spec['name']} in hand; {stands}")
    elif op == "secure":
        hold = T.TH["hold"][band]
        use = T.TH["use_words"].get(plan["use"], "held shut")
        fx = {"fx": "thing.secure", "thing": plan["thing"], "with": plan["with"], "use": plan["use"], "hold": hold, "cause": cause}
        beat = _beat(f"{tool} goes in tight: {name} is {use} and will not open" if hold == "fast" else
                     f"{tool} is set in place, but poorly: {name} is only loosely {use} and a hard push would shift it")
    elif op == "release":
        fx = {"fx": "thing.release", "thing": plan["thing"], "with": plan["with"], "cause": cause}
        beat = _beat(f"{tool} comes free and is in the PC's hand again; {name} is no longer held")
    else:
        to = "broken" if band == "success" and t.get("condition", "intact") != "intact" or band == "success" and not T.CLASSES[t["class"]]["parts"] else "damaged"
        if T.ORDER.index(to) <= T.ORDER.index(t.get("condition", "intact")):   # no worse than it was: nothing done, nothing seen
            return [({"fx": "time.pass", "minutes": 1, "cause": cause}, _beat(f"{name} is {t.get('condition')} already and takes no further harm", "consequence"))]
        fx = {"fx": "thing.damage", "thing": plan["thing"], "to": to, "cause": cause}
        beat = _beat(f"{name} is left {to}")
    pairs = [(fx, beat)]
    owner = t.get("owner") or T.keeper(st, w.here()["id"])
    present = [p["id"] for p in w.present()]
    if op in ("detach", "damage") and owner != w.pc and present:
        by = owner if owner in present else present[0]
        did = f"breaking {_an(part)} off {name}" if op == "detach" else f"breaking {name}"
        pairs.append(({"fx": "knowledge.witnessed", "by": by, "cause": f"seen {did}"[:80],
                       "text": f"{w.ent(w.pc)['name']} was seen {did} at {w.here()['name']}"}, None))
        if owner in present:
            pairs.append(({"fx": "relation", "npc": owner, "axis": "respect", "delta": -1, "cause": f"seen {did}"[:80]},
                          _beat(f"{_who(w, owner)} sees what was done to {name} and is not pleased", "consequence", speaker=owner)))
    return pairs


def _manipulate(w, it, res, out, band):
    plan = (res.proposal or {}).get("plan")
    pairs = thing_fx(w, plan, band) if plan else []
    return (pairs, True) if pairs else None


ROUTES = {"manipulate": _manipulate, "search": _search, "climb": _climb, "sneak": _sneak, "flee": _flee, "craft": _craft, "persuade": _persuade,
          "work": _work, "perform": _perform}


def route(w: M.World, it, res, out: M.Outcome) -> None:
    """Add the typed effects of this adjudicated attempt to `out` (events and the beats that show them). Only a grammar
    family's rolled band whose effects the referee did not drop is routed; what the core refuses is not added, and if the
    main effect is refused the turn says why instead of claiming it."""
    fam, band = (res.proposal or {}).get("family"), res.band
    if not band or res.dropped or res.source != "grammar" or fam not in ROUTES:
        return
    plan = ROUTES[fam](w, it, res, out, band)
    tid = (res.proposal or {}).get("target")
    kept = _keep_favour(w, tid) if fam in ("work", "perform", "persuade") and band != "failure" and tid in {p["id"] for p in w.present()} else None
    if not plan and not kept:
        return
    pairs, replace = plan or ([], False)
    pairs = list(pairs) + ([kept] if kept else [])
    ctx = {"attempt": True, "family": fam, "roll": "roll", "verb": "attempt", "confirmed": bool(getattr(w, "confirmed", False)),
           "band": band, "target": tid}              # the referee's own adjudication: what the core grounds wages, lifts and failure on
    comp = FXC.compile(w, [fx for fx, _b in pairs], ctx)
    if replace and pairs and pairs[0][0].get("through") and 0 not in comp.accepted:
        comp.accepted, comp.events = [], []              # the way out was refused: no landing without the leaving
    if fam == "manipulate" and 0 not in comp.accepted:   # the deed itself was refused: nobody saw it done, nobody minds
        comp.accepted, comp.events = [], []
    if not comp.accepted:
        if replace and comp.findings and comp.findings[0].index == 0 and comp.findings[0].check in ("prerequisite", "authority", "conservation", "budget"):
            out.beats = [M.Beat("b1", "observe", f"the attempt comes to nothing: {comp.findings[0].reason}", RF_plain(f"it comes to nothing: {comp.findings[0].reason}"))]
            out.stop = "b1"
        return
    out.events = list(out.events) + [e for e in comp.events if e.get("kind") != "time_pass"]
    shown = [(b, b["fact"] + (f"; {note}" if b.get("speaker") and (note := bond_note(w, b["speaker"])) else ""))
             for i, (_fx, b) in enumerate(pairs) if i in comp.accepted and b and b.get("fact")]
    beats = [M.Beat("", b["kind"], fact, RF_plain(fact), speaker=b.get("speaker"),
                    anchors=[_who(w, b["speaker"]), w.ent(b["speaker"]).get("pronoun", "")] if b.get("speaker") else [])
             for b, fact in shown]
    if not beats:
        return
    out.beats = (beats if replace else list(out.beats) + beats)
    for n, b in enumerate(out.beats, 1):
        b.id = f"b{n}"
    out.stop = out.beats[-1].id
    out.novelty = dict(out.novelty or {}, state_changes=sum(1 for e in out.events if e.get("changes")))


def RF_plain(fact: str) -> str:
    from .referee import plainify
    return plainify(fact)


# ---------- read side: what persuasion bound, for trade and the world ----------

def _open_by(state: dict, npc: str, pc: str, terms: str) -> list[dict]:
    T = OC["commitments"][terms]["wording"]
    rx = re.compile("^" + re.escape(T).replace(r"\{pc\}", ".+?").replace(r"\{off\}", r"(?P<off>\d+)").replace(r"\{days\}", r"\d+") + "$")
    out = []
    for i in sorted(state.get("open_items", {}).values(), key=lambda i: i["id"]):
        if i.get("kind") == "promise" and i.get("status") == "open" and i.get("holder") == npc and i.get("counterparty") == pc:
            m = rx.match(i.get("wording", ""))
            if m:
                out.append(i | {"off": int(m.groupdict().get("off") or 0)})
    return out


def _head_named(name: str, low: str) -> bool:
    """The line names the thing's head noun ("hoop" of "a barrel hoop", "leg" of "the leg of a table"), not only a word it
    shares with something else: "the barrel stave" is not the barrel hoop."""
    words = re.findall(r"[a-z]+", re.split(r"\b(?:of|that|which|who|whose|with|from|for|in|on|to)\b|,", name.lower())[0])  # P0-2: "a cracked phone that will not wake" is a phone
    return bool(words) and re.search(rf"\b{re.escape(words[-1])}(?:s|es)?\b", low) is not None


def carried_item(w: M.World, text: str) -> str | None:
    """The single thing the PC carries that the words name: a word of its name (four letters or more) in the line."""
    low = text.lower()
    inv = w.ent(w.pc).get("inventory") or {}
    for iid in sorted(k for k, q in inv.items() if k.startswith("ITM-") and q):
        name = (w.state["entities"].get(iid) or {}).get("name", "")
        words = [x for x in re.findall(r"[a-z]{4,}", name.lower()) if x not in ("with", "that", "your", "from", "made")]
        if words and _head_named(name, low) and any(re.search(rf"\b{re.escape(x)}s?\b", low) for x in words):
            return iid
    return None


def offered_item(w: M.World, text: str) -> str | None:
    """The single carried thing a sale names: the one whose name the words fit best (most of its words in the line). Two
    different things that fit equally well are not guessed between (None: the buyer sees nothing definite offered)."""
    low = text.lower()
    inv = w.ent(w.pc).get("inventory") or {}
    scored = []
    for iid in sorted(k for k, q in inv.items() if k.startswith("ITM-") and q):
        name = (w.state["entities"].get(iid) or {}).get("name", "")
        words = [x for x in re.findall(r"[a-z]{4,}", name.lower()) if x not in ("with", "that", "your", "from", "made")]
        hits = sum(1 for x in words if re.search(rf"\b{re.escape(x)}s?\b", low))
        if hits and _head_named(name, low):
            scored.append((hits, name, iid))
    if not scored:
        return None
    best = max(h for h, _n, _i in scored)
    top = [(n, i) for h, n, i in scored if h == best]
    return top[0][1] if len({n for n, _i in top}) == 1 else None


def give_item(w: M.World, it) -> M.Outcome | None:
    """Handing over a single thing the PC carries (a made thing, a keepsake): it changes hands as itself, and a thing
    given for nothing is a gift (relationships.bond_triggers)."""
    iid = carried_item(w, it.text)
    npc_id = it.targets[0] if it.targets else None
    if not iid or npc_id not in {p["id"] for p in w.present()}:
        return None
    e = FXC.hand_item(w.state, w.pc, npc_id, iid, w.ent(w.pc)["loc"], method="gift")
    if e is None:
        return None
    name, thing = _who(w, npc_id), w.state["entities"][iid]["name"]
    b = M.Beat("b1", "npc", f"{name} receives {thing} from the PC and reacts in character (one short reaction, may speak one line)",
               f"{M.cap(name)} takes {thing}.", anchors=[M.short_ref(w.ent(npc_id), w.met(npc_id)), w.ent(npc_id).get("pronoun", "")], speaker=npc_id)
    b.speech = {"speaker": npc_id, "act": "acknowledge", "say": f"acknowledges {thing}", "max_words": 12}
    return M.Outcome("give", [e], [b], "b1", M.second_person(it.text), minutes=1, novelty={"state_changes": 1})


def price_breaks(w: M.World, seller: str, d) -> None:
    """Trade remembers (AG3). An accepted sale (`d`, psychology.decide) is made cheaper by a price the seller promised the
    PC (a won haggle, kept now and closed) or else by the seller's trust (earned by custom, help or a kept word): one
    break, not both. The payment cites what made it cheaper, and the words name the price actually paid. Never below one
    copper. A good turn the seller owes is thrown in with the sale."""
    from . import relationships as REL
    from .world import ECON
    pay = next((e for e in d.events if e.get("kind") == "transfer" and e["payload"].get("from") == w.pc
                and e["payload"].get("itype") == "copper" and e["payload"].get("for")), None)
    if pay is None or d.item not in ECON["stock_goods"]:   # goods from stock are bargained over; a meal or a room has its price
        return
    price, off, causes, extra = pay["payload"]["qty"], 0, [], []
    promise = discount_for(w.state, seller, w.pc, w.now)
    if promise:
        off += promise["off"]
        code = FXC.event_code(w.state, promise.get("event_seq"))
        causes += [code] if code else []
        extra.append(M.ev("fulfil", {"item_id": promise["id"]}, participants=[(seller, "actor"), (w.pc, "target")],
                          summary="a promised price is kept", loc=w.ent(w.pc)["loc"], salience=2))
    rel = w.state.get("relationships", {}).get(f"{seller}|{w.pc}") or {}
    if not promise and REL.axes(w.state, seller, w.pc)["trust"] >= OC["regular"]["trust_at"]:   # one break, never both
        seqs = [r[1] for r in (rel.get("reasons") or {}).get("trust", [])]
        code = FXC.event_code(w.state, max(seqs)) if seqs else None
        if code:
            off += OC["regular"]["off"]
            causes.append(code)
    from . import autonomy as AUT
    fav = next((i for i in favours_due(w.state, w.pc, w.now) if i["holder"] == seller and AUT.promised_before(w.state, i, w.now)), None)
    if fav:                                            # a good turn owed: thrown in with the sale (never the coin or the goods sold)
        inv = w.ent(seller).get("inventory") or {}
        goods = [(g, q) for g, q in OC["gift_goods"] if g not in ("copper", d.item) and isinstance(inv.get(g), int) and inv[g] >= q]
        kept = FXC.follow_through(w.state, seller, w.pc, fav["id"], goods[:1], w.ent(w.pc)["loc"], flags=getattr(w, "difficulty", None)) if goods else []
        if kept:
            code = FXC.event_code(w.state, fav.get("event_seq"))
            for e in kept:
                if code:
                    e["causes"] = [code]
            d.events = list(d.events) + kept
            d.say += f", and throws in {goods[0][1]} {goods[0][0]} for the good turn owed"
    new = max(1, price - off)
    if new == price:
        return
    for c in pay["changes"]:
        c["after"] = (c["before"] or 0) + (new if c["entity"] == seller else -new)
    pay["payload"]["qty"] = new
    pay["summary"] = pay["summary"].replace(f"{price} copper", f"{new} copper")
    pay["causes"] = causes
    d.events = list(d.events) + extra
    d.say = d.say.replace(f"for {price} copper", f"for {new} copper") + (", as promised" if promise else ", a price for someone they trust")


def discount_for(state: dict, seller: str, pc: str, now: int) -> dict | None:
    """The price promise `seller` made the PC that is still good: {id, code, off}, or None."""
    for i in _open_by(state, seller, pc, "discount"):
        if i.get("due_t") is None or now <= i["due_t"]:
            return i
    return None


def favours_due(state: dict, pc: str, now: int) -> list[dict]:
    """Good turns people promised the PC, still within their time."""
    out = []
    for npc in sorted({i.get("holder") for i in state.get("open_items", {}).values() if i.get("counterparty") == pc and i.get("holder") != pc}):
        out += [i for i in _open_by(state, npc, pc, "favour") if i.get("due_t") is None or now <= i["due_t"]]
    return out
