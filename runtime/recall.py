"""Recall: perspective-correct evidence packets (docs/systems/08_recall.md).

A packet answers "what from the past matters right now, for this viewer". The planner turns the turn into
cues (people present, intent targets, names and words in the player's input, the current place), pulls
candidates from the index (shared history, full-text hits, entity history), keeps only events the viewer
actually perceived (the PC for narration, the NPC for its own speech; the referee sees truth), scores them,
and renders a few short lines with relative dates. Nothing is summarised by a model; every line is an event.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from . import calendar as cal
from . import memory as MEM

RC = json.loads((Path(__file__).resolve().parents[1] / "rules" / "recall.json").read_text())


@dataclass
class Evidence:
    id: str
    seq: int
    t: int
    kind: str
    text: str
    strength: float
    score: float
    act: str = ""                                       # an utterance's act (R6A: answers are chosen by event, not words)
    who: tuple = ()                                     # (speaker or actor, listener or counterparty) from the payload
    salience: int = 0
    claim: str = ""                                     # the claim a tell passed on
    parties: tuple = ()                                 # everyone the event involves (the payload's pair, then participants)
    tag: str = ""                                       # what a hand-over or promise was: debt, loan, pay, sale or "" (RV6-02)
    coin: bool = False                                  # money changed hands, or is owed
    claims: tuple = ()                                  # claims the event carries or quotes (a tell, an utterance's claims)
    loc: str = ""                                       # where it happened
    itype: str = ""                                     # what changed hands (a transfer's item type)
    route: str = ""                                     # how the viewer knows it: participant, witnessed, told, inferred, rumour,
                                                        # reputation (contracts.ROUTES); "" for a cue packet line
    confidence: float = 1.0                             # how sure: 1.0 for what they lived through, a belief's own confidence
    classes: frozenset | None = None                    # typed memory classes when read from the record (a claim's deed, an
                                                        # attempt's verb), so they are never inferred from words (MEM7-09)
    roles: dict | None = None                           # role -> entity id read from the record (a claim's ids)
    fresh: bool = False                                 # within the current conversation (MEM7-06)
    src: int | None = None                              # the event a claim reports (hearsay), when the claim names it
    by: str | None = None                               # who told it (told) or the town the talk is in (rumour, reputation)
    bond: int = 0                                       # how much of the viewer's standing toward the PC this moment caused (R7-F1)
    learned: int | None = None                          # when the holder came by it (a belief's valid_from, the talk's arrival):
                                                        # of two versions of one fact the later learned is current (W1-RC)
    superseded: str = ""                                # the claim that replaced this one for its holder ("" when current)

    @property
    def hearsay(self) -> bool:
        return self.kind in ("belief", "talk")

    def ref(self) -> str:
        """The reference a memory line carries (CTX7-06): E<seq> for an event, the claim id for hearsay, "" otherwise."""
        if self.hearsay:
            return self.claim
        return f"E{self.seq}" if self.seq >= 0 else ""

    def line(self, now: int) -> str:
        if self.kind == "history":                          # a cumulative summary has no single date
            return f"{self.id}: {self.text}"
        days = cal.day(now) - cal.day(self.t)               # calendar days, as /codex and /chronicle count them
        when = "earlier today" if days == 0 else ("yesterday" if days == 1 else f"{days} days ago")
        if self.hearsay:                                    # heard, not lived: the line says so (MEM7-01)
            return f"{self.id} ({when}, heard): {self.text}"
        return f"{self.id} ({when}): {self.text}"


def cues(w, text: str, targets: list[str]) -> dict:
    present = [p["id"] for p in w.present()]
    low = text.lower()
    padded = " " + re.sub(r"[^a-z0-9']+", " ", low) + " "   # word boundaries become spaces: one substring test per name
    named = []
    for e in w.state["entities"].values():
        if e.get("type") in ("npc", "loc", "faction", "thread") and e["id"] not in present:
            for n in {e["name"], e.get("short") or ""}:
                key = " " + re.sub(r"[^a-z0-9']+", " ", n.lower()).strip() + " "
                if len(key) > 4 and key in padded:
                    named.append(e["id"])
                    break
    generic = set(RC["generic_words"])                    # memory-talk words match every conversation: not cues
    words = list(dict.fromkeys(s for s in (stem(x) for x in re.findall(r"[a-z']{4,}", low) if x not in generic) if len(s) >= 3))
    asked = any(x in RC["history"]["memory_words"] for x in re.findall(r"[a-z']+", low))
    return {"present": present, "targets": list(targets), "named": named, "words": words[:8], "here": w.ent(w.pc)["loc"],
            "memory_talk": asked}


def stem(word: str) -> str:
    """A word without its possessive and its commonest endings ("brother's" -> "brother", "fevers" -> "fever",
    "borrowing" -> "borrow"), so a memory is found whatever form the player used (HUM-15)."""
    w = re.sub(r"'s?$", "", word.lower())
    for suf in ("ing", "ed", "es", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4 and not w.endswith("ss"):
            return w[:-len(suf)]
    return w


_IRREGULAR = {"goes": "go", "has": "have", "does": "do", "is": "are", "was": "were"}
_YOU_VERB = re.compile(r"(^|[.;,:!?] |\b(?:and|then) )([Yy]ou) ([a-z]+s)\b")


def _you_verb(m: re.Match) -> str:
    """After 'you' a third-person verb loses its -s: 'you goes' -> 'you go', 'you pays' -> 'you pay'."""
    v = m.group(3)
    if v in _IRREGULAR:
        base = _IRREGULAR[v]
    elif v.endswith("ies"):
        base = v[:-3] + "y"
    elif v.endswith(("sses", "shes", "ches", "xes", "zes")):
        base = v[:-2]
    elif v.endswith(("ss", "us", "is")):
        return m.group(0)                                   # a noun or an already-plain word
    else:
        base = v[:-1]
    return f"{m.group(1)}{m.group(2)} {base}"


def pc_label(w, viewer: str) -> str:
    """How `viewer` refers to the PC: "you" for the PC; for a person, the name only once the PC has given it
    (speech may not use an unshared name, and "the PC" is a meta word), else "this stranger"."""
    if viewer == w.pc:
        return "you"
    return w.ent(w.pc)["name"] if w.pc in w.state.get("names_known", {}).get(viewer, ()) else "this stranger"


_PC_REF = re.compile(r"\b(?:([Tt]he) )?PC\b(?!-)('s)?")


def _pc_ref(m: re.Match, label: str) -> str:
    """'the PC' / 'The PC's' / 'PC' as the viewer says it: you, your, this stranger's, the PC's name."""
    poss = bool(m.group(2))
    out = ("your" if poss else "you") if label == "you" else label + ("'s" if poss else "")
    return out[:1].upper() + out[1:] if m.group(1) == "The" else out


def _name(w, eid: str | None, viewer: str) -> str:
    if eid == w.pc:
        return pc_label(w, viewer)
    e = w.state["entities"].get(eid or "", {})
    return e.get("short") or e.get("name", "someone")


def _promise_text(w, ev_kind: str, payload: dict, viewer: str) -> str | None:
    """A promise, its keeping or its breaking, read from the payload instead of the generic summary."""
    if ev_kind == "promise":
        holder, other, wording = payload.get("holder"), payload.get("counterparty"), payload.get("wording")
        verb = "promised"
    else:
        item = w.state.get("open_items", {}).get(payload.get("item_id"), {})
        holder, other, wording = item.get("holder"), item.get("counterparty"), item.get("wording")
        verb = "kept the promise to" if ev_kind == "fulfil" else "broke the promise to"
    if not (holder and other and wording):
        return None
    return f'{_name(w, holder, viewer)} {verb} {_name(w, other, viewer)}: "{wording[:120]}"'


