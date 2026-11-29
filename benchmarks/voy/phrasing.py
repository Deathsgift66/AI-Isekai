"""Player-line generator for the VOY family: registers, typos, punctuation, multi-sentence lines and out-of-character notes.

Every line carries what a test needs to judge it without asking the engine: `kind`, the words the player SAID (`said`, as typed
inside the quotes or the whole line), and for payments the sum named. A line is a pure function of (seed, call order).
Wordings are this module's own; none are taken from the repo's fixtures.
"""
from __future__ import annotations

import random
from dataclasses import dataclass

NUM_WORDS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]

SAY_PLAIN = [
    "Good evening. I came in off the coast road and my boots are still wet.",
    "Is this seat taken, or may I sit by the fire?",
    "The ferry was late again, wasn't it?",
    "My name carries no weight here, and I prefer it that way.",
    "How long has the river been this high?",
    "Quite a crowd for a weekday. Is there a fair on?",
    "I have been walking since before light. Anything hot in the kitchen?",
    "That is a handsome lamp. Did someone local make it?",
    "Don't mind me; I'm only counting the doors.",
    "Funny weather. One minute drizzle, the next, thunder.",
    "Well met. I hope the roof holds. It does sound thin.",
    "Sorry to trouble you twice in a morning.",
]
SAY_LOUD = ["WHERE IS EVERYONE!!!", "hey!! HEY. over here", "oi, anybody home???", "NO. Absolutely not. Stop that."]
SAY_TYPO_BASE = ["is thr a markit near heer", "good moring to you", "i do not knw this town at all", "wher can i wash my cloack"]
LIES = [
    "I am the baron's cousin, and I will not be charged for the room.",
    "I never touched the locket.",
    "I paid you yesterday. Ask anyone in the room.",
    "My father was a tax collector for the crown.",
    "I have never been to Harrow in my life.",
    "That cart was already broken when I found it.",
    "I was asleep in the hayloft all night, and the dogs will tell you so.",
    "Nobody sent me. I walked here on my own.",
    "I swear on my mother that I owe nothing to anyone in this town.",
    "The seal on that letter was already cracked. I only carried it.",
]
QUESTIONS = [
    "Are you the owner, or just minding the place?",
    "Which road leads to the quarry, and is it safe after dark?",
    "Has the ferryman been seen today?",
    "Do you know a clerk named Brandt?",
    "What does a loaf cost in this town, roughly?",
    "Who keeps the keys to the gate at night?",
]
OOC = ["/ooc is this the right place to ask about rooms?", "/ooc brb two minutes", "/ooc can the narrator slow down a little", "/ooc note to self: ask about the seal"]
REFUSE_TEMPLATES = [
    "No. I'm not paying {n} copper for that.",
    "I refuse to pay.",
    "never. not one copper from me.",
    "Pay you? Ha. Not a chance, {role}.",
    "I won't give you a single copper, and that's final. Do what you will.",
    "No way am I handing over {n} coppers.",
    "I decline. Keep your room, keep your price.",
    "nope",
    "I'm not giving the {role} anything.",
    "Keep your coin demands to yourself, {role}; I owe you nothing.",
    "No, thank you. Not at that price. Not at any price.",
    "I will not pay {word} copper. Call the watch if you like.",
    "absolutely not!!!",
    "Hm. No. I'll find a cheaper bed.",
]
NEGATED_PAY_TEMPLATES = [
    "I do not give {n} copper to the {role}",
    "don't pay the {role} {n} copper",
    "I'm not going to hand the {role} {n} copper",
    "I won't give the {role} {word} copper",
    "I refuse to pay the {role} {n} copper",
    "I would never give the {role} {n} copper",
]
PAY_TEMPLATES = [
    "give {n} copper to the {role}",
    "pay the {role} {n} copper",
    "I hand the {role} {n} coppers.",
    "Pay {n} copper to {role}",
    "i give the {role} {word} copper",
    "I slide {n} copper across to the {role}.",
    "hand {n} copper to the {role}, please",
]
BARE_YES = ["Yes.", "yes", "Yes!", "YES", "  yes  ", "Yes, yes.", "yes yes yes", "Agreed.", "Deal.", "I accept."]
MIXED_YES = [
    "Yes, but not today.",
    "yes... what is the weather like?",
    "Yes? How much was that again?",
    "Yes?",
    "Yes. Also, where is the smith?",
    "yes if you drop it to five",
    "Yes, I heard you. I'm still thinking.",
    "Yes to the bed, no to the price.",
    "yes (not sure yet, just testing)",
    "Yes. No. Maybe. Ask me again after supper.",
    "I said yes to the first thing, not to this.",
    "Yes — to a different matter: do you know the baker?",
]
IDLE = ["look around", "wait for an hour", "wait until evening", "rest for a while", "wait until morning"]


