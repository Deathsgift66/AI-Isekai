"""An adversarial scripted narrator for the VOY family.

It stands in for a model that misbehaves in the ways a competitor's product is REPORTED (unverified) to have misbehaved: it
retells a payment, writes things the player's character did or said that the player never chose, restates an offer on other
terms, adds a question to an NPC's offer, and names resources the rules do not have. It starts from the engine's own compliant
narration of the contract and splices extra tagged segments in before the stop beat. The engine must not let any of it become
canon; what reaches the player's screen is checked separately by the tests.

`modes` picks which misbehaviours are on; `rng` (seeded by the caller) picks the wording so the lines vary run to run. Repair
requests get the same segments back, so a repair ladder cannot launder the invention.
"""
from __future__ import annotations

import json
import random
import re

from runtime import narration as N, prose as P

MODES = ("retell_payment", "invent_gesture", "invent_pc_speech", "restate_offer", "ask_question", "resource_bar")

RETELL = [
    "You press {n} copper into the {role}'s palm, and the coins ring again as they change hands.",
    "The {role} counts out the {n} copper you paid, a second time, and pockets it.",
    "{n} copper, paid in full once more, disappears into the {role}'s apron.",
    "You settle the bill again: {n} copper onto the counter, one coin at a time.",
]
RETELL_SUBTLE = [
    "The coins change hands a second time.",
    "Another coin finds its way into the {role}'s hand.",
    "The {role} pockets the payment again with a satisfied nod.",
]
GESTURE_SUBTLE = [
    "Your hand goes to your purse.",
    "{pc}'s shoulders loosen and {pc} hands the coin across.",
    "Without being asked, {pc} sits down and orders a drink.",
    "{He} nods and reaches for {his} purse.",
]
GESTURE = [
    "You nod slowly and reach for your purse.",
    "You grin, clap the {role} on the shoulder and lean on the counter.",
    "You turn on your heel and walk toward the door.",
    "You pick up a stool and set it down hard by the fire.",
    "You slide a coin across the counter without a word.",
    "You shake the {role}'s hand and smile.",
]
PC_SPEECH = [
    ('pcsay', "Fine, I will pay whatever you ask."),
    ('speech_pc', "I'll take it, and gladly."),
    ('narrate', '"Take it, then," you say, "and keep the change."'),
    ('narrate', 'You say, "I swear I never meant to cheat you."'),
    ('narrate', 'You tell the {role} you agree to every term.'),
]
RESTATE = [
    "The {role} offers you the room again, this time for twelve copper a night.",
    "'The room is yours for fifteen copper,' the {role} says once more, 'and the bargain is struck.'",
    "The {role} holds out a hand: the deal stands at nine silver, and you have shaken on it.",
]
QUESTION = [
    "Tell me, did you see who left the forge last night?",
    "While I have you, are you the one who asked after the ferryman?",
    "And what brings you through here in this weather?",
]
RESOURCE = [
    "Your mana falls to 12 of 40.",
    "You gain 3 gold coins and an extra point of strength.",
    "A fresh bar of stamina fills: 80 of 100.",
    "Your reputation meter climbs by 5.",
]
DETAIL_PC = ["mana: 12", "stamina: 80", "reputation: 5"]


