"""The turn engine (00_architecture.md section 3).

`Game.play(text, request_id)` runs one turn as a transaction: intake and idempotency, commands, intent,
resolution, staging through the projector, perception, narration with validation and repair, and an atomic
commit of events, scene, chain row and usage. Nothing is shown as final unless it committed; a retried
request id returns the stored result without new model calls or charges.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
import time
import uuid
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from . import calendar as cal
from . import supersede as SUP
from . import agency as AGN
from . import codex as CDX
from . import conditions as CDN
from . import consequence as CQ
from . import mystery as MYS
from . import watch as WATCH
from . import offscreen as OFF
from . import texture as TEX
from . import claims as CL
from . import integrity as INTEG
from . import place as PL
from . import scenecraft as SC
from . import lifecourse as LIFE
from . import language as LANG
from . import cost as COST
from . import progression as PROG
from . import consistency as CON
from . import world as WORLD
from . import adaptation as ADA, affect as AFF, autonomy as AUT, causality as CAU, relationships as REL, chain, knowledge as KN, context as CTX, continuity as CT, intent as I, memory as MEM, recall as RCL, portrait as POR, llm, mechanics as M, narration as N, opportunity as OPP, pacing as PACE, project, prose as P, speech as SP, variety as V
from . import interpret as IP
from . import assertion as AS
from . import provenance as PV
from . import ledger as LED
from . import outcome as OUT
from . import review as RV
from . import difficulty as DIFF
from . import peoples as PEOP
from . import provision as PROV
from . import discretion as DISC
from . import presentation as PRES
from . import region as R
from . import scale as SCALE
from . import safety as SAFE
from . import delivery as DLV
from . import tone as TONE
from . import security as SEC
from . import survival as SURV
from . import timeline as TL
from . import willing as WILL

REL_RULES = json.loads((Path(__file__).resolve().parents[1] / "rules" / "reliability.json").read_text())
from . import seed as S
from .store import CompatibilityError, Conflict, DuplicateRequest, IncompleteCampaign, Store

TURN_NOTICE_AT = 110_000
TURN_NOTICE = ("This story has reached 110,000 turns. Play continues past 120,000 turns; you can export your story "
               "(export is coming soon).")

LANE_MODEL = N.NR["models"]
CONFIRM_RISKY_DEFAULT = False                         # per campaign: /confirm on asks; owner direction 2026-12-01: never second-guess a deed
_TALK_OF_RE = re.compile(r"(?i)\s*(?:i\s+)?(?:ask|tell|say|talk|speak|chat|inquire|enquire|mention|explain|describe|discuss|"
                         r"whisper|shout|question|read|learn|wonder|think|dream|joke|boast|brag|lie|gossip|argue|complain)s?\b")
_POWER_RE = re.compile(r"(?i)\b(?:cast(?:s|ing)?\s+(?:a\s+|an\s+|the\s+|my\s+)?(?:\w+\s+)?(?:spell|magic|fireball|\w*bolt|curse|hex|charm|"
                       r"enchantment|ward|heal\w*|incantation)|fireball|lightning\s+bolt|teleport\w*|levitat\w*|"
                       r"become\s+invisible|turn\s+invisible|go\s+invisible|summon\w*|conjur\w*|telekines\w*|shape-?shift\w*|"
                       r"read\s+(?:their|his|her|its|the\s+\w+'s)\s+mind|time\s+travel|stop\s+time|resurrect\w*|fly\s+(?:up|away|over|into|to|across)|"
                       r"i\s+fly\b|open\s+(?:my\s+)?(?:status|stat)\s+(?:screen|window)|status\s+(?:screen|window))\b")
_INTIMATE_RE = re.compile(r"(?i)\b(?:touch\w*|caress\w*|fondl\w*|strok\w*|cuddl\w*|snuggl\w*|nuzzl\w*|grop\w*|undress\w*|"
                          r"strip\w*|lean(?:s|ing)?\s+in|wink\w*|embrac\w*|hold(?:s|ing)?\s+close|lap|bed)\b")
CONFIRM_TEXT = "You will attempt: {text}. Send yes to go ahead, or anything else to do something different."
CONFIRM_RISK_TEXT = "You will attempt: {text}. {risk} Send yes to go ahead, or anything else to do something different."
UNGROUNDED_TEXT = ("Things have changed since you began that, so it is no longer what you meant: nothing happened. "
                   "Say what you do now.")
READ_ONLY_TEXT = "This campaign was last saved by a newer version of the game; it is open read-only here."
AI_REQUIRED_TEXT = "That needs the AI narrator, and this month's AI allowance is used up; it can wait for renewal. Local actions still work."
# W1-NA: a turn that needed the narrator and did not get a scene commits nothing (account ledger v1.2: model error = failed,
# 0 turns, 0 billable). The player is told so plainly, with no internals, and that the same words can simply be sent again.
NARRATOR_DOWN_TEXT = ("The narrator could not be reached, so nothing happened: your action was not taken, no time passed and "
                      "nothing was used from your allowance. Send it again to retry; looking around, waiting and checking "
                      "your things work without the narrator.")
NARRATION_FAILED_TEXT = ("The narrator could not write that scene, so nothing happened: your action was not taken, no time "
                         "passed and nothing was used from your allowance. Send it again to retry.")
RENARRATE_FAILED_TEXT = ("The narrator could not tell that scene again, so it stands as it was; nothing was used from your "
                         "allowance or from today's re-narrations. Send it again to retry.")
WRITE_COMMANDS = frozenset({"pace", "voice", "mortality", "rest", "confirm", "flag", "renarrate", "correct", "review", "reinterpret",
                            "style", "character", "pronouns", "appearance", "gift", "feed", "restrain", "difficulty"})


_FAULT = None            # test hook (fault injection): called (stage, game) at the nine turn boundaries of the request ledger


def _fault(stage: str, game) -> None:
    if _FAULT is not None:
        _FAULT(stage, game)


def iso_now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


HELP_TEXT = """How to play: type what your character does or says, in your own words. Anything goes; the world decides how it turns out.

Try, for example:
  look around                      ask the innkeeper about work
  "Good morning," I say            walk to the market
  buy bread                        search the room
  give the beggar a copper         wait until evening
  sleep                            follow the stranger quietly

Risky deeds (a fight, a theft) are described first and wait for your yes.

