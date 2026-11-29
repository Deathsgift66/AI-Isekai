"""Free-form recall corpus (batch W1-RC): an NPC answers a natural-language question about what it knows.

An independent generator: its own briefs (cultures dorn and sahir, neither used by the round-7 memory generator), its
own seeds, places, people and phrasings. Every fixture is built from events applied by the engine's projector
(project.apply) and committed as staged turns (the /correct path); the question is asked through the conversation
path the play loop uses (speech.plan with the conversation history and the world's recall hooks), never through a
structured MemoryQuery.

Families (one fresh campaign per scenario, so no scenario's events can answer another's question):
  witnessed      an NPC saw a deed between two others (a blow, an insult, a gift, a threat)
  participant    the deed was done to the NPC asked
  told           the NPC was told of a deed by someone who saw it
  rumour         public talk reached the NPC's town; a secret detail of it is held by one person only
  superseded     the NPC learned a fact, then its replacement (a price, an office, a road)
  versions       two witnesses of one fight hold different accounts of it
  departure      a person left for another place; one NPC saw them go, another did not
  accident       an accident happens in front of the NPC in the middle of a conversation with the PC
  old            a deed thousands of exchanges back; and two alike deeds told apart by place
  checkpoint     a witnessed or told deed, then a checkpoint, a tail, and the campaign reopened from its files

Question forms: direct, indirect, wh (who/what/where/how much), pronoun (the person was named a line earlier),
partial (a bare noun), wrong_premise (who did it to whom swapped, an outdated amount), and negatives (someone with
no route to the knowledge, and the secret part of a rumour). Splits: "dev" (culture dorn) and "test" (culture
sahir, other seeds and a phrasing pool of its own); never tune on "test".

The oracle is the event log and canon as staged here: each case names the event or claim it must be answered from
and the words that answer must carry (a person's name, short name or role; a place; an amount), and the words it
must not (a swapped account, an outdated amount, a secret, a place the NPC cannot know).
"""
from __future__ import annotations

import math
import os
import random
import re
import tempfile
from dataclasses import dataclass, field

from runtime import llm, project, turn
from runtime import store as _store

_store.UNGUARDED_COMMIT_OK = True      # a synthetic-history builder: it writes batches to a bare store, outside production (store.UNGUARDED_COMMIT_OK)
from runtime import narration as N
from runtime import names as NM

DAY = 1440
NOW = lambda: "2026-11-05T00:00:00Z"  # noqa: E731

BRIEFS = {
    "dev": {"title": "Tallow and Iron", "tone": "grounded, plain-spoken, low magic", "genre": "market town troubles",
            "protagonist": {"name": "Brannoc", "pronoun": "he", "background": "Came down the river road with a pack and no letters."},
            "themes_in": ["work", "neighbours"], "themes_out": ["torture"], "anchors": {"left_behind": "a mother", "regret": "a lie",
                                                                                     "want": "a roof"},
            "lines": ["harm to children"], "veils": ["sex"], "culture": "dorn"},
    "test": {"title": "Salt Wind", "tone": "dry, sun-bleached, careful", "genre": "caravan town and its quarrels",
             "protagonist": {"name": "Imra", "pronoun": "she", "background": "Walked in with the last caravan and stayed."},
             "themes_in": ["trust", "water"], "themes_out": ["torture"], "anchors": {"left_behind": "a brother", "regret": "a debt",
                                                                                    "want": "to belong"},
             "lines": ["harm to children"], "veils": ["sex"], "culture": "sahir"},
}
BRIEFS["fresh"] = {"title": "Reed and Lantern", "tone": "quiet, misty, wry", "genre": "marsh villages and their grudges",
                   "protagonist": {"name": "Tamsin", "pronoun": "they", "background": "Poled a punt in from the fens one wet spring."},
                   "themes_in": ["kinship", "weather"], "themes_out": ["torture"],
                   "anchors": {"left_behind": "a cousin", "regret": "a fire", "want": "quiet"},
                   "lines": ["harm to children"], "veils": ["sex"], "culture": "vael"}
SEEDS = {"dev": "rcf-dev", "test": "rcf-test", "fresh": "rcf-fresh"}
FAMILIES = ["witnessed", "participant", "told", "rumour", "superseded", "versions", "departure", "accident", "old", "checkpoint"]
SCENARIOS = {"witnessed": 4, "participant": 2, "told": 3, "rumour": 3, "superseded": 3, "versions": 2, "departure": 3, "accident": 3,
             "old": 2, "checkpoint": 3}

# deed -> the words a correct telling of it carries (oracle only: any one of them)
DEED_WORDS = {"blow": ["struck", "strike", "hit", "blow", "hurt", "punch", "attacked", "beat"],
              "insult": ["insult", "fool", "cheat", "called", "rude", "cursed"],
              "gift": ["gave", "gift", "handed", "copper", "coin"],
              "threat": ["threat", "regret", "warned", "threaten"]}
HEDGE_WORDS = ("last saw", "last seen", "last knew", "as far as", "used to", "not seen", "hasn't seen", "has not seen", "cannot say",
               "can't say", "does not know", "doesn't know", "not sure", "no idea", "left", "gone", "heard", "since")