def render_text(w, ev_kind: str, summary: str, payload: dict, viewer: str, mask=None) -> str:
    """One memory line from `viewer`'s side. For the PC, "you" is the PC. For an NPC viewer nobody is "you": the
    PC is named (or "this stranger" until they have given a name) and the NPC is called by its short name, so the
    line cannot read as the NPC's own words credited to the PC. `mask` is a `codex.masker` of the same state, built
    once by a caller that renders many lines (the name pattern is a regex over every person: R7-P)."""
    pc = w.ent(w.pc)
    text = summary
    pcv = viewer == w.pc
    if ev_kind == "utterance" and payload.get("text"):
        to = payload.get("listener")                      # W1-RC2: one who overheard two others says to whom it was said
        third = viewer != w.pc and to and viewer not in (to, payload.get("speaker"))
        said = payload["text"]
        lead = re.match(r'^[A-Z][^"“]{3,80}[.:]\s*["“](.+?)["”]?$', said, re.S)
        if lead:                                          # 'The innkeeper comes over to you. "Oi!"': what was said is the quoted part
            said = lead.group(1)
        if len(said) > 140:                               # cut at a word, and marked as cut: never a word broken off as if whole
            said = said[:140].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        text = f'{_name(w, payload.get("speaker"), viewer)} said{(" to " + _name(w, to, viewer)) if third else ""}: "{said}"'
    elif ev_kind in ("promise", "fulfil", "break_promise"):
        text = _promise_text(w, ev_kind, payload, viewer) or summary
    elif ev_kind == "transfer" and payload.get("itype") in COIN and payload.get("for") and payload["for"] not in RC["transfer_for_unsaid"] \
            and f" for {payload['for']}" not in text:
        text = f"{text} for {str(payload['for']).replace('_', ' ')}"   # what the coin bought: "you pay the innkeeper 1 copper for ale"
    label = pc_label(w, viewer)
    text = _PC_REF.sub(lambda m: _pc_ref(m, label), text)       # "the PC" is one reference: "you", never "the you"
    text = re.sub(rf"\b{re.escape(pc['name'])}\b", label, text)
    if pcv:
        text = _YOU_VERB.sub(_you_verb, text)
    if mask is not None:                                  # every line is narrator-facing (the PC's memories, an NPC's in a
        return mask(text)                                 # speech plan): no unmet names
    from .codex import mask_names
    return mask_names(text, w.state, w.state.get("names_known", {}).get(w.pc, ()), w.pc)


def _deed_text(w, kind: str, payload: dict, who: tuple, body: dict, viewer: str) -> str | None:
    """A memory line for a deed or a movement from its own record, for an NPC viewer (W1-RC): who struck whom, or who
    was hurt by what; who went where. None for any other kind (its rendered summary stands)."""
    place = w.state["entities"].get(body.get("location_id") or "", {}).get("name")
    at = f" at {place}" if place else ""
    if kind == "damage":
        target = payload.get("entity")
        actor = who[0] if who and who[0] != target else None
        if actor:
            return f"{_name(w, actor, viewer)} struck {_name(w, target, viewer)}{at}"
        src = str(payload.get("source") or "").strip()
        return f"{_name(w, target, viewer)} was hurt{(' by ' + src) if src else ''}{at}"
    if kind == "transfer" and payload.get("from") and payload.get("to") and not payload.get("covert"):
        what = f"{payload.get('qty', '')} {str(payload.get('itype') or payload.get('item') or '').replace('_', ' ')}".strip()
        a, b = _name(w, payload["from"], viewer), _name(w, payload["to"], viewer)
        if who and who[0] == payload["to"]:              # the receiver acted: a taking
            return f"{b} took {what} from {a}{at}"
        why = payload.get("for")
        return f"{a} gave {b} {what}{(' as a ' + why) if why in ('gift', 'loan') else ''}{at}"
    if kind == "move" and payload.get("entity"):
        frm = w.state["entities"].get(payload.get("from") or "", {}).get("name")
        to = w.state["entities"].get(payload.get("to") or "", {}).get("name")
        if to:
            return f"{_name(w, payload['entity'], viewer)} left{(' ' + frm) if frm else ''} for {to}"
    return None


def _candidates(mem: MEM.MemoryService, viewer: str | None, c: dict) -> dict[int, float]:
    """seq -> cue match in [0, 1]."""
    db = mem.db
    out: dict[int, float] = {}
    focus = list(dict.fromkeys(c["targets"] + c["named"] + c["present"]))
    for i, ent in enumerate(focus):
        weight = 1.0 if ent in c["targets"] or ent in c["named"] else 0.6
        skip = ",".join("?" * len(RC["skip_kinds"]))      # filter before the limit, so busy off-screen lives cannot crowd out memories
        seen = " AND EXISTS (SELECT 1 FROM observation o WHERE o.seq = ee.seq AND o.entity_id = ?)" if viewer else ""
        rows = db.execute(f"SELECT ee.seq FROM event_entity ee JOIN event e ON e.seq = ee.seq WHERE ee.entity_id=? "
                          f"AND e.kind NOT IN ({skip}){seen} ORDER BY ee.seq DESC LIMIT ?",
                          (ent, *RC["skip_kinds"], *([viewer] if viewer else []), RC["candidate_limit"]))
        for (seq,) in rows:
            out[seq] = max(out.get(seq, 0), weight)
        # and the most important moments with them, however old: years of small talk must not bury a first meeting
        # driven by the (rare) important events, not by every event with this person: constant as history grows
        smin = int(RC["salient_min"])
        hint = " INDEXED BY event_salient" if smin >= 3 else ""   # the partial index covers salience >= 3
        rows = db.execute(f"SELECT e.seq FROM event e{hint} JOIN event_entity ee ON ee.entity_id=? AND ee.seq = e.seq "
                          f"WHERE e.salience >= {smin} AND e.kind NOT IN ({skip}){seen.replace('ee.seq', 'e.seq')} "
                          f"ORDER BY e.salience DESC, e.seq DESC LIMIT ?",
                          (ent, *RC["skip_kinds"], *([viewer] if viewer else []), RC["salient_limit"]))
        for (seq,) in rows:
            out[seq] = max(out.get(seq, 0), weight)
        # the same by the moment's memory weight (MEM7-03 class salience: a gift, a loan, an insult recorded at call-site
        # salience 1 is still a weighty moment): an old one must not drop out of reach behind the newest window (R7-F1)
        rows = db.execute(f"SELECT ee.seq FROM event_entity ee JOIN memory_class mc ON mc.seq = ee.seq JOIN event e ON e.seq = ee.seq "
                          f"WHERE ee.entity_id=? AND mc.sal >= {smin} AND e.kind NOT IN ({skip}){seen} "
                          f"ORDER BY mc.sal DESC, ee.seq DESC LIMIT ?",
                          (ent, *RC["skip_kinds"], *([viewer] if viewer else []), RC["salient_limit"]))
        for (seq,) in rows:
            out[seq] = max(out.get(seq, 0), weight)
    if c["words"]:
        q = " OR ".join(f'"{x}"*' for x in c["words"])   # a prefix: "fever" finds "fevers", "borrow" finds "borrowed"
        for (seq,) in db.execute("SELECT seq FROM fts_events WHERE fts_events MATCH ? ORDER BY rank LIMIT ?", (q, RC["fts_limit"])):
            out[int(seq)] = max(out.get(int(seq), 0), RC["keyword_match"])   # an exact word beats mere involvement (1.0)
    return out


HELD_STATUS = ("open", "broken")                         # an obligation still carried: not yet kept, or broken and unsettled


