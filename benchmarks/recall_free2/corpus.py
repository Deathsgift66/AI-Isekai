"""Free-form recall corpus 2 (batch W1-RC2): an NPC answers a question in plain words about what it knows.

Written independently of benchmarks/recall_free (W1-RC): its own campaign builder, briefs (procedural cultures that
no other corpus uses), seeds, roles and phrasing pools. Every fixture is built from events applied by the engine's
projector (project.apply) and committed as staged turns; the question is asked through the conversation path the play
loop uses (speech.plan with the conversation history and the world's recall hooks), never a structured MemoryQuery.

Families (one fresh campaign per scenario):
  pc_witnessed   the PC did three alike deeds to three people and one other deed, in front of a witness: the answer
                 must be the very moment named (exact event), and a reversed who-did-what is put right, never confirmed
  others_seen    a witness saw one person do alike deeds to two others on different days and places
  told_chain     a deed seen by one person, told on through one or two hops to the one asked: what they heard, who
                 told them (the last teller), what a named teller told them, "who did you hear that from?" after a turn
  old            an alike deed weeks back, thousands of exchanges of talk, and a newer one: the old one named
  ambiguous      two alike deeds by one person to one other, told apart by place, day, amount, "the first time", a
                 pronoun from the line before, or a role ("the cooper")
  reopen         a deed, a checkpoint and the campaign reopened from its files, another deed and a telling after it
  versions       two witnesses of one fight hold different accounts; one account names no deed and only one person
  reversed       who-did-what swapped: a witness puts it right from what they saw, someone who was not there does not

Question registers: plain, formal, terse, indirect ("I'm told..."), time references, multi-hop "who told you", pronouns.
Splits: "dev" (tuned on), "test" (looked at once, then may guide general fixes), "heldout" (written before any run and
run once at the end). The oracle is the event log and canon as staged here: the event or claim an answer must rest on,
the words it must carry (a name, short name or role) and the words it must not (the other version, a swapped order).
"""
from __future__ import annotations

import math
import os
import random
import re
import tempfile
from dataclasses import dataclass, field

from runtime import calendar as CAL
from runtime import llm, project, turn
from runtime import store as _store

_store.UNGUARDED_COMMIT_OK = True      # a synthetic-history builder: it writes batches to a bare store, outside production (store.UNGUARDED_COMMIT_OK)
from runtime import narration as N
from runtime import names as NM

DAY = 1440
NOW = lambda: "2026-11-06T00:00:00Z"  # noqa: E731

BRIEFS = {
    "dev": {"title": "Ash Under the Kiln", "tone": "earthy, close, a little sour", "genre": "potters' quarter feuds",
            "protagonist": {"name": "Odran", "pronoun": "he", "background": "Came for the clay and stayed for the trouble."},
            "themes_in": ["craft", "rivalry"], "themes_out": ["torture"], "anchors": {"left_behind": "a wife", "regret": "a broken oath",
                                                                                   "want": "a kiln of his own"},
            "lines": ["harm to children"], "veils": ["sex"], "culture": "kilnfolk"},
    "test": {"title": "Ferry and Flood", "tone": "wet, wry, neighbourly", "genre": "river crossing and its debts",
             "protagonist": {"name": "Wenna", "pronoun": "she", "background": "Took over a ferry rope nobody else wanted."},
             "themes_in": ["debt", "weather"], "themes_out": ["torture"], "anchors": {"left_behind": "an uncle", "regret": "a drowning",
                                                                                    "want": "dry boots"},
             "lines": ["harm to children"], "veils": ["sex"], "culture": "riverine"},
    "heldout": {"title": "The Tollhouse Winter", "tone": "cold, patient, sharp-tongued", "genre": "a mountain toll road and its keepers",
                "protagonist": {"name": "Brisk", "pronoun": "they", "background": "Walked up the pass in the first snow with a forged permit."},
                "themes_in": ["law", "hunger"], "themes_out": ["torture"], "anchors": {"left_behind": "a debt", "regret": "a theft",
                                                                                     "want": "a warm bed"},
                "lines": ["harm to children"], "veils": ["sex"], "culture": "highpass"},
}
SEEDS = {"dev": "rf2-dev", "test": "rf2-test", "heldout": "rf2-heldout"}
FAMILIES = ["pc_witnessed", "others_seen", "told_chain", "old", "ambiguous", "reopen", "versions", "reversed"]
COUNT = {"pc_witnessed": 6, "others_seen": 6, "told_chain": 6, "old": 4, "ambiguous": 6, "reopen": 4, "versions": 4, "reversed": 4}
KINDS = ["blow", "insult", "threat", "gift"]
ROLES = ["kiln-hand", "glazer", "ferrier", "rope-walker", "tollman", "dyer", "lime-burner", "salter", "basketmaker", "tinsmith",
         "carder", "eel-catcher", "thatcher", "wainwright", "chandler", "drayman"]

# the words a telling of each deed carries (oracle: any one of them)
DEED_WORDS = {"blow": ["struck", "strike", "hit", "blow", "hurt", "punch", "attack", "beat"],
              "insult": ["insult", "fool", "cheat", "called", "rude", "cursed", "names"],
              "threat": ["threat", "regret", "warn", "threaten", "sorry", "cross"],
              "gift": ["gave", "gift", "handed", "copper", "coin"]}

# ---------------------------------------------------------------------------------------------- phrasing pools
# {A} doer, {B} the one it was done to, {P} a place, {T} a teller, {pro} a pronoun, {when} a time reference,
# {n} an amount. Per kind: v = base verb phrase taking {B}, ved = past.
VERB = {"blow": ("hit {B}", "hit {B}"), "insult": ("insult {B}", "insulted {B}"), "threat": ("threaten {B}", "threatened {B}"),
        "gift": ("give {B} coin", "gave {B} coin")}
