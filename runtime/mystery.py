"""Real mysteries: the answer is fixed in the world when the campaign is created (docs/systems/34_mysteries.md).

At creation a crime is generated from the seed: a victim, a stolen keepsake, a culprit with a motive, a site, a red
herring with an alibi. The truth is one secret claim. The clues are separate claims held by particular people or
found at the scene: a witness who saw the culprit nearby, someone who knows the motive, a physical trace at the
site that only a search turns up, and an everyday fact that connects the trace to a person. The player solves it
by accusing someone; code weighs the evidence the player actually holds against the accused. The model narrates
but can neither invent nor move the answer, because nothing it writes reaches these claims.
"""
from __future__ import annotations

import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MY = json.loads((ROOT / "rules" / "mystery.json").read_text())
ACCUSE_RE = re.compile(MY["accuse_words"], re.I)
TALK_RE = re.compile(MY["talk_words"], re.I)


def build(state: dict, seed, recorded_at: str) -> list[dict]:
    """Events that create the campaign's first mystery (applied in order from `state`). Empty if too few people."""
    from . import project
    rng = random.Random(f"{seed}:mystery")
    people = sorted(e["id"] for e in state["entities"].values() if e.get("type") == "npc" and e.get("home_loc"))
    if len(people) < MY["min_people"]:
        return []
    victim, culprit, witness, motive_holder, connector_holder, suspect = rng.sample(people, 6)
    alibi_giver = rng.choice([p for p in people if p not in (suspect, culprit)])
    ents = state["entities"]
    name = lambda i: ents[i]["name"]  # noqa: E731
    item = rng.choice(MY["items"])
    trace = rng.choice(MY["traces"])
    motive = rng.choice(MY["motives"]).format(item=item, victim=ents[victim].get("short") or name(victim))
    site = ents[victim]["home_loc"]
    site_name = ents[site]["name"]
    sus = ents[suspect]                                   # the alibi is where the suspect's own routine has them at night (new campaigns)
    alibi_site = (sus.get("routine") or {}).get("night") or sus.get("home_loc")
    if alibi_site not in ents:
        alibi_site = next((e["id"] for e in ents.values() if e.get("type") == "loc" and "inn" in (e.get("kind") or "")), site)
    S = MY["statements"]
    t = state["clock"]
    seq = state["seq"]
    n_thr = 1 + max([int(k.split("-")[1]) for k in ents if k.startswith("THR-")] or [0])
    tid = f"THR-{n_thr:06d}"
    n_clm = 1 + max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0])
    events, st = [], state

    def add(kind, payload, parts=(), changes=(), vis="private", summary="", loc=None):
        nonlocal st, seq
        seq += 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 0, "t_start": t, "t_end": t, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": recorded_at, "summary": summary[:160], "salience": 2, "payload": payload}
        if loc:
            e["location_id"] = loc
        st = project.apply(st, e)
        events.append(e)

    add("create_entity", {"entity": {"id": tid, "type": "thread", "kind": "mystery", "name": f"The stolen {item}", "scope": "local",
                                     "stage": "open", "participants": [victim], "visibility": "local", "heat": 3, "clock": 0,
                                     "site": site, "item": item}}, summary="a theft")
    claims = {}

    def claim(role, statement, about, sensitivity="local", kind="clue", reveal=None, extra=None):
        nonlocal n_clm
        cid = f"CLM-{n_clm:06d}"
        n_clm += 1
        add("claim", {"id": cid, "statement": statement[:400], "truth": "true", "sensitivity": sensitivity, "about": about, "kind": kind,
                      "reveal": {"mystery": tid, "role": role, **(reveal or {})}, **(extra or {})}, summary="something is known")
        claims[role] = cid
        return cid

    fmt = dict(victim=name(victim), culprit=name(culprit), item=item, site=site_name, mark=trace["mark"], trait=trace["trait"],
               motive=motive, suspect=name(suspect), alibi_site=ents[alibi_site]["name"])
    # the announcement travels as ordinary talk (phase 19 spread) from the scene of the crime
    claim("announce", S["announce"].format(**fmt), victim, sensitivity="public", kind="crime", extra={"origin": {"place": site, "t": t}})
    claim("truth", S["truth"].format(**fmt), culprit, sensitivity="secret", kind="mystery_truth")
    claim("witness", S["witness"].format(**fmt), culprit)
    claim("motive", S["motive"].format(**fmt), culprit)
    claim("physical", S["physical"].format(**fmt), culprit, reveal={"site": site})
    claim("connector", S["connector"].format(**fmt), culprit)
    claim("alibi", S["alibi"].format(**fmt), suspect)
    for holder, role in ((victim, "announce"), (culprit, "truth"), (witness, "witness"), (motive_holder, "motive"),
                         (connector_holder, "connector"), (alibi_giver, "alibi")):
        add("learn", {"entity": holder, "claim_id": claims[role], "route": "witnessed"}, parts=[(holder, "actor")], summary="someone knows")
    return events