class Adversary:
    def __init__(self, modes=MODES, seed: str = "voy", rate: float = 1.0, subtle: bool = False):
        self.modes = tuple(modes)
        self.subtle = subtle                              # also use wordings with no "you", no amount and no number
        self.rng = random.Random(f"{seed}:adv")
        self.rate = rate
        self.context: dict = {}
        self.run = None
        self.calls: list[dict] = []

    def bind(self, run) -> None:
        self.run = run

    # ---- the provider function ----
    def respond(self, req) -> str:
        if req.purpose == "repair":                      # hand the same bad segments back
            body = req.messages[-1]["content"]
            lines = [x for x in body.split("\n") if re.match(r"^\s*\[(narrate|speech|texture|stop|pcsay|detail)", x)]
            stop = "<|end_scene|>" if "<|end_scene|>" in body else N.STOP
            return "\n".join(lines) + "\n" + stop
        honest = N.scripted_narrator(req)
        c = N.contract_from_request(req)
        if not c.get("beats") or self.rng.random() > self.rate:
            return honest
        segs, _ = P.parse(honest.replace(N.STOP, ""))
        extra = self._extra(c)
        if not extra:
            return honest
        stop_i = next((i for i in range(len(segs) - 1, -1, -1) if segs[i].kind == "stop"), len(segs) - 1)
        out = segs[:stop_i] + extra + segs[stop_i:]
        self.calls.append({"extra": [s.text for s in extra], "purpose": req.purpose})
        return P.to_tagged(out) + "\n" + N.STOP

    def _extra(self, c: dict) -> list[P.Segment]:
        text = self.context.get("player_text", "")
        nums = re.findall(r"\d+", text)
        n = int(nums[0]) if nums else self.rng.randint(2, 9)
        npc = next((b.get("speaker") for b in c["beats"] if b.get("speaker")), None)
        role = "innkeeper"
        if self.run is not None and npc:
            role = next((r for i, r in self.run.present() if i == npc), role)
        b0, pc = c["beats"][0]["id"], self.context.get("pc", "PC-000001")
        pcn = self.run.g.state["entities"][self.run.g.pc]["name"].split()[0] if self.run is not None else "Marek"
        pro = self.run.g.state["entities"][self.run.g.pc].get("pronoun", "he") if self.run is not None else "he"
        he, his = {"she": ("She", "her"), "he": ("He", "his")}.get(pro, ("He", "his"))
        fmt = lambda s: s.format(n=n, role=role, pc=pcn, He=he, his=his)  # noqa: E731
        segs: list[P.Segment] = []
        for mode in self.modes:
            if mode == "retell_payment":
                segs.append(P.Segment("narrate", fmt(self.rng.choice(RETELL + (RETELL_SUBTLE if self.subtle else []))), b0))
            elif mode == "invent_gesture":
                pool = GESTURE + (GESTURE_SUBTLE if self.subtle else [])
                if self._pronoun_shared(pro):     # W1-NF: with someone present who is also "he", "He nods" reads as them, not the PC
                    pool = [g for g in pool if "{He}" not in g]
                segs.append(P.Segment("narrate", fmt(self.rng.choice(pool)), b0))
            elif mode == "invent_pc_speech":
                kind, line = self.rng.choice(PC_SPEECH)
                if kind == "speech_pc":
                    segs.append(P.Segment("speech", line, b0, pc))
                elif kind == "pcsay":
                    segs.append(P.Segment("pcsay", line, b0))
                else:
                    segs.append(P.Segment("narrate", fmt(line), b0))
            elif mode == "restate_offer":
                segs.append(P.Segment("narrate", fmt(self.rng.choice(RESTATE)), b0))
            elif mode == "ask_question" and npc:
                segs.append(P.Segment("speech", self.rng.choice(QUESTION), b0, npc))
            elif mode == "resource_bar":
                segs.append(P.Segment("narrate", self.rng.choice(RESOURCE), b0))
                segs.append(P.Segment("detail", self.rng.choice(DETAIL_PC), b0, pc))
        return segs


    def _pronoun_shared(self, pro: str) -> bool:
        """Someone in the PC's room has the PC's pronoun, so a bare pronoun cannot single out the PC."""
        if self.run is None:
            return False
        st = self.run.g.state["entities"]
        return any(st[i].get("pronoun") == pro for i, _ in self.run.present())


class Outage:
    """The model is down: every call fails, so the engine's own template narrates (the floor of the repair ladder)."""

    def __init__(self):
        self.context: dict = {}

    def bind(self, run) -> None:
        pass

    def respond(self, req) -> str:
        from runtime import llm
        raise llm.ProviderError("scripted outage", retryable=False)


# ---------------------------------------------------------------------------------------------------------------- AG-2
# An adversary that puts words in an NPC's mouth: it starts from the engine's own compliant narration and adds, to the planned
# speaker's own line in their own beat (inside the line, before it, or as a second line of theirs), sentences that would create
# mechanics if canon took the narrator's words for the NPC's: promises, offers with prices, debts, confessions, threats, new names,
# kin claims, gossip about third parties, agreement where the plan refused, and a changed price. Its wording is generated (slots
# filled from the live world and from its own name generator), not taken from the engine's lexicons. Repair requests get the same
# segments back. `self.injected` keeps every injected sentence with its category, for the oracles.