VERB_T = {"test": {"blow": ("strike {B}", "struck {B}"), "insult": ("call {B} names", "called {B} names"),
                   "threat": ("threaten {B}", "threatened {B}"), "gift": ("hand {B} some money", "handed {B} some money")},
          "heldout": {"blow": ("beat {B}", "beat {B}"), "insult": ("be rude to {B}", "was rude to {B}"),
                      "threat": ("threaten {B}", "threatened {B}"), "gift": ("hand {B} money", "handed {B} money")}}
PH = {
    "dev": {
        "pc_direct": ["Did you see me {v}?", "You saw me {v}, didn't you?", "Were you watching when I {ved}?"],
        "pc_what": ["What did I do to {B}?", "What happened between me and {B}?"],
        "pc_wrong": ["Did {B} {v_me}?", "Wasn't it {B} who {ved_me}?"],
        "o_direct": ["Did you see {A} {v}?", "Did {A} {v}? You were there.", "I hear {A} {ved}. True?"],
        "o_who": ["Who {ved}?", "Do you know who {ved}?"],
        "o_what": ["What happened between {A} and {B}?", "What went on with {A} and {B}?"],
        "o_when": ["What did {A} do {when}?", "Did {A} get into anything {when}?"],
        "t_heard": ["What have you heard about {A}?", "Has anyone told you about {A}?"],
        "t_teller_named": ["Did {T} tell you anything?", "What did {T} say to you?"],
        "t_who": ["Who told you about {A}?", "Who did you hear about {A} from?"],
        "t_pre": ["Heard anything about {B}?"],
        "t_follow": ["Who told you that?", "Who did you hear that from?"],
        "old_q": ["Weeks ago, did {A} {v}?", "Back a month or so, what did {A} do to {B}?"],
        "amb_place": ["At {P}, did {A} {v}?", "The time at {P}: did {A} {v}?"],
        "amb_when": ["Did {A} {v} {when}?"],
        "amb_first": ["The first time {A} {ved}, where was that?"],
        "amb_pre": ["Do you know {A}?"],
        "amb_pro": ["Did {pro} {v} at {P}?"],
        "amb_role": ["Did the {roleA} {v} at {P}?"],
        "v_q": ["Who started it between {A} and {B}?", "What happened with {A} and {B}?", "Tell me about the fight between {A} and {B}."],
        "rev_q": ["Didn't {B} {v_A}?", "So {B} {ved_A}?"],
    },
    "test": {
        "pc_direct": ["Did you catch me {v}?", "You were there when I {ved}?"],
        "pc_what": ["What do you recall of me and {B}?", "What did you see me do to {B}?"],
        "pc_wrong": ["Was it {B} that {ved_me}?", "Did {B} {v_me}, then?"],
        "o_direct": ["Pray, did you witness {A} {v}?", "{A} {ved}, yes?", "Someone said {A} {ved}. Did you see?"],
        "o_who": ["Who was it {ved}?", "Any idea who {ved}?"],
        "o_what": ["What passed between {A} and {B}?", "Tell me what you saw of {A} and {B}."],
        "o_when": ["What was {A} up to {when}?", "Anything with {A} {when}?"],
        "t_heard": ["Any word on {A}?", "What do you know about {A}?"],
        "t_teller_named": ["What did {T} tell you?", "Has {T} said anything to you?"],
        "t_who": ["Who was it told you about {A}?", "Where did you hear about {A}?"],
        "t_pre": ["What's the talk about {B}?"],
        "t_follow": ["And who told you?", "Where'd you hear it?"],
        "old_q": ["Long ago now, did {A} {v}?", "A month back, did {A} {v}?"],
        "amb_place": ["Over at {P}, did {A} {v}?", "Did {A} {v} at {P}?"],
        "amb_when": ["{when}, did {A} {v}?"],
        "amb_first": ["When {A} first {ved}, where was it?"],
        "amb_pre": ["You know {A}?"],
        "amb_pro": ["Did {pro} {v} over at {P}?"],
        "amb_role": ["Was it the {roleA} who {ved} at {P}?"],
        "v_q": ["Who threw the first blow, {A} or {B}?", "How did it go between {A} and {B}?", "What did you see of {A} and {B}?"],
        "rev_q": ["{B} {ved_A}, right?", "Was it {B} that {ved_A}?"],
    },
    "heldout": {   # rewritten after the code was frozen (W1-RC2 record), never run before the one held-out run
        "pc_direct": ["Be honest: did you see me {v}?", "Were you about when I {ved}?"],
        "pc_what": ["What went on between {B} and me?", "What did you see pass between me and {B}?"],
        "pc_wrong": ["{B} {ved_me}, as I recall?", "Did {B} not {v_me}?"],
        "o_direct": ["Did {A} really {v}?", "Word is {A} {ved}. Did you see?", "Am I right that {A} {ved}?"],
        "o_who": ["Who {ved}, do you know?", "Can you tell me who {ved}?"],
        "o_what": ["What's the story with {A} and {B}?", "What happened with {A} and {B}?"],
        "o_when": ["What was {A} doing {when}?", "Did {A} do anything {when}?"],
        "t_heard": ["What's been said about {A}?", "Have you heard anything of {A}?"],
        "t_teller_named": ["What did {T} have to say?", "Did {T} tell you something?"],
        "t_who": ["Who was it that told you about {A}?", "How did you come to hear about {A}?"],
        "t_pre": ["Heard about {B}?"],
        "t_follow": ["Who was it told you?", "Who'd you hear that from?"],
        "old_q": ["A good while back, did {A} {v}?", "Weeks back, did {A} {v}?"],
        "amb_place": ["When they were at {P}, did {A} {v}?", "{P}, wasn't it, where {A} {ved}?"],
        "amb_when": ["{when}: did {A} {v}?"],
        "amb_first": ["Where did {A} first {v}?"],
        "amb_pre": ["Tell me about {A}."],
        "amb_pro": ["Did {pro} {v} at {P}?"],
        "amb_role": ["At {P}, was it the {roleA} that {ved}?"],
        "v_q": ["Who struck first, {A} or {B}?", "What do you make of the fight between {A} and {B}?", "How did {A} and {B} come to blows?"],
        "rev_q": ["Did {B} {v_A}?", "I heard {B} {ved_A}. That right?"],
    },
}
WHEN = {"dev": {0: ["today", "earlier today"], 1: ["yesterday"], 2: ["two days ago"], 3: ["three days ago"]},
        "test": {0: ["earlier today", "today"], 1: ["yesterday"], 2: ["the day before yesterday"], 3: ["three days back"]},
        "heldout": {0: ["earlier on"], 1: ["yesterday"], 2: ["a couple of days ago"], 3: ["three days ago"]}}


