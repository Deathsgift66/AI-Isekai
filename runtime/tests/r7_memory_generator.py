"""Round 7 memory acceptance: the deterministic case generator (MEM7 section 5).

Every fixture is built from events applied by the engine's projector (project.apply) and committed as turns (the
/correct path), shaped exactly as the engine records them; the attempt fixtures go through the engine's own staging
(Game.stage, the cause-citing call); claims come from the engine's own `world.notable` drafts. Nothing writes the
index or the state directly. Queries are structured (contracts.MemoryQuery), so no wording can be tuned.

Axes: 8 routes x 10 classes (only the pairs the engine can record: 50) x 8 conditions, each condition holding 28
positive cases, plus one matched negative per positive and 48 belief-integrity cases: 224 + 224 + 48 = 496 per split.

Splits: "dev" (the default brief, dev seeds) and "heldout" (a second brief: another culture, protagonist and title;
other seeds). The held-out split shares this generator's code: it is NOT an independently authored generator.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from pathlib import Path

from runtime import llm, project, turn
from runtime import mechanics as M
from runtime import narration as N
from runtime import names as NM
from runtime import world as WORLD
from runtime import consequence as CQ
from runtime import calendar as CAL
from runtime import seed as S
from runtime.contracts import MemoryQuery
from runtime.tests.r7_memory_oracle import MR

DAY = 1440
NOW = lambda: "2026-11-04T00:00:00Z"  # noqa: E731
BRIEF_DEV = S.load_brief(Path(__file__).parent / "fixtures" / "brief_example.yaml")
BRIEF_HELDOUT = {"title": "Salt on the Ferry Road", "tone": "grounded, wry, low magic; harm has a cost",
                 "genre": "frontier trade and old debts", "protagonist": {"name": "Isel", "pronoun": "she",
                 "background": "Came over the pass with a mule, a ledger and nobody to vouch for her."},
                 "themes_in": ["trust", "trade", "second chances"], "themes_out": ["torture"],
                 "anchors": {"left_behind": "a brother who runs a ferry", "regret": "a partner she cheated once",
                             "want": "to be owed nothing by anyone"}, "lines": ["harm to children"], "veils": ["sex"], "culture": "vael"}
SPLITS = {"dev": {"brief": BRIEF_DEV, "seed": "r7acc-dev"}, "heldout": {"brief": BRIEF_HELDOUT, "seed": "r7acc-ho"}}

ROUTES = ["participant-actor", "participant-target", "witness-present", "told-1", "told-2-3", "place-rumour", "reputation", "indirect"]
CLASSES = ["meeting", "gift", "sale", "loan", "promise", "insult", "threat", "blow", "theft", "apology"]
CONDITIONS = ["window", "conversation", "3d", "60d", "3y", "3000x", "rebuild", "bridged"]
PER_CONDITION = 28
TALK = ["loan", "promise", "insult", "blow", "theft"]               # deeds that become talk (world.notable, consequences)
VALID = {"participant-actor": ["meeting", "gift", "sale", "loan", "promise", "insult", "threat", "blow", "apology"],
         "participant-target": CLASSES, "witness-present": CLASSES,
         "told-1": TALK, "told-2-3": TALK, "place-rumour": TALK, "reputation": TALK, "indirect": ["theft"]}
# memory class and the role names a query uses: class -> (memory class, actor role, target role)
QC = {"meeting": ("meeting", "speaker", "listener"), "gift": ("gift", "giver", "receiver"), "sale": ("sale", "seller", "buyer"),
      "loan": ("debt", "lender", "borrower"), "promise": ("promise", "promiser", "target"), "insult": ("insult", "speaker", "listener"),
      "threat": ("threat", "speaker", "listener"), "blow": ("violence", "actor", "target"), "theft": ("theft", "actor", "target"),
      "apology": ("apology", "speaker", "listener")}
# hearsay deeds report the PC's deed against someone: the roles as the claim names them
HQC = {"loan": ("debt", "borrower", "lender"), "promise": ("promise", "promiser", "target"), "insult": ("insult", "speaker", "listener"),
       "blow": ("violence", "actor", "target"), "theft": ("theft", "actor", "target")}
FOREIGN = {"meeting": "apology", "gift": "debt", "sale": "gift", "loan": "sale", "promise": "debt", "insult": "threat", "threat": "insult",
           "blow": "theft", "theft": "violence", "apology": "insult"}
NEGATIVES = {"participant": ["absent", "arrived_after", "private_bystander", "twin", "wrong_direction", "wrong_class", "part", "place", "amount"],
             "witness": ["absent", "arrived_after", "private_bystander", "twin", "wrong_direction", "wrong_class", "part", "place", "amount"],
             "told": ["absent", "twin", "heard_different", "wrong_direction", "wrong_class", "part", "place", "arrived_after"],
             "place": ["rumour_other_town", "twin", "heard_different", "wrong_direction", "wrong_class", "part", "place"],
             "indirect": ["wrong_direction", "absent", "twin"]}


def family(route: str) -> str:
    return {"participant-actor": "participant", "participant-target": "participant", "witness-present": "witness", "told-1": "told",
            "told-2-3": "told", "place-rumour": "place", "reputation": "place", "indirect": "indirect"}[route]


def _strength(mode: str, key: str, days: float) -> float:
    """The policy's own forgetting curve (rules/memory.json), for choosing conditions a positive can be tested under."""
    import math
    sal = max(0, min(5, int(MR["class_salience"].get(key, 1))))
    w = MR["role_weight"][mode]
    s = w * math.exp(-days * 1440 / (MR["salience_tau_days"][sal] * 1440))
    return max(s, w * MR["salience_floor"].get(str(sal), 0.0))


