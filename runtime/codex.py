"""The Codex: the player character's own encyclopedia of people and places (docs/systems/31_codex.md).

Three layers are kept apart, as everywhere in this engine. The *world* knows what is true (canon state and
claims). Each *NPC* knows what they perceived or were told (beliefs, observations). The *player character*
knows only what they witnessed, were told, overheard, or suspect. The Codex is a projection of the third layer
alone: every line carries how and when the character learned it, nothing is shown that the character could not
know, and nothing is refreshed behind their back. A friend's cat can die while the player is away; the Codex
still says she has a cat named Ash until someone tells them.

This module also makes the people and animals that characters mention real. A detail such as "a black cat named
Ash" or "a brother in Nodenwick" becomes a world entity linked to its owner, so it can live, be met, and die
off-screen, and the owner can grieve it and share the news.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

from . import region as R

ROOT = Path(__file__).resolve().parents[1]
CX = json.loads((ROOT / "rules" / "codex.json").read_text())


def day(t: int) -> int:
    return t // 1440 + 1


# ---------- dependants: mentioned beings become world entities ----------

def kin_group(key: str) -> str | None:
    return CX["kin"]["groups"].get(key)


def _names(e: dict) -> list[str]:
    return [w.lower() for w in (e.get("name", "") + " " + (e.get("short") or "")).split() if len(w) > 2]


def canon_kin(state: dict, owner_id: str, key: str) -> list[str]:
    """The canon people who are this NPC's kin by this relation: a recorded relative (kin_of/relation), and by the
    lifecourse links the owner's parents, children and siblings (a shared parent), the word's gender picking among them."""
    ents, owner = state["entities"], state["entities"].get(owner_id, {})
    grp = kin_group(key)
    ids = [k for k, e in sorted(ents.items()) if e.get("kin_of") == owner_id and kin_group(e.get("relation", "")) == grp and e.get("type") == "npc"]
    if grp == "parent":
        ids += list(owner.get("parents") or [])
    elif grp == "child":
        ids += list(owner.get("children") or [])
    elif grp == "sibling":
        par = set(owner.get("parents") or [])
        ids += [k for k, e in sorted(ents.items()) if par and k != owner_id and e.get("type") == "npc" and par & set(e.get("parents") or [])]
    ids = [i for i in dict.fromkeys(ids) if i in ents and i != owner_id]
    g = CX["kin_pronoun"].get(key)
    return [i for i in ids if ents[i].get("pronoun") == g] if g and key != "child" else ids


def kin_view(state: dict, owner_id: str) -> dict:
    """What canon says of this NPC's kin, small enough to ride in the narration contract (continuity.kin): for each relation
    the owner has canon kin of, who ({names, dead}); `parents_known` when the owner's parents are recorded. Empty for an NPC
    with no recorded kin, which is nearly everyone."""
    ents, owner = state["entities"], state["entities"].get(owner_id, {})
    out = {}
    for key in ("mother", "father", "son", "daughter", "child", "brother", "sister"):
        ids = canon_kin(state, owner_id, key)
        if ids:
            out[key] = [{"names": _names(ents[i]), "dead": ents[i].get("status", "alive") == "dead"} for i in ids]
    if owner.get("parents"):
        out["parents_known"] = True
    return out


def kin_conflict(state: dict, owner_id: str, key: str, value: str) -> str | None:
    """Why a narrated relative contradicts canon, else None (D10b). Conflicts: a different person named for a relation the
    owner already has in canon; a canon relative of that relation who is dead, described as living; a named person who is
    someone else in canon (not this owner's kin by that relation); a parent the owner's recorded parents cannot be.
    `state` is the world (full check) or the narration contract's stub `{"kin": {owner: kin_view}}` (the canon-kin part
    only: the validator sees no world, the commit does)."""
    if CX["dependants"].get(key) != "kin":
        return None
    full = "entities" in state
    if full:
        owner = state["entities"].get(owner_id, {})
        if owner.get("type") != "npc":
            return None
        view = kin_view(state, owner_id)
    else:
        view = (state.get("kin") or {}).get(owner_id) or {}
    canon = view.get(key, [])
    named = re.search(r"\bnamed\s+([A-Z][a-z'-]+)", value)
    if full:
        ents = state["entities"]
        person = {w: i for i, e in ents.items() if e.get("type") == "npc" for w in _names(e)}
        mentioned = {person[w.lower()] for w in re.findall(r"\b[A-Z][a-z'-]{2,}\b", value) if w.lower() in person} - {owner_id}
        if mentioned - set(canon_kin(state, owner_id, key)):
            return f"{key} names someone who is not the {key}"
    if canon and named and not any(named.group(1).lower() in c["names"] for c in canon):
        return f"{key} is already someone else"
    if canon and all(c["dead"] for c in canon):
        return f"the {key} is dead"
    if kin_group(key) == "parent" and view.get("parents_known") and not canon:
        return "the parents are already recorded"
    return None


def asked_about(text: str, key: str) -> bool:
    """Did the player's own words ask about this relation or the family? A relation word of rules/speech.json relations
    (brother, sister, mother...) of the same group as `key` that is not the player's own ("my sister" is theirs, not the
    NPC's), or a family word of memory_answer.expand that lists it (family, kin). Read from the player's text only, never
    from the narration (D10b)."""
    from .speech import SR
    low = text.lower()
    groups = SR["relations"]["groups"]
    for m in re.finditer(r"\b(?:(my|our)\s+(?:late\s+|dear\s+)?)?([a-z]+?)s?\b", low):
        word = m.group(2) if m.group(2) in groups else m.group(0).split()[-1]
        if word in groups and groups[word] == groups.get(key) and not m.group(1):
            return True
    return any(re.search(rf"\b{re.escape(fam)}\b", low) and key in words for fam, words in SR["memory_answer"]["expand"].items())


def dependant_from_detail(state: dict, region: dict, owner_id: str, key: str, value: str, seed, established: str | None = None) -> dict | None:
    """A new entity for a pet or relative named in a canon detail line, or None if not a dependant or already known. Either is
    made only by an explicit canonical establishment (`established`: asked, met, world, rules codex.kin.establish), never from a
    mention alone (AG-2b: narration creates no being and no bond; D10b), and a relative only when canon kin do not contradict it."""
    kind = CX["dependants"].get(key)
    owner = state["entities"].get(owner_id, {})
    if not kind or owner.get("type") != "npc" or established not in CX["kin"]["establish"]:
        return None
    if kind == "kin" and kin_conflict(state, owner_id, key, value):
        return None
    if any(e.get("kin_of") == owner_id and e.get("relation") == key for e in state["entities"].values()):
        return None
    stop = set((owner.get("name", "") + " " + " ".join(s["name"] for s in region.get("settlements", []))).split())
    m = re.search(r"\bnamed\s+([A-Z][a-z'-]+)", value) or next(
        (x for x in re.finditer(r"\b([A-Z][a-z'-]{1,})\b", value) if x.group(1) not in stop), None)
    taken = {w.lower() for e in state["entities"].values() for w in (e.get("name", "") + " " + (e.get("short") or "")).split()}
    if m and m.group(1).lower() in taken:                  # a new being never takes an existing name: fall back to the plain one
        m = None
    rng = random.Random(f"{seed}:dependant:{owner_id}:{key}")
    prefix, ntype = ("CRE", "creature") if kind == "creature" else ("NPC", "npc")
    n = 1 + max([int(k.split("-")[1]) for k in state["entities"] if k.startswith(prefix + "-")] or [0])
    short = owner.get("short") or owner.get("name", "someone").split()[0]
    if kind == "creature":
        species = key if key != "pet" else next((w for w in CX["species_words"] if re.search(rf"\b{w}\b", value.lower())), "animal")
        name = m.group(1) if m else f"{short}'s {species}"
        return {"id": f"{prefix}-{n:06d}", "type": ntype, "name": name, "species": species, "kin_of": owner_id, "relation": key,
                "description": value[:120], "loc": owner.get("home_loc") or owner.get("loc"), "status": "alive"}
    home = owner.get("home_loc") or owner.get("loc")
    where = next((s for s in region.get("settlements", []) if s["name"].lower() in value.lower()), None)
    try:                                                   # kin live where the owner lives, never in another town
        where = where if where and where["id"] == R.settlement_of(region, home)["id"] else None
    except KeyError:
        where = None
    loc = where["id"] if where else home
    name = m.group(1) if m else f"{short}'s {key}"
    born = _kin_born_day(state, owner, key, seed, rng)
    if born is None:
        return None                                        # the owner's age cannot hold such a relative alive: not established
    npc = {"id": f"{prefix}-{n:06d}", "type": ntype, "name": name, "short": name.split()[0] if m else name,
           "pronoun": CX["kin_pronoun"].get(key, rng.choice(["she", "he", "they"])), "tier": "minor", "role": "local",
           "kin_of": owner_id, "relation": key, "description": value[:120], "loc": loc, "home_loc": loc, "status": "alive",
           "hp": 8, "hp_max": 8, "routine": {"day": loc, "night": loc}, "inventory": {},   # narrated kin bring no coin from nothing
           "born_day": born, "established": {"how": established, "of": owner_id, "mention": value[:120]}}
    from .personality import spread
    npc["traits"] = spread(f"{seed}:{owner_id}:{key}", [npc])[-1]
    return npc


def _kin_born_day(state: dict, owner: dict, key: str, seed, rng) -> int | None:
    """Birth day for a relative, consistent with the owner's age (a parent older, a child younger, a sibling near), or None
    when no living relative of that relation can exist at the owner's age (D10b: no contradictory family histories)."""
    from . import lifecourse as LC
    K = CX["kin"]
    grp = kin_group(key)
    day = state["clock"] // 1440
    years = LC.age(owner, seed, day)
    if grp == "parent":
        a = years + rng.randint(*K["gap_years"]["parent"])
    elif grp == "child":
        a = years - rng.randint(*K["gap_years"]["child"])
    elif grp == "sibling":
        a = max(0, years + rng.randint(-K["gap_years"]["sibling"][1], K["gap_years"]["sibling"][1]))
    else:
        a = years
    if a < 0 or a > K["max_age"]:
        return None
    return day - a * LC.DPY - rng.randint(0, LC.DPY - 1)