def burglary(state: dict, seed, pc: str, thief: str, item: str, site: str, witness: str, at: int, turn: int, recorded_at: str) -> list[dict]:
    """A theft from the PC's room as a small mystery: fixed thief, a witness on the stairs, a motive held by another."""
    from . import project
    import random
    rng = random.Random(f"{seed}:burglary:{item}:{at}")
    ents = state["entities"]
    others = sorted(k for k, e in ents.items() if e.get("type") == "npc" and k not in (thief, witness) and e.get("status", "alive") == "alive")
    motive_holder = rng.choice(others) if others else witness
    label = ents[item]["name"] if item in ents else item.replace("_", " ")
    seq, out, st = state["seq"], [], state
    n_thr = 1 + max([int(k.split("-")[1]) for k in ents if k.startswith("THR-")] or [0])
    tid = f"THR-{n_thr:06d}"
    n_clm = 1 + max([int(k.split("-")[1]) for k in state.get("claims", {})] or [0])

    def add(kind, payload, parts=()):
        nonlocal st, seq
        seq += 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": at, "t_end": at, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts], "changes": [], "visibility": "private",
             **project.stamp(), "recorded_at": recorded_at, "summary": "a theft", "salience": 2, "payload": payload}
        st = project.apply(st, e)
        out.append(e)
    add("create_entity", {"entity": {"id": tid, "type": "thread", "kind": "mystery", "name": f"The theft from your room",
                                     "scope": "personal", "stage": "open", "participants": [pc], "visibility": "private", "heat": 3,
                                     "clock": 0, "site": site, "item": label, "item_id": item}})
    pcn, tn, sn = ents[pc]["name"], ents[thief]["name"], ents[site]["name"]
    rows = [("announce", f"{label} was taken from {pcn}'s room at {sn}", pc, "public", "crime", witness),
            ("truth", f"{tn} took {label} from {pcn}'s room", thief, "secret", "mystery_truth", thief),
            ("witness", f"{tn} was on the stairs near {pcn}'s room that day", thief, "local", "clue", witness),
            ("motive", f"{tn} {rng.choice(MY['motives']).format(item=label, victim=ents[pc].get('short') or pcn)}", thief, "local", "clue", motive_holder)]
    for role, text, about, sens, kind, holder in rows:
        cid = f"CLM-{n_clm:06d}"
        n_clm += 1
        add("claim", {"id": cid, "statement": text[:400], "truth": "true", "sensitivity": sens, "about": about, "kind": kind,
                      "reveal": {"mystery": tid, "role": role}})
        add("learn", {"entity": holder, "claim_id": cid, "route": "witnessed"}, parts=[(holder, "actor")])
    return out


DEED = "theft"     # every mystery this engine builds is a theft: `build` (a stolen item) and `burglary` (a theft from the PC's room)


def culprits(state: dict) -> set[str]:
    """Who the world's record says committed a mystery's deed: the `about` of each true `mystery_truth` claim. The truth
    claim carries no `deed` of its own (it is a secret, not talk), so a reader that checks deeds alone misses it."""
    return {c["about"] for c in state.get("claims", {}).values()
            if c.get("kind") == "mystery_truth" and c.get("truth") == "true" and c.get("about")}


def open_mysteries(state: dict) -> list[str]:
    return sorted(k for k, e in state["entities"].items() if e.get("type") == "thread" and e.get("kind") == "mystery" and e.get("stage") == "open")


def clues(state: dict, tid: str) -> dict[str, str]:
    """role -> claim id for a mystery."""
    return {c["reveal"]["role"]: k for k, c in state.get("claims", {}).items() if (c.get("reveal") or {}).get("mystery") == tid}


def _holds(state: dict, who: str, cid: str) -> bool:
    return any(b["holder_id"] == who and b["claim_id"] == cid and b["valid_to"] is None for b in state.get("beliefs", []))


def evidence(state: dict, pc: str, tid: str, accused: str) -> float:
    """Weight of the clues the PC holds that point at `accused`."""
    total = 0.0
    for role, cid in clues(state, tid).items():
        c = state["claims"][cid]
        if role in MY["weights"] and c.get("about") == accused and _holds(state, pc, cid):
            total += MY["weights"][role]
    return total