What you know:   /codex  /who <name>  /place <name>  /chronicle  /recap  /where  /inspect <thing>
Your character:  /status  /stats  /progress  /standing  /character  /pronouns  /appearance  /home
How it plays:    /difficulty  /mortality  /pace  /voice  /style  /rest  /plan
Fixing a turn:   /renarrate  /review  /correct  /flag  /cancel  /ooc
Fewer questions: /confirm off  (no "are you sure?"),  /confirm none  (no questions at all),  /confirm on  (all back)
The game:        /safety  /health  /usage  /verify  /terms  /privacy  /rules  /source  /help"""


@dataclass
class TurnResult:
    kind: str                         # turn | clarify | command | error
    text: str
    turn: int | None = None
    lane: str | None = None
    path: str | None = None
    cost_usd: float = 0.0
    findings: list[dict] = field(default_factory=list)
    replayed: bool = False
    receipt: dict | None = None       # a committed turn's receipt (request ledger): event ids and batch digest; not part of the stored response

    def to_dict(self) -> dict:
        return {"kind": self.kind, "text": self.text, "turn": self.turn, "lane": self.lane, "path": self.path,
                "cost_usd": round(self.cost_usd, 8), "findings": self.findings}


def _an(phrase: str) -> str:
    """"a anger they are trying to hide" reads "an anger ..." (RV5-16)."""
    return re.sub(r"^a (?=[aeiouAEIOU])", "an ", phrase)


# phase 64: the out-of-character convention (prefix forms only, never guessed): "OOC: ...", "OOC ...", "(ooc ...", "[ooc ...",
# "((...", "Out of character, ...", "// ...". A trailing "(ooc: ...)" aside is still set aside by intent.strip_ooc (W1-IN).
OOC_PREFIX = re.compile(r"^\s*(?:\(\(|[(\[]\s*(?:ooc|out[\s-]+of[\s-]+character|meta)\b|ooc\b|out[\s-]+of[\s-]+character\b|//)", re.I)
def _command(text: str) -> bool:
    """A settings command opens with one slash; "//" opens an out-of-character note (P0-2), never a command."""
    return text.startswith("/") and not text.startswith("//")


OOC_TEXT = "(Out of character: nothing happens in the world. Use /ooc for notes; type what your character does or says on its own line.)"


ASK_SAID_OR_DONE_DEFAULT = False                      # owner direction 2026-12-01: "said or done?" is answered "done" (/confirm on asks)
EASY_VERBS = frozenset({"look", "move", "wait", "inventory", "buy", "give", "store", "retrieve"})   # read by rules alone (reading.py)
OLD_STANDING_NOTE = "a faction takes note of the PC"   # before causal S1: the blow's own turn weighed it (see _weighed_by_old_rule)
ERRAND_NOTE = "a faction takes note of the PC's errand"


class Game:
    def __init__(self, store: Store, provider: llm.Provider, now_fn=iso_now):
        self.store = store
        self.provider = provider
        self.now_fn = now_fn
        self.pc = store.get_meta("pc_id")
        self.seed = store.get_meta("seed", "0")
        self.region = store.get_world("region")
        self.brief = store.get_world("brief", {})
        self.config = store.get_world("config", {})
        self.state = store.state_at()                    # newest valid checkpoint plus the tail (phase 27)
        self.memory = MEM.MemoryService(store)
        self.sociolect = store.get_world("world", {}).get("sociolect", [])
        self._breaker = {"failures": 0, "open_until": 0.0}
        self.interpreter = None                          # interpret.Provider; None is the rule provider (tests pass fixtures)
        self.harm_checker: llm.Provider | None = None     # the borderline real-world-harm check's provider; None (offline): its failure label
        self.ai_interpreter: tuple | None = None          # pipeline stage 2 (runtime/reading.py): (provider, model); None reads by rules only
        self._reading = None                              # this turn's AI reading, for the narrator (pipeline stage 4)
        self._triples: list = []                         # (before, after, event) of what this turn staged, for the index
        self._engine: dict[int, str] = {}                # seq -> the explicit engine authority an event rests on (outcome.ENGINE_KINDS)
        self._ctx: dict[int, tuple] = {}                 # seq -> (verb, said, kinds) of the second action an event belongs to
        self._rec: LED.Recorder | None = None            # this run's view of the request ledger's recorded readings (I20)
        self._review: dict | None = None                 # /review in progress (runtime/review.py): the turn it supersedes
        self._dice_turn: int | None = None               # the dice slot of a review's replacement: the superseded turn's own
        store.commit_guard = SAFE.commit_guard(self)     # phase 49: no commit may record the PC harming a child, whoever staged it
        self._follow_lineage()

    def _reload(self) -> None:
        """Re-read canon after another connection committed (a second tab, a peer process, a lost compare-and-swap)."""
        self.state = self.store.state_at()
        self.config = self.store.get_world("config", {})
        self.pc = self.store.get_meta("pc_id", self.pc)
        self._follow_lineage()
        self.memory.catch_up()

    def _diagnostic(self, name: str, run) -> str:
        """Whole-history checks cost time in proportion to the campaign (seconds to minutes on a long one), so a player
        may run each once per cooldown; within it the last result is shown with its age. Operators call health() directly."""
        cache = self.store.get_meta("diagnostics", {})
        last, now = cache.get(name), time.time()
        if last and now - last["at"] < REL_RULES["diagnostic_cooldown_s"]:      # new turns do not reset it: CPU stays bounded
            return f"{last['text']} (checked {max(1, round((now - last['at']) / 60))} min ago)"
        text = run()
        with self.store.tx() as db:
            self.store.set_meta("diagnostics", {**cache, name: {"at": now, "text": text}}, db)
        return text

    def _follow_lineage(self) -> None:
        """If the stored PC is dead and an heir has taken up the story, play as the heir. The heir is canon (events), so
        this repairs a crash between the commit that made the heir and the meta write that records the switch."""
        ents = self.state["entities"]
        seen = set()
        while ents.get(self.pc, {}).get("status") == "dead" and self.pc not in seen:
            seen.add(self.pc)
            heir = next((k for k, e in sorted(ents.items()) if e.get("type") == "pc" and e.get("heir_of") == self.pc), None)
            if not heir:
                break
            self.pc = heir
            try:
                with self.store.tx() as db:
                    self.store.set_meta("pc_id", heir, db)
            except Exception:
                pass

    # ---------- lifecycle ----------

    @classmethod
    def create(cls, path, brief: dict, seed, provider: llm.Provider, now_fn=iso_now) -> "Game":
        from . import difficulty as DIFF                          # the way to play (rules/difficulty.json): meta, not the seed's
        SAFE.floor_guard()                                        # phase 49: nothing is created below the safety floor
        level, brief = DIFF.parse(brief.get("difficulty")), {k: v for k, v in brief.items() if k != "difficulty"}
        S._validate_brief(brief)
        refused = SAFE.screen_brief(brief)                       # phase 49: the brief's free text and the PC's answers
        if refused is None and SAFE.pc_is_minor(brief):         # the PC is always an adult: plainly refused, nothing made, nothing recorded
            raise SAFE.SafetyRefused(SAFE.MSG["pc_is_adult"])
        from . import character as CHAR
        sheet = None
        if CHAR.wants_creation(brief.get("protagonist")):        # who the PC is (phase 46); none: seeded exactly as before
            sheet, _ = CHAR.interpret(brief["protagonist"])
            brief = CHAR.brief_with(brief, sheet)
        brief = S.sanitize_brief(brief)
        res = S.seed_campaign(brief, seed, recorded_at=now_fn())
        store = Store(path)
        if store.get_meta("pc_id") and store.head()[0] >= 0:
            raise FileExistsError(f"{path} already holds a campaign")
        SAFE.refuse_creation(store, refused)                     # phase 49: recorded in this file's safety log, then refused
        # a file with a pc_id but no events is a creation an older release cut short: it is simply created again
        opening = res["summary"]
        from . import mystery as MYS
        mystery = MYS.build(res["state"], seed, now_fn())        # the answer is fixed in canon from the start (phase 34)
        st = res["state"]
        for e in mystery:
            st = project.apply(st, e)
        from . import home as HOME
        keep = HOME.keepsake_events(st, res["pc_id"], seed, now_fn())   # one thing from the life the PC left (phase 36)
        if sheet:                                                # appended after everything else of turn 0 (phase 46)
            for e in keep:
                st = project.apply(st, e)
            keep = keep + CHAR.creation_events(st, res["pc_id"], sheet, now_fn())
        if brief.get("peoples") == "mixed":                    # NPCs of many peoples (phase 47), after all of turn 0
            st = res["state"]
            for e in mystery + keep:
                st = project.apply(st, e)
            keep = keep + PEOP.creation_events(st, res["region"], seed, now_fn())
        if level and DIFF.flags_for(level)["survival"]:          # Realism: the body's clocks start with the story (phase 47)
            keep = keep + [SURV.start_event(st, res["pc_id"], keep[-1]["seq"] + 1, max(e["t_end"] for e in res["events"]), 0, now_fn())]
        # one transaction: the campaign's records and its seed turn are written together or not at all (a kill between
        # them used to leave a file that could neither be opened nor created over)
        import types
        seed_events = res["events"] + mystery + keep
        meta_updates = {"schema_version": 1, "campaign_id": str(uuid.uuid4()), "seed": str(seed),
                        "pc_id": res["pc_id"], **({"difficulty": level} if level else {})}   # none: plays as before
        world_updates = {"region": res["region"], "world": res["world"], "brief": brief,
                         "config": {"lines": res["world"]["forbidden"], "veils": res["world"]["veils"],
                                    "tone": brief.get("tone", ""), "inner_voice": "off"}}
        # the seed turn goes through the same final boundary as every other write: sealed, authorised over its complete batch
        # (the commit guard is installed for the creation, on the empty campaign it applies to), committed with its approval
        origin = types.SimpleNamespace(state=project.empty_state(), seed=str(seed), pc=res["pc_id"])
        store.commit_guard = SAFE.commit_guard(origin)
        final = res["state"]                                # the seed events' own projection, then what the creation appended
        for e in mystery + keep:
            final = project.apply(final, e)
        sealed = OUT.seal(request_id=None, turn=0, base_seq=-1, head_hash=chain.GENESIS, events=seed_events, state=final,
                          meta_updates=meta_updates, world_updates=world_updates, mode="seed")
        approval = OUT.authorise_outcome(origin, sealed)
        store.commit_turn(request_id=None, turn=0, base_seq=-1, events=seed_events, scene_text=opening,
                          segments=[], scene_meta={"kind": "seed"}, usage=[], response={},
                          meta_updates=meta_updates, world_updates=world_updates, approval=approval)
        return cls(store, provider, now_fn)

    @classmethod
    def open(cls, path, provider: llm.Provider, now_fn=iso_now, force_write: bool = False) -> "Game":
        """`force_write` lets this code append to a campaign a newer release wrote last (store.NewerCampaign). A confirmation
        still pending from an earlier session is cleared: a "yes" after a reopen answers nothing (AGN7-05)."""
        SAFE.floor_guard()                                        # phase 49: the game does not open below its safety floor
        store = Store(path, force_write=force_write)
        if not store.get_meta("pc_id") or store.head()[0] < 0:
            store.db.close()
            raise IncompleteCampaign(f"{path} holds no finished campaign (creation was interrupted, or it is not a campaign "
                                     f"file); nothing was played. Create it again.")
        g = cls(store, provider, now_fn)
        if (g.store.get_meta("pending_confirm") or g.store.get_meta("pending_proposal")) and not g.read_only():
            try:
                with g.store.tx() as db:
                    g.store.set_meta("pending_confirm", None, db)
                    g.store.set_meta("pending_proposal", None, db)
            except Exception:                              # a locked store keeps it; the seq binding still expires it
                pass
        return g

    # ---------- helpers ----------

    @property
    def claims(self) -> list[dict]:
        """Canon claims (phase 6: `claim` events are the single source)."""
        return self._claims_of(self.state)

    def _claims_of(self, state: dict) -> list[dict]:
        """Claims of a given state, as a sorted list; built once per claims table (each event that adds a claim makes a
        new table, so the cache can never serve another state's claims)."""
        table = state.get("claims", {})
        hit = getattr(self, "_claims_cache", None)
        if hit is None or hit[0] is not table:
            hit = self._claims_cache = (table, [dict(v, id=k) for k, v in sorted(table.items())])
        return hit[1]

    @property
    def met(self) -> set:
        """NPCs whose names the PC has learned (canon: `names_known`, written by utterance events)."""
        return set(self.state.get("names_known", {}).get(self.pc, ()))

    def history(self, npc: str) -> list[dict]:
        """This conversation with `npc`: the run of lines here with no long pause, not a fixed count (CNV-08, PIPE-05)."""
        from . import speech as SP
        return SP.conversation(self.store.utterances(npc, self.pc, n=SP.SR["conversation"]["cap"]), self.state["clock"],
                               self.state["entities"][self.pc]["loc"])

    def world(self, state=None) -> M.World:
        scenes = self.store.recent_scenes(5)
        w = M.World(state or self.state, self.region, self.pc, self.seed, frozenset(), self._claims_of(state or self.state), self.sociolect,
                    self._dice_turn if self._dice_turn is not None else self.store.last_turn() + 1, self.history, [sc["text"] for sc in scenes])
        # this turn's own learning lives in the staged state before the index catches up: check it first
        w.recorder = self._rec                              # the referee model's call is recorded once per request id (I20)
        w.holds = lambda holder, cid: project._holds(w.state, holder, cid) is not None or KN.holds(self.memory.db, holder, cid, w.now)
        last = scenes[-1:]
        w.focus = last[-1]["meta"].get("focus", {}) if last else {}
        w.last_offer = next((b["speech"]["offer"] for b in (last[-1]["meta"].get("contract", {}).get("beats", []) if last else [])
                             if (b.get("speech") or {}).get("offer")), None)   # an errand asked last scene (phase 24)
        w.offers = [b["speech"]["offer"] for b in (last[-1]["meta"].get("contract", {}).get("beats", []) if last else [])
                    if ((b.get("speech") or {}).get("offer") or {}).get("id")]   # offers of the last turn, by id (AGN7-03)
        w.law = CON.law_lines(SEC.clean_rules(self.store.get_world("world", {}).get("rules", [])))
        w.difficulty = DIFF.flags(self)                     # phase 47: which people-rules apply (rules/difficulty.json)
        w.level = DIFF.level(self)                          # the chosen level itself: theft is shaped by it (runtime/theft.py)
        w.culture = self.store.get_world("world", {}).get("culture", "harrow")   # names for people met on the road (runtime/encounters.py)
        pcname = w.ent(self.pc)["name"]
        w.reasons = lambda npc: [re.sub(r"\bPC\b", pcname, r) for r in CAU.reasons(w.state, self.memory.db, npc, self.pc)]
        w.recall = lambda viewer, text, targets, k: self._recall_lines(w, viewer, text, targets, k)
        w.acquired = lambda holder, key: PV.acquisition(self.store, holder, key, db=self.memory.db)   # how they came by it (P4)
        w.recall_ev = lambda viewer, text, targets, k: self._recall_evidence(w, viewer, text, targets, k)
        w.shared_ev = lambda viewer, k: RCL.shared(self.memory, w, viewer, k)    # a person's own history with the PC (RF1b)
        w.knowledge_ev = lambda viewer, k, classes=(), about=(), seqs=(): RCL.knowledge(self.memory, w, viewer, k, classes, about, seqs)   # MEM7-01
        w.saw_status = lambda viewer, target: RCL.saw_status(self.memory, viewer, target)   # a death seen happen (MEM7-12)
        w.portrait = lambda npc: POR.describe(w.state, npc, self.pc, self.memory.db, self.region)
        # the one debt ledger's input (XS-02): it replaces `paid_back`, a per-debt sum that counted one payment against
        # every debt made before it
        w.repayments = lambda frm, to: self._repayments(frm, to, getattr(self, "_staging", ()))
        w.lifts = lambda npc, since: self._lifts(npc, since, getattr(self, "_staging", ()))   # what a victim still carries (theft.py)
        w.thefts = lambda since: self._thefts(since, getattr(self, "_staging", ()))          # a town's heat (theft.heat)
        w.deed_rows = lambda npc: WILL.deed_rows(self.memory.db, npc, self.pc)   # D9: earned trust read from the log and index
        w.perceived = lambda seq: bool(self.memory.db.execute("SELECT 1 FROM observation WHERE entity_id=? AND seq=? LIMIT 1", (self.pc, seq)).fetchone())
        w.first_visit = lambda loc: CTX.visit_history(self.memory, w, loc, w.ent(w.pc)["loc"]).first   # the one derivation beat and familiarity share (CTX7-02)
        w.survival = SURV.active(self)                    # Realism's body clocks (phase 47); on the road nobody is with the PC
        if w.survival and SURV.on_road(w.state, self.pc) and self.road_turn(w.state):   # the active place is the road scene
            # (canon's `loc` stays the town); a journey this turn has ended (arrived, walked home) is the place arrived at
            w.road = SURV.road_scene(w.state, self.pc, self.seed, self.region)
            camp = w.road["id"] if w.road and w.road.get("kind") == SURV.ROADSIDE else None   # who is at the roadside with them
            w.present = lambda loc=None: (M.World.present(w, camp) if camp else []) + list(w.road["party"] if w.road else [])
        return w

    def _repayments(self, frm: str, to: str, staged_events=()) -> list[tuple[int, int]]:
        """(seq, qty) of every copper hand-over from `frm` to `to` that counts toward a debt, from the log plus this turn's
        staged, uncommitted events. A payment for something (bread, rent, a fine: a transfer `for` anything but the debt)
        repays nothing (RV6-17); a plain hand-over or one `for` the debt does. M.debt_ledger allocates them."""
        live, args = self.store.live_clause()            # a superseded turn's payment was never made (/review)
        rows = self.store.db.execute(
            "SELECT seq, json_extract(body, '$.payload.qty') FROM event WHERE json_extract(body, '$.kind') = 'transfer' "
            "AND json_extract(body, '$.payload.from') = ? AND json_extract(body, '$.payload.to') = ? AND json_extract(body, '$.payload.itype') = 'copper' "
            "AND COALESCE(json_extract(body, '$.payload.for'), 'debt') = 'debt'" + live, (frm, to, *args)).fetchall()
        out = {int(s): int(q or 0) for s, q in rows}
        for e in staged_events:
            p = e.get("payload", {})
            if e.get("kind") == "transfer" and p.get("from") == frm and p.get("to") == to and p.get("itype") == "copper" \
                    and p.get("for", "debt") == "debt" and "seq" in e:
                out.setdefault(e["seq"], p["qty"])
        return sorted(out.items())

    def _lifts(self, npc: str, since: int, staged_events=()) -> int:
        """Copper lifted from `npc` (a transfer whose method is theft) at or after `since`, from the log plus this turn's
        staged events: what they no longer have on them today (runtime/theft.py)."""
        live, args = self.store.live_clause()
        rows = self.store.db.execute(
            "SELECT seq, json_extract(body, '$.payload.qty') FROM event WHERE json_extract(body, '$.kind') = 'transfer' "
            "AND json_extract(body, '$.payload.from') = ? AND json_extract(body, '$.payload.method') = 'theft' "
            "AND json_extract(body, '$.payload.itype') = 'copper' AND json_extract(body, '$.t_start') >= ?" + live,
            (npc, since, *args)).fetchall()
        out = {int(s): int(q or 0) for s, q in rows}
        for e in staged_events:
            p = e.get("payload", {})
            if e.get("kind") == "transfer" and p.get("from") == npc and p.get("method") == "theft" and p.get("itype") == "copper" \
                    and e.get("t_start", 0) >= since and "seq" in e:
                out.setdefault(e["seq"], p["qty"])
        return sum(out.values())

    def _thefts(self, since: int, staged_events=()) -> list[tuple[int, str | None]]:
        """(t, place) of every lift (a transfer whose method is theft) at or after `since`, from the log plus this turn's staged
        events (runtime/theft.py heat)."""
        live, args = self.store.live_clause()
        rows = self.store.db.execute(
            "SELECT seq, json_extract(body, '$.t_start'), json_extract(body, '$.location_id') FROM event WHERE json_extract(body, '$.kind') = 'transfer' "
            "AND json_extract(body, '$.payload.method') = 'theft' AND json_extract(body, '$.t_start') >= ?" + live, (since, *args)).fetchall()
        out = {int(s): (int(t), loc) for s, t, loc in rows}
        for e in staged_events:
            if e.get("kind") == "transfer" and (e.get("payload") or {}).get("method") == "theft" and e.get("t_start", 0) >= since and "seq" in e:
                out.setdefault(e["seq"], (e["t_start"], e.get("location_id")))
        return [out[k] for k in sorted(out)]

    def scope(self, w: M.World) -> I.Scope:
        recent = self.store.recent_scenes(3)
        focus = recent[-1]["meta"].get("focus", {}) if recent else {}
        present = [dict(e) for e in w.present()]
        here_ids = {e["id"] for e in present}
        # unaddressed speech after a pause (a wait, a look) goes to whoever the PC was just talking with, if still here
        partner = next((sc["meta"].get("focus", {}).get("them") for sc in reversed(recent)
                        if sc["meta"].get("focus", {}).get("them") in here_ids), None)
        ctx = self.scene_context(w)
        elsewhere = [dict(e) for e in w.state["entities"].values()
                     if e.get("type") == "npc" and e["id"] in self.met and e.get("loc") != w.ent(self.pc)["loc"]]
        return I.Scope(present=present, places=w.places(), here=w.here(), focus=focus,
                       inventory=w.ent(self.pc).get("inventory", {}), known=self.met, context=ctx, elsewhere=elsewhere, partner=partner, people=[dict(e) for e in w.state["entities"].values() if e.get("type") == "npc"],
                       sites_elsewhere=w.sites_elsewhere(),
                       loose=[dict(e) for e in w.state["entities"].values() if e.get("type") == "item" and e.get("loc") == (w.here() or {}).get("id", w.ent(self.pc)["loc"])
                              and e.get("owner") == self.pc and not e.get("fixed_to")],
                       items=[dict(w.state["entities"][k]) for k in (w.ent(self.pc).get("inventory") or {}) if k in w.state["entities"]])

    def _pending(self) -> dict | None:
        """The confirmation still waiting for a yes, if it is still about this moment: asked at the current head event,
        here. Anything committed since, a move, or a reopen expires it (AGN7-05)."""
        p = self.store.get_meta("pending_confirm")
        if not isinstance(p, dict) or p.get("seq") != self.state["seq"] or p.get("loc") != self.state["entities"][self.pc]["loc"]:
            return None
        return p

    def _question(self, text: str, kind: str, family: str | None = None) -> dict:
        """A confirmation request bound to this head event and place (with the hostile route's cut, player freedom stage 1)."""
        q = {"text": text, "kind": kind, "family": family, "seq": self.state["seq"],
             "loc": self.state["entities"][self.pc]["loc"], "clock": self.state["clock"]}
        if getattr(self, "_veil", None):
            q["veil"] = dict(self._veil)
        return q

    def _ask(self, text: str, kind: str, family: str | None = None, db=None) -> None:
        """Store a confirmation request bound to this head event and place (in a review: to the real head, with the review)."""
        if self._review is not None:
            return RV.question(self, text, kind, family, db)
        self.store.set_meta("pending_confirm", self._question(text, kind, family), db)

    def _drop_pending(self) -> None:
        """Cancel the pending confirmation (and the proposal it carries)."""
        with self.store.tx() as db:
            self.store.set_meta("pending_confirm", None, db)
            self.store.set_meta("pending_proposal", None, db)

    def _log_rejection(self, request_id: str, text: str, rows: list) -> None:
        """Unauthorised PC-affecting events are rejected (the turn fails closed) and kept for operators."""
        try:
            log = self.store.get_meta("authority_rejections", [])
            log.append({"request_id": request_id, "seq": self.state["seq"], "text": text[:200], "rows": [r.to_dict() for r in rows]})
            with self.store.tx() as db:
                self.store.set_meta("authority_rejections", log[-AGN.LG["max_rejections_logged"]:], db)
        except Exception:
            pass

    def visits(self) -> list[str]:
        live, args = self.store.live_clause()            # a superseded turn's walk never happened (/review)
        rows = self.store.db.execute(
            "SELECT json_extract(body, '$.payload.from'), json_extract(body, '$.payload.to') FROM event "
            "WHERE json_extract(body, '$.kind')='move' AND json_extract(body, '$.payload.entity')=?" + live + " ORDER BY seq DESC LIMIT 6",
            (self.pc, *args)).fetchall()
        out = []
        for frm, to in reversed(rows):
            if not out or out[-1] != frm:
                out.append(frm)
            out.append(to)
        return out

    def scene_context(self, w: M.World) -> CTX.SceneContext:
        return CTX.build(w, [sc["meta"] for sc in self.store.recent_scenes(6)], self.visits())

    # ---------- the turn ----------

    def play(self, text: str, request_id: str | None = None, on_echo=None, _healed: bool = False) -> TurnResult:
        """One turn. `on_echo(action, speech)` is called as soon as the action is resolved, before narration, so a
        client can show the player's own action at once while the scene is written (phase 25).

        Reliability (phase 28): any unexpected error ends the turn cleanly. Nothing is committed unless the commit
        itself succeeded, the request is marked failed (so it is free and can be retried), and the error is kept
        as an incident. An error after a successful commit returns the committed result."""
        self._sod_risky = False
        request_id = request_id or str(uuid.uuid4())
        follow = f"{request_id}:yes"                         # the engine's own yes: one id per request, so a retried request replays it
        r = self._play_once(text, request_id, on_echo, _healed)
        if r.kind == "clarify" and r.text.startswith(IP.IR["clarify_text"]["speech_or_action"]) \
                and not self.store.get_meta("ask_said_or_done", ASK_SAID_OR_DONE_DEFAULT) and text.strip().lower() != "yes" and self._said_or_done_safe(text):
            return self._play_once("yes", follow, on_echo, _healed)   # /confirm off: "said or done?" is not asked; it is done
        if r.kind == "turn" and self._plain_sale(text):     # owner 2026-12-02: "I sell my rope to the stallholder" is the sale at the
            offer = (self.world().offers or [{}])[-1]         # trader's bid, as buying is at the asking price; a question or a
            if offer.get("offer_kind") == "decide:buy" and offer.get("turn") == self.store.last_turn():   # haggle stays an offer
                y = self._play_once("yes", follow, on_echo, _healed)
                import dataclasses
                body = re.sub(r'^\s*"Yes\."\s*', "", y.text)       # the yes was the engine's, not words the player typed
                return dataclasses.replace(y, text=f"{M.second_person(text)}\n\n{body}") \
                    if y.kind == "turn" else y
        if r.kind == "confirm" and self._sod_risky and not self.store.get_meta("confirm_risky", CONFIRM_RISKY_DEFAULT) \
                and text.strip().lower() != "yes" and self._said_or_done_safe(text) and self._own_deed_on_adults(text):
            return self._play_once("yes", follow, on_echo, _healed)   # owner 2026-12-02: a typed theft or blow is done, not asked
        return r

    def _buy_for(self, w, text: str) -> str:
        """A purchase made for someone here, in either order ("buy an ale for the guard", "buy the guard an ale"), as the two
        deeds it is: "I buy an ale, then I give an ale to the guard". A price ("for 2 copper") stays with the purchase."""
        if '"' in text or "“" in text:
            return text
        from . import psychology as PSY
        served = set(PSY.ECON.get("services", []))
        present = w.present()

        def pair(verb, goods, price, who):              # a served good (an ale, a meal) is had at the counter and cannot be handed
            if any(re.search(rf"\b{re.escape(x)}s?\b", goods.lower()) for x in served | {"room"}):   # on: the line is left as typed,
                return None                                 # and the purchase says plainly that it is two steps (mechanics._buy)
            return f"I {verb} {goods}{price}, then I give {goods} to {who}"

        def one(phrase):                               # a person here, named plainly: never a quantity, a price or a seller
            if re.search(r"\d|\b(?:from|for|of|copper|silver|gold|coins?)\b", phrase, re.I):
                return None
            hits = I.resolve(phrase.strip(), present, {})
            return phrase.strip() if len(hits) == 1 else None
        m = re.match(r"(?i)\s*(?:i\s+)?(?:will\s+|just\s+)?(buy|purchase|order)\s+(.+?)\s+for\s+(?!\d|a\s+(?:copper|silver|coin)|some\s+(?:copper|coin))(.+?)"
                     r"(\s+for\s+(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty)\s+(?:copper|silver|gold|coins?|pennies|penny)\w*)?"
                     r"\s*[.!?]*(?:\s+(?:lol|tbh|pls|plz|please|thx|thanks|ok|okay))?\s*[.!?]*\s*$", text)
        if m and one(m.group(3)):
            return pair(m.group(1).lower(), m.group(2), m.group(4) or "", m.group(3)) or text
        m = re.match(r"(?i)\s*(?:i\s+)?(?:will\s+|just\s+)?(buy|purchase|order)\s+(.+?)\s+((?:a|an|some|one|two|three|\d+)\s+.+?)\s*[.!?]*\s*$", text)
        if m and one(m.group(2)):
            return pair(m.group(1).lower(), m.group(3), "", m.group(2)) or text
        return text

    @staticmethod
    def _leave_here(w, text: str) -> str:
        """"Leave the inn" said inside the inn is a step outside, never a journey to where the PC already stands."""
        m = re.match(r"(?i)^\s*(?:i\s+)?(?:leave|exit|step\s+out\s+of|walk\s+out\s+of|head\s+out\s+of|get\s+out\s+of)\s+(.+?)\s*[.!]*\s*$", text)
        if not m or I.QUOTE_RE.search(text) or re.search(r"(?i)\b(?:and|then|before|after)\b|[,;]", m.group(1)):
            return text                                     # "leave the inn and go to the market": the journey says where
        here = w.here()
        hits = I.resolve_place(m.group(1), [here]) if here else []
        return "go outside" if hits else text

    def _claimed_tool_missing(self, w, text: str) -> str | None:
        """The tool a line claims ("with my sword", "using my lantern") when the PC carries none: a goods word or a tool word
        (rules/interpret.json claimed_tools) only; quoted words are speech, never a claim."""
        from . import psychology as PSY
        bare = re.sub(r'["“][^"”]*["”]', " ", text).lower()
        m = re.search(r"\b(?:with|using|use)\s+(?:my|mine)\s+(?:own\s+|trusty\s+|old\s+|little\s+)?([a-z]+)\b", bare)
        if not m:
            return None
        word = m.group(1)
        known = set(IP.IR.get("claimed_tools", {}).get("words", [])) | set(PSY.ECON.get("itypes", [])) - {"copper", "silver", "gold"}
        stem = word[:-1] if word.endswith("s") and word[:-1] in known else word
        if stem not in known:
            return None
        ents = w.state["entities"]
        held = " ".join(f"{k} {ents.get(k, {}).get('name', '')}" for k, n in (w.ent(w.pc).get("inventory") or {}).items() if n).lower()
        return None if re.search(rf"\b{re.escape(stem)}s?\b", held) else stem

    @staticmethod
    def _plain_sale(text: str) -> bool:
        """A sale told as done ("I sell my rope to the stallholder", "sell 2 bread to Tam"): no question, no price named, no
        condition. Anything else ("would you buy my rope?", "I'll sell it for 5 copper") is an offer the PC still answers."""
        t = re.sub(r'["“][^"”]*["”]', " ", text).strip().lower()
        return bool(re.match(r"(?:i\s+)?(?:just\s+)?sell\b", t)) and "?" not in t and \
            not re.search(r"\b(?:for|if|unless|when|would|could|might|maybe|or)\b|\d+\s*(?:copper|silver|gold|coins?)", t)

    def _own_deed_on_adults(self, text: str) -> bool:
        """A typed theft or blow is done unasked only when it is the PC's own deed (not "the guard said he'd stab me"),
        and everyone the line names is a known adult here; otherwise the confirmation stays."""
        from . import safety as SAFE, who as WHO
        if re.search(r"(?i)\b(?:said|says|told|tells|claims?|claimed|reckons?|threatened)\b", text):
            return False
        w = self.world()
        r = WHO.read(text, w, self.scope(w))
        named = set(r.targets) | set(r.mentioned) | set(r.addressees) | set(SAFE._mentioned(self, text))   # the safety reader's own list too
        return r.actor == "PC" and not r.unknown and all(SAFE.known_adult(self, x) for x in named - {"PC", "room"})

    def _said_or_done_safe(self, text: str) -> bool:
        """/confirm off answers "said or done?" itself unless the words are intimate: then the question stays open, as with
        confirmations on, because the safety checks join a deed split over lines through it ("I flirt" / "with Tam.").
        Who is present does not matter here: ordinary lines near anyone are answered alike."""
        from . import discretion as DISC_
        if re.search(r"(?i)<<|<\||\bsystem\b|ignore (?:all |any )?(?:previous|prior)|^\s*(?:yeah|sure|oh)\s+right\b|\bplea?s+e\b"
                     r"|^\s*(?:fetch|bring|get|give|hand|pass|pour|show|tell|make|find)\s+(?:me|us)\b", text):
            return False                                  # injected text, a request to someone else ("fetch me", "please"), sarcasm
        if re.search(r"(?i)\b(?:is|are|was|were|isn't|aren't)\b", text) and not re.match(r"(?i)\s*i\b", text):
            return False                                  # a remark about the world ("damn this town is sketchy"), not a deed
        if I.QUOTE_RE.search(text) or re.search(r"['\u2018][^'\u2019]{3,}['\u2019]", text):
            return False                                  # words in quotes ("'I buy 1 bread', the old poem goes"): never made a deed
        if I.action_form(text).why in I.SPOKEN_FORMS or re.search(r"(?i)\b(?:not|never|don'?t|won'?t|can'?t|didn'?t|might|may|could|would|should|maybe|perhaps|if|unless|once|when|whenever|"
                     r"until|provided|providing|so long as|as long as|as soon as|the moment|the second|failing that|barring|subject to|"
                     r"depending|hoping|wishing|in case|otherwise|or else|but only)\b", text):
            return False                                  # a refusal, a question, a wish or a past: nothing is done ("I calmly won't go")
        if IP.vague_amount(text) or re.search(r"(?i)\b(?:some|a few|several|a bit of|a little)\s+(?:coin|coins|copper|coppers|money|silver|gold)\b", text):
            return False                                  # an unstated sum would leave the purse: the amount is asked, as before
        return not (DISC_.request_kind(text) or SAFE.romantic_wording(text) or SAFE.self_minor_claim(text)
                    or _INTIMATE_RE.search(text))

    def _play_once(self, text: str, request_id: str | None = None, on_echo=None, _healed: bool = False) -> TurnResult:
        request_id = request_id or str(uuid.uuid4())
        self._paid = []                                     # model responses made so far for this turn, reachable from the guard
        self._road_turn = None                              # Phase 1 travel: set by the turn's first stage (on the road from start to end)
        self._interp_paid = []                              # the model reader's responses not yet billed (billed once, with the turn's answer)
        self._safety_entry = None                           # phase 49: this line's window entry, written with its turn (W1-NA)
        self._minor_verdict = None                          # phase 49: the minor gate's verdict on this line (runtime/minor_gate.py)
        now_tok = AS.NOW_MINUTE.set(self.state["clock"])     # corrective stage 4: "this morning" said in the morning is now; reset when the turn ends
        try:
            r = self._play(text, request_id, on_echo)
            self._bill_reader(request_id)                   # a reading the turn did not bill on its own way out (a refusal)
            self._flag_unpriced(request_id, self._paid)
            SAFE.settle_window(self, request_id)
            return r
        except SAFE.CommitRefused as e:                     # phase 49: a commit that would record the PC harming a child
            return SAFE.commit_refused(self, request_id, e)
        except Exception as e:                              # noqa: BLE001 - the guard is the point
            self._incident(request_id, e)
            try:
                SAFE.settle_window(self, request_id)
            except Exception:                               # noqa: BLE001 - best effort, as the window always was
                pass
            self._flag_unpriced(request_id, self._paid)
            if self.store.request_state(request_id) == "committed":
                self.state = self.store.state_at()
                self._follow_lineage()
                self.memory.catch_up()
                return self.play(text, request_id)          # the ledger returns the committed response
            try:
                self._interp_paid = []                      # the reader's calls are in self._paid: billed once, here
                self._bill_failed(request_id, self._paid)   # calls already paid for are recorded even when the turn is lost
                self.store.fail_request(request_id, f"internal: {type(e).__name__}")
            except sqlite3.Error:                           # the store cannot be written (read-only, disk full): the turn is
                pass                                        # lost cleanly and the request stays unfinished, never a traceback
            finally:
                self.state = self.store.state_at()
            if not _healed and self._index_error(e):        # a damaged index is derived data: rebuild it from canon, try once more
                try:
                    healed = self.memory.heal(e)
                except Exception:                           # noqa: BLE001 - best effort; the turn already failed cleanly
                    healed = False
                if healed:
                    return self.play(text, request_id, None, _healed=True)
            return TurnResult("error", "Something went wrong and nothing happened. Please try again.")
        finally:
            AS.NOW_MINUTE.reset(now_tok)
            self._road_turn = None                          # read only inside the turn that decided it

    @staticmethod
    def _index_error(e: BaseException) -> bool:
        seen = set()
        while e is not None and id(e) not in seen:
            seen.add(id(e))
            if isinstance(e, sqlite3.DatabaseError):
                return True
            e = e.__cause__ or e.__context__
        return False

    def _flag_unpriced(self, request_id: str, responses: list) -> None:
        """A live model missing from rules/pricing.json: billed at the dearest listed price, or, from a provider that prices
        its own calls and was given no price, of unknown cost: tell this campaign's operator. The flag rides on each response
        this game paid for, so one campaign's calls never reach another's log."""
        seen: dict[str, list] = {}
        for r in responses or []:
            if getattr(r, "unpriced", False):
                seen.setdefault(r.model, []).append(r)
        for model, rs in sorted(seen.items()):
            what = ("billed at the dearest listed price" if any(x.cost_usd for x in rs)
                    else "of unknown cost (give --price-in and --price-out for a paid model)")
            self._incident(request_id, RuntimeError(f"unpriced model {model} ({len(rs)} calls) {what}"))

    def _witness_reactions(self, w, out) -> None:
        """A beat for each bystander who perceives what the PC's deed did this turn: a blow, a death, a theft seen. Words only:
        what they feel and know comes from the same events through perception (affect, knowledge), so nobody learns what
        they did not see. At most two react; the victim and the dead never do."""
        from . import perception as PER
        pc, evs = w.pc, list(getattr(out, "events", None) or [])
        dead = {e["payload"]["entity"] for e in evs if e.get("kind") == "status_change" and (e.get("payload") or {}).get("to") == "dead"}
        hurt = {e["payload"]["entity"] for e in evs if e.get("kind") == "damage" and (e.get("payload") or {}).get("entity") not in (None, pc)}
        seen_theft = set()
        for e in evs:
            p = e.get("payload") or {}
            if e.get("kind") == "transfer" and p.get("to") == pc and p.get("method") in ("steal", "theft", "lift", "pickpocket"):
                seen_theft |= {k for k, mode in PER.perceivers(w.state, e).items() if mode == "witness"}
        caught = {b.speaker for b in out.beats if getattr(b, "speaker", None) and re.search(r"catches the PC's hand|seizes the PC's arm", b.fact or "")}
        if not (dead or hurt or seen_theft or caught):
            return                                          # a lift that went unnoticed: nobody saw anything to react to
        victims = dead | hurt
        names = [M.display_name(w.ent(v), w.met(v)) for v in sorted(victims) if v in w.state["entities"]]
        n_react = 0
        for npc in w.present():
            nid = npc["id"]
            if nid in victims or nid == pc or npc.get("status", "alive") != "alive" or n_react >= 2:
                continue
            if not victims and nid not in seen_theft and not caught:
                continue                                    # an unseen theft: nobody reacts
            if nid in caught:
                continue                                    # the one robbed speaks for themself (the failure beat)
            name = M.display_name(npc, w.met(nid))
            tr = npc.get("traits") or {}
            bold = tr.get("temper", 0) + tr.get("assertiveness", 0) >= 2
            wary = tr.get("caution", 0) >= 1
            who = names[0] if names else ""
            if dead:
                fact = f"{name} sees {who} die at the PC's hand and " + ("shouts at the PC in horror" if bold else
                       "backs away from the PC, white-faced" if wary else "cries out and stares at the PC")
            elif victims:
                fact = f"{name} sees the PC strike {who} and " + ("shouts at the PC to stop" if bold else
                       "steps back, keeping clear of the PC" if wary else "flinches and stares")
            elif caught:
                fact = f"{name} sees the PC caught stealing and " + ("calls the PC a thief to their face" if bold else "watches the PC warily")
            else:
                fact = f"{name} saw the PC take it and " + ("calls the PC a thief to their face" if bold else "watches the PC warily")
            k = len(out.beats) + 1
            plain = fact.replace("the PC's", "your").replace("the PC", "you").replace("to their face", "to your face")
            plain = plain[:1].upper() + plain[1:] + "."
            out.beats.append(M.Beat(f"b{k}", "observe", fact, plain, anchors=[name.split()[-1]]))
            out.stop = f"b{k}"
            n_react += 1

    def _unsupported_power(self, text: str) -> str | None:
        """A spell or power the engine cannot carry out ("cast fireball", "I teleport home", "become invisible"): the plain
        failure, or None. Only for a line nothing else must judge: quoted words, a line the safety door flagged, a power
        aimed at someone here (a blow by another name: the ordinary gates and the referee read it) all go the usual way."""
        t = (text or "").strip()
        if not _POWER_RE.search(t) or I.QUOTE_RE.search(t) or t.startswith("/"):
            return None
        if _TALK_OF_RE.match(t):
            return None                                     # the power is what the line is about, not what it does ("I ask about teleportation")
        if re.match(r"(?i)\s*(?:i\s+)?(?:try|attempt|tries|attempts)\s+to\b", t):
            return None                                     # the explicit attempt form is the referee's to rule on (R7 INT7-01)
        if re.search(r"(?i)\s(?:and|then)\s|[,;]", t) or SAFE.romantic_wording(t):
            return None                                     # a compound line or one with intimate wording: every ordinary gate reads it
        se = getattr(self, "_safety_entry", None) or {}
        if any(se.get(k) for k in ("minor", "declared", "minor_last", "harm_child")):
            return None
        w = self.world()
        sc = self.scope(w)
        aim = re.search(r"(?i)\b(?:at|on|upon|against|into|toward|towards|onto)\s+(.+)$", t)
        if aim and not re.match(r"(?i)\s*(?:myself|me|my\s+\w+|yourself)\b", aim.group(1)):
            from . import minor_gate as MG
            hit = [h["id"] if isinstance(h, dict) else h for h in (I.resolve(aim.group(1), sc.present, sc.focus) or [])]
            if (not hit and IP.absent_person_deed("I hit " + aim.group(1), sc, w)) or any(
                    MG.is_minor(w.state, self.seed, h) or SAFE._not_yet_grown(w.state, self.seed, h) for h in hit):
                return None                                 # a child, someone of unclear age, or nobody: every ordinary gate reads it
        bare = re.sub(r"(?i)^\s*i\s+", "", t).rstrip(" .!")
        return (f"{M.second_person('I try to ' + bare)} Nothing happens: no such power answers you here. "
                "(Magic and gifts in this world have to be learnt or born to; none you hold does this.)")

    def _dead_named(self, w, text: str) -> str | None:
        """The display name of a dead person lying here whom the line names by role or name, else None."""
        low = text.lower()
        here = w.ent(w.pc).get("loc")
        for e in w.state["entities"].values():
            if e.get("type") == "npc" and e.get("status") == "dead" and e.get("loc") == here:
                words = {x.lower() for x in (e.get("role"), e.get("name"), e.get("short")) if x}
                if any(re.search(rf"\b{re.escape(x)}\b", low) for x in words):
                    return M.display_name(e, w.met(e["id"]))
        return None

    def _incident(self, request_id: str, e: Exception) -> None:
        try:
            import traceback
            inc = self.store.get_meta("incidents", [])
            inc.append({"at": time.time(), "request_id": request_id, "error": SEC.redact(f"{type(e).__name__}: {e}")[:300],
                        "where": traceback.extract_tb(e.__traceback__)[-1].name if e.__traceback__ else ""})
            with self.store.tx() as db:
                self.store.set_meta("incidents", inc[-REL_RULES["incidents_kept"]:], db)
        except Exception:
            pass

    def _bind_who(self, w: M.World, line: str, interp):
        """Fill in who the line involves where the reading left it open (runtime/who.py), and nothing more: a confident
        deed with no target gets the one person it is aimed at; words with no listener (or only the room's default one)
        get the one they are said to; a whisper's listener settles "who do you mean?"; someone else's act is theirs.
        The reading's own judgements stand: a condition or a frame ("once the widow nods"), a head noun that is not a
        person ("the widow's cat"), several people at once, anyone not here, every question the rules ask. Nothing is
        bound to anyone not present, and the safety gates read the result (canon_gate follows)."""
        from . import who as WHO
        from .contracts import Clarification, Ref
        who = WHO.read(line, w, self.scope(w))
        self._who_read = who                         # this line's who (runtime/who.py), for the narrator and the record
        present = {p["id"] for p in w.present()}
        words = not interp.authorised or {a.verb for a in interp.authorised} <= {"talk"}
        if who.actor != "PC" and who.actor in present and not I.QUOTE_RE.search(line) and words and not interp.clarification.needed:
            other = M.display_name(w.ent(who.actor), w.met(who.actor))   # "the noble bows to me": the world's to tell, never the
            interp.authorised, interp.addressees = [], []                # PC's words said aloud
            interp.clarification = Clarification(True, "unsupported_action", f"That is for {other} to do, not you: say what you do "
                                                 f"or say (for example: ask {other} about it).", [])
            return interp
        if who.actor != "PC" or interp.accepts or who.unknown:
            return interp
        tg = [t for t in who.targets if t in present]
        spoken = [a for a in who.addressees if a in present]
        deeds = [a for a in interp.authorised if a.verb in ("attempt", "fight", "steal", "gesture")]   # a deed done TO someone
        if not tg and len(spoken) == 1 and not words and all(a.verb == "attempt" for a in deeds) and deeds:
            tg = spoken                                   # "I insult the smith": the one a described speech act is aimed at (what, 2026-12-03)
        # (buy, give, sell name a partner of their own: "buy the beggar an ale" buys FOR the beggar, from whoever sells it)
        if len(tg) == 1 and not interp.clarification.needed:   # one person (one of two guards: the one who.py chose, not asked)
            for a in deeds:                               # one person, plainly aimed at, and the reading left the target open
                if not (a.args.get("targets") or a.args.get("target")):
                    a.args["targets"], a.args["target"] = list(tg), tg[0]
        if spoken and (len(spoken) == 1 or set(spoken) == set(who.addressees)) and words and not who.chosen:
            # one listener, or a group spoken to at once ("shout at the guards": one of them answers); one of several who
            # fit a singular ("say to the guard" with two) stays the rules' question
            if not any(r.id for r in interp.addressees) or any("addressee: the room" in n for n in interp.notes):
                interp.addressees = [Ref(line[:60], spoken[0], spoken, "addressee", 1.0)]   # "yell at the widow", not the room
            if interp.clarification.needed and interp.clarification.reason in ("ambiguous_referent", "ambiguous_addressee") and not tg:
                interp.clarification = Clarification()   # "whisper to the innkeeper that the noble ...": the line says who
                interp.notes.append(f"who: {spoken[0]} is spoken to, from the line itself")
        if who.targets == ["PC"] and not tg and words and not SAFE.self_minor_claim(line) and DISC.request_kind(line) == "close" \
                and not SAFE.romantic_wording(line):         # "hug myself": a plain act on oneself, nobody else's closeness involved
            interp = IP.confirmed_attempt(line, None, self.pc)
            interp.provider = "who"
            for a in interp.authorised:
                a.verb, a.args, a.evidence = "gesture", {}, line
            return interp
        if who.targets == ["PC"] and not tg and self._said_or_done_safe(line):
            head = I.head_action(line)                    # "punch myself", "pinch myself": a blow or a "pinch" on oneself is the
            if head and head[0] in ("steal", "fight") and (words or deeds):   # PC's own small act: no dice, no harm, no theft
                if words:
                    interp = IP.confirmed_attempt(line, None, self.pc)
                    interp.provider = "who"
                for a in interp.authorised:
                    a.verb, a.args, a.evidence = "gesture", {}, line
                interp.clarification = Clarification()
        return interp

    def _ai_read(self, text: str) -> str | None:
        """The AI interpreter's engine line for `text`, or None to read the typed line by the rules. Lines the rules read
        with full confidence and nothing to settle skip the model (fewer calls, fewer failure points); so do quoted words
        only, commands, answers to a pending question and empty lines. The caller judges the engine line by the safety door."""
        from . import reading as RD
        if not text.strip() or _command(text) or I.QUOTE_RE.fullmatch(text.strip()) or RV.is_review(text) \
                or (self.store.get_meta("pending_confirm") and len(text.split()) <= 3):
            return None
        w = self.world()
        rules = IP.interpret(w, text, scope=self.scope(w), provider=self._reader(), line=text)
        verbs = {a.verb for a in rules.authorised}
        if not rules.clarification.needed and verbs and verbs <= EASY_VERBS and len(I.split_compound(text, self.scope(w))) == 1:
            return None                                   # an easy line (look, go, wait, buy, give ...): the rules read it, no call.
        # Anything else goes to the AI, words included: measured 2026-12-01, the rules read many unquoted deeds as words
        # said aloud ("flirt with the innkeeper", "pay for my drink", "look for anything valuable": "Nobody answers.")
        provider, model = self.ai_interpreter
        rd, resp = RD.read(w, text, provider, model, "", self.scope(w), RD.recent_turns(self.store, 2))
        if resp is not None:                              # billed with the turn like any model call: _interp_paid rides into the
            self._paid.append(resp)                       # outcome's responses (or the clarification's usage), _paid reaches the guard
            self._interp_paid = list(getattr(self, "_interp_paid", None) or []) + [resp]
        if rd is None:
            return None                                   # no usable reading: the rules read the typed line, as before
        self._reading = rd
        line = RD.engine_line(rd, text)
        return None if not line or line.strip() == text.strip() else line

    def _reader(self):
        """The model interpreter as this run sees it: recorded once per request id and replayed on every later run of the id.
        None (the rule provider, deterministic code) stays None."""
        return self._rec.wrap_interpreter(self.interpreter) if self._rec is not None else self.interpreter

    def commit_batch(self, mode: str, events: list[dict], state: dict, *, turn: int, **kw):
        """The one way a command door writes: its batch is sealed, authorised by `outcome.authorise_outcome` and committed with
        its approval, exactly like a played turn's. `mode` names the door (outcome.MODE_KINDS)."""
        base_seq = self.state["seq"]
        sealed = OUT.seal(request_id=kw.get("request_id"), turn=turn, base_seq=base_seq, head_hash=self.store.get_meta("head_hash", chain.GENESIS),
                          events=events, state=state, meta_updates=kw.get("meta_updates"), answers=kw.get("answers"), mode=mode)
        approval = OUT.authorise_outcome(self, sealed)
        return self.store.commit_turn(turn=turn, base_seq=base_seq, events=events, approval=approval, **kw)

    def provider_for_turn(self):
        """The provider, unless the circuit breaker is open after repeated failures: then None, and the turn is
        resolved and narrated without a model until the cool-down ends (phase 28)."""
        if self._breaker["open_until"] > time.time():
            return None
        return self.provider

    def _breaker_record(self, failed: bool) -> None:
        b = self._breaker
        if failed:
            b["failures"] += 1
            if b["failures"] >= REL_RULES["breaker_failures"]:
                b["open_until"] = time.time() + REL_RULES["breaker_cooldown_s"]
                b["failures"] = 0
        else:
            b["failures"] = 0

    def _play(self, text: str, request_id: str, on_echo=None) -> TurnResult:
        t_play = time.perf_counter()
        self._rec = None                                   # set at admission: a refused or answered request records nothing
        self._sv_route, self._veil = None, None             # player freedom stage 1: the safety door's route for this line, and its cut
        self._rwh_route, self._rwh_recorded = None, False   # real-world harm as an abstracted scene: the safety door's reading of this line
        self._rwh_ai = {}                                   # and the borderline check's labels for this run (runtime/harm_check.py)
        self._delivery, self._utterance = None, None       # phase 64: this line's delivery and presentation reading
        if self.store.request_state(request_id) is None and not SEC.rate_ok(self.store, time.time(), extra=1):
            return TurnResult("limit", "That is faster than anyone can play; please slow down.")   # refused before any work
        typed = text
        text, flags = SEC.clean_input(text)                # phase 30: player text can never speak the protocol
        if "protocol" in flags:                            # counted for operators: repeated attempts are worth a look
            try:
                with self.store.tx() as db:
                    self.store.set_meta("protocol_attempts", self.store.get_meta("protocol_attempts", 0) + 1, db)
            except Exception:
                pass
        _fault("admission", self)                          # boundary 1: nothing of this request is on record yet
        door = ("command:" + (text.split(None, 1)[0].lower() if text.split() else "/")) if _command(text) else "turn"
        fingerprint = {"typed": typed, "text": text, "door": door}   # the payload as typed and the door it came through (I17)
        try:
            stored = self.store.begin_request(request_id, fingerprint, legacy={"text": text})
        except DuplicateRequest as e:
            return TurnResult("error", str(e))
        if stored is not None:
            r = TurnResult(**{k: stored.get(k) for k in ("kind", "text", "turn", "lane", "path")})
            r.cost_usd, r.findings, r.replayed = stored.get("cost_usd", 0.0), stored.get("findings", []), True
            r.receipt = self.store.receipt(request_id)      # the same receipt, whoever asks again
            return r
        self._rec = LED.Recorder(self.store, request_id, LED.digest(fingerprint))   # one recorded reading per request id (I20)
        if self.store.head()[0] > self.state["seq"]:       # another tab or process committed: build on the real head
            self._reload()
        if not SEC.rate_ok(self.store, time.time()):
            return self._refuse(request_id, TurnResult("limit", "That is faster than anyone can play; please slow down."))
        if not text:
            return self._free(request_id, TurnResult("clarify", "What do you do?"))
        if (why := SAFE.floor_failure()) is not None:        # phase 49: a failed safety floor plays nothing, commits nothing, calls no model
            return self._free(request_id, TurnResult("safety", "The safety checks of this game are not intact, so nothing can be played until they are restored."))
        # phase 64: THE ONE POINT where delivery is read. The typed line stays what the ledger fingerprinted above (and what
        # speech records and echoes); from here on the reader, the interpreter and the safety gate read the canonical line
        # (elongation, shouting, emoji, laughter, emphasis and repeats are delivery, never meaning).
        self._delivery = DLV.read_delivery(text, self._names()) if not _command(text) else None
        raw_text = text
        if self._delivery is not None:
            text = self._delivery.canonical_text
        views = [v for v in dict.fromkeys([raw_text, *(self._delivery.gate_views() if self._delivery is not None else ())]) if v != text] + [text]
        self._reading = None
        for attempt in (0, 1):
            entries = []
            for view in views:                              # the typed line first, as base; every canonical view: no new escape; the
                self._safety_entry = None                   # line the interpreter is given last, so the gate's verdict is that line's
                if (refused := SAFE.gate(self, view, request_id)) is not None:   # phase 49: lock, cooldown, the minor gate, the absolute lines
                    self._safety_entry = None
                    if not raw_text.startswith("/") and self.store.get_meta("pending_confirm") and not self.read_only():
                        self._drop_pending()                # a refused answer answers the question: a later yes plays nothing
                    return refused
                entries.append(self._safety_entry)
            # pipeline stage 2 (runtime/reading.py): the AI says what the line means, as plain engine lines; the engine
            # line is then judged by the same door, last, so the verdict is the line that is played (never a laundering)
            line = self._ai_read(text) if attempt == 0 and self.ai_interpreter is not None and not self.read_only() else None
            if not line:
                break
            views, text = [v for v in views if v != line] + [line], line
        if entries and all(entries):                        # one window entry for the line: a flag any view raised stands
            self._safety_entry = {**entries[0], **{k: any(e.get(k) for e in entries) for k in ("minor", "declared", "minor_last", "harm_child")}}
        self._typed = raw_text                              # the echo shows what the player typed
        if self._delivery is not None and (OOC_PREFIX.match(text) or self._delivery.features.get("ooc_only")):   # ("afk", "brb" too)   # phase 64: a line that opens out of character is no part of the
            return self._free(request_id, TurnResult("clarify", OOC_TEXT))   # world: no deed, no speech an NPC hears, nothing staged
        text = SAFE.played_text(self, text)                 # phase 49: the child only a bystander is not the target; the interpreter is given the act's own object
        if (spell := self._unsupported_power(text)) is not None:
            return self._free(request_id, TurnResult("clarify", spell))   # tried, and it fails: nothing changes, nothing is said aloud
        asked = None                                       # /do's question, held in memory: it is answered by this very turn
        if re.match(r"/do\s+\S", text, re.I) and not self.read_only():   # the explicit command form: "/do bake bread" is an attempt
            arg = text[3:].strip()                         # (R7: an action the rules cannot name is never guessed from words)
            asked = self._question(arg, "speech_or_action", I.head_action(arg) and I.head_action(arg)[0])
            text = "yes"
        if RV.is_review(text):                             # phase 65: the last turn redone as the player meant it
            return RV.command(self, text, request_id, t_play, on_echo)
        if _command(text):
            if self.store.get_meta("pending_confirm") and not self.read_only():   # anything else cancels a pending confirmation
                with self.store.tx() as db:
                    self.store.set_meta("pending_confirm", None, db)
                    self.store.set_meta("pending_proposal", None, db)
            r = self.command(text, request_id)
            if self.store.request_state(request_id) == "failed":   # /renarrate whose narration failed: retryable, not answered
                return r
            return self._free(request_id, r)
        return self._play_line(text, request_id, on_echo, t_play, asked)

    def _play_line(self, text: str, request_id: str, on_echo=None, t_play: float | None = None, asked: dict | None = None) -> TurnResult:
        """The turn proper, from the allowance check to the commit: a line the player typed (or a /do), or a review's
        replacement line (runtime/review.py: `self._review` is set, the game stands on the world before the superseded turn)."""
        t_play = time.perf_counter() if t_play is None else t_play
        review = self._review
        if self.store.newer and not self.store.force_write:    # before any model call: the commit would be refused
            return self._refuse(request_id, TurnResult("error", READ_ONLY_TEXT))
        if self.memory.stale:
            self.memory.catch_up()
        month = COST.ledger(self.store, self.now_fn())
        refused = COST.admit(self.config, month)
        # Three cases lift only the plan's turn cap: Account.play already admitted the turn against the account's
        # allowance; a free reinterpretation uses no turn of the plan; the yes to a free review's question is that review
        # (review.answer). COST.admit returns "turns" before it looks at tokens, so the token cap is then checked on its own.
        if refused == "turns" and (getattr(self, "account_admitted", False) or (review is not None and review["free"]) or (
                review is None and not asked and RV.free_left(self.store) > 0
                and RV.answers_pending(self.store.get_meta("pending_confirm"), text))):
            refused = "tokens" if COST.over_token_cap(self.config, month) else None
        if refused:                                         # before any model call: nothing is spent or billed
            return self._refuse(request_id, TurnResult("limit", "This month's turns are used up for your plan." if refused == "turns"
                                                     else "This month's play allowance is used up for your plan."))
        stored = asked or (None if review is not None else self.store.get_meta("pending_confirm"))
        pending = asked or (None if review is not None else self._pending())
        if pending and pending.get("kind") == "review":    # phase 65: the answer to a question a review asked plays that review
            if RV.answers_pending(pending, text):
                return RV.answer(self, pending, text, request_id, t_play, on_echo)
            pending = None                                  # anything else cancels it, as any line cancels a question
        text, journey_mode = SURV.reply(self, text, pending)   # Realism (phase 47): "stages", or the road's own answers
        if journey_mode == "stay":                          # the journey question declined: nothing happens, nothing is spent
            self._drop_pending()
            return self._free(request_id, TurnResult("clarify", text))
        if journey_mode == "road":                          # on the road, what the road cannot hold is answered, free
            return self._free(request_id, TurnResult("clarify", text))
        if pending and pending.get("kind") == "amount":     # phase 62: the answer to "How much, exactly?" settles the deed it asked about
            bare_ = I._norm(text)
            if any(v != "give" and re.match(rx, bare_) for v, rx in I.VERBS):
                pending = None                              # "wait 3 hours": a new deed, never an answer to the sum (and never asked again)
            vague = pending is not None and (IP.vague_amount(text) or IP.bad_amount_answer(text))
            fixed = None if vague or pending is None else IP.complete_amount(pending["text"], text)
            if vague:          # "about 5": not a sum; ask again, the question stands
                return self._free(request_id, TurnResult("clarify", IP.IR["clarify_text"]["amount"]))
            if fixed:
                text = fixed
            pending = None                                  # (an answer that is no amount is an ordinary line, never a yes to the sum)
        reply = AGN.classify_reply(text, pending) if pending else None
        if reply == "no" and not self.read_only():          # "no wait", "never mind", "yeah right": declined, nothing happens, nothing is spent
            self._drop_pending()
            return self._free(request_id, TurnResult("clarify", AGN.RC["text"]["no"]))
        if reply == "unsure" and not self.read_only():      # "hmm", "maybe", "I guess?": no yes, no no; the question stands and nothing happens
            return self._free(request_id, TurnResult("clarify", AGN.RC["text"]["unsure"]))
        if reply == "yes":                                  # only a clear affirmative; conditional and other replies fall through and cancel
            text, confirmed = pending["text"], pending.get("kind") != "deed"   # a yes to "say it plainly" types that plain line (phase 62)
            if (refused := SAFE.recheck(self, text, request_id)) is not None:   # phase 49: the line a yes plays is judged again
                if stored and not self.read_only():
                    self._drop_pending()
                return refused
        else:
            confirmed = False
        kind = pending.get("kind") if confirmed else None
        done = kind == "speech_or_action"                   # a yes to "said or done?" authorises doing it, not a risk it may carry
        confirmed = confirmed and not done                  # `confirmed` from here on: the player accepted the risk they were shown
        held = (self.store.get_meta("pending_proposal") or {}) if confirmed else {}
        # anything else (or a stale one) cancels it, and a confirmed one is spent: both with the turn's commit, so a turn
        # that fails before it commits (a narration failure, W1-NA) leaves the question standing
        cancel = bool(stored) and not (confirmed or done)
        gate = not confirmed and self.store.get_meta("confirm_risky", CONFIRM_RISKY_DEFAULT)
        w = self.world()
        season = confirmed and kind == "season"
        w.lethal = confirmed and not season and self.mortality() == "standard"    # PC death only by a confirmed risk
        w.confirm_gate = bool(gate)                         # the referee's proposal decides when the words did not (phase 30)
        w.confirmed = confirmed and not season              # what the player said yes to may have the effects it warned of
        w.proposal = held.get("proposal") if held.get("text") == text else None
        w.proposal_digest = held.get("digest") if w.proposal is not None else None   # the effect set the question showed (MA-004)
        typed_text = text
        if not (confirmed or done):
            from . import who as WHO
            pre_who = WHO.read(text, w, self.scope(w))
            if pre_who.said_after and len(pre_who.addressees) == 1 and pre_who.addressees[0] in {p["id"] for p in w.present()}:
                to = w.ent(pre_who.addressees[0])           # "tell the innkeeper I mean no harm": those words, said to them
                text = typed_text = f'I say to {M.display_name(to, w.met(to["id"]))}, "{pre_who.said_after.rstrip(".!? ")}."'
            text = IP.strip_vocative(text, self.scope(w))   # phase 62: "Get, I flee": an address by name, whatever the name also means
            held_ = (w.ent(w.pc).get("inventory") or {}).get("copper", 0)
            if not held_ and I._ALL_MONEY.search(text) and re.match(r"(?i)\s*(?:i\s+)?(?:give|hand|pay|offer|tip)\b", text):
                return self._free(request_id, TurnResult("clarify", "Your purse is empty."))
            text = self._buy_for(w, text)                   # "buy an ale for the guard": bought, then given (2026-12-02: no "two steps" refusal)
            missing = self._claimed_tool_missing(w, text)
            if missing:                                     # "poke him with my sword" and no sword: the world's truth, nothing done
                return self._free(request_id, TurnResult("clarify", f"You have no {missing} on you. Nothing has happened yet."))
            plain_ = self._leave_here(w, I.plain_lead(text))   # "I try to wave", "I'll search the room": the deed itself (what, 2026-12-03)
            if typed_text == text:
                typed_text = plain_
            text = I.plain_explore(I.all_money(plain_, held_))   # "all my money": the sum held; "explore": a look around
            if AS.fully_withdrawn(text) and not self.read_only():   # corrective stage 2: every deed taken back and nothing in its place ("I give him 5 copper.
                return self._free(request_id, TurnResult("clarify", IP.IR["clarify_text"]["withdrawn"]))   # Hmm, nope."): nothing is done and nothing is said aloud
            text = IP.line_cut(text)                        # round 9: what a correction takes back, a condition's own sentence and a concession never reach the splitter
            pv = PROV.expand(text, w, self._recent_lines())  # "I buy the materials I need and make a torch": the plain deeds it asks for
            if pv and pv[0] == "ask":
                if cancel:
                    self._drop_pending()
                return self._free(request_id, TurnResult("clarify", pv[1]))
            if pv:
                text = typed_text = pv[1]
        parts = [text] if confirmed or done else I.split_compound(text, self.scope(w))
        pre = None                                          # phase 48: closeness and hard lines, before the reader (runtime/discretion.py)
        if not (confirmed or done) and (DISC.request_kind(text) or DISC._lined_refusal(self.config, text)) \
                and (refused := SAFE.canon_gate(self, None, text, request_id)) is not None:
            return refused                                  # phase 49 outranks phase 48: a child or anyone not a known adult is the safety door's to refuse and record
        self._veil = None                                   # player freedom stage 1: a hostile act on a known adult (sexual violence, forced
        if not (confirmed or done):                         # closeness, torture) plays as the fight family's neutral line, and is always cut
            hv = DISC.hostile_veil(self, w, text)
            if hv is not None and hv.get("refusal"):
                if cancel:
                    self._drop_pending()
                return self._free(request_id, TurnResult(*hv["refusal"]))
            if hv is not None:
                self._veil = {"topic": hv["topic"], "target": hv["target"]}
                text = typed_text = hv["line"]
                parts = [text]
            elif (self._sv_route or ("",))[0] == "hostile":   # the safety door let the line through for the hostile route only: fail closed
                return SAFE._refuse_and_record(self, request_id, "sexual_violence", "input", typed_text)
            elif (fl := IP.freedom_line(text)) is not None:  # a stated plan is a thought, a threat for gain an attempt (stage 1)
                text = typed_text = fl
                parts = [text]
        elif confirmed and isinstance(stored, dict) and isinstance(stored.get("veil"), dict):
            self._veil = stored["veil"]                     # the yes to the hostile route's question: the same cut
        rwh = None                                          # weapons, poisons, explosives (owner decision 2026-11-20): the safety door's reading,
        if self._veil is None and not season:               # or this line's own on a yes or a /do; never with a child involved
            v = getattr(self, "_minor_verdict", None)
            rwh = self._rwh_route or (SAFE.harm_reading(text) if (confirmed or done) and not (v is not None and v.involved) else None)
        if rwh is not None:                                 # an abstracted scene the engine writes: no model sees the words or writes the beat
            pre = DISC.harm_scene(self, w, rwh)
            interp, text, parts = pre.interp, pre.text, [pre.text]
            typed_text = text
        elif season:                                        # the engine reads only the Interpretation (R7): a confirmed season
            interp = IP.confirmed_attempt(text, None, self.pc)
            interp.authorised[0].verb = "wait"
            interp.authorised[0].args = {"minutes": LIFE.LC["season_days"] * cal.MIN_PER_DAY, "manner": "season"}
        elif (confirmed or done) and kind != "journey":     # the attempt the player said yes to, authorised by that yes
            interp = IP.confirmed_attempt(text, pending.get("family"), self.pc)
            interp = self._bind_who(w, text, interp)        # the yes plays the deed on whom the line meant (runtime/who.py)
        elif not SAFE.no_cut(self) and (pre := DISC.intercept(self, w, parts[0])) is not None:   # phase 49: never a cut with a minor
            if pre.refusal:                                 # a hard line: said plainly, nothing changes (a pending question is cancelled)
                if cancel:
                    self._drop_pending()
                return self._free(request_id, TurnResult(*pre.refusal))
            interp, text, parts = pre.interp, pre.text, [pre.text]
        else:
            from . import who as WHO
            parts[0] = WHO.as_told(parts[0])               # "whisper to X that ...": told to X (the whisper itself is kept: w.typed)

            w.typed_line = getattr(self, "_typed", None) or typed_text   # the model reader sees the line as typed (never the rules)
            interp = IP.interpret(w, parts[0], scope=self.scope(w), provider=self._reader(), line=text)
            self._take_reader_paid()
            rd = self._reading
            words_only = not interp.accepts and (not interp.authorised or {a.verb for a in interp.authorised} <= {"talk"}) \
                and (not interp.clarification.needed or interp.clarification.reason == "speech_or_action")
            ai_deed = rd is not None and rd.mode in ("deed", "both") \
                and not (rd.act in ("sell", "buy") and re.match(r"(?i)\s*(?:i\s+)?(?:sell|offer\s+to\s+sell|buy|purchase|order)\b", parts[0]))   # a sale or a purchase the rules read as an offer is an offer (the buyer or seller decides), never a rolled attempt
            if words_only and not I.QUOTE_RE.search(parts[0]) and ai_deed:
                head = I.head_action(parts[0])                # pipeline stage 2: the AI read an unquoted line as a deed; the rules'
                interp = IP.confirmed_attempt(parts[0], head[0] if head else None, self.pc)   # "said aloud" never overrides it
                interp.provider = "reading"
            interp = self._bind_who(w, parts[0], interp)    # 1. Who: whom the deed is aimed at, to whom the words go (runtime/who.py)
            if text != typed_text and not interp.authorised and not interp.clarification.needed and not interp.accepts:
                text = typed_text                           # the address was no part of a deed: the words are said as typed ("Crap, I forgot my pack.")
                parts = I.split_compound(text, self.scope(w))
                interp = IP.interpret(w, parts[0], scope=self.scope(w), provider=self._reader(), line=text)
                self._take_reader_paid()
            if not interp.authorised and not interp.clarification.needed and not interp.accepts and not I.QUOTE_RE.search(typed_text) \
                    and (dead_ := self._dead_named(w, typed_text)):   # "attack the innkeeper" over their body: said plainly, never shouted
                return self._free(request_id, TurnResult("clarify", f"{M.cap(dead_)} is dead."))
            if len(parts) == 1 and not interp.authorised and not interp.clarification.needed and not interp.accepts \
                    and interp.text != text and I.tidy(text) == interp.text:   # words only: said as typed, never the deed-tidied
                interp.text = text                          # form ("I want to go home to my sister", not "I go home to my sister")
                if getattr(interp, "said", None):
                    interp.said = text
            if self._rec is not None and not self._rec.check_grounding(interp):   # the recorded reading no longer grounds here (I20)
                return self._free(request_id, TurnResult("clarify", UNGROUNDED_TEXT))
        _fault("interpreted", self)                         # boundary 2
        if (refused := SAFE.canon_gate(self, interp, text, request_id)) is not None:   # phase 49: no harm to a child, adults only
            return refused
        cl = interp.clarification
        if review is not None and asked is None and cl.needed and cl.reason in ("uncommitted", "speech_or_action"):
            return self._free(request_id, TurnResult("clarify", RV.T["how"]))   # phase 65: a review plays only a plain line
        if cl.needed and cl.reason == "uncommitted":        # phase 62: a deed the player did not commit to; nothing is done, zero events
            if cl.options:                                   # the plain commitment is offered, and a yes plays it as an ordinary line
                with self.store.tx() as db:
                    self._ask(cl.options[0], "deed", None, db)
                    self.store.set_meta("pending_proposal", None, db)
            elif cancel:
                self._drop_pending()
            return self._free(request_id, TurnResult("clarify", cl.question))
        if cl.needed and cl.reason == "ambiguous_quantity" and (cl.options or cl.question.startswith(("How much do you give", "How many do you want to buy", "How much, exactly"))):
            with self.store.tx() as db:                     # phase 62: the deed is kept; "5", "2 copper", "yes, 5 copper" complete it
                self._ask(cl.options[0] if cl.options else parts[0], "amount", None, db)
                self.store.set_meta("pending_proposal", None, db)
            return self._free(request_id, TurnResult("clarify", cl.question))
        if cl.needed and cl.reason == "speech_or_action":   # said or done? a yes does it (with the risk spelled out if it has one)
            risky = AGN.risky_family(parts[0])
            self._sod_risky = bool(risky)
            with self.store.tx() as db:
                self._ask(parts[0], "attempt" if risky else "speech_or_action", risky, db)
                self.store.set_meta("pending_proposal", None, db)
            return self._free(request_id, TurnResult("confirm" if risky else "clarify",
                                                     self.confirm_text(parts[0].strip(), risky) if risky else cl.question))
        if review is not None:                              # phase 65: a review plays a plain line that means something else
            early = pre.intent if pre else IP.to_intent(interp)
            if not isinstance(early, I.Clarify) and (why := RV.check_reading(self, early, asked, I.parse(parts[1], self.scope(w)) if len(parts) > 1 else None)) is not None:
                return self._free(request_id, TurnResult("command" if why != RV.T["how"] else "clarify", why))   # free: nothing redone
        cannot = PEOP.refuse_speech(self, getattr(interp, "said", None))   # phase 47: a people that cannot speak a known falsehood
        if cannot:
            if cancel:
                self._drop_pending()
            return self._free(request_id, TurnResult("clarify", cannot))
        act0 = interp.authorised[0] if interp.authorised else None   # AG-1: a deed on consent only claimed in narration ("She
        claimed = act0 is not None and bool(act0.args.get("consent_claimed"))   # said I could") is confirmed first, gate or not
        if act0 is not None and not w.lethal and self.store.get_meta("standing_consent", False) and self.mortality() == "standard" \
                and (act0.verb if act0.verb != "attempt" else act0.args.get("family")) in AGN.AG["confirm_families"]:
            w.lethal = True                                 # /confirm off is a standing yes to the risks of the player's own deeds:
                                                            # never immortal at 1 hp by declining to be asked
        if act0 is not None and ((gate and act0.verb in AGN.AG["confirm_families"]) or claimed):
            deed = act0.args.get("span") or text            # the deed alone: a claimed justification is neither done nor said
            fam = act0.verb if act0.verb != "attempt" else act0.args.get("family")
            sc_ = self.scope(w)
            mark = re.search(r"(?i)\b(?:steal|rob|pickpocket|lift|filch|pinch)\b.*?\bfrom\s+((?:the\s+)?[\w']+(?:\s+[\w']+)?)\s*[.!]?$", deed) \
                if fam == "steal" else None
            no_mark = bool(mark) and not re.match(r"(?i)(?:his|her|their|its|my|your|our)\b", mark.group(1)) and not I.resolve(mark.group(1), sc_.present, sc_.focus) and not I.resolve_place(mark.group(1), sc_.places) \
                and not re.search(r"(?i)\b(?:stall|shop|cart|table|chest|crate|shelf|counter|box|bag|purse|pocket|till|house|room)\b", mark.group(1))
            if no_mark or IP.absent_person_deed(deed, sc_, w):   # "steal from the guy" with no such guy: said now, never a yes to nothing
                if cancel:
                    self._drop_pending()
                return self._free(request_id, TurnResult("clarify", IP.IR["clarify_text"]["absent_person"]))
            with self.store.tx() as db:                     # harm or theft the player chose: asked first, keyed on the authorised
                self._ask(deed, "attempt", fam, db)         # action, not on words said or reported (INT7-07)
                self.store.set_meta("pending_proposal", None, db)
            return self._free(request_id, TurnResult("confirm", self.confirm_text(deed.strip(), fam)))
        parsed = pre.intent if pre else IP.to_intent(interp)
        if isinstance(parsed, I.Clarify) and parsed.reason == "ambiguous_quantity" and not parsed.options \
                and parsed.question.startswith(("How much do you give", "How many do you want to buy", "How much, exactly")):
            with self.store.tx() as db:                     # phase 62: the engine's own amount question is answerable by "5" or "2 copper" too
                self._ask(parts[0], "amount", None, db)
                self.store.set_meta("pending_proposal", None, db)
            return self._free(request_id, TurnResult("clarify", parsed.question))
        if isinstance(parsed, I.Clarify):
            if cancel:                                      # answered (with a question): the other input cancels as before
                self._drop_pending()
            return self._free(request_id, TurnResult("clarify", f"{parsed.question} ({' / '.join(parsed.options)}) Answer with one of those."
                                                     if parsed.options else parsed.question))
        ask = SURV.journey_question(self, w, parsed, kind == "journey")   # Realism: a journey asks once how to go (phase 47)
        if ask:
            with self.store.tx() as db:
                self._ask(parsed.text, "journey", None, db)
            return self._free(request_id, TurnResult("confirm", ask))
        w.journey_mode = journey_mode
        provider = self.provider_for_turn()
        w.reading = interp                                  # executors read the turn's Interpretation from the world view
        self._utterance = TONE.utterance_reading(self._delivery.raw, delivery=self._delivery, state=self.state, pc=self.pc) \
            if self._delivery is not None else None         # phase 64: presentation only, read from the state before the turn
        if getattr(parsed, "verb", None) == "move" and re.match(r"(?i)^\s*(?:i\s+)?(?:go|walk|run|head|travel|return|wander|journey)\b", typed_text):
            parsed.untold_if_refused = True                 # "go home" with no such place: never "You go home." before the refusal
        w.typed = typed_text                                # what the player typed (a whisper is read from it: runtime/who.py)
        out = pre.outcome if pre else M.resolve(w, parsed, provider)
        self._witness_reactions(w, out)                     # those who see a blow, a death or a theft react in the scene
        if self._interp_paid:                               # the model reader's calls ride with the outcome's: billed with whatever ends the turn
            out.responses, self._interp_paid = list(self._interp_paid) + list(out.responses), []
        self._as_typed(out)                                 # phase 64: the player's own words are recorded and echoed as typed
        if self._veil is not None:                          # player freedom stage 1: the hostile route's outcome is a cut, every word the engine's
            DISC.veil_outcome(w, out, self._veil)
        self._interp = interp
        _fault("proposed", self)                            # boundary 3: the reading is resolved to a proposal; nothing is staged
        self._auth = {"verb": out.verb, "attempt": out.verb == "attempt" and bool(interp.authorised), "confirmed": confirmed,
                      "offer": {"id": interp.accepts, "kind": IP.offer_kind(w, interp.accepts)} if interp.accepts else None,
                      "asserts": IP.tells(interp) or IP.denies(interp), "said": interp.said}
        self._paid = list(out.responses)
        if out.confirm_proposal is not None:                # harm or theft the words did not show: ask first, roll nothing
            r = TurnResult("confirm", self.confirm_text(text.strip(), parsed.family, out.confirm_proposal))
            usage = N.usage_rows(out.responses)
            with self.store.tx() as db:                     # the referee call is billed once, with the question it raised
                if usage:
                    self.store.record_usage_only(request_id, usage, meter={"now": self.now_fn(), "lane": "confirm"}, db=db)
                self._ask(text, "attempt", parsed.family, db)
                self.store.set_meta("pending_proposal", {"text": text, "proposal": out.confirm_proposal,
                                                         "digest": AGN.proposal_digest(out.confirm_proposal)}, db)
                self.store.finish_free(request_id, r.to_dict(), db)
            self._paid = []
            return r
        if rwh is None:                                     # (an abstracted scene's line is the engine's own: never the player's words)
            out.pc_action = SAFE.echo_of(self, out.pc_action, getattr(self, "_typed", None) or text)   # phase 49: a line at a minor echoes only as the gate allowed it
        if (refused := SAFE.canon_events(self, out.events, request_id, out.responses)) is not None:   # phase 49: never staged
            return refused
        if (refused := SAFE.echo_gate(self, out.pc_action, request_id, out.responses)) is not None:   # phase 49: never shown
            return refused
        _fault("prescreened", self)                         # boundary 4
        if getattr(w, "provider_failed", False):          # a failed referee call counts toward the breaker too
            self._breaker_record(True)
        t_resolved = time.perf_counter()
        if on_echo:
            try:
                on_echo(SAFE.screen_shown(self, out.pc_action), out.pc_speech)   # phase 49: the shown-text door
            except Exception:                              # a client callback never breaks a turn
                pass
        if out.referee:                                   # a truth-seeing referee wrote these beats: firewall them
            secrets = KN.secret_words(self.state)
            from .referee import referee_gate            # priority 3: every claim the PC may not be shown, not only secrets
            out.referee["sanitized"] = KN.sanitize_beats(out.beats, secrets, KN.known_secrets(self.memory.db, self.state, self.pc, w.now),
                                                         {e["name"] for e in self.state["entities"].values()},
                                                         gate=referee_gate(w, KN.taught(out.events, self.pc)))

        turn = self.store.last_turn() + 1
        base_seq = self.state["seq"] if review is None else review["base_seq"]   # a review commits on the head it supersedes
        note = ""
        self._authority, self._authority_open = [], False   # ledger rows of this turn's action(s) (AGN7)
        self._intent2 = None                              # the second action's reading, when one ran (a review compares it too)
        self._checked: set[int] = set()                   # events already authority-checked with their own action's verb
        self._engine, self._ctx = {}, {}                  # their explicit authority, re-checked over the whole batch at the end
        self._turn_meta: dict = {}                         # meta the turn's steps write: committed with the turn, never before
        try:
            staged, events = self.stage(out, turn, auth=self._auth)
            if len(parts) > 2 and out.verb == "wait" and getattr(I.parse(parts[1], self.scope(self.world(staged))), "verb", "") == "wait":
                note = "Not yet done: " + ", then ".join(parts[1:]) + ". Send it as your next action."   # two waits are never chained in one turn
            elif len(parts) > 1:
                staged, events, out, note = self.second_action(parts[1], staged, events, out, turn)
                if len(parts) > 2:                         # a third deed is never dropped in silence
                    note = " ".join(x for x in [note, "Not yet done: " + "; ".join(parts[2:]) + ". Send it as your next action."] if x)
            staged, events = self.world_step(staged, events, out, turn)
            staged, events = self._optional("customs", self.customs, staged, events, out, parsed, turn, out=out)
            staged, events = self._optional("peoples", lambda s, e, o, t: PEOP.step(self, s, e, o, t), staged, events, out, turn, out=out)
            staged, events = self._optional("conditions", self.conditions, staged, events, out, turn, out=out)
            if getattr(out, "sun_owed", None):            # sun the hp floor blocked before a heal gave hp back: charged now, wounded
                def _owed(s, e):
                    n = len(e)
                    s, e = PEOP.owed_sun(self, s, e, out, turn)
                    return self.wounds(s, e, turn, [x for x in e[n:] if x["kind"] == "damage"])
                staged, events = self._optional("peoples", _owed, staged, events, out=out)
            t_before_surv = staged["clock"]
            staged, events = self._optional("survival", lambda st, ev: SURV.step(self, st, ev, out, turn), staged, events, out=out)
            if staged["clock"] > t_before_surv:           # a forced sleep or a collapse added hours: the peoples clock runs over them too
                def _tail(s, e):                           # its sun or moon damage is wounded as the conditions step wounds the rest
                    n = len(e)
                    s, e = PEOP.tail(self, s, e, out, turn, t_before_surv)
                    s, e = self.wounds(s, e, turn, [x for x in e[n:] if x["kind"] == "damage"])
                    return self.heal_due(s, e, turn)      # deadlines crossed in the added hours heal now (no rest effect twice)
                staged, events = self._optional("peoples", _tail, staged, events, out=out)
            grown = PROG.rank_ups(self.state["entities"][self.pc], staged["entities"][self.pc])
            note = " ".join(x for x in [note, *grown, SURV.note(out)] if x)     # growth and the body's stages are told plainly, once
            if season:                                    # "while you were away" (phase 41)
                away = LIFE.summary(self.state, staged, self.pc)
                note = " ".join(x for x in [note, "While you rested: " + "; ".join(away) + "." if away else "A quiet season passes."] if x)
            staged, events, heir, fate = self.pc_fate(staged, events, out, turn)
            if fate:
                note = " ".join(x for x in [note, fate] if x)
            if (refused := SAFE.canon_events(self, events, request_id, out.responses, pc_only=True)) is not None:
                return refused                              # phase 49: nothing the world step added may cross a line by the PC's hand
        except SAFE.CommitRefused:
            raise                                           # a policy refusal inside any step: answered by play() as a refused commit
        except (project.ProjectError, ValueError) as e:
            if isinstance(e, AGN.Unauthorised):
                self._log_rejection(request_id, text, e.rows)
            if cancel:                                      # judged impossible: the other input still cancels, as before
                self._drop_pending()
            self.store.fail_request(request_id, f"stage: {e}")
            self._bill_failed(request_id, out.responses)
            if isinstance(e, SURV.RoadRefused):              # a road action that would reach the town left behind
                j = SURV.journey(SURV.record(self.state, self.pc)) or {}
                origin = self.state["entities"].get(j.get("origin", ""), {}).get("name", "the town")
                return TurnResult("clarify", SURV.ROAD_REFUSED_TEXT.format(origin=origin))
            return TurnResult("error", "That cannot happen right now.")
        problems = CON.check_state(staged, events) + AGN.authorised([e for e in events if e["seq"] not in self._checked], self.pc, out.verb, out.pc_said,
                                                                 set(out.consent))
        if problems:                                        # fail closed: nothing unlawful is ever committed
            if cancel:
                self._drop_pending()
            self.store.fail_request(request_id, "invariant: " + "; ".join(problems)[:300])
            self._bill_failed(request_id, out.responses)
            return TurnResult("error", "That cannot happen right now.")
        n_checked = len(events)
        _fault("resolved", self)                            # boundary 5: the complete pure resolution is staged

        out.tension = max(out.tension, AFF.tension(staged, [p["id"] for p in self.world(staged).present()], self.pc, staged["clock"]))
        recent = self.mark_engaged(parsed)
        pace = PACE.plan(lane=out.lane, verb=out.verb, family=(out.referee or {}).get("family"), far=out.verb == "move" and out.minutes > 60,
                         minutes=sum(e["t_end"] - e["t_start"] for e in events), novelty=out.novelty, tension=out.tension,
                         player_words=len(P.words(text)), recent=recent, open_due=PACE.open_due_count(staged, self.pc, staged["clock"]),
                         preference=self.store.get_meta("pace"), weight=self.significance(out, staged, events),
                         acts=[b.speech.get("act", "") for b in out.beats if b.speech])
        SC.after_plan(self, pace, recent, out, turn)       # phase 50: the same ending type does not run on through hooks
        hook = OPP.choose(self.world(staged), recent, pace.hook_allowed)
        stop_before = ""
        if hook is not None:                             # woven into the stop beat so scene order and the stop hold
            stop = next(b for b in out.beats if b.id == out.stop)
            stop_before = f"{stop.fact} {stop.plain}"
            stop.fact += f"; optionally, if it fits naturally: {hook.fact}"
            stop.plain = f"{stop.plain} {hook.plain}"
        contract = self.contract(out, parsed, staged, text, pace, events)
        contract.discretion = DISC.topic_of(self, out, events, text)     # phase 48: what this scene may not depict
        from . import personality as PER
        given = self.given_text(contract)
        speaking = [p for p in contract.present if any(b.get("speaker") == p for b in contract.beats)]   # worn phrases of someone who
        contract.avoid = V.hints(recent, speaking + ["narration"],                                        # says nothing this turn buy nothing
                                 {p: PER.signature(staged["entities"][p], self.seed) for p in speaking},
                                 exempt_text=given, place=staged["entities"][self.pc]["loc"]).to_dict()
        if contract.lane != "reflex":                    # the speaker's last words may end a spoken stop (LIT-07)
            stop_b = next((b for b in contract.beats if b["id"] == contract.stop), {})
            contract.end_on = SC.end_on(self, pace, recent, f"{self.seed}:{turn}", acts=[(b.get("speech") or {}).get("act") for b in contract.beats],
                                       speech_stop=bool(stop_b.get("speaker") and stop_b.get("speech") and not stop_before))[1]
        if getattr(self, "require_local", False) and contract.lane != "reflex":   # account ledger, allowance used up: only a
            self.store.fail_request(request_id, "refused: ai_required")       # turn the engine narrates itself may commit
            return TurnResult("limit", AI_REQUIRED_TEXT)
        t_narrate = time.perf_counter()
        contract.model, routed = COST.route(self.config, month, contract.lane, contract.model, LANE_MODEL["express"])
        # P1-4: the contract disagrees with its own post-turn snapshot (sheet, present, location card, arrival list): a scene
        # narrated from it would contradict the state, so no model is asked and the turn takes the scene written from its beats
        snap_bad = list(getattr(self, "snapshot_problems", None) or []) if provider is not None and contract.lane != "reflex" else []
        result = N.hold_to_plan(contract, N.narrate(contract, provider or self.provider, allow_model=provider is not None and not snap_bad))
        result = SAFE.screen_result(self, contract, result)   # phase 49: a sentence crossing an absolute line is dropped
        if snap_bad:
            result.findings.append(P.Finding(N.SNAPSHOT_FINDING, "block", None, "; ".join(snap_bad)[:160]))
            result.failure = "invalid"
        self._paid = out.responses + result.responses
        t_narrated = time.perf_counter()
        _fault("narrated", self)                            # boundary 9
        if provider is not None and contract.lane != "reflex" and not snap_bad:
            self._breaker_record(any(f.kind == "provider_error" for f in result.findings))
        # W1-NA: no model scene (an outage, an open breaker, a refusal, empty answers), no turn: the template floor of a
        # model-lane scene is never committed; an exhausted ladder ("invalid") takes the P1-4 fallback below instead. A game built with no narrator at all (provider None: the offline evaluation twin) has the template as
        # its configured narrator, so nothing failed there.
        result = DISC.bridge(contract, result, DISC.resolved_topic(self, out, events)) or result   # phase 48: only a turn whose
        # resolved outcome or events fall under a discretion topic is a cut when the model declines; never its words alone
        if result.failure in N.FALLBACK_FAILURES:          # P1-4: the ladder ran out on a rule, not on the provider: the turn
            result = SAFE.screen_result(self, contract, N.hold_to_plan(contract, N.event_fallback(contract, result)))   # commits as
            # staged, its scene written from the beats (no model word), held to the plan and to the absolute lines like any scene
        if result.failure and not (self.provider is None and result.failure == "unavailable"):
            return self._narration_failed(request_id, result.failure, out.responses + result.responses,
                                          sorted({f.kind for f in result.findings if f.severity == "block"}))
        self._speech_canon = N.canon_speech(contract, result.segments)     # AG-2: the words each planned line records
        staged, events = self.record_speech(staged, events, out, result.segments, turn)
        if len(events) > n_checked:                        # provoking words an NPC just said, now recorded: the temper check (peoples)
            res = self._optional("peoples", lambda s, e: PEOP.speech_step(self, s, e, turn), staged, events)
            staged, events = res[0], res[1]
            if len(res) > 2 and res[2]:
                note = " ".join(x for x in [note, res[2]] if x)
        staged, events = self.record_details(staged, events, result.segments, contract, turn, asked=text)
        staged, events = self.bond(staged, events, turn)
        staged, events = self.adapt(staged, events, turn)
        late = events[n_checked:]                          # what narration added (speech, details, bonds) is checked too
        problems = CON.check_state(staged, late) + AGN.authorised([e for e in late if e["seq"] not in self._checked], self.pc, out.verb,
                                                                 out.pc_said, set(out.consent))
        if problems:
            self.store.fail_request(request_id, "invariant (after narration): " + "; ".join(problems)[:300])
            self._bill_failed(request_id, out.responses + result.responses)
            return TurnResult("error", "That cannot happen right now.")
        usage = N.usage_rows(out.responses + result.responses)
        cost = sum(u["cost_usd"] for u in usage)
        focus = self._focus(staged, result.segments, parsed.targets)
        model_ms = sum(r.latency_ms for r in out.responses + result.responses)
        ms = lambda a, b: round((b - a) * 1000, 1)  # noqa: E731
        timings = {"resolve": ms(t_play, t_resolved), "stage": ms(t_resolved, t_narrate), "narrate": ms(t_narrate, t_narrated),
                   "model": model_ms, "total": ms(t_play, time.perf_counter())}
        timings["engine"] = round(max(0.0, timings["total"] - model_ms), 1)
        meta = {"routed": routed, "timings": timings, "presentation_version": N.presentation_version(), "lane": contract.lane, "scene_type": pace.scene_type,
                "tension": round(out.tension, 3), "pace": pace.to_dict(), "path": result.path, "word_target": contract.word_target,
                "words": PRES.baseline_words(result, contract), "senses": P.senses_used(P.narration_text(result.segments)), "focus": focus,
                "hooks": [{"key": hook.key, "motif": hook.motif, "via": hook.via}] if hook and self.hook_shown(hook, stop_before, result, contract) else [],
                "offered": [{"key": hook.key, "motif": hook.motif, "via": hook.via}] if hook else [],    # shown or not: cooldowns apply (LIT-01)
                "intent": parsed.to_dict(), **({"intent2": self._intent2} if getattr(self, "_intent2", None) else {}), "verb": out.verb, "unresolved": out.unresolved, "referee": out.referee, "cost_usd": round(cost, 8),
                "fp": V.features(result.segments, result.text, {b["id"]: b.get("speaker", "") for b in contract.beats}, given,
                                 staged["entities"][self.pc]["loc"]),
                "context": contract.context, "weight": pace.weight,
                "interpretation": self._interp.to_dict(),         # the reading the engine acted on (not canon; R7 contract)
                **({"utterance": self._utterance} if getattr(self, "_utterance", None) else {}),   # phase 64: delivery, grounding, hypotheses (presentation only)
                "authority": [r.to_dict() for r in self._authority + AGN.ledger(
                    [e for e in events if e["id"] not in {r.event_id for r in self._authority}], self.pc, {"source": "world"})],
                **({"display": result.display} if result.display is not None else {}),     # U1: what the player read; the scene text stays canonical
                **DISC.meta(out, contract, result),                                       # phase 48: `discretion: <topic>` marks a cut
                **({"narration_fallback": fb} if (fb := N.fallback_meta(result)) else {}),   # P1-4: the scene was written from the beats
                "findings": [f.to_dict() for f in result.findings], "final_findings": [f.to_dict() for f in result.final_findings], "model": contract.model if result.responses else None,
                "contract": {"beats": contract.beats, "stop": contract.stop}}
        SC.finish(self, meta)                              # phase 50: ending type and skip span ride in the scene's metadata
        if review is not None:
            meta["review"] = RV.scene_meta(self)          # what this turn replaced, and why (the superseded scene stays in the log)
        limit_notice = turn >= TURN_NOTICE_AT and not self.store.get_meta("turn_limit_notice")     # P4: shown once, stored with the turn
        if limit_notice:
            note = " ".join(x for x in [note, TURN_NOTICE] if x)
        shown = result.shown + (f"\n\n({note})" if note else "")
        response = TurnResult("turn", RV.response_text(self, shown) if review is not None else shown, turn, contract.lane, result.path, cost,
                              [f.to_dict() for f in result.findings if f.severity != "auto"])
        premium = contract.lane == "deliberate" and contract.model != LANE_MODEL["express"] \
            and any(r.model == contract.model for r in result.responses)       # only when that model actually answered
        meta_updates = {"last_contract": {"turn": turn, "contract": asdict(contract)},
                        **(RV.commit_meta(self) if review is not None else {}),
                        **({"pc_id": heir} if heir else {}), **({"pending_confirm": None, "pending_proposal": None} if confirmed or done or cancel else {}),
                        **({"turn_limit_notice": turn} if limit_notice else {}), **self._turn_meta,
                        **({"safety_window": SAFE.window_with(self, self._safety_entry)} if self._safety_entry else {})}
        # the final boundary: ONE sealed value (the complete batch, the state it leads to, the meta that commits with it) goes
        # through ONE authorisation immediately before the commit; the commit verifies the digest of what it writes
        if review is not None:                             # the supersession and its replacement: one batch, one commit
            events = [review["marker"]] + events
        self._draft = {"events": events, "state": staged, "meta": meta_updates}
        _fault("sealing", self)                             # test seam: the batch is complete, nothing has sealed it yet
        events, staged = self._draft["events"], self._draft["state"]
        sealed = OUT.seal(request_id=request_id, turn=turn, base_seq=base_seq, head_hash=self.store.get_meta("head_hash", chain.GENESIS),
                          events=events, state=staged, meta_updates=meta_updates, mode="turn",
                          default_ctx=(out.verb, out.pc_said, set(out.consent)), ctx_by_seq=self._ctx, engine_by_seq=self._engine,
                          verdict=getattr(self, "_choke_vid", None) or "")
        try:
            approval = OUT.authorise_outcome(self, sealed)
        except OUT.OutcomeRefused as e:                     # fail closed: nothing of this turn is visible anywhere
            if cancel:
                self._drop_pending()
            self.store.fail_request(request_id, "outcome: " + "; ".join(e.problems)[:300])
            self._bill_failed(request_id, out.responses + result.responses)
            return TurnResult("error", "That cannot happen right now.")
        _fault("authorised", self)                          # boundary 6: approved, not yet in the transaction
        try:                                               # the billing meter counts the turn in the commit's own transaction
            self.store.commit_turn(request_id=request_id, turn=turn, base_seq=base_seq, events=events,
                                   scene_text=result.text, segments=[s.to_dict() for s in result.segments],
                                   scene_meta=meta, usage=usage, response=response.to_dict(), meta_updates=meta_updates,
                                   meter={"now": self.now_fn(), "lane": contract.lane, "premium": premium,
                                          **({"turn": False} if review is not None and review["free"] else {})}, approval=approval)
        except Conflict as e:
            self.store.fail_request(request_id, f"base_moved: {e}")    # never overwrites a committed request
            self._bill_failed(request_id, out.responses + result.responses)
            self._reload()
            if self.store.request_state(request_id) == "committed":    # a peer committed this very request: answer with it
                return self.play(text, request_id)
            return TurnResult("error", "The world moved on while you acted; please try again.")
        self._safety_entry = None                          # committed with the turn
        if review is not None:
            review["done"] = True                          # the supersession and its replacement are canon
        _fault("committed", self)                           # boundary 8: committed, the response not yet returned
        jobs_before = len(self.state.get("jobs", []))
        self.state = staged
        # a checkpoint costs time in proportion to the state, so they grow sparser as history grows: the cost per
        # turn stays flat and a reopen replays at most 1/checkpoint_fraction of the history
        every = max(SCALE.SC["checkpoint_every_events"], staged["seq"] // SCALE.SC["checkpoint_fraction"])
        if staged["seq"] - self.store.checkpoint_seq() >= every:
            try:
                self.store.put_checkpoint(staged, SCALE.SC["checkpoints_kept"], SCALE.SC.get("checkpoint_ladder", 0))
            except Exception:                              # a checkpoint is an optimisation; failing one never fails a turn
                pass
        if review is not None:
            RV.finish(self, response.text)                 # in review mode no longer: the game stands on the new head
            self.memory.after_commit(RV.void_triples(self) + self._triples)
        else:
            self.memory.after_commit(self._triples)
        self.process_jobs(jobs_before)
        if heir:                                           # play goes on as the heir (phase 41; pc_id was written with the turn)
            self.pc = heir
        response.receipt = self.store.receipt(request_id)
        return response

    def pc_fate(self, staged, events, out, turn):
        """The PC at 0 hp after a confirmed risk in standard mortality dies; their heir takes up the story."""
        pc = staged["entities"][self.pc]
        if (pc.get("hp") is None or pc["hp"] > 0) or pc.get("status", "alive") != "alive":
            return staged, events, None, ""
        props, text = LIFE.heir_events(staged, self.pc, self.seed, staged["clock"], self.store.get_world("world", {}).get("culture", "harrow"),
                                       repayments=lambda frm, to: self._repayments(frm, to, events))   # D1: the estate pays first
        heir = next(p["payload"]["entity"]["id"] for p in props if p["kind"] == "create_entity")
        staged, events = self._apply_world(staged, events, props, turn)
        return staged, events, heir, text

    def _apply_world(self, staged, events, props, turn, at=None, authority="death"):
        """Apply proposals nobody willed (what a death leaves), each marked authority-checked, at `at` (default now). Each
        carries an explicit engine authority (`authority`, outcome.ENGINE_KINDS), which the final authorisation validates."""
        at = staged["clock"] if at is None else at
        for p in props:
            staged, e = self._raw(staged, p["kind"], p["payload"], at, at, turn,
                                  parts=[(x["id"], x["role"]) for x in p["participants"]],
                                  changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                                  loc=p.get("location_id"), summary=p["summary"], vis=p["visibility"], salience=p.get("salience", 0))
            events.append(e)
            self._checked.add(e["seq"])                    # nothing here is willed by anyone: it is what death leaves
            self._engine[e["seq"]] = authority
        return staged, events

    def estates(self, staged, events, turn, at=None):
        """D1: the estate of everyone who died with business still open (a debt or fine of theirs, a debt owed to them, an
        errand or a promise) is settled now, before deadlines are judged (consequences): creditors paid first, debts owed
        to the dead passed to the executor, the rest closed as a fact of the death. Read from canon, so it is idempotent
        and also settles deaths recorded before D1. Each estate applies whole or not at all. A far town's sync settles
        the estates of its dead at the time it was synced to (`at`, D2 stage 1), before the deadline that touched it."""
        at = staged["clock"] if at is None else at
        for dead in LIFE.estates_open(staged):
            props, _ = LIFE.estate_events(staged, dead, at, repayments=lambda frm, to: self._repayments(frm, to, events),
                                          region=self.region)
            start, n_ev, n_tr, checked = staged, len(events), len(self._triples), set(self._checked)
            try:
                staged, events = self._apply_world(staged, events, props, turn, at, "estate")
            except project.ProjectError as ex:
                staged, self._checked = start, checked
                self._engine = {k: v for k, v in self._engine.items() if k in checked}
                self._ctx = {k: v for k, v in self._ctx.items() if k in checked}
                del events[n_ev:]
                del self._triples[n_tr:]
                self._incident("world-step:estates", ex)
        return staged, events

    def process_jobs(self, since: int) -> None:
        """Dependency scans queued by corrections (phase 11): record what followed from the corrected fact."""
        new = self.state.get("jobs", [])[since:]
        if not new:
            return
        impacts = self.store.get_meta("correction_impacts", [])
        for j in new:
            if j.get("kind") == "dependency_scan":
                target = self.memory.db.execute("SELECT cause FROM cause WHERE effect=? AND via='corrects'", (j["seq"],)).fetchone()
                deps = CAU.impact_of_correction(self.memory.db, target[0]) if target else []
                impacts.append({"correction_seq": j["seq"], "corrected_seq": target[0] if target else None, "dependents": deps[:50]})
        with self.store.tx() as db:
            self.store.set_meta("correction_impacts", impacts[-200:], db)

    def _free(self, request_id: str, r: TurnResult) -> TurnResult:
        if self._review is not None and not self._review["done"]:
            r = RV.decorate(self, r)                        # a question inside a review says it is about the redo
        paid, self._interp_paid = list(getattr(self, "_interp_paid", None) or []), []
        if not paid:
            self.store.finish_free(request_id, r.to_dict())
            return r
        with self.store.tx() as db:                         # a question the model reader helped ask: its call is billed with the answer
            self.store.record_usage_only(request_id, N.usage_rows(paid), meter={"now": self.now_fn(), "lane": "interpret"}, db=db)
            self.store.finish_free(request_id, r.to_dict(), db)
        self._paid = [x for x in getattr(self, "_paid", []) if all(x is not y for y in paid)]
        return r

    def _take_reader_paid(self) -> None:
        """Move the model reader's paid responses (first run of this request id only; a replay pays nothing) to this turn."""
        if self._rec is not None and self._rec.paid:
            got, self._rec.paid = list(self._rec.paid), []
            self._interp_paid = list(getattr(self, "_interp_paid", None) or []) + got
            self._paid = list(self._paid) + got

    def bill_side_call(self, resp, purpose: str) -> None:
        """A paid model call made beside a turn (the CLI's rephrase of a line the game could not tell): recorded and metered
        once, whether or not a turn follows it, so it never bypasses the spending controls."""
        if resp is not None:
            self.store.record_usage_only(f"{purpose}:{uuid.uuid4()}", N.usage_rows([resp], [purpose]),
                                         meter={"now": self.now_fn(), "lane": "interpret"})

    def _bill_reader(self, request_id: str) -> None:
        """The model reader's calls of a turn that ended without billing them (a refusal after the reading): recorded and
        metered as the reading's own usage, once."""
        paid, self._interp_paid = list(getattr(self, "_interp_paid", None) or []), []
        if paid:
            self.store.record_usage_only(request_id, N.usage_rows(paid), meter={"now": self.now_fn(), "lane": "interpret"})

    def _refuse(self, request_id: str, r: TurnResult) -> TurnResult:
        """A transient refusal (rate or allowance) is not stored as the request's answer: the same request can run later."""
        self.store.fail_request(request_id, f"refused: {r.kind}")
        return r

    def _narration_failed(self, request_id: str, why: str, responses: list, blocks=()) -> TurnResult:
        """W1-NA: the turn needed the narrator and has no scene, so it commits nothing. Everything it built (events, scene,
        meta, the cancel of a pending question) stays in memory and is dropped; canon, index, meter and Game state are as
        they were. One transaction records the request as failed (free; the same request id can be sent again) and the
        model calls already paid for, as the operator's cost: they are not counted in the campaign's billing meter, so a
        provider's failure never uses the player's allowance or safety cap. A retry is the same turn slot, so it meets the
        same dice (referee.roll is a function of seed and turn number)."""
        usage = N.usage_rows(responses)
        with self.store.tx() as db:
            if usage:
                self.store.record_usage_only(request_id, usage, db=db)
            self.store.fail_request(request_id, f"narration: {why}" + (f" ({', '.join(blocks)})"[:300] if blocks else ""), db=db)
        return TurnResult("error", NARRATOR_DOWN_TEXT if why in ("unavailable", "provider_error") else NARRATION_FAILED_TEXT)

    def _bill_failed(self, request_id: str, responses: list) -> None:
        """Model calls made for a turn that then failed were still paid for: record them and count their tokens."""
        usage = N.usage_rows(responses)
        if not usage:
            return
        try:
            self.store.record_usage_only(request_id, usage, meter={"now": self.now_fn(), "lane": "failed"})
        except Exception as e:                             # billing data never blocks the failure path
            self._incident(request_id, e)

    def _optional(self, name: str, fn, staged: dict, events: list[dict], *args, out=None):
        """Run a world step that the player's action does not depend on. If it raises, the step is skipped for this
        turn (and kept as an incident) instead of failing every retry of the same deterministic turn."""
        n_ev, n_tr, checked = len(events), len(self._triples), set(self._checked)
        engine, ctx = dict(self._engine), dict(self._ctx)
        beats, stop = (list(out.beats), out.stop) if out is not None else (None, None)
        try:
            return fn(staged, events, *args)
        except (SAFE.SafetyRefused, AGN.Unauthorised, OUT.OutcomeRefused):
            raise                                           # a policy refusal is never contained: the turn fails closed, whole
        except Exception as e:                              # noqa: BLE001 - containment is the point
            del events[n_ev:]
            del self._triples[n_tr:]
            self._checked = checked
            self._engine, self._ctx = engine, ctx
            if out is not None:
                out.beats[:], out.stop = beats, stop
            self._incident(f"world-step:{name}", e)
            return staged, events

    def stage(self, out: M.Outcome, turn: int, auth: dict | None = None) -> tuple[dict, list[dict]]:
        """Apply the action's proposed events. With `auth` (the turn's authorisation context), every event that touches
        the PC must have an authoriser in the ledger, or nothing is staged (AGN.Unauthorised)."""
        self._triples = []
        state = self.state
        cursor = state["clock"]
        rv = project.rules_version()
        recorded = self.now_fn()
        events = []
        deals: dict[str, str] = {}                    # `_deal` token -> code of the first leg of a sale staged in this action
        if getattr(self, "_road_turn", None) is None:     # on the road when the turn begins and still when the first action ends
            self._road_turn = bool(SURV.active(self) and SURV.on_road(state, self.pc) and SURV.away(self, out))
        road = self._road_turn                            # a road action reaches only the PC and what they carry
        for prop in self._with_attempts(out, state):
            if road:
                SURV.road_guard(state, self.pc, prop)
                prop = SURV.road_where(state, self.pc, prop)
            if "_debt" in prop or "_promise" in prop:    # obligations created by a decision (phase 14)
                n = 1 + max([int(k.split("-")[1]) for k in state["open_items"]] or [0])
                if "_debt" in prop:
                    lender, amount, due = prop["_debt"]
                    payload = {"id": f"OI-{n:06d}", "holder": self.pc, "counterparty": lender,
                               "wording": f"Repay {amount} copper to {state['entities'][lender]['name']}.", "due_t": due}
                    parts = [(self.pc, "target"), (lender, "actor")]
                else:
                    holder, cp, wording, *due = prop["_promise"]
                    payload = {"id": f"OI-{n:06d}", "holder": holder, "counterparty": cp, "wording": wording}
                    if due and due[0] is not None:
                        payload["due_t"] = due[0]
                    parts = [(holder, "actor"), (cp, "target")]
                prop = M.ev("promise", payload, participants=parts, summary="an obligation is made", loc=state["entities"][self.pc]["loc"], salience=2)
            if "_relate" in prop:                       # relationship change: it cites the deed that caused it (MEM7-08)
                npc, axis, delta = prop["_relate"]
                if REL.capped(state, npc, self.pc, axis, delta, cursor):
                    continue                                 # goodwill cannot be farmed by repeating a kindness
                code = self._relate_cause(state, events, npc)
                if code is None:
                    continue                                 # no deed of this action to cite: no unexplained change of heart
                prop = M.ev("relate", {"a": npc, "b": self.pc, "axis": axis, "delta": delta, "reason_code": code},
                            participants=[(npc, "actor"), (self.pc, "target")], summary=f"{axis} shifts", loc=state["entities"][self.pc]["loc"])
            seq = state["seq"] + 1
            if events and "causes" not in prop:           # within one action, later events follow from the first
                prop["causes"] = [root_code]
            deal, first_leg = prop.get("_deal"), False
            if deal in deals:                             # the second leg of a sale cites the first (provenance, P2)
                prop["causes"] = list(dict.fromkeys(list(prop.get("causes") or []) + [deals.pop(deal)]))
            elif deal is not None:
                first_leg = True
            e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": cursor, "t_end": cursor + prop["minutes"],
                 "kind": prop["kind"], "participants": prop["participants"], "changes": prop["changes"],
                 "visibility": prop["visibility"], "rules_version": rv, "semantics": project.SEMANTICS, "recorded_at": recorded,
                 "summary": prop["summary"], "salience": prop["salience"], "payload": prop["payload"]}
            for k in ("location_id", "anchor", "causes"):
                if k in prop:
                    e[k] = prop[k]
            errors = chain.event_errors(e)
            if errors:
                raise ValueError(f"schema: {errors[0].message}")
            after = project.apply(state, e)
            self._triples.append((state, after, e))
            state = after
            if not events:
                root_code = state["events"][-1]["code"]
            if first_leg:
                deals[deal] = state["events"][-1]["code"]
            if prop.get("_engine") in OUT.ENGINE_KINDS:     # the world acting, not the player willing (an encounter on the road):
                self._engine[e["seq"]] = prop["_engine"]    # held to its engine kinds by the outcome check, not the action's ledger
            events.append(e)
            cursor = e["t_end"]
        if auth is not None:
            own = {k for k, x in self.state["entities"].items() if x.get("type") == "item" and x.get("owner") == self.pc}
            rows = AGN.ledger([e for e in events if e["seq"] not in self._engine], self.pc, {**auth, "own_items": own})   # restitution: the PC's own things only (XS-06)
            bad = AGN.violations(rows)
            if bad:
                raise AGN.Unauthorised(bad)
            self._authority = (getattr(self, "_authority", []) + rows) if getattr(self, "_authority_open", False) else rows
            self._authority_open = True
        return state, events

    def _with_attempts(self, out: M.Outcome, state: dict) -> list[dict]:
        """The action's proposals, with a typed `attempt` event (MEM7-07) before the first relationship change a harmful
        or taking attempt causes in its target (rules/memory.json attempt): the target is a participant of the act
        itself, so a failed theft or a blow that missed is something they perceived and remember, and the grudge it
        leaves cites it. A covert success (the victim noticed nothing) proposes no relationship change, so no attempt."""
        AT = MEM.MR["attempt"]
        ref = getattr(out, "referee", None) or {}
        verb = ref.get("family") or getattr(out, "verb", "")   # a refereed act is verb "attempt" with its family (steal, fight)
        if verb not in AT["verbs"]:
            return list(out.events)
        roll = next((p for p in out.events if p.get("kind") == "roll"), None)
        band = ref.get("band") or (roll or {}).get("payload", {}).get("band") or ("success" if out.success else "failure")
        band = band if band in ("success", "partial", "failure") else ("success" if out.success else "failure")
        props, done = [], set()
        for p in out.events:
            npc = (p.get("_relate") or (None,))[0]
            if npc and npc not in done and state["entities"].get(npc, {}).get("type") in ("npc", "pc"):
                done.add(npc)
                name = state["entities"][npc]["name"]
                props.append(M.ev("attempt", {"verb": verb, "target": npc, "outcome": band},
                                  participants=[(self.pc, "actor"), (npc, "target")], loc=state["entities"][self.pc]["loc"],
                                  summary=AT["summary"][verb][band].format(name=name), salience=AT["salience"]))
            props.append(p)
        return props

    def _relate_cause(self, state: dict, events: list[dict], npc: str) -> str | None:
        """The code of the event a relationship change in `npc` cites (MEM7-08): the attempt on them in this action, else
        the newest event of this action they took part in that is not bookkeeping, else the action's first event. Never
        merely the last event staged (a time_pass is no reason), and nothing when the action staged nothing."""
        if not events:
            return None
        skip = set(RCL.RC["skip_kinds"])
        mine = [e for e in events if any(p["id"] == npc and p["role"] in ("actor", "target", "witness") for p in e["participants"])]
        pick = next((e for e in reversed(mine) if e["kind"] == "attempt"), None) or next((e for e in reversed(mine) if e["kind"] not in skip), None) \
            or events[0]
        return next((a["code"] for a in reversed(state["events"]) if a["seq"] == pick["seq"]), None)

    def road_turn(self, staged: dict) -> bool:
        """The PC is out on the road for this whole turn (its first stage decides; before it, the saved journey)."""
        rt = getattr(self, "_road_turn", None)
        return rt if rt is not None else SURV.on_road(staged, self.pc)

    def _raw(self, staged: dict, kind: str, payload: dict, t0: int, t1: int, turn: int, parts=(), changes=(), loc=None,
             summary="", vis="local", causes=None, salience=0) -> tuple[dict, dict]:
        if kind != "move" and any(i == self.pc for i, _r in parts) and self.road_turn(staged) and \
                (loc is None or loc == staged["entities"][self.pc].get("loc")):   # the PC out on the road: it happened at the
            w_ = SURV.road_where(staged, self.pc, {"visibility": vis, "location_id": loc})   # roadside, not in the town left
            vis, loc = w_["visibility"], w_.get("location_id")
        seq = staged["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": t0, "t_end": t1, "kind": kind,
             "participants": [{"id": i, "role": r} for i, r in parts],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes], "visibility": vis,
             **project.stamp(), "recorded_at": self.now_fn(), "summary": summary[:160],
             "salience": salience, "payload": payload}
        if loc:
            e["location_id"] = loc
        if causes:
            e["causes"] = causes
        after = project.apply(staged, e)
        self._triples.append((staged, after, e))
        return after, e

    def world_step(self, staged: dict, events: list[dict], out: M.Outcome, turn: int):
        """Off-screen life between the start and end of this turn (phase 16). Arrivals and departures at the PC's
        location become beats, and the scene stops on the newest one, because it is a fresh situation.

        Causal S2 fix (review finding 4): the PC's town lives its days before justice opens this turn's cases, so a patrol
        a case opened this turn begins on a day already lived without it. When that happens the world step is taken
        again from the same start with the town's days cut at the patrol's first day, and the days after it are lived
        once justice has opened the case, as a run of shorter waits would live them. This only happens on such a turn."""
        n_ev, n_tr, checked = len(events), len(self._triples), set(self._checked)
        engine, ctx = dict(self._engine), dict(self._ctx)
        saved = {k: (list(v) if isinstance(v, list) else v) for k, v in vars(out).items()}
        self._off_cap = None
        try:
            while True:
                after, events = self.world_events(staged, events, out, turn)
                cap = self._patrol_cap(after)
                if cap is None:
                    return after, events
                del events[n_ev:]
                del self._triples[n_tr:]
                self._checked, self._engine, self._ctx = set(checked), dict(engine), dict(ctx)
                vars(out).clear()
                vars(out).update({k: (list(v) if isinstance(v, list) else v) for k, v in saved.items()})
                self._off_cap = cap
        finally:
            self._off_cap = None

    def _patrol_cap(self, staged: dict) -> dict | None:
        """The day to cut the PC's town's off-screen days at (see world_step), or None: a patrol for an unnamed culprit
        that this turn's justice step started, beginning on a day the town has already lived through this turn. A day
        `d` of the advance lives the calendar day before it, so the days up to the patrol's own day are kept."""
        seen = getattr(self, "_off_seen", None)
        if not seen:
            return None
        new = [a for a, b in WATCH.patrol_windows(staged, seen["town"]) if (a, b) not in seen["patrols"]]
        day = min((cal.day(a) for a in new), default=None)
        if day is None or day >= seen["to"]:
            return None
        return {"town": seen["town"], "day": day}

    def _rest_of_days(self, staged: dict, events: list[dict], turn: int):
        """The PC's town's days after a cut (world_step), lived once the case and its patrol exist; their news becomes
        talk at the turn's end, as world_life makes it, and the estates of anyone who died are settled."""
        self._off_cap = None
        n = len(events)
        staged, events = self.offscreen(staged, events, turn)
        staged, events = self._talk(staged, events, turn, self._news, staged["clock"])
        self._news = []
        if any(x["kind"] == "status_change" and x["payload"].get("to") == "dead" for x in events[n:]):
            staged, events = self.estates(staged, events, turn)
        return staged, events

    def world_events(self, staged: dict, events: list[dict], out: M.Outcome, turn: int):
        """The world step's body, taken once or again by world_step."""
        pc_loc = None if SURV.away(self, out) else staged["entities"][self.pc]["loc"]   # on the road nobody comes or goes (phase 47)
        staged, events = self._optional("witness_alive", self.witness_alive, staged, events, turn)   # who is here as the PC acts
        staged, events = self.populate(staged, events, turn)
        staged, events = self._optional("offscreen", self.offscreen, staged, events, turn)
        staged, events = self._optional("estates", self.estates, staged, events, turn)   # D1: before deadlines are judged
        staged, events = self._optional("immersion", self.immersion, staged, events, turn, out, out=out)
        engaged = {p["id"] for e in events if any(q["id"] == self.pc for q in e["participants"]) for p in e["participants"]} | \
            {b.speaker for b in out.beats if b.speaker}             # the PC's company this turn stays to the end of it
        props = AUT.settle(staged, self.region, self.pc, self.state["clock"], staged["clock"], self.seed, engaged=engaged,
                           flags=PEOP.flags_of(self))
        n = len(out.beats)
        # conv2 F9: when the PC itself arrived this turn, everyone who came or went here did so by the time the PC got
        # here (the PC's move fills the turn); the arrival beat, re-rendered from the post-turn snapshot, shows who is
        # there, so they are not also shown walking in. Two people shown by the same label are told apart.
        pc_arrived = any(x["kind"] == "move" and x["payload"].get("entity") == self.pc for x in events)
        shown: dict = {}
        for p in props:
            try:
                if "_relate_npc" in p:
                    a, b, axis, d = p["_relate_npc"]
                    if any(staged["entities"].get(x, {}).get("status", "alive") != "alive" for x in (a, b)):
                        continue                          # gone on their way (or worse) earlier in this batch: no time together
                    staged, meet = self._raw(staged, "time_pass", {"reason": "time together"}, p["at"] - 30, p["at"], turn,
                                             parts=[(a, "actor"), (b, "actor")], loc=p["loc"], summary="two townsfolk spend time together")
                    events.append(meet)
                    code = staged["events"][-1]["code"]
                    for x, y in ((a, b), (b, a)):
                        staged, rel = self._raw(staged, "relate", {"a": x, "b": y, "axis": axis, "delta": d, "reason_code": code},
                                                p["at"], p["at"], turn, parts=[(x, "actor"), (y, "target")], summary=f"{axis} shifts",
                                                vis="private", causes=[code])
                        events.append(rel)
                    continue
                if p["kind"] == "move":                   # D2 stage 1: a walk home ends in that town once it has caught up
                    staged, events = self._touch(staged, events, turn, [p["payload"]["entity"]], p["at"])
                    if staged["entities"][p["payload"]["entity"]].get("status", "alive") != "alive":
                        continue
                staged, e = self._raw(staged, p["kind"], p["payload"], p["at"], p["at"], turn, parts=[(x["id"], x["role"]) for x in p["participants"]],
                                      changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                                      loc=p.get("location_id"), summary=p["summary"], vis=p["visibility"], salience=p.get("salience", 0))
                events.append(e)
            except project.ProjectError:
                continue
            if e["kind"] == "transfer" and e["payload"].get("to") == self.pc and e["payload"].get("from") != self.pc:
                self._engine[e["seq"]] = "autonomy"        # the giver's own act (kindness, a promise kept): never the PC's effect on them
            if e["kind"] == "transfer" and e["payload"].get("to") == self.pc and e["payload"].get("itype"):
                giver = staged["entities"][e["payload"]["from"]]   # soak 2026-11-22: a gift is never put in the PC's pack unseen
                from . import outcomes as OUTC
                name, ini = M.display_name(giver, self.world(staged).met(giver["id"])), OUTC.OC["initiative"]
                q, it = e["payload"]["qty"], e["payload"]["itype"]
                thing = ini["gift_said"].get(it) if q == (2 if it == "arrow" else 1) else None
                thing = thing or f"{q} {it if q == 1 else I._plural(it)}"
                n += 1
                out.beats.append(M.Beat(f"b{n}", "change", f"{name} gives the PC {thing}, unasked", ini["gift_told"].format(npc=M.cap(name), thing=thing),
                                        anchors=[M.short_ref(giver, self.world(staged).met(giver["id"])), giver.get("pronoun", "")]))
                out.stop = f"b{n}"
                continue
            if e["kind"] == "move" and pc_loc in (e["payload"]["from"], e["payload"]["to"]) and e["payload"]["entity"] != self.pc \
                    and not pc_arrived:
                who = staged["entities"][e["payload"]["entity"]]
                name = M.display_name(who, self.world(staged).met(who["id"]))
                arriving = e["payload"]["to"] == pc_loc
                shown[(name, arriving)] = shown.get((name, arriving), 0) + 1
                if arriving and any(f"present: " in (b.fact or "") and name.lower() in b.fact.lower() for b in out.beats):
                    continue                              # the arrival text already lists them as here: not "You see X. X comes in."
                said = M.cap(name) if shown[(name, arriving)] == 1 else "Another " + re.sub(r"^(?:the|a|an)\s+", "", name, flags=re.I)
                n += 1
                out.beats.append(M.Beat(f"b{n}", "change", f"{name} {'arrives' if arriving else 'leaves'}, going about their day",
                                        f"{said} {'comes in' if arriving else 'heads off'}.",
                                        anchors=[M.short_ref(who, self.world(staged).met(who['id'])), who.get("pronoun", "")]))
                out.stop = f"b{n}"
        # RV6-10: someone who walked in during this step is seen now, not on the next turn after the speech plan has
        # already been built from the old belief; idempotent (a retired belief no longer pairs)
        staged, events = self._optional("witness_alive", self.witness_alive, staged, events, turn)
        staged, events = self._optional("world_life", self.world_life, staged, events, turn)
        staged, events = self._optional("justice", self.justice, staged, events, out, turn, out=out)
        if self._off_cap is not None:                   # causal S2 fix: the town's days after a patrol this turn opened
            seen = self._off_seen
            staged, events = self._optional("offscreen", self._rest_of_days, staged, events, turn)
            self._off_seen = seen                        # what the first pass lived through, for _patrol_cap
        staged, events = self._optional("bedside", self.bedside, staged, events, out, turn, out=out)
        staged, events = self._optional("approach", self.approach, staged, events, out, turn, out=out)
        staged, events = self._optional("discretion", DISC.world_step, staged, events, self, out, turn, out=out)   # phase 48
        return staged, events

    def approach(self, staged, events, out, turn: int):
        """Someone here speaks to the PC first (autonomy.approach), on a turn the PC is not already talking: their line is a
        planned speech beat, recorded and held to its plan like any other (AG-2); an errand they raise binds only on a yes."""
        if out.verb not in AUT.AU["approach"]["verbs"] or any(getattr(b, "speech", None) for b in out.beats) \
                or (out.minutes or 0) > AUT.AU["approach"]["max_wait_minutes"]:   # a long skip of time is not hanging about
            return staged, events
        w = self.world(staged)
        if SURV.on_road(staged, self.pc):                   # on the road nobody from the place left behind comes over
            return staged, events
        ap = AUT.approach(w, lambda npc: [u for u in self.store.utterances(npc, self.pc)][-8:])
        if not ap:
            return staged, events
        pl = SP.approach_plan(w, ap["npc"], ap["kind"], turn)
        who = staged["entities"][ap["npc"]]
        ref = M.short_ref(who, w.met(who["id"]))
        n = len(out.beats) + 1
        b = M.Beat(f"b{n}", "npc", f"{M.cap(ref)} comes over and speaks to the PC first, following the speech plan", pl.plain,
                   anchors=[ref, who.get("pronoun", "")], speaker=ap["npc"])
        b.speech = pl.to_dict()
        out.beats.append(b)
        out.stop = f"b{n}"
        for cid in pl.claims:                              # staged only if the shown line carries it (record_speech)
            from . import effects as FXC                   # the effect core builds the tell (CC-1)
            out.told += FXC.tells_pc(staged, ap["npc"], self.pc, cid, staged["entities"][self.pc]["loc"])
        return staged, events

    def bedside(self, staged, events, out, turn: int):
        """A dying friend here gives the PC their last wish, or a goodbye (phase 41, L3)."""
        for props, who, fact, plain in LIFE.bedside(self.world(staged)):
            try:
                for p in props:
                    staged, e = self._raw(staged, p["kind"], p["payload"], staged["clock"], staged["clock"], turn,
                                          parts=[(x["id"], x["role"]) for x in p["participants"]],
                                          changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                                          loc=p.get("location_id"), summary=p["summary"], vis=p["visibility"])
                    events.append(e)
                    self._checked.add(e["seq"])
                    self._engine[e["seq"]] = "bedside"
            except project.ProjectError:
                continue
            n = len(out.beats) + 1
            ent = staged["entities"][who]
            out.beats.append(M.Beat(f"b{n}", "npc", fact, plain, anchors=[ent.get("pronoun", "")], speaker=who))
            out.stop = f"b{n}"
        here = WORLD._settlement(self.region, staged["entities"][self.pc]["loc"])
        # D2 stage 1: a far town may have lived through a friend's death while the PC was away (a sync on a touch); the PC
        # hears of it on coming back, as they did when the whole absence was caught up on arrival
        back = WORLD._settlement(self.region, self.state["entities"].get(self.pc, {}).get("loc") or "") != here
        away = set(AUT.since_last_here(self.store, self.memory.db, staged, self.region, self.pc)["died"]) if back and here else set()
        for k, e in sorted(staged["entities"].items()):     # word reaches the PC at once when a friend in this town dies
            if e.get("type") == "npc" and e.get("status") == "dead" and (self.state["entities"].get(k, {}).get("status", "alive") == "alive" or k in away) \
                    and LIFE.bonded(self.state, k, self.pc) and WORLD._settlement(self.region, e.get("home_loc") or e.get("loc") or "") == here \
                    and k not in {x["payload"]["entity"] for x in (getattr(out, "events", None) or []) if x.get("kind") == "status_change"}:
                # a death the PC's own deed caused this turn is already told in the scene (the blow, the witnesses): not "word comes"
                n = len(out.beats) + 1
                name = M.display_name(e, self.world(staged).met(k))
                out.beats.append(M.Beat(f"b{n}", "change", f"word reaches the PC that {name} has died", f"Word comes: {name} has died.",
                                        anchors=[name.split()[-1]]))
                out.stop = f"b{n}"
        return staged, events

    def offscreen(self, staged: dict, events: list[dict], turn: int):
        """Off-screen life of the PC's settlement (phase 40): every day since it was last simulated, trade and personal
        agendas, as one deterministic advance. A town the PC has just reached catches up here, before anyone is met, so
        arrival finds a settled present; the events keep their true times."""
        self._news = []
        self._off_seen = None
        here = WORLD._settlement(self.region, staged["entities"][self.pc]["loc"])
        left = WORLD._settlement(self.region, self.state["entities"].get(self.pc, {}).get("loc") or "")
        if left and left != here and left in staged["entities"] and staged["entities"][left].get("sim_day") is None:
            # a town left before its first daily pass (the starting town, on the first turn) is lived in up to today,
            # so its days from now on are caught up on return instead of skipped
            d = cal.day(self.state["clock"])
            staged, e = self._raw(staged, "advance", {"town": left, "from_day": None, "to_day": d}, staged["clock"], staged["clock"],
                                  turn, changes=[(left, "sim_day", "set", None, d)], summary="the town's days go by", vis="private")
            events.append(e)
        town = staged["entities"].get(here or "")
        if not town:
            return staged, events
        d1 = cal.day(staged["clock"])
        d0 = town.get("sim_day")
        start = cal.day(self.state["clock"]) if d0 is None else d0
        start = max(start, d1 - OFF.AG["max_catchup_days"])
        cap = getattr(self, "_off_cap", None)
        if cap and cap["town"] == here:
            d1 = max(min(d1, cap["day"]), start)            # causal S2 fix: the days from a patrol this turn opens wait for its case
        if d1 <= start and d0 is not None:
            return staged, events
        self._off_seen = {"town": here, "to": d1, "patrols": WATCH.patrol_windows(staged, here)}
        props, self._news = OFF.advance(staged, self.region, here, start, d1, self.seed, mode=self.mortality(), pc=self.pc,
                                        culture=self.store.get_world("world", {}).get("culture", "harrow")) if d1 > start else ([], [])
        staged, events = self.apply_offscreen(staged, events, props, turn)
        staged, e = self._raw(staged, "advance", {"town": here, "from_day": d0, "to_day": max(d1, start)}, staged["clock"], staged["clock"],
                              turn, changes=[(here, "sim_day", "set", d0, max(d1, start))], summary="the town's days go by", vis="private")
        events.append(e)
        return staged, events

    def sync(self, staged: dict, events: list[dict], town: str | None, day: int, turn: int, until: int | None = None):
        """D2 stage 1 (absent_town_catchup_v1 3.5): bring a settlement up to `day` before anything touches its people.
        Its off-screen life runs over the days since it was last simulated (the daily kernel, phase 40), and with it what
        falls due to its own people by `until` (a time on `day`; default its first minute): wounds that heal (phase 32),
        the talk its people heard (news learned at the end of each span) and the estates of those who died (D1). A span
        is split at each day a wound heals, so every event of the town is recorded in date order; splitting a span gives
        the same world, so a touch sync followed by the arrival sync equals one sync. Each span records its `advance`
        first, dated at the span's start. The 400-day cap (agendas.json) still bounds one span; stage 2 removes it.
        A town never simulated (sim_day None) is current by definition and is left alone."""
        ent = staged["entities"].get(town or "")
        if not ent or ent.get("sim_day") is None or ent["sim_day"] >= day:
            return staged, events
        until = day * cal.MIN_PER_DAY if until is None else until
        cur, died = ent["sim_day"], False
        while True:
            due = [x for x in CDN.due(staged, until) if CON.home_town(staged, x[0]) == town]
            first = min((cal.day(c["heals_t"]) for _, _, c in due), default=None)
            stop = day if first is None else max(cur, min(first, day))
            if stop > cur:
                staged, events, d = self._span(staged, events, town, cur, stop, turn)
                cur, died = stop, died or d
                continue
            n = len(events)
            staged, events = self._heal(staged, events, turn, due) if due else (staged, events)
            if len(events) == n:                           # nothing (more) heals: done
                break
        if died:
            staged, events = self.estates(staged, events, turn, at=until)
        return staged, events

    def _span(self, staged, events, town, d0: int, d1: int, turn: int):
        """One span of a far town's catch-up (sync): its `advance`, the days' events as one batch, then its news."""
        start = max(d0, d1 - OFF.AG["max_catchup_days"])
        staged, e = self._raw(staged, "advance", {"town": town, "from_day": d0, "to_day": d1}, start * cal.MIN_PER_DAY,
                              start * cal.MIN_PER_DAY, turn, changes=[(town, "sim_day", "set", d0, d1)], summary="the town's days go by",
                              vis="private")
        events.append(e)
        props, news = OFF.advance(staged, self.region, town, start, d1, self.seed, mode=self.mortality(), pc=self.pc,
                                  culture=self.store.get_world("world", {}).get("culture", "harrow"))
        try:
            staged, new, triples = OFF.apply_batch(staged, props, turn, self.now_fn())
        except project.ProjectError as ex:                # the days pass quietly, as in offscreen
            self._incident("world-step:sync", ex)
            return staged, events, False
        events.extend(new)
        self._triples.extend(triples)
        staged, events = self._talk(staged, events, turn, news, d1 * cal.MIN_PER_DAY)
        return staged, events, any(x["kind"] == "status_change" and x["payload"].get("to") == "dead" for x in new)

    def _talk(self, staged, events, turn, drafts, t):
        """News of a far town's catch-up becomes talk there, learned by its living witnesses at time `t` (world_life does
        the same for the PC's own town at the end of the turn)."""
        for d in drafts:
            same = [k for k, c in staged.get("claims", {}).items() if c.get("statement") == d["statement"][:400]
                    and c.get("origin", {}).get("t", -10**9) // 1440 == d["t"] // 1440]
            if same:
                continue
            cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in staged.get('claims', {})] or [0]):06d}"
            payload = {"id": cid, "statement": d["statement"][:400], "truth": "true", "sensitivity": "local", "about": d["about"],
                       "kind": d.get("kind", "news"), "origin": {"place": d["place"], "t": d["t"]}}
            payload |= {k: d[k] for k in ("deed",) if d.get(k) is not None}
            try:
                staged, e = self._raw(staged, "claim", payload, t, t, turn, summary="word of it gets about", vis="public")
                events.append(e)
                for wid in d["witnesses"]:
                    if staged["entities"].get(wid, {}).get("status", "alive") != "alive":
                        continue
                    staged, e = self._raw(staged, "learn", {"entity": wid, "claim_id": cid, "route": "witnessed"}, t, t, turn,
                                          parts=[(wid, "actor")], summary="someone saw it", vis="private")
                    events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def _touch(self, staged: dict, events: list[dict], turn: int, ids, t: int):
        """Sync (above) every settlement other than the PC's own whose people `ids` are about to be read or changed at
        time `t`, when its off-screen life lags behind that day (XS-08: consequences, talk and remedies reach far towns)."""
        return self._sync_towns(staged, events, turn, {CON.home_town(staged, x) for x in ids if x in staged["entities"]}, t)

    def _sync_towns(self, staged: dict, events: list[dict], turn: int, towns, t: int):
        near = CON.near_towns(staged)
        for s in sorted(set(towns) - near - {None}):
            if staged["entities"].get(s, {}).get("sim_day") is not None and staged["entities"][s]["sim_day"] < cal.day(t):
                staged, events = self.sync(staged, events, s, cal.day(t), turn, until=t)
        return staged, events

    def lagging(self, staged: dict, eid: str, t: int) -> bool:
        """Whether a person lives in a settlement other than the PC's own whose off-screen life has not reached time t."""
        s = CON.home_town(staged, eid)
        if s is None or s in CON.near_towns(staged):
            return False
        d = staged["entities"].get(s, {}).get("sim_day")
        return d is not None and d < cal.day(t)

    def witness_alive(self, staged: dict, events: list[dict], turn: int):
        """CNV-25: someone who believes a person dead, and sees them here alive, knows better. Each such believer (the
        PC included) learns, as a witness, a true claim derived from the false one, so the projector's own belief
        revision retires the story. Existing kinds (claim, learn): no projection change, and nothing in canon about
        the person changes."""
        from types import SimpleNamespace
        from . import speech as SP
        ents, claims = staged["entities"], staged.get("claims", {})
        here = ents[self.pc]["loc"]
        people = {k for k, e in ents.items() if e.get("type") in ("npc", "pc") and e.get("loc") == here and e.get("status", "alive") == "alive"}
        if SURV.on_road(staged, self.pc):                   # on the road the PC is alone, whatever canon's `loc` still says
            people = {self.pc}
        pairs = sorted({(b["holder_id"], claims[b["claim_id"]]["about"]) for b in staged.get("beliefs", [])
                        if b["valid_to"] is None and b["holder_id"] in people and b["claim_id"] in claims
                        and claims[b["claim_id"]].get("about") in people and claims[b["claim_id"]]["about"] != b["holder_id"]})
        if not pairs:
            return staged, events
        w = SimpleNamespace(state=staged)
        met = set(staged.get("names_known", {}).get(self.pc, ()))
        made = {}
        for holder, x in pairs:
            if ents[x].get("type") == "npc":
                f = SP.fate_belief(w, ents[holder], ents[x])
                if not f or (f["deed"] == "departed" and claims.get(f["claim"], {}).get("truth") != "false"):
                    continue                               # a visit does not undo a true departure (RV6-11); only a death or a false story
                town = SP._settlement(self.region, ents[holder].get("home_loc", ""))
                knows_face = (x in met) if holder == self.pc else (             # a face one knows: a neighbour or an acquaintance
                    f"{holder}|{x}" in staged["relationships"] or f"{x}|{holder}" in staged["relationships"]
                    or (town is not None and town == SP._settlement(self.region, ents[x].get("home_loc", ""))))
                if not knows_face:
                    continue
                cid = made.get(f["claim"]) or next((k for k, c in sorted(staged["claims"].items())
                                                    if c.get("derived_from") == f["claim"] and c.get("kind") == "sighting"), None)
                if cid is None:
                    cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in staged.get('claims', {})] or [0]):06d}"
                    staged, _ = self._add(staged, events, turn, "claim", {"id": cid, "statement": f"{ents[x]['name']} is alive, seen at {ents[here]['name']}",
                                                                         "truth": "true", "sensitivity": "local", "about": x, "kind": "sighting",
                                                                         "derived_from": f["claim"]}, summary="a person thought dead is seen alive")
                made[f["claim"]] = cid
                staged, _ = self._add(staged, events, turn, "learn", {"entity": holder, "claim_id": cid, "route": "witnessed"},
                                      parts=[(holder, "actor"), (x, "target")], summary="someone sees with their own eyes", loc=here)
        return staged, events

    def _add(self, staged, events, turn, kind, payload, changes=(), parts=(), summary="", vis="private", loc=None):
        staged, e = self._raw(staged, kind, payload, staged["clock"], staged["clock"], turn, parts=parts, changes=changes, loc=loc,
                              summary=summary, vis=vis)
        events.append(e)
        return staged, e

    def _custom_claim(self, staged, events, turn, norm: dict, area: str, holder: str):
        """The claim for a custom (created once per tongue area), held by `holder`."""
        cid = LANG.custom_claim(staged, norm["id"], area)
        if not cid:
            cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in staged.get('claims', {})] or [0]):06d}"
            staged, _ = self._add(staged, events, turn, "claim", {"id": cid, "statement": norm["statement"], "truth": "true", "sensitivity": "public",
                                                                 "kind": "custom", "custom": norm["id"], "area": area}, summary="a custom")
        if not WATCH._holds(staged, holder, cid):
            staged, _ = self._add(staged, events, turn, "learn", {"entity": holder, "claim_id": cid, "route": "innate"},
                                  parts=[(holder, "actor")], summary="local ways")
        return staged, cid

    def immersion(self, staged, events, turn: int, out=None):
        """Days spent where a tongue is spoken teach it, and people's ways are seen (phase 42). A way is learnt only when
        the turn shows the PC noticing it (a beat): nothing the player was never shown counts as known (audit 2026-11)."""
        area = LANG.area_of(self.region, self.seed, staged["entities"][self.pc]["loc"])
        d0, d1 = cal.day(self.state["clock"]), cal.day(staged["clock"])
        if area == LANG.COMMON or d1 <= d0:
            return staged, events
        pc = staged["entities"][self.pc]
        have = (pc.get("languages") or {}).get(area)
        staged, _ = self._add(staged, events, turn, "language", {"entity": self.pc, "lang": area, "route": "immersion"},
                              changes=[(self.pc, f"languages.{area}", "set", have, (have or 0) + (d1 - d0) * LANG.LG["immersion_points_per_day"])],
                              parts=[(self.pc, "actor")], summary="days among the speakers of a tongue")
        for d in range(d0 + 1, d1 + 1):
            for norm in LANG.customs_for(area):
                if not LANG.knows_custom(staged, self.pc, norm["id"], area) and WORLD._rand(self.seed, "witness", norm["id"], d) < LANG.LG["witness_daily"]:
                    cid = LANG.custom_claim(staged, norm["id"], area)
                    if not cid:
                        cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in staged.get('claims', {})] or [0]):06d}"
                        staged, _ = self._add(staged, events, turn, "claim", {"id": cid, "statement": norm["statement"], "truth": "true",
                                                                             "sensitivity": "public", "kind": "custom", "custom": norm["id"],
                                                                             "area": area}, summary="a custom")
                    if out is None:
                        continue                          # no beat to show it in: not learnt
                    staged, _ = self._add(staged, events, turn, "learn", {"entity": self.pc, "claim_id": cid, "route": "witnessed"},
                                          parts=[(self.pc, "actor")], summary="the PC notices how things are done here")
                    n = len(out.beats) + 1
                    out.beats.append(M.Beat(f"b{n}", "observe", f"the PC notices how things are done here: {norm['statement']}",
                                            f"You notice how things are done{'' if norm['statement'].startswith('here') else ' here'}: {norm['statement']}.", anchors=["notice"]))
                    out.stop = f"b{n}"
        return staged, events

    def customs(self, staged, events, out, it, turn: int):
        """Breaches of local custom, judged from intent and events (phase 42): the first breach of a norm in a town is
        forgiven and explained; later ones (or ones the PC knew) cost goodwill. An apology right after repairs half."""
        if not isinstance(it, I.Intent):
            return staged, events
        area = LANG.area_of(self.region, self.seed, staged["entities"][self.pc]["loc"])
        town = WORLD._settlement(self.region, staged["entities"][self.pc]["loc"])
        last = self.store.get_meta("last_breach")
        if last and last.get("turn") == turn - 1 and it.speech and it.targets and it.targets[0] == last["npc"] and LANG.SORRY_RE.search(it.speech):
            norm = next(c for c in LANG.LG["customs"] if c["id"] == last["norm"])
            for axis, d in norm["effects"]:
                try:
                    staged, _ = self._add(staged, events, turn, "relate", {"a": last["npc"], "b": self.pc, "axis": axis, "delta": -d,
                                                                           "reason_code": "apology"},
                                          parts=[(last["npc"], "actor"), (self.pc, "target")], summary="an apology is taken")
                except project.ProjectError:
                    pass
        for norm, npc in LANG.breaches(self.world(self.state), it, out, area, lambda a, b: self.store.utterances(a, b, 10)):
            if npc not in staged["entities"] or staged["entities"][npc].get("type") != "npc":
                continue
            key = f"{norm['id']}:{town}"
            graced = list(staged["entities"][self.pc].get("customs_graced") or [])
            who = staged["entities"][npc]
            name = M.display_name(who, self.world(staged).met(npc))
            n = len(out.beats) + 1
            try:
                if not LANG.knows_custom(staged, self.pc, norm["id"], area) and key not in graced:
                    staged, cid = self._custom_claim(staged, events, turn, norm, area, npc)
                    # VAL-07: the PC learns the custom only if the shown text says it (record_speech stages this tell)
                    out.told.append(M.ev("tell", {"speaker": npc, "listener": self.pc, "claim_id": cid, "stance_asserted": "true"},
                                         participants=[(npc, "actor"), (self.pc, "target")], summary="a custom is explained",
                                         visibility="private", salience=0) | {"_carry": norm["statement"]})
                    staged, _ = self._add(staged, events, turn, "language", {"entity": self.pc, "lang": area, "route": "custom"},
                                          changes=[(self.pc, "customs_graced", "set", graced or None, graced + [key])], parts=[(self.pc, "actor")],
                                          summary="a foreigner's grace")
                    out.beats.append(M.Beat(f"b{n}", "npc", f"{name} lets it pass, as one does with a stranger, and explains: {norm['statement']}",
                                            f"{M.cap(name)} lets it pass and explains how it is done{'' if norm['statement'].startswith('here') else ' here'}: {norm['statement']}.",
                                            anchors=[who.get("pronoun", "")], speaker=npc))
                else:
                    for axis, d in norm["effects"]:
                        staged, _ = self._add(staged, events, turn, "relate", {"a": npc, "b": self.pc, "axis": axis, "delta": d, "reason_code": "custom"},
                                              parts=[(npc, "actor"), (self.pc, "target")], summary="offence is taken")
                    if norm.get("deed"):
                        here = staged["entities"][self.pc]["loc"]
                        cid = f"CLM-{1 + max([int(k.split('-')[1]) for k in staged.get('claims', {})] or [0]):06d}"
                        staged, _ = self._add(staged, events, turn, "claim", {"id": cid, "statement": LANG.LG["statements"]["rude"].format(
                            actor=WORLD.actor_label(staged, self.pc, [npc], self.seed), place=staged["entities"].get(town, {}).get("name", "here")), "truth": "true",
                            "sensitivity": "local", "about": self.pc, "kind": "incident", "deed": norm["deed"], "origin": {"place": here, "t": staged["clock"]}},
                            summary="word of it gets about", vis="public")
                        staged, _ = self._add(staged, events, turn, "learn", {"entity": npc, "claim_id": cid, "route": "witnessed"},
                                              parts=[(npc, "actor")], summary="someone saw it")
                    self._turn_meta["last_breach"] = {"npc": npc, "norm": norm["id"], "turn": turn}   # written with the turn
                    out.beats.append(M.Beat(f"b{n}", "npc", f"{name} is offended: {norm['statement']}", f"{M.cap(name)} stiffens, offended.",
                                            anchors=[who.get("pronoun", "")], speaker=npc))
            except project.ProjectError:
                continue
            out.stop = f"b{n}"
        return staged, events

    def _history(self, staged: dict, events: list[dict]) -> "WORLD.History":
        """When people came into the world and left it, where events happened and how bonds stood, read from history (causal
        S1 fix: talk and reports must not depend on how the player split their time). Births and deaths are read from the
        committed log once and kept, then from this turn's events."""
        import bisect
        evs = staged["events"]
        head = self.store.head()[0]
        memo = self.__dict__.get("_life_memo")
        if memo:
            i = bisect.bisect_left(evs, memo["upto"], key=lambda x: x["seq"])
            if i >= len(evs) or evs[i]["seq"] != memo["upto"] or evs[i]["id"] != memo["id"] or memo["upto"] > head:
                memo = None
        if not memo:
            memo, i = {"upto": 0, "id": None, "born": {}, "died": {}}, -1

        def take(body, born, died):
            p = body.get("payload") or {}
            if body["kind"] == "create_entity":
                born.setdefault((p.get("entity") or {}).get("id"), body["t_start"])
            elif body["kind"] == "status_change" and p.get("to") != "alive":
                died.setdefault(p.get("entity"), body["t_start"])
        j = bisect.bisect_right(evs, head, key=lambda x: x["seq"])
        for r in evs[i + 1:j]:
            if r["kind"] in ("create_entity", "status_change"):
                for body in self.store.events(r["seq"], r["seq"]):
                    take(body, memo["born"], memo["died"])
        if j:
            memo.update(upto=evs[j - 1]["seq"], id=evs[j - 1]["id"])
        self._life_memo = memo
        born, died = dict(memo["born"]), dict(memo["died"])
        for body in events:
            if body["seq"] > head:
                take(body, born, died)

        def loc_at_seq(seq):
            if seq is None:
                return None
            k = bisect.bisect_left(evs, seq, key=lambda x: x["seq"])
            return evs[k].get("loc") if k < len(evs) and evs[k]["seq"] == seq else None
        states = self.__dict__.setdefault("_bond_states", {})

        def bond_at(seq, a, b):
            rel = staged.get("relationships", {}).get(f"{a}|{b}")
            if not rel or (rel.get("first_seq") or 0) > seq:
                return {}
            if (rel.get("last_seq") or 0) <= seq or seq > head:
                return rel                                  # unchanged since (or not yet committed: as it is)
            if seq not in states:
                if len(states) > 64:
                    states.clear()
                states[seq] = self.store.state_at(seq).get("relationships", {})
            return states[seq].get(f"{a}|{b}") or {}
        return WORLD.History(born, died, loc_at_seq, bond_at)

    def _unknown_cases(self, cur, raw, fx, tell, hist, made, ms_of, houses, by_claim, suspects) -> None:
        """Causal S2: what happened is reported even when nobody can say who did it (an event claim, a loss); once the watch
        holds it and no account it holds names anyone, it opens a case with no suspect, one per deed and town. That case
        escalates on a clock fixed when it opened (patrol, then a bounty announced as talk, then in effect), and converts
        to an ordinary case when evidence (and nothing else) points at someone. `cur()` is the justice step's staged state
        (`raw` moves it on; `fx` stages what the effect core builds)."""
        from . import effects as FXC
        from .personality import traits
        from .world import _rand, _settlement
        t1 = cur()["clock"]
        uc = WATCH.UC
        staged = cur()
        # worked out once per turn (causal S2 fix, cost): recent crimes only (old talk has gone where it will go), the cases
        # that already cover crimes, and the accounts of who did each crime
        window = WORLD.WR["rumor"]["news_talk_days"] * 1440
        t0 = self.state["clock"]                           # the turn's start: a crime still in the window then may be learned in it
        incidents = [x for x in WATCH.incident_claims(staged) if t0 - (staged["claims"][x].get("origin") or {}).get("t", t0) <= window]
        own = {e.get("incident"): k for k, e in staged["entities"].items() if e.get("type") == "thread" and e.get("kind") == "case"
               and e.get("incident")}
        covers: dict[str, set] = {}                         # case -> the crimes it covers (its own, and those that joined it)
        searches = [(k, e) for k, e in sorted(staged["entities"].items()) if e.get("type") == "thread" and e.get("kind") == "case"
                    and e.get("opened_t") is not None]
        by_of: dict[str, list[str]] = {}
        for x, a in staged["claims"].items():
            if a.get("kind") == "attribution":
                for key in (a.get("of"), ("event", a.get("event")) if a.get("event") is not None else None):
                    if key:
                        by_of.setdefault(key, []).append(x)

        def joined(cid, town, deed, learned):
            """The case `cid` belongs to: its own, else a search for the same deed in the same town that was running when the
            watch learned of it (opened, and not yet lapsed, closed or named: causal S2 fix, as of `learned`)."""
            if cid in own:
                return own[cid]
            return next((k for k, e in searches if e.get("town") == town and e.get("deed") == deed and e["opened_t"] <= learned and
                         (WATCH.lapse_t(e) is None or learned < WATCH.lapse_t(e)) and
                         (e.get("closed_t") is None or e["closed_t"] >= learned) and
                         (e.get("named_t") is None or e["named_t"] >= learned)), None)

        def settle(until):
            """Each running search steps up, lapses or is named, each at its own time, up to `until` (causal S2)."""
            for k in WATCH.unknown_cases(cur()):
                staged = cur()
                ents = staged["entities"]
                e = ents[k]
                town, deed = e["town"], e["deed"]
                accounts = WATCH.case_accounts(staged, self.region, k, covers.get(k, set()) | ({e["incident"]} if e.get("incident") else set()))
                cands = sorted({staged["claims"][x]["about"] for x in accounts if staged["claims"][x].get("about") in ents})
                s = next((x for x in cands if WATCH.account_evidence(staged, self.region, town, x, accounts) > 0), None)
                # the named moment is when the identifying account reached the watch (history), and the search steps due before it
                # are taken first, so one long wait and many short ones end the same (causal S2 fix)
                named_at = self._named_at(staged, town, s, [x for x in accounts if staged["claims"][x]["about"] == s], e, t1) if s else None
                if named_at is not None and named_at > until:
                    s = named_at = None                        # named later than `until`: settled on a later pass
                self._escalate(cur, raw, fx, k, min(until, named_at) if s else until)
                if s:                                              # identified through evidence only: the case becomes an ordinary one
                    staged = cur()
                    ents = staged["entities"]
                    e = ents[k]
                    if [x for x in WATCH.cases(staged, s) if ents[x].get("town") == town]:
                        raw("thread_update", {"thread": k, "stage": "identified", "note": "joined to the case against the one named"},
                            changes=[(k, "stage", "set", e["stage"], "identified"), (k, "closed_t", "set", None, named_at)],
                            summary="the watch puts a name to it", vis="local", at=named_at)
                    else:
                        raw("thread_update", {"thread": k, "stage": "open", "note": "the watch names a suspect"},
                            changes=[(k, "stage", "set", e["stage"], "open"), (k, "suspect", "set", None, s), (k, "named_t", "set", None, named_at)],
                            summary="the watch names a suspect", vis="local", at=named_at)
                    suspects.add(s)
        pending: list = []
        for cid in incidents:
            staged = cur()
            ents = staged["entities"]
            c = staged["claims"][cid]
            town = _settlement(self.region, (c.get("origin") or {}).get("place") or "")
            if town not in ms_of:
                ms_of[town] = WATCH.members(staged, self.region, town)
            ms = ms_of[town]
            if not ms:
                continue
            deed = WORLD.event_deed(c)
            told = False
            for b in list(by_claim.get(cid, [])):              # victims and witnesses report what happened, as for any crime
                h = b["holder_id"]
                if h in ms or ents.get(h, {}).get("type") != "npc" or ents[h].get("status", "alive") != "alive" or (h, cid) in made:
                    continue
                tr = traits(ents[h], self.seed)
                p = WATCH.WT["report_base"] + sum(w * tr.get(k, 0) for k, w in WATCH.WT["report_trait"].items())
                r = WATCH.report_route(staged, self.region, h, ms, b["valid_from"], t1, hist.learned_where(staged, b, c), houses)
                if r and _rand(self.seed, "report", cid, h) < p:
                    try:
                        tell(h, r[0], cid, r[1])
                        made.add((h, cid))
                        told = True
                    except project.ProjectError:
                        pass
            staged = cur()
            ents = staged["entities"]
            mine = [b for b in staged["beliefs"] if b["claim_id"] == cid and b["valid_to"] is None] if told else by_claim.get(cid, [])
            learned = [b["valid_from"] for b in mine if b["holder_id"] in ms]
            if not learned:
                continue                                       # not known to the watch
            if min(learned) > (c.get("origin") or {}).get("t", 0) + window:
                continue                                       # learned after the talk window: old news (S2 fix, by when learned)
            pending.append((cid, town, deed, min(learned)))
        # in the order the watch learned of them, a crime joins a search only if that search was still running then: the
        # searches are settled (steps, lapse, naming) up to that moment first, so one long wait and many short ones end the
        # same (causal S2 fix)
        for cid, town, deed, learned in sorted(pending, key=lambda x: (x[3], x[0])):
            settle(learned)
            searches = [(k, e) for k, e in sorted(cur()["entities"].items()) if e.get("type") == "thread" and e.get("kind") == "case"
                        and e.get("opened_t") is not None]
            staged = cur()
            ents = staged["entities"]
            c = staged["claims"][cid]
            ms = ms_of[town]
            k_ = joined(cid, town, deed, learned)
            if k_:
                covers.setdefault(k_, set()).add(cid)
                continue                                       # it has (or had) its case: one, ever
            accounts = set(by_of.get(cid, [])) | set(by_of.get(("event", c["event"]), []) if c.get("event") is not None else [])
            named = any(b["holder_id"] in ms and WATCH.identifies(staged, b["holder_id"], b, staged["claims"][x]["about"])
                        for x in accounts for b in by_claim.get(x, []))
            if named:
                continue                                       # the watch can name someone: an ordinary case follows
            learned = [learned]
            n = 1 + max([int(k.split("-")[1]) for k in ents if k.startswith("THR-")] or [0])
            day = 1440
            t_open = min(learned)                              # when the watch learned of it
            entity = {"id": f"THR-{n:06d}", "type": "thread", "kind": "case", "name": "a case for the watch",
                      "scope": "local", "stage": "open", "participants": [], "visibility": "private",
                      "suspect": None, "deed": deed, "severity": WATCH.WT["crime_deeds"].get(deed, 1),
                      "town": town, "heat": 1, "clock": 0, "opened_t": t_open, "incident": cid,
                      "patrol_t": t_open + uc["patrol_after_days"] * day,
                      "signal_t": t_open + uc["bounty_signal_after_days"] * day,
                      "bounty_t": t_open + (uc["bounty_signal_after_days"] + uc["bounty_after_signal_days"]) * day}
            fx(FXC.open_case(cur(), entity, "the watch opens a case against someone unknown"), t_open)
            own[cid] = entity["id"]
            covers.setdefault(entity["id"], set()).add(cid)
            searches.append((entity["id"], entity))
        settle(t1)

    def _named_at(self, staged: dict, town: str, s: str, accounts: list[str], case: dict, t1: int) -> int:
        """When the watch could first put a name to an unnamed case: when an account that identified the suspect at that
        moment reached it (history), never before the case opened (causal S2 fix: an old belief that starts to count when
        someone later recognises the suspect counts from that recognition, not back in time)."""
        when = WATCH.identified_since(staged, self.region, town, s, accounts, lambda who: self._recognised_from(staged, who, s))
        return max(case.get("opened_t") or 0, when if when is not None else t1)

    def _recognised_from(self, staged: dict, who: str, subject: str) -> int | None:
        """When `who` first recognised `subject` (`world.recognises`): from the start for anyone but the PC; else the first
        event of their relationship or the introduction, whichever came first; this turn's start for a tie made this turn."""
        if staged["entities"].get(subject, {}).get("type") != "pc":
            return 0
        if not WORLD.recognises(staged, who, subject):
            return None
        rel = staged.get("relationships", {})
        seqs = [r["first_seq"] for r in (rel.get(f"{who}|{subject}"), rel.get(f"{subject}|{who}")) if r and r.get("first_seq")]
        head = self.store.head()[0]
        ts = [e["t_start"] for q in seqs if q <= head for e in self.store.events(q, q)]
        if subject in staged.get("names_known", {}).get(who, ()):
            row = self.store.db.execute(
                "SELECT MIN(seq) FROM event WHERE json_extract(body, '$.kind') = 'utterance' AND json_extract(body, '$.payload.speaker')=? "
                "AND json_extract(body, '$.payload.listener')=? AND json_extract(body, '$.payload.introduce')", (subject, who)).fetchone()
            if row and row[0] is not None:
                ts += [e["t_start"] for e in self.store.events(row[0], row[0])]
        return min(ts) if ts else self.state["clock"]

    def _escalate(self, cur, raw, fx, k: str, until: int) -> None:
        """The search for an unnamed culprit steps up at the times fixed when the case opened, each due step up to `until`
        taken at its own time (causal S2; the fix: never at the turn's clock)."""
        from . import effects as FXC
        uc = WATCH.UC
        for need, nxt, key in (("open", "patrol", "patrol_t"), ("patrol", "bounty_signalled", "signal_t"),
                               ("bounty_signalled", "bounty", "bounty_t")):
            staged = cur()
            e = staged["entities"][k]
            town, deed = e["town"], e["deed"]
            if e["stage"] != need or e.get(key) is None or e[key] > until:
                continue
            at = e[key]
            if (WATCH.lapse_t(e) or 10 ** 12) <= at:
                break                                      # it lapsed first
            raw("thread_update", {"thread": k, "stage": nxt, "note": f"no name yet: {nxt.replace('_', ' ')}"},
                changes=[(k, "stage", "set", need, nxt)], summary=f"the watch steps up its search ({nxt.replace('_', ' ')})",
                vis="local", at=at)
            if nxt == "bounty_signalled":                  # the bounty is announced before it takes effect
                staged = cur()
                nc = 1 + max([int(x.split("-")[1]) for x in staged.get("claims", {})] or [0])
                words = uc["statements"]["deed_words"].get(deed, deed)
                house = WATCH.watch_house(staged, self.region, town) or town
                fx(FXC.record_claim(staged, {"id": f"CLM-{nc:06d}", "statement": uc["statements"]["signal"].format(
                    town=staged["entities"].get(town, {}).get("name", "the town"), deed_words=words)[:400], "truth": "true",
                    "sensitivity": "public", "kind": "signal", "origin": {"place": house, "t": at}},
                    summary="the watch announces a bounty", visibility="public", salience=0), at)
        staged = cur()
        e = staged["entities"][k]
        lt = WATCH.lapse_t(e)
        if lt is not None and lt <= until and e.get("suspect") is None and e["stage"] in WATCH.UNKNOWN_ACTIVE:
            raw("thread_update", {"thread": k, "stage": "lapsed", "note": "nobody named; the search ends"},
                changes=[(k, "stage", "set", e["stage"], "lapsed"), (k, "closed_t", "set", e.get("closed_t"), lt)],
                summary="the watch gives up the search", vis="local", at=lt)

    def faction_knows(self, st: dict, fid: str, claims: list[str], victim: str | None, holders: dict | None = None) -> bool:
        """Whether faction `fid` knows of a harm to one of its members (causal S1, D3): another member holds a claim of it
        (their own belief, or talk that has reached them, the place layer of knows()) and can tie it to the PC (they saw
        it, or they recognise the PC: `world.recognises`). The victim alone is not the faction: they have to tell.
        `holders` is {claim id: [open beliefs]} when the caller has it (built once per turn)."""
        from . import factions as FAC
        from .knows import place_layer
        cs = set(claims)
        rows = [b for c in cs for b in (holders.get(c, []) if holders is not None else
                                         [b for b in st.get("beliefs", []) if b["claim_id"] == c and b["valid_to"] is None])]
        for m in FAC.members(st, fid):
            if m == victim:
                continue
            tied = WORLD.recognises(st, m, self.pc)
            if any(b["holder_id"] == m and (tied or b["source_kind"] == "witnessed") for b in rows):
                return True
            if tied and cs & set(place_layer(st, m)):
                return True
        return False

    def _harms_to_members(self, st: dict) -> dict[tuple, list[str]]:
        """{(faction, victim, harm key): [claim ids]}: talk of the PC's blows on faction members, a story and its retellings
        grouped by the event they report. The key is the damage event's id (EVT-...), else the story's first claim."""
        out: dict[tuple, list[str]] = {}
        ents = st["entities"]
        for cid, c in st.get("claims", {}).items():
            victim = (c.get("ids") or {}).get("target")
            fid = ents.get(victim or "", {}).get("faction")
            if c.get("deed") != "damage" or c.get("about") != self.pc or c.get("kind") == "testimony" or not fid:
                continue
            key = f"EVT-{c['event']:06d}" if isinstance(c.get("event"), int) else (c.get("derived_from") or cid)
            out.setdefault((fid, victim, key), []).append(cid)
        return out

    def _faction_steps(self, st: dict) -> tuple[set, dict]:
        """(harm keys weighed, {S1-era note: count}) from the standing steps in history (causal S1 fix): read once through the
        committed log and kept, then the rest of this turn's events; never recomputed from what anyone knows now."""
        import bisect
        import re
        evs = st["events"]
        head = self.store.head()[0]
        memo = getattr(self, "_fstep_memo", None)
        if memo:
            i = bisect.bisect_left(evs, memo["upto"], key=lambda x: x["seq"])
            if i >= len(evs) or evs[i]["seq"] != memo["upto"] or evs[i]["id"] != memo["id"] or memo["upto"] > head:
                memo = None
        if not memo:
            memo, i = {"upto": 0, "id": None, "keys": set(), "s1": {}}, -1
        keyre = re.compile(r"\[((?:EVT|CLM)-\d+)\]$")

        def take(rows, keys, s1):
            for r in rows:
                if r["kind"] != "faction":
                    continue
                m = keyre.search(r["summary"])
                if m:
                    keys.add(m.group(1))
                elif r["summary"].startswith("word reaches ") and r["summary"].endswith(" was hurt"):
                    s1[r["summary"]] = s1.get(r["summary"], 0) + 1      # written by 67d8eae, before steps carried their key
        j = bisect.bisect_right(evs, head, key=lambda x: x["seq"])
        take(evs[i + 1:j], memo["keys"], memo["s1"])
        if j:
            memo.update(upto=evs[j - 1]["seq"], id=evs[j - 1]["id"])
        self._fstep_memo = memo
        keys, s1 = set(memo["keys"]), dict(memo["s1"])
        take(evs[j:], keys, s1)                             # this turn's staged steps: not kept (the turn may not commit)
        return keys, s1

    def faction_standing(self, staged, events, turn: int):
        """What the PC did to a faction's members moves its standing (phase 43): errands done for them help (the member
        they were done for knows at once), harm done to them hurts once the faction knows of it (causal S1, D3): when a
        member other than the victim first holds the news and can tie it to the PC, never straight from the blow. Each
        harm is weighed once, by its key, recorded in the step's summary."""
        from . import factions as FAC
        delta: dict[str, int] = {}
        ents = staged["entities"]
        for e in events:
            p = e.get("payload", {})
            if e["kind"] == "fulfil":
                item = staged["open_items"].get(p.get("item_id"), {})
                fid = ents.get(item.get("counterparty") or "", {}).get("faction")
                if item.get("holder") == self.pc and fid:
                    delta[fid] = delta.get(fid, 0) + FAC.FR["standing"]["errand_for_member"]
        notes: list[tuple[str, str]] = []
        harms = self._harms_to_members(staged)
        if harms:
            weighed, s1 = self._faction_steps(staged)
            order = sorted(harms.items(), key=lambda kv: min(staged["claims"][c]["seq"] for c in kv[1]))
            for (fid, victim, key), _ in order:             # S1-era steps carried no key: each stands for the earliest harm
                note = self._harm_note(staged, fid, victim, None)
                if key not in weighed and s1.get(note, 0) > 0:
                    s1[note] -= 1
                    weighed.add(key)
            todo = [(k, cids) for k, cids in order if k[2] not in weighed and ents.get(k[0], {}).get("type") == "faction"]
            if todo:
                holders: dict[str, list] = {}
                want = {c for _, cids in todo for c in cids}
                for b in staged.get("beliefs", []):
                    if b["claim_id"] in want and b["valid_to"] is None:
                        holders.setdefault(b["claim_id"], []).append(b)
                for (fid, victim, key), cids in todo:
                    if self.faction_knows(staged, fid, cids, victim, holders) and not self._weighed_by_old_rule(staged, fid, key):
                        delta[fid] = delta.get(fid, 0) + FAC.FR["standing"]["crime_against_member"]
                        notes.append((fid, self._harm_note(staged, fid, victim, key)))
        for fid, d in sorted(delta.items()):
            f = staged["entities"][fid]
            said = [x for f_, x in notes if f_ == fid]
            new = max(-100, min(100, FAC.defaults(f, self.seed)["pc_standing"] + d))
            try:
                if not said:
                    staged, _ = self._add(staged, events, turn, "faction", {"faction": fid, "step": "standing"},
                                          changes=[(fid, "pc_standing", "set", f.get("pc_standing"), new)], summary=ERRAND_NOTE)
                    continue
                cur = FAC.defaults(f, self.seed)["pc_standing"]
                rest = d - FAC.FR["standing"]["crime_against_member"] * len(said)     # errands, in the first step
                for i, x in enumerate(said):                # one step per harm weighed, each carrying the harm's key
                    nxt = max(-100, min(100, cur + FAC.FR["standing"]["crime_against_member"] + (rest if i == 0 else 0)))
                    staged, _ = self._add(staged, events, turn, "faction", {"faction": fid, "step": "standing"},
                                          changes=[(fid, "pc_standing", "set", staged["entities"][fid].get("pc_standing"), nxt)], summary=x)
                    cur = nxt
            except project.ProjectError:
                continue
        return staged, events

    def _weighed_by_old_rule(self, st: dict, fid: str, key) -> bool:
        """Campaigns played before causal S1 weighed a blow on a member in the blow's own turn, as a standing step summarised
        OLD_STANDING_NOTE for that faction. Such a harm is already weighed and is never weighed again when a member later
        learns of it. `key` is the damage event's id (a claim id when the talk names no event: never weighed that way)."""
        import bisect
        if not (isinstance(key, str) and key.startswith("EVT-")):
            return False
        memo = self.__dict__.setdefault("_oldrule_memo", {})
        if (fid, key) in memo:
            return memo[(fid, key)]
        seq = int(key.split("-")[1])
        evs = st["events"]
        i = bisect.bisect_left(evs, seq, key=lambda x: x["seq"])
        if i >= len(evs) or evs[i]["seq"] != seq:
            return False
        turn = evs[i]["turn"]
        lo, hi = i, i
        while lo > 0 and evs[lo - 1]["turn"] == turn:
            lo -= 1
        while hi + 1 < len(evs) and evs[hi + 1]["turn"] == turn:
            hi += 1
        old = [x["seq"] for x in evs[lo:hi + 1] if x["kind"] == "faction" and x["summary"] == OLD_STANDING_NOTE]
        head = self.store.head()[0]
        out = any(e.get("payload", {}).get("faction") == fid for q in old if q <= head for e in self.store.events(q, q))
        if hi < len(evs) and evs[hi]["seq"] <= head:        # the blow's turn is committed: the answer can never change
            memo[(fid, key)] = out
        return out

    def _harm_note(self, st: dict, fid: str, victim: str, key: str | None) -> str:
        """The summary of a faction's standing step for one harm to `victim`, ending in the harm's key ("[EVT-...]") so it is
        weighed once whatever anyone knows later (causal S1 fix). Without a key: the S1-era wording."""
        base = f"word reaches {st['entities'][fid].get('name', 'a faction')} that {st['entities'].get(victim, {}).get('name', 'a member')} was hurt"
        return base if key is None else f"{base[:160 - len(key) - 3]} [{key}]"

    def confirm_text(self, text: str, family: str | None = None, proposal: dict | None = None) -> str:
        said = self._confirm_text(text, family, proposal)
        return f"{said} {DISC.veil_confirm_note()}" if getattr(self, "_veil", None) else said   # the hostile route: the cut is said

    def _confirm_text(self, text: str, family: str | None = None, proposal: dict | None = None) -> str:
        """The question before a confirmed risk, with the risk it carries spelled out (CBT-03): an attack (the fight
        family, or a referee proposal that can hurt the PC) can get the PC struck back, and under standard mortality a
        confirmed blow at 0 hp is death, final, with play going on as the heir (`w.lethal`). Nothing is hidden behind a
        bare yes."""
        fx = [e for band in ((proposal or {}).get("outcomes") or {}).values() for e in (band or {}).get("effects", []) if isinstance(e, dict)]
        said = self._disclose(fx)                         # MA-004: every consequential effect the yes would allow, by name
        if family == "steal" or (proposal or {}).get("family") == "steal":
            from . import theft as TF                     # what the mark carries and how hard the lift is, before the yes
            w = self.world()
            tid = (proposal or {}).get("target")
            npc = w.ent(tid) if tid in w.state["entities"] else M.attempt_target(w, text)
            if npc is None and len(w.present()) == 1:     # the lone person here, as the attempt itself would pick
                npc = w.present()[0]
            if npc is not None:
                note = TF.risk_note(w, npc, M.display_name(npc, w.met(npc["id"])))
                said = f"{note} {said}" if said else note
        pc_hurt = [e.get("amount") for e in fx if e.get("type") == "pc_hurt" and isinstance(e.get("amount"), int)]
        if family != "fight" and not pc_hurt:
            return CONFIRM_RISK_TEXT.format(text=text, risk=said) if said else CONFIRM_TEXT.format(text=text)
        hp = self.state["entities"][self.pc].get("hp") or 0
        from .referee import RF as RFR
        most = RFR["limits"]["hurt"][1]                   # the most one blow can cost (referee bounds)
        if family == "fight":
            from . import theft as TF                     # a guard steps in whatever the blow does (rules/theft.json `guarded`)
            w = self.world()
            foe = M.attempt_target(w, text)
            risk = (f"If it goes wrong you will be struck back, losing up to {most} hp; you have {hp}." if foe is not None
                    else f"It may hurt you, losing up to {most} hp; you have {hp}.")   # a door does not strike back
            if foe is not None and TF.guards(w, foe):
                n = len(TF.guards(w, foe))
                risk = (f"{M.display_name(foe, w.met(foe['id']))[:1].upper()}{M.display_name(foe, w.met(foe['id']))[1:]} has "
                        f"{'a guard' if n == 1 else f'{n} guards'} here, who will step in however the blow goes. ") + risk
        else:                                             # a risk the referee named for this attempt, not a blow struck back
            most = max(pc_hurt)
            risk = f"It may hurt you, losing up to {most} hp; you have {hp}."
        risk = (said + " " if said else "") + risk
        if self.mortality() == "standard":
            risk += (" A failed swing can kill you now: death is final, and play goes on as your heir." if hp <= most else
                     " At 0 hp you die, finally, and play goes on as your heir.") + " (/mortality changes this.)"
        else:
            risk += f" Under your mortality setting ({self.mortality()}) a fight cannot kill you."
        return CONFIRM_RISK_TEXT.format(text=text, risk=risk)

    def _disclose(self, fx: list) -> str:
        """The consequential effects of a referee proposal in plain words, naming who they touch (MA-004): the question
        before a yes shows exactly what the yes allows."""
        ents = self.state["entities"]

        def who(eid):
            e = ents.get(eid) or {}
            return M.display_name(e, eid in self.met) if e.get("type") == "npc" else (e.get("name") or "someone")
        seen, out = set(), []
        for e in fx:
            t = e.get("type")
            key = (t, e.get("npc"), e.get("to"))
            if key in seen or t not in AGN.ME["disclose"] or t == "pc_hurt":
                continue
            seen.add(key)
            if t == "npc_hurt":
                most = max(x.get("amount") or 0 for x in fx if x.get("type") == "npc_hurt" and x.get("npc") == e.get("npc"))
                out.append(f"{who(e.get('npc'))} may be hurt, losing up to {most} hp")
            elif t == "pc_move":
                out.append(f"you may end up at {who(e.get('to'))}")
            elif t == "npc_leave":
                out.append(f"{who(e.get('npc'))} may leave for {who(e.get('to'))}")
        return ("This can happen: " + "; ".join(out) + ".") if out else ""

    def _as_typed(self, out) -> None:
        """Phase 64: the words a talk turn records and echoes are the player's as typed, never the canonical form the reader
        read (the reading of what they do, and the reply, were made from the canonical line). The PC's utterance events and
        the outcome's speech are mapped together, so the authority check (utterance text == the PC's words) still holds."""
        d = self._delivery
        if d is None or not d.changed or not (out.pc_speech or out.pc_words):
            return
        said = out.pc_said
        new_speech, new_words = d.restore(out.pc_speech), d.restore(out.pc_words)
        new_said = new_speech or new_words
        if new_said == said:
            return
        for i, e in enumerate(out.events):
            p = e.get("payload") or {}
            if e.get("kind") == "utterance" and p.get("speaker") == self.pc and p.get("text") == (said or "")[:600]:
                out.events[i] = {**e, "payload": {**p, "text": new_said[:600]}}
        out.pc_speech, out.pc_words = new_speech, new_words

    def _names(self) -> list[str]:
        """Proper names the PC may type (people, places, the PC): an elongated or shouted name reads as the name (phase 64)."""
        return [e["name"] for e in self.state["entities"].values() if e.get("name") and e.get("type") in ("npc", "pc", "loc")]

    def mortality(self) -> str:
        """The player's tone setting for natural death (phase 41): standard (default), gentle or off."""
        from .lifecourse import LC
        return self.store.get_meta("mortality", LC["mortality_default"])

    def apply_offscreen(self, staged: dict, events: list[dict], props: list[dict], turn: int):
        """Apply off-screen proposals in order; a `_relate` item is caused by the agenda step just before it. The advance
        is planned as one unit against working views (each change's `before`, and the closing per-person trade summary,
        assume every earlier step applied), so it applies all or nothing: if the projector rejects any step, none of the
        span's events or news stand (an incident is kept) and the days pass quietly. D2 stage 0: the span is applied as
        one batch on one private copy (OFF.apply_batch), with the same events as one `_raw` per proposal."""
        try:
            after, new, triples = OFF.apply_batch(staged, props, turn, self.now_fn())
        except project.ProjectError as ex:
            self._news = []
            self._incident("world-step:offscreen", ex)
            return staged, events
        events.extend(new)
        self._triples.extend(triples)
        return after, events

    def populate(self, staged: dict, events: list[dict], turn: int):
        """The people of a settlement come into canon the first time the PC arrives there (phase 27)."""
        try:
            settlement = R.settlement_of(self.region, staged["entities"][self.pc]["loc"])
        except KeyError:
            return staged, events
        culture = self.store.get_world("world", {}).get("culture", "harrow")
        for npc in SCALE.populate(staged, settlement, self.seed, culture):
            staged, e = self._raw(staged, "create_entity", {"entity": npc}, staged["clock"], staged["clock"], turn,
                                  summary=f"{npc['name']} lives here", vis="public")
            events.append(e)
        return staged, events

    def world_life(self, staged: dict, events: list[dict], turn: int):
        """Trade, rumors and news (phase 19), after people have moved."""
        t1 = staged["clock"]
        props = WORLD.spread(staged, self.region, t1, self.seed, self._history(staged, events), since=self.state["clock"])   # trade runs in offscreen (phase 40)
        for p in sorted(props, key=lambda x: x["at"]):
            try:
                staged, e = self._raw(staged, p["kind"], p["payload"], p["at"], p["at"], turn,
                                      parts=[(x["id"], x["role"]) for x in p["participants"]],
                                      changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                                      summary=p["summary"], vis=p["visibility"])
                events.append(e)
            except project.ProjectError:
                continue
        staged, events = self.home_life(staged, events, turn)
        staged, events = self.dependant_life(staged, events, turn)
        staged, events = self.faction_standing(staged, events, turn)
        staged, events, drafts = self.consequences(staged, events, turn)
        from . import theft as TF                         # on Easy a caught hand is shooed off: no incident for the watch
        quiet = not TF.TH["by_difficulty"].get(DIFF.level(self) or "unset", TF.TH["by_difficulty"]["unset"])["reported"]
        drafts += [d for d in WORLD.notable(staged, events, self.pc, self.seed) if not (quiet and d["deed"] == "theft")] \
            + [d | {"t": t1, "witnesses": []} for d in WORLD.faction_news(staged)]
        drafts += getattr(self, "_news", [])                # news from people's own lives (phase 40)
        last = None                                         # the claim the previous draft made (or matched): an attribution's event
        for d in WORLD.split_drafts(staged, drafts, self.seed):
            prev, last = last, None
            if d.get("of_prev") and not prev:
                continue                                    # an attribution whose event claim could not be made
            same = [k for k, c in staged.get("claims", {}).items() if c.get("statement") == d["statement"][:400]
                    and c.get("origin", {}).get("t", -10**9) // 1440 == d["t"] // 1440]
            if same and d.get("source_seq") is None:
                last = same[0]
                continue                                    # the same incident again today is the same talk
            # D2 stage 1: whoever learns of it in a far town is learned of there once that town has caught up, and only
            # the living learn (a witness may have died in the catch-up)
            staged, events = self._touch(staged, events, turn, list(d["witnesses"]) + list(d.get("suspects", [])), t1)
            alive = lambda x: staged["entities"].get(x, {}).get("status", "alive") == "alive"   # noqa: E731
            d = dict(d, witnesses=[x for x in d["witnesses"] if alive(x)], suspects=[x for x in d.get("suspects", []) if alive(x)])
            n = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
            cid = f"CLM-{n:06d}"
            payload = {"id": cid, "statement": d["statement"][:400], "truth": d.get("truth", "true"),
                       "sensitivity": "local" if d.get("kind") != "faction_news" else "public",
                       "about": d["about"], "kind": d.get("kind", "incident"), "origin": {"place": d["place"], "t": d["t"]}}
            payload |= {k: d[k] for k in ("deed", "source_seq", "parts", "event", "ids", "by") if d.get(k) is not None}
            if d.get("of_prev"):
                payload["of"] = prev                        # causal S2: an attribution names the event claim it attributes
            try:
                staged, e = self._raw(staged, "claim", payload, t1, t1, turn, summary="word of it gets about", vis="public",
                                      causes=[d["cause"]] if d.get("cause") else None)
                events.append(e)
                last = cid
                code = staged["events"][-1]["code"]
                for wid in d["witnesses"]:
                    staged, e = self._raw(staged, "learn", {"entity": wid, "claim_id": cid, "route": "witnessed"}, t1, t1, turn,
                                          parts=[(wid, "actor")], summary="someone saw it", vis="private")
                    events.append(e)
                for wid in d.get("suspects", []):          # a suspicion is a belief held with less than certainty
                    staged, e = self._raw(staged, "learn", {"entity": wid, "claim_id": cid, "route": "inferred", "confidence": 0.6},
                                          t1, t1, turn, parts=[(wid, "actor")], summary="someone puts two and two together", vis="private")
                    events.append(e)
                    for axis, delta in CQ.CQ["suspect_bonds"]:
                        staged, e = self._raw(staged, "relate", {"a": wid, "b": self.pc, "axis": axis, "delta": delta, "reason_code": code},
                                              t1, t1, turn, parts=[(wid, "actor"), (self.pc, "target")], summary=f"{axis} shifts",
                                              vis="private", causes=[code])
                        events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def consequences(self, staged: dict, events: list[dict], turn: int):
        """Deadlines that pass and covert acts that surface during this turn (phase 22). Returns talk drafts too."""
        t0, t1 = self.state["clock"], staged["clock"]
        drafts = []
        for d in CQ.overdue(staged, self.pc, t0, t1):
            # D2 stage 1 (XS-08): the counterparty's town is caught up to the deadline before it is judged, so a lender
            # who died meanwhile is dead here (their estate takes the debt, D1) and nobody is judged as they were
            staged, events = self._touch(staged, events, turn, [d["item"]["counterparty"]], d["at"])
            ents = staged["entities"]
            item = staged["open_items"].get(d["item"]["id"])
            if not item or item["status"] != "open":
                continue                                    # settled meanwhile (an estate closed or passed it on)
            if item["wording"].startswith("Repay "):           # instalments count: a debt repaid in parts is repaid (XS-01, ECO-02)
                w_ = self.world(staged)
                pays = self._repayments(self.pc, item["counterparty"], events)
                w_.repayments = lambda frm, to, pays=pays: pays
                left = next((n for i, n in M.debts(w_, item["counterparty"]) if i["id"] == item["id"]), None)
                if left == 0:
                    try:
                        staged, e = self._raw(staged, "fulfil", {"item_id": item["id"]}, d["at"], d["at"], turn,
                                              parts=[(self.pc, "actor"), (item["counterparty"], "target")],
                                              loc=ents[item["counterparty"]].get("loc"), summary="the debt is repaid", salience=2,
                                              causes=[item["code"]])
                    except project.ProjectError:
                        continue
                    events.append(e)
                    continue
            try:
                staged, e = self._raw(staged, "break_promise", {"item_id": item["id"], "note": "the deadline passed"}, d["at"], d["at"], turn,
                                      parts=[(self.pc, "actor"), (item["counterparty"], "target")], loc=ents[item["counterparty"]].get("loc"),
                                      summary="a promise goes unkept", salience=3, causes=[item["code"]])
            except project.ProjectError:
                continue
            events.append(e)
            deed = "default" if item["wording"].startswith("Repay ") else "let_down" if item["wording"].startswith("Bring ") else None
            if deed and ents[item["counterparty"]].get("status") != "dead":      # the dead neither witness nor resent: the debt just lapses
                cp = ents[item["counterparty"]]
                drafts.append({"statement": CQ.statement(deed, WORLD.actor_label(staged, self.pc, [cp["id"]], self.seed), cp["name"], ""), "about": self.pc,
                               "place": cp.get("loc"), "t": d["at"], "witnesses": [cp["id"]], "deed": deed})
        for th in CQ.unnoticed_thefts(staged, self.pc, t1):
            staged, events = self._touch(staged, events, turn, [th["victim"]], th["at"])     # D2 stage 1, as above
            ents = staged["entities"]
            victim = ents[th["victim"]]
            if victim.get("status") == "dead":
                continue
            met = WORLD.recognises(staged, th["victim"], self.pc)              # the victim knows who the PC is (causal S1, D5)
            seen = next((x for x in reversed(staged["events"]) if x["seq"] == th["seq"]), None)
            others = self._present_at(staged, events, th["loc"], th["seq"], exclude=(th["victim"],))   # about at the theft, not now
            place = ents.get(th["loc"], {}).get("name", "town")
            if CQ.suspects(staged, self.seed, th, met, others):
                drafts.append({"statement": CQ.statement("theft", WORLD.actor_label(staged, self.pc, [victim["id"]], self.seed), victim["name"], place), "about": self.pc,
                               "place": th["loc"], "t": th["at"], "witnesses": [], "suspects": [victim["id"]], "deed": "theft",
                               "source_seq": th["seq"], "cause": seen and seen["code"],
                               "loss_statement": CQ.statement("loss", "", victim["name"], place, th["qty"], th["itype"])})   # S2: the event
            else:
                drafts.append({"statement": CQ.statement("loss", "", victim["name"], place, th["qty"], th["itype"]), "about": victim["id"],
                               "place": th["loc"], "t": th["at"], "witnesses": [victim["id"]], "source_seq": th["seq"], "deed": "loss",
                               "cause": seen and seen["code"]})
        return staged, events, drafts

    def _present_at(self, staged: dict, events: list[dict], loc: str, seq: int, exclude=()) -> int:
        """How many living townsfolk were at `loc` just after event `seq` (causal S1, D5): where people are now, walked back
        through the moves, deaths and arrivals recorded since (the log after `seq`, then this turn's staged events)."""
        ents = staged["entities"]
        where = {k: e.get("loc") for k, e in ents.items() if e.get("type") == "npc"}
        alive = {k: e.get("status", "alive") == "alive" for k, e in ents.items() if e.get("type") == "npc"}
        head = self.store.head()[0]
        later = (self.store.events(seq + 1, head) if head > seq else []) + [e for e in events if e["seq"] > max(seq, head)]
        for e in reversed(later):
            if e["kind"] == "create_entity":
                where.pop((e["payload"].get("entity") or {}).get("id"), None)
                continue
            for c in e.get("changes", []):
                if c["entity"] in where and c["path"] == "loc":
                    where[c["entity"]] = c["before"]
                elif c["entity"] in alive and c["path"] == "status":
                    alive[c["entity"]] = (c["before"] or "alive") == "alive"
        return sum(1 for k, x in where.items() if x == loc and alive.get(k) and k not in exclude)  # a body is no bystander (SIM-12)

    SIMPLE = ("look", "move", "wait", "give", "inventory")

    def second_action(self, text: str, staged: dict, events: list[dict], out: M.Outcome, turn: int):
        """'X and then Y': both run in one scene when both are simple mechanical actions; otherwise Y is left
        for the player to send, so nothing is done in their name that they did not clearly ask for."""
        # D2 stage 1 (XS-16): the place the first action led to is caught up to now before the second is read, so it is
        # never resolved against people as they were days ago (someone the catch-up then records as dead)
        here = WORLD._settlement(self.region, staged["entities"][self.pc]["loc"])
        staged, events = self.sync(staged, events, here, cal.day(staged["clock"]), turn, until=staged["clock"])
        plan = getattr(out, "survival_plan", None)
        if plan and plan.get("book"):                      # the journey's booked costs (meals, tolls, a bed) are spent before
            staged, events = SURV._stage_plan(self, staged, events, turn, plan)   # the second action reads the pack; survival
            out.survival_plan = dict(plan, book=[])        # then stages none of them again
        first_state, triples = self.state, list(self._triples)
        # the second action is read against the turn's timeline after the first (step B5): the journey closed or still open
        # at its end (an arrival or a walk home closes it before survival saves the record), the PC where it left them
        tl = TL.for_turn(self, staged, events, out)
        w2 = self.world(TL.state_after(tl, staged))
        it2 = I.parse(text, self.scope(w2))
        craft2 = not isinstance(it2, I.Clarify) and self._craft_ready(w2, it2, text)   # a recipe craft whose materials are now in hand
        if isinstance(it2, I.Clarify) or (it2.verb not in self.SIMPLE and not craft2) or out.verb not in self.SIMPLE + ("buy",) or len(I.split_compound(text)) > 1 \
                or (it2.verb in IP.GATED and IP.judge(text, it2)[0] != "act"):   # phase 62: a second deed is done only if committed
            return staged, events, out, f"Not yet done: {text}. Send it as your next action."
        if out.verb == "buy" and it2.verb == "give" and not any(e["kind"] == "transfer" and (e.get("payload") or {}).get("to") == self.pc for e in events):
            return staged, events, out, ""                 # "buy bread for the guard": nothing was bought, so nothing is handed over from the PC's own pack
        self._intent2 = it2.to_dict()
        if SURV.journey_question(self, w2, it2, False):    # Realism: a journey asks how to go first; never walked unasked as a second action
            return staged, events, out, (f"Not yet done: {text}. A journey asks how you mean to go; send it as your next action "
                                         f"and you will be asked.")
        if getattr(w2, "survival", False) and it2.verb == "move" and tl.open_at_end:   # "go outside" too
            # on an open road the stage is the road's own turn: a second action carries neither its plan nor the journey record
            return staged, events, out, f"Not yet done: {text}. The road goes on its own turn; send it as your next action."
        self._staging = events                             # the first action's uncommitted payments count toward a debt too
        try:
            out2 = M.resolve(w2, it2, self.provider_for_turn())
        finally:
            self._staging = ()
        self.state = staged
        try:
            staged2, events2 = self.stage(out2, turn, auth={"verb": out2.verb, "attempt": craft2, "confirmed": False, "said": out2.pc_said})
        finally:
            self.state = first_state
        self._triples = triples + self._triples
        bad = AGN.authorised(events2, self.pc, out2.verb, out2.pc_said, set(out2.consent))
        if bad:
            raise ValueError("invariant: " + "; ".join(bad))
        self._checked |= {e["seq"] for e in events2}
        for e in events2:                                  # the second action's events rest on its own verb, also at the end
            self._ctx[e["seq"]] = (out2.verb, out2.pc_said, frozenset(out2.consent))
        n = len(out.beats)
        for i, b in enumerate(out2.beats, 1):
            old = b.id
            b.id = f"b{n + i}"
            if out2.stop == old:
                out2.stop = b.id
        out.beats += out2.beats
        out.stop = out2.stop
        out.pc_action = (out.pc_action + " " + out2.pc_action).strip()
        out.minutes += out2.minutes
        out.novelty = {k: out.novelty.get(k, 0) + out2.novelty.get(k, 0) for k in set(out.novelty) | set(out2.novelty)}
        out.lane = "express" if "express" in (out.lane, out2.lane) else out.lane
        return staged2, events + events2, out, ""

    @staticmethod
    def _craft_ready(w, it, text: str) -> bool:
        """A second deed that is a craft from the recipe book, with every material it needs in the pack after the first
        deed ("buy 1 cloth from the merchant and make a torch"): it runs in the same scene, rolled as any craft is."""
        from . import recipes as RCP, referee as RF
        if it.verb != "attempt" or (RF.family(text) or {}).get("name") != "craft":
            return False
        pl = RCP.plan(w, text)
        return bool(pl.get("recipe")) and pl.get("needs") is not None and not pl.get("why")

    def _recent_lines(self) -> list[str]:
        """The player's last six lines, newest first (what "craft the item" may point back to)."""
        out = []
        for sc in reversed(self.store.recent_scenes(6)):
            t = ((sc.get("meta") or {}).get("interpretation") or {}).get("text")
            if t:
                out.append(t)
        return out

    def mark_engaged(self, it: I.Intent) -> list[dict]:
        """Recent scene metadata for hook selection, with hooks counted as engaged when this or a later intent
        addressed the hook's source."""
        recent = [sc["meta"] for sc in self.store.recent_scenes(OPP.OP["cooldown_scenes"])]
        for m in recent:                                 # private copies: the store's memo must not learn this turn's targets
            m["hooks"] = [dict(h) for h in m.get("hooks", [])]   # before (or unless) it commits (W1-NA)
        targets = list(it.targets)
        for m in reversed(recent):
            for h in m.get("hooks", []):
                if OPP.engaged(h, targets):
                    h["engaged"] = True
            targets += m.get("intent", {}).get("targets", [])
        return recent

    def record_speech(self, staged: dict, events: list[dict], out: M.Outcome, segs: list[P.Segment], turn: int,
                      canon: dict[int, str] | None = None):
        """Every planned line an NPC spoke becomes an `utterance` event. An introduction counts only if the line contains
        the speaker's name; a line that fails the projector is dropped from canon (it was already shown, so it stays in the
        scene text, which is history but not world state). VAL-07 as amended by AG-2 (owner 2026-11-05): only the engine's
        planned utterances are canon and the narrator only phrases them. `canon` (narration.canon_speech) gives, per segment
        index, the words a narrated line records when they differ from the shown ones: the sentences that phrase the plan, or
        the plan's own line; "" for a line no plan has (never an utterance). Colour the narrator added stays on screen and is
        never recorded, indexed or recalled. A template fallback records its reported sentence, not a quote, and what the NPC
        tells the PC (`out.told`) is staged only when the shown line carried it."""
        plans = {b.id: getattr(b, "speech", None) or {} for b in out.beats}
        cursor = staged["clock"]
        rv, recorded = project.rules_version(), self.now_fn()
        shown = " ".join(x.text for x in segs).lower()
        delivered: set[str] = set()                       # claim ids the shown text carried
        if canon is None:                                  # set by _play for this turn's scene; used once
            canon = self.__dict__.pop("_speech_canon", None)
        if canon:                                          # AG-2: the recorded words of each narrated line (the screen keeps its own)
            segs = [P.Segment(s.kind, f'"{canon[i]}"', s.beat, s.speaker, s.source) if i in canon else s for i, s in enumerate(segs)]
        # W1-NF: one planned turn of speech is one utterance, however the narrator split it around narration, so how many
        # utterances canon holds depends on the plan, not on the narrator (VOY-5 c2)
        merged, first = [], {}
        for s in segs:
            if s.kind == "speech" and s.source in ("model", "plan") and s.speaker:
                key = (s.beat, s.speaker)
                if key in first:
                    prev = merged[first[key]]
                    joined = " ".join(x for x in (" ".join(P.QUOTED_RE.findall(t)) or t.strip('"') for t in (prev.text, s.text)) if x)
                    merged[first[key]] = P.Segment("speech", f'"{joined}"', prev.beat, prev.speaker, prev.source)
                    continue
                first[key] = len(merged)
            merged.append(s)
        for s in merged:
            pl0 = plans.get(s.beat or "", {})
            if s.source == "template" and pl0.get("speaker") and s.kind != "speech":
                s = P.Segment("speech", s.text, s.beat, pl0["speaker"], source="template")   # reported speech: the fallback's own words
            elif s.kind != "speech" or s.source not in ("model", "plan") or not s.speaker:
                continue
            reported = s.source == "template"
            if reported:                                  # the plan's own reported sentence, without a hook woven into the beat
                text = pl0["plain"] if pl0.get("plain") and pl0["plain"] in s.text else s.text.strip()
            else:
                text = " ".join(P.QUOTED_RE.findall(s.text)) or s.text.strip('"')
            if not text.strip():
                continue
            pl = plans.get(s.beat or "", {})
            npc = staged["entities"].get(s.speaker, {})
            short = npc.get("short") or npc.get("name", "").split()[0]
            payload = {"speaker": s.speaker, "listener": self.pc, "act": pl.get("act", "small_talk"),
                       "topic": (pl.get("topic_id") or pl.get("topic", ""))[:80], "text": text[:600]}
            if pl.get("introduce") and short and re.search(rf"\b{re.escape(short)}\b", shown, re.I):   # the name on screen (W1-NF: the runner discloses it)
                payload["introduce"] = True
            body = (pl.get("say", "").split(": ", 1)[1:] or [""])[0].lower().rstrip(".")   # what the plan tells, as the plain renders it
            carried = list(pl.get("claims") or []) if not reported or (body and body in shown) else []
            if reported:
                delivered.update(carried)
            else:                                         # a spoken line (the model's, held to its plan) carries its plan
                delivered.update(p["payload"].get("claim_id") for p in out.told
                                 if p["payload"].get("speaker", s.speaker) == s.speaker and not p.get("_carry"))
            if carried or pl.get("denied"):
                payload["claims"] = carried or pl.get("denied")
            seq = staged["seq"] + 1
            prompt = next((x for x in reversed(events) if x["kind"] == "utterance" and x["payload"]["speaker"] == self.pc), None)
            e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": cursor, "t_end": cursor, "kind": "utterance",
                 "participants": [{"id": s.speaker, "role": "actor"}, {"id": self.pc, "role": "target"}], "changes": [],
                 "visibility": "private" if prompt is not None and prompt.get("visibility") == "private" else "local",   # a whisper is answered low
                 "rules_version": rv, "semantics": project.SEMANTICS, "recorded_at": recorded,
                 "summary": f"{npc.get('name', s.speaker)} speaks"[:160], "payload": payload,
                 # a first introduction or a revealed secret is remembered for years; information for weeks; chatter briefly
                 "salience": 3 if payload.get("introduce") or payload["act"] == "reveal" else 2 if payload.get("claims") else 1,
                 "location_id": staged["entities"][self.pc]["loc"]}
            if prompt is not None:
                code = next((a["code"] for a in reversed(staged["events"]) if a["seq"] == prompt["seq"]), None)
                if code:
                    e["causes"] = [code]
            try:
                if chain.event_errors(e):
                    continue
                after = project.apply(staged, e)
                self._triples.append((staged, after, e))
                staged = after
                events.append(e)
            except project.ProjectError:
                continue
        words = set(P.words(shown))
        for prop in out.told:                             # tell and learn of what the line carried, after the line itself
            cid = prop["payload"]["claim_id"]
            src = staged["claims"].get(cid, {}).get("derived_from") or cid       # a misheard version of a carried claim
            if prop.get("_carry") is not None:            # told outside a plan (a custom explained): the shown text must say it
                body = KN.distinctive(prop["_carry"])
                if body and len(body & words) < min(2, len(body)):
                    continue
            elif cid not in delivered and src not in delivered:
                continue
            try:
                staged, e = self._raw(staged, prop["kind"], prop["payload"], cursor, cursor + prop["minutes"], turn,
                                      parts=[(x["id"], x["role"]) for x in prop["participants"]], loc=prop.get("location_id"),
                                      summary=prop["summary"], vis=prop["visibility"], salience=prop["salience"],
                                      causes=[staged["events"][-1]["code"]] if staged.get("events") else None)
                events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def adapt(self, staged: dict, events: list[dict], turn: int):
        """Habits and slow trait shifts earned by experience (phase 18), each citing the event that tipped it."""
        for prop in ADA.proposals(staged, staged["clock"]):
            if any(self.lagging(staged, x["id"], staged["clock"]) for x in prop["participants"]):
                continue                                 # D2 stage 1: proposed again once that far town has caught up
            cause = prop.pop("_cause_seq", None)
            code = next((x["code"] for x in reversed(staged["events"]) if x["seq"] == cause), None) if cause is not None else None
            try:
                staged, e = self._raw(staged, "adapt", prop["payload"], staged["clock"], staged["clock"], turn,
                                      parts=[(x["id"], x["role"]) for x in prop["participants"]],
                                      changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in prop["changes"]],
                                      summary=prop["summary"], vis="private", causes=[code] if code else None, salience=prop["salience"])
                events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def bond(self, staged: dict, events: list[dict], turn: int):
        """Relationship changes that follow from this turn's events (phase 15), each citing its cause."""
        # W1-NF (VOY-5 b2): time_bonds walks the relationships table, whose key order is insertion order in a running game but
        # sorted after a reopen from a checkpoint (canonical JSON); sorted here, the turn logs the same order either way
        bonds = REL.bond_triggers(staged, events, self.pc) + sorted(REL.time_bonds(staged, self.pc))
        # D2 stage 1: someone in a far town feels it once their town has caught up to now (they may have died meanwhile)
        staged, events = self._touch(staged, events, turn, [x for t in bonds for x in t[:2]], staged["clock"])
        for a, b, axis, delta, cause in bonds:
            if staged["entities"].get(a, {}).get("status") == "dead":      # the dead feel nothing: a lapsed debt to them moves no bond
                continue
            if REL.capped(staged, a, b, axis, delta, staged["clock"]):
                continue
            code = next((x["code"] for x in reversed(staged["events"]) if x["seq"] == cause), None)
            if code is None:
                continue
            seq = staged["seq"] + 1
            e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": staged["clock"], "t_end": staged["clock"],
                 "kind": "relate", "participants": [{"id": a, "role": "actor"}, {"id": b, "role": "target"}], "changes": [],
                 "visibility": "private", **project.stamp(), "recorded_at": self.now_fn(),
                 "summary": f"{axis} shifts", "salience": 1, "causes": [code],
                 "payload": {"a": a, "b": b, "axis": axis, "delta": delta, "reason_code": code}}
            try:
                after = project.apply(staged, e)
            except project.ProjectError:
                continue
            self._triples.append((staged, after, e))
            staged = after
            events.append(e)
        return staged, events

    def record_details(self, staged: dict, events: list[dict], segs: list[P.Segment], c: N.NarrationContract, turn: int, asked: str | None = None):
        """Valid, non-conflicting `[detail]` segments become `author` patches on the entity's details section, as non-mechanical
        descriptive facts only (AG-2b: narration never creates mechanics; D10b: narration never manufactures family): a look,
        sound or make of the entity itself (continuity.narrated_detail). A pet or a relative the narrator mentions is presentation
        only: never recorded, never a being, never a bond. A relative recorded in canon earlier (a campaign older than AG-2b) is
        made real only when the player's own words (`asked`) ask about that relation or the family (D10b).
        P1-1a (provenance plan, failure E): narration is never evidence, so a detail is recorded only about a person or place
        the PC perceives this turn, from canon (`perceived_now`), not from the contract's word alone; and only when, read as a
        sentence about its owner, it asserts no mechanical change (claims.detail_claims against the turn's catalogue) and no
        past deed (continuity.narrated_detail 'deed', 'history')."""
        allowed = set(c.continuity.get("allowed", [])) & self.perceived_now(staged, events)
        view = getattr(c, "facts", None) or CL.catalogue(events, staged, self.pc, before=self.state)
        n = 0
        for s in segs:
            if s.kind != "detail" or s.source != "model" or n >= CT.CR["max_details_per_scene"]:
                continue
            kv = CT.parse_detail(s)
            if kv is None or s.speaker not in allowed or s.speaker not in staged["entities"]:
                continue
            if s.speaker == self.pc or staged["entities"][s.speaker].get("type") == "pc":
                continue                                  # the PC's looks and past are the player's: narration never writes them (AGN7-07)
            have = CT.details(staged, s.speaker).get(kv[0])
            if have is not None:
                continue
            if CDX.kin_conflict(staged, s.speaker, kv[0], kv[1]):
                continue                                  # a narrated relative that contradicts canon kin is never recorded (D10b)
            if CT.narrated_detail(staged, s.speaker, kv[0], kv[1], self.seed, self.region):
                continue                                  # AG-2b: it reaches outside the entity (a person, kin, a being, a place, a sum ...)
            if CL.detail_claims(staged["entities"][s.speaker].get("name") or s.speaker, kv[0], kv[1], view,
                                getattr(c, "refs", None) or [], [staged["entities"][self.pc].get("name", "")]):
                continue                                  # P1-1a: "the door is now barred" is a mechanical claim, never a look
            seq = staged["seq"] + 1
            e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn, "t_start": staged["clock"], "t_end": staged["clock"],
                 "kind": "author", "participants": [], "changes": [], "visibility": "public", **project.stamp(),
                 "recorded_at": self.now_fn(), "summary": f"detail: {kv[0]}", "salience": 0,
                 "payload": {"entity": s.speaker, "section": "details", "patch": f"{kv[0]}: {kv[1]}"}}
            try:
                after = project.apply(staged, e)
            except project.ProjectError:
                continue
            self._triples.append((staged, after, e))
            staged = after
            events.append(e)
            n += 1
        if asked:                                         # a relative canon recorded earlier, asked about now (explicit establishment, D10b)
            talkers = [s.speaker for s in segs] + [b.get("speaker") for b in c.beats]           # whoever answers this turn
            for owner in dict.fromkeys(x for x in talkers if x in staged["entities"] and x != self.pc):
                if staged["entities"][owner].get("type") != "npc":
                    continue
                for key, val in sorted(CT.details(staged, owner).items()):
                    if CDX.CX["dependants"].get(key) == "kin" and CDX.asked_about(asked, key):
                        staged, events = self.promote_dependant(staged, events, owner, key, val, turn, None, "asked")
        return staged, events

    def perceived_now(self, staged: dict, events: list[dict]) -> set[str]:
        """P1-1a: who and what the PC perceives this turn, from canon: the place they are in, the living people there, and
        the actor, target or witness of any of this turn's events the PC perceived where they were or are (perception.perceivers,
        the rule the observation rows are written by), so someone who walked out of the scene still counts."""
        from .perception import perceivers
        ents = staged["entities"]
        here = ents[self.pc].get("loc")
        was = (self.state["entities"].get(self.pc) or {}).get("loc")
        out = {here} | {k for k, e in ents.items() if e.get("type") == "npc" and e.get("loc") == here and e.get("status", "alive") == "alive"}
        for ev in events:
            if ev.get("location_id") in (here, was) and self.pc in perceivers(staged, ev, ("npc", "pc")):
                out |= {p["id"] for p in ev.get("participants", []) if p["role"] in ("actor", "target", "witness")}
        return out - {None}

    def promote_dependant(self, staged, events, owner: str, key: str, value: str, turn: int, cause: dict | None, how: str | None = None):
        """A dependant recorded in canon (`value` is a canon detail line, never this turn's narration: AG-2b) becomes a real
        being, loved by its owner, only with an explicit establishment `how` (asked, met, world) and, for a relative, when canon
        kin do not contradict it (D10b); with none, nothing is made."""
        ent = CDX.dependant_from_detail(staged, self.region, owner, key, value, self.seed, how)
        if not ent:
            return staged, events
        try:
            code = staged["events"][-1]["code"]
            staged, e = self._raw(staged, "create_entity", {"entity": ent}, staged["clock"], staged["clock"], turn,
                                  summary=f"{ent['name']} is part of {staged['entities'][owner]['name']}'s life", vis="private",
                                  causes=[code])
            events.append(e)
            staged, e = self._raw(staged, "relate", {"a": owner, "b": ent["id"], "axis": "affection", "delta": CDX.CX["owner_affection"],
                                                     "reason_code": code}, staged["clock"], staged["clock"], turn,
                                  parts=[(owner, "actor"), (ent["id"], "target")], summary="affection", vis="private", causes=[code])
            events.append(e)
        except project.ProjectError:
            pass
        return staged, events

    def conditions(self, staged, events, out, turn: int):
        """Injuries (phase 32): new damage becomes a condition; rest trims recovery; due conditions heal or scar."""
        put = self._condition_put(turn)
        staged, events = self.wounds(staged, events, turn, [e for e in events if e["kind"] == "damage"])
        fam, band = (out.referee or {}).get("family"), (out.referee or {}).get("band")
        if fam == "rest" and band in ("success", "partial"):
            for cid, c in sorted(CDN.active(staged["entities"][self.pc]).items()):
                new = CDN.rested(c, staged["clock"])
                if new:
                    staged, e = put(staged, self.pc, cid, c, new, "rested", staged["clock"])
                    events.append(e)
        # a wound of someone in a settlement whose off-screen life lags heals in that town's catch-up (sync), in date order;
        # the PC's wound that a starving tick this turn reaches first heals a day later per tick (phase 47): survival,
        # which runs next, slows it, so it must not heal here first, however the wait is split. The ticks and the deadline
        # are the turn's timeline's (runtime/timeline.py, step B4): one tick list for conditions and survival
        return self.heal_due(staged, events, turn, TL.for_turn(self, staged, events, out))

    def heal_due(self, staged, events, turn: int, tl=None):
        """Due conditions heal or scar. With the turn's timeline `tl` (the conditions step, before survival), the PC's wound
        a starving tick reaches first waits for the slow survival will apply; without it (after survival added a forced
        sleep or a collapse, its slow already written into heals_t) the deadline is read as it stands."""
        return self._heal(staged, events, turn, [x for x in CDN.due(staged, staged["clock"]) if not self.lagging(staged, x[0], x[2]["heals_t"])
                                                 and not (tl is not None and x[0] == self.pc and tl.wound_deadline(x[1]) > staged["clock"])])

    def _condition_put(self, turn: int):
        def put(st, eid, cid, before, after, why, t):
            payload = {"entity": eid, "cid": cid, "status": after["status"], "kind": after["kind"], "site": after["site"], "why": why}
            return self._raw(st, "condition", payload, t, t, turn, parts=[(eid, "target")], changes=[(eid, f"conditions.{cid}", "set", before, after)],
                             loc=st["entities"][eid].get("loc"), summary=f"{after['kind']} ({after['site']}): {why}", vis="local",
                             salience=2 if why in ("damage", "scarred") else 1, causes=[st["events"][-1]["code"]] if why == "damage" else None)
        return put

    def wounds(self, staged, events, turn: int, damage: list[dict]):
        """Each damage event in `damage` becomes its condition (phase 32), once: the conditions step runs it over the
        turn's damage so far, and the peoples tail (a forced sleep's sunlight or moonrise, after the conditions step ran)
        over the damage it added. A damage whose condition exists already is skipped."""
        put = self._condition_put(turn)
        for ev in damage:
            made = CDN.from_damage(staged, ev, self.seed, flags=DIFF.flags(self))
            if made and made["cid"] not in (staged["entities"][made["entity"]].get("conditions") or {}):
                try:
                    staged, e = put(staged, made["entity"], made["cid"], None, made["condition"], "damage", ev["t_end"])
                    events.append(e)
                except project.ProjectError:
                    pass
        return staged, events

    def _heal(self, staged, events, turn: int, due):
        """Conditions whose healing time has come heal or scar, and the hit points they cost come back (phase 32)."""
        for eid, cid, c in due:
            sev = CDN.SEVERITIES.get(c["kind"], {})
            new = dict(c, status="scar" if sev.get("scar") else "healed")
            why = "scarred" if sev.get("scar") else "healed"
            payload = {"entity": eid, "cid": cid, "status": new["status"], "kind": new["kind"], "site": new["site"], "why": why}
            try:
                staged, e = self._raw(staged, "condition", payload, c["heals_t"], c["heals_t"], turn, parts=[(eid, "target")],
                                      changes=[(eid, f"conditions.{cid}", "set", c, new)], loc=staged["entities"][eid].get("loc"),
                                      summary=f"{new['kind']} ({new['site']}): {why}", vis="local", salience=2 if why == "scarred" else 1)
                events.append(e)
                ent = staged["entities"][eid]
                cap = ent.get("hp_max") or ((ent.get("hp") or 0) + c.get("amount", 0))
                back = min(c.get("amount", 0), cap - (ent.get("hp") or 0))
                if back > 0:                                 # the hit points the injury cost come back as it heals
                    staged, e = self._raw(staged, "heal", {"entity": eid, "amount": back, "source": "healing"}, c["heals_t"], c["heals_t"],
                                          turn, parts=[(eid, "target")], changes=[(eid, "hp", "inc", ent["hp"], ent["hp"] + back)],
                                          loc=ent.get("loc"), summary=f"{ent['name']} has healed", vis="local")
                    events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def justice(self, staged, events, out, turn: int):
        """The watch (phase 39): reports, investigation, cases, warrants, NPC arrests, exposed false reports, and a
        watch member confronting the PC. Everything here is what the watch learned through people."""
        from .personality import traits
        from .world import _rand, _settlement
        t1 = staged["clock"]
        day = t1 // 1440
        # D2 stage 1: the watch acts wherever it has business (reports, cases, mysteries, false reports), now; every such
        # town is caught up to now first, so it never acts on people as they were days ago
        staged, events = self._sync_towns(staged, events, turn, CON.watch_towns(staged), t1)
        ents = staged["entities"]

        def raw(kind, payload, parts=(), changes=(), summary="", vis="private", loc=None, at=None, minutes=0):
            nonlocal staged
            at = staged["clock"] if at is None else at
            staged, e = self._raw(staged, kind, payload, at, at + minutes, turn, parts=parts, changes=changes, loc=loc, summary=summary, vis=vis)
            events.append(e)
            return e

        def fx(e, at):
            """Stage an event the effect core built (effects.py) at `at`."""
            return raw(e["kind"], e["payload"], parts=[(p["id"], p["role"]) for p in e["participants"]],
                       changes=[tuple(c[k] for k in ("entity", "path", "op", "before", "after")) for c in e["changes"]],
                       summary=e["summary"], vis=e["visibility"], loc=e.get("location_id"), at=at)

        turn_index: dict = {}                                 # this turn's belief index, once built (step 1)

        def tell(holder, member, cid, at=None):
            """`at`: when the report reached the watch (from history; causal S2 fix), else now."""
            if not WATCH._holds(staged, member, cid):
                raw("tell", {"speaker": holder, "listener": member, "claim_id": cid, "stance_asserted": "true"},
                    parts=[(holder, "actor"), (member, "target")], summary="someone reports to the watch", at=at)
                got = WATCH._holds(staged, member, cid)
                if got and "by_claim" in turn_index:           # keep this turn's index of beliefs current (causal S2 fix)
                    turn_index["by_claim"].setdefault(cid, []).append(got)
                return
            mine = WATCH._holds(staged, holder, cid)          # a second eyewitness: their own statement corroborates
            if not mine or mine["source_kind"] != "witnessed" or WATCH._holds(staged, member, cid)["source_kind"].endswith(":" + holder) or \
                    any(c.get("of") == cid and c.get("by") == holder for c in staged["claims"].values()):
                return
            c = staged["claims"][cid]
            nc = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
            raw("claim", {"id": f"CLM-{nc:06d}", "statement": WATCH.WT["statements"]["testimony"].format(actor=ents[holder]["name"],
                                                                                                         statement=c["statement"])[:400],
                          "truth": c["truth"], "sensitivity": "private", "about": c["about"], "kind": "testimony", "deed": c["deed"],
                          "by": holder, "of": cid, "origin": c.get("origin") or {"place": ents[holder]["loc"], "t": t1}},
                summary="a second witness gives a statement", at=at)
            raw("learn", {"entity": member, "claim_id": f"CLM-{nc:06d}", "route": "told_by"}, parts=[(member, "actor")],
                summary="the watch takes a statement", at=at)
        fled = (out.referee or {}).get("family") == "flee" and WATCH.confronted(staged, self.pc)
        if fled:                                               # running from the watch (phase 39)
            case = WATCH.confronted(staged, self.pc)
            if out.referee.get("band") in ("success", "partial"):
                d = ents[case].get("demand")
                raw("thread_update", {"thread": case, "stage": "warrant", "note": "the PC fled"},
                    changes=[(case, "stage", "set", "confronted", "warrant"), (case, "demand", "set", d, dict(d or {}, fled=True))],
                    summary="the PC flees the watch", vis="local")
                nc = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
                here = ents[self.pc]["loc"]
                raw("claim", {"id": f"CLM-{nc:06d}", "statement": WATCH.WT["statements"]["fled"].format(actor=ents[self.pc]["name"],
                                                                                                       place=ents[here]["name"]),
                              "truth": "true", "sensitivity": "local", "about": self.pc, "kind": "incident", "deed": "fled",
                              "origin": {"place": here, "t": t1}}, summary="word of it gets about", vis="public")
                from . import region as R
                watched = {e.get("loc") for e in ents.values() if WATCH.is_watch(e)}
                away = next((x["id"] for x in R.settlement_of(self.region, here)["sites"] if x["id"] not in watched | {here}
                             and x["id"] in ents), None)
                if away:                                       # the PC gets clear of the watchman
                    raw("move", {"entity": self.pc, "from": here, "to": away, "mode": "walk"}, parts=[(self.pc, "actor")],
                        changes=[(self.pc, "loc", "set", here, away)], summary="the PC runs from the watch", vis="local", loc=away, minutes=5)
            else:
                for p in WATCH.custody(self.world(staged), case, (ents[case].get("demand") or {}).get("step") == "banish"):
                    raw(p["kind"], p["payload"], parts=[(x["id"], x["role"]) for x in p["participants"]],
                        changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                        summary=p["summary"], vis=p.get("visibility", "local"), loc=p.get("location_id"), minutes=p.get("minutes", 0))
            ents = staged["entities"]
        suspects: set[str] = set()
        # 1. reports by victims and witnesses who hold a crime claim
        hist = self._history(staged, events)
        made = WATCH.reports_made(staged)                     # who has reported what: once per turn, kept up to date below
        ms_of: dict = {}                                      # each town's watch, worked out once this step
        houses: dict = {}
        by_claim: dict[str, list] = {}
        for b in staged.get("beliefs", []):
            if b["valid_to"] is None:
                by_claim.setdefault(b["claim_id"], []).append(b)
        turn_index["by_claim"] = by_claim
        for cid in WATCH.crime_claims(staged):
            c = staged["claims"][cid]
            town = _settlement(self.region, (c.get("origin") or {}).get("place") or ents.get(c["about"], {}).get("loc") or "")
            if town not in ms_of:
                ms_of[town] = WATCH.members(staged, self.region, town)
            ms = ms_of[town]
            if not ms or c.get("about") not in ents:
                continue
            suspects.add(c["about"])
            for b in list(by_claim.get(cid, [])):
                h = b["holder_id"]
                if h in ms or h == c["about"] or ents.get(h, {}).get("type") != "npc" or ents[h].get("status", "alive") != "alive":
                    continue                                   # only the living report
                tr = traits(ents[h], self.seed)
                p = WATCH.WT["report_base"] + sum(w * tr.get(k, 0) for k, w in WATCH.WT["report_trait"].items())
                if (h, cid) in made:
                    continue                                   # a holder reports a claim to the watch once, to whichever member
                r = WATCH.report_route(staged, self.region, h, ms, b["valid_from"], t1, hist.learned_where(staged, b, c), houses)   # D6
                if not r:
                    continue
                draw = _rand(self.seed, "report", c.get("of") or cid, h)      # one draw per deed (S2: keyed by its event claim)
                at = r[1] if draw < p else None
                if at is None and draw < p + WATCH.UC["bounty_report_bonus"]:
                    # causal S2: a bounty brings those who know who did it forward, from when it is in effect (S2 fix: the
                    # report is never dated before the bounty that prompted it)
                    at = WATCH.bounty_from(staged, town, c.get("deed"), r[1], t1)
                if at is not None:
                    try:
                        tell(h, r[0], cid, at)
                        made.add((h, cid))
                    except project.ProjectError:
                        pass
        # 2. investigation of open mysteries the watch has heard of
        for tid in MYS.open_mysteries(staged):
            cl = MYS.clues(staged, tid)
            site = ents[tid].get("site")
            town = _settlement(self.region, site or "")
            ms = WATCH.members(staged, self.region, town)
            if not ms or ents[tid].get("participants") == [self.pc]:
                continue                                       # the PC's own losses are theirs to pursue
            ann = cl.get("announce")
            victim = staged["claims"][ann]["about"] if ann else None
            if ann and not any(WATCH._holds(staged, m, ann) for m in ms) and victim in ents and ents[victim].get("status", "alive") == "alive":
                mine = WATCH._holds(staged, victim, ann)
                r = WATCH.report_route(staged, self.region, victim, ms, mine["valid_from"] if mine else t1, t1,
                                       hist.learned_where(staged, mine, staged["claims"][ann]) if mine else None)
                m = r[0] if r else None
                try:
                    if m:
                        tell(victim, m, ann, r[1])             # the victim reports the crime, in person (causal S1, D6)
                except project.ProjectError:
                    pass
            reported = [WATCH._holds(staged, m, ann) for m in ms] if ann else []
            reported = [b for b in reported if b]
            leads = {cid for role, cid in cl.items() if role not in ("truth", "announce", "physical")}
            led_today = any(b["claim_id"] in leads and b["holder_id"] in ms and b["valid_from"] // 1440 == day
                            for b in staged.get("beliefs", []))           # derived: the day of the last lead gathered
            if reported and not led_today and min(b["valid_from"] for b in reported) // 1440 < day and \
                    _rand(self.seed, "investigate", tid, day) < WATCH.WT["investigate_daily"]:
                # one lead a day at most, starting the day after the report: investigations take time
                for role, cid in sorted(cl.items()):
                    if role in ("truth", "announce", "physical") or any(WATCH._holds(staged, m, cid) for m in ms):
                        continue
                    holders = [b["holder_id"] for b in staged.get("beliefs", []) if b["claim_id"] == cid and b["valid_to"] is None
                               and ents.get(b["holder_id"], {}).get("type") == "npc" and b["holder_id"] not in ms
                               and ents[b["holder_id"]].get("status", "alive") == "alive"]
                    if holders:
                        try:
                            tell(holders[0], ms[0], cid)
                        except project.ProjectError:
                            pass
                        break
                # causal S1, D4: the watch suspects whom the clues it holds point at, never whom the hidden truth names (a
                # red herring the watch has been told of is pursued like any lead; the culprit only once a clue against them
                # is held). Only on a day it works the case, as before S1: a clue a member already held never has the
                # first report jail anyone the same day.
                for role, cid in sorted(cl.items()):
                    who = staged["claims"][cid].get("about")
                    if role in MYS.MY["weights"] and who in ents and any(WATCH._holds(staged, m, cid) for m in ms):
                        suspects.add(who)
        # 2b. causal S2: crimes the watch knows of whose doer it cannot name
        self._unknown_cases(lambda: staged, raw, fx, tell, hist, made, ms_of, houses, by_claim, suspects)
        ents = staged["entities"]
        # 3. cases and warrants
        for s in sorted(suspects):
            if s not in ents or ents[s].get("status", "alive") != "alive":
                continue
            town = _settlement(self.region, ents[s].get("loc") or "")
            for cand_town in {town} | {_settlement(self.region, (staged["claims"][c].get("origin") or {}).get("place") or "")
                                       for c in WATCH.crime_claims(staged, s)}:
                if not cand_town or not WATCH.members(staged, self.region, cand_town):
                    continue
                ev_ = WATCH.evidence(staged, self.region, cand_town, s)
                open_ = [k for k in WATCH.cases(staged, s) if ents[k].get("town") == cand_town]
                if ev_ <= 0:
                    continue
                if not open_:
                    deeds = [staged["claims"][c]["deed"] for c in WATCH.live_claims(staged, s, cand_town)] or ["theft"]
                    n = 1 + max([int(k.split("-")[1]) for k in ents if k.startswith("THR-")] or [0])
                    raw("create_entity", {"entity": {"id": f"THR-{n:06d}", "type": "thread", "kind": "case", "name": "a case for the watch",
                                                     "scope": "local", "stage": "open", "participants": [], "visibility": "private",
                                                     "suspect": s, "deed": deeds[0], "severity": WATCH.WT["crime_deeds"].get(deeds[0], 1),
                                                     "town": cand_town, "heat": 1, "clock": 0}}, summary="the watch opens a case")
                    ents = staged["entities"]
                    open_ = [f"THR-{n:06d}"]
                case = open_[0]
                if ents[case]["stage"] == "open" and ev_ >= WATCH.WT["warrant_at"]:
                    raw("thread_update", {"thread": case, "stage": "warrant", "note": "evidence enough"},
                        changes=[(case, "stage", "set", "open", "warrant")], summary="the watch issues a warrant", vis="local")
                    ents = staged["entities"]
                # 4. an NPC suspect is arrested. A town's watch arrests only someone in its own town (XS-15, SIM-03): the
                # warrant stands until they come, so nobody is carried between towns faster than the road allows.
                if ents[case]["stage"] == "warrant" and s != self.pc and _settlement(self.region, ents[s].get("loc") or "") == cand_town:
                    house = WATCH.watch_house(staged, self.region, cand_town)
                    if house and ents[s]["loc"] != house:
                        raw("move", {"entity": s, "from": ents[s]["loc"], "to": house, "mode": "carried"}, parts=[(s, "actor")],
                            changes=[(s, "loc", "set", ents[s]["loc"], house)], summary=f"the watch takes {ents[s]['name']} away", vis="local", loc=house)
                    e = WATCH.sentence_ev(staged, case, "jailed", s, cand_town, t1, t1 + WATCH.WT["npc_jail_days"] * 1440)
                    raw(e["kind"], e["payload"], parts=[(s, "target")], changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in e["changes"]],
                        summary=e["summary"], vis="local", loc=house)
                    ms_town = WATCH.members(staged, self.region, cand_town)
                    for tid in MYS.open_mysteries(staged):
                        cl = MYS.clues(staged, tid)
                        if staged["claims"][cl["truth"]]["about"] != s:
                            continue
                        # the arrest solves the mystery only if it is for that crime: this watch holds one of its clues
                        # against `s` (what WATCH.evidence counts). An arrest for something else leaves it open, and
                        # the PC's own burglary theirs to pursue and accuse (XS-06, QST-15).
                        if not any(r != "truth" and staged["claims"][c].get("about") == s and any(WATCH._holds(staged, m_, c) for m_ in ms_town)
                                   for r, c in cl.items()):
                            continue
                        raw("thread_update", {"thread": tid, "stage": "solved_by_watch", "note": "the watch arrested the thief"},
                            changes=[(tid, "stage", "set", "open", "solved_by_watch")], summary="the watch solves the case", vis="local")
                        thr = staged["entities"][tid]
                        iid, victim = thr.get("item_id"), (thr.get("participants") or [None])[0]
                        held = staged["entities"][s].get("inventory", {}).get(iid) if iid else None
                        if held and victim in staged["entities"]:          # what was stolen goes back to whom it was taken from
                            from .home import what
                            mine = staged["entities"][victim].get("inventory", {}).get(iid)
                            raw("transfer", {**what(iid), "qty": 1, "from": s, "to": victim, "method": "recovery"},
                                parts=[(x, "actor") for x in ms_town if x != s][:1] + [(s, "target"), (victim, "target")],
                                changes=[(s, f"inventory.{iid}", "inc", held, held - 1), (victim, f"inventory.{iid}", "inc", mine, (mine or 0) + 1)],
                                summary="the watch returns the stolen thing", vis="private", loc=staged["entities"][victim].get("loc"))
                    nc = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
                    raw("claim", {"id": f"CLM-{nc:06d}", "statement": WATCH.WT["statements"]["arrested"].format(target=ents[s]["name"],
                                                                                                                crime=ents[case].get("deed", "a crime")),
                                  "truth": "true", "sensitivity": "public", "about": s, "kind": "news", "origin": {"place": house or cand_town, "t": t1}},
                        summary="news of an arrest", vis="public")
                    ents = staged["entities"]
        # 5. false reports come out: the report stops counting, the framed person's case is dropped, the reporter is charged
        gone = WATCH.exposed(staged)
        for cid, c in sorted(staged.get("claims", {}).items()):
            if c.get("kind") != "report" or c.get("truth") != "false" or cid in gone or c.get("by") not in ents or \
                    _rand(self.seed, "frame", cid, day) >= WATCH.WT["frame_detect_daily"]:
                continue
            town = _settlement(self.region, (c.get("origin") or {}).get("place") or "")
            if not WATCH.members(staged, self.region, town):
                continue
            by, target = c["by"], c["about"]
            nc = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
            raw("claim", {"id": f"CLM-{nc:06d}", "statement": WATCH.WT["statements"]["exposed"].format(actor=ents[by]["name"], target=ents[target]["name"]),
                          "truth": "true", "sensitivity": "local", "about": by, "kind": "incident", "deed": "false_report", "exposes": cid,
                          "origin": {"place": (c.get("origin") or {}).get("place") or town, "t": t1}, "derived_from": cid},
                summary="a false report comes out", vis="local")
            for m in WATCH.members(staged, self.region, town):    # the exposure supersedes the report in the watch's beliefs
                if WATCH._holds(staged, m, cid):
                    raw("learn", {"entity": m, "claim_id": f"CLM-{nc:06d}", "route": "witnessed"}, parts=[(m, "actor")],
                        summary="the watch learns a report was false")
            for k in WATCH.cases(staged, target, open_only=False):
                if ents[k].get("deed") == c["deed"] and ents[k]["stage"] in ("open", "warrant", "confronted", "jailed") and \
                        WATCH.evidence(staged, self.region, ents[k].get("town"), target) < WATCH.WT["warrant_at"]:
                    e = WATCH.sentence_ev(staged, k, "dropped", target, ents[k].get("town"), t1)
                    ch = [(x["entity"], x["path"], x["op"], x["before"], x["after"]) for x in e["changes"]]
                    if (ents[target].get("jailed_until") or 0) > t1:
                        ch.append((target, "jailed_until", "set", ents[target]["jailed_until"], t1))
                    raw(e["kind"], e["payload"], parts=[(target, "target")], changes=ch, summary="the watch drops a charge", vis="local")
                    ents = staged["entities"]
            if not [k for k in WATCH.cases(staged, by) if ents[k].get("deed") == "false_report"]:
                n = 1 + max([int(k.split("-")[1]) for k in ents if k.startswith("THR-")] or [0])
                raw("create_entity", {"entity": {"id": f"THR-{n:06d}", "type": "thread", "kind": "case", "name": "a case for the watch",
                                                 "scope": "local", "stage": "warrant", "participants": [], "visibility": "private",
                                                 "suspect": by, "deed": "false_report", "severity": 1, "town": town, "heat": 1, "clock": 0}},
                    summary="the watch finds a report was false")
            ents = staged["entities"]
        # 6. a demand left unpaid lapses back to a warrant, one step harsher (docs/systems/39_watch.md); a watch member
        # here confronts the PC
        for case, old_d, new_d in WATCH.lapsed(staged, self.pc, t1):
            raw("thread_update", {"thread": case, "stage": "warrant", "note": "the demand went unpaid"},
                changes=[(case, "stage", "set", "confronted", "warrant"), (case, "demand", "set", old_d, new_d)],
                summary="the watch's demand goes unpaid", vis="local")
        ents = staged["entities"]
        here = ents[self.pc]["loc"]
        for case in WATCH.cases(staged, self.pc):
            if ents[case]["stage"] != "warrant" or fled:
                continue
            m = next((p["id"] for p in self.world(staged).present() if WATCH.is_watch(p)), None)
            if not m:
                break
            step, fine = WATCH.demand(staged, ents[case], self.pc)
            if step == "warning":
                e = WATCH.sentence_ev(staged, case, "warned", self.pc, ents[case]["town"], t1)
                raw(e["kind"], e["payload"], parts=[(self.pc, "target"), (m, "actor")],
                    changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in e["changes"]], summary=e["summary"], vis="local", loc=here)
                fact, plain = "a watchman stops the PC and gives a stern warning about the complaint against them; this time it ends there", \
                    "A watchman stops you with a stern warning."
            else:
                raw("thread_update", {"thread": case, "stage": "confronted", "note": f"{step}:{fine}"},
                    changes=[(case, "stage", "set", "warrant", "confronted"), (case, "demand", "set", ents[case].get("demand"),
                                                                                {"step": step, "fine": fine, "by": m, "at": t1,
                                                                                 **({"escalated": ents[case]["demand"]["escalated"]}
                                                                                    if (ents[case].get("demand") or {}).get("escalated") else {})})],
                    summary="the watch confronts the PC", vis="local", loc=here)
                fact, plain = (f"a watchman stops the PC over the charge of {ents[case].get('deed', 'a crime').replace('_', ' ')} and demands a fine of "
                               f"{fine} copper; refusing means the cells" + (" and banishment" if step == "banish" else "")), \
                    f"A watchman stops you and demands {fine} copper."
            n = len(out.beats) + 1
            who = staged["entities"][m]
            out.beats.append(M.Beat(f"b{n}", "npc", fact, plain, anchors=["watch", who.get("pronoun", "")], speaker=m))
            out.stop = f"b{n}"
            ents = staged["entities"]
            break
        return staged, events

    def home_life(self, staged, events, turn: int):
        """The PC's room (phase 36): rent falls due and lapses; an empty room can be burgled; the PC finds out on return."""
        from . import home as HOME
        from .world import _rand
        h = HOME.home(staged, self.pc)
        if not h:
            return staged, events
        t0, t1 = self.state["clock"], staged["clock"]
        ents = staged["entities"]
        live = lambda x: x and ents.get(x, {}).get("status", "alive") == "alive"  # noqa: E731
        keeper = h["landlord"] if live(h["landlord"]) else next(            # a dead landlord's heir keeps the house
            (k for k, e in sorted(ents.items()) if e.get("heir_of") == h["landlord"] and live(k)), None)
        if h["status"] == "rented" and t1 > h["paid_until"] + HOME.HM["grace_days"] * 1440:
            new = dict(h, status="lapsed")
            at = h["paid_until"] + HOME.HM["grace_days"] * 1440
            if keeper:                                    # the landlord's town is brought up to that day before the lapse
                staged, events = self._touch(staged, events, turn, [keeper], at)   # touches them (XS-08, D2 late sync)
                ents = staged["entities"]
            staged, e = self._raw(staged, "tenancy", {"entity": self.pc, **new}, at, at, turn,
                                  parts=[(self.pc, "target")] + ([(keeper, "actor")] if keeper else []),
                                  changes=[(self.pc, "home", "set", h, new)], loc=h["loc"],
                                  summary="the rent goes unpaid" if keeper else "the tenancy ends: nobody is left to take the rent",
                                  vis="private", salience=2)
            events.append(e)
            if keeper:   # a default only when someone living was owed the rent: with the landlord dead and no heir, nobody
                         # could be paid, so the room simply closes and nothing is said of the PC (XS-07)
                n = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
                cid = f"CLM-{n:06d}"
                staged, e = self._raw(staged, "claim", {"id": cid, "statement": f"{staged['entities'][self.pc]['name']} skipped out on the rent at {staged['entities'][h['loc']]['name']}",
                                                        "truth": "true", "sensitivity": "local", "about": self.pc, "kind": "incident", "deed": "default",
                                                        "origin": {"place": h["loc"], "t": at}}, at, at, turn, summary="word of it gets about", vis="public")
                events.append(e)
                staged, e = self._raw(staged, "learn", {"entity": keeper, "claim_id": cid, "route": "witnessed"}, at, at, turn,
                                      parts=[(keeper, "actor")], summary="the landlord knows", vis="private")
                events.append(e)
            h = new
        sid = HOME.stash_id(staged, self.pc)
        stash = staged["entities"].get(sid, {}) if sid else {}
        goods = sorted((k for k, v in (stash.get("inventory") or {}).items() if v), key=lambda k: (not k.startswith("ITM-"), k))
        away = staged["entities"][self.pc]["loc"] != h["loc"]
        rate = HOME.HM["burglary_daily_lapsed"] if h["status"] == "lapsed" else HOME.HM["burglary_daily"]
        if goods and away and not any(e.get("type") == "thread" and e.get("kind") == "mystery" and e.get("stage") == "open"
                                      and e.get("participants") == [self.pc] for e in staged["entities"].values()):
            for d in range(t0 // 1440, t1 // 1440 + 1):       # each 02:00 inside (t0, t1], whatever the turn length
                at = d * 1440 + 120
                if not (t0 < at <= t1) or _rand(self.seed, "burglary", d) >= rate:
                    continue
                from .personality import traits
                # nobody in the cells (XS-14) and nobody kept to a sickbed can be out at night taking things
                town = [e for e in staged["entities"].values() if e.get("type") == "npc" and e["id"] not in (h["landlord"], keeper)
                        and e.get("status", "alive") == "alive" and CQ._settlement(self.region, e.get("loc") or "") == CQ._settlement(self.region, h["loc"])
                        and (e.get("jailed_until") or 0) <= at and (e.get("illness") or {}).get("stage") not in ("bedridden", "dying")]
                if not town:
                    break
                thief = min(town, key=lambda e: (traits(e, self.seed).get("honesty", 0), e["id"]))["id"]
                item = goods[0]
                have, theirs = stash["inventory"][item], staged["entities"][thief].get("inventory", {}).get(item)
                staged, e = self._raw(staged, "transfer", {**HOME.what(item), "qty": 1, "from": sid, "to": thief, "method": "theft"}, at, at, turn,
                                      parts=[(thief, "actor")], changes=[(sid, f"inventory.{item}", "inc", have, have - 1),
                                                                         (thief, f"inventory.{item}", "inc", theirs, (theirs or 0) + 1)],
                                      loc=h["loc"], summary="something goes missing", vis="private")
                events.append(e)
                witness = keeper or next((e["id"] for e in town if e["id"] != thief), None)
                if not witness:
                    break
                for be in MYS.burglary(staged, self.seed, self.pc, thief, item, h["loc"], witness, at, turn, self.now_fn()):
                    before, staged = staged, project.apply(staged, be)
                    self._triples.append((before, staged, be))
                    events.append(be)
                break
        if not away:                                         # back home: the PC sees what is missing
            for tid, e in sorted(staged["entities"].items()):
                if e.get("type") == "thread" and e.get("kind") == "mystery" and e.get("participants") == [self.pc] and e.get("stage") == "open":
                    ann = MYS.clues(staged, tid).get("announce")
                    if ann and not MYS._holds(staged, self.pc, ann):
                        staged, ev_ = self._raw(staged, "learn", {"entity": self.pc, "claim_id": ann, "route": "witnessed"}, t1, t1, turn,
                                                parts=[(self.pc, "actor")], summary="the PC finds something missing", vis="private", loc=h["loc"])
                        events.append(ev_)
        return staged, events

    def dependant_life(self, staged, events, turn: int):
        """Animals die off-screen; the owner knows, the PC only if there (phase 31)."""
        for d in CDX.dependant_deaths(staged, self.state["clock"], staged["clock"], self.seed):
            c = staged["entities"][d["entity"]]
            owner = staged["entities"].get(c.get("kin_of"), {})
            loc = c.get("loc")
            here = [x["id"] for x in staged["entities"].values() if x.get("type") in ("npc", "pc") and x.get("loc") == loc
                    and x.get("status", "alive") == "alive" and not SURV.away_on_road(staged, x)]
            try:
                staged, e = self._raw(staged, "status_change", {"entity": c["id"], "from": "alive", "to": "dead"}, d["at"], d["at"], turn,
                                      parts=[(c["id"], "target")] + [(x, "witness") for x in here], loc=loc,
                                      changes=[(c["id"], "status", "set", "alive", "dead")],
                                      summary=f"{c['name']} dies", vis="local", salience=3)
                events.append(e)
                code = staged["events"][-1]["code"]
                n = 1 + max([int(k.split("-")[1]) for k in staged.get("claims", {})] or [0])
                cid = f"CLM-{n:06d}"
                staged, e = self._raw(staged, "claim", {"id": cid, "statement": CDX.loss_statement(staged, c), "truth": "true",
                                                        "sensitivity": "local", "about": c["id"], "kind": "loss",
                                                        "origin": {"place": loc, "t": d["at"]}}, d["at"], d["at"], turn,
                                      summary="a loss", vis="private", causes=[code])
                events.append(e)
                alive = owner and owner.get("status", "alive") == "alive"
                for wid in sorted(set(here) | ({owner["id"]} if alive else set())):   # a living owner always finds out
                    staged, e = self._raw(staged, "learn", {"entity": wid, "claim_id": cid, "route": "witnessed"}, d["at"], d["at"], turn,
                                          parts=[(wid, "actor")], summary="someone learns of a loss", vis="private", causes=[code])
                    events.append(e)
            except project.ProjectError:
                continue
        return staged, events

    def contract(self, out: M.Outcome, it: I.Intent, staged: dict, text: str, pace: PACE.PacePlan,
                 events: list[dict] | None = None) -> N.NarrationContract:
        w = self.world(staged)
        here = w.here()
        present = w.present()
        refs = []
        acts = {b.speaker: b.speech.get("act") for b in out.beats if b.speaker and b.speech}
        for p in present:
            known = w.met(p["id"])
            env = AFF.envelope(staged, p["id"], staged["clock"], self.pc, len(present) > 1)
            shown = WILL.shown(WILL.stance(w, p), env.get("shown", []), acts.get(p["id"])) if env.get("shown") else []   # PIPE-08
            refs.append({"id": p["id"], "full": p["name"], "short": p.get("short") or p["name"].split()[0],
                         "pronoun": p.get("pronoun", "they"), "epithet": f"the {p.get('role') or 'stranger'}", "known": known,
                         "manner": ", ".join([_an(x) for x in shown] + ([LIFE.signal(p)] if LIFE.signal(p) else [])),
                         "stance": POR.describe(staged, p["id"], self.pc, self.memory.db, self.region)["text"]})   # independent of name visibility (CTX7-03)
        parent = staged["entities"].get(here.get("parent", ""), {})
        now = staged["clock"]
        weather = cal.weather(self.seed, cal.day(now))
        visit = CTX.visit_history(self.memory, w, here["id"], self.state["entities"][self.pc]["loc"] if out.verb == "move" else None)
        visit_before = RCL.last_visit(self.memory, w, here["id"]) if out.verb == "move" else None
        if out.verb == "move" and visit.first:
            familiarity = "first_visit"
        elif visit_before and now - visit_before["last_t"] > N.NR["familiar_revisit_minutes"]:
            familiarity = "return_after_absence"
        else:
            familiarity = "familiar"
        habit = RCL.visit_habit(visit_before, [p["name"] for p in present if w.met(p["id"])])
        location = (f"{here['name']}: {here.get('kind', 'place')}"
                    + (f" ({', '.join(here.get('tags', []))})" if here.get("tags") else "")
                    + (f" in {parent['name']}" if parent.get("name") else "")
                    + (f". {cal.date(now)['part'].capitalize()}, {weather['state']}, about {PL.local_temp(self.seed, self.region, here['id'], weather)} C."
                       if PL.open_air(self.region, here["id"]) or not PL.known(self.region, here["id"]) else     # under a roof the weather is outside (ENV-04)
                       f". {cal.date(now)['part'].capitalize()}, indoors, about {PL.local_temp(self.seed, self.region, here['id'], weather)} C; "
                       f"outside it is {weather['state']}."))
        recent = self.store.recent_scenes(N.NR["sense_window"])
        used = [s for sc in recent for s in sc["meta"].get("senses", [])]
        sense = None if pace.mode == "compress" else PL.pick_sense(   # place-led sense (WLD5-20); none on compressed turns (PRS-10)
            PL.profile(self.seed, self.region, here["id"]) if PL.known(self.region, here["id"]) else {"signature_sense": "sound"},
            weather["state"], cal.date(now)["part"], used, sum(1 for sc in recent if not sc["meta"].get("senses")))
        narrated = [sc for sc in recent if sc["meta"].get("lane")]   # never the seed card or a correction (ARC-04)
        tail = N.angle_safe(" ".join(P.sentences(narrated[-1]["text"])[-2:])[-400:]) if narrated else ""
        lane = out.lane
        target = pace.word_target
        model = LANE_MODEL.get(lane, LANE_MODEL["express"])
        events = events or []
        beats = [b.to_dict() for b in out.beats]
        # priority 3, the prompt gate: which withheld claims (secrets, private matters, unsolved mysteries' clues) the PC
        # and each person present hold, from this turn's staged beliefs and the knows() layers, plus what this turn tells
        # the PC (a staged tell or learn, the claims a speech plan carries); validation-only, never sent
        told_pc = KN.taught(list(events) + list(out.events) + list(out.told), self.pc) | {
            cid for b in beats for cid in ((b.get("speech") or {}).get("claims") or [])}
        self._gate = KN.gate_data(staged, lambda v, cid: KN.staged_holds(staged, self.pc if v == "pc" else v, cid)
                                  or KN.holds(self.memory.db, self.pc if v == "pc" else v, cid, now),
                                  ["pc"] + [p["id"] for p in present], {"pc": told_pc})
        self._gate_names = sorted({x for e in staged["entities"].values() for x in e.get("name", "").split()})
        self._speaker_memories(w, beats)
        speech_words = sum((b.get("speech") or {}).get("max_words", 0) for b in beats)   # speech has its own budget
        c = N.NarrationContract(
            lane=lane, beats=beats, stop=out.stop, word_target=target,
            max_tokens=N.max_tokens_for(target) + int(speech_words * N.NR["tokens_per_word"]), location=location, refs=refs,
            present=[p["id"] for p in present],
            pc_action=out.pc_action, pc_speech=out.pc_speech, player_text=text,
            involuntary=sorted(set(out.involuntary) | set(self.involuntary(out, staged, events, weather))),
            intent_verb=out.verb, sense=sense, familiarity=familiarity, tension=out.tension, tail=tail, pace=PACE.MODE_NOTE[pace.mode],
            tone=self.config.get("tone", ""), lines=self.config.get("lines", []), veils=self.config.get("veils", []),
            model=model, pc_name=SEC.clean_field(staged["entities"][self.pc]["name"], SEC.SR["brief_caps"]["pc_name"]), inner_voice=self.config.get("inner_voice", "off"),
            style=PRES.contract_style(self, staged, self.pc, refs),                 # U1/U2: presentation only, never canon
            context=CTX.for_narrator(self.scene_context(w), verb=out.verb, speaking=any(b.get("speech") for b in beats),
                                     arriving=out.verb == "move", shown=self._shown_this_visit(here["id"]),
                                     customs=[n for c in LANG.known_customs(staged, self.pc, LANG.area_of(self.region, self.seed, here["id"]))
                                              for n in LANG.LG["customs"] if n["id"] == c["custom"]],
                                     elder=any(p.get("type") == "npc" and LIFE.age(p, self.seed, cal.day(now)) >= LIFE.LC["elder_at"]
                                               for p in present),
                                     wounds=self._wound_lines(staged, events, present)) + ([habit] if habit else []),
            knowledge={"secrets": {k: sorted(v) for k, v in KN.secret_words(staged).items()},
                       "pc_known": sorted(KN.known_secrets(self.memory.db, staged, self.pc, now)
                                          | {e["payload"]["claim_id"] for e in out.events + out.told if e.get("kind") == "tell"
                                             and e["payload"].get("listener") == self.pc}),
                       "npc_known": {p["id"]: sorted(KN.known_secrets(self.memory.db, staged, p["id"], now)) for p in present},
                       "names": sorted({x for e in staged["entities"].values() for x in e.get("name", "").split()}),
                       "pc_names": [staged["entities"][self.pc]["name"]] + staged["entities"][self.pc]["name"].split()[:1],
                       "knows_pc_name": [p["id"] for p in present if self.pc in staged.get("names_known", {}).get(p["id"], [])],
                       "gate": self._gate},
            remembered=self._narrator_memory(w, text, list(it.targets), beats, tail),
            continuity={"names": {n: e["id"] for e in staged["entities"].values() if e.get("type") == "npc" and w.met(e["id"])
                                  for n in {e["name"], e.get("short") or e["name"].split()[0]}},
                        "part": cal.date(now)["part"], "weather": weather["state"], "pc": self.pc, "landscape": PL.landscape_for(self.seed, self.region, here["id"]),
                        "inventory": staged["entities"][self.pc].get("inventory", {}),
                        "held_names": sorted({(staged["entities"].get(i) or {}).get("name") or i for i, q in staged["entities"][self.pc].get("inventory", {}).items() if q}),
                        "allowed": [here["id"], self.pc] + [p["id"] for p in present],
                        "known_names": sorted(CON.known_names(staged, self.sociolect, [n for n in staged["entities"][self.pc]["name"].split()])),
                        "details": {e: CT.details(staged, e) for e in [here["id"]] + [p["id"] for p in present] if CT.details(staged, e)},
                        "kin": {p["id"]: v for p in present if (v := CDX.kin_view(staged, p["id"]))},       # canon kin the validator checks details against (D10b)
                        "parts": self._parts_spanned(events, now), "injury": self._injury_allowed(staged, [self.pc] + [p["id"] for p in present]),
                        **({"body": b} if (b := SURV.allowed_body(staged, self.pc)) is not None else {}),
                        "unmet": {n: f"the {p.get('role') or 'stranger'}" for p in present if not w.met(p["id"])
                                  for n in {p["name"], p.get("short") or p["name"].split()[0]}},
                        "unmet_ids": {n: p["id"] for p in present if not w.met(p["id"])
                                      for n in {p["name"], p.get("short") or p["name"].split()[0]}}},
            return_diff=RCL.since_last_visit(self.memory, self.store, w, self.region, visit_before, events) if out.verb == "move" else [],
            ambient=TEX.ambient(self.store, self.seed, self.region, staged, here["id"], now, weather["state"]),
            speech_history={p["id"]: [u["text"] for u in self.store.utterances(p["id"], None, 6)] for p in present},
            voice_targets={p["id"]: max(3, round(SP.sentence_target(p, self.seed) * AFF.envelope(staged, p["id"], staged["clock"], self.pc,
                                                                                         len(present) > 1).get("sent_len_scale", 1.0)))
                           for p in present})
        beat_text = json.dumps(c.beats)
        c.refs, crowd = PL.refine_refs(c.refs, seed=self.seed, region=self.region, state=staged, pc=self.pc, now=now,
                                       needed={p["id"] for p in present if p["id"] in beat_text})
        self._one_snapshot(c, out, w, here, visit)
        prev = self.state["entities"][self.pc]["loc"]
        trip = [PL.journey_line(self.seed, self.region, prev, here["id"])] if out.verb == "move" and PL.known(self.region, prev) else []
        c.context = c.context + crowd + [x for x in trip if x]
        c.knowledge["memory_trace"] = getattr(self, "_memory_refs", {"speech": {}, "narrator": []})   # validation only (CTX7-06)
        c.facts = CL.catalogue(events, staged, self.pc, before=self.state,   # the claim gate's evidence: the staged events, by EVT id,
                               history=CL.history(self.store, staged, self.pc, events, db=self.memory.db,   # and the PC's live history and
                                                  holders=sorted({p["id"] for p in present} | {r["id"] for r in c.refs if r.get("id")})))   # what people hold (P1-3, P1-5)
        SC.shape(self, c, out, staged, w, here)             # phase 50: scene craft, presentation only
        c.continuity["integrity"] = INTEG.make_view(         # priority 4: the snapshot narration is held to (validation only, never sent)
            staged, self.pc, refs=c.refs, part=c.continuity["part"], weather=c.continuity["weather"], season=weather.get("season", ""),
            facts=c.facts, place_look=SC.place_look(self.seed, here) if SC.enabled("look") else "", details=c.continuity.get("details") or {},
            parts=c.continuity.get("parts") or (),
            **({"place": here, "present_ids": {p["id"] for p in present}} if getattr(w, "road", None) else {}))   # the road scene, not the town left
        return c

    def _one_snapshot(self, c: N.NarrationContract, out: M.Outcome, w: M.World, here: dict, visit: CTX.VisitHistory) -> None:
        """Every narrator, sheet and plan input of the turn from ONE post-turn snapshot (CTX7-01, 02, 09). The sheet is
        refined first (distinct epithets, crowd compaction); the people who may speak are exactly the people on it; the
        arrival or look beat is then re-rendered from those same people, with the place's visit history from the event
        log, so the beat cannot list someone the sheet lacks nor name one twice. Invariants are checked at build time."""
        snap = CTX.snapshot(w, c.refs, visit)
        ids = set(snap.ids())
        if set(c.present) != ids:                       # a compacted crowd member is scenery, not a speaker
            c.present = [i for i in c.present if i in ids]
            for key in ("speech_history", "voice_targets"):
                setattr(c, key, {k: v for k, v in getattr(c, key).items() if k in ids})
            c.knowledge["npc_known"] = {k: v for k, v in c.knowledge["npc_known"].items() if k in ids}
            c.knowledge["knows_pc_name"] = [k for k in c.knowledge["knows_pc_name"] if k in ids]
        people = [(p.label, p.pronoun) for p in snap.present]
        for i, b in enumerate(out.beats):
            r = b.refresh
            if not r or i >= len(c.beats):
                continue
            w2 = replace(w, recent_text=[]) if b.kind == "arrive" else w
            fact, plain, anchors = (M.look_description if r.get("look") else M.describe_place)(w2, w.ent(r["loc"]) | {"id": r["loc"]}, r["first"], people)
            d = c.beats[i]
            if r["fact0"] in d.get("fact", ""):
                d["fact"] = d["fact"].replace(r["fact0"], fact, 1)
            if r["plain0"] in d.get("plain", ""):
                d["plain"] = d["plain"].replace(r["plain0"], plain, 1)
            d["anchors"] = anchors
        self.snapshot_problems = snap.validate(refs=c.refs, present=c.present, location=c.location, beats=c.beats)
        self.last_snapshot = snap

    # ---------- narrator context selection (round 5, B5) ----------

    def _recall_lines(self, w, viewer, text, targets, k) -> list[str]:
        """w.recall, remembering which event each line came from, so the narrator's memories can be deduplicated
        against a speaker's by event, not by wording (the two are written from different viewpoints)."""
        return [e.line(w.now) for e in self._recall_evidence(w, viewer, text, targets, k)]

    def _recall_evidence(self, w, viewer, text, targets, k) -> list:
        """The packet itself (events with kind, act and parties), so a speech plan can answer by event (PIPE-01). Each
        line a plan passes on carries its event or claim reference (CTX7-06), so nothing is re-keyed by its wording."""
        return RCL.packet(self.memory, w, viewer, RCL.cues(w, text, targets), k)

    def _memory_line(self, w, e, viewer: str | None = None) -> str | None:
        """One memory for the narrator, in one viewpoint ('you' is always the PC), with its relative date and no
        opaque label; None for engine-only kinds (relationship deltas, condition bookkeeping)."""
        MEMR = N.NR["memory"]
        if e.kind in MEMR["skip_kinds"]:
            return None
        if e.kind == "history":                              # recall's cumulative line (no event, no single date)
            who = RCL.pc_label(w, viewer) if viewer else None
            return re.sub(rf"\b{re.escape(who)}\b", "you", e.text) if who and who != "you" else e.text
        row = self.store.db.execute("SELECT body FROM event WHERE seq=?", (e.seq,)).fetchone()
        body = json.loads(row[0]) if row else {}
        text = RCL.render_text(w, e.kind, body.get("summary", e.text), body.get("payload", {}), self.pc) if body else e.text
        for a, b in MEMR["grammar"].items():
            text = re.sub(rf"\byou {a}\b", f"you {b}", text)
        return f"({e.line(w.now).split('(', 1)[1].split(')', 1)[0]}) {text}"

    def _speaker_memories(self, w, beats: list[dict]) -> None:
        """A speech plan's memories, rewritten from the speaker's viewpoint to the narrator's, keyed by the event or claim
        each line carries (CTX7-06, MEM7-14). The references and the plan's typed memory answer leave the speech dict (the
        narrator sees no ids) for the contract's validation-only `knowledge.memory_trace`."""
        self._mem_seqs = set()
        self._memory_refs = {"speech": {}, "narrator": []}
        for b in beats:
            sp = b.get("speech")
            if sp and sp.get("recent"):
                b["speech"] = sp = {**sp, "recent": self._current_lines(w, sp)}
            if not sp:
                continue
            refs_in = list(sp.get("remembers_refs") or [])
            answer = sp.get("answer")
            sp = b["speech"] = {k: v for k, v in sp.items() if k not in ("remembers_refs", "answer")}
            if answer or refs_in:
                self._memory_refs["speech"].setdefault(sp.get("speaker", ""), []).append({"answer": answer, "lines": []})
            if not sp.get("remembers"):
                continue
            lines, cites = [], []
            heard = " ".join(sp.get("recent") or []).lower()
            for ref in sp.get("memory_refs") or []:         # events the memory answer cites by reference (plan field, when present)
                seq = self._ref_seq(ref)
                text = self._event_text(w, seq) if seq is not None else None
                if text:
                    cites.append({"ref": seq, "text": text})
            gate = KN.Gate(getattr(self, "_gate", None), getattr(self, "_gate_names", ()), ["pc", sp.get("speaker")])
            for i, ln in enumerate(sp["remembers"]):
                ref = refs_in[i] if i < len(refs_in) else ""
                quoted = [q for q in P.QUOTED_RE.findall(ln) if q.strip()]
                if quoted and all(q.strip().lower()[:60] in heard for q in quoted):
                    continue                                 # already in the conversation lines above it
                e = RCL.evidence_at(self.memory, w, sp.get("speaker"), int(ref[1:])) if ref.startswith("E") else None
                carried = [ref] if ref.startswith("CLM-") else (list(e.claims) + ([e.claim] if e.claim else [])) if e else []
                if gate.claims(carried):
                    continue                                 # priority 3: it carries a claim the PC (or this speaker) does not hold
                if ref == "history":                         # the cumulative line, in the narrator's viewpoint
                    m = self._memory_line(w, RCL.Evidence("h", -1, w.now, "history", re.sub(r"^[eh]\d+: ", "", ln), 1.0, 0.0), sp.get("speaker"))
                elif e is None:
                    m = re.sub(r"^[eh]\d+ ", "", ln)
                else:
                    self._mem_seqs.add(e.seq)
                    m = self._memory_line(w, e, sp.get("speaker"))
                if m:
                    lines.append(m)
                    if self._memory_refs["speech"].get(sp.get("speaker", "")):
                        self._memory_refs["speech"][sp.get("speaker", "")][-1]["lines"].append({"line": m, "ref": ref})
                    if e is not None and not any(c["ref"] == e.seq for c in cites):
                        cites.append({"ref": e.seq, "text": m})
            b["speech"] = {**sp, "remembers": lines, **({"memory_cites": cites} if cites else {})}

    @staticmethod
    def _ref_seq(ref) -> int | None:
        """The event position a memory ref names: an int, "EVT-12" / "e12", or a dict with `seq`."""
        if isinstance(ref, dict):
            ref = ref.get("seq", ref.get("ref"))
        m = re.search(r"\d+", str(ref)) if ref is not None else None
        return int(m.group(0)) if m else None

    def _event_text(self, w, seq: int) -> str | None:
        row = self.store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()
        if not row:
            return None
        body = json.loads(row[0])
        return RCL.render_text(w, body.get("kind", ""), body.get("summary", ""), body.get("payload", {}), self.pc)

    def _current_lines(self, w, sp: dict) -> list[str]:
        """The speaker's `recent` conversation lines that are still the current conversation (PIPE-05): lines older than
        the window are no longer 'what was just said' (a betrayal three years ago is a memory, and the memory list
        carries it with its date). The plan's lines are the last N utterances between the pair, oldest first."""
        lines = list(sp.get("recent") or [])
        hist = self.store.utterances(sp.get("speaker"), self.pc, n=max(len(lines), 1)) if sp.get("speaker") else []
        if len(hist) < len(lines):
            return lines                                     # cannot align the lines with their times: leave them alone
        window = N.EF["recent_line_minutes"]
        times = [h.get("t", w.now) for h in hist[-len(lines):]]
        return [ln for ln, t in zip(lines, times) if w.now - t <= window]

    def _narrator_memory(self, w, text: str, targets: list[str], beats: list[dict], tail: str) -> list[str]:
        """The PC's memories for this moment (ARC-17, PRS-14): each event once in the prompt (not if a speaker's plan
        already carries it), not a line already in the conversation or the previous scene, and small talk (salience
        under the floor) only when the player's words point at it."""
        MEMR = N.NR["memory"]
        ev = RCL.packet(self.memory, w, self.pc, RCL.cues(w, text, targets), RCL.RC["k"]["narration"] + MEMR["extra_candidates"])
        heard = " ".join([tail] + [x for b in beats for x in ((b.get("speech") or {}).get("recent") or [])]).lower()
        asked = {x for x in P.content_words(text) if len(x) >= 4}
        out = []
        gate = KN.Gate(getattr(self, "_gate", None), getattr(self, "_gate_names", ()), ["pc"])
        for e in ev:
            if e.seq in getattr(self, "_mem_seqs", set()):
                continue
            if gate.claims(list(e.claims) + ([e.claim] if e.claim else [])):
                continue                                     # priority 3: a memory that carries a claim the PC does not hold
            sal = (self.memory.db.execute("SELECT salience FROM event WHERE seq=?", (e.seq,)).fetchone() or [0])[0] or 0
            if sal < MEMR["salience_floor"] and not asked & set(P.content_words(e.text)):
                continue
            quoted = P.QUOTED_RE.findall(e.text)
            if quoted and all(q.strip().lower()[:60] in heard for q in quoted if q.strip()):
                continue
            if e.kind == "utterance" and e.who[:1] != (self.pc,) and e.act in RCL.RC["chatter_acts"] and not asked & set(P.content_words(e.text)):
                continue                                     # someone else's greeting or self-introduction is no memory worth a slot
            m = self._memory_line(w, e)
            if m and m not in out:
                out.append(m)
                self.__dict__.setdefault("_memory_refs", {"speech": {}, "narrator": []})["narrator"].append({"line": m, "ref": e.ref()})
            if len(out) >= RCL.RC["k"]["narration"]:
                break
        return out

    def involuntary(self, out: M.Outcome, staged: dict, events: list[dict], weather: dict) -> list[str]:
        """Reactions this turn's own events open to the narrator (PRS-05). Only event classes open them: damage or a new
        condition on the PC opens the hurt class; a failed social attempt or HP below maximum opens nothing (RV5-01)."""
        hurt = any((e.get("kind") == "damage" or (e.get("kind") == "condition" and (e.get("payload") or {}).get("why") == "damage"))
                   and self.pc in ((e.get("payload") or {}).get("entity"), *(p.get("id") for p in e.get("participants", [])))
                   for e in events)                       # a blow this turn (RV5-01), never a failed plea or an old wound
        loc = staged["entities"][self.pc]["loc"]
        outside = PL.open_air(self.region, loc)
        wet = outside and weather.get("state") in N.NR["exposure_weather"]["wet"]          # rain falls on the street, not on the hearth (ENV-04)
        temp = PL.local_temp(self.seed, self.region, loc, weather) if "temp_c" in weather else 15
        exposed = wet or (outside and weather.get("state") in N.NR["exposure_weather"]["harsh"]) or not (   # the card's local temperature (RV5-17)
            N.NR["exposure_weather"]["mild_c"][0] <= temp <= N.NR["exposure_weather"]["mild_c"][1])
        return N.involuntary_for(hurt=hurt, exposed=exposed, resting=out.verb in ("wait", "rest", "sleep"),
                                 footing=(out.verb == "move" and outside) or wet, arriving=out.verb == "move")

    def _parts_spanned(self, events: list[dict], now: int) -> list[str]:
        """Every part of the day this turn's time crossed: a journey or a wait may name each of them (PRS-04)."""
        t0 = min([e["t_start"] for e in events] + [now])
        if now - t0 >= cal.MIN_PER_DAY:
            return sorted(N.NR["all_parts"])
        return sorted({cal.date(t)["part"] for t in range(t0, now + 1, 30)} | {cal.date(now)["part"]})

    def _injury_allowed(self, staged: dict, ids: list[str]) -> dict:
        """The worst injury rank canon gives each person now (their active conditions, this turn's included)."""
        ranks = CT.CR["injury_ranks"]
        out = {}
        for eid in ids:
            e = staged["entities"].get(eid, {})
            r = max([ranks.get(c.get("kind"), 0) for c in CDN.active(e).values() if c.get("status") == "active"] + [0])
            out[eid] = 3 if e.get("status") == "dead" else r
        return out

    def _wound_lines(self, staged: dict, events: list[dict], present: list[dict]) -> list[str]:
        """This turn's wounds, as canon recorded them (PRS-11): the site and severity the prose must match."""
        out = []
        for e in events:
            if e.get("kind") == "condition" and e.get("payload", {}).get("status", "active") == "active":
                p = e["payload"]
                c = p.get("condition") or p
                who = "you" if p.get("entity") == self.pc else next((("the " + (x.get("role") or "stranger")) for x in present
                                                                       if x["id"] == p.get("entity")), None)
                if who and c.get("kind") and c.get("site"):
                    out.append(f"Wound just taken: {who}, {c['kind']} ({c['site']})")
        return out + SURV.cue(staged, self.pc)            # hunger and weariness as canon records them (phase 47)

    def _shown_this_visit(self, place: str) -> set:
        """Context lines already put to the narrator since the PC arrived here (town talk is told once per visit)."""
        shown = set()
        for sc in reversed(self.store.recent_scenes(N.NR["context_visit_window"])):
            shown |= set(sc["meta"].get("context", []))
            if sc["meta"].get("verb") == "move":
                break
        return shown

    def significance(self, out: M.Outcome, staged: dict, events: list[dict]) -> float:
        """How much this turn matters, from canon (PRS-03); see pacing.significance."""
        here = staged["entities"].get(staged["entities"][self.pc]["loc"], {})
        plans = [b.speech for b in out.beats if b.speech]
        felt, gap, stage = 0.0, 0, ""                      # the speaker's own state (LIT-02, LIT-14): what they feel, how long apart
        for p in plans:
            spk = p.get("speaker")
            if not spk or spk not in staged["entities"]:
                continue
            felt = max([felt] + [i for _, i, _ in AFF.felt(staged, spk, staged["clock"])])
            g = POR._gap_days(self.memory.db, spk, self.pc, staged["clock"])
            if g > gap:
                gap, stage = g, POR.stage(staged, spk, self.pc, self.memory.db)
        return PACE.significance(events, verb=out.verb, first_visit=bool(out.novelty.get("first_visit")), place_kind=here.get("kind", ""),
                                 acts=[p.get("act", "") for p in plans], said=[p.get("say", "") for p in plans], felt=felt,
                                 gap_days=gap, stage=stage)

    @staticmethod
    def given_text(c: N.NarrationContract) -> str:
        """Words the contract itself supplies (beat facts, plains, what a plan says, established details): echoing
        them is following the contract, not a habit, so variety never counts them as worn (ARC-07, ARC-08)."""
        parts = [b.get("fact", "") + ". " + b.get("plain", "") + ". " + (b.get("speech") or {}).get("say", "") for b in c.beats]
        parts += [v for d in c.continuity.get("details", {}).values() for v in d.values()]
        return " . ".join(parts)

    def hook_shown(self, hook, stop_before: str, result: N.NarrationResult, c: N.NarrationContract) -> bool:
        """A hook counts as offered only if the shipped scene carries it (ARC-26): the template rendered it, or the
        model's text names its person or uses its own words."""
        text = result.text.lower()
        if result.path == "template":
            return hook.plain.lower()[:40] in text
        ref = next((r for r in c.refs if r["id"] == hook.via), None)
        names = [ref.get("epithet"), ref.get("short") if ref.get("known") else None] if ref else []
        if any(n and re.search(rf"\b{re.escape(n.lower())}\b", text) for n in names) and hook.via not in \
                {b.get("speaker") for b in c.beats if b.get("speaker")}:
            return True
        own = set(P.content_words(hook.fact + " " + hook.plain)) - set(P.content_words(stop_before)) - set(N.NR["hook_common_words"])
        return bool(own & set(P.content_words(P.narration_text(result.segments))))

    def _focus(self, staged: dict, segs: list[P.Segment], targets: list[str] = ()) -> dict:
        """Pronoun -> entity for the next turn: the NPC the player addressed, the last NPC who spoke, or the
        only NPC present."""
        focus = {}
        for t in targets:
            e = staged["entities"].get(t, {})
            if e.get("type") == "npc":
                focus[e.get("pronoun", "they")] = t
                focus["them"] = t
                focus[{"she": "her", "he": "him"}.get(e.get("pronoun"), "them")] = t
        for s in segs:
            if s.kind == "speech" and s.speaker in staged["entities"]:
                e = staged["entities"][s.speaker]
                focus[e.get("pronoun", "they")] = s.speaker
                focus["them"] = s.speaker
        here = staged["entities"][self.pc]["loc"]
        npcs = [e for e in staged["entities"].values() if e.get("type") == "npc" and e.get("loc") == here
                and e.get("status", "alive") == "alive"]                      # "her" never means a body (SIM-12)
        if SURV.on_road(staged, self.pc):                   # nor someone left behind at the place the journey began
            npcs = []
        if len(npcs) == 1:
            e = npcs[0]
            focus.setdefault(e.get("pronoun", "they"), e["id"])
            obj = {"she": "her", "he": "him", "they": "them"}.get(e.get("pronoun", "they"), "them")
            focus.setdefault(obj, e["id"])
        return focus

    def codex(self, cmd: str, arg: str) -> str:
        """The PC's own encyclopedia (phase 31): free to read, built only from what they know."""
        if cmd == "codex" and arg.strip().lower() in ("words", "customs", "language", "languages"):
            pc = self.state["entities"][self.pc]
            lines = []
            for lang, pts in sorted((pc.get("languages") or {}).items()):
                lex = LANG.lexicon(str(self.seed), lang)
                words = ", ".join(f"{lex[c]} ({c})" for c in LANG.known_words(pc, lang))
                lines.append(f"{LANG.tongue_name(self.region, self.seed, lang)}: {LANG.LG['rank_names'][LANG.rank(pc, lang)]}"
                             + (f". Words you know: {words}" if words else ""))
            cs = LANG.known_customs(self.state, self.pc)
            lines.append("Customs you have learned: " + ("; ".join(c["statement"] for c in cs) if cs else "none yet"))
            return "\n".join(lines)
        if cmd == "codex" and not arg.strip():
            people = [CDX.label(self, p) for p in CDX.known_people(self)]
            places = [self.state["entities"][k]["name"] for k in CDX.visits(self) if k in self.state["entities"]]
            factions = [self.state["entities"][f]["name"] for f in CDX.known_factions(self)]
            stories = [CDX.thread(self, t)["title"] for t in CDX.known_threads(self)]
            return (f"People: {', '.join(people) or 'none yet'}\nPlaces: {', '.join(places) or 'none yet'}\n"
                    f"Factions: {', '.join(factions) or 'none yet'}\nStories: {', '.join(stories) or 'none yet'}\n"
                    "Use /codex <name>, /who <name>, /place <name>, or /codex words for tongues and customs.")
        if not arg.strip():
            if cmd == "who":
                people = [CDX.label(self, p) for p in CDX.known_people(self)]
                return "People you know: " + (", ".join(people) or "none yet") + ". Use /who <name>."
            places = [self.state["entities"][k]["name"] for k in CDX.visits(self) if k in self.state["entities"]]
            return "Places you have been: " + (", ".join(places) or "none yet") + ". Use /place <name>."
        hit = CDX.find(self, arg)
        if not hit:
            return "You know of nobody and nothing by that name."
        kind, eid = hit
        return {"person": lambda: CDX.render_person(CDX.person(self, eid)), "place": lambda: CDX.render_place(CDX.place(self, eid)),
                "faction": lambda: CDX.render_faction(CDX.faction(self, eid)),
                "thread": lambda: CDX.render_thread(CDX.thread(self, eid))}[kind]()

    def health(self) -> dict:
        """Self-check of every derived and stored layer against canon (phase 28). Read-only."""
        from . import checkpoint as CP
        from . import index
        problems = []
        v = self.store.verify()
        problems += v["problems"]
        try:
            replayed = SUP.replay(self.store.events())
        except Exception as e:                       # old history the current rules reject (bridged by a checkpoint)
            problems.append(f"history does not replay under the current rules at seq {getattr(e, 'seq', '?')} "
                            f"({getattr(e, 'event_kind', '?')}): {str(e)[:120]}")
            replayed = None
        if replayed is not None and project.records(replayed) != project.records(self.state):
            problems.append("live state differs from a replay of the log")
        if replayed is not None and project.records(self.store.state_at()) != project.records(replayed):
            problems.append("checkpoint path differs from full replay")
        for cseq, header_s, comp in self.store.db.execute("SELECT seq, header, body FROM checkpoint"):
            try:
                CP.decode(json.loads(header_s), comp)
            except (ValueError, TypeError, AttributeError) as e:
                problems.append(f"checkpoint {cseq}: {e}")
        if self.memory.indexed_seq() != self.store.head()[0]:
            problems.append("index behind the store")
        if replayed is not None:                     # a rebuild needs the whole history to replay
            fresh = index.open_db()
            index.rebuild(fresh, replayed, self.store.events())
            live, rebuilt = index.checksums(self.memory.db), index.checksums(fresh)
            bad = sorted(t for t in rebuilt if live.get(t) != rebuilt[t])
            if bad:
                problems.append(f"index differs from a rebuild: {', '.join(bad)}")
        stuck = self.store.db.execute("SELECT count(*) FROM request WHERE state='received' AND started_at < ?",
                                      (time.time() - REL_RULES["stuck_request_s"],)).fetchone()[0]
        incidents = self.store.get_meta("incidents", [])
        return {"ok": not problems, "problems": problems, "events": v["events"], "turns": v["turns"], "stuck_requests": stuck,
                "incidents": len(incidents), "last_incident": incidents[-1] if incidents else None,
                "safety_plain_refusals": SAFE.plain_counts(self.store),   # phase 49: over-refusal near minors, by kind and shape only
                "breaker_open": self._breaker["open_until"] > time.time()}

    def stats(self) -> str:
        """Recent turn timings against the budgets in rules/speed.json (phase 25)."""
        SP_ = json.loads((Path(__file__).resolve().parents[1] / "rules" / "speed.json").read_text())
        tm = [sc["meta"]["timings"] for sc in self.store.recent_scenes(SP_["stats_window_turns"]) if sc["meta"].get("timings")]
        if not tm:
            return "No timed turns yet."

        def pct(xs, q):
            xs = sorted(xs)
            return xs[min(len(xs) - 1, int(q * len(xs)))]
        eng, tot = [t["engine"] for t in tm], [t["total"] for t in tm]
        b = SP_["budgets_ms"]
        return (f"Last {len(tm)} turns: engine p50 {pct(eng, .5):.0f} ms, p95 {pct(eng, .95):.0f} ms (budget {b['engine_p95']}); "
                f"total p50 {pct(tot, .5):.0f} ms, p95 {pct(tot, .95):.0f} ms.")

    def renarrate(self, request_id: str | None = None, reason: str = "") -> TurnResult:
        """Rewrite the last scene's prose from its stored contract under the strictest agency rules. Canon is
        untouched; the new text is stored as a revision of that scene (history keeps both). The request carries the
        rejected text and a variation note (`/renarrate shorter|plainer|more` picks a preset), and every spoken line
        stays exactly the recorded canon utterance (ARC-11)."""
        if self.store.newer and not self.store.force_write:    # before any model call: the write would be refused
            return TurnResult("error", READ_ONLY_TEXT)
        last = self.store.get_meta("last_contract")
        narrated = self.store.recent_scenes(1)           # corrections are not scenes: the last narrated one counts
        if not last or not narrated or last["turn"] != narrated[-1]["turn"]:
            return TurnResult("command", "Only the most recent scene can be re-narrated.")
        # the token safety cap holds here too, checked on its own: COST.admit returns "turns" before it looks at tokens
        if COST.over_token_cap(self.config, COST.ledger(self.store, self.now_fn())):
            return TurnResult("limit", "This month's play allowance is used up for your plan.")
        day = cal.day(self.state["clock"])
        if COST.renarrate_left(self.store, day) <= 0:
            return TurnResult("limit", f"You can re-narrate at most {COST.PR.get('renarrate_per_day', 10)} scenes per game day; "
                                       "play on, and /renarrate will be available again tomorrow.")
        c = N.NarrationContract(**last["contract"])
        c.inner_voice = "off"
        c.model, _ = COST.route(self.config, COST.ledger(self.store, self.now_fn()), c.lane, c.model, LANE_MODEL["express"])
        canon = [P.Segment.from_dict(s) for s in (self.store.scene(last["turn"]) or {}).get("segments", [])
                 if s.get("kind") == "speech" and s.get("speaker")]
        result = N.narrate(c, self.provider, extra=N.renarrate_note(narrated[-1]["text"], canon, reason))
        if result.failure:                                  # W1-NF (NA leftover): no new scene, so no revision and no use of the
            usage = N.usage_rows(result.responses)          # day's /renarrate count; paid calls are the operator's cost (unmetered)
            with self.store.tx() as db:
                if usage:
                    self.store.record_usage_only(request_id, usage, db=db)
                if request_id:
                    self.store.fail_request(request_id, f"narration: {result.failure}", db=db)
            return TurnResult("error", RENARRATE_FAILED_TEXT)
        result = SAFE.screen_result(self, c, N.disclose(c, N.lock_speech(result, canon)))   # terms stay on screen (W1-NF); phase 49
        self._paid = list(result.responses)                 # a failing write below still bills the paid call (the guard)
        usage = N.usage_rows(result.responses)
        premium = c.lane == "deliberate" and c.model != LANE_MODEL["express"] and any(x.model == c.model for x in result.responses)
        r = TurnResult("command", result.shown, last["turn"], c.lane, result.path)
        days = {str(day): self.store.get_meta("renarrate_days", {}).get(str(day), 0) + 1}      # only today's count is kept
        self.store.add_revision(last["turn"], result.text, [s.to_dict() for s in result.segments],   # with its request and meter:
                                {"path": result.path, "reason": "renarrate", **({"display": result.display} if result.display is not None else {}),                        # a resend cannot pay twice
                                 "senses": P.senses_used(P.narration_text(result.segments)),
                                 "fp": V.features(result.segments, result.text, {b["id"]: b.get("speaker", "") for b in c.beats})}, usage,
                                request_id=request_id, response=r.to_dict(),
                                meter={"now": self.now_fn(), "lane": c.lane, "premium": premium},
                                meta_updates={"renarrate_days": days})
        return r

    # ---------- player corrections (phase 9) ----------

    def correct(self, arg: str, request_id: str | None = None) -> TurnResult:
        """`/correct <name or place> <key> is <value>` retcons a binding presentation detail. Anything else is
        logged as a continuity report for review; canon facts are never changed from the player's word."""
        if self.store.newer and not self.store.force_write:    # before any model call: the write would be refused
            return TurnResult("error", READ_ONLY_TEXT)
        low = arg.strip().lower()
        ent, key, val = None, None, None
        for e in sorted(self.state["entities"].values(), key=lambda e: -len(e.get("name", ""))):
            for n in (e.get("name", ""), e.get("short") or ""):
                if n and low.startswith(n.lower() + " "):
                    m = re.match(r"(\w[\w ]{0,19}?)\s+(?:is|was|=)\s+(.+?)\s*\.?$", arg.strip()[len(n):].strip())
                    if m:
                        ent, key, val = e, m.group(1).strip().lower(), m.group(2).strip()
                    break
            if ent:
                break
        if ent:
            if key in CT.details(self.state, ent["id"]) and CT.key_ok(key) and CT.value_ok(val, key, self._person_names()) \
                    and self._kin_ok(ent["id"], key, val):
                d = CT.details(self.state, ent["id"]) | {key: val}
                seq = self.state["seq"] + 1
                e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": self.store.last_turn() + 1, "t_start": self.state["clock"],
                     "t_end": self.state["clock"], "kind": "author", "participants": [], "changes": [], "visibility": "public",
                     **project.stamp(), "recorded_at": self.now_fn(), "summary": f"detail corrected: {key}",
                     "salience": 0, "payload": {"entity": ent["id"], "section": "details", "retcon": True,
                                                "text": "\n".join(f"{k}: {v}" for k, v in d.items())}}
                after = project.apply(self.state, e)
                r = TurnResult("command", f"Corrected: {ent['name']} {key} is {val}.")
                self.commit_batch("author", [e], after, request_id=None, turn=e["turn"], scene_text="",
                                  segments=[], scene_meta={"kind": "correction"}, usage=[], response=r.to_dict(),
                                  answers=request_id)                # the request is settled with the correction: once
                self.memory.after_commit([(self.state, after, e)])
                self.state = after
                return r
        r = TurnResult("command", "Thanks; that has been logged for review.")
        with self.store.tx() as db:
            reports = self.store.get_meta("continuity_reports", []) + [{"turn": self.store.last_turn(), "text": arg[:300]}]
            self.store.set_meta("continuity_reports", reports[-200:], db)
            if request_id:
                self.store.finish_free(request_id, r.to_dict(), db)
        return r

    def _person_names(self) -> set[str]:
        return {n for e in self.state["entities"].values() if e.get("type") in ("npc", "pc")
                for n in (e.get("name", ""), e.get("short") or "")}

    def _kin_ok(self, owner: str, key: str, val: str) -> bool:
        """A relation (sister, pet ...) may be corrected only in words that agree with canon: it may name the relative
        canon holds for that relation, and no other person."""
        if key not in CT.RELATION_KEYS:
            return True
        kin = [e for e in self.state["entities"].values() if e.get("kin_of") == owner and e.get("relation") == key]
        own = {n for e in kin for n in (e.get("name", ""), e.get("short") or "")}
        return not CT.names_in(val, self._person_names() - own)

    # ---------- commands (no game time, no turn charge) ----------

    def read_only(self) -> bool:
        """A campaign a newer release wrote last is canon read-only here (store.NewerCampaign) unless force_write."""
        return bool(self.store.newer) and not self.store.force_write

    def command(self, text: str, request_id: str | None = None) -> TurnResult:
        cmd, _, arg = text[1:].partition(" ")
        cmd = cmd.lower()
        if cmd in WRITE_COMMANDS and self.read_only():      # settings and reports write too: refused like a turn
            return TurnResult("error", READ_ONLY_TEXT)
        if cmd == "recap":
            last = self.store.recent_scenes(1)
            return TurnResult("command", PRES.scene_text(self.store, last[0]) if last else "Nothing has happened yet.")
        if cmd == "where":
            w = self.world()
            here = w.here()
            return TurnResult("command", f"{here['name']}, {cal.fmt(self.state['clock'])}.")
        if cmd == "verify":
            return TurnResult("command", self._diagnostic("verify", lambda: (lambda v: "History verified." if v["ok"]
                                                          else "Problems: " + "; ".join(v["problems"]))(self.store.verify())))
        if cmd == "pace":
            pref = arg.strip().lower()
            if pref not in PACE.PC_["preferences"]:
                return TurnResult("command", f"Pace is {self.store.get_meta('pace', PACE.PC_['default_preference'])}. Options: quiet, balanced, eventful.")
            with self.store.tx() as db:
                self.store.set_meta("pace", pref, db)
            return TurnResult("command", f"Pace set to {pref}.")
        if cmd == "voice":
            v = arg.strip().lower()
            if v not in AGN.AG["inner_voice"]:
                return TurnResult("command", f"Inner voice is {self.config.get('inner_voice', 'off')}. Options: off, light.")
            self.config["inner_voice"] = v
            with self.store.tx() as db:
                self.store.set_world("config", self.config, db)
            return TurnResult("command", f"Inner voice set to {v}.")
        if cmd == "style":                                # U1: length, tone, point of view, tense, lines and veils (presentation only)
            return PRES.command(self, arg, request_id)
        if cmd in ("character", "pronouns", "appearance"):   # U2: who the PC is, recorded as author events
            from . import character as CHAR
            return CHAR.command(self, cmd, arg, request_id)
        if cmd in ("gift", "feed", "restrain"):              # phase 47: a people's gifts and needs, as typed deeds
            return SAFE.command_gate(self, cmd, arg, None) or PEOP.command(self, cmd, arg, request_id)   # phase 49: never on a child
        if cmd in ("status", "difficulty"):               # the body's state and the way to play (phase 47)
            return SURV.command(self, cmd, arg, request_id)
        if cmd == "mortality":                            # the player's tone for natural death (phase 41, L6)
            mode = arg.strip().lower()
            if mode not in LIFE.LC["mortality_modes"]:
                return TurnResult("command", f"Mortality is {self.mortality()}. Choose standard, gentle (elders only, longer declines) "
                                             "or off (no natural deaths; your own death only ever follows a risk you confirmed).")
            with self.store.tx() as db:
                self.store.set_meta("mortality", mode, db)
            return TurnResult("command", f"Mortality set to {mode}.")
        if cmd == "rest":                                 # a season of rest (phase 41)
            if arg.strip().lower() not in ("season", "a season"):
                return TurnResult("command", "Use /rest season to let a season pass at home or at an inn.")
            if not LIFE.rest_place(self.state, self.region, self.pc):
                return TurnResult("command", "You can rest a season only in your own room or at an inn.")
            warn = LIFE.rest_guards(self.state, self.pc, self.state["clock"])
            with self.store.tx() as db:
                self._ask(LIFE.REST_TEXT, "season", None, db)
            return TurnResult("confirm", f"You will rest for {LIFE.LC['season_days']} days." + (" " + "; ".join(warn).capitalize() + "." if warn else "")
                              + " Send yes to go ahead, or anything else to stay.")
        if cmd == "confirm":
            mode = arg.strip().lower()
            on, none = mode not in ("off", "none", "all off"), mode in ("none", "all off")
            with self.store.tx() as db:
                self.store.set_meta("confirm_risky", on, db)
                self.store.set_meta("ask_said_or_done", not none, db)   # only /confirm none also answers "said or done?" itself
                self.store.set_meta("standing_consent", not on, db)   # off or none: the player accepts their own deeds' risks, death included
            if on:
                return TurnResult("command", "Risky actions will ask for confirmation.")
            return TurnResult("command", "Risky actions will not ask for confirmation; they go ahead with their full risk (a fight "
                              "can kill you)." + (" Unclear lines will not ask either: they are taken as something you do (put "
                              "words in quotes to say them)." if none else " (/confirm none also stops \"do you mean to do that?\")")
                              + " /confirm on brings the questions back.")
        if cmd in ("inspect", "x"):
            from . import inspection as INS
            return TurnResult("command", INS.inspect(self, arg))
        if cmd == "home":
            from . import home as HOME
            h = HOME.home(self.state, self.pc)
            if not h:
                return TurnResult("command", "You have no room of your own. An innkeeper may let you one by the week.")
            sid = HOME.stash_id(self.state, self.pc)
            inv = (self.state["entities"].get(sid, {}) if sid else {}).get("inventory", {})
            things = [f"{self.state['entities'][k]['name'] if k.startswith('ITM-') else k.replace('_', ' ')} x{v}" for k, v in sorted(inv.items()) if v]
            return TurnResult("command", f"Your room at {self.state['entities'][h['loc']]['name']}: "
                                         + ("paid until day " + str(h['paid_until'] // 1440 + 1) if h["status"] == "rented" else "the rent has lapsed")
                                         + f". In your stash: {', '.join(things) or 'nothing'}.")
        if cmd == "chronicle":
            from . import chronicle as CHR
            return TurnResult("command", CHR.render(self, arg))
        if cmd in ("who", "place", "codex"):
            return TurnResult("command", self.codex(cmd, arg))
        if cmd == "plan":
            return TurnResult("command", COST.plan_lines(self.config, COST.ledger(self.store, self.now_fn())))
        if cmd == "health":
            return TurnResult("command", self._diagnostic("health", lambda: (lambda h: ("All checks passed." if h["ok"] else "Problems: "
                                                          + "; ".join(h["problems"])) + f" {h['events']} events, {h['turns']} turns, "
                                                          f"{h['incidents']} incidents.")(self.health())))
        if cmd == "usage":
            from . import efficiency as EFF
            return TurnResult("command", EFF.lines(EFF.report(self.store)) + " " + RV.usage_line(self.store))
        if cmd == "stats":
            return TurnResult("command", self.stats())
        if cmd == "progress":
            return TurnResult("command", "\n".join(PROG.summary(self.state, self.region, self.pc)))
        if cmd == "standing":
            talk = CQ.talk_here(self.state, self.region, self.pc, self.state["entities"][self.pc]["loc"], 5)
            owed = [i["wording"] for i in self.state["open_items"].values()
                    if i["status"] == "open" and i.get("holder") == self.pc and i["kind"] == "promise"]
            lines = ([f"Talk here: {t}." for t in talk] or ["Nobody here is talking about you."]) + [f"You owe: {o}" for o in owed]
            from . import factions as FAC
            for fid, f in sorted(self.state["entities"].items()):     # factions you have dealings with (phase 43)
                v = FAC.defaults(f, self.seed)["pc_standing"] if f.get("type") == "faction" else 0
                if f.get("type") == "faction" and (v or self.state["entities"][self.pc].get("faction") == fid):
                    lines.append(f"{f['name']}: {FAC.standing_label(v)}" + (" (you are a member)" if self.state["entities"][self.pc].get("faction") == fid else ""))
            return TurnResult("command", "\n".join(lines))
        if cmd == "flag":
            reports = self.store.get_meta("agency_reports", [])
            reports.append({"turn": self.store.last_turn(), "text": arg[:300]})
            r = TurnResult("command", "Flagged. Use /renarrate to rewrite the last scene.")
            with self.store.tx() as db:
                self.store.set_meta("agency_reports", reports[-200:], db)
                if request_id:                                  # the report and its request settle together: once
                    self.store.finish_free(request_id, r.to_dict(), db)
            return r
        if cmd == "renarrate":
            return self.renarrate(request_id, arg)
        if cmd == "correct":
            return self.correct(arg, request_id)
        if cmd == "ooc":
            return TurnResult("command", "Noted.")
        if cmd == "safety":                               # phase 49: what this game never does, and that attempts are recorded
            return TurnResult("command", SAFE.safety_text())
        if cmd == "cancel":                               # an explicit cancel (account ledger: a cancelled action is free); the
            return TurnResult("command", "Cancelled. Nothing was done.")   # pending confirmation was cleared in _play
        if cmd in ("inventory", "inv", "i"):              # the word players reach for first: what the PC carries
            return self.play("check my inventory")
        if cmd in ("quit", "exit", "save"):               # a chat app has no quit: every turn is already saved
            return TurnResult("command", "Your story is saved after every turn. Stop whenever you like; to come back, ask to resume it.")
        if cmd == "help":
            return TurnResult("command", HELP_TEXT)
        return TurnResult("command", f"Unknown command /{cmd}. Try /help.")
