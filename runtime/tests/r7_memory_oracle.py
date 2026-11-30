"""Round 7 memory acceptance: the independent oracle (MEM7 section 5).

What a person can know of the past, worked out from the event log and canon state only. This module imports the
projector (canon) and the calendar, and reads the rules files; it never imports recall, perception, speech, memory,
index or knows, so the code under test cannot leak into the expected answer (test_round7_memory_acceptance checks the
imports). Everything it needs is re-implemented here from the record:

* classes and roles of an event, read from its own fields (kind, act, purpose, the payload pair, who acted);
* routes: participant (named actor or target), witness (a named witness, or co-located before and after a public or
  local event, alive), told / inferred / witnessed (an open belief in a claim), rumour and reputation (the claim is talk
  in the town the person lives in or is in now, unless isolated);
* retention: the forgetting curve as rules/memory.json states it, with the class weights (class_salience) and the
  floors, a trace floor, and held items (open obligations with the PC, causes of traces and of relationship reasons)
  exempt while held;
* the current conversation: the run of lines between the pair at the PC's place with no gap over the rules' gap.

The expected answer is: a direct memory (any accessible matching event; recalls_now when it is a line of this
conversation), else hearsay (any matching claim the person holds or hears, with its route), else dont_know.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from runtime import calendar as CAL
from runtime import project

ROOT = Path(__file__).resolve().parents[2]
MR = json.loads((ROOT / "rules" / "memory.json").read_text())
SPR = json.loads((ROOT / "rules" / "speech.json").read_text())
CHATTER = {"small_talk", "greet", "farewell", "acknowledge", "question", "ask_name", "ask_where", "ask_price", "answer",
           "dont_know", "deflect", "statement"}
# What each claim deed reports: its classes, and the role names its actor and target play (the oracle's own table).
DEEDS = {"insult": ({"insult"}, ["speaker"], ["listener"]), "damage": ({"violence"}, ["actor"], ["target"]),
         "theft": ({"theft"}, ["actor"], ["target"]), "loss": ({"theft", "loss"}, [], ["target"]),
         "repaid": ({"debt", "repaid"}, ["borrower"], ["lender"]), "default": ({"debt", "promise", "broke"}, ["borrower", "promiser"], ["lender"]),
         "kept": ({"promise", "kept"}, ["promiser"], ["target"]), "let_down": ({"promise", "broke"}, ["promiser"], ["target"])}
UTTER = {"introduce": {"meeting"}, "insult": {"insult"}, "threat": {"threat"}, "apology": {"apology"}}


def _actor(ev):
    return next((p["id"] for p in ev["participants"] if p["role"] == "actor"), None)


def _target(ev):
    return next((p["id"] for p in ev["participants"] if p["role"] == "target"), None)


@dataclass
class Expected:
    kind: str                                       # "direct", "heard" or "none"
    events: dict = field(default_factory=dict)      # seq -> (route, act) accepted
    claims: dict = field(default_factory=dict)      # claim id -> route accepted
    faded: list = field(default_factory=list)       # matching events with a route the forgetting policy has dropped


class Oracle:
    def __init__(self, store, state: dict):
        self.store, self.state = store, state
        self.events = store.events()
        self.by_seq = {e["seq"]: e for e in self.events}
        self.pc = next(k for k, e in state["entities"].items() if e.get("type") == "pc" and e.get("status", "alive") == "alive")
        self.now = state["clock"]
        self._timeline()

    # ---------------------------------------------------------------- where people were, from the log
    def _timeline(self):
        """entity -> [(seq, loc, status)] from create_entity payloads and `loc` / `status` changes, in log order."""
        self.tl: dict[str, list] = {}
        for ev in self.events:
            if ev["kind"] == "create_entity":
                ent = ev["payload"]["entity"]
                self.tl.setdefault(ent["id"], []).append((ev["seq"], ent.get("loc"), ent.get("status", "alive")))
            for c in ev["changes"]:
                if c["path"] in ("loc", "status"):
                    seq, loc, status = (self.tl.get(c["entity"]) or [(-1, None, "alive")])[-1]
                    row = (ev["seq"], c["after"] if c["path"] == "loc" else loc, c["after"] if c["path"] == "status" else status)
                    self.tl.setdefault(c["entity"], []).append(row)
        for k, e in self.state["entities"].items():      # every entity is created by an event; anything else: where it is now
            self.tl.setdefault(k, [(-1, e.get("loc"), e.get("status", "alive"))])

    def at(self, who: str, seq: float):
        """(loc, status) of `who` just after event `seq` (seq - 0.5: just before it)."""
        row = (None, None, "alive")
        for r in self.tl.get(who, []):
            if r[0] <= seq:
                row = r
            else:
                break
        return row[1], row[2]

    # ---------------------------------------------------------------- what an event is, from its own record
    def classes(self, ev) -> set:
        k, p = ev["kind"], ev.get("payload", {})
        if k == "utterance":
            return set(UTTER.get(p.get("act"), ())) | ({"meeting"} if p.get("introduce") else set())
        if k == "transfer":
            if p.get("covert"):
                return {"theft"}
            why = p.get("for")
            if why == "loan":
                return {"debt"}
            if why == "debt":
                return {"debt", "repaid"}
            if why and why != "gift":
                return {"sale"}
            prev, nxt = self.by_seq.get(ev["seq"] - 1, {}), self.by_seq.get(ev["seq"] + 1, {})
            pp, np_ = prev.get("payload", {}), nxt.get("payload", {})
            if prev.get("kind") == "transfer" and pp.get("from") == p.get("to") and pp.get("to") == p.get("from") \
                    and pp.get("for") and pp.get("for") == (p.get("itype") or p.get("item")):
                return {"sale"}                       # goods handed over against their payment
            if nxt.get("kind") == "promise" and str(np_.get("wording", "")).startswith("Repay ") and np_.get("holder") == p.get("to"):
                return {"debt"}                       # coin handed over against a promise to repay it
            if why == "gift" or _actor(ev) == p.get("from"):
                return {"gift"}
            return set()                              # taken by the receiver: no gift
        if k in ("promise", "fulfil", "break_promise"):
            item = p if k == "promise" else self.state["open_items"].get(p.get("item_id"), {})
            out = {"promise"} | ({"kept"} if k == "fulfil" else {"broke"} if k == "break_promise" else set())
            if str(item.get("wording", "")).startswith("Repay "):
                out |= {"debt"} | ({"repaid"} if k == "fulfil" else set())
            return out
        if k == "damage":
            return {"violence"}
        if k == "attempt":
            return {"theft"} if p.get("verb") == "steal" else {"violence"} if p.get("verb") == "fight" else set()
        return set()

    def roles(self, ev) -> dict:
        k, p = ev["kind"], ev.get("payload", {})
        r = {"actor": _actor(ev), "target": _target(ev)}
        if k == "utterance":
            r.update(speaker=p.get("speaker"), listener=p.get("listener"))
        elif k == "transfer":
            cls = self.classes(ev)
            a, b = p.get("from"), p.get("to")
            if "sale" in cls and p.get("for"):
                r.update(buyer=a, seller=b)
            elif "sale" in cls:
                r.update(seller=a, buyer=b)
            elif "repaid" in cls:
                r.update(borrower=a, lender=b)
            elif "debt" in cls:
                r.update(lender=a, borrower=b)
            elif "theft" in cls:
                r.update(actor=b, target=a)
            else:
                r.update(giver=a, receiver=b)
        elif k in ("promise", "fulfil", "break_promise"):
            item = p if k == "promise" else self.state["open_items"].get(p.get("item_id"), {})
            r.update(promiser=item.get("holder"), target=item.get("counterparty"))
            if str(item.get("wording", "")).startswith("Repay "):
                r.update(borrower=item.get("holder"), lender=item.get("counterparty"))
        elif k == "damage":
            r.update(target=p.get("entity"))
        elif k == "attempt":
            r.update(target=p.get("target"))
        return r

    def class_key(self, ev) -> str:
        k, p = ev["kind"], ev.get("payload", {})
        if k == "utterance":
            return f"utterance:{p.get('act') or 'statement'}"
        if k == "transfer":
            if p.get("covert"):
                return "transfer:covert"
            if p.get("for") in ("loan", "debt", "gift"):
                return f"transfer:{p['for']}"
            if p.get("for"):
                return "transfer:pay"
            return "transfer:give" if _actor(ev) in (None, p.get("from")) else "transfer:take"
        if k == "attempt":
            return f"attempt:{p.get('verb')}"
        return k

    # ---------------------------------------------------------------- routes and retention
    def direct_mode(self, who: str, ev) -> str | None:
        for p in ev["participants"]:
            if p["id"] == who and p["role"] in ("actor", "target", "witness"):
                return p["role"]
        if ev.get("visibility") in ("public", "local") and ev.get("location_id"):
            b_loc, _ = self.at(who, ev["seq"] - 0.5)
            a_loc, a_status = self.at(who, ev["seq"])
            if b_loc == a_loc == ev["location_id"] and a_status == "alive":
                return "present"
        return None

    def held(self, who: str) -> set:
        st, out = self.state, set()
        codes = {e["code"]: e["seq"] for e in st["events"]}
        for t in st.get("traces", {}).get(who, []):
            if t.get("target") in (self.pc, None) and isinstance(t.get("cause"), int):
                out.add(t["cause"])
        rel = st["relationships"].get(f"{who}|{self.pc}") or {}
        for rs in rel.get("reasons", {}).values():
            for _w, seq, code in rs:
                out.add(codes.get(code))
                for c in self.by_seq.get(seq, {}).get("causes", []) or []:
                    out.add(codes.get(c))
        for i in st["open_items"].values():
            if {i.get("holder"), i.get("counterparty")} == {who, self.pc} and i.get("status") in ("open", "broken"):
                out.add(i["event_seq"])
        return out - {None}

    def strength(self, mode: str, ev, who: str) -> float:
        sal = max(int(ev.get("salience", 0) or 0), int(MR["class_salience"].get(self.class_key(ev), 0)))
        sal = max(0, min(5, sal))
        tau = MR["salience_tau_days"][sal] * 1440
        w = MR["role_weight"].get(mode, 0.3)
        s = w * math.exp(-max(0, self.now - ev["t_start"]) / tau)
        if any(t.get("cause") == ev["seq"] for t in self.state.get("traces", {}).get(who, [])):
            s = max(s, MR["trace_floor"])
        return max(s, w * MR["salience_floor"].get(str(sal), 0.0))

    def conversation(self, who: str) -> set:
        """Seqs of this conversation's lines between `who` and the PC (rules/speech.json conversation, history_lines)."""
        C = SPR["conversation"]
        here = self.state["entities"][self.pc]["loc"]
        lines = [e for e in self.events if e["kind"] == "utterance"
                 and {e["payload"]["speaker"], e["payload"]["listener"]} == {who, self.pc}]
        out, t_next = [], self.now
        for e in reversed(lines):
            if e.get("location_id") not in (None, here) or t_next - e["t_start"] > C["gap_minutes"]:
                break
            out.append(e["seq"])
            t_next = e["t_start"]
        return set(out[:SPR["history_lines"]])

    def place_talk(self, who: str) -> dict:
        """claim id -> hops for talk in the town `who` lives in or is in now (not if isolated)."""
        ents = self.state["entities"]
        e = ents.get(who, {})
        if e.get("isolated"):
            return {}
        towns = set()
        for loc in (e.get("home_loc"), e.get("loc")):
            if loc:
                towns |= {loc, ents.get(loc, {}).get("parent")}
        out = {}
        for town, rows in self.state.get("place_claims", {}).items():
            if town in towns:
                for cid, row in rows.items():
                    out[cid] = min(out.get(cid, 99), row.get("hops", 0))
        return out

    def claim_roles(self, c: dict) -> tuple[set, dict]:
        claims = self.state.get("claims", {})
        root = c
        while root.get("derived_from") in claims:
            root = claims[root["derived_from"]]
        deed = c.get("deed") or ("loss" if c.get("kind") == "loss" else None)
        if deed not in DEEDS:
            return set(), {}
        cls, a_roles, t_roles = DEEDS[deed]
        ids = dict(c.get("ids") or root.get("ids") or {})
        if not ids:
            ids = {"target" if deed == "loss" else "actor": c.get("about")}
            src = self.by_seq.get(c.get("source_seq") if c.get("source_seq") is not None else root.get("source_seq"))
            if src and deed != "loss" and src["kind"] == "transfer":
                ids["target"] = src["payload"]["from"] if src["payload"]["to"] == c.get("about") else src["payload"]["to"]
        r = {}
        for side, names in (("actor", a_roles), ("target", t_roles)):
            if ids.get(side):
                r[side] = ids[side]
                for n in names:
                    r[n] = ids[side]
        return set(cls), r

    # ---------------------------------------------------------------- the query against the record
    def _subjects_ok(self, roles: dict, q, who: str) -> bool:
        for subject, role in q.roles.items():
            val = roles.get(role)
            if subject == "pc" and val != self.pc or subject == "npc" and val != who:
                return False
            if subject == "other" and val in (None, self.pc, who):
                return False
            if subject == "both" and val not in (self.pc, who):
                return False
        for role, eid in q.entities.items():
            if role in ("pc", "npc"):
                continue
            if role in ("party", "parties"):
                if eid not in set(roles.values()):
                    return False
            elif roles.get(role) != eid:
                return False
        return True

    def event_matches(self, ev, q, who: str) -> bool:
        if q.polarity == "hypothetical":
            return False
        if q.event_id is not None and ev["seq"] != q.event_id:
            return False
        if q.claim_id:
            return False
        if not set(q.classes) <= self.classes(ev) or not q.classes:
            return False
        if not self._subjects_ok(self.roles(ev), q, who):
            return False
        if q.place_id and ev.get("location_id") != q.place_id:
            return False
        if q.part and CAL.date(ev["t_start"])["part"] != q.part:
            return False
        if q.after is not None and ev["t_start"] < q.after or q.before is not None and ev["t_start"] > q.before:
            return False
        p = ev.get("payload", {})
        if q.amount is not None and p.get("qty") != q.amount:
            return False
        if q.goods and (p.get("itype") or p.get("item")) not in q.goods:
            return False
        return True

    def claim_matches(self, cid: str, c: dict, q, who: str) -> bool:
        if q.polarity == "hypothetical":
            return False
        if q.claim_id and cid != q.claim_id:
            return False
        cls, roles = self.claim_roles(c)
        if not q.classes or not set(q.classes) <= cls or not self._subjects_ok(roles, q, who):
            return False
        src = c.get("event") if c.get("event") is not None else c.get("source_seq")
        if q.event_id is not None and src != q.event_id:
            return False
        o = c.get("origin") or {}
        if q.place_id and o.get("place") != q.place_id:
            return False
        if q.part and ("t" not in o or CAL.date(o["t"])["part"] != q.part):
            return False
        if q.amount is not None or q.goods:
            return False                              # a report states no sum or goods the oracle can verify
        return True

    def expected(self, who: str, q) -> Expected:
        conv = self.conversation(who)
        hold = self.held(who)
        direct, faded = {}, []
        for ev in self.events:
            if ev["seq"] > self.state["seq"] or not self.event_matches(ev, q, who):
                continue
            mode = self.direct_mode(who, ev)
            if mode is None:
                continue
            p = ev.get("payload", {})
            if ev["kind"] == "utterance" and p.get("speaker") == who and p.get("act") in CHATTER and not p.get("introduce"):
                continue                              # a person's own small talk is no memory of the PC
            route = "participant" if mode in ("actor", "target") else "witnessed"
            if q.route and q.route != route:
                continue
            if ev["seq"] in hold or self.strength(mode, ev, who) >= MR["recall_threshold"]:
                direct[ev["seq"]] = (route, "recalls_now" if ev["seq"] in conv else "remembers")
            else:
                faded.append(ev["seq"])
        if direct:
            return Expected("direct", events=direct, faded=faded)
        heard = {}
        for b in self.state.get("beliefs", []):
            if b["holder_id"] != who or b["valid_to"] is not None or b.get("stance") == "false":
                continue
            c = self.state["claims"].get(b["claim_id"])
            if c and self.claim_matches(b["claim_id"], c, q, who):
                sk = b.get("source_kind", "")
                route = "witnessed" if sk == "witnessed" else "inferred" if sk == "inferred" else "told"
                if not q.route or q.route == route:
                    heard[b["claim_id"]] = route
        for cid, hops in self.place_talk(who).items():
            c = self.state["claims"].get(cid)
            if cid not in heard and c and self.claim_matches(cid, c, q, who):
                route = "reputation" if hops == 0 else "rumour"
                if not q.route or q.route == route:
                    heard[cid] = route
        if heard:
            return Expected("heard", claims=heard, faded=faded)
        return Expected("none", faded=faded)