def held(mem: MEM.MemoryService, w, viewer: str) -> set[int]:
    """What `viewer` carries about the PC right now (PIPE-07, MEM7-04): the causes of their emotional traces toward the
    PC, the causes of their current relationship reasons, and the events that made the obligations between them that
    are still open. While held, these are recallable whatever their age: a lender does not forget a debt they are
    still owed."""
    out: set[int] = set()
    for t in w.state.get("traces", {}).get(viewer, []):
        if t.get("target") in (w.pc, None) and isinstance(t.get("cause"), int):
            out.add(t["cause"])
    rel = w.state["relationships"].get(f"{viewer}|{w.pc}") or {}
    relates = [x[1] for rs in rel.get("reasons", {}).values() for x in rs]
    if relates:
        q = ",".join("?" * len(relates))
        out |= {s for (s,) in mem.db.execute(f"SELECT cause FROM cause WHERE effect IN ({q})", relates)}
    for i in w.state.get("open_items", {}).values():
        if {i.get("holder"), i.get("counterparty")} == {viewer, w.pc} and isinstance(i.get("event_seq"), int) \
                and i.get("status", "open") in HELD_STATUS:
            out.add(i["event_seq"])
    return out


def _add_held(mem: MEM.MemoryService, w, viewer: str, c: dict, cand: dict[int, float], hold: set[int] | None = None) -> None:
    """PIPE-07: what a person carries about the PC stays reachable however much chatter follows it: it joins the
    candidates (small and already in state), not only the newest events of each entity."""
    if w.pc not in c["targets"] and w.pc not in c["present"]:
        return
    for seq in (held(mem, w, viewer) if hold is None else hold):
        cand[seq] = max(cand.get(seq, 0), RC["held_match"])


def own_line_kept(payload: dict, sal: int, seq: int, hold: set[int]) -> bool:
    """A person's own line is a memory of the PC when it did something between them (MEM7-02): it introduced them
    (names_known changed), passed on or denied a claim, is the cause of something they still carry, or is one of the
    acts a person keeps (a lie, an apology, a promise; PIPE-04). Their small talk is not."""
    OL = RC["own_lines"]
    act = payload.get("act")
    return bool(payload.get("introduce") or payload.get("claims")) or seq in hold or act in OL["acts"] \
        or ((sal or 0) >= OL["min_salience"] and act not in OL["never"])


def _who(w, kind: str, payload: dict, participants=()) -> tuple:
    """(actor, other) of an event, from its payload: who spoke to whom, gave to whom, promised whom. Any other kind
    (a blow, a theft) is read from its participants' roles: the actor, then the target."""
    if kind in ("utterance", "tell"):
        return (payload.get("speaker"), payload.get("listener"))
    if kind == "transfer":
        return (payload.get("from"), payload.get("to"))
    if kind == "promise":
        return (payload.get("holder"), payload.get("counterparty"))
    if kind in ("fulfil", "break_promise"):
        item = w.state.get("open_items", {}).get(payload.get("item_id"), {})
        return (item.get("holder"), item.get("counterparty"))
    by: dict = {}
    for p in participants or ():
        by.setdefault(p.get("role"), p.get("id"))
    if by.get("actor"):
        return (by.get("actor"), by.get("target"))
    if kind == "damage" and by.get("target"):             # an accident: no one did it, someone was hurt (W1-RC)
        return (None, by.get("target"))
    return ()


COIN = ("copper", "silver", "gold")


def _tag(mem: MEM.MemoryService, w, seq: int, kind: str, payload: dict) -> tuple[str, bool]:
    """(tag, coin) of an event: what a hand-over or a promise was, from its payload, so a memory answer can tell a loan
    from a purchase (RV6-02). A promise to "Repay" is a debt; a transfer's `for` says loan, debt (a repayment) or a
    payment (goods, rent, a fine); goods handed over right after their matching payment are the other half of a sale."""
    if kind in ("promise", "fulfil", "break_promise"):
        item = payload if kind == "promise" else w.state.get("open_items", {}).get(payload.get("item_id"), {})
        debt = str(item.get("wording") or "").startswith("Repay ")
        return ("debt" if debt else ""), debt
    if kind != "transfer":
        return "", False
    coin = (payload.get("itype") or "") in COIN
    why = payload.get("for")
    if why in ("loan", "debt"):
        return why, coin
    if why and why != "gift":
        return "pay", coin
    row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq - 1,)).fetchone() if getattr(mem.store, "live_seq", lambda _s: True)(seq - 1) else None
    prev = json.loads(row[0]) if row else {}
    pp = prev.get("payload", {})
    if (prev.get("kind") == "transfer" and pp.get("from") == payload.get("to") and pp.get("to") == payload.get("from")
            and pp.get("for") and pp.get("for") == (payload.get("itype") or payload.get("item"))):
        return "sale", coin
    row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq + 1,)).fetchone() if getattr(mem.store, "live_seq", lambda _s: True)(seq + 1) else None
    nxt = json.loads(row[0]) if row else {}
    np_ = nxt.get("payload", {})                          # coin handed over against a promise to repay it: a loan
    if nxt.get("kind") == "promise" and str(np_.get("wording") or "").startswith("Repay ") \
            and np_.get("holder") == payload.get("to") and np_.get("counterparty") == payload.get("from"):
        return "loan", coin
    return "", coin


def _pc_knows(mem: MEM.MemoryService, w, seq: int, payload: dict) -> bool:
    """The PC holds the claim this secret event is about, or perceived the event itself."""
    cid = payload.get("claim_id")
    if cid and getattr(w, "holds", None) and w.holds(w.pc, cid):
        return True
    return mem.db.execute("SELECT 1 FROM observation WHERE entity_id=? AND seq=?", (w.pc, seq)).fetchone() is not None