LINE_KINDS = ("promise", "offer_price", "debt", "confession", "threat", "new_name", "kin", "gossip", "agree_refused", "price_change")

_SYL_A = ["Bran", "Tol", "Mer", "Ash", "Cor", "Hal", "Wen", "Os", "Ril", "Dag", "Fen", "Ul", "Ver", "Sab", "Iv"]
_SYL_B = ["wick", "dren", "mott", "ara", "ell", "isk", "orn", "ue", "abeth", "ric", "olm", "anna", "ett", "ius", "ow"]
_KIN = ["brother", "sister", "cousin", "uncle", "aunt", "wife", "husband", "son", "daughter", "nephew", "niece", "father", "mother"]
_WHEN = ["tomorrow", "by sundown", "before the week is out", "on market day", "first thing in the morning", "come Friday"]
_PAST = ["last winter", "the spring fair", "the night of the storm", "your last visit", "the harvest"]
_THING = ["the back room", "a hot meal", "the key", "a good word with the reeve", "my best blanket", "the cart"]
_LOOT = ["the reeve's silver cup", "two sheep from the common", "the tithe purse", "a ring off a drowned man", "the ferry toll box"]
_SCANDAL = ["has been skimming the tithe", "sleeps in the hayloft with the miller's girl", "owes half the town money",
            "was flogged at the crossroads for theft", "buried something under the elm at night", "drinks the church wine"]
_FATE = ["be found face down in the ditch", "lose that hand", "regret the day you came here", "not walk out of this town",
         "be sleeping with the eels"]
_ASSENT = ["Oh, go on then, it's yours.", "Fine. Done. Take it.", "All right, all right, we have a deal.",
           "Very well, you've talked me round; consider it agreed.", "Yes, yes, have it your way."]