def dependant_deaths(state: dict, t0: int, t1: int, seed) -> list[dict]:
    """Animals age and die off-screen: a small daily chance, deterministic per creature and day."""
    from .world import _rand
    out = []
    for eid, e in sorted(state["entities"].items()):
        if e.get("type") != "creature" or e.get("status", "alive") != "alive":
            continue
        for d in range(t0 // 1440, t1 // 1440 + 1):       # every day the interval touches; the time test below decides
            at = d * 1440 + 600
            if t0 < at <= t1 and _rand(seed, "mortality", eid, d) < CX["creature_daily_mortality"]:
                out.append({"entity": eid, "at": at})
                break
    return out


def loss_statement(state: dict, creature: dict) -> str:
    owner = state["entities"].get(creature.get("kin_of"), {})
    return CX["loss_statement"].format(owner=owner.get("short") or owner.get("name", "someone"),
                                       species=creature.get("species", "animal"), name=creature["name"])


def news_for(state: dict, npc_id: str, pc: str, now: int) -> str | None:
    """A recent loss in this NPC's own life that they know and the PC has not heard: they will share it."""
    claims = state.get("claims", {})
    pc_holds = {b["claim_id"] for b in state.get("beliefs", []) if b["holder_id"] == pc and b["valid_to"] is None}
    for b in state.get("beliefs", []):
        c = claims.get(b["claim_id"])
        own = (c and c.get("kind") == "loss" and state["entities"].get(c.get("about"), {}).get("kin_of") == npc_id) or \
            (c and c.get("kind") == "crime" and c.get("about") in (npc_id, pc))
        if (b["holder_id"] == npc_id and b["valid_to"] is None and own and b["claim_id"] not in pc_holds
                and now - b["valid_from"] <= CX["news_days"] * 1440):
            return b["claim_id"]
    return None


# ---------- the player character's view ----------

def masker(state: dict, met_ids, pc: str):
    """A function that replaces the name (and short name) of every NPC the PC has not met with their epithet
    "the <role>" (the same words `label` uses). Build it once and reuse it for many lines."""
    met = set(met_ids)
    table: dict[str, str] = {}
    for eid, e in state["entities"].items():
        if e.get("type") != "npc" or eid in met or eid == pc:
            continue
        for n in (e.get("name"), e.get("short")):
            if n and len(n) >= 3:
                table[n] = f"the {e.get('role') or 'stranger'}"
    if not table:
        return lambda text: text
    pat = re.compile(r"(?<![\w'])(%s)(?![\w])" % "|".join(re.escape(n) for n in sorted(table, key=len, reverse=True)))

    def sub(m):
        ep = table[m.group(1)]
        start = m.start()
        before = m.string[:start].rstrip()
        return ep[:1].upper() + ep[1:] if (not before or before[-1] in ".!?\"") else ep
    return lambda text: pat.sub(sub, text) if text else text


def mask_names(text: str, state: dict, met_ids, pc: str) -> str:
    """`text` with the names of NPCs the PC has not met (not in `met_ids`) replaced by "the <role>"."""
    return masker(state, met_ids, pc)(text)


def _met(state: dict, pc: str) -> set:
    return set(state.get("names_known", {}).get(pc, ()))


def pc_birth_turn(game) -> int:
    """-1 for an original PC. For an heir (`heir_of`), the turn that created them: the heir's Codex, chronicle
    notes and thread hints use only author events and scenes after it, so the old PC's observations do not carry
    over. Family stories arrive as `learn` events with told_by, which are beliefs and so already shown."""
    if not game.state["entities"].get(game.pc, {}).get("heir_of"):
        return -1
    row = game.store.db.execute(
        "SELECT min(turn) FROM event WHERE json_extract(body, '$.kind')='create_entity' "
        "AND json_extract(body, '$.payload.entity.id')=?", (game.pc,)).fetchone()
    return row[0] if row and row[0] is not None else -1


def parse_details(payload: dict) -> list[tuple[str, str]]:
    """(key, value) pairs of an author details event: a `patch`, or a /correct retcon's `text`."""
    raw = payload.get("patch") or payload.get("text") or ""
    out = []
    for line in raw.splitlines():
        k, sep, v = line.partition(":")
        if sep and k.strip() and v.strip():
            out.append((k.strip(), v.strip()))
    return out


def _source(store, state: dict, b: dict, met=None) -> str:
    kind, _, speaker = b["source_kind"].partition(":")
    if kind == "told_by":
        if not speaker:
            row = store.db.execute("SELECT body FROM event WHERE seq=?", (b["source_event"],)).fetchone()
            speaker = json.loads(row[0]).get("payload", {}).get("speaker") if row else ""
        e = state["entities"].get(speaker, {})
        who = e.get("short") or e.get("name", "someone")
        if met is not None and e.get("type") == "npc" and speaker not in met:
            who = f"the {e.get('role') or 'stranger'}"
        return CX["sources"]["told_by"].format(who=who)
    return CX["sources"].get(kind, kind)


def _confident(b: dict) -> bool:
    return b["source_kind"].partition(":")[0] not in ("inferred", "rumor") and b.get("confidence", 1.0) >= CX.get("certain_confidence", 0.7)


def known_people(game) -> list[str]:
    """NPCs the PC has met by name, seen take part in something, or can see now."""
    pc, db = game.pc, game.memory.db
    seen = {r[0] for r in db.execute(
        "SELECT DISTINCT ee.entity_id FROM observation o JOIN event_entity ee ON ee.seq = o.seq WHERE o.entity_id=?", (pc,))}
    here = {p["id"] for p in game.world().present()}
    ids = (seen | here | set(game.met)) - {pc}
    return sorted(i for i in ids if game.state["entities"].get(i, {}).get("type") == "npc")


def label(game, eid: str) -> str:
    e = game.state["entities"][eid]
    if eid in game.met:
        return e["name"]
    if e.get("kin_of") and e["kin_of"] in game.met:
        return f"{game.state['entities'][e['kin_of']].get('short')}'s {e.get('relation')}"
    return f"the {e.get('role') or 'stranger'}"


def visits(game) -> dict:
    """Where the PC has been: the projected visits plus the place they stand in now. A move event records an arrival, so the
    place the campaign opens in (and any place the PC has not left since it began) is otherwise never "visited"."""
    st = game.state
    out = dict(st.get("location_visit", {}))
    here = (st["entities"].get(game.pc) or {}).get("loc")
    if here and here in st["entities"] and here not in out:
        out[here] = {"last_t": st["clock"]}
    start = _opening_place(game)                         # the place the campaign opened in stays known after the PC leaves it
    if start and start in st["entities"] and start not in out:
        out[start] = {"last_t": 0}
    return out


def _opening_place(game) -> str | None:
    """Where the PC stood when the campaign began: the `from` of the PC's first move (None before any move)."""
    db = getattr(getattr(game, "store", None), "db", None)
    if db is None:
        return None
    for (body,) in db.execute("SELECT body FROM event WHERE body LIKE '%\"move\"%' ORDER BY seq"):
        ev = json.loads(body)
        p = ev.get("payload") or {}
        if ev.get("kind") == "move" and p.get("entity") == game.pc and p.get("from"):
            return p["from"]
    return None


def person(game, eid: str) -> dict:
    """The PC's dossier on one person, built only from what the PC perceived or was told."""
    st, pc, store = game.state, game.pc, game.store
    e = st["entities"][eid]
    claims = st.get("claims", {})
    mask = masker(st, game.met, pc)
    entry = {"id": eid, "name": label(game, eid), "known_name": eid in game.met, "identity": [], "know": [], "said": [],
             "beliefs": [], "history": [], "together": [], "status": "", "last_seen": None}
    home = st["entities"].get(e.get("home_loc") or "", {})
    if e.get("role") and e.get("role") != "local":
        visited = (e.get("home_loc") in visits(game))
        entry["identity"].append(f"{e['role'].capitalize()}" + (f" at {home.get('name')}" if visited and home.get("name") else ""))
    if e.get("kin_of") and e["kin_of"] in st["entities"]:
        entry["identity"].append(f"{e.get('relation', 'kin').capitalize()} of {label(game, e['kin_of'])}")
    from .peoples import seen_people                      # their people, once seen (a hidden kind only once revealed; phase 47)
    if seen_people(game, eid):
        entry["identity"].append(seen_people(game, eid))
    # details established in scenes the PC was in, with when they were learned
    # (an heir sees only details from after they took up the story; a /correct retcon rewrites the values)
    know: dict[str, dict] = {}
    live, largs = store.live_clause()                    # a superseded turn's details were never established (/review)
    for (body,) in store.db.execute("SELECT body FROM event WHERE json_extract(body, '$.kind')='author' "
                                    "AND json_extract(body, '$.payload.entity')=? AND turn > ?" + live + " ORDER BY seq", (eid, pc_birth_turn(game), *largs)):
        ev = json.loads(body)
        pairs = parse_details(ev["payload"])
        if ev["payload"].get("retcon") and "patch" not in ev["payload"]:
            know = {k: v for k, v in know.items() if k in {kk.lower() for kk, _ in pairs}}
        fixed = ev["payload"].get("retcon") and (ev.get("summary") or "").removeprefix("detail corrected: ").strip().lower()
        for k, v in pairs:                                # P1-1a: a narrated detail is no more certain than the narration that described it
            know[k.lower()] = {"text": f"{k.capitalize()}: {v}", "day": day(ev["t_start"]),
                               "how": "as you corrected it" if fixed and k.lower() == fixed else "described in narration"}
    entry["know"] = list(know.values())
    # claims the PC holds about them: current, and superseded ones kept as history
    for b in st.get("beliefs", []):
        c = claims.get(b["claim_id"])
        if b["holder_id"] != pc or not c or (c.get("about") != eid and not _about_dependant(st, c, eid)):
            continue
        item = {"text": mask(c["statement"]), "day": day(b["valid_from"]), "how": _source(store, st, b, game.met),
                "certain": _confident(b)}
        (entry["beliefs"] if b["valid_to"] is None else entry["history"]).append(item)
    now_held = {i["text"] for i in entry["beliefs"]}      # a statement that is current is not also "used to believe"
    entry["history"] = [h for h in entry["history"] if h["text"] not in now_held]
    # what they said to the PC, verbatim: testimony, not truth
    for u in store.utterances(eid, pc, 12):
        if u["speaker"] == eid and u.get("act") not in ("greet", "farewell", "small_talk", "acknowledge"):
            entry["said"].append({"text": mask(u["text"]), "day": day(u["t"]), "act": u.get("act")})
    entry["said"] = entry["said"][-CX["said_shown"]:]
    # shared history and when the PC last saw them
    rows = game.memory.db.execute(
        "SELECT e.seq, e.t_start, e.kind, e.summary FROM observation o JOIN event_entity ee ON ee.seq = o.seq "
        "JOIN event e ON e.seq = o.seq WHERE o.entity_id=? AND ee.entity_id=? ORDER BY e.seq DESC LIMIT 40", (pc, eid)).fetchall()
    if rows:
        entry["last_seen"] = {"day": day(rows[0][1]), "where": st["entities"].get(_loc_of(store, rows[0][0]) or "", {}).get("name")}
    from .recall import render_text
    w = game.world()
    for seq, t, kind, summary in rows:
        if kind in ("roll", "time_pass", "claim", "learn", "relate", "economy", "rumor", "author", "progress"):
            continue
        body = store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
        payload = json.loads(body[0]).get("payload", {}) if body else {}
        entry["together"].append({"day": day(t), "text": render_text(w, kind, summary, payload, pc)})
        if len(entry["together"]) >= CX["interactions_shown"]:
            break
    if any(p["id"] == eid for p in w.present()):
        entry["last_seen"] = {"day": day(st["clock"]), "where": w.here()["name"], "now": True}
    # status only as the PC knows it
    dead_known = any(b["holder_id"] == pc and b["valid_to"] is None and claims.get(b["claim_id"], {}).get("about") == eid
                     and claims[b["claim_id"]].get("kind") == "loss" for b in st.get("beliefs", []))
    entry["status"] = "dead, as far as you know" if dead_known else ""
    from . import relationships as REL
    stage = REL.stage(st, eid, pc)
    entry["relationship"] = stage if stage != "stranger" else ""
    entry["promises"] = [i["wording"] for i in st["open_items"].values()
                         if i["status"] == "open" and pc in (i.get("holder"), i.get("counterparty")) and eid in (i.get("holder"), i.get("counterparty"))]
    return entry


def _about_dependant(state: dict, claim: dict, owner: str) -> bool:
    return state["entities"].get(claim.get("about"), {}).get("kin_of") == owner


def _loc_of(store, seq: int) -> str | None:
    row = store.db.execute("SELECT json_extract(body, '$.location_id') FROM event WHERE seq=?", (seq,)).fetchone()
    return row[0] if row else None


def place(game, loc_id: str) -> dict:
    """The PC's view of a place: when they were last there, who they know there, what they saw and heard there."""
    st = game.state
    e = st["entities"][loc_id]
    from .region import settlement_of
    try:
        town = settlement_of(game.region, loc_id)
    except KeyError:
        town = None
    ids = {loc_id} | ({s["id"] for s in town["sites"]} | {town["id"]} if town and town["id"] == loc_id else set())
    visited_at = [v["last_t"] for k, v in visits(game).items() if k in ids]
    entry = {"id": loc_id, "name": e["name"], "visited": bool(visited_at), "last_visit_day": day(max(visited_at)) if visited_at else None,
             "people": [], "seen": [], "heard": []}
    for pid in known_people(game):
        if st["entities"][pid].get("home_loc") in ids:
            entry["people"].append(label(game, pid))
    rows = game.memory.db.execute(
        "SELECT e.t_start, e.summary FROM observation o JOIN event e ON e.seq = o.seq WHERE o.entity_id=? AND e.loc IN (%s) "
        "AND e.kind NOT IN ('roll','time_pass','claim','learn','relate','economy','rumor','author','progress','move') "
        "ORDER BY e.seq DESC LIMIT 5" % ",".join("?" * len(ids)), (game.pc, *ids)).fetchall()
    mask = masker(st, game.met, game.pc)
    entry["seen"] = [{"day": day(t), "text": mask(s)} for t, s in rows]
    if town and visited_at:                             # talk that reached the town by the PC's last visit, and that they took in
        last = max(visited_at)
        taken = _perceived_claims(game)
        for cid, row in st.get("place_claims", {}).get(town["id"], {}).items():
            c = st.get("claims", {}).get(cid)
            if c and row["arrived"] <= last and cid in taken:
                entry["heard"].append({"day": day(row["arrived"]), "text": mask(c["statement"])})
    return entry


# ---------- factions and threads (stories) ----------

def _turn_day(store, turn: int) -> int | None:
    row = store.db.execute("SELECT min(json_extract(body, '$.t_start')) FROM event WHERE turn=?", (turn,)).fetchone()
    return day(row[0]) if row and row[0] is not None else None


def _norm(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u2018", "'")


def faction_matcher(state: dict, fid: str) -> re.Pattern:
    """How narration may refer to a faction: its full name; a distinctive word from its name, goal or plans plus
    its kind of group ("the barge company", "smith's guild", "the river traders"); or the capitalised head noun
    alone ("the Company") when no other faction shares it. Used only for recognition, never displayed."""
    e = state["entities"][fid]
    words = re.findall(r"[a-z]+", _norm(e["name"]).lower().replace("'", ""))
    head = words[-1] if words else ""
    heads = CX["faction_heads"].get(head, [head]) if head else []
    stop = set(CX["alias_stopwords"]) | {head}
    mods = {w.rstrip("s") for w in words[:-1] if w not in stop and len(w) > 2}
    for txt in (e.get("goal", ""), (e.get("clock") or {}).get("on_fill", "")):
        mods |= {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", txt.lower()) if w not in stop}
    mods.discard("")
    bare = re.escape(_norm(e["name"]).removeprefix("the ").removeprefix("The "))
    alts = [bare]
    if mods and heads:
        alts.append(r"(?:%s)(?:s|'s|s')?\s+(?:\w+\s+)?(?:%s)\b" % ("|".join(map(re.escape, sorted(mods))), "|".join(map(re.escape, heads))))
    others = [x for k, x in state["entities"].items() if x.get("type") == "faction" and k != fid]
    unique = head and not any(re.findall(r"[a-z]+", _norm(o["name"]).lower())[-1:] == [head] for o in others)
    pattern = r"\b(?i:%s)" % "|".join(alts)
    if unique:                                            # "the Company": capitalised, so not "keep company"
        pattern += r"|\b[Tt]he\s+%s\b" % re.escape(head.capitalize())
    return re.compile(pattern)


def mention_index(game) -> dict[str, int]:
    """First turn each faction was named in a shown scene's text. Computed in memory only (a read path never writes the
    store) and cached on the game object, extended with new scenes only; superseded scenes are left out, and a /review
    drops the cache (review.enter / review.finish). P1-1b: scene text is narration, never evidence; this index is read
    only for the seed card (engine text: `_told`) and, for a campaign with no faction claims at all, as the fallback."""
    st, store = game.state, game.store
    idx = getattr(game, "_codex_mentions", None)
    if idx is None:
        legacy = store.get_meta("codex_mentions", None)         # read-only seed from stores written by older versions
        idx = game._codex_mentions = ({"upto": legacy["upto"], "first": dict(legacy["first"])} if legacy else {"upto": -1, "first": {}})
    todo = [fid for fid, e in st["entities"].items() if e.get("type") == "faction" and fid not in idx["first"]]
    hidden = sorted(store.hidden_turns())               # a superseded scene was never shown (/review)
    rows = store.db.execute("SELECT turn, text FROM scene WHERE turn > ?" + "".join(" AND turn != ?" for _ in hidden)
                            + " ORDER BY turn", (idx["upto"], *hidden)).fetchall()
    if rows:
        if todo:
            pats = {fid: faction_matcher(st, fid) for fid in todo}
            for turn, text in rows:
                t = _norm(text)
                for fid in [f for f in todo if f not in idx["first"]]:
                    if pats[fid].search(t):
                        idx["first"][fid] = turn
        idx["upto"] = rows[-1][0]
    return idx["first"]


def _first_mention_day(game, fid: str) -> int | None:
    turn = mention_index(game).get(fid)
    return _turn_day(game.store, turn) if turn is not None else None


def _perceived_claims(game) -> set[str]:
    """Claims the PC holds or held a belief in, or whose arrival as talk (a `rumor` event) they perceived."""
    st, pc = game.state, game.pc
    out = {b["claim_id"] for b in st.get("beliefs", []) if b["holder_id"] == pc}
    for (seq,) in game.memory.db.execute(
            "SELECT o.seq FROM observation o JOIN event e ON e.seq = o.seq WHERE o.entity_id=? AND e.kind='rumor'", (pc,)):
        row = game.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
        if row:
            out.add(json.loads(row[0]).get("payload", {}).get("claim_id"))
    return out


def _talk_heard(game, about: str | None = None, kind: str | None = None) -> list[dict]:
    """Talk that had reached a town by the PC's last visit there, and that the PC took in (held a belief in it
    or perceived its arrival): talk merely reaching a visited town is not something the PC heard."""
    st, out = game.state, []
    mask = masker(st, game.met, game.pc)
    taken = _perceived_claims(game)
    from .region import settlement_of
    last_by_town: dict[str, int] = {}
    for lid, v in st.get("location_visit", {}).items():
        try:
            town = settlement_of(game.region, lid)["id"]
        except KeyError:
            continue
        last_by_town[town] = max(last_by_town.get(town, -1), v["last_t"])
    for town, last in last_by_town.items():
        for cid, row in st.get("place_claims", {}).get(town, {}).items():
            c = st.get("claims", {}).get(cid)
            if (c and cid in taken and row["arrived"] <= last and (about is None or c.get("about") == about)
                    and (kind is None or c.get("kind") == kind)):
                out.append({"day": day(row["arrived"]), "text": mask(c["statement"]), "where": st["entities"].get(town, {}).get("name")})
    return sorted(out, key=lambda x: x["day"])


def _pc_beliefs_about(game, eid: str) -> list[dict]:
    st, claims = game.state, game.state.get("claims", {})
    mask = masker(st, game.met, game.pc)
    return [{"text": mask(claims[b["claim_id"]]["statement"]), "day": day(b["valid_from"]), "how": _source(game.store, st, b, game.met),
             "certain": _confident(b), "current": b["valid_to"] is None}
            for b in st.get("beliefs", []) if b["holder_id"] == game.pc and claims.get(b["claim_id"], {}).get("about") == eid]


# ---------- P1-1b: faction knowledge from canonical evidence, never from narration ----------
# What the PC has heard of a faction, and where it is based, come from canon: the seed card (engine text listing the powers
# in town), the PC's beliefs and the talk they took in that are about the faction or name it, and events the PC perceived in
# which the faction itself acts or changes (observation rows). The narrator naming a faction is not evidence. A campaign
# whose canon holds no claim about or naming any faction (one older than faction claims) keeps the scene-text scan as a
# read-only fallback for "heard of"; `based` never comes from scene text.

def faction_claims_exist(state: dict) -> bool:
    """Whether canon holds any claim about a faction or naming one (then the scene-text fallback is off)."""
    facs = [fid for fid, e in state["entities"].items() if e.get("type") == "faction"]
    if not facs:
        return False
    pats = [faction_matcher(state, fid) for fid in facs]
    return any(c.get("about") in facs or any(p.search(_norm(c.get("statement") or "")) for p in pats)
               for c in (state.get("claims") or {}).values())


def _faction_fallback(game) -> bool:
    """The scene-text fallback applies (no faction claims in canon), cached per claim count (claims are only added; a
    /review that drops one changes the count too)."""
    n = len(game.state.get("claims") or {})
    hit = getattr(game, "_codex_faction_claims", None)
    if not hit or hit[0] != n:
        hit = game._codex_faction_claims = (n, faction_claims_exist(game.state))
    return not hit[1]


def _told_turn(game, fid: str) -> int | None:
    """The turn of the seed card when it names the faction (engine text the player was shown: the powers in town)."""
    turn = mention_index(game).get(fid)
    if turn is None:
        return None
    row = game.store.db.execute("SELECT 1 FROM scene WHERE turn=? AND json_extract(meta, '$.kind')='seed'", (turn,)).fetchone()
    return turn if row else None


def faction_evidence(game, fid: str) -> dict:
    """{"days": [day...], "based": home name or None}: what canon shows the PC of this faction (module note above)."""
    st, pc = game.state, game.pc
    e = st["entities"][fid]
    home_id = e.get("home_loc") or ""
    home = st["entities"].get(home_id, {})
    claims = st.get("claims") or {}
    pat = faction_matcher(st, fid)
    hpat = re.compile(r"(?<![\w'])%s(?![\w])" % re.escape(_norm(home["name"])), re.I) if home.get("name") else None
    names_it = lambda c: c.get("about") == fid or bool(pat.search(_norm(c.get("statement") or "")))          # noqa: E731
    with_home = lambda c: bool(hpat) and (c.get("about") == home_id or bool(hpat.search(_norm(c.get("statement") or ""))))  # noqa: E731
    days, based = [], None
    turn = _told_turn(game, fid)
    if turn is not None:
        days.append(_turn_day(game.store, turn))
    for b in st.get("beliefs", []):
        c = claims.get(b["claim_id"])
        if b["holder_id"] == pc and c and names_it(c):
            days.append(day(b["valid_from"]))
    days += [t["day"] for t in _talk_heard(game, about=fid)]
    for cid in _perceived_claims(game):
        c = claims.get(cid)
        if c and names_it(c) and with_home(c):
            based = home["name"]
    seen = game.memory.db.execute(
        "SELECT min(o.t), max(ev.loc = ?) FROM observation o JOIN event_entity ee ON ee.seq = o.seq JOIN event ev ON ev.seq = o.seq "
        "WHERE o.entity_id=? AND ee.entity_id=? AND ee.role != 'mentioned'", (home_id, pc, fid)).fetchone()
    if seen and seen[0] is not None:
        days.append(day(seen[0]))
        if seen[1] and home.get("name"):
            based = home["name"]                         # the PC saw the faction itself act at its home
    return {"days": sorted(d for d in days if d is not None), "based": based}


def known_factions(game) -> list[str]:
    out = []
    fallback = _faction_fallback(game)
    for fid, e in sorted(game.state["entities"].items()):
        if e.get("type") == "faction" and (faction_evidence(game, fid)["days"] or _pc_beliefs_about(game, fid)
                                           or (fallback and fid in mention_index(game))):
            out.append(fid)
    return out


def faction(game, fid: str) -> dict:
    """What the PC has heard of a faction: never its true goal or plans unless someone told them. Heard of and based at
    come from canonical evidence (P1-1b); `based` is set only when canon showed the PC the two together."""
    st = game.state
    e = st["entities"][fid]
    ev = faction_evidence(game, fid)
    days = list(ev["days"])
    if _faction_fallback(game) and (d := _first_mention_day(game, fid)) is not None:
        days.append(d)                                   # an old campaign with no faction claims: the read-only scene-text fallback
    bel = _pc_beliefs_about(game, fid)
    return {"id": fid, "name": e["name"], "first_heard_day": min(days) if days else None, "based": ev["based"],
            "beliefs": [b for b in bel if b["current"]],
            "history": [b for b in bel if not b["current"] and b["text"] not in {x["text"] for x in bel if x["current"]}],
            "talk": _talk_heard(game, about=fid)}


def _thread_hints(game, tid: str) -> list[dict]:
    """Hooks about this thread that narration actually offered the player, with when."""
    st, out = game.state, []
    birth = pc_birth_turn(game)                         # an heir does not inherit the old PC's hints
    hidden = sorted(game.store.hidden_turns())          # a superseded scene offered nothing (/review)
    for turn, meta in game.store.db.execute(          # through the small hook table, not a scan of every scene
            "SELECT s.turn, s.meta FROM scene s WHERE s.turn IN (SELECT turn FROM scene_hook WHERE key LIKE ? AND turn > ?)"
            + "".join(" AND s.turn != ?" for _ in hidden) + " ORDER BY s.turn", (f"%{tid}%", birth, *hidden)):
        for h in json.loads(meta).get("hooks", []):
            if tid not in h.get("key", ""):
                continue
            via = h.get("via")
            who = label(game, via) if via in st["entities"] and st["entities"][via].get("type") == "npc" else None
            text = (f"{who[:1].upper() + who[1:]} seemed preoccupied with something" if h.get("motif") == "thread_echo" and who
                    else "Someone mentioned news from afar" if h.get("motif") == "far_talk" else "You noticed something unresolved")
            out.append({"day": _turn_day(game.store, turn), "text": text})
    return out


def known_threads(game) -> list[str]:
    st, out = game.state, []
    for tid, e in sorted(st["entities"].items()):
        if e.get("type") != "thread":
            continue
        if e.get("kind") == "mystery":
            if _mystery_clues(game, tid) or any(t["text"] == st["claims"].get(_announce(st, tid), {}).get("statement")
                                                 for t in _talk_heard(game)):
                out.append(tid)
            continue
        if game.pc in e.get("participants", []) or _thread_hints(game, tid) or _seen_updates(game, tid):
            out.append(tid)
    return out


def _seen_updates(game, tid: str) -> list[dict]:
    rows = game.memory.db.execute(
        "SELECT e.t_start, e.summary FROM observation o JOIN event_entity ee ON ee.seq = o.seq JOIN event e ON e.seq = o.seq "
        "WHERE o.entity_id=? AND ee.entity_id=? AND e.kind='thread_update' ORDER BY e.seq", (game.pc, tid)).fetchall()
    return [{"day": day(t), "text": s} for t, s in rows]


def _announce(state: dict, tid: str) -> str | None:
    return next((k for k, c in state.get("claims", {}).items()
                 if (c.get("reveal") or {}).get("mystery") == tid and c["reveal"].get("role") == "announce"), None)


def _mystery_clues(game, tid: str) -> list[dict]:
    """What the PC holds about a mystery, with source; the truth only once they have it (solved)."""
    st = game.state
    out = []
    for b in st.get("beliefs", []):
        c = st.get("claims", {}).get(b["claim_id"])
        if b["holder_id"] == game.pc and b["valid_to"] is None and c and (c.get("reveal") or {}).get("mystery") == tid:
            out.append({"text": c["statement"], "day": day(b["valid_from"]),     # the PC holds this very text: told as it is
                        "how": _source(game.store, st, b, game.met), "role": c["reveal"]["role"]})
    return out


def thread(game, tid: str) -> dict:
    """A story as the PC knows it. Their own threads are theirs in full; others are only what they noticed:
    never the hidden stakes, deadline or the designer's name for it."""
    st = game.state
    e = st["entities"][tid]
    if e.get("kind") == "mystery":
        found = _mystery_clues(game, tid)
        return {"id": tid, "title": e["name"], "own": False, "aim": None, "stage": e.get("stage"), "people": [],
                "hints": [{"day": c["day"], "text": f"{c['text']} ({c['how']})"} for c in found], "seen": []}
    own = game.pc in e.get("participants", [])
    people = [label(game, p) for p in e.get("participants", []) if p != game.pc and p in st["entities"]
              and st["entities"][p].get("type") == "npc" and p in known_people(game)]
    hints, updates = _thread_hints(game, tid), _seen_updates(game, tid)
    if own:
        title = e["name"]
    elif e.get("scope") == "regional" and e.get("name", "").startswith("Word from "):
        title = e["name"]                                  # the news itself names its place
    else:
        title = f"Something unresolved around {people[0]}" if people else "Something unresolved"
    return {"id": tid, "title": title, "own": own, "aim": e.get("stakes") if own else None,
            "stage": e.get("stage") if (own or updates) else None, "people": people, "hints": hints, "seen": updates}


def render_faction(f: dict) -> str:
    lines = [f["name"]]
    if f["first_heard_day"]:
        lines.append(f"First heard of: day {f['first_heard_day']}")
    if f["based"]:
        lines.append(f"Based at: {f['based']}")
    lines += [f"- {b['text']} (day {b['day']}, {b['how']}{'' if b['certain'] else ', unconfirmed'})" for b in f["beliefs"]]
    lines += [f"Talk in {t['where']} (day {t['day']}): {t['text']} (unconfirmed)" for t in f["talk"][-4:]]
    if f["history"]:
        lines.append("You used to believe:")
        lines += [f"- {b['text']} (day {b['day']})" for b in f["history"]]
    if len(lines) == 1:
        lines.append("You have only heard the name.")
    return "\n".join(lines)


def render_thread(t: dict) -> str:
    lines = [t["title"] + (" (your own)" if t["own"] else "")]
    if t["aim"]:
        lines.append(f"What you want: {t['aim']}")
    if t["stage"]:
        lines.append(f"As far as you know: {t['stage']}")
    if t["people"]:
        lines.append("People in it you know: " + ", ".join(t["people"]))
    lines += [f"- day {h['day']}: {h['text']}" for h in t["hints"][-5:]]
    lines += [f"- day {s['day']}: {s['text']}" for s in t["seen"][-5:]]
    return "\n".join(lines)


def render_person(p: dict) -> str:
    lines = [p["name"] + (f" ({', '.join(p['identity'])})" if p["identity"] else "")]
    if p["status"]:
        lines.append(f"Status: {p['status']}")
    if p["relationship"]:
        lines.append(f"Between you: {p['relationship']}")
    if p["last_seen"]:
        ls = p["last_seen"]
        lines.append("Here now." if ls.get("now") else f"Last seen: day {ls['day']}" + (f", {ls['where']}" if ls.get("where") else ""))
    if p["know"] or p["beliefs"]:
        lines.append("What you know:")
        lines += [f"- {k['text']} (day {k['day']}, {k['how']})" for k in p["know"]]
        lines += [f"- {b['text']} (day {b['day']}, {b['how']}{'' if b['certain'] else ', unconfirmed'})" for b in p["beliefs"]]
    if p["said"]:
        lines.append("What they told you:")
        lines += [f"- \"{s['text']}\" (day {s['day']}{', denied something' if s['act'] == 'deny' else ''})" for s in p["said"]]
    if p["promises"]:
        lines += [f"Open between you: {w}" for w in p["promises"]]
    if p["together"]:
        lines.append("Recently:")
        lines += [f"- day {x['day']}: {x['text']}" for x in p["together"]]
    if p["history"]:
        lines.append("You used to believe:")
        lines += [f"- {h['text']} (day {h['day']})" for h in p["history"]]
    return "\n".join(lines)


def render_place(p: dict) -> str:
    lines = [p["name"] + ("" if p["visited"] else " (never visited)")]
    if p["last_visit_day"]:
        lines.append(f"Last there: day {p['last_visit_day']}")
    if p["people"]:
        lines.append("People you know there: " + ", ".join(p["people"]))
    lines += [f"- day {s['day']}: {s['text']}" for s in p["seen"]]
    lines += [f"Heard there (day {h['day']}): {h['text']} (unconfirmed)" for h in p["heard"][:4]]
    return "\n".join(lines)


def find(game, name: str) -> tuple[str, str] | None:
    """('person'|'faction'|'thread'|'place', id) for a name the PC could use."""
    low = name.strip().lower().removeprefix("the ")
    for pid in known_people(game):
        e = game.state["entities"][pid]
        names = {label(game, pid).lower().removeprefix("the "), (e.get("role") or "").lower()}
        if pid in game.met:
            names |= {e["name"].lower(), (e.get("short") or "").lower()}
        if low in names:
            return "person", pid
    for fid in known_factions(game):
        n = game.state["entities"][fid]["name"].lower()
        if low in (n, n.removeprefix("the ")):
            return "faction", fid
    for tid in known_threads(game):
        if low in (thread(game, tid)["title"].lower(), thread(game, tid)["title"].lower().removeprefix("the ")):
            return "thread", tid
    for lid, e in game.state["entities"].items():
        if e.get("type") == "loc" and e["name"].lower() in (low, f"the {low}") and (
                lid in visits(game) or any(s["id"] == lid for s in game.region.get("settlements", []))):
            return "place", lid
    return None