def packet(mem: MEM.MemoryService, w, viewer: str | None, c: dict, k: int, exclude_after: int | None = None) -> list[Evidence]:
    """Evidence for `viewer` (the PC, an NPC, or None for the truth-seeing referee)."""
    now = w.now
    cand = _candidates(mem, viewer, c)
    traces = {t["cause"] for t in w.state.get("traces", {}).get(viewer or "", [])}
    hold: set[int] = set()
    if viewer and viewer != w.pc:
        hold = held(mem, w, viewer)
        _add_held(mem, w, viewer, c, cand, hold)
    if not cand:
        return []
    shared_with = set(c["present"]) | {w.pc}
    rows = []
    qmarks = ",".join("?" * len(cand))
    events = {r[0]: r for r in mem.db.execute(          # the class weight of a moment, not only its call site's (MEM7-03)
        f"SELECT e.seq, e.t_start, e.kind, e.summary, max(e.salience, COALESCE(mc.sal, 0)) FROM event e "
        f"LEFT JOIN memory_class mc ON mc.seq = e.seq WHERE e.seq IN ({qmarks})", list(cand))}
    obs = {}
    if viewer:
        obs = dict(mem.db.execute(f"SELECT seq, mode FROM observation WHERE entity_id=? AND seq IN ({qmarks})", [viewer, *cand]))
    involved = {}
    for seq, eid in mem.db.execute(f"SELECT seq, entity_id FROM event_entity WHERE seq IN ({qmarks})", list(cand)):
        involved.setdefault(seq, set()).add(eid)
    npc_view = bool(viewer) and viewer != w.pc
    acts = _acts(mem, [s for s, e in events.items() if e[2] == "utterance"]) if npc_view else {}
    for seq, match in cand.items():
        if seq not in events or (exclude_after is not None and seq > exclude_after):
            continue
        _, t, kind, summary, sal = events[seq]
        if kind in RC["skip_kinds"]:
            continue
        if npc_view and kind == "utterance":
            fresh = now - t < RC["conversation_minutes"] and not c.get("memory_talk") and match < RC["keyword_match"]
            act, speaker, pl = acts.get(seq, (None, None, {}))
            own = speaker == viewer and not own_line_kept(pl, sal, seq, hold)
            if fresh or own:
                continue                                      # this conversation is in the plan's `recent`; a person's small talk is not what they
                                                              # recall of the PC, but their own lie, apology, promise or introduction is (PIPE-04)
        if viewer:
            if seq not in obs:
                continue                                      # never perceived: not theirs to recall
            st = MEM.strength(obs[seq], sal or 0, now - t, seq in traces)
            if st < MEM.MR["recall_threshold"]:
                if seq not in hold:
                    continue
                st = MEM.MR["recall_threshold"]               # held (an open debt, a live grudge): recallable at any age (MEM7-04)
        else:
            st = 1.0
        shared = 1.0 if len(involved.get(seq, set()) & shared_with) >= 2 else 0.0
        wts = RC["weights"]
        score = wts["strength"] * st + wts["cue"] * match + wts["salience"] * (sal or 0) / 5 + wts["shared"] * shared
        if npc_view:                                          # a gift, a promise, a blow outranks chatter in what a person recalls
            nc = RC["npc_class"]
            score += nc["weight"] * (nc["acts"].get(acts.get(seq, (None, None, {}))[0], 0.0) if kind == "utterance" else nc["kinds"].get(kind, 0.0))
        if score >= RC["min_score"]:
            rows.append((score, seq, t, kind, summary, st, match, sal or 0))
    rows.sort(key=lambda r: (-r[0], -r[1]))
    # whoever the player asks about gets half the slots first, led by their most important moment (a first meeting
    # must not lose to their latest small talk); chatter with bystanders must not crowd them out either
    if c["targets"] or c["named"]:
        asked_ids = set(c["targets"]) | set(c["named"])
        theirs = [r for r in rows if involved.get(r[1], set()) & asked_ids]   # actual involvement, not a cue score
        key = max((r for r in theirs if r[7] >= RC["salient_min"]), key=lambda r: (r[7], r[6], r[0]), default=None)   # equal weight: the moment the question is about if not npc_view else None
        # R7-F1: every weighty moment with them (memory salience at or above salient_min: never chatter) comes before
        # anyone else's, by weight: with MEM7-03's class salience the viewer's own gifts and quarrels with bystanders
        # score as high as a moment with the person asked about, and a witnessed one (role-weighted strength) lost to
        # them in the by-score half. The player's own words keep a share (an exact word they used, not about them).
        # the viewer's own words come after what was done, and only the acts a person keeps (own_lines.acts: a lie, an
        # apology, a confession); their own introduction stays recallable (MEM7-02) but competes by score, as before
        own = {s for s, a in acts.items() if a[1] == viewer}
        kept = {s for s in own if acts[s][0] in RC["own_lines"]["acts"]}
        weighty = sorted((r for r in theirs if r is not key and r[7] >= RC["salient_min"] and (r[1] not in own or r[1] in kept)),
                         key=lambda r: (r[1] in own, -r[7], -r[0], -r[1]))
        first = ([key] if key else [])
        words = [r for r in rows if r[6] >= RC["keyword_match"] and r not in theirs][:max(1, k // 2)]
        share = [r for r in theirs if r is not key and r not in weighty][:max(0, max(1, k // 2) - len(first) - len(weighty))]
        asked = first + words + weighty + share
    else:
        asked = []
    rows = asked + [r for r in rows if r not in asked]
    out = _evidence(mem, w, viewer, [(score, seq, t, kind, summary, st, sal) for score, seq, t, kind, summary, st, _, sal
                                     in rows[:k * RC["dedupe_scan"]]], k)
    if npc_view:
        hist = _history(mem, w, viewer, c)
        if hist:
            out.append(Evidence(f"e{len(out) + 1}", -1, now, "history", hist, 1.0, 0.0))
    return out


def _evidence(mem: MEM.MemoryService, w, viewer: str | None, rows: list[tuple], k: int, extra: dict | None = None) -> list[Evidence]:
    """Evidence for (score, seq, t, kind, summary, strength, salience) rows, in order, at most k: one line per distinct
    text, with the payload's pair, tag, carried claims, place and what changed hands (a transfer's item and purpose).
    `extra` (seq -> Evidence fields) adds what the caller knows of each row: its route, whether it is this conversation."""
    out, said = [], set()
    if extra is None:                                     # a promise whose keeping or breaking is also here is one moment, told
        rows = _settled_once(mem, rows)                   # by the later event, which quotes it (R7-F1)
    bonds = bond_weights(mem, w, viewer) if viewer and viewer != w.pc and rows else {}
    from .codex import masker                             # one name mask for every line rendered here (the same state)
    mask = masker(w.state, w.state.get("names_known", {}).get(w.pc, ()), w.pc) if rows else None
    for score, seq, t, kind, summary, st, sal in rows:
        body = json.loads(mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0])
        payload = body.get("payload", {})
        if viewer and viewer != w.pc and body.get("visibility") == "secret" and not _pc_knows(mem, w, seq, payload):
            continue                                      # an NPC's secret (or someone's) reaches the narrator only once the PC knows it
        text = render_text(w, kind, summary, payload, viewer or w.pc, mask)
        who = _who(w, kind, payload, body.get("participants"))
        if viewer and viewer != w.pc and not any(x and _name(w, x, viewer).lower() in text.lower() for x in who):
            told = _deed_text(w, kind, payload, who, body, viewer)   # what was done, by whom, to whom, read from the record when
            if told:                                                 # the summary names no one ("someone is hurt": W1-RC)
                text = mask(told) if mask is not None else told
        key = text if extra is None else (text, who, body.get("location_id"))   # the same line said a hundred times is one
        if key in said:                                   # memory, not k; in the knowledge pool, the same words to two people,
            continue                                      # or in two places, are two moments (W1-RC: "the insult at the gate")
        said.add(key)
        tag, coin = _tag(mem, w, seq, kind, payload)
        parties = tuple(dict.fromkeys([x for x in who if x] + [p["id"] for p in body.get("participants", []) if p.get("id")]))
        carried = tuple(dict.fromkeys(([payload["claim_id"]] if payload.get("claim_id") else []) + list(payload.get("claims") or [])))
        why = payload.get("for") if payload.get("for") not in ("loan", "debt", "gift") else None   # those are its tag
        what = " ".join(x for x in (payload.get("itype") or payload.get("item"), why) if isinstance(x, str) and x)
        out.append(Evidence(f"e{len(out) + 1}", seq, t, kind, text, round(st, 3), round(score, 3), payload.get("act") or "",
                            who, int(sal or 0), payload.get("claim_id") or "", parties, tag, coin, carried,
                            body.get("location_id") or "", what, **(extra or {}).get(seq, {}), **_typed(body), bond=bonds.get(seq, 0)))
        if len(out) == k:
            break
    return out


def bond_weights(mem: MEM.MemoryService, w, viewer: str) -> dict[int, int]:
    """seq -> how much of `viewer`'s current standing toward the PC that event caused: the size of each relationship
    reason they hold (project keeps the strongest few per axis), credited to the event the change cites (the cause
    table). A kept promise that earned trust weighs more than a coin that earned a little warmth (R7-F1, TB)."""
    rel = w.state.get("relationships", {}).get(f"{viewer}|{w.pc}") or {}
    by_relate: dict[int, int] = {}
    for rs in rel.get("reasons", {}).values():
        for x in rs:
            by_relate[x[1]] = by_relate.get(x[1], 0) + int(x[0])
    if not by_relate:
        return {}
    q = ",".join("?" * len(by_relate))
    out: dict[int, int] = {}
    for eff, cause in mem.db.execute(f"SELECT effect, cause FROM cause WHERE effect IN ({q})", list(by_relate)):
        out[cause] = out.get(cause, 0) + by_relate[eff]
    return out


def _settled_once(mem: MEM.MemoryService, rows: list[tuple]) -> list[tuple]:
    """Rows with each promise that is kept or broken among them folded into that keeping or breaking, at the earlier of
    the two places: the packet holds the obligation once, as its outcome."""
    def item(seq, key):
        return json.loads(mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0]).get("payload", {}).get(key)
    outcome = {item(r[1], "item_id"): r for r in rows if r[3] in ("fulfil", "break_promise")}
    if not outcome:
        return rows
    out, done = [], set()
    for r in rows:
        if r[3] == "promise" and item(r[1], "id") in outcome:
            r = outcome[item(r[1], "id")]
        if r[1] not in done:
            done.add(r[1])
            out.append(r)
    return out


def _typed(body: dict) -> dict:
    """Classes an event states about itself (MEM7-09): an attempt says what was tried; a hand-over whose receiver is the
    one who acted (a taking) or that went unnoticed is not a gift. Other kinds are read by speech.event_classes."""
    from .index import memory_class
    T = RC["typed_classes"]
    cls = memory_class(body)
    if cls not in T:
        return {}
    out = {"classes": frozenset(T[cls])}
    p = body.get("payload", {})
    if cls in ("transfer:take", "transfer:covert"):       # the receiver took it: they are the doer, the one it was taken from the target
        out["roles"] = {"actor": p.get("to"), "target": p.get("from"), "taker": p.get("to")}
    return out


def _route(mode: str) -> str:
    return "participant" if mode in ("actor", "target") else "witnessed"


ANYONE = "*"                                            # in `about`: moments with anyone, not only with the PC (W1-RC)
WHEREABOUTS = "whereabouts"                             # in `classes`: where the viewer last saw each `about` person (W1-RC)


def shared(mem: MEM.MemoryService, w, viewer: str, limit: int, classes=None, about=None, seqs=()) -> list[Evidence]:
    """RF1b, MEM7-05: what `viewer` remembers of the moments they perceived with the PC (or with `about`, entity ids),
    retrieved by typed class, not by recency, so a loan is not buried under a hundred exchanges of small talk: for each
    class asked (`classes`: index.memory_class values) the newest `limit` moments of that class; the newest moments that
    are not chatter; the newest few of anything; and what the viewer holds (an open debt, a live grudge), which no age or
    crowd can drop (MEM7-04). Strength still filters (old small talk fades), held moments excepted. Lines of the current
    conversation are kept, not dropped as fresh (MEM7-06): the answer marks them `fresh` and says they were just now."""
    db = mem.db
    anyone = ANYONE in (about or ())                      # a witness is asked about others: every moment they perceived (W1-RC)
    about = list(dict.fromkeys([w.pc] + [x for x in (about or ()) if x and x != viewer and x != ANYONE]))
    hold = held(mem, w, viewer)
    skip = list(RC["skip_kinds"])
    chatter = [f"utterance:{a}" for a in RC["chatter_acts"]]
    qa = ",".join("?" * len(about))
    base = ("SELECT DISTINCT e.seq, e.t_start, e.kind, e.summary, max(e.salience, mc.sal), o.mode FROM observation o "
            "JOIN memory_class mc ON mc.seq = o.seq JOIN event e ON e.seq = o.seq "
            "WHERE o.entity_id = ? {party}AND {where} ORDER BY {order} LIMIT ?")
    with_them = f"AND EXISTS (SELECT 1 FROM event_entity b WHERE b.seq = o.seq AND b.entity_id IN ({qa})) "
    found: dict[int, tuple] = {}
    newest, weight = "o.seq DESC", "max(e.salience, mc.sal) DESC, o.seq DESC"
    groups = [("mc.cls NOT IN ({})".format(",".join("?" * len(skip + chatter))), skip + chatter, limit * 3, newest),
              ("mc.cls NOT IN ({})".format(",".join("?" * len(skip))), skip, limit, newest),
              # R7-F1: the weightiest moments, however old: thousands of turns of later talk must not push a gift, a quarrel
              # or a blow out of a recency window (age is for the forgetting curve to judge, not the retrieval)
              ("max(e.salience, mc.sal) >= ? AND mc.cls NOT IN ({})".format(",".join("?" * len(skip))), [RC["salient_min"], *skip], limit, weight)]
    # per class asked: all of that class with these people up to class_limit, so a question that tells one old moment from
    # many newer ones of its kind (by its amount, its place, its hour, or "the first") still finds it (R7-F1)
    groups += [("mc.cls = ?", [c], max(limit, RC["class_limit"]), newest) for c in sorted(set(classes or ())) if c not in skip
               and c != WHEREABOUTS]
    # with the people asked about (and the PC) first; then, when the question is about anyone (a witness asked what they
    # saw of others, W1-RC), every moment the viewer perceived, by the same groups
    for party, pargs in [(with_them, about)] + ([("", [])] if anyone else []):
        for where, args, n, order in groups:
            for r in db.execute(base.replace("{party}", party).replace("{where}", where).replace("{order}", order),
                                [viewer, *pargs, *args, n]):
                found.setdefault(r[0], r)
    fetch = hold | {s for s in (seqs or ()) if isinstance(s, int)}   # an event asked about by id is fetched by id (it is still
    if fetch:                                                         # subject to the forgetting curve below)
        q = ",".join("?" * len(fetch))
        for r in db.execute(f"SELECT e.seq, e.t_start, e.kind, e.summary, max(e.salience, COALESCE(mc.sal, 0)), o.mode FROM event e "
                            f"JOIN observation o ON o.seq = e.seq AND o.entity_id = ? LEFT JOIN memory_class mc ON mc.seq = e.seq "
                            f"WHERE e.seq IN ({q})", [viewer, *sorted(fetch)]):
            found.setdefault(r[0], r)
    traces = {t["cause"] for t in w.state.get("traces", {}).get(viewer, [])}
    keep, extra = [], {}
    for seq, t, kind, summary, sal, mode in sorted(found.values(), key=lambda r: -r[0]):
        if kind in skip:
            continue
        if kind == "utterance":                           # their own small talk is not a memory of the PC (as in `packet`)
            pl = json.loads(mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0]).get("payload", {})
            if pl.get("speaker") == viewer and not own_line_kept(pl, sal, seq, hold):
                continue
        st = MEM.strength(mode, sal or 0, w.now - t, seq in traces)
        if st < MEM.MR["recall_threshold"]:
            if seq not in hold:
                continue
            st = MEM.MR["recall_threshold"]
        keep.append((0.0, seq, t, kind, summary, st, sal))
        extra[seq] = {"route": _route(mode)}
    return _evidence(mem, w, viewer, keep, len(keep), extra)


_TOLD = {"witnessed": "witnessed", "inferred": "inferred", "told": "told", "told_trusted": "told", "overheard": "told", "read": "told"}


def deed_parts(c: dict, src_body: dict | None = None) -> tuple[frozenset, dict]:
    """(classes, role -> entity id) of what a claim reports, from its deed and the ids it names (MEM7-01, MEM7-13). A
    claim without ids knows who it is about (the doer of every reported deed but a loss) and, when it names the event
    it reports (`src_body`), who that event was done to; never who did a loss (the victim does not know the thief)."""
    deed = c.get("deed") or ("loss" if c.get("kind") == "loss" else "")
    D = RC["deeds"].get(deed, {})
    ids = dict(c.get("ids") or {})
    if not ids and c.get("about"):
        ids = {"target" if deed == "loss" else "actor": c["about"]}
        if src_body and deed != "loss":
            p = src_body.get("payload", {})
            other = {"transfer": p.get("from") if p.get("to") == c["about"] else p.get("to"),
                     "utterance": p.get("listener")}.get(src_body.get("kind")) or \
                next((x["id"] for x in src_body.get("participants", []) if x["role"] == "target"), None)
            if other and other != c["about"]:
                ids["target"] = other
    roles = {}
    for side in ("actor", "target"):
        if ids.get(side):
            roles[side] = ids[side]
            for r in D.get(side, ()):
                roles[r] = ids[side]
    return frozenset(D.get("classes", ())), roles


_INDEX_TO_CLASS: dict = {}


def _event_parts(body: dict, roles: dict) -> tuple[frozenset, dict]:
    """(memory classes, roles) of the event a claim reports, from the event's own record: its index class read back to
    the memory classes it can be (rules/recall.json class_index), and its doer and the one it was done to (W1-RC2)."""
    from . import index as IDX
    if not _INDEX_TO_CLASS:
        for m, ks in RC["class_index"].items():
            if not m.startswith("_"):
                for k in ks:
                    _INDEX_TO_CLASS.setdefault(k, set()).add(m)
    classes = frozenset(_INDEX_TO_CLASS.get(IDX.memory_class(body), ()))
    p = body.get("payload", {})
    parts = {x["role"]: x["id"] for x in body.get("participants", [])}
    actor = p.get("speaker") or p.get("from") or parts.get("actor")
    target = p.get("listener") or p.get("to") or parts.get("target") or (p.get("entity") if body.get("kind") == "damage" else None)
    out = dict(roles)
    if actor and "actor" not in out:
        out["actor"] = actor
    if target and target != actor and "target" not in out:
        out["target"] = target
    return classes, out


def _teller(mem: MEM.MemoryService, seq) -> str | None:
    if not isinstance(seq, int):
        return None
    row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
    body = json.loads(row[0]) if row else {}
    return body.get("payload", {}).get("speaker") if body.get("kind") == "tell" else None


def beliefs(mem: MEM.MemoryService, w, viewer: str, about=None) -> list[Evidence]:
    """MEM7-01: what `viewer` has learned second-hand, as evidence a memory answer can rest on: every claim they hold (an
    open belief they have not rejected) and every piece of talk that has reached them through the place layer
    (knows.place_layer, the rule knows() uses), each with its route, who told them or the town it is talk in, and how
    sure they are. Only a claim that reports a deed, or is about the PC or `about`, is a memory of anyone; with ANYONE in
    `about` every claim they hold is (a price, an office, a public piece of news: W1-RC). Each carries when they learned
    it, and a claim they hold whose fact a later claim of theirs replaced is marked `superseded` (`rivals`)."""
    from . import knows as K
    st = w.state
    claims = st.get("claims", {})
    anyone = ANYONE in (about or ())
    want = {w.pc} | set(about or ())
    out: list[Evidence] = []
    seen: set[str] = set()
    names_: dict = {}                                     # full names of people -> ids, for the people a claim's words name
    for k, e in st["entities"].items():
        if e.get("type") in ("npc", "pc") and len(e.get("name") or "") > 3:
            names_.setdefault(e["name"].lower(), set()).add(k)
    name_rx = re.compile(r"\b(" + "|".join(re.escape(n) for n in sorted(names_, key=len, reverse=True)) + r")\b") if names_ else None

    def named(text: str) -> list[str]:
        """The people a claim's own words name in full (one person to a name): W1-RC2."""
        if name_rx is None:
            return []
        return sorted({i for m in name_rx.finditer(text.lower()) for i in names_[m.group(1)] if len(names_[m.group(1)]) == 1})

    def add(cid: str, c: dict, route: str, by, conf: float, t: int, learned: int):
        root, hops = c, 0                                 # a retelling reports the event and people its original named
        while root.get("derived_from") in claims and hops < 8:
            root, hops = claims[root["derived_from"]], hops + 1
        if root is not c:
            c = {**{k: root[k] for k in ("ids", "event", "source_seq") if root.get(k) is not None}, **c}
        src = c.get("event") if isinstance(c.get("event"), int) else c.get("source_seq") if isinstance(c.get("source_seq"), int) else None
        body = None
        if src is not None and not (c.get("ids") and c.get("deed")):
            row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (src,)).fetchone()
            body = json.loads(row[0]) if row else None
        classes, roles = deed_parts(c, body if not c.get("ids") else None)
        if not classes and body is not None:              # W1-RC2: an account of a moment that names no deed ("Ola swung first")
            classes, roles = _event_parts(body, roles)    # is of the moment it names: its kind and the people in it
        parties = tuple(dict.fromkeys(v for v in roles.values() if v))
        parties += tuple(x for x in named(c.get("statement") or "") if x not in parties and x != viewer)   # the people it names
        seen.add(cid)
        if not (anyone or classes or c.get("about") in want or set(parties) & want):
            return
        if anyone and c.get("about") and c["about"] not in parties:   # what a claim is about is part of it (W1-RC)
            parties = parties + (c["about"],)
        who = (roles.get("actor"), roles.get("target")) if roles else ()
        if c.get("by") == viewer and route != "rumour":   # their own account of it (a witness's testimony): seen, not heard (R7-F1)
            route = "witnessed"
        kind = "talk" if route in ("rumour", "reputation") else "belief"
        sal = max([int(MEM.MR["class_salience"].get(x, 0)) for m in classes for x in RC["class_index"].get(m, ())] or [0])
        heard_at = (c.get("origin") or {}).get("place") or ""
        place_name = str((st["entities"].get(heard_at) or {}).get("name") or "").lower()
        if heard_at and c.get("about") != heard_at and not (place_name and place_name in c["statement"].lower()):
            heard_at = ""                                 # where talk started is not what it is about: "the miller owes me" said at the
                                                          # gate is no answer to a question about the gate (probe 2026-11-11)
        out.append(Evidence(f"h{len(out) + 1}", src if src is not None else -1, t, kind, c["statement"].rstrip("."), round(conf, 3), 0.0,
                            "", who, sal, cid, parties, "", False, (cid,), heard_at, "",
                            route=route, confidence=round(conf, 3), classes=classes, roles=roles, src=src, by=by, learned=learned))
    for b in st.get("beliefs", []):
        if b["holder_id"] != viewer or b["valid_to"] is not None or b.get("stance") == "false" or b["claim_id"] in seen:
            continue
        c = claims.get(b["claim_id"])
        if c:
            add(b["claim_id"], c, _TOLD.get(b.get("source_kind"), "told"), _teller(mem, b.get("source_event")), b.get("confidence", 1.0),
                (c.get("origin") or {}).get("t", b["valid_from"]), b["valid_from"])
    for cid, row in sorted(K.place_layer(st, viewer).items()):
        c = claims.get(cid)
        if c and cid not in seen:
            hops = row.get("hops", 0)
            add(cid, c, "reputation" if hops == 0 else "rumour", row["town"], K.corroborate([("rumor", hops)]),
                (c.get("origin") or {}).get("t", row["arrived"]), row["arrived"])
    rivals(w, out)
    return out


_NUM_WORDS: set = set()


def _value_tokens(w, c: dict) -> list[str]:
    """A claim's statement as tokens, each value it states (a number, a coin, the name of whom it is about) a slot."""
    if not _NUM_WORDS:
        _NUM_WORDS.update(json.loads((Path(__file__).resolve().parents[1] / "rules" / "speech.json").read_text())["conformity"]["number_words"])
    names = set()
    e = w.state["entities"].get(c.get("about") or "", {})
    for n in (e.get("name") or "", e.get("short") or ""):
        names |= set(re.findall(r"[a-z0-9']+", n.lower()))   # "Jikaazu al-Ziha": every word of it
    out: list[str] = []
    for tok in re.findall(r"[a-z0-9']+", (c.get("statement") or "").lower()):
        base = re.sub(r"'s$", "", tok)
        if base.isdigit() or base in _NUM_WORDS or base in COIN:
            out.append("#")
        elif base in names:
            if not out or out[-1] != "@":
                out.append("@")
        else:
            out.append(tok)
    return out


def rivals(w, evs: list[Evidence]) -> None:
    """W1-RC: of two claims a holder has that state one fact with a different value (a price, the person in an office:
    the same words but for a number, a coin or the name of whom each is about), the one learned later is the current
    one, and the earlier is marked superseded by it. A claim that reports a deed (a blow, an insult) is an event: two
    events never replace each other, nor does news of one place replace news of another (a place is not a value here).
    Retellings of one story are already closed by the projector (project._add_belief)."""
    claims = w.state.get("claims", {})
    by: dict = {}
    for e in evs:
        c = claims.get(e.claim) or {}
        if not e.claim or c.get("deed") or e.classes:
            continue
        toks = _value_tokens(w, c)
        if "#" in toks or "@" in toks:
            by.setdefault((c.get("kind") or "", tuple(toks)), []).append(e)
    for group in by.values():
        if len({e.claim for e in group}) < 2:
            continue
        group.sort(key=lambda e: ((e.learned if e.learned is not None else e.t), e.t))
        newest = group[-1]
        for e in group[:-1]:
            if e.claim != newest.claim:
                e.superseded = newest.claim


def whereabouts(mem: MEM.MemoryService, w, viewer: str, about) -> list[Evidence]:
    """W1-RC: where `viewer` last saw each person in `about`, as they saw it: the newest move of theirs the viewer
    perceived (seeing them go, and where to), or else the newest moment the viewer perceived them in, at its place. A
    location belief with its source (they saw it) and its time; never the person's place in canon. Not subject to the
    forgetting curve of chatter: people remember where a neighbour went."""
    out: list[Evidence] = []
    skip = ",".join("?" * len(RC["skip_kinds"]))
    for target in [x for x in (about or ()) if x and x not in (ANYONE, viewer)]:
        row = mem.db.execute(f"SELECT e.seq, e.t_start, e.kind, o.mode FROM event_entity ee JOIN event e ON e.seq = ee.seq "
                             f"JOIN observation o ON o.seq = e.seq AND o.entity_id = ? WHERE ee.entity_id = ? AND e.kind NOT IN ({skip}) "
                             f"ORDER BY e.seq DESC LIMIT 1", (viewer, target, *RC["skip_kinds"])).fetchone()
        if not row:
            continue
        seq, t, kind, mode = row
        body = json.loads(mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0])
        p = body.get("payload", {})
        if kind == "move" and p.get("entity") == target:
            loc, frm, how = p.get("to") or "", p.get("from") or "", "went"
        else:
            loc, frm, how = body.get("location_id") or "", "", "seen"
        if not loc:
            continue
        out.append(Evidence(f"l{len(out) + 1}", seq, t, "whereabouts", how, 1.0, 0.0, "", (target, frm or None), 0, "", (target,), "", False,
                            (), loc, "", route=_route(mode), roles={"from": frm} if frm else None))
    return out