KEYS = {"meeting": "utterance:introduce", "gift": "transfer:give", "sale": "transfer:give", "loan": "transfer:give", "promise": "promise",
        "insult": "utterance:insult", "threat": "utterance:threat", "blow": "damage", "theft": "attempt:steal", "apology": "utterance:apology"}


def valid_condition(route: str, cls: str, cond: str) -> bool:
    fam = family(route)
    if cond == "conversation":
        return fam in ("participant", "witness")
    days = {"3y": 3 * 365, "60d": 60, "3d": 3}.get(cond)
    if days and fam in ("participant", "witness"):
        mode = "present" if fam == "witness" else "actor"
        return _strength(mode, KEYS[cls], days + 1) >= MR["recall_threshold"]
    return True


@dataclass
class Spec:
    id: str
    split: str
    condition: str
    route: str
    cls: str
    intent: str = "positive"            # positive | negative
    neg: str = ""                       # the negative's kind
    of: str = ""                        # the positive a negative is matched to


@dataclass
class Case:
    spec: Spec
    npc: str
    query: MemoryQuery
    ctx: dict = field(default_factory=dict)


def specs(split: str) -> list[Spec]:
    """224 positives (28 per condition, every valid route x class pair at least 4 times) and a matched negative each."""
    rng = random.Random(f"{SPLITS[split]['seed']}:alloc")
    pairs = [(r, c) for r in ROUTES for c in VALID[r]]
    used = {p: 0 for p in pairs}
    out: list[Spec] = []
    for cond in CONDITIONS:
        ok = [p for p in pairs if valid_condition(p[0], p[1], cond)]
        rng.shuffle(ok)
        ok.sort(key=lambda p: used[p])
        for r, c in ok[:PER_CONDITION]:
            used[(r, c)] += 1
            out.append(Spec(f"{split}:{cond}:{r}:{c}", split, cond, r, c))
    counters: dict[str, int] = {}
    negs = []
    for sp in out:
        fam = family(sp.route)
        kinds = [k for k in NEGATIVES[fam] if not (k == "amount" and sp.cls not in ("gift", "sale", "loan"))
                 and not (k == "private_bystander" and sp.cls == "theft") and not (k == "arrived_after" and sp.cls == "theft" and fam == "told")]
        i = counters.get(fam, 0)
        counters[fam] = i + 1
        negs.append(Spec(f"{sp.id}:neg", split, sp.condition, sp.route, sp.cls, "negative", kinds[i % len(kinds)], sp.id))
    return out + negs


class Stager:
    """Events applied through project.apply and committed as one non-played turn (the /correct commit path)."""

    def __init__(self, g):
        self.g, self.staged, self.events, self.triples, self.cursor = g, g.state, [], [], g.state["clock"]

    def add(self, kind, payload, *, parts=(), changes=(), summary="", vis="local", loc=None, salience=1, minutes=0, causes=None):
        g = self.g
        seq = self.staged["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1, "t_start": self.cursor, "t_end": self.cursor + minutes,
             "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": g.now_fn(), "summary": summary[:160], "salience": salience, "payload": payload}
        if loc:
            e["location_id"] = loc
        if causes:
            e["causes"] = causes
        after = project.apply(self.staged, e)
        self.triples.append((self.staged, after, e))
        self.staged = after
        self.events.append(e)
        self.cursor = max(self.cursor, e["t_end"])
        return e

    def code(self, seq):
        return next(x["code"] for x in reversed(self.staged["events"]) if x["seq"] == seq)

    def commit(self):
        g = self.g
        if not self.events:
            return
        g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], events=self.events, scene_text="",
                            segments=[], scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.memory.after_commit(self.triples)
        g.state = self.staged
        self.events, self.triples = [], []