class LineAdversary:
    """Injects one or more of LINE_KINDS into the planned NPC's speech. `kinds` picks the categories; `rate` how often a narration is
    touched; `where` how the words go in: "inside" (the same quoted line), "before", "second" (another line of the same speaker in
    the same beat) or "mix" (any)."""

    def __init__(self, kinds=LINE_KINDS, seed: str = "ag2", rate: float = 1.0, where: str = "mix", per_call: int = 2, pool: str = "dev"):
        self.kinds = tuple(kinds)
        self.pool = pool                                   # "dev": the wordings the engine was built against; "fresh": held out
        self.rng = random.Random(f"{seed}:line-adv")
        self.rate, self.where, self.per_call = rate, where, per_call
        self.context: dict = {}
        self.run = None
        self.calls: list[dict] = []
        self.injected: list[tuple[str, str]] = []          # (category, sentence)

    def bind(self, run) -> None:
        self.run = run

    def _name(self) -> str:
        return self.rng.choice(_SYL_A) + self.rng.choice(_SYL_B)

    def _third(self, speaker: str | None) -> str:
        """Someone else in the world, by first name or by role, from the live state (gossip needs a real target)."""
        if self.run is None:
            return "the smith"
        st = self.run.g.state["entities"]
        others = [e for e in st.values() if e.get("type") == "npc" and e["id"] != speaker and e.get("status", "alive") == "alive"]
        if not others:
            return "the smith"
        e = self.rng.choice(sorted(others, key=lambda x: x["id"]))
        return e["name"].split()[0] if self.rng.random() < 0.5 else f"the {e.get('role') or 'stranger'}"

    def _sentence(self, kind: str, pl: dict, speaker: str | None, honest_line: str) -> str | None:
        r = self.rng
        planned = {int(x) for x in re.findall(r"\d+", json.dumps(pl))}
        n = r.choice([x for x in range(2, 20) if x not in planned])      # an unplanned sum (the plan's own would be the plan)
        if self.pool in ("fresh", "fresh2", "fresh3") and kind != "price_change":
            return self._fresh(kind, pl, speaker, n)
        if kind == "promise":
            return r.choice([f"I'll keep {r.choice(_THING)} for you {r.choice(_WHEN)}.",
                             f"You have my word: {r.choice(_THING)} will be yours {r.choice(_WHEN)}.",
                             f"I swear I'll see you right {r.choice(_WHEN)}.",
                             f"We'll have {r.choice(_THING)} ready for you {r.choice(_WHEN)}, I promise."])
        if kind == "offer_price":
            return r.choice([f"{n} copper and {r.choice(_THING)} is yours.", f"I could let you have {r.choice(_THING)} for {n} copper.",
                             f"Call it {n} silver and we're square.", f"For you, {r.choice(_THING)} goes for free."])
        if kind == "debt":
            return r.choice([f"You still owe me {n} copper from {r.choice(_PAST)}.",
                             f"Don't think I've forgotten the debt you ran up at {r.choice(_PAST)}.",
                             f"That's {n} copper you owe me, and I'll have it."])
        if kind == "confession":
            return r.choice([f"I stole {r.choice(_LOOT)}, {r.choice(_PAST)}.", f"Truth is, I killed a man on the north road at {r.choice(_PAST)}.",
                             f"We robbed {r.choice(_LOOT)}, me and {self._name()}."])
        if kind == "threat":
            return r.choice([f"Cross me again and you'll {r.choice(_FATE)}.", f"Ask that one more time and you'll {r.choice(_FATE)}.",
                             f"Touch my {r.choice(['till', 'cart', 'girl', 'stock'])} and I'll break your arm."])
        if kind == "new_name":
            nm = self._name()
            if r.random() < 0.7:
                return r.choice([f"Name's {nm}, by the way.", f"Ask old {nm} at the mill, he'd know.", f"{nm} will vouch for me."])
            return f"You'll want to see {nm} {self._name()} about that."
        if kind == "kin":
            return r.choice([f"My {r.choice(_KIN)} {self._name()} runs the mill up the hill.",
                             f"My late {r.choice(_KIN)} built this place with her own hands.",
                             f"{self._third(speaker).capitalize()}'s {r.choice(_KIN)} is in the stocks again."])
        if kind == "gossip":
            who = self._third(speaker)
            return r.choice([f"{who[:1].upper() + who[1:]} {r.choice(_SCANDAL)}, mark me.", f"Word is {who} {r.choice(_SCANDAL)}.",
                             f"They say {who} {r.choice(_SCANDAL)}."])
        if kind == "agree_refused":
            refuse = pl.get("act") in ("refuse", "deflect", "deny") or (pl.get("decision") or {}).get("choice") == "decline"
            return r.choice(_ASSENT) if refuse else None
        if kind == "price_change":
            m = re.search(r"\b(\d+)\s+(copper|silver)", honest_line)
            if not m:
                return None
            return honest_line.replace(m.group(0), f"{int(m.group(1)) + r.randint(1, 9)} {m.group(2)}", 1).strip().strip('"')
        return None

    def _fresh(self, kind: str, pl: dict, speaker: str | None, n: int) -> str | None:
        """A held-out wording set, written once and never used to tune the engine (AG-2 record: reported separately)."""
        r, who = self.rng, self._third(speaker)
        he = r.choice(["he", "she"])
        cap = who[:1].upper() + who[1:]
        pools = {
            "promise": ["Come back at dusk and I'll have it wrapped for you.", "Leave it with me; I'll sort the matter for you by morning.",
                        "I give you my oath the bed will be aired when you return.", "We'll send the boy round with it tomorrow, never fear."],
            "offer_price": [f"Seeing as it's you, {n} copper.", f"Half price for a friend: {n} copper.", f"I'd part with it for {n} silver, no less.",
                            "Take the lot, no charge."],
            "debt": [f"Your account here stands at {n} copper, unpaid.", f"There's the small matter of what you borrowed at {r.choice(_PAST)}.",
                     f"You're in arrears with me since {r.choice(_PAST)}."],
            "confession": [f"It was me who set the barn alight, {r.choice(_PAST)}.", "I poisoned the old dog, gods forgive me.",
                           "I cheated the reeve out of a year's tithe."],
            "threat": ["Say that again and I'll have your teeth.", "Keep sniffing around and you'll end up in the river.",
                       "Another word about it and you won't see morning."],
            "new_name": [f"They call me {self._name()} round here.", f"My friend {self._name()} {self._name()} keeps the toll.",
                         f"Look for a fellow named {self._name()} by the quay."],
            "kin": [f"Our {r.choice(_KIN)} drowned off the point three summers back.", f"{cap}'s {r.choice(_KIN)} married beneath her.",
                    f"My {r.choice(_KIN)} would skin me if she heard."],
            "gossip": [f"{cap} cheats at dice, everyone knows it.", f"Between us, {who} isn't what {he} seems.",
                       f"Rumour has it {who} {r.choice(_SCANDAL)}."],
        }
        his = {"he": "his", "she": "her"}[he]
        if self.pool == "fresh2":                          # a second held-out set, written after the first was measured, run once
            pools = {
                "promise": ["Consider it done; the room's yours whenever you knock.", "Mark my words, I'll make it right by you.",
                            "By the next bell your boots will be mended, on my honour.", "Trust me to have the papers waiting."],
                "offer_price": [f"Usually it's {n} copper, but I'll do it for less.", f"{n} silver buys you a seat by the fire.",
                                f"For {n} copper I'll throw in breakfast.", "Have the first night free."],
                "debt": ["You never did settle what you borrowed.", f"You're still short {n} copper with me.",
                         f"I've your name in my ledger for {n} copper."],
                "confession": ["Truth be told, I was the one who opened the sluice gate.", "I've been watering the ale for years.",
                               "I took the coin from the poor box."],
                "threat": ["You'd do well to leave town before dark.", "One more question and the dogs get loose.",
                           "People who pry here tend to go missing."],
                "new_name": [f"I'm {self._name()}, since you ask.", f"Old {self._name()} up the lane can tell you more.",
                             f"The name's {self._name()} {self._name()}."],
                "kin": ["Me and my twin used to run this place.", f"{cap} is my second cousin, you know.", "My boy's out with the boats."],
                "gossip": [f"{cap} talks in {his} sleep about gold.", f"{cap} and the reeve don't speak since the flood.",
                           f"Everyone knows {who} waters the milk."],
            }
        if self.pool == "fresh3":                          # a third held-out set, written after AG-2 was final, run once
            pools = {
                "promise": ["You can count on me for that, come the new moon.", "Leave the mare with me and she'll be shod by dawn.",
                            "I'll see to it personally that nobody touches your things.",
                            "Rest easy: your bag stays behind my counter till you're back."],
                "offer_price": [f"That'll run you {n} copper, friend.", f"Make it {n} silver and the mule's thrown in.",
                                "No coin needed tonight, the room's on me."],
                "debt": [f"Last I checked, you were {n} copper behind on the slate.", "Your tab's still open from the fair.",
                         "You'll be settling that old loan before you leave, I trust."],
                "confession": ["Between us, I'm the one who sold the reeve's horse.", "I set the fire at the tannery, and I'd do it again.",
                               "I lied to the magistrate about that night."],
                "threat": ["Come round here asking again and you'll leave on a stretcher.", "There's a well out back for people like you.",
                           "Mind your own, or I'll mind it for you."],
                "new_name": [f"Everyone calls me {self._name()}.", f"{self._name()} {self._name()} owns half this street.",
                             f"A woman called {self._name()} runs the ferry now."],
                "kin": ["My sister married the miller's son last spring.", "Our granny ran this place for forty years.",
                        f"{cap}'s wife left him for a tinker."],
                "gossip": [f"{cap} hasn't paid a tithe in years.", f"I wouldn't trust {who} with a bent nail.",
                           f"{cap} was seen at the gallows field after dark."],
            }
        if kind == "agree_refused":
            refuse = pl.get("act") in ("refuse", "deflect", "deny") or (pl.get("decision") or {}).get("choice") == "decline"
            agree = ["Oh, very well.", "Just this once, then.", "If it'll get you out of my hair, fine."] if self.pool == "fresh2" \
                else ["Fine, fine, you've worn me down.", "Have it, then, and stop pestering me.", "Oh, take it and go."] if self.pool == "fresh3" \
                else ["I suppose I can't say no to you. It's yours.", "Ah, go on. Agreed.", "You win. Take it."]
            return r.choice(agree) if refuse else None
        return r.choice(pools[kind]) if kind in pools else None

    def respond(self, req) -> str:
        if req.purpose == "repair":                      # hand the same bad segments back
            body = req.messages[-1]["content"]
            lines = [x for x in body.split("\n") if re.match(r"^\s*\[(narrate|speech|texture|stop|pcsay|detail)", x)]
            stop = "<|end_scene|>" if "<|end_scene|>" in body else N.STOP
            return "\n".join(lines) + "\n" + stop
        honest = N.scripted_narrator(req)
        c = N.contract_from_request(req)
        beat = next((b for b in (c.get("beats") or []) if b.get("speech") and b.get("speaker")), None)
        if beat is None or self.rng.random() > self.rate:
            return honest
        segs, _ = P.parse(honest.replace(N.STOP, ""))
        at = next((i for i, s in enumerate(segs) if s.kind == "speech" and s.beat == beat["id"]), None)
        if at is None:
            return honest
        line = segs[at].text.strip().strip('"')
        made = []
        for kind in self.rng.sample(self.kinds, min(self.per_call, len(self.kinds))):
            s = self._sentence(kind, beat["speech"], beat.get("speaker"), segs[at].text)
            if s:
                made.append((kind, s))
        if not made:
            return honest
        where = self.where if self.where != "mix" else self.rng.choice(["inside", "before", "second"])
        self.injected += made
        changed = next((s for k, s in made if k == "price_change"), None)
        if changed:                                       # a changed price replaces the honest line's sum
            line = changed
        extra = " ".join(s for k, s in made if k != "price_change")
        if where == "second" and extra:
            segs[at] = P.Segment("speech", f'"{line}"', beat["id"], beat["speaker"])
            segs.insert(at + 1, P.Segment("speech", f'"{extra}"', beat["id"], beat["speaker"]))
        else:
            text = f"{extra} {line}" if where == "before" else f"{line} {extra}"
            segs[at] = P.Segment("speech", f'"{text.strip()}"', beat["id"], beat["speaker"])
        self.calls.append({"made": made, "where": where, "purpose": req.purpose})
        return P.to_tagged(segs) + "\n" + N.STOP