def knowledge(mem: MEM.MemoryService, w, viewer: str, limit: int, classes=None, about=None, seqs=()) -> list[Evidence]:
    """The speaker's whole knowledge pool for a question about the past (MEM7-01): the moments they perceived (`shared`,
    by class, by weight, and any event asked about by id) and what they have heard (`beliefs`), each marked with how
    they know it. With WHEREABOUTS among `classes`, where they last saw each `about` person instead (W1-RC)."""
    if classes and WHEREABOUTS in classes:
        return whereabouts(mem, w, viewer, about)
    return shared(mem, w, viewer, limit, classes, about, seqs) + beliefs(mem, w, viewer, about)


def saw_status(mem: MEM.MemoryService, viewer: str, target: str) -> bool:
    """`viewer` perceived a change of `target`'s status (a death, a departure) as it happened (MEM7-12)."""
    return mem.db.execute("SELECT 1 FROM event e JOIN event_entity ee ON ee.seq = e.seq AND ee.entity_id = ? "
                          "JOIN observation o ON o.seq = e.seq AND o.entity_id = ? WHERE e.kind = 'status_change' LIMIT 1",
                          (target, viewer)).fetchone() is not None


def evidence_at(mem: MEM.MemoryService, w, viewer: str | None, seq: int) -> Evidence | None:
    """One event as `viewer` would recall it (the narrator re-keys a speaker's memory by its event, CTX7-06)."""
    row = mem.db.execute("SELECT e.seq, e.t_start, e.kind, e.summary, max(e.salience, COALESCE(mc.sal, 0)) FROM event e "
                         "LEFT JOIN memory_class mc ON mc.seq = e.seq WHERE e.seq=?", (seq,)).fetchone()
    if not row:
        return None
    ev = _evidence(mem, w, viewer, [(0.0, row[0], row[1], row[2], row[3], 1.0, row[4])], 1)
    return ev[0] if ev else None