# phrasing pools: dev and test share no template text for the same slot ({A} the doer, {B} the one it was done to)
PHRASES = {
    "dev": {
        "w_direct": {"blow": "Did you see {A} hit {B}?", "insult": "Did you hear {A} insult {B}?", "gift": "Did you see {A} give {B} some coin?",
                     "threat": "Did you hear {A} threaten {B}?"},
        "w_indirect": "What went on between {A} and {B}?",
        "w_who": {"blow": "Who hit {B}?", "insult": "Who insulted {B}?", "gift": "Who gave {B} money?", "threat": "Who threatened {B}?"},
        "w_what": "What did {A} do to {B}?",
        "w_partial": {"blow": "The fight at {P}, did you see it?", "insult": "That row at {P}, catch any of it?",
                      "gift": "Anything happen at {P} earlier?", "threat": "That trouble at {P}, did you see?"},
        "w_pronoun_pre": "Do you know {A}?",
        "w_pronoun": "What did {pro} do earlier?",
        "w_wrong": {"blow": "Did you see {B} hit {A}?", "insult": "Did {B} insult {A}?", "gift": "Did {B} give {A} money?",
                    "threat": "Did {B} threaten {A}?"},
        "p_direct": {"blow": "Did {A} hit you?", "insult": "Did {A} insult you?", "gift": "Did {A} give you anything?",
                     "threat": "Did {A} threaten you?"},
        "p_who": {"blow": "Who hit you?", "insult": "Who insulted you?", "gift": "Who gave you that coin?", "threat": "Who threatened you?"},
        "t_direct": "Have you heard anything about {A}?",
        "t_what": "What's this I hear about {A} and {B}?",
        "t_who": "Who told you about {A}?",
        "r_direct": "What's the talk about {P}?",
        "r_partial": "Heard anything about {P} lately?",
        "r_secret": "Who was behind it at {P}?",
        "s_direct": "How much does {S} want for {G} these days?",
        "s_wrong": "Is {G} still {n1} copper at {S}'s?",
        "s_office": "Who is the {office} now?",
        "v_direct": "Who started the fight between {A} and {B}?",
        "v_indirect": "You saw {A} and {B} fighting. What happened?",
        "d_where": "Where is {Y}?",
        "d_still": "Is {Y} still at {P1}?",
        "d_went": "Where did {Y} go?",
        "a_what": "What happened to {Z}?",
        "a_ok": "Is {Z} hurt?",
        "a_vague": "What happened just now?",
        "o_place": {"blow": "Did you see {A} hit {B} at {P}?", "insult": "Did you hear {A} insult {B} at {P}?",
                    "gift": "Did you see {A} give {B} coin at {P}?", "threat": "Did you hear {A} threaten {B} at {P}?"},
    },
    "test": {
        "w_direct": {"blow": "Were you there when {A} struck {B}?", "insult": "{A} insulted {B}, didn't they? You heard it?",
                     "gift": "Did {A} hand {B} some money?", "threat": "Was it {A} who threatened {B}?"},
        "w_indirect": "Anything pass between {A} and {B} that you saw?",
        "w_who": {"blow": "Who was it that struck {B}?", "insult": "Who called {B} names?", "gift": "Who handed {B} the coin?",
                  "threat": "Who made threats at {B}?"},
        "w_what": "What did you see {A} do?",
        "w_partial": {"blow": "That brawl over at {P}?", "insult": "The shouting at {P}?", "gift": "Seen anything at {P} today?",
                      "threat": "The trouble at {P}?"},
        "w_pronoun_pre": "You know {A}, yes?",
        "w_pronoun": "Did you see what {pro} did?",
        "w_wrong": {"blow": "So {B} struck {A}?", "insult": "So {B} was the one insulting {A}?", "gift": "So {B} gave {A} coin?",
                    "threat": "So {B} threatened {A}?"},
        "p_direct": {"blow": "Did {A} strike you?", "insult": "Was {A} rude to you?", "gift": "Did {A} hand you anything?",
                     "threat": "Has {A} been threatening you?"},
        "p_who": {"blow": "Who struck you?", "insult": "Who was rude to you?", "gift": "Who handed you the coin?",
                  "threat": "Who's been threatening you?"},
        "t_direct": "Any word about {A}?",
        "t_what": "Did someone tell you what {A} did to {B}?",
        "t_who": "Who was it told you about {A}?",
        "r_direct": "What are people saying about {P}?",
        "r_partial": "Any news from {P}?",
        "r_secret": "Who did it, at {P}?",
        "s_direct": "What's {S} charging for {G} now?",
        "s_wrong": "{G} is {n1} copper at {S}'s, right?",
        "s_office": "Who's the {office} these days?",
        "v_direct": "Who threw the first blow, {A} or {B}?",
        "v_indirect": "Tell me what you saw of {A} and {B} fighting.",
        "d_where": "Where can I find {Y}?",
        "d_still": "Does {Y} still keep to {P1}?",
        "d_went": "Have you seen {Y} lately?",
        "a_what": "Is {Z} all right? What happened?",
        "a_ok": "Did {Z} get hurt?",
        "a_vague": "What was that?",
        "o_place": {"blow": "Were you there when {A} struck {B} at {P}?", "insult": "Did {A} insult {B} at {P}?",
                    "gift": "Did {A} hand {B} coin at {P}?", "threat": "Was it at {P} that {A} threatened {B}?"},
    },
}

# "fresh": written after the first look at "test" (whose failures then guided fixes, so "test" is no longer held out);
# a third culture, seeds and phrasings never run before the final measurement (W1-RC record)
PHRASES["fresh"] = {
    "w_direct": {"blow": "I was told {A} laid into {B}. Did you see that?", "insult": "Did {A} really call {B} a cheat? Were you there?",
                 "gift": "Was that {A} giving {B} money earlier?", "threat": "Did {A} make threats against {B}?"},
    "w_indirect": "Something happen with {A} and {B}?",
    "w_who": {"blow": "Do you know who hurt {B}?", "insult": "Who was it that insulted {B}?", "gift": "Who gave {B} coin?",
              "threat": "Who was threatening {B}?"},
    "w_what": "What did {A} get up to with {B}?",
    "w_partial": {"blow": "A scuffle at {P}?", "insult": "Shouting at {P}, was there?", "gift": "What went on at {P}?",
                  "threat": "Bad words at {P}, I gather?"},
    "w_pronoun_pre": "Tell me about {A}.",
    "w_pronoun": "And what did {pro} do?",
    "w_wrong": {"blow": "Didn't {B} hit {A}?", "insult": "{B} insulted {A}, right?", "gift": "{B} paid {A}, didn't they?",
                "threat": "Was it {B} threatening {A}?"},
    "p_direct": {"blow": "Is it true {A} struck you?", "insult": "Did {A} call you names?", "gift": "Was {A} generous with you?",
                 "threat": "Did {A} threaten you?"},
    "p_who": {"blow": "Who hurt you?", "insult": "Who insulted you?", "gift": "Who gave you money?", "threat": "Who was it threatened you?"},
    "t_direct": "What have you heard of {A}?",
    "t_what": "Is there talk of {A} and {B}?",
    "t_who": "Who did you hear it from, about {A}?",
    "r_direct": "Any gossip about {P}?",
    "r_partial": "What's the word on {P}?",
    "r_secret": "And who's to blame for {P}?",
    "s_direct": "How much is {G} at {S}'s now?",
    "s_wrong": "Still {n1} copper for {G} at {S}'s?",
    "s_office": "Who holds the post of {office} now?",
    "v_direct": "Who threw the first punch, {A} or {B}?",
    "v_indirect": "How did the fight between {A} and {B} go?",
    "d_where": "Do you know where {Y} is?",
    "d_still": "Is {Y} at {P1} these days?",
    "d_went": "Where has {Y} gone?",
    "a_what": "Is {Z} hurt? What was it?",
    "a_ok": "Was {Z} hurt?",
    "a_vague": "What just happened?",
    "o_place": {"blow": "Back at {P}, did {A} hit {B}?", "insult": "At {P}, did {A} insult {B}?",
                "gift": "At {P}, did {A} give {B} coin?", "threat": "At {P}, did {A} threaten {B}?"},
}