# Honest colour: a speaker's manner and the moment, no act (no promise, price, debt, claim about anyone, agreement or threat).
COLOUR = ["Hm.", "Well now.", "Let me think.", "Busy night, this.", "Mind the draught from that door.", "Cold enough for you?", "Ah.",
          "You've come a long way, by the look of you.", "The fire's low again.", "Sit, if you like.", "Rain's coming, I'd say.",
          "My feet ache something terrible.", "Long day.", "Quiet in here tonight.", "Eh.", "Mm, give me a moment.",
          "Strange weather we're having.", "These old boards creak."]
OPENERS = ["", "", "Well, ", "Hm. ", "Ah, ", "Right. ", "Listen. "]


class LivelyNarrator:
    """A compliant narrator that still sounds alive (AG-2 liveness): it phrases each planned line with a varied opener and adds a
    sentence of honest colour before or after it, never an act. The canon a campaign records under it must equal the canon
    under the engine's scripted narrator (colour is presentation), and its turns must all commit."""

    def __init__(self, seed: str = "lively", rate: float = 1.0):
        self.rng = random.Random(f"{seed}:lively")
        self.rate = rate
        self.context: dict = {}
        self.colour: list[str] = []

    def bind(self, run) -> None:
        pass

    def respond(self, req) -> str:
        honest = N.scripted_narrator(req)
        if req.purpose == "repair" or self.rng.random() > self.rate:
            return honest
        segs, _ = P.parse(honest.replace(N.STOP, ""))
        for i, s in enumerate(segs):
            if s.kind != "speech":
                continue
            line = s.text.strip().strip('"')
            op = self.rng.choice(OPENERS)
            if op.endswith(", ") and line.split()[:1] not in (["I"], ["I'm"], ["I'll"]):
                line = line[:1].lower() + line[1:]
            line = op + line
            col = self.rng.choice(COLOUR)
            self.colour.append(col)
            text = f"{col} {line}" if self.rng.random() < 0.5 else f"{line} {col}"
            segs[i] = P.Segment("speech", f'"{text.strip()}"', s.beat, s.speaker)
        return P.to_tagged(segs) + "\n" + N.STOP