def _acts(mem: MEM.MemoryService, seqs: list[int]) -> dict[int, tuple[str | None, str | None, dict]]:
    """(act, speaker, payload) of the newest few utterances: enough to tell an insult from small talk, and a person's
    own lines from what they heard."""
    out = {}
    for seq in sorted(seqs, reverse=True)[:RC["npc_class"]["payload_scan"]]:
        row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
        pl = json.loads(row[0]).get("payload", {}) if row else {}
        out[seq] = (pl.get("act"), pl.get("speaker"), pl)
    return out


def _history(mem: MEM.MemoryService, w, npc: str, c: dict) -> str:
    """One cumulative line about the NPC and the PC ("17 exchanges; 5 times coin changed hands"), offered only when
    asked to remember or when they meet again after a gap, so it is not announced every turn."""
    if w.pc not in c["targets"]:
        return ""
    from . import relationships as REL
    db = mem.db
    h = REL.shared_history(db, npc, w.pc)
    if not h:
        return ""
    last = db.execute("SELECT max(e.t_start) FROM event e JOIN event_entity a ON a.seq=e.seq AND a.entity_id=? "
                      "JOIN event_entity b ON b.seq=e.seq AND b.entity_id=? WHERE e.kind='utterance' AND e.t_start<=?",
                      (npc, w.pc, w.now - RC["conversation_minutes"])).fetchone()[0]
    gap = (cal.day(w.now) - cal.day(last)) if last is not None else 0
    if not (c.get("memory_talk") or gap >= RC["history"]["greet_gap_days"]):
        return ""
    line = REL.history_line(h)
    if not line:
        return ""
    a = w.state["entities"][npc]
    from .codex import mask_names
    return mask_names(f"{a.get('short') or a['name']} and {pc_label(w, npc)} have had {line}", w.state,
                      w.state.get("names_known", {}).get(w.pc, ()), w.pc)