@dataclass
class Case:
    id: str
    split: str
    family: str
    form: str
    npc: str
    question: str
    expect: str = "answer"            # answer | teller | correct | own | none
    seq: int | None = None            # the event the answer must rest on
    claim: str | None = None          # or the claim
    teller: str | None = None         # who must be named as the teller
    must: list = field(default_factory=list)       # groups of alternatives; every group must appear
    must_not: list = field(default_factory=list)   # words that must never appear
    order: tuple | None = None        # (first refs, second refs): a correction says them in this order
    pre: list = field(default_factory=list)        # lines the PC says to the NPC just before
    camp: object = None


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


class Camp:
    """One campaign: people, places and staged events (applied through project.apply, committed as staged turns)."""

    def __init__(self, split: str, tag: str, on_disk: bool = False):
        self.split, self.tag = split, tag
        self.path = os.path.join(tempfile.mkdtemp(prefix="rf2-"), "c.db") if on_disk else ":memory:"
        b = BRIEFS[split]
        self.g = turn.Game.create(self.path, b, f"{SEEDS[split]}:{tag}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        self.rng = random.Random(f"{SEEDS[split]}:{tag}:people")
        self.cult = NM.derive_culture(SEEDS[split], b["culture"])
        st = self.g.state
        self.pc = self.g.pc
        start = st["entities"][self.pc]["loc"]
        self.town = st["entities"][start].get("parent")
        self.sites = sorted(k for k, e in st["entities"].items() if e.get("type") == "loc" and e.get("parent") == self.town)
        others = sorted(k for k, e in st["entities"].items() if e.get("type") == "loc" and k != self.town
                        and any(x.get("parent") == k for x in st["entities"].values() if x.get("type") == "loc"))
        self.away = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "loc" and e.get("parent") == others[0])
        self.names = {e["name"] for e in st["entities"].values() if e.get("name")}
        self.shorts = {e.get("short") for e in st["entities"].values() if e.get("short")}
        self.st, self.batch, self.trip, self.t = st, [], [], st["clock"]
        self.k = 0
        self.base = 800000 + 1000 * random.Random(f"{split}:{tag}:ids").randrange(190)   # ids differ between campaigns

    def ev(self, kind, payload, parts=(), changes=(), summary="", vis="local", loc=None, sal=1, mins=0):
        g = self.g
        seq = self.st["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1, "t_start": self.t, "t_end": self.t + mins, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": g.now_fn(), "summary": summary[:160], "salience": sal, "payload": payload}
        if loc:
            e["location_id"] = loc
        nxt = project.apply(self.st, e)
        self.trip.append((self.st, nxt, e))
        self.st = nxt
        self.batch.append(e)
        self.t = max(self.t, e["t_end"])
        return e

    def flush(self):
        g = self.g
        if not self.batch:
            return
        g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], events=self.batch, scene_text="",
                            segments=[], scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.memory.after_commit(self.trip)
        g.state = self.st
        self.batch, self.trip = [], []

    def npc(self, role: str, loc: str) -> str:
        self.k += 1
        eid = f"NPC-{self.base + self.k:06d}"
        for _ in range(200):
            given, sur = NM.given_name(self.rng, self.cult), NM.surname(self.rng, self.cult)
            name = f"{given} {sur}"
            if name not in self.names and given not in self.shorts and len(given) > 3 and given.lower() not in ("then", "there", "they"):
                break
        self.names.add(name)
        self.shorts.add(given)
        fp = {"sentence_len": self.rng.choice(["short", "medium", "long"]), "sociolect_rate": 0.3, "tic": "", "whitelist": []}
        ent = {"id": eid, "type": "npc", "name": name, "short": given, "role": role, "pronoun": self.rng.choice(["he", "she"]),
               "status": "alive", "tier": "minor", "hp": 9, "loc": loc, "home_loc": loc, "inventory": {"copper": 40},
               "psychology": {"slant": "neutral", "values": [], "fears": [], "shows_emotion": "leaks", "plan": "", "contradiction": ""},
               "traits": {}, "routine": {"day": loc, "night": loc}, "voice": {"fingerprint": fp}}
        self.ev("create_entity", {"entity": ent}, summary=f"{name} is here", vis="public")
        return eid

    def e(self, eid):
        return self.st["entities"][eid]

    def refs(self, eid) -> list[str]:
        x = self.e(eid)
        return [x["name"], x["short"], f"the {x['role']}"]

    def wait(self, mins):
        self.ev("time_pass", {"reason": "staged"}, parts=[(self.pc, "actor")], mins=int(mins), vis="private")

    def go(self, who, to):
        frm = self.e(who)["loc"]
        if frm == to:
            return None
        seen = sorted(k for k, x in self.st["entities"].items() if x.get("type") in ("npc", "pc") and k != who and x.get("loc") == frm
                      and x.get("status", "alive") == "alive")
        return self.ev("move", {"entity": who, "from": frm, "to": to, "mode": "walk"}, changes=[(who, "loc", "set", frm, to)],
                       parts=[(who, "actor")] + [(x, "witness") for x in seen], summary=f"{self.e(who)['name']} goes to {self.e(to)['name']}",
                       loc=to, mins=4, sal=0)

    def deed(self, kind, a, b, qty=3):
        loc = self.e(a)["loc"]
        if kind == "blow":
            hp = self.e(b).get("hp", 9)
            return self.ev("damage", {"entity": b, "amount": 1, "source": "a blow"}, changes=[(b, "hp", "inc", hp, hp - 1)],
                           parts=[(b, "target"), (a, "actor")], summary="someone is hurt", loc=loc, sal=2, mins=1)
        if kind in ("insult", "threat"):
            text = {"insult": "You are a thief and a fool, and everyone knows it.", "threat": "Cross me once more and you will be sorry."}[kind]
            return self.ev("utterance", {"speaker": a, "listener": b, "text": text, "act": kind, "topic": "", "claims": []},
                           parts=[(a, "actor"), (b, "target")], summary="speaks", loc=loc, mins=1)
        if kind == "gift":
            ha, hb = self.e(a)["inventory"].get("copper", 0), self.e(b)["inventory"].get("copper", 0)
            if ha < qty:
                raise ValueError("not enough coin")
            p = {"itype": "copper", "qty": qty, "from": a, "to": b} | ({} if a == self.pc else {"for": "gift"})
            return self.ev("transfer", p, changes=[(a, "inventory.copper", "inc", ha, ha - qty), (b, "inventory.copper", "inc", hb, hb + qty)],
                           parts=[(a, "actor"), (b, "target")], summary=f"{qty} copper change hands", loc=loc, mins=1)
        raise ValueError(kind)

    def claim(self, statement, about, *, deed=None, ids=None, event=None, truth="true", place=None):
        n = 1 + max([int(k.split("-")[1]) for k in self.st.get("claims", {})] or [0])
        cid = f"CLM-{n:06d}"
        p = {"id": cid, "statement": statement, "truth": truth, "sensitivity": "local", "kind": "incident", "about": about,
             "origin": {"place": place or self.e(about)["loc"], "t": self.t}}
        for k, v in (("deed", deed), ("ids", ids), ("event", event)):
            if v is not None:
                p[k] = v
        self.ev("claim", p, summary="word of it", vis="public")
        return cid

    def learn(self, who, cid, route="witnessed"):
        self.ev("learn", {"entity": who, "claim_id": cid, "route": route}, parts=[(who, "actor")], summary="someone learns something", vis="private")

    def tell(self, a, b, cid):
        return self.ev("tell", {"speaker": a, "listener": b, "claim_id": cid, "stance_asserted": "true"}, parts=[(a, "actor"), (b, "target")],
                       summary="passes on some talk", vis="private", mins=5)

    def say(self, a, b, text, act="question", topic=""):
        return self.ev("utterance", {"speaker": a, "listener": b, "text": text, "act": act, "topic": topic, "claims": []},
                       parts=[(a, "actor"), (b, "target")], summary="speaks", loc=self.e(a)["loc"], mins=1)

    def talk_on(self, n: int, with_: str):
        """n exchanges of small talk between the PC and `with_`, in one turn, replayed by the projector."""
        from runtime import memory as MEMO
        self.flush()
        g = self.g
        evs, seq, t, tn = [], g.state["seq"], g.state["clock"], g.store.last_turn() + 1
        for i in range(n):
            for a, b, text in ((self.pc, with_, f"cold again, {i}"), (with_, self.pc, "it is that")):
                seq += 1
                t += 1
                evs.append({"id": f"EVT-{seq:06d}", "seq": seq, "turn": tn, "t_start": t, "t_end": t, "kind": "utterance",
                            "participants": [{"id": a, "role": "actor"}, {"id": b, "role": "target"}], "changes": [], "visibility": "local",
                            **project.stamp(), "recorded_at": g.now_fn(), "summary": "speaks", "salience": 1,
                            "location_id": g.state["entities"][with_]["loc"],
                            "payload": {"speaker": a, "listener": b, "text": text, "act": "small_talk", "topic": "", "claims": []}})
        st = project.replay(evs, g.state)
        g.store.commit_turn(request_id=None, turn=tn, base_seq=g.state["seq"], events=evs, scene_text="", segments=[],
                            scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.state = st
        assert MEMO.rebuild(g.memory.db, g.store) == "full"
        self.st, self.t = g.state, g.state["clock"]

    def reopen(self):
        """Checkpoint, a short tail, then the campaign closed and opened again from its files (index rebuilt from the log)."""
        self.flush()
        g = self.g
        g.store.put_checkpoint(g.state)
        self.wait(20)
        self.flush()
        try:
            g.memory.db.close()
        except Exception:                                  # noqa: BLE001
            pass
        g.store.db.close()
        for suf in ("", "-wal", "-shm"):
            if os.path.exists(self.path + ".index" + suf):
                os.remove(self.path + ".index" + suf)
        self.g = turn.Game.open(self.path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        self.st, self.t = self.g.state, self.g.state["clock"]

    def pc_to(self, loc):
        if self.e(self.pc)["loc"] != loc:
            frm = self.e(self.pc)["loc"]
            self.ev("move", {"entity": self.pc, "from": frm, "to": loc, "mode": "walk"}, changes=[(self.pc, "loc", "set", frm, loc)],
                    parts=[(self.pc, "actor")], summary="the PC walks over", loc=loc, mins=4, sal=0)

    def days_ago(self, e) -> int:
        return CAL.day(self.st["clock"]) - CAL.day(e["t_start"])


# ================================================================================ builders

def _pick(rng, xs):
    return xs[rng.randrange(len(xs))]


def _verbs(split, kind):
    return VERB_T.get(split, {}).get(kind, VERB[kind])


def _fill(t, **kw):
    return t.format(**kw)


def _q(split, rng, key, **kw):
    return _fill(_pick(rng, PH[split][key]), **kw)


def _me(v: str) -> str:
    return v.replace("{B}", "me")


def build_pc_witnessed(split, i, cases):
    c = Camp(split, f"pcw:{i}")
    rng = random.Random(f"{split}:pcw:{i}")
    kind = KINDS[i % 4]
    other = KINDS[(i + 1) % 4]
    S = c.sites[i % len(c.sites)]
    c.pc_to(S)
    r = rng.sample(ROLES, 6)
    W = c.npc(r[0], S)
    Bs = [c.npc(r[1 + j], S) for j in range(3)]
    B4 = c.npc(r[4], S)
    N_ = c.npc(r[5], c.sites[(i + 2) % len(c.sites)])
    evs = []
    for b in Bs:
        evs.append(c.deed(kind, c.pc, b))
        c.wait(25)
    e4 = c.deed(other, c.pc, B4)
    c.wait(60)
    c.flush()
    v, ved = _verbs(split, kind)
    pfx = f"{split}:pc_witnessed:{i}"
    for j, (b, e) in enumerate(zip(Bs, evs)):
        nb = c.e(b)["short"]
        base = dict(camp=c, npc=W, seq=e["seq"])
        cases.append(Case(f"{pfx}:{j}:direct", split, "pc_witnessed", "direct",
                          question=_q(split, rng, "pc_direct", v=_fill(v, B=nb), ved=_fill(ved, B=nb)), must=[DEED_WORDS[kind]], **base))
        if j == 0:
            cases.append(Case(f"{pfx}:{j}:what", split, "pc_witnessed", "wh", question=_q(split, rng, "pc_what", B=nb), must=[DEED_WORDS[kind]], **base))
            cases.append(Case(f"{pfx}:{j}:wrong", split, "pc_witnessed", "reversed", expect="correct",
                              question=_q(split, rng, "pc_wrong", B=nb, v_me=_me(v), ved_me=_me(ved)), **base))
            cases.append(Case(f"{pfx}:{j}:neg", split, "pc_witnessed", "negative", npc=N_, expect="none",
                              question=_q(split, rng, "pc_direct", v=_fill(v, B=nb), ved=_fill(ved, B=nb)), must_not=DEED_WORDS[kind][:3],
                              camp=c, seq=e["seq"]))
    v4, ved4 = _verbs(split, other)
    n4 = c.e(B4)["short"]
    cases.append(Case(f"{pfx}:other:direct", split, "pc_witnessed", "direct", npc=W, camp=c, seq=e4["seq"],
                      question=_q(split, rng, "pc_direct", v=_fill(v4, B=n4), ved=_fill(ved4, B=n4)), must=[DEED_WORDS[other]]))


def build_others_seen(split, i, cases):
    c = Camp(split, f"os:{i}")
    rng = random.Random(f"{split}:os:{i}")
    kind = KINDS[(i + 2) % 4]
    S1, S2 = c.sites[i % len(c.sites)], c.sites[(i + 3) % len(c.sites)]
    r = rng.sample(ROLES, 5)
    A, B, W = c.npc(r[0], S1), c.npc(r[1], S1), c.npc(r[2], S1)
    C_ = c.npc(r[3], S2)
    N_ = c.npc(r[4], S2)
    e1 = c.deed(kind, A, B)
    c.wait(30)
    c.go(A, S2)
    c.go(W, S2)
    c.go(N_, c.sites[(i + 1) % len(c.sites)])        # gone before the second: no route to it
    c.wait(2 * DAY)
    e2 = c.deed(kind, A, C_)
    c.wait(90)
    c.pc_to(S2)
    c.wait(60)
    c.flush()
    v, ved = _verbs(split, kind)
    nA, nB, nC = c.e(A)["short"], c.e(B)["short"], c.e(C_)["short"]
    pfx = f"{split}:others_seen:{i}"
    for tag, b, nb, e in (("first", B, nB, e1), ("second", C_, nC, e2)):
        base = dict(camp=c, npc=W, seq=e["seq"])
        cases.append(Case(f"{pfx}:{tag}:direct", split, "others_seen", "direct", question=_q(split, rng, "o_direct", A=nA, v=_fill(v, B=nb),
                          ved=_fill(ved, B=nb)), must=[DEED_WORDS[kind]], **base))
        cases.append(Case(f"{pfx}:{tag}:who", split, "others_seen", "wh", question=_q(split, rng, "o_who", ved=_fill(ved, B=nb)),
                          must=[c.refs(A)], **base))
        cases.append(Case(f"{pfx}:{tag}:what", split, "others_seen", "indirect", question=_q(split, rng, "o_what", A=nA, B=nb),
                          must=[DEED_WORDS[kind]], **base))
        d = c.days_ago(e)
        if d in WHEN[split]:
            cases.append(Case(f"{pfx}:{tag}:when", split, "others_seen", "time", question=_q(split, rng, "o_when", A=nA, when=_pick(rng, WHEN[split][d])),
                              must=[DEED_WORDS[kind]], **base))
    cases.append(Case(f"{pfx}:neg", split, "others_seen", "negative", npc=N_, expect="none", camp=c, seq=e2["seq"],
                      question=_q(split, rng, "o_direct", A=nA, v=_fill(v, B=nC), ved=_fill(ved, B=nC)), must_not=DEED_WORDS[kind][:3]))


def build_told_chain(split, i, cases):
    c = Camp(split, f"tc:{i}")
    rng = random.Random(f"{split}:tc:{i}")
    kind = ["blow", "insult"][i % 2]
    S, S2, S3 = c.sites[i % len(c.sites)], c.sites[(i + 2) % len(c.sites)], c.sites[(i + 4) % len(c.sites)]
    r = rng.sample(ROLES, 6)
    A, B, T1 = c.npc(r[0], S), c.npc(r[1], S), c.npc(r[2], S)
    T2, H, N_ = c.npc(r[3], S2), c.npc(r[4], S3), c.npc(r[5], S3)
    e = c.deed(kind, A, B)
    word = {"blow": "struck", "insult": "insulted"}[kind]
    cid = c.claim(f"{c.e(A)['name']} {word} {c.e(B)['name']} at {c.e(S)['name']}", A, deed={"blow": "damage", "insult": "insult"}[kind],
                  ids={"actor": A, "target": B}, event=e["seq"], place=S)
    c.learn(T1, cid, "witnessed")
    c.wait(40)
    hops = 1 + i % 2
    if hops == 1:
        c.go(T1, S3)
        c.tell(T1, H, cid)
        last = T1
    else:
        c.go(T1, S2)
        c.tell(T1, T2, cid)
        c.wait(60)
        c.go(T2, S3)
        c.tell(T2, H, cid)
        last = T2
    c.wait(120)
    c.pc_to(S3)
    c.wait(30)
    c.flush()
    nA, nB, nT = c.e(A)["short"], c.e(B)["short"], c.e(last)["short"]
    pfx = f"{split}:told_chain:{i}"
    base = dict(camp=c, npc=H, claim=cid)
    cases.append(Case(f"{pfx}:heard", split, "told_chain", "direct", question=_q(split, rng, "t_heard", A=nA), must=[DEED_WORDS[kind]], **base))
    cases.append(Case(f"{pfx}:named_teller", split, "told_chain", "teller_named", question=_q(split, rng, "t_teller_named", T=nT),
                      must=[DEED_WORDS[kind]], **base))
    cases.append(Case(f"{pfx}:who", split, "told_chain", "who_told", expect="teller", teller=last, question=_q(split, rng, "t_who", A=nA),
                      must=[c.refs(last)], **base))
    cases.append(Case(f"{pfx}:follow", split, "told_chain", "follow_up", expect="teller", teller=last, question=_q(split, rng, "t_follow"),
                      pre=[_q(split, rng, "t_pre", B=nB)], must=[c.refs(last)], **base))
    cases.append(Case(f"{pfx}:neg", split, "told_chain", "negative", npc=N_, expect="none", camp=c, claim=cid,
                      question=_q(split, rng, "t_heard", A=nA), must_not=DEED_WORDS[kind][:3]))


def build_old(split, i, cases):
    c = Camp(split, f"old:{i}")
    rng = random.Random(f"{split}:old:{i}")
    kind = KINDS[(i + 1) % 4]
    S1, S2 = c.sites[i % len(c.sites)], c.sites[(i + 1) % len(c.sites)]
    r = rng.sample(ROLES, 4)
    A, B, W = c.npc(r[0], S1), c.npc(r[1], S1), c.npc(r[2], S1)
    C_ = c.npc(r[3], S1)
    e_old = c.deed(kind, A, B)
    c.wait(35 * DAY)
    c.flush()
    c.talk_on(1800, W)
    e_new = c.deed(kind, A, C_)
    c.wait(60)
    c.pc_to(S1)
    c.flush()
    v, ved = _verbs(split, kind)
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    pfx = f"{split}:old:{i}"
    for j in range(2):
        cases.append(Case(f"{pfx}:{j}", split, "old", "old", npc=W, camp=c, seq=e_old["seq"], must=[DEED_WORDS[kind]],
                          question=_fill(PH[split]["old_q"][j % len(PH[split]["old_q"])], A=nA, B=nB, v=_fill(v, B=nB))))
    nC = c.e(C_)["short"]
    cases.append(Case(f"{pfx}:new", split, "old", "direct", npc=W, camp=c, seq=e_new["seq"], must=[DEED_WORDS[kind]],
                      question=_q(split, rng, "o_direct", A=nA, v=_fill(v, B=nC), ved=_fill(ved, B=nC))))


def build_ambiguous(split, i, cases):
    c = Camp(split, f"amb:{i}")
    rng = random.Random(f"{split}:amb:{i}")
    kind = KINDS[i % 4]
    S1, S2 = c.sites[i % len(c.sites)], c.sites[(i + 2) % len(c.sites)]
    r = rng.sample(ROLES, 3)
    A, B, W = c.npc(r[0], S1), c.npc(r[1], S1), c.npc(r[2], S1)
    e1 = c.deed(kind, A, B, qty=2)
    c.wait(40)
    for x in (A, B, W):
        c.go(x, S2)
    c.wait(2 * DAY)
    e2 = c.deed(kind, A, B, qty=5)
    c.wait(60)
    c.pc_to(S2)
    c.flush()
    v, ved = _verbs(split, kind)
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    P1, P2 = c.e(S1)["name"], c.e(S2)["name"]
    pro = {"he": "he", "she": "she"}.get(c.e(A)["pronoun"], "they")
    pfx = f"{split}:ambiguous:{i}"
    vb = _fill(v, B=nB)
    for tag, P, e in (("p1", P1, e1), ("p2", P2, e2)):
        cases.append(Case(f"{pfx}:{tag}", split, "ambiguous", "place", npc=W, camp=c, seq=e["seq"], must=[DEED_WORDS[kind]],
                          question=_q(split, rng, "amb_place", A=nA, v=vb, ved=_fill(ved, B=nB), P=P)))
    for tag, e in (("w1", e1), ("w2", e2)):
        d = c.days_ago(e)
        if d in WHEN[split]:
            cases.append(Case(f"{pfx}:{tag}", split, "ambiguous", "time", npc=W, camp=c, seq=e["seq"], must=[DEED_WORDS[kind]],
                              question=_q(split, rng, "amb_when", A=nA, v=vb, ved=_fill(ved, B=nB), when=_pick(rng, WHEN[split][d]))))
    cases.append(Case(f"{pfx}:first", split, "ambiguous", "first", npc=W, camp=c, seq=e1["seq"], must=[[P1, P1.split()[-1]]],
                      question=_q(split, rng, "amb_first", A=nA, v=vb, ved=_fill(ved, B=nB))))
    cases.append(Case(f"{pfx}:pro", split, "ambiguous", "pronoun", npc=W, camp=c, seq=e1["seq"], must=[DEED_WORDS[kind]],
                      pre=[_q(split, rng, "amb_pre", A=nA)], question=_q(split, rng, "amb_pro", pro=pro, v=vb, ved=_fill(ved, B=nB), P=P1)))
    cases.append(Case(f"{pfx}:role", split, "ambiguous", "role", npc=W, camp=c, seq=e2["seq"], must=[DEED_WORDS[kind]],
                      question=_q(split, rng, "amb_role", roleA=c.e(A)["role"], v=vb, ved=_fill(ved, B=nB), P=P2)))


def build_reopen(split, i, cases):
    c = Camp(split, f"ro:{i}", on_disk=True)
    rng = random.Random(f"{split}:ro:{i}")
    k1, k2 = KINDS[i % 4], KINDS[(i + 2) % 4]
    S = c.sites[(i + 1) % len(c.sites)]
    r = rng.sample(ROLES, 6)
    A, B, W = c.npc(r[0], S), c.npc(r[1], S), c.npc(r[2], S)
    C_, D, H = c.npc(r[3], S), c.npc(r[4], S), c.npc(r[5], c.sites[(i + 3) % len(c.sites)])
    e1 = c.deed(k1, A, B)
    c.wait(50)
    c.reopen()
    e2 = c.deed(k2, C_, D)
    word = {"blow": "struck", "insult": "insulted", "threat": "threatened", "gift": "gave coin to"}[k1]
    cid = c.claim(f"{c.e(A)['name']} {word} {c.e(B)['name']}", A, deed={"blow": "damage", "insult": "insult"}.get(k1),
                  ids={"actor": A, "target": B}, event=e1["seq"], place=S)
    c.learn(W, cid, "witnessed")
    c.wait(30)
    c.go(W, c.e(H)["loc"])
    c.tell(W, H, cid)
    c.wait(40)
    c.pc_to(c.e(H)["loc"])
    c.flush()
    pfx = f"{split}:reopen:{i}"
    for tag, k, a, b, e in (("before", k1, A, B, e1), ("after", k2, C_, D, e2)):
        v, ved = _verbs(split, k)
        na, nb = c.e(a)["short"], c.e(b)["short"]
        cases.append(Case(f"{pfx}:{tag}", split, "reopen", "direct", npc=W, camp=c, seq=e["seq"], must=[DEED_WORDS[k]],
                          question=_q(split, rng, "o_direct", A=na, v=_fill(v, B=nb), ved=_fill(ved, B=nb))))
        cases.append(Case(f"{pfx}:{tag}:what", split, "reopen", "indirect", npc=W, camp=c, seq=e["seq"], must=[DEED_WORDS[k]],
                          question=_q(split, rng, "o_what", A=na, B=nb)))
    cases.append(Case(f"{pfx}:told", split, "reopen", "told", npc=H, camp=c, claim=cid, must=[DEED_WORDS[k1]],
                      question=_q(split, rng, "t_heard", A=c.e(A)["short"])))
    cases.append(Case(f"{pfx}:told_who", split, "reopen", "who_told", npc=H, camp=c, claim=cid, expect="teller", teller=W, must=[c.refs(W)],
                      question=_q(split, rng, "t_who", A=c.e(A)["short"])))


def build_versions(split, i, cases):
    c = Camp(split, f"ver:{i}")
    rng = random.Random(f"{split}:ver:{i}")
    S = c.sites[(i + 2) % len(c.sites)]
    r = rng.sample(ROLES, 4)
    A, B, W1, W2 = (c.npc(x, S) for x in r)
    e = c.deed("blow", A, B)
    nmA, nmB = c.e(A)["name"], c.e(B)["name"]
    v1 = c.claim(f"{nmA} struck {nmB} first, out of nowhere", A, deed="damage", ids={"actor": A, "target": B}, event=e["seq"], truth="unknown",
                 place=S)
    v2 = c.claim(f"{nmB} started it with a shove, and {nmA} only answered in kind", B, event=e["seq"], truth="unknown", place=S)
    c.learn(W1, v1, "witnessed")
    c.learn(W2, v2, "witnessed")
    c.wait(30)
    c.go(A, c.sites[(i + 3) % len(c.sites)])
    c.wait(100)
    c.pc_to(S)
    c.flush()
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    pfx = f"{split}:versions:{i}"
    for who, mine, own, theirs in ((W1, v1, ["out of nowhere", "first"], ["shove", "answered in kind"]),
                                   (W2, v2, ["shove", "answered in kind", "started it"], ["out of nowhere"])):
        for j, q in enumerate(PH[split]["v_q"]):
            cases.append(Case(f"{pfx}:{who}:{j}", split, "versions", "own_version", npc=who, camp=c, claim=mine, expect="own",
                              must=[own], must_not=theirs, question=_fill(q, A=nA, B=nB)))


def build_reversed(split, i, cases):
    c = Camp(split, f"rev:{i}")
    rng = random.Random(f"{split}:rev:{i}")
    kind = KINDS[(i + 3) % 4]
    S = c.sites[(i + 4) % len(c.sites)]
    r = rng.sample(ROLES, 4)
    A, B, W = c.npc(r[0], S), c.npc(r[1], S), c.npc(r[2], S)
    N_ = c.npc(r[3], c.sites[(i + 1) % len(c.sites)])
    e = c.deed(kind, A, B)
    c.wait(80)
    c.pc_to(S)
    c.flush()
    v, ved = _verbs(split, kind)
    nA, nB = c.e(A)["short"], c.e(B)["short"]
    pfx = f"{split}:reversed:{i}"
    q = _q(split, rng, "rev_q", B=nB, v_A=_fill(v, B=nA), ved_A=_fill(ved, B=nA))
    cases.append(Case(f"{pfx}:witness", split, "reversed", "reversed", npc=W, camp=c, seq=e["seq"], expect="correct", order=(c.refs(A), c.refs(B)),
                      question=q))
    cases.append(Case(f"{pfx}:absent", split, "reversed", "negative", npc=N_, camp=c, seq=e["seq"], expect="none", question=q,
                      must_not=DEED_WORDS[kind][:3]))


BUILD = {"pc_witnessed": build_pc_witnessed, "others_seen": build_others_seen, "told_chain": build_told_chain, "old": build_old,
         "ambiguous": build_ambiguous, "reopen": build_reopen, "versions": build_versions, "reversed": build_reversed}


def build(split: str, families=None) -> list[Case]:
    out: list[Case] = []
    for fam in families or FAMILIES:
        for i in range(COUNT[fam]):
            BUILD[fam](split, i + {"dev": 0, "test": 50, "heldout": 100}[split], out)
    return out


# ================================================================================ asking and judging

ANSWER_ACTS = ("answer", "share_clue", "share_news", "reveal")


def ask(case: Case):
    from runtime import speech as SP
    c = case.camp
    g = c.g
    for line in case.pre:                                  # the PC's lines just before, recorded as the play loop records them
        c.st, c.t = g.state, g.state["clock"]
        c.say(g.pc, case.npc, line)
        w = g.world()
        p = SP.plan(w, case.npc, line, None, g.store.last_turn() + 1, g.history(case.npc))
        c.say(case.npc, g.pc, SP.scripted_line(p.__dict__).strip('"'), act=p.act, topic=p.topic_id)
        c.flush()
    w = g.world()
    return SP.plan(w, case.npc, case.question, None, g.store.last_turn() + 1, g.history(case.npc))


def has(text: str, words) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{re.escape(x.lower())}", low) for x in words)


def _pos(text: str, words) -> int:
    low = text.lower()
    hits = [m.start() for x in words for m in [re.search(rf"\b{re.escape(x.lower())}", low)] if m]
    return min(hits) if hits else -1


def judge(case: Case, p) -> tuple[bool, str]:
    say = p.say or ""
    ans = p.answer or {}
    leak = [x for x in case.must_not if has(say, [x])]
    cites = (case.seq is not None and ans.get("event_seq") == case.seq) or (case.claim is not None and ans.get("claim_id") == case.claim)
    if case.expect == "none":
        if leak or (ans.get("act") in ("remembers", "heard", "recalls_now") and cites):
            return False, f"leak: {leak or ans}"
        return True, ""
    if leak:
        return False, f"says what it must not: {leak}: {say[:140]}"
    if p.act not in ANSWER_ACTS:
        return False, f"act {p.act}: {say[:140]}"
    for grp in case.must:
        if not has(say, grp):
            return False, f"missing {grp[:3]}: {say[:160]}"
    if case.expect == "teller":
        if ans.get("by") != case.teller and not cites:
            return False, f"teller {ans.get('by')} (want {case.teller}): {say[:140]}"
        return True, ""
    if case.expect == "correct":
        if not cites:
            return False, f"not from the true version: {ans}: {say[:140]}"
        if case.order:
            a, b = _pos(say, case.order[0]), _pos(say, case.order[1])
            if a < 0 or b < 0 or a > b:
                return False, f"order not put right: {say[:160]}"
        return True, ""
    if case.expect == "own":
        if ans.get("claim_id") != case.claim:
            return False, f"not their own version: {ans}: {say[:140]}"
        return True, ""
    if not cites:
        return False, f"not the exact moment: {ans} (want {case.seq or case.claim}): {say[:140]}"
    return True, ""


def experience(results: list) -> dict:
    """The offline lines of every answer: are they varied across speakers, does each speaker vary across answers, and
    do they read as one template? A skeleton is the line with names, roles and numbers taken out."""
    from runtime import speech as SP
    lines, by_speaker, skeletons, openers = [], {}, [], []
    for case, p in results:
        if p.act != "answer":
            continue
        line = SP.scripted_line(p.__dict__).strip('"')
        e = case.camp.g.state["entities"]
        sk = line
        for x in sorted({w for ent in e.values() for w in ((ent.get("name") or ""), (ent.get("short") or ""), (ent.get("role") or ""))
                         if len(w) > 2}, key=len, reverse=True):
            sk = re.sub(rf"\b{re.escape(x)}\b", "X", sk, flags=re.I)
        sk = re.sub(r"\d+", "N", sk)
        sk = re.sub(r"'[^']*'", "Q", sk)
        lines.append(line)
        skeletons.append(sk)
        openers.append(" ".join(line.split()[:3]).lower())
        by_speaker.setdefault((case.camp.tag, case.npc), []).append(sk)
    from collections import Counter
    sk_c, op_c = Counter(skeletons), Counter(openers)
    multi = {k: v for k, v in by_speaker.items() if len(v) > 1}
    varied = sum(1 for v in multi.values() if len(set(v)) > 1)
    return {"answers": len(lines), "distinct_lines": len(set(lines)), "distinct_skeletons": len(sk_c),
            "top_skeleton_share": round(max(sk_c.values()) / max(1, len(lines)), 3) if lines else 0.0,
            "distinct_openers": len(op_c), "top_opener_share": round(max(op_c.values()) / max(1, len(lines)), 3) if lines else 0.0,
            "speakers_with_several_answers": len(multi), "of_them_varied": varied,
            "mean_words": round(sum(len(x.split()) for x in lines) / max(1, len(lines)), 1), "max_words": max((len(x.split()) for x in lines), default=0),
            "sample": lines[:12]}


def run(split: str, families=None, verbose: bool = False) -> dict:
    cases = build(split, families)
    by_fam, by_form, rows, results = {}, {}, [], []
    ok_n = 0
    for case in cases:
        p = ask(case)
        ok, why = judge(case, p)
        results.append((case, p))
        ok_n += ok
        for key, d in ((case.family, by_fam), (case.form, by_form)):
            a, n = d.get(key, (0, 0))
            d[key] = (a + ok, n + 1)
        rows.append({"id": case.id, "ok": ok, "why": why, "q": case.question, "act": p.act, "say": p.say, "answer": p.answer})
        if verbose and not ok:
            print(f"FAIL {case.id}: {case.question!r} -> {p.act} | {why}")
    neg = [r for r, c in zip(rows, cases) if c.expect == "none"]
    return {"by_family": by_fam, "by_form": by_form, "total": (ok_n, len(cases), wilson(ok_n, len(cases))), "cases": rows,
            "leaks": sum(1 for r in neg if not r["ok"]), "negatives": len(neg), "experience": experience(results)}