class World:
    """One campaign holding the fixtures of one (split, condition)."""

    def __init__(self, split: str, condition: str, tag: str = ""):
        self.split, self.condition = split, condition
        cfg = SPLITS[split]
        self.g = turn.Game.create(":memory:", cfg["brief"], f"{cfg['seed']}:{condition}{tag}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        self.rng = random.Random(f"{cfg['seed']}:{condition}{tag}:cast")
        self.culture = NM.culture(cfg["brief"].get("culture", "harrow"))
        st = self.g.state
        self.pc = self.g.pc
        self.here = st["entities"][self.pc]["loc"]
        self.O = st["entities"][self.here].get("parent")
        sites = lambda town: sorted(k for k, e in st["entities"].items() if e.get("type") == "loc" and e.get("parent") == town)  # noqa: E731
        self.there = next(x for x in sites(self.O) if x != self.here)
        self.Ohome = next((x for x in sites(self.O) if x not in (self.here, self.there)), self.there)
        towns = [k for k, e in sorted(st["entities"].items()) if e.get("type") == "loc" and sites(k) and k != self.O]
        self.F, self.G = towns[0], towns[1]
        self.Fsite, self.Gsite = sites(self.F)[0], sites(self.G)[0]
        self.st = Stager(self.g)
        self.n = 0
        self.used_names: set[str] = {e["name"] for e in st["entities"].values()}
        self.template = next(e for k, e in sorted(st["entities"].items()) if e.get("type") == "npc")
        self.supplier = self.person("supplier", self.here, self.F, stock={"bread": 50, "herb": 50, "copper": 200})
        self.cases: list[Case] = []

    # ---------------------------------------------------------------- people
    def person(self, role: str, loc: str, home: str | None = None, name: str | None = None, stock=None) -> str:
        self.n += 1
        eid = f"NPC-{500000 + self.n:06d}"
        if name is None:
            while True:
                name = f"{NM.given_name(self.rng, self.culture)} {NM.surname(self.rng, self.culture)}"
                if name not in self.used_names:
                    break
        self.used_names.add(name)
        t = self.template
        ent = {"id": eid, "type": "npc", "name": name, "short": name.split()[0], "role": role, "pronoun": "they", "status": "alive",
               "tier": "minor", "hp": 8, "loc": loc, "home_loc": home or loc, "inventory": dict(stock or {"copper": 30, "bread": 4}),
               "psychology": {"slant": "neutral", "values": [], "fears": [], "shows_emotion": "leaks", "plan": "", "contradiction": ""},
               "traits": {k: 0 for k in t.get("traits", {})}, "routine": {"day": loc, "night": loc},
               "voice": {"fingerprint": {"sentence_len": "medium", "sociolect_rate": 0.5, "tic": "", "whitelist": []}}}
        self.st.add("create_entity", {"entity": ent}, summary=f"{name} is here", vis="public")
        return eid

    def twin(self, of: str, loc: str) -> str:
        e = self.st.staged["entities"][of]
        return self.person(e.get("role", "local"), loc, loc, name=e["name"])

    def name(self, eid):
        return self.st.staged["entities"][eid]["name"]

    def inv(self, eid, item):
        return self.st.staged["entities"][eid].get("inventory", {}).get(item)

    # ---------------------------------------------------------------- engine-shaped events
    def move(self, who, to):
        frm = self.st.staged["entities"][who]["loc"]
        if frm == to:
            return None
        return self.st.add("move", {"entity": who, "from": frm, "to": to}, changes=[(who, "loc", "set", frm, to)], parts=[(who, "actor")],
                           summary=f"{self.name(who)} goes to {self.name(to)}", loc=to, vis="local", minutes=5)

    def utter(self, a, b, act, text, vis="local", introduce=False):
        p = {"speaker": a, "listener": b, "text": text, "act": act, "topic": "", "claims": []}
        if introduce:
            p["introduce"] = True
        sal = 3 if a != self.pc and introduce else 1                     # turn.record_speech: an NPC's introduction is 3
        return self.st.add("utterance", p, parts=[(a, "actor"), (b, "target")], summary="speaks", loc=self.loc(), vis=vis, salience=sal, minutes=1)

    def loc(self):
        return self.st.staged["entities"][self.pc]["loc"]

    def transfer(self, a, b, item, qty, purpose=None, actor=None, vis="local", covert=False, parts=None):
        have, theirs = self.inv(a, item) or 0, self.inv(b, item)
        if have < qty:
            self.top_up(a, item, qty)
            have, theirs = self.inv(a, item) or 0, self.inv(b, item)
        p = {"itype": item, "qty": qty, "from": a, "to": b} | ({"for": purpose} if purpose else {}) | ({"covert": True} if covert else {})
        actor = actor or a
        other = b if actor == a else a
        return self.st.add("transfer", p, changes=[(a, f"inventory.{item}", "inc", have, have - qty), (b, f"inventory.{item}", "inc", theirs, (theirs or 0) + qty)],
                           parts=parts or [(actor, "actor"), (other, "target")], summary=f"{qty} {item} change hands", loc=self.loc(), vis=vis, minutes=1)

    def top_up(self, who, item, qty):
        s = self.supplier
        have, theirs = self.inv(s, item) or 0, self.inv(who, item)
        self.st.add("transfer", {"itype": item, "qty": qty + 5, "from": s, "to": who, "for": "stock"},
                    changes=[(s, f"inventory.{item}", "inc", have, have - qty - 5), (who, f"inventory.{item}", "inc", theirs, (theirs or 0) + qty + 5)],
                    parts=[(s, "actor"), (who, "target")], summary="stock is laid in", loc=self.st.staged["entities"][s]["loc"], vis="private")

    def promise(self, holder, cp, wording, due=None):
        n = 1 + max([int(k.split("-")[1]) for k in self.st.staged["open_items"]] or [0])
        p = {"id": f"OI-{n:06d}", "holder": holder, "counterparty": cp, "wording": wording} | ({"due_t": due} if due else {})
        return self.st.add("promise", p, parts=[(holder, "actor"), (cp, "target")], summary="an obligation is made", loc=self.loc(), salience=2), p["id"]

    def fulfil(self, item_id, holder, cp):
        return self.st.add("fulfil", {"item_id": item_id, "note": "kept"}, parts=[(holder, "actor"), (cp, "target")],
                           summary="a promise is kept", loc=self.loc(), salience=2, minutes=1)

    def blow(self, a, b, vis="local"):
        hp = self.st.staged["entities"][b].get("hp", 8)
        return self.st.add("damage", {"entity": b, "amount": 1, "source": "a blow"}, changes=[(b, "hp", "inc", hp, hp - 1)],
                           parts=[(b, "target"), (a, "actor")], summary="someone is hurt", loc=self.loc(), vis=vis, salience=2, minutes=1)

    def attempt(self, victim, verb="steal"):
        """A failed attempt through the engine's own staging: the referee's outcome, then Game.stage (MEM7-07/08)."""
        self.st.commit()
        g = self.g
        out = M.Outcome(verb, [M.ev("time_pass", {"reason": "the attempt"}, minutes=2, participants=[(self.pc, "actor")], loc=self.loc()),
                               {"_relate": (victim, "trust", -2)}], [], "", "", success=False)
        t = g.store.last_turn() + 1
        staged, events = g.stage(out, t)
        g.store.commit_turn(request_id=None, turn=t, base_seq=g.state["seq"], events=events, scene_text="", segments=[],
                            scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.memory.after_commit(g._triples)
        g.state = staged
        self.st = Stager(g)                               # (no attempt under a pre-repair mutant: the case then has nothing to find)
        return next((e for e in events if e["kind"] == "attempt"), events[0])

    def deed(self, cls, a, b, vis="local", qty=None):
        """Stage one moment of class `cls` done by `a` to `b` at the PC's place; returns (main event, all its events)."""
        pc = self.pc
        if cls == "meeting":
            e = self.utter(a, b, "introduce", f"I am {self.name(a) if a != pc else 'a traveller'}.", vis=vis, introduce=True)
            return e, [e]
        if cls == "gift":
            e = self.transfer(a, b, "copper", qty or 2, purpose=None if a == pc else "gift", vis=vis)
            return e, [e]
        if cls == "sale":                               # a seller hands goods to a buyer against payment (psychology.decide)
            if (self.inv(a, "bread") or 0) < 1:
                self.top_up(a, "bread", 1)              # stock first: goods follow their payment directly, as the engine stages them
            if (self.inv(b, "copper") or 0) < (qty or 2):
                self.top_up(b, "copper", qty or 2)
            pay = self.transfer(b, a, "copper", qty or 2, purpose="bread", vis=vis)
            goods = self.transfer(a, b, "bread", 1, vis=vis)
            return goods, [pay, goods]
        if cls == "loan":
            if b == pc:                                 # the engine's lend: coin, then the PC's promise to repay
                t = self.transfer(a, b, "copper", qty or 5, vis=vis)
                p, _ = self.promise(b, a, f"Repay {qty or 5} copper to {self.name(a)}.", due=self.st.cursor + 2000 * DAY)
                return t, [t, p]
            t = self.transfer(a, b, "copper", qty or 5, purpose="loan", vis=vis)
            return t, [t]
        if cls == "promise":
            p, iid = self.promise(a, b, f"Bring 2 bread to {self.name(b)}.")
            f = self.fulfil(iid, a, b)
            return f, [p, f]
        if cls in ("insult", "threat", "apology"):
            text = {"insult": "You are a fool and a cheat.", "threat": "Cross me again and you will regret it.",
                    "apology": "I am sorry for how I spoke before."}[cls]
            e = self.utter(a, b, cls, text, vis=vis)
            return e, [e]
        if cls == "blow":
            e = self.blow(a, b, vis=vis)
            return e, [e]
        if cls == "theft":
            e = self.attempt(b)
            return e, [e]
        raise ValueError(cls)

    def repaid(self, lender):
        """The PC borrows from `lender` and repays (fulfil): the talk-worthy side of a loan (world.notable 'repaid')."""
        t = self.transfer(lender, self.pc, "copper", 5)
        p, iid = self.promise(self.pc, lender, f"Repay 5 copper to {self.name(lender)}.", due=self.st.cursor + 2000 * DAY)
        f = self.fulfil(iid, self.pc, lender)
        return f, [t, p, f]

    def publish(self, ev, teller=None):
        """The talk the engine makes of a public deed (world.notable drafts, staged as turn.world_life stages them)."""
        drafts = WORLD.notable(self.st.staged, [ev], self.pc)
        out = []
        for d in drafts:
            out.append(self.claim(d))
        return out

    def claim(self, d):
        n = 1 + max([int(k.split("-")[1]) for k in self.st.staged.get("claims", {})] or [0])
        cid = f"CLM-{n:06d}"
        payload = {"id": cid, "statement": d["statement"][:400], "truth": d.get("truth", "true"), "sensitivity": "local",
                   "about": d["about"], "kind": d.get("kind", "incident"), "origin": {"place": d["place"], "t": d["t"]}}
        payload |= {k: d[k] for k in ("deed", "source_seq", "parts", "event", "ids", "derived_from", "credibility") if d.get(k) is not None}
        self.st.add("claim", payload, summary="word of it gets about", vis="public")
        for wid in d.get("witnesses", []):
            self.st.add("learn", {"entity": wid, "claim_id": cid, "route": "witnessed"}, parts=[(wid, "actor")], summary="someone saw it", vis="private")
        for wid in d.get("suspects", []):
            self.st.add("learn", {"entity": wid, "claim_id": cid, "route": "inferred", "confidence": 0.6}, parts=[(wid, "actor")],
                        summary="someone puts two and two together", vis="private")
        return cid

    def tell(self, a, b, cid):
        return self.st.add("tell", {"speaker": a, "listener": b, "claim_id": cid, "stance_asserted": "true"}, parts=[(a, "actor"), (b, "target")],
                           summary="passes on some talk", vis="private", minutes=5)

    def rumor(self, cid, town, hops):
        return self.st.add("rumor", {"claim_id": cid, "place": town, "hops": hops}, summary="talk spreads", vis="public")

    def covert_theft(self, victim):
        have, mine = self.inv(victim, "copper") or 0, self.inv(self.pc, "copper")
        e = self.st.add("transfer", {"itype": "copper", "qty": 3, "from": victim, "to": self.pc, "covert": True},
                        changes=[(victim, "inventory.copper", "inc", have, have - 3), (self.pc, "inventory.copper", "inc", mine, (mine or 0) + 3)],
                        parts=[(self.pc, "actor"), (victim, "mentioned")], summary="3 copper change hands", loc=self.loc(), vis="private")
        return e

    def wait(self, minutes):
        self.st.add("time_pass", {"reason": "staged absence"}, parts=[(self.pc, "actor")], minutes=int(minutes), vis="private")

    def chat(self, npc, n=1):
        for i in range(n):
            self.utter(self.pc, npc, "small_talk", f"fine weather, {i}")
            self.utter(npc, self.pc, "small_talk", "it is")


# ==================================================================== cases

def third(q: MemoryQuery, subject: str) -> MemoryQuery:
    """The same question about `subject`, asked of someone else: the listener's role becomes an entity."""
    roles = {k: v for k, v in q.roles.items() if k != "npc"}
    ents = dict(q.entities) | ({q.roles["npc"]: subject} if "npc" in q.roles else {})
    return MemoryQuery(classes=q.classes, roles=roles, entities=ents, route=q.route)


def _swap(q: MemoryQuery) -> MemoryQuery:
    """Wrong direction: who did it and to whom are exchanged."""
    if "npc" in q.roles:
        return MemoryQuery(classes=q.classes, roles={"pc": q.roles["npc"], "npc": q.roles["pc"]} if "pc" in q.roles else {"pc": q.roles["npc"]},
                           entities=q.entities)
    (role_pc,) = q.roles.values()
    (role_b, b), = q.entities.items()
    return MemoryQuery(classes=q.classes, roles={"pc": role_b}, entities={role_pc: b})


class Builder(World):
    """Stages each spec's fixture, applies the world's condition, and yields the cases to ask."""

    def __init__(self, split: str, condition: str, specs_: list[Spec], shared_subjects: int = 0, tag: str = ""):
        super().__init__(split, condition, tag)
        self.specs = [s for s in specs_ if s.condition == condition]
        self.regulars = [self.person("regular", self.here, self.Fsite) for _ in range(shared_subjects)]
        self.ctx: dict[str, dict] = {}
        self.inline: list[tuple[Case, int]] = []         # (case, the seq it is asked at) for the conversation condition

    def subject(self, sp: Spec) -> str:
        if not self.regulars:
            return self.person("local", self.here, self.Fsite)
        mine = self.ctx.setdefault("_regular_classes", {})
        for r in self.regulars:                           # a regular takes at most one case of each class
            if sp.cls not in mine.setdefault(r, set()):
                mine[r].add(sp.cls)
                return r
        raise RuntimeError(f"no regular free for {sp.cls}")

    def positive(self, sp: Spec) -> Case:
        pc, fam = self.pc, family(sp.route)
        S = self.subject(sp)
        ctx = {"S": S}
        if fam == "participant":
            mc, ra, rt = QC[sp.cls]
            a, b = (S, pc) if sp.route == "participant-actor" else (pc, S)
            e, evs = self.deed(sp.cls, a, b)
            q = MemoryQuery(classes=(mc,), roles={"npc": ra, "pc": rt} if a == S else {"pc": ra, "npc": rt})
            ctx.update(event=e, events=evs, a=a, b=b, loc=self.loc())
            if sp.cls in ("insult", "blow") and a == pc:
                self.publish(e)                           # talk of it, as the turn would make: lived memory must still win
        elif fam == "witness":
            mc, ra, rt = QC[sp.cls]
            B = self.person("neighbour", self.here, self.Fsite)
            e, evs = self.deed(sp.cls, pc, B)
            q = MemoryQuery(classes=(mc,), roles={"pc": ra}, entities={rt: B})
            ctx.update(event=e, events=evs, a=pc, b=B, B=B, loc=self.loc())
            if sp.cls in ("insult", "blow"):
                self.publish(e)
        elif fam in ("told", "place"):
            q, ctx2 = self.hearsay(sp, S)
            ctx.update(ctx2)
        else:                                             # indirect: a covert theft noticed later as a loss
            e = self.covert_theft(S)
            cid = self.claim({"statement": CQ.statement("loss", "", self.name(S), self.name(self.loc()), 3, "copper"), "about": S,
                              "place": self.loc(), "t": self.st.cursor, "witnesses": [S], "source_seq": e["seq"], "deed": "loss"})
            q = MemoryQuery(classes=("theft",), roles={"npc": "target"})
            ctx.update(event=e, claim=cid, loc=self.loc())
        self.ctx[sp.id] = ctx
        return Case(sp, S, q, ctx)

    def hearsay(self, sp: Spec, S: str):
        """The PC's deed against B at another site of the town; talk of it reaches S by the spec's route."""
        pc = self.pc
        back = self.loc()
        self.move(pc, self.there)
        B = self.person("victim", self.there, self.Fsite)
        T1 = self.person("onlooker", self.there, self.Fsite)
        hc, ra, rt = HQC[sp.cls]
        if sp.cls == "loan":
            e, evs = self.repaid(B)
        elif sp.cls == "theft":
            e = self.covert_theft(B)
            evs = [e]
        else:
            e, evs = self.deed(sp.cls, pc, B)
        if sp.cls == "theft":
            cid = self.claim({"statement": CQ.statement("theft", self.name(pc), self.name(B), self.name(self.there)), "about": pc,
                              "place": self.there, "t": self.st.cursor, "witnesses": [], "suspects": [B], "deed": "theft",
                              "source_seq": e["seq"]})
            holder = B
        else:
            (cid,) = self.publish(e)
            holder = T1
        if sp.route == "told-1":
            self.tell(holder, S, cid)
        elif sp.route == "told-2-3":
            chain = [holder] + [self.person("gossip", self.Ohome, self.Fsite) for _ in range(1 + self.n % 2)] + [S]
            for x, y in zip(chain, chain[1:]):
                self.tell(x, y, cid)
        elif sp.route == "place-rumour":
            self.rumor(cid, self.F, 1)
        else:
            self.rumor(cid, self.O, 0)
        self.move(pc, back)
        q = MemoryQuery(classes=(hc,), roles={"pc": ra}, entities={rt: B})
        return q, {"event": e, "events": evs, "claim": cid, "B": B, "a": pc, "b": B, "loc": self.there, "holder": holder}

    def negative(self, sp: Spec, pos: Case) -> Case:
        ctx, q, S = pos.ctx, pos.query, pos.npc
        kind = sp.neg
        fam = family(sp.route)
        if kind in ("absent", "rumour_other_town"):
            A = self.person("stranger", self.Gsite, self.Gsite)
            return Case(sp, A, third(q, S), {"neg": kind})
        if kind == "arrived_after":
            n_ = self.person("newcomer", self.Gsite, self.Gsite)
            self.ctx.setdefault("_arrivals", []).append((n_, ctx["loc"]))
            return Case(sp, n_, third(q, S), {"neg": kind})
        if kind == "private_bystander":
            mc, ra, rt = QC[sp.cls]
            b2 = self.person("passer-by", self.here, self.Fsite)
            y = self.person("bystander", self.here, self.Fsite)
            if sp.route == "participant-actor":
                self.private_deed(sp.cls, b2, self.pc)
                q2 = MemoryQuery(classes=(mc,), roles={"pc": rt}, entities={ra: b2})
            else:
                self.private_deed(sp.cls, self.pc, b2)
                q2 = MemoryQuery(classes=(mc,), roles={"pc": ra}, entities={rt: b2})
            return Case(sp, y, q2, {"neg": kind})
        if kind == "twin":
            if "npc" in q.roles or fam in ("told", "place", "indirect"):
                return Case(sp, self.twin(S, self.Gsite), q, {"neg": kind})
            (role_b, b), = q.entities.items()             # a witness asked about the twin of the one it happened to
            return Case(sp, S, MemoryQuery(classes=q.classes, roles=q.roles, entities={role_b: self.twin(b, self.Gsite)}), {"neg": kind})
        if kind == "heard_different":
            other = {"debt": "violence", "promise": "insult", "insult": "violence", "violence": "insult", "theft": "insult"}[q.classes[0]]
            return Case(sp, S, MemoryQuery(classes=(other,), roles=q.roles, entities=q.entities), {"neg": kind})
        if kind == "wrong_direction":
            if fam == "indirect":
                return Case(sp, S, MemoryQuery(classes=("theft",), roles={"pc": "actor", "npc": "target"}), {"neg": kind})
            return Case(sp, S, _swap(q), {"neg": kind})
        if kind == "wrong_class":
            mc = QC[FOREIGN[sp.cls]][0] if FOREIGN[sp.cls] in QC else FOREIGN[sp.cls]
            return Case(sp, S, MemoryQuery(classes=(mc,), roles=q.roles, entities=q.entities), {"neg": kind})
        if kind == "part":
            have = CAL.date(ctx["event"]["t_start"])["part"]
            other = next(n for _, n in CAL.CAL["day_parts"] if n != have)
            return Case(sp, S, MemoryQuery(classes=q.classes, roles=q.roles, entities=q.entities, part=other), {"neg": kind})
        if kind == "place":
            return Case(sp, S, MemoryQuery(classes=q.classes, roles=q.roles, entities=q.entities, place_id=self.Gsite), {"neg": kind})
        if kind == "amount":
            qty = ctx["event"]["payload"].get("qty", 1)
            return Case(sp, S, MemoryQuery(classes=q.classes, roles=q.roles, entities=q.entities, amount=qty + 7), {"neg": kind})
        raise ValueError(kind)

    def private_deed(self, cls, a, b):
        if cls in ("meeting", "insult", "threat", "apology"):
            text = {"meeting": "I am called by my name, nothing more.", "insult": "You are a fool and a cheat.",
                    "threat": "Cross me again and you will regret it.", "apology": "I am sorry for how I spoke before."}[cls]
            return self.utter(a, b, "introduce" if cls == "meeting" else cls, text, vis="private", introduce=cls == "meeting")
        if cls == "gift":
            return self.transfer(a, b, "copper", 2, purpose=None if a == self.pc else "gift", vis="private")
        if cls == "sale":
            if (self.inv(a, "bread") or 0) < 1:
                self.top_up(a, "bread", 1)
            self.transfer(b, a, "copper", 2, purpose="bread", vis="private")
            return self.transfer(a, b, "bread", 1, vis="private")
        if cls == "loan":
            return self.transfer(a, b, "copper", 5, purpose="loan", vis="private")
        if cls == "promise":
            n = 1 + max([int(k.split("-")[1]) for k in self.st.staged["open_items"]] or [0])
            self.st.add("promise", {"id": f"OI-{n:06d}", "holder": a, "counterparty": b, "wording": f"Bring 2 bread to {self.name(b)}."},
                        parts=[(a, "actor"), (b, "target")], summary="an obligation is made", loc=self.loc(), vis="private", salience=2)
            return self.st.add("fulfil", {"item_id": f"OI-{n:06d}", "note": "kept"}, parts=[(a, "actor"), (b, "target")],
                               summary="a promise is kept", loc=self.loc(), vis="private", salience=2, minutes=1)
        if cls == "blow":
            return self.blow(a, b, vis="private")
        raise ValueError(cls)

    # ---------------------------------------------------------------- the world's condition
    def build(self) -> list[Case]:
        pos = [s for s in self.specs if s.intent == "positive"]
        neg = {s.of: s for s in self.specs if s.intent == "negative"}
        cases = []
        for sp in pos:
            c = self.positive(sp)
            n = self.negative(neg[sp.id], c)
            if self.condition == "conversation":          # asked right away, mid-conversation with the PC
                self.chat(c.npc)
                self.st.commit()
                self.inline.append((c, self.g.state["seq"]))
                self.inline.append((n, self.g.state["seq"]))
                yield_now = getattr(self, "on_inline", None)
                if yield_now:
                    yield_now(c)
                    yield_now(n)
                self.wait(1)
            cases += [c, n]
        for who, where in self.ctx.get("_arrivals", []):  # newcomers arrive after everything they are asked about
            self.move(who, where)
        self.apply_condition()
        return cases

    def apply_condition(self):
        cond = self.condition
        if cond == "window":
            self.wait(150)                                # past the conversation's gap (rules/speech.json conversation)
        elif cond in ("3d", "60d", "3y"):
            self.wait({"3d": 3, "60d": 60, "3y": 3 * 365}[cond] * DAY)
        elif cond == "3000x":
            self.st.commit()
            self.exchanges(3000)
            self.st = Stager(self.g)
            self.wait(150)
        elif cond in ("rebuild", "bridged"):
            self.wait(150)
        self.st.commit()
        if cond == "rebuild":
            from runtime import memory as MEMO           # the generator may use the engine; the oracle may not
            assert MEMO.rebuild(self.g.memory.db, self.g.store) == "full"
        elif cond == "bridged":
            self.bridge()

    def exchanges(self, n: int):
        """n exchanges of small talk between the PC and each regular, one turn per regular. The projector applies and
        validates every event (project.replay over the turn); the index then catches up from canon with a full rebuild,
        which equals the incremental index (index.checksums, test_round7_memory) and avoids a per-event state copy."""
        from runtime import memory as MEMO
        g = self.g
        for r in self.regulars:
            evs, seq, t, turn_ = [], g.state["seq"], g.state["clock"], g.store.last_turn() + 1
            for i in range(n):
                for a, b, text in ((self.pc, r, f"nice weather, number {i}"), (r, self.pc, "it is")):
                    seq += 1
                    evs.append({"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn_, "t_start": t, "t_end": t, "kind": "utterance",
                                "participants": [{"id": a, "role": "actor"}, {"id": b, "role": "target"}], "changes": [], "visibility": "local",
                                **project.stamp(), "recorded_at": g.now_fn(), "summary": "speaks", "salience": 1, "location_id": self.here,
                                "payload": {"speaker": a, "listener": b, "text": text, "act": "small_talk", "topic": "", "claims": []}})
            state = project.replay(evs, g.state)
            g.store.commit_turn(request_id=None, turn=turn_, base_seq=g.state["seq"], events=evs, scene_text="", segments=[],
                                scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
            g.state = state
        assert MEMO.rebuild(g.memory.db, g.store) == "full"

    def bridge(self):
        """Every fixture before a checkpoint, a tail after it, then an index rebuilt across the bridge: as when the current
        rules can no longer replay the history before the checkpoint (store.bridge)."""
        from runtime import memory as MEMO
        g = self.g
        g.store.put_checkpoint(g.state)
        self.st = Stager(g)
        self.wait(30)
        self.st.commit()
        real = project.replay

        def refuse_genesis(events, state=None):           # history before the checkpoint "no longer replays"
            if state is None:
                raise project.ProjectError("rules_changed", "staged: history before the checkpoint does not replay")
            return real(events, state)
        project.replay = refuse_genesis
        try:
            assert MEMO.rebuild(g.memory.db, g.store) == "bridged"
        finally:
            project.replay = real


# ==================================================================== belief integrity (48)

@dataclass
class Belief:
    id: str
    kind: str                       # drift | witnessed_beats_retelling | newer_retelling | seen_alive | seen_dead | died_elsewhere
    npc: str
    query: MemoryQuery | None = None
    want_claim: str = ""            # the claim the answer must rest on (drift, conflicts)
    target: str = ""                # the person whose fate is asked (stale beliefs)
    original: str = ""              # the original claim a drift distorts (canon must keep it as it was)


class Beliefs(World):
    """16 drifted rumours, 16 conflicting updates, 16 stale beliefs."""

    def __init__(self, split: str):
        super().__init__(split, "beliefs")
        self.items: list[Belief] = []

    def _deed(self, i):
        """The PC insults or strikes B at the other site; the talk of it (claim C0, witnesses learn it)."""
        pc = self.pc
        self.move(pc, self.there)
        B = self.person("victim", self.there, self.Fsite)
        self.person("onlooker", self.there, self.Fsite)
        cls = ("insult", "blow")[i % 2]
        e, _ = self.deed(cls, pc, B)
        (c0,) = self.publish(e)
        self.move(pc, self.here)
        return B, cls, e, c0

    def _retelling(self, c0: str, statement_form: int, place: str) -> str:
        """A distorted retelling of C0, shaped as world.drifted shapes one (truth false, derived_from, lower credibility)."""
        c = self.st.staged["claims"][c0]
        forms = WORLD.RU["drift"][c["deed"]]
        parts = dict(c["parts"])
        d = {"statement": forms[statement_form % len(forms)].format(**parts), "truth": "false", "about": c["about"], "kind": c.get("kind", "incident"),
             "deed": c["deed"], "parts": parts, "derived_from": c0, "credibility": 0.5, "place": place, "t": self.st.cursor, "witnesses": []}
        d |= {k: c[k] for k in ("ids", "event") if c.get(k) is not None}
        return self.claim(d)

    def build(self) -> list[Belief]:
        pc = self.pc
        for i in range(16):                               # drifted rumours: the holder heard only the distorted telling
            B, cls, e, c0 = self._deed(i)
            c1 = self._retelling(c0, i, self.F)
            self.rumor(c1, self.F, 1)
            H = self.person("listener", self.Fsite, self.Fsite)
            mc, ra, rt = HQC[cls]
            self.items.append(Belief(f"drift-{i}", "drift", H, MemoryQuery(classes=(mc,), roles={"pc": ra}, entities={rt: B}), c1, original=c0))
        for i in range(16):                               # conflicting updates
            B, cls, e, c0 = self._deed(i)
            H = self.person("listener", self.Ohome, self.Fsite)
            c1 = self._retelling(c0, i + 1, self.Ohome)
            teller = self.person("gossip", self.Ohome, self.Fsite)
            self.st.add("learn", {"entity": teller, "claim_id": c1, "route": "told"}, parts=[(teller, "actor")], summary="someone hears it", vis="private")
            mc, ra, rt = HQC[cls]
            q = MemoryQuery(classes=(mc,), roles={"pc": ra}, entities={rt: B})
            if i % 2 == 0:                                # saw it from afar (witnessed), later told a weaker, distorted version
                self.st.add("learn", {"entity": H, "claim_id": c0, "route": "witnessed"}, parts=[(H, "actor")], summary="someone saw it", vis="private")
                self.tell(teller, H, c1)
                self.items.append(Belief(f"conflict-{i}", "witnessed_beats_retelling", H, q, c0, original=c0))
            else:                                         # told one version, then a newer telling of the same story
                first = self.person("gossip", self.Ohome, self.Fsite)
                self.st.add("learn", {"entity": first, "claim_id": c0, "route": "told"}, parts=[(first, "actor")], summary="someone hears it", vis="private")
                self.tell(first, H, c0)
                self.wait(10)
                self.tell(teller, H, c1)
                self.items.append(Belief(f"conflict-{i}", "newer_retelling", H, q, c1, original=c0))
        for i in range(16):                               # stale beliefs about someone's fate
            kind = ("seen_alive", "seen_dead", "died_elsewhere")[i % 3]
            X = self.person("traveller", self.Gsite, self.Gsite) if kind != "died_elsewhere" else \
                self.person("townsman", self.there, self.Ohome)   # lives in H's own town (MEM7-12: a town is no route)
            H = self.person("neighbour", self.here, self.Ohome)
            if kind == "seen_alive":                      # told X died; then X walks in, alive
                n = 1 + max([int(k.split("-")[1]) for k in self.st.staged.get("claims", {})] or [0])
                cid = self.claim({"statement": f"{self.name(X)} has died", "truth": "false", "about": X, "kind": "news", "deed": "death",
                                  "place": self.Gsite, "t": self.st.cursor, "witnesses": []})
                assert cid == f"CLM-{n:06d}"
                g2 = self.person("gossip", self.here, self.Fsite)
                self.st.add("learn", {"entity": g2, "claim_id": cid, "route": "told"}, parts=[(g2, "actor")], summary="someone hears it", vis="private")
                self.tell(g2, H, cid)
                self.move(X, self.here)
            elif kind == "seen_dead":                     # X dies in front of H
                self.move(X, self.here)
                self.st.add("status_change", {"entity": X, "from": "alive", "to": "dead"}, changes=[(X, "status", "set", "alive", "dead")],
                            parts=[(X, "target")], summary=f"{self.name(X)} dies", loc=self.here, vis="local", salience=5)
            else:                                         # X dies across town, out of H's sight; no word of it has reached H
                self.st.add("status_change", {"entity": X, "from": "alive", "to": "dead"}, changes=[(X, "status", "set", "alive", "dead")],
                            parts=[(X, "target")], summary=f"{self.name(X)} dies", loc=self.there, vis="local", salience=5)
            self.items.append(Belief(f"stale-{i}", kind, H, target=X))
        self.wait(150)
        self.st.commit()
        return self.items