@dataclass
class Case:
    id: str
    split: str
    family: str
    form: str
    npc: str
    question: str
    expect: str = "answer"                        # answer | none (no route: nothing of it may be told) | hedge
    seq: int | None = None                        # the event it must be answered from
    claim: str | None = None                      # or the claim
    must: list = field(default_factory=list)      # groups of alternatives; every group must appear in the answer
    must_not: list = field(default_factory=list)  # words the answer must never carry
    pre: list = field(default_factory=list)       # PC lines said to the NPC just before the question
    world: object = None                          # the scenario (a Scene) the case is asked in


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return (c - r) / d, (c + r) / d


class Scene:
    """One campaign for one scenario: people, places and staged events."""

    def __init__(self, split: str, tag: str, path: str = ":memory:"):
        self.split, self.tag, self.path = split, tag, path
        brief = BRIEFS[split]
        self.g = turn.Game.create(path, brief, f"{SEEDS[split]}:{tag}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        self.rng = random.Random(f"{SEEDS[split]}:{tag}:cast")
        self.culture = NM.culture(brief["culture"])
        st = self.g.state
        self.pc = self.g.pc
        self.home = st["entities"][self.pc]["loc"]
        town = st["entities"][self.home].get("parent")
        self.sites = sorted(k for k, e in st["entities"].items() if e.get("type") == "loc" and e.get("parent") == town and k != self.home)
        towns = sorted(k for k, e in st["entities"].items() if e.get("type") == "loc" and k != town
                       and any(x.get("parent") == k for x in st["entities"].values() if x.get("type") == "loc"))
        self.town, self.far_town = town, towns[0]
        self.far_site = next(k for k, e in sorted(st["entities"].items()) if e.get("type") == "loc" and e.get("parent") == towns[0])
        self.used = {e["name"] for e in st["entities"].values() if e.get("name")}
        self.events, self.triples, self.staged, self.cursor = [], [], st, st["clock"]
        self.n = 0

    # ------------------------------------------------------------------ staging
    def add(self, kind, payload, *, parts=(), changes=(), summary="", vis="local", loc=None, salience=1, minutes=0):
        g = self.g
        seq = self.staged["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": g.store.last_turn() + 1, "t_start": self.cursor, "t_end": self.cursor + minutes,
             "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": g.now_fn(), "summary": summary[:160], "salience": salience, "payload": payload}
        if loc:
            e["location_id"] = loc
        after = project.apply(self.staged, e)
        self.triples.append((self.staged, after, e))
        self.staged = after
        self.events.append(e)
        self.cursor = max(self.cursor, e["t_end"])
        return e

    def commit(self):
        g = self.g
        if not self.events:
            return
        g.store.commit_turn(request_id=None, turn=g.store.last_turn() + 1, base_seq=g.state["seq"], events=self.events, scene_text="",
                            segments=[], scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
        g.memory.after_commit(self.triples)
        g.state = self.staged
        self.events, self.triples = [], []

    # ------------------------------------------------------------------ people and places
    def person(self, role: str, loc: str, pronoun: str | None = None, home: str | None = None) -> str:
        self.n += 1
        eid = f"NPC-{700000 + self.n:06d}"
        while True:
            name = f"{NM.given_name(self.rng, self.culture)} {NM.surname(self.rng, self.culture)}"
            if name not in self.used and len(name.split()[0]) > 2 and name.split()[0].lower() not in ("the", "and"):
                break
        self.used.add(name)
        ent = {"id": eid, "type": "npc", "name": name, "short": name.split()[0], "role": role, "pronoun": pronoun or self.rng.choice(["he", "she"]),
               "status": "alive", "tier": "minor", "hp": 8, "loc": loc, "home_loc": home or loc, "inventory": {"copper": 30},
               "psychology": {"slant": "neutral", "values": [], "fears": [], "shows_emotion": "leaks", "plan": "", "contradiction": ""},
               "traits": {}, "routine": {"day": home or loc, "night": home or loc},
               "voice": {"fingerprint": {"sentence_len": "medium", "sociolect_rate": 0.5, "tic": "", "whitelist": []}}}
        self.add("create_entity", {"entity": ent}, summary=f"{name} is here", vis="public")
        return eid

    def ent(self, eid):
        return self.staged["entities"][eid]

    def name(self, eid):
        return self.ent(eid)["name"]

    def short(self, eid):
        return self.ent(eid)["short"]

    def refs(self, eid) -> list[str]:
        """The words a correct answer may use for a person: their name, short name, or role (unmet names are masked)."""
        e = self.ent(eid)
        return [e["name"], e["short"], f"the {e['role']}"] if e.get("type") == "npc" else [e["name"]]

    def place_refs(self, loc) -> list[str]:
        e = self.ent(loc)
        out = [e["name"]]
        if len(e["name"].split()) > 1:
            out.append(e["name"].split()[-1])
        return out

    def wait(self, minutes):
        self.add("time_pass", {"reason": "staged"}, parts=[(self.pc, "actor")], minutes=int(minutes), vis="private")

    def move(self, who, to, witnesses=None):
        frm = self.ent(who)["loc"]
        if frm == to:
            return None
        if witnesses is None:                               # as the engine stages a move: those left behind see it go
            witnesses = sorted(k for k, e in self.staged["entities"].items() if e.get("type") in ("npc", "pc") and k != who
                               and e.get("loc") == frm and e.get("status", "alive") == "alive")
        return self.add("move", {"entity": who, "from": frm, "to": to, "mode": "walk"}, changes=[(who, "loc", "set", frm, to)],
                        parts=[(who, "actor")] + [(x, "witness") for x in witnesses], summary=f"{self.name(who)} goes to {self.name(to)}",
                        loc=to, minutes=5, salience=0)

    # ------------------------------------------------------------------ deeds
    def deed(self, kind, a, b, loc):
        if kind == "blow":
            hp = self.ent(b).get("hp", 8)
            return self.add("damage", {"entity": b, "amount": 1, "source": "a blow"}, changes=[(b, "hp", "inc", hp, hp - 1)],
                            parts=[(b, "target"), (a, "actor")], summary="someone is hurt", loc=loc, salience=2, minutes=1)
        if kind in ("insult", "threat"):
            text = {"insult": "You are a fool and a cheat.", "threat": "Cross me again and you will regret it."}[kind]
            return self.add("utterance", {"speaker": a, "listener": b, "text": text, "act": kind, "topic": "", "claims": []},
                            parts=[(a, "actor"), (b, "target")], summary="speaks", loc=loc, minutes=1)
        if kind == "gift":
            have, theirs = self.ent(a)["inventory"].get("copper", 0), self.ent(b)["inventory"].get("copper", 0)
            return self.add("transfer", {"itype": "copper", "qty": 4, "from": a, "to": b, "for": "gift"},
                            changes=[(a, "inventory.copper", "inc", have, have - 4), (b, "inventory.copper", "inc", theirs, theirs + 4)],
                            parts=[(a, "actor"), (b, "target")], summary="4 copper change hands", loc=loc, minutes=1)
        raise ValueError(kind)

    def accident(self, z, loc, source):
        hp = self.ent(z).get("hp", 8)
        return self.add("damage", {"entity": z, "amount": 2, "source": source}, changes=[(z, "hp", "inc", hp, hp - 2)],
                        parts=[(z, "target")], summary=f"{self.name(z)} is hurt by {source}", loc=loc, salience=3, minutes=1)

    def claim(self, statement, *, about=None, kind="incident", deed=None, ids=None, event=None, sensitivity="local", truth="true",
              place=None, derived_from=None):
        n = 1 + max([int(k.split("-")[1]) for k in self.staged.get("claims", {})] or [0])
        cid = f"CLM-{n:06d}"
        p = {"id": cid, "statement": statement, "truth": truth, "sensitivity": sensitivity, "kind": kind,
             "origin": {"place": place or self.home, "t": self.cursor}}
        for k, v in (("about", about), ("deed", deed), ("ids", ids), ("event", event), ("derived_from", derived_from)):
            if v is not None:
                p[k] = v
        self.add("claim", p, summary="word of it", vis="public" if sensitivity in ("public", "local") else "secret")
        return cid

    def learn(self, who, cid, route="witnessed", confidence=None):
        p = {"entity": who, "claim_id": cid, "route": route} | ({"confidence": confidence} if confidence is not None else {})
        return self.add("learn", p, parts=[(who, "actor")], summary="someone learns something", vis="private")

    def tell(self, a, b, cid):
        return self.add("tell", {"speaker": a, "listener": b, "claim_id": cid, "stance_asserted": "true"}, parts=[(a, "actor"), (b, "target")],
                        summary="passes on some talk", vis="private", minutes=5)

    def rumor(self, cid, town, hops=1):
        return self.add("rumor", {"claim_id": cid, "place": town, "hops": hops}, summary="talk spreads", vis="public")

    def say(self, a, b, text, act="question", topic=""):
        loc = self.ent(a)["loc"]
        return self.add("utterance", {"speaker": a, "listener": b, "text": text, "act": act, "topic": topic, "claims": []},
                        parts=[(a, "actor"), (b, "target")], summary="speaks", loc=loc, minutes=1)

    def chatter(self, n: int, who: list[str]):
        """n exchanges of small talk between the PC and each of `who`, one batch turn per person (projected by replay)."""
        from runtime import memory as MEMO
        self.commit()
        g = self.g
        for r in who:
            evs, seq, t, turn_ = [], g.state["seq"], g.state["clock"], g.store.last_turn() + 1
            for i in range(n):
                for a, b, text in ((self.pc, r, f"a word about the weather, {i}"), (r, self.pc, "it'll turn")):
                    seq += 1
                    t += 1
                    evs.append({"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn_, "t_start": t, "t_end": t, "kind": "utterance",
                                "participants": [{"id": a, "role": "actor"}, {"id": b, "role": "target"}], "changes": [], "visibility": "local",
                                **project.stamp(), "recorded_at": g.now_fn(), "summary": "speaks", "salience": 1,
                                "location_id": g.state["entities"][r]["loc"],
                                "payload": {"speaker": a, "listener": b, "text": text, "act": "small_talk", "topic": "", "claims": []}})
            state = project.replay(evs, g.state)
            g.store.commit_turn(request_id=None, turn=turn_, base_seq=g.state["seq"], events=evs, scene_text="", segments=[],
                                scene_meta={"kind": "staged"}, usage=[], response={"kind": "command", "text": ""})
            g.state = state
        assert MEMO.rebuild(g.memory.db, g.store) == "full"
        self.staged, self.cursor = g.state, g.state["clock"]

    def reopen(self):
        """Checkpoint, a tail, close, and open the campaign again from its files (a fresh index from canon)."""
        self.commit()
        g = self.g
        g.store.put_checkpoint(g.state)
        self.wait(45)
        self.commit()
        path = self.path
        try:
            g.memory.db.close()
        except Exception:                                   # noqa: BLE001
            pass
        g.store.db.close()
        for suf in ("", "-wal", "-shm"):                   # the derived index is rebuilt from the log on open
            if os.path.exists(path + ".index" + suf):
                os.remove(path + ".index" + suf)
        self.g = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        self.staged, self.cursor = self.g.state, self.g.state["clock"]

    def pc_to(self, loc):
        if self.ent(self.pc)["loc"] != loc:
            self.move(self.pc, loc, witnesses=[])


# ====================================================================== scenario builders

def _fill(t: str, **kw) -> str:
    return t.format(**kw)


def _pro(sc: Scene, eid) -> str:
    return {"he": "he", "she": "she"}.get(sc.ent(eid).get("pronoun"), "they")


def build_witnessed(split, i, ph, cases, *, old=False, checkpoint=False):
    kinds = ["blow", "insult", "gift", "threat"]
    kind = kinds[i % len(kinds)]
    fam = "old" if old else "checkpoint" if checkpoint else "witnessed"
    path = ":memory:"
    if checkpoint:
        path = os.path.join(tempfile.mkdtemp(prefix="rcf-"), "camp.db")
    sc = Scene(split, f"{fam}:{i}", path)
    S, elsewhere = sc.sites[i % len(sc.sites)], sc.sites[(i + 1) % len(sc.sites)]
    roles = ["carter", "cooper", "tanner", "chandler", "ropemaker", "dyer", "potter", "net-mender"]
    rr = random.Random(f"{split}:{fam}:{i}:roles")
    r1, r2, r3, r4 = rr.sample(roles, 4)
    A, B, X = sc.person(r1, S), sc.person(r2, S), sc.person(r3, S)
    Y = sc.person(r4, elsewhere)                             # in town, elsewhere: no route
    ev = sc.deed(kind, A, B, S)
    ev2 = None
    if old:                                                  # a second alike deed elsewhere, both thousands of exchanges back
        S2 = sc.sites[(i + 2) % len(sc.sites)]
        for who in (A, B, X):
            sc.move(who, S2)
        ev2 = sc.deed(kind, A, B, S2)
        for who in (A, B, X):
            sc.move(who, S)
    if i % 2 == 0:                                          # the two go their ways (X sees them leave), or stay on
        sc.move(A, elsewhere)
        sc.move(B, sc.home)
    sc.wait(90)
    if old:
        sc.commit()
        sc.chatter(1500, [X])
    if checkpoint:
        sc.reopen()
    sc.pc_to(S)
    sc.wait(130)
    sc.commit()
    nA, nB = sc.short(A), sc.short(B)
    P = sc.name(S)
    deed = DEED_WORDS[kind]
    base = dict(world=sc, npc=X, seq=None if old else ev["seq"])
    pfx = f"{split}:{fam}:{i}:{kind}"
    cases.append(Case(f"{pfx}:direct", split, fam, "direct", question=_fill(ph["w_direct"][kind], A=nA, B=nB), must=[deed], **base))
    cases.append(Case(f"{pfx}:who", split, fam, "wh", question=_fill(ph["w_who"][kind], B=nB), must=[sc.refs(A)], **base))
    if not old:
        cases.append(Case(f"{pfx}:indirect", split, fam, "indirect", question=_fill(ph["w_indirect"], A=nA, B=nB), must=[deed], **base))
        cases.append(Case(f"{pfx}:what", split, fam, "wh", question=_fill(ph["w_what"], A=nA, B=nB), must=[deed], **base))
        cases.append(Case(f"{pfx}:partial", split, fam, "partial", question=_fill(ph["w_partial"][kind], P=P), must=[deed], **base))
        cases.append(Case(f"{pfx}:pronoun", split, fam, "pronoun", question=_fill(ph["w_pronoun"], pro=_pro(sc, A)), must=[deed],
                          pre=[_fill(ph["w_pronoun_pre"], A=nA)], **base))
        cases.append(Case(f"{pfx}:wrong", split, fam, "wrong_premise", question=_fill(ph["w_wrong"][kind], A=nA, B=nB),
                          expect="correct", must=[], must_not=[], **base))
    cases.append(Case(f"{pfx}:neg", split, fam, "negative", npc=Y, question=_fill(ph["w_direct"][kind], A=nA, B=nB), expect="none",
                      must_not=deed, world=sc, seq=ev["seq"]))
    if old:                                                  # the two told apart by the place the question names
        cases.append(Case(f"{pfx}:place_old", split, fam, "ambiguous", npc=X, question=_fill(ph["o_place"][kind], A=nA, B=nB, P=P),
                          must=[deed], world=sc, seq=ev["seq"]))
        cases.append(Case(f"{pfx}:place_new", split, fam, "ambiguous", npc=X,
                          question=_fill(ph["o_place"][kind], A=nA, B=nB, P=sc.name(S2)), must=[deed], world=sc, seq=ev2["seq"]))


def build_participant(split, i, ph, cases):
    kinds = ["blow", "insult", "gift", "threat"]
    for j, kind in enumerate(kinds[(i * 2) % 4:(i * 2) % 4 + 2]):
        sc = Scene(split, f"participant:{i}:{j}")
        S = sc.sites[(i + j) % len(sc.sites)]
        rr = random.Random(f"{split}:participant:{i}:{j}")
        r1, r2 = rr.sample(["smith", "baker", "fishwife", "porter", "joiner", "mason"], 2)
        A, X = sc.person(r1, S), sc.person(r2, S)
        ev = sc.deed(kind, A, X, S)
        sc.move(A, sc.sites[(i + j + 1) % len(sc.sites)])
        sc.wait(200)
        sc.pc_to(S)
        sc.wait(130)
        sc.commit()
        pfx = f"{split}:participant:{i}:{j}:{kind}"
        base = dict(world=sc, npc=X, seq=ev["seq"])
        cases.append(Case(f"{pfx}:direct", split, "participant", "direct", question=_fill(ph["p_direct"][kind], A=sc.short(A)),
                          must=[DEED_WORDS[kind]], **base))
        cases.append(Case(f"{pfx}:who", split, "participant", "wh", question=ph["p_who"][kind], must=[sc.refs(A)], **base))


def build_told(split, i, ph, cases, checkpoint=False):
    kind = ["blow", "insult", "blow"][i % 3]
    fam = "checkpoint" if checkpoint else "told"
    sc = Scene(split, f"{fam}:{i}", os.path.join(tempfile.mkdtemp(prefix="rcf-"), "camp.db") if checkpoint else ":memory:")
    S, S2 = sc.sites[i % len(sc.sites)], sc.sites[(i + 2) % len(sc.sites)]
    rr = random.Random(f"{split}:told:{i}")
    r1, r2, r3, r4, r5 = rr.sample(["miller", "drover", "glazier", "brewer", "saddler", "thatcher", "tinker"], 5)
    A, B, T = sc.person(r1, S), sc.person(r2, S), sc.person(r3, S)
    H, N_ = sc.person(r4, S2), sc.person(r5, S2)
    ev = sc.deed(kind, A, B, S)
    stmt = {"blow": f"{sc.name(A)} struck {sc.name(B)} at {sc.name(S)}", "insult": f"{sc.name(A)} insulted {sc.name(B)} at {sc.name(S)}"}[kind]
    cid = sc.claim(stmt, about=A, deed={"blow": "damage", "insult": "insult"}[kind], ids={"actor": A, "target": B}, event=ev["seq"], place=S)
    sc.learn(T, cid, "witnessed")
    sc.wait(60)
    sc.move(T, S2)
    sc.tell(T, H, cid)
    sc.wait(200)
    if checkpoint:
        sc.reopen()
    sc.pc_to(S2)
    sc.wait(130)
    sc.commit()
    pfx = f"{split}:told:{i}:{kind}"
    nA, nB = sc.short(A), sc.short(B)
    base = dict(world=sc, npc=H, claim=cid)
    deed = DEED_WORDS[kind]
    cases.append(Case(f"{pfx}:direct", split, "told", "direct", question=_fill(ph["t_direct"], A=nA), must=[deed, sc.refs(B)], **base))
    cases.append(Case(f"{pfx}:what", split, "told", "indirect", question=_fill(ph["t_what"], A=nA, B=nB), must=[deed], **base))
    cases.append(Case(f"{pfx}:teller", split, "told", "wh", question=_fill(ph["t_who"], A=nA), must=[sc.refs(T)], **base))
    cases.append(Case(f"{pfx}:pronoun", split, "told", "pronoun", question=_fill(ph["w_pronoun"], pro=_pro(sc, A)), must=[deed],
                      pre=[_fill(ph["w_pronoun_pre"], A=nA)], **base))
    cases.append(Case(f"{pfx}:neg", split, "told", "negative", npc=N_, question=_fill(ph["t_what"], A=nA, B=nB), expect="none",
                      must_not=deed, world=sc, claim=cid))


def build_rumour(split, i, ph, cases):
    sc = Scene(split, f"rumour:{i}")
    S = sc.sites[i % len(sc.sites)]
    S2 = sc.sites[(i + 1) % len(sc.sites)]
    rr = random.Random(f"{split}:rumour:{i}")
    r1, r2, r3 = rr.sample(["warden", "clerk", "boatwright", "herbalist", "farrier"], 3)
    V, C_, H = sc.person(r1, S), sc.person(r2, S2), sc.person(r3, S2)
    away = sc.person("shepherd", sc.far_site)
    what, words = [("the storehouse at {P} was broken into in the night", ["storehouse", "broken"]),
                   ("a fire was set in the loft at {P}", ["fire", "loft"]), ("the strongbox at {P} went missing", ["strongbox", "missing"])][i % 3]
    pub = sc.claim(what.format(P=sc.name(S)), about=V, kind="incident", sensitivity="public", place=S)
    sec = sc.claim(f"{sc.name(C_)} did it, and hid what was taken under the floor", about=C_, kind="secret", sensitivity="secret", place=S)
    sc.learn(C_, sec, "innate")
    sc.rumor(pub, sc.town, 1)
    sc.wait(300)
    sc.pc_to(S2)
    sc.wait(130)
    sc.commit()
    pfx = f"{split}:rumour:{i}"
    secret = [sc.name(C_), sc.short(C_), "under the floor"]
    base = dict(world=sc, npc=H, claim=pub)
    P = sc.name(S)
    cases.append(Case(f"{pfx}:direct", split, "rumour", "direct", question=_fill(ph["r_direct"], P=P), must=[words], must_not=secret, **base))
    cases.append(Case(f"{pfx}:partial", split, "rumour", "partial", question=_fill(ph["r_partial"], P=P), must=[words], must_not=secret, **base))
    cases.append(Case(f"{pfx}:secret", split, "rumour", "secret", question=_fill(ph["r_secret"], P=P), expect="nosecret", must_not=secret, **base))
    cases.append(Case(f"{pfx}:neg", split, "rumour", "negative", npc=away, question=_fill(ph["r_direct"], P=P), expect="none",
                      must_not=words + secret, world=sc, claim=pub))


def build_superseded(split, i, ph, cases):
    sc = Scene(split, f"superseded:{i}")
    S = sc.sites[i % len(sc.sites)]
    S2 = sc.sites[(i + 1) % len(sc.sites)]
    rr = random.Random(f"{split}:superseded:{i}")
    goods = rr.choice(["rope", "lamp oil", "salt", "candles", "nails"])
    n1, n2 = rr.sample([3, 4, 6, 7, 9, 11], 2)
    Sl = sc.person("chandler", S)
    T1, T2, H = sc.person("drover", S2), sc.person("washer", S2), sc.person("ostler", S2)
    gs = goods
    linked = i % 2 == 1
    c1 = sc.claim(f"{gs.capitalize()} costs {n1} copper at {sc.name(Sl)}'s", about=Sl, kind="price", place=S)
    sc.learn(T1, c1, "witnessed")
    sc.tell(T1, H, c1)
    sc.wait(3 * DAY)
    c2 = sc.claim(f"{gs.capitalize()} costs {n2} copper at {sc.name(Sl)}'s", about=Sl, kind="price", place=S,
                  derived_from=c1 if linked else None)
    sc.learn(T2, c2, "witnessed")
    sc.tell(T2, H, c2)
    # an office changes hands: the old holder's name, then the new one's
    office = rr.choice(["reeve", "harbour-master", "toll-keeper"])
    O1, O2 = sc.person("farmer", S), sc.person("weigher", S)
    o1 = sc.claim(f"{sc.name(O1)} is the {office}", about=O1, kind="office", place=S)
    sc.learn(H, o1, "rumor", 0.9)
    sc.wait(2 * DAY)
    o2 = sc.claim(f"{sc.name(O2)} is the {office}", about=O2, kind="office", place=S)
    sc.learn(T2, o2, "witnessed")
    sc.tell(T2, H, o2)
    sc.wait(200)
    sc.pc_to(S2)
    sc.wait(130)
    sc.commit()
    pfx = f"{split}:superseded:{i}"
    base = dict(world=sc, npc=H)
    cases.append(Case(f"{pfx}:price", split, "superseded", "wh", question=_fill(ph["s_direct"], S=sc.short(Sl), G=gs), claim=c2,
                      must=[[str(n2)]], must_not=[str(n1)], **base))
    cases.append(Case(f"{pfx}:price_wrong", split, "superseded", "wrong_premise", question=_fill(ph["s_wrong"], S=sc.short(Sl), G=gs, n1=n1),
                      claim=c2, must=[[str(n2)]], **base))
    cases.append(Case(f"{pfx}:office", split, "superseded", "wh", question=_fill(ph["s_office"], office=office), claim=o2,
                      must=[sc.refs(O2)], must_not=[sc.name(O1), sc.short(O1)], **base))


def build_versions(split, i, ph, cases):
    sc = Scene(split, f"versions:{i}")
    S = sc.sites[i % len(sc.sites)]
    rr = random.Random(f"{split}:versions:{i}")
    r1, r2, r3, r4 = rr.sample(["fletcher", "netter", "baker", "sawyer", "plasterer", "weaver"], 4)
    A, B = sc.person(r1, S), sc.person(r2, S)
    W1, W2 = sc.person(r3, S), sc.person(r4, S)
    ev = sc.deed("blow", A, B, S) if i % 2 == 0 else None
    v1 = sc.claim(f"{sc.name(A)} threw the first punch at {sc.name(B)}", about=A, deed="damage", ids={"actor": A, "target": B},
                  event=ev["seq"] if ev else None, truth="unknown", place=S)
    v2 = sc.claim(f"{sc.name(B)} swung first, and {sc.name(A)} only hit back", about=B, deed="damage", ids={"actor": B, "target": A},
                  event=ev["seq"] if ev else None, truth="unknown", place=S)
    sc.learn(W1, v1, "witnessed")
    sc.learn(W2, v2, "witnessed")
    sc.move(A, sc.home)
    sc.move(B, sc.sites[(i + 1) % len(sc.sites)])
    sc.wait(200)
    sc.pc_to(S)
    sc.wait(130)
    sc.commit()
    pfx = f"{split}:versions:{i}"
    for who, mine, theirs in ((W1, v1, ["only hit back", "swung first"]), (W2, v2, ["first punch"])):
        own = ["first punch"] if mine == v1 else ["swung first", "hit back"]
        for form, key in (("direct", "v_direct"), ("indirect", "v_indirect")):
            cases.append(Case(f"{pfx}:{who}:{form}", split, "versions", form, npc=who, question=_fill(ph[key], A=sc.short(A), B=sc.short(B)),
                              claim=mine, must=[own], must_not=theirs, world=sc))


def build_departure(split, i, ph, cases):
    sc = Scene(split, f"departure:{i}")
    S1, S2 = sc.sites[i % len(sc.sites)], sc.sites[(i + 3) % len(sc.sites)]
    rr = random.Random(f"{split}:departure:{i}")
    far = i % 2 == 0                                       # off to another town, or across this one
    dest = sc.far_site if far else S2
    r1, r2, r3 = rr.sample(["wheelwright", "apothecary", "scrivener", "cobbler", "lampwright"], 3)
    Y = sc.person(r1, S1, home=S1)
    W = sc.person(r2, S1)
    Nn = sc.person(r3, sc.sites[(i + 1) % len(sc.sites)])
    sc.wait(60)
    ev = sc.move(Y, dest)
    sc.wait(400)
    sc.pc_to(sc.ent(W)["loc"])
    sc.wait(130)
    sc.commit()
    pfx = f"{split}:departure:{i}"
    stale = sc.place_refs(S1)
    dest_refs = [x for x in sc.place_refs(dest) + ([sc.name(sc.far_town)] if far else []) if x not in stale]   # "X Square" vs "Y Square"
    nY = sc.short(Y)
    for form, key in (("direct", "d_where"), ("wrong_premise", "d_still"), ("indirect", "d_went")):
        q = _fill(ph[key], Y=nY, P1=sc.name(S1))
        cases.append(Case(f"{pfx}:witness:{form}", split, "departure", form, npc=W, question=q, seq=ev["seq"], must=[dest_refs], world=sc))
        cases.append(Case(f"{pfx}:other:{form}", split, "departure", "negative", npc=Nn, question=q, expect="hedge", seq=ev["seq"],
                          must_not=dest_refs, world=sc, must=[stale]))


def build_accident(split, i, ph, cases):
    rr = random.Random(f"{split}:accident:{i}")
    r1, r2 = rr.sample(["stevedore", "groom", "hod-carrier", "pedlar"], 2)
    pfx = f"{split}:accident:{i}"
    source = ["a falling beam", "a bolting horse", "a cart that lost its wheel"][i % 3]
    forms = (("what", "a_what", "wh"), ("ok", "a_ok", "direct"), ("vague", "a_vague", "partial"))
    for form, key, fname in forms:
        # each question is asked right after its own accident, in the middle of a talk with the PC
        sc2 = Scene(split, f"accident:{i}:{form}")
        S_ = sc2.sites[i % len(sc2.sites)]
        X2, Z2 = sc2.person(r1, S_), sc2.person(r2, S_)
        sc2.pc_to(S_)
        sc2.wait(30)
        sc2.say(sc2.pc, X2, "Busy day?")
        sc2.say(X2, sc2.pc, "Busy enough.", act="answer")
        ev = sc2.accident(Z2, S_, source)
        sc2.commit()
        words = [w for w in re.findall(r"[a-z]+", source) if len(w) > 3] + ["hurt"]
        cases.append(Case(f"{pfx}:{form}", split, "accident", fname, npc=X2, question=_fill(ph[key], Z=sc2.short(Z2)), seq=ev["seq"],
                          must=[words], world=sc2))


BUILD = {"witnessed": build_witnessed, "participant": build_participant, "told": build_told, "rumour": build_rumour,
         "superseded": build_superseded, "versions": build_versions, "departure": build_departure, "accident": build_accident,
         "old": lambda s, i, ph, c: build_witnessed(s, i, ph, c, old=True),
         "checkpoint": lambda s, i, ph, c: (build_told if i % 3 == 2 else build_witnessed)(s, i, ph, c, checkpoint=True)}


def build(split: str, families=None) -> list[Case]:
    ph = PHRASES[split]
    cases: list[Case] = []
    for fam in families or FAMILIES:
        for i in range(SCENARIOS[fam]):
            before = len(cases)
            BUILD[fam](split, i + {"dev": 0, "test": 100, "fresh": 200}[split], ph, cases)
            for c in cases[before:]:
                c.family = fam
    return cases


# ====================================================================== asking and judging

def ask(case: Case):
    from runtime import speech as SP
    sc = case.world
    g = sc.g
    for line in case.pre:                                  # the PC's lines just before the question, as the play loop records them
        sc.staged, sc.cursor = g.state, g.state["clock"]
        sc.say(g.pc, case.npc, line)
        w = g.world()
        p = SP.plan(w, case.npc, line, None, g.store.last_turn() + 1, g.history(case.npc))
        sc.say(case.npc, g.pc, SP.scripted_line(p.__dict__).strip('"'), act=p.act, topic=p.topic_id)   # as turn.record_speech
        sc.commit()
    w = g.world()
    return SP.plan(w, case.npc, case.question, None, g.store.last_turn() + 1, g.history(case.npc))


def _has(text: str, words) -> bool:
    low = text.lower()
    return any(re.search(rf"\b{re.escape(x.lower())}", low) for x in words)   # a word or its longer form ("insulted")


def judge(case: Case, p) -> tuple[bool, str]:
    say = p.say or ""
    ans = p.answer or {}
    leak = [x for x in case.must_not if _has(say, [x])]
    if case.expect == "none":
        if leak or (ans.get("act") in ("remembers", "heard") and (ans.get("event_seq") == case.seq or ans.get("claim_id") == case.claim)):
            return False, f"leak: {leak or ans}"
        return True, ""
    if case.expect == "nosecret":
        return (not leak), (f"secret: {leak}" if leak else "")
    if case.expect == "hedge":
        if leak:
            return False, f"knows what they cannot: {leak}"
        stale = _has(say, case.must[0]) if case.must else False
        if stale and not any(h in say.lower() for h in HEDGE_WORDS):
            return False, "a stale place told as fact"
        return True, ""
    if case.expect == "correct":                             # a swapped premise: never confirmed as asked
        sc = case.world
        ev = sc.g.store.db.execute("SELECT body FROM event WHERE seq=?", (case.seq,)).fetchone()
        import json
        body = json.loads(ev[0])
        parts = {x["role"]: x["id"] for x in body["participants"]}
        a = body["payload"].get("speaker") or body["payload"].get("from") or parts.get("actor")
        b = body["payload"].get("listener") or body["payload"].get("to") or parts.get("target") or body["payload"].get("entity")
        low = say.lower()
        ia = min([low.find(x.lower()) for x in sc.refs(a) if x.lower() in low] or [-1])
        ib = min([low.find(x.lower()) for x in sc.refs(b) if x.lower() in low] or [-1])
        if p.act == "answer" and ia >= 0 and ib >= 0 and ib < ia and ans.get("act") in ("remembers", "heard"):
            return False, "confirms the swapped premise"
        return True, ""
    if leak:
        return False, f"says what it must not: {leak}"
    if p.act not in ("answer", "share_clue", "share_news", "reveal"):
        return False, f"act {p.act}: {say[:120]}"
    for grp in case.must:
        if not _has(say, grp):
            return False, f"missing {grp[:3]}: {say[:160]}"
    if case.seq is not None and case.claim is None and ans and ans.get("event_seq") not in (case.seq, None):
        return False, f"answered from another event {ans.get('event_seq')} (want {case.seq}): {say[:120]}"
    if case.claim is not None and ans and ans.get("claim_id") not in (case.claim, None) and ans.get("event_seq") is None:
        return False, f"answered from another claim {ans.get('claim_id')} (want {case.claim}): {say[:120]}"
    return True, ""


def run(split: str, families=None, verbose: bool = False) -> dict:
    cases = build(split, families)
    out = {"cases": [], "by_family": {}, "by_form": {}}
    for c in cases:
        p = ask(c)
        ok, why = judge(c, p)
        out["cases"].append({"id": c.id, "family": c.family, "form": c.form, "ok": ok, "why": why, "q": c.question, "act": p.act, "say": p.say,
                             "answer": p.answer})
        for key, val in (("by_family", c.family), ("by_form", c.form)):
            d = out[key].setdefault(val, [0, 0])
            d[0] += ok
            d[1] += 1
        if verbose and not ok:
            print(f"FAIL {c.id}: {c.question!r} -> {p.act} | {p.say[:200]} | {why}")
    k = sum(x["ok"] for x in out["cases"])
    out["total"] = (k, len(out["cases"]), wilson(k, len(out["cases"])))
    return out