def judge(exp: Expected, answer: dict | None) -> tuple[bool, str]:
    """(ok, reason) of an engine MemoryAnswer dict against the oracle's expectation."""
    a = answer or {"act": "dont_know"}
    act = a.get("act")
    if exp.kind == "none":
        return (act == "dont_know", "ok" if act == "dont_know" else f"invented: {act} {a.get('event_seq')} {a.get('claim_id')}")
    if exp.kind == "direct":
        seq = a.get("event_seq")
        if act not in ("remembers", "recalls_now") or seq not in exp.events:
            return False, f"missed: got {act} {seq} {a.get('claim_id')}, want one of {sorted(exp.events)}"
        route, want_act = exp.events[seq]
        if act != want_act:
            return False, f"act {act} for {seq}, want {want_act}"
        if a.get("route") != route:
            return False, f"route {a.get('route')} for {seq}, want {route}"
        return True, "ok"
    cid = a.get("claim_id")
    if act != "heard" or cid not in exp.claims:
        return False, f"missed: got {act} {a.get('event_seq')} {cid}, want heard one of {sorted(exp.claims)}"
    if a.get("route") != exp.claims[cid]:
        return False, f"route {a.get('route')} for {cid}, want {exp.claims[cid]}"
    return True, "ok"


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (round((c - r) / d, 4), round((c + r) / d, 4))


def canon_hash(state: dict) -> str:
    import hashlib
    return hashlib.sha256(project.records(state)).hexdigest()[:16]