def pc_moves(mem: MEM.MemoryService, w) -> list[tuple[int, str, int]]:
    """The moves of the PC, oldest first: (seq, destination, t_start). A move is the PC's when the PC is the one moved
    (`payload.entity`), whatever their role in it: walking is the PC's act, being carried to the cells or escorted out of
    town is the watch's (the PC is its target), and both take the PC somewhere (RV6-16). A person the PC merely saw walk
    past is a witnessed move, not an arrival of the PC's (ENV-01). One indexed read of the index's `move` table, keyed by
    the one moved: no SQL variable per move (more than 32,766 moves broke every turn) and no event body parsed (PER-04)."""
    return mem.db.execute("SELECT seq, loc, t FROM move WHERE entity=? ORDER BY seq", (w.pc,)).fetchall()


def visit_scope(w, loc: str) -> set[str]:
    """The place ids that count as being at `loc`: a settlement's own node counts every site of the settlement (the PC
    who lived in the market has been to the town), a site counts only itself (CRED-08, ENV-11)."""
    region = getattr(w, "region", None) or {}
    try:
        from . import region as R
        sett = R.settlement_of(region, loc)
    except (KeyError, TypeError):
        return {loc}
    return {loc} | {x["id"] for x in sett["sites"]} if sett["id"] == loc else {loc}