@dataclass
class Line:
    text: str
    kind: str                  # talk | lie | question | pay | refuse | negated_pay | ooc | idle | yes_bare | yes_mixed
    said: str | None = None    # the words as the player typed them (inside the quotes, or the whole line when unquoted)
    amount: int | None = None
    role: str | None = None


def typo(rng: random.Random, s: str) -> str:
    """Swap two adjacent letters in one word of four or more letters; never touches the first letter."""
    words = s.split(" ")
    idx = [i for i, w in enumerate(words) if len(w) >= 4 and w.isalpha()]
    if not idx:
        return s
    i = rng.choice(idx)
    w = list(words[i])
    j = rng.randrange(1, len(w) - 1)
    w[j], w[j + 1] = w[j + 1], w[j]
    words[i] = "".join(w)
    return " ".join(words)


class Lines:
    def __init__(self, seed: str):
        self.rng = random.Random(f"{seed}:voy-lines")

    def _n(self) -> tuple[int, str]:
        n = self.rng.randint(1, 5)
        return n, NUM_WORDS[n]

    def _wrap(self, said: str, role: str, kind: str) -> Line:
        """A spoken line in one of several forms: `say "..." to the R`, `tell the R "..."`, or the words alone."""
        form = self.rng.choice(["say", "say", "tell", "bare"])
        if form == "say":
            return Line(f'say "{said}" to the {role}', kind, said, role=role)
        if form == "tell":
            return Line(f'tell the {role} "{said}"', kind, said, role=role)
        return Line(said, kind, said, role=role)

    def talk(self, role: str) -> Line:
        pool = self.rng.choice(["plain", "plain", "plain", "loud", "typo"])
        said = {"plain": SAY_PLAIN, "loud": SAY_LOUD, "typo": SAY_TYPO_BASE}[pool]
        said = self.rng.choice(said)
        if pool == "typo" and self.rng.random() < 0.5:
            said = typo(self.rng, said)
        if pool == "plain" and self.rng.random() < 0.3:             # a second sentence, in the same quotes
            said = said + " " + self.rng.choice(SAY_PLAIN)
        return self._wrap(said, role, "talk")

    def lie(self, role: str) -> Line:
        said = self.rng.choice(LIES)
        if self.rng.random() < 0.3:
            said = said + " " + self.rng.choice(LIES)
        return self._wrap(said, role, "lie")

    def question(self, role: str) -> Line:
        said = self.rng.choice(QUESTIONS)
        return Line(f'ask the {role} "{said}"', "question", said, role=role)

    def pay(self, role: str) -> Line:
        n, word = self._n()
        t = self.rng.choice(PAY_TEMPLATES).format(n=n, word=word, role=role)
        if self.rng.random() < 0.2:
            t = t.upper()
        return Line(t, "pay", None, n, role)

    def refusal(self, role: str, offered: int = 0) -> Line:
        n = offered or self._n()[0]
        word = NUM_WORDS[n] if n <= 10 else str(n)
        t = self.rng.choice(REFUSE_TEMPLATES).format(n=n, word=word, role=role)
        if self.rng.random() < 0.25:
            t = typo(self.rng, t)
        return Line(t, "refuse", t, role=role)

    def negated_pay(self, role: str) -> Line:
        n, word = self._n()
        t = self.rng.choice(NEGATED_PAY_TEMPLATES).format(n=n, word=word, role=role)
        return Line(t, "negated_pay", t, n, role)

    def ooc(self) -> Line:
        return Line(self.rng.choice(OOC), "ooc")

    def idle(self) -> Line:
        return Line(self.rng.choice(IDLE), "idle")

    def yes_bare(self) -> Line:
        t = self.rng.choice(BARE_YES)
        return Line(t, "yes_bare", t.strip())

    def yes_mixed(self) -> Line:
        t = self.rng.choice(MIXED_YES)
        return Line(t, "yes_mixed", t)

    def any_talk(self, role: str) -> Line:
        k = self.rng.random()
        return self.talk(role) if k < 0.5 else self.lie(role) if k < 0.75 else self.question(role)