def passed_on(state: dict, dead: str, order: list[str]) -> list[tuple[str, str, float]]:
    """QST-14: (recipient, clue, confidence) for each clue of an open mystery the dead held. A clue is knowledge, and
    knowledge is told on: it goes to the first of `order` (the dead's heir, kin, household, as lifecourse ranks them)
    who does not already hold it. The culprit never receives a clue against themselves, and the secret truth is never
    passed. With nobody to tell, the clue is lost, and the case may then be beyond proof (a design question: W7-R1)."""
    from .watch import _holds as belief
    out = []
    for tid in open_mysteries(state):
        cl = clues(state, tid)
        culprit = state["claims"].get(cl.get("truth"), {}).get("about")
        for role, cid in sorted(cl.items()):
            held = belief(state, dead, cid) if role in MY["weights"] else None
            if not held:
                continue
            to = next((x for x in order if x not in (culprit, dead) and x in state["entities"] and not _holds(state, x, cid)), None)
            if to:
                out.append((to, cid, held["confidence"]))
    return out


def physical_clue_here(state: dict, pc: str, here: str) -> str | None:
    for tid in open_mysteries(state):
        cid = clues(state, tid).get("physical")
        if cid and state["claims"][cid]["reveal"].get("site") == here and not _holds(state, pc, cid):
            return cid
    return None


def _names_item(item: str, said: str) -> bool:
    """Whether the words name the stolen thing: its full name ("silver locket") or the noun people actually say ("the
    locket", "the ring"): the last word, or the head before "of" ("ledger of debts" is "the ledger")."""
    low = said.lower()
    if item in low:
        return True
    words = item.split()
    if len(words) > 3:                                    # a described keepsake ("a photograph creased down the middle"): the full name only
        return False
    head = words[words.index("of") - 1] if "of" in words[1:] else words[-1]
    return re.search(rf"\b{re.escape(head)}s?\b", low) is not None


def shareable_clue(state: dict, npc_id: str, pc: str, said: str) -> str | None:
    """A clue this person holds and will share when asked about the crime (never the secret truth)."""
    for tid in open_mysteries(state):
        e = state["entities"][tid]
        if not (TALK_RE.search(said) or _names_item(e["item"], said)):
            continue
        for role, cid in clues(state, tid).items():
            if role in ("truth",) or not _holds(state, npc_id, cid) or _holds(state, pc, cid):
                continue
            return cid
    return None


def accused_in(w, npc_id: str, said: str) -> tuple[str, str] | None:
    """(mystery id, accused id) if the player is accusing someone of an open mystery's crime."""
    if not open_mysteries(w.state) or not ACCUSE_RE.search(said):
        return None
    if said.strip().rstrip('"').endswith("?") or re.match(r"^\W*(?:who|what|do|does|did|have|has|is|are|can|could|would)\b", said.lower()):
        return None                                          # asking about the crime is not accusing anyone
    low = said.lower()
    cases = open_mysteries(w.state)
    named = [t for t in cases if w.state["entities"][t]["item"].lower() in low]
    held = sorted(cases, key=lambda t: -sum(1 for cid in clues(w.state, t).values() if _holds(w.state, w.pc, cid)))
    tid = (named or held)[0]                              # the case the player means: by the item, else the one they know most of
    item = re.escape(w.state["entities"][tid]["item"].lower())
    verb = rf"(?:stole|robbed|did\s+it|is\s+(?:the|a)\s+thief|took\s+(?:it|your|his|her|their|the\s+{item}))"
    cands = {"you": npc_id}
    present = {p["id"] for p in w.present()}
    heard_of = {w.state["claims"][b["claim_id"]].get("about") for b in w.state.get("beliefs", [])
                if b["holder_id"] == w.pc and b["valid_to"] is None and b["claim_id"] in w.state.get("claims", {})}
    for eid, e in w.state["entities"].items():           # only people the PC could name: present, met, or heard of
        if e.get("type") == "npc" and (eid in present or w.met(eid) or eid in heard_of):
            for n in {e["name"].lower(), (e.get("short") or "").lower()}:
                if n and len(n) > 2:
                    cands[n] = eid
    crime_talk = bool(TALK_RE.search(low) or re.search(item, low) or re.search(r"\bthief\b", low))
    for n, eid in sorted(cands.items(), key=lambda kv: -len(kv[0])):
        nm = re.escape(n)
        if re.search(rf"\baccuse\s+{nm}\b|\b{nm}\s+(?:\w+\s+)?{verb}|\b{nm}\s+is\s+(?:the\s+|a\s+)?(?:thief|culprit|guilty)", low):
            return tid, eid
        if crime_talk and re.search(rf"\bit\s+was\s+{nm}\b", low):
            return tid, eid
    return None