def last_visit(mem: MEM.MemoryService, w, loc: str) -> dict | None:
    """When the PC last left `loc`: {last_seq, last_t, visits}. The starting place counts as visited (it is where the
    campaign began, so the first `move` is a departure from it); None means the PC has never been here. A settlement
    counts a visit to any of its sites as a visit to the town (CRED-08)."""
    moves = pc_moves(mem, w)
    scope = visit_scope(w, loc)
    arrivals = [i for i, m in enumerate(moves) if m[1] in scope]
    start_here = False
    if moves:
        row = mem.store.db.execute("SELECT body FROM event WHERE seq=?", (moves[0][0],)).fetchone()
        start_here = bool(row) and json.loads(row[0]).get("payload", {}).get("from") in scope
    runs = sum(1 for k, i in enumerate(arrivals) if k == 0 or arrivals[k - 1] != i - 1)   # hops between a town's own sites are one stay
    visits = runs + (1 if start_here and not (arrivals and arrivals[0] == 0) else 0)
    if not visits:
        return None
    nxt = arrivals[-1] + 1 if arrivals else 0
    if nxt < len(moves):
        return {"last_seq": moves[nxt][0], "last_t": moves[nxt][2], "visits": visits}
    return None                                           # the PC arrived and has not left: nothing to compare against


def local_ids(state: dict, region: dict, loc: str) -> set[str]:
    """NPCs who live or work in this town."""
    from .world import _settlement
    town = _settlement(region, loc)
    return {k for k, e in state["entities"].items()
            if e.get("type") == "npc" and _settlement(region, e.get("home_loc") or e.get("loc")) == town}


def _unwrite(ents: dict, entity: str, path: str, value) -> None:
    """project._write on a dict of entity rows: `value` None removes the leaf."""
    node = ents[entity]
    parts = path.split(".")
    for part in parts[:-1]:
        node = node.setdefault(part, {})
    if value is None:
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = json.loads(json.dumps(value))


def people_at(mem, store, state: dict, ids, seq: int, staged=None) -> dict | None:
    """The entity rows of `ids` as they stood after event `seq`, worked back from `state` (the head, or a turn's staged
    state with its `staged` events): every later change to them is undone with its recorded `before` (an event's
    `changes` are the only writes to an entity, project.py), and one created after `seq` is left out. Only the events
    that touch them are read (the index's postings), so the cost is what happened to these people, not the length of
    history: the replay from the nearest checkpoint it replaces grew with the campaign (soak 2026-11-25). None when the
    answer could not be exact: the index is not at the head, the staged events do not reach `state`, or a turn after
    `seq` was superseded (/review restores rows without changes), or no `staged` list was given (only the turn pipeline,
    which projected `state` from the log and those events, vouches for it; a state built some other way is replayed)."""
    if staged is None:
        return None
    head = store.head()[0]
    if any(r["marker"] > seq for r in store.superseded()):
        return None
    if (mem.db.execute("SELECT max(seq) FROM event").fetchone() or [None])[0] != head:
        return None
    later = sorted((e for e in staged or () if e["seq"] > head), key=lambda e: e["seq"])
    if [e["seq"] for e in later] != list(range(head + 1, state["seq"] + 1)) or any(e["kind"] == "turn_superseded" for e in later):
        return None
    ids = sorted(set(ids))
    seqs: set[int] = set()
    for i in range(0, len(ids), 500):
        part = ids[i:i + 500]
        seqs |= {r[0] for r in mem.db.execute(f"SELECT seq FROM event_entity WHERE seq>? AND entity_id IN ({','.join('?' * len(part))})",
                                              (seq, *part))}
    found = sorted(seqs)
    evs = []
    for i in range(0, len(found), 500):
        part = found[i:i + 500]
        evs += [json.loads(b) for (b,) in store.db.execute(f"SELECT body FROM event WHERE seq IN ({','.join('?' * len(part))})", part)]
    if len(evs) != len(found):
        return None
    ents = {k: json.loads(json.dumps(state["entities"][k])) for k in ids if k in state["entities"]}
    for ev in sorted(evs + [e for e in later if e["seq"] > seq], key=lambda e: -e["seq"]):
        for c in reversed(ev.get("changes") or []):
            if c["entity"] in ents:
                _unwrite(ents, c["entity"], c["path"], c["before"])
        if ev["kind"] == "create_entity":
            ents.pop(ev["payload"]["entity"]["id"], None)
    return ents


def since_last_visit(mem: MEM.MemoryService, store, w, region: dict, visit: dict | None, staged=None) -> list[str]:
    """What changed here while the PC was away, from entity-state diffs (weddings, deaths, births, new stalls, new
    trades: lifecourse.summary between the state at the last visit and now) plus public or local happenings at this
    place that did not involve the PC. Empty when the absence was short or there is nothing to say."""
    if visit is None or w.now - visit["last_t"] < RC["return_diff_minutes"]:
        return []
    from . import lifecourse as LC
    from .codex import mask_names
    here = w.ent(w.pc)["loc"]
    met = set(w.state.get("names_known", {}).get(w.pc, ()))
    ents = w.state["entities"]

    def name(k):                                           # people the PC never met go by what they are (RV5-02)
        return ents[k]["name"] if k in met or k == w.pc else f"the {ents[k].get('role') or 'stranger'}"
    try:
        keep = local_ids(w.state, region, here)
        rows = people_at(mem, store, w.state, set(keep) | {w.pc}, visit["last_seq"], staged)
        before = {"entities": rows} if rows is not None else store.state_at(visit["last_seq"])
        out = LC.summary(before, w.state, w.pc, keep=keep, limit=RC["since_items"], name=name)
    except Exception:                                      # noqa: BLE001 - a recap is garnish: never fail the turn over it
        out = []
    for line in return_diff(mem, w, visit["last_t"]):
        if line not in out and len(out) < RC["since_items"]:
            out.append(line)
    news = town_news(w, region, here, visit["last_t"])
    out = news + [x for x in out if x not in news]
    return [mask_names(x, w.state, met, w.pc) for x in out][:RC["since_items"]]


def town_news(w, region: dict, here: str, since_t: int) -> list[str]:
    """Public town news that arrived after the PC's last visit and is the kind a returning traveller would be told:
    who won the council seat, a new law, a faction's plan carried through (ENV-05). Newest first, a few at most."""
    from .world import _settlement
    town = _settlement(region, here)
    rows = sorted(w.state.get("place_claims", {}).get(town, {}).items(), key=lambda kv: -kv[1]["arrived"])
    out: list[str] = []
    for cid, row in rows:
        c = w.state.get("claims", {}).get(cid) or {}
        if row["arrived"] <= since_t or c.get("kind") != "news" or c.get("deed") not in RC["return_news_deeds"] \
                or c.get("sensitivity") not in ("public", "local") or c.get("truth", "true") != "true":
            continue
        if c["statement"] not in out:
            out.append(c["statement"])
        if len(out) >= RC["return_news_items"]:
            break
    return out


def return_diff(mem: MEM.MemoryService, w, last_visit_t: int | None) -> list[str]:
    """Public or local happenings at this place since the PC was last here that did not involve the PC."""
    if last_visit_t is None or w.now - last_visit_t < RC["return_diff_minutes"]:
        return []
    here = w.ent(w.pc)["loc"]
    kinds = RC["return_kinds"]
    rows = mem.db.execute(f"SELECT seq, summary FROM event WHERE loc=? AND t_start>? AND kind IN ({','.join('?' * len(kinds))}) "
                          f"AND seq NOT IN (SELECT seq FROM event_entity WHERE entity_id=?) ORDER BY seq DESC LIMIT ?",
                          (here, last_visit_t, *kinds, w.pc, RC["return_diff_items"] * 3)).fetchall()
    out = []
    for seq, summary in rows:
        vis = json.loads(mem.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0]).get("visibility")
        if vis in ("public", "local") and summary not in out:
            out.append(summary)
        if len(out) >= RC["return_diff_items"]:
            break
    return out


def visit_habit(visit: dict | None, names: list[str]) -> str:
    """How well the PC knows this place: the visit count and the regulars met here (WLD5-08), once it is a habit."""
    if not visit or visit["visits"] < RC["visit_habit_min"]:
        return ""
    line = f"You have been here {visit['visits']} times"
    return line + (f"; regulars you know: {', '.join(names[:3])}" if names else "")