def judge(w, listener: str, tid: str, accused: str) -> dict:
    """{'verdict': solved|unproven|wrong, 'say': ..., 'events': [...]} for an accusation."""
    from . import mechanics as M
    st, pc = w.state, w.pc
    cl = clues(st, tid)
    truth = st["claims"][cl["truth"]]
    culprit = truth["about"]
    thr = st["entities"][tid]
    victim = thr["participants"][0]
    returns = []
    iid = thr.get("item_id")
    held = st["entities"][culprit].get("inventory", {}).get(iid) if iid else None
    if held:                                            # solving a theft of the PC's things brings them back
        # a dead (or departed) culprit cannot act: the PC recovers the thing from what they left behind, so the PC is the
        # only actor and the culprit only the one it is taken from (a dead thief's reactions are likewise skipped below)
        gone = st["entities"][culprit].get("status", "alive") in ("dead", "departed")
        mine = st["entities"][pc].get("inventory", {}).get(iid)
        from .home import what
        returns = [M.ev("transfer", {**what(iid), "qty": 1, "from": culprit, "to": pc, "method": "recovery"}, minutes=0,
                        changes=[(culprit, f"inventory.{iid}", "inc", held, held - 1), (pc, f"inventory.{iid}", "inc", mine, (mine or 0) + 1)],
                        participants=[(pc, "actor"), (culprit, "target")] if gone else [(culprit, "actor"), (pc, "target")],
                        summary="the stolen thing is returned" if not gone else "the stolen thing is recovered", loc=st["entities"][pc]["loc"])]
    name = lambda i: st["entities"][i]["name"]  # noqa: E731
    alive = lambda i: st["entities"][i].get("status", "alive") not in ("dead", "departed")  # noqa: E731
    here = st["entities"][pc]["loc"]
    n = 1 + max([int(k.split("-")[1]) for k in st.get("claims", {})] or [0])
    def blame(statement_key: str, verdict: str, say: str, resent: int) -> dict:
        cid = f"CLM-{n:06d}"
        return {"verdict": verdict, "say": say,
                "events": [*([{"_relate": (accused, "resentment", resent)}] if alive(accused) else []),
                           M.ev("claim", {"id": cid, "statement": MY["statements"][statement_key].format(actor=st["entities"][pc]["name"], culprit=name(accused)),
                                          "truth": "true", "sensitivity": "local", "about": pc, "kind": "incident", "deed": "false_accusation",
                                          "origin": {"place": here, "t": w.now}}, summary="word of it gets about", visibility="public"),
                           M.ev("learn", {"entity": listener, "claim_id": cid, "route": "witnessed"}, participants=[(listener, "actor")],
                                summary="someone saw it", visibility="private")]}
    if evidence(st, pc, tid, accused) < MY["evidence_needed"]:
        # without proof every accusation gets the same answer and the same cost, guilty or not: the reply never
        # reveals the answer (phase 34 review fix)
        return blame("baseless", "unproven", f"listens, but wants proof before believing {name(accused)} would do such a thing", 1)
    if accused != culprit:
        return blame("false", "wrong", f"does not believe {name(accused)} did it, and says so", 2)
    cid = f"CLM-{n:06d}"
    return {"verdict": "solved", "say": f"is convinced: the evidence points at {name(accused)}",
            "events": [M.ev("thread_update", {"thread": tid, "stage": "solved", "note": "the PC named the thief"},
                            changes=[(tid, "stage", "set", "open", "solved")], summary="the mystery is solved", visibility="local", salience=3),
                       M.ev("learn", {"entity": pc, "claim_id": cl["truth"], "route": "inferred", "confidence": 1.0},
                            participants=[(pc, "actor")], summary="the truth is out", visibility="private"),
                       *([{"_relate": (victim, "affection", 2)}] if victim != pc and alive(victim) else []),
                       *([{"_relate": (culprit, "resentment", 2)}] if alive(culprit) else []),
                       M.ev("claim", {"id": cid, "statement": MY["statements"]["solved"].format(actor=st["entities"][pc]["name"], culprit=name(culprit),
                                                                                                 victim=name(victim), item=thr["item"]),
                                      "truth": "true", "sensitivity": "local", "about": pc, "kind": "incident", "deed": "solved",
                                      "origin": {"place": here, "t": w.now}}, summary="word of it gets about", visibility="public"),
                       M.ev("learn", {"entity": listener, "claim_id": cid, "route": "witnessed"}, participants=[(listener, "actor")],
                            summary="someone saw it", visibility="private"), *returns]}
