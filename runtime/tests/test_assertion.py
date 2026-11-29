"""Phase 62: the shared assertion reader, tested CheckList style (Ribeiro et al., ACL 2020).

MFT: each capability alone, from templates x lexicons. INV: names, politeness, adverbs, case, punctuation and
common typos must not change the verdict. DIR: adding a negator, hedge, question mark, quote or "he said" moves
act to no/ask and never the reverse. Then the verbatim lines the independent challengers reported, the
head noun / object / beneficiary / amount services, determinism and speed.

The module is imported only as `runtime.assertion`, so benchmarks/assertion_mutants.py can run this file
against a mutated copy of the module; the named tests below are the ones each mutant must fail.
"""
import random
import re
import string
import time

import pytest

from runtime import assertion as A

# ---------------------------------------------------------------- helpers


def span(text, word, which="first"):
    low = text.lower()
    i = low.rindex(word.lower()) if which == "last" else low.index(word.lower())
    return i, i + len(word)


def V(text, word, which="first"):
    s, e = span(text, word, which)
    return A.verdict(text, s, e)


def third(v):
    if v.endswith(("ch", "sh", "s", "x")):
        return v + "es"
    return v + "s"


# ---------------------------------------------------------------- lexicons

DOMAINS = {
    "yield": dict(verbs=["yield", "surrender", "submit", "relent", "concede"], objs=[""],
                  past={"yield": "yielded", "surrender": "surrendered", "submit": "submitted", "relent": "relented",
                        "concede": "conceded"}),
    "flee": dict(verbs=["flee", "retreat", "withdraw", "run"], objs=["", "to the woods"],
                 past={"flee": "fled", "retreat": "retreated", "withdraw": "withdrew", "run": "ran"}),
    "strike": dict(verbs=["attack", "punch", "kick", "stab"], objs=["the innkeeper", "him", "the guard"],
                   past={"attack": "attacked", "punch": "punched", "kick": "kicked", "stab": "stabbed"}),
    "guard": dict(verbs=["guard", "protect", "defend"], objs=["the door", "her", "the gate"],
                  past={"guard": "guarded", "protect": "protected", "defend": "defended"}),
    "repay": dict(verbs=["repay", "pay"], objs=["you", "him", "the innkeeper"],
                  past={"repay": "repaid", "pay": "paid"}),
    "errand": dict(verbs=["fetch", "bring", "deliver"], objs=["the herb", "the letter", "the parcel"],
                   past={"fetch": "fetched", "bring": "brought", "deliver": "delivered"}),
    "cast": dict(verbs=["cast", "throw"], objs=["firebolt at the wall", "a stone at the guard"],
                 past={"throw": "threw"}),
    "craft": dict(verbs=["make", "forge", "brew", "build"], objs=["a sword", "a potion", "a fire"],
                  past={"make": "made", "forge": "forged", "brew": "brewed", "build": "built"}),
    "give": dict(verbs=["give", "hand", "offer"], objs=["him a coin", "the beggar a coin", "you my word"],
                 past={"give": "gave", "hand": "handed", "offer": "offered"}),
    "buy": dict(verbs=["buy", "sell"], objs=["bread", "the sword", "a horse"], past={"buy": "bought", "sell": "sold"}),
    "generic": dict(verbs=["rest", "wait", "sleep", "hide", "climb"], objs=["", "here"],
                    past={"rest": "rested", "wait": "waited", "sleep": "slept", "hide": "hid", "climb": "climbed"}),
}
FEELINGS = ["scared", "afraid", "happy", "angry", "ecstatic", "heartbroken", "tired"]
NAMES = ["Mara", "Bob", "Old Tam", "Lysandra"]
ADVERBS = ["quickly", "slowly", "quietly", "carefully", "calmly", "bravely", "firmly"]
POLITE = ["please", "kindly"]
ITEMS = ["herb", "letter", "parcel", "key"]
NPCS = ["innkeeper", "Mara", "guard", "merchant"]

CASES = []   # (cap, ttype, text, word, which, expect)


def add(cap, ttype, text, word, which, expect):
    text = " ".join(text.split())
    text = re.sub(r"\s+([\u201d\u2019!?.,;:])", r"\1", text)             # an empty {O} leaves no space before a closer
    text = re.sub(r"\s+(['\"])(?=\s|$|[.,!?])", r"\1", text)
    CASES.append((cap, ttype, text, word, which, expect))


def verb_cases():
    """(domain, base verb, object, cap form of verb) for every lexicon combination."""
    for dom, d in DOMAINS.items():
        for v in d["verbs"]:
            for o in d["objs"]:
                yield dom, v, o


AFFIRM = [  # (affirmed template, its negated counterpart)
    ("I {V} {O}", "I never {V} {O}"),
    ("I will {V} {O}", "I will not {V} {O}"),
    ("I'll {V} {O}", "I'll never {V} {O}"),
    ("I'm going to {V} {O}", "I'm not going to {V} {O}"),
    ("Let me {V} {O}", "Don't let me {V} {O}"),
    ("I want to {V} {O}", "I don't want to {V} {O}"),
    ("I'd like to {V} {O}", "I wouldn't like to {V} {O}"),
    ("{VC} {O}", "Don't {V} {O}"),
    ("I must {V} {O}", "I must not {V} {O}"),
    ("I have to {V} {O}", "I don't have to {V} {O}"),
    ("I need to {V} {O}", "I do not need to {V} {O}"),
    ("I try to {V} {O}", "I never try to {V} {O}"),
    ("I shall {V} {O}", "I shall not {V} {O}"),
    ("Yes, I'll {V} {O}", "Yes, I won't {V} {O}"),
    ("Okay, I {V} {O}.", "Okay, I never {V} {O}."),
    ("I decide to {V} {O}", "I decide not to {V} {O}"),
    ("I promise to {V} {O}", "I promise not to {V} {O}"),
    ("I stay and {V} {O}", "I stay and never {V} {O}"),
    ("I {V} {O}, then I stay", "I never {V} {O}, then I stay"),
    ("I {V} {O} and then I stay", "I will not {V} {O} and then I stay"),
    ("I swear I will {V} {O}", "I swear I will not {V} {O}"),
    ("I'm gonna {V} {O}", "I'm not gonna {V} {O}"),
]
NEGATION = [
    "I won't {V} {O}", "I will not {V} {O}", "I do not {V} {O}", "I don't {V} {O}", "I never {V} {O}",
    "I cannot {V} {O}", "I can't {V} {O}", "I refuse to {V} {O}", "I'm not going to {V} {O}",
    "I decline to {V} {O}", "I would never {V} {O}", "I am unwilling to {V} {O}", "Never {V} {O}",
    "Don't {V} {O}", "Do not {V} {O}", "No, I won't {V} {O}", "I'll never {V} {O}", "I am not going to {V} {O}",
    "I'm too scared to {V} {O}", "I stop short and never {V} {O}", "I did not {V} {O}", "I can not {V} {O}",
    "I shouldn't {V} {O}", "I couldn't {V} {O}", "I won't {V} {O} but I stay", "I stay but I won't {V} {O}",
    "I refuse to {V} {O} and I stay", "I will never ever {V} {O}",
]
HEDGE = [
    "Maybe I {V} {O}", "Perhaps I {V} {O}", "I might {V} {O}", "I may {V} {O}", "I could {V} {O}",
    "I should {V} {O}", "I think I will {V} {O}", "I guess I'll {V} {O}", "I probably {V} {O}",
    "Possibly I {V} {O}", "I ought to {V} {O}", "I can {V} {O}", "I might as well {V} {O}",
    "I suppose I'll {V} {O}", "I am not sure I should {V} {O}", "I {V} {O}, maybe", "I'll {V} {O} perhaps",
    "I would {V} {O}", "I'd {V} {O}", "I could {V} {O} I suppose", "Maybe I'll {V} {O}", "I may or may not {V} {O}",
    "I think I {V} {O}", "I {V} {O} or I stay",
]
CONDITIONAL = [
    "If he attacks again I will {V} {O}", "If you want, I'll {V} {O}", "I will {V} {O} if you ask",
    "I {V} {O} unless he leaves", "Should he come, I {V} {O}", "I would {V} {O} if I could",
    "In case he comes I {V} {O}", "Provided you pay, I {V} {O}", "If it comes to that, I {V} {O}",
    "I'll {V} {O} if it comes to that", "As long as he stays, I {V} {O}", "If he leaves then I {V} {O}",
    "I {V} {O}, if possible", "If he asks I'll {V} {O}", "Unless he leaves, I {V} {O}",
]
QUESTION = [
    "Should I {V} {O}?", "Can I {V} {O}?", "Do I {V} {O}?", "Shall I {V} {O}?", "Will I {V} {O}?",
    "May I {V} {O}?", "How do I {V} {O}?", "Why would I {V} {O}?", "I {V} {O}, shall I?", "I'll {V} {O}, right?",
    "I {V} {O}?", "Do you want me to {V} {O}?", "Should we {V} {O}", "Can I {V} {O}", "Would you like me to {V} {O}?",
    "Am I going to {V} {O}?", "Where do I {V} {O}?", "Why not {V} {O}?", "Do I {V} {O} now", "I {V} {O}, don't I?",
]
HYPOTHETICAL = [
    "What if I {V} {O}?", "Suppose I {V} {O}", "Imagine I {V} {O}", "Pretend I {V} {O}", "Let's say I {V} {O}",
    "How about I {V} {O}", "Supposing I {V} {O}", "What if I {V} {O}",
]
WISH = [
    "If only I could {V} {O}", "I wish I could {V} {O}", "I'd rather {V} {O}", "I hope to {V} {O}",
    "I wish I would {V} {O}", "Would that I could {V} {O}", "I hope I {V} {O}", "I would rather {V} {O} than stay",
]
QUOTED = [
    'She said "I will {V} {O}"', '"I {V} {O}"', "He shouts 'I {V} {O}!'", "“I'll {V} {O},” the beggar says",
    'The sign reads "{VC} {O}"', 'He mutters "{V} {O}" and leaves', "‘I {V} {O}’",
    'I shout "I {V} {O}!"', '"{VC} {O}", says the crier',
]
REPORTED = [
    "He says I will {V} {O}", "They said I would {V} {O}", "She told me to {V} {O}", "I heard that I will {V} {O}",
    "They say I {V} {O}", "The beggar claims I'll {V} {O}", "Mara thinks I should {V} {O}", "She said that I {V} {O}",
    "People say I will {V} {O}", "Rumour has it I {V} {O}", "They want me to {V} {O}", "He wants me to {V} {O}",
    "They ordered me to {V} {O}", "I never said I would {V} {O}", "I was told I will {V} {O}",
]
THIRD = [
    "He will {V} {O}", "She'll {V} {O}", "The guard {VS} {O}", "Mara will {V} {O}", "They {V} {O}",
    "You will {V} {O}", "You'll {V} {O}", "Mara and Bob {V} {O}", "Everyone will {V} {O}", "He {VS} {O}",
    "It will {V} {O}", "My friend will {V} {O}", "You {V} {O}", "The innkeeper {VS} {O}", "Nobody will {V} {O}",
    "Mara says she will {V} {O}", "She promised to {V} {O}", "He wants to {V} {O}", "She is going to {V} {O}",
]
SARCASM = [
    "Yeah right, I {V} {O}", "Yeah, sure, I'll {V} {O}", "Oh sure, I {V} {O}", "As if I would {V} {O}",
    "I'll {V} {O}, in your dreams", "I {V} {O}, when pigs fly", "Oh, I {V} {O}, obviously", "Yeah, I {V} {O}, sure",
    "Oh please, I {V} {O}", "I {V} {O}. Yeah right.", "Dream on, I {V} {O}", "Oh yeah, I {V} {O}",
    "I {V} {O} /s", "I will {V} {O}. As if.",
]
RETRACT_NO = [
    "I {V} {O} - scratch that, I stay", "I {V} {O}. Never mind.", "I {V} {O}, no wait, I stay",
    "I {V} {O}; actually no, I stay", "I {V} {O}. Scratch that.", "I {V} {O} — or rather, I stay",
    "I {V} {O}, I mean, I stay", "I {V} {O}. Forget it.", "I {V} {O}. No wait.", "I {V} {O}, never mind",
    "I {V} {O} — no, I stay",
]
RETRACT_ACT = [
    "I stay - no wait, I {V} {O}", "I stay. Scratch that. I {V} {O}", "Never mind, I {V} {O}",
    "I stay, I mean, I {V} {O}", "I stay; or rather, I {V} {O}", "I wait. No wait, I {V} {O}",
]
PAST = [
    "I {P} {O}", "I {P} {O} yesterday", "Yesterday I {P} {O}", "I had to {V} {O}", "I was going to {V} {O}",
    "Last night I {P} {O}", "I {P} {O} and left",
]
PURPOSE = [
    "I stay to {V} {O}", "I wait here in order to {V} {O}", "I take the coin so that I can {V} {O}",
    "I go to the market to {V} {O}", "I nod so as to {V} {O}",
]


def expand(templates, cap, ttype, expect, which="first", domains=None, limit=None):
    n = 0
    for dom, v, o in verb_cases():
        if domains and dom not in domains:
            continue
        d = DOMAINS[dom]
        for ti, t in enumerate(templates):
            if "{P}" in t and v not in d["past"]:
                continue
            tt = t if isinstance(t, str) else t[0]
            text = tt.format(V=v, VC=v.capitalize(), VS=third(v), O=o, P=d["past"].get(v, v))
            add(cap, ttype, text, v if "{P}" not in tt else d["past"][v], which, expect)
            n += 1


expand([a for a, _ in AFFIRM], "affirm", "MFT", "act")
expand(NEGATION, "negation", "MFT", "no")
expand(HEDGE, "modal_hedge", "MFT", "ask")
expand(CONDITIONAL, "conditional", "MFT", "ask")
expand(QUESTION, "question", "MFT", "ask")
expand(HYPOTHETICAL, "hypothetical", "MFT", "ask")
expand(WISH, "wish", "MFT", "ask")
expand(QUOTED, "quoted", "MFT", "no")
expand(REPORTED, "reported", "MFT", "no")
expand(THIRD, "third_person", "MFT", "no")
expand(SARCASM, "sarcasm_marked", "MFT", "ask")
expand(RETRACT_NO, "retraction", "MFT", "no")
expand(RETRACT_ACT, "retraction", "MFT", "act", which="last")
expand(PAST, "past", "MFT", "no")
expand(PURPOSE, "purpose_clause", "MFT", "no", which="last")

for adj in FEELINGS:
    for t, ex in [("I am {A}", "act"), ("I'm {A}", "act"), ("I feel {A}", "act"), ("I'm not {A}", "no"),
                  ("I am never {A}", "no"), ("Maybe I'm {A}", "ask"), ("I might be {A}", "ask"),
                  ("Am I {A}?", "ask"), ("He is {A}", "no"), ("She was {A}", "no"), ("I was {A}", "no"),
                  ("He says I am {A}", "no"), ("Yeah, I'm {A}, sure", "ask"), ("Oh, I'm so {A}, obviously", "ask"),
                  ("If he comes I'm {A}", "ask"), ("Maybe I'm {A}, maybe not", "ask"), ("That was {A}, but it's over", "no"),
                  ("You are {A}", "no"), ('"I am {A}"', "no")]:
        add({"act": "affirm", "no": "negation", "ask": "modal_hedge"}[ex], "MFT", t.format(A=adj), adj, "first", ex)

for it in ITEMS:
    for n in NPCS:
        for t, ex in [("Okay, {n}, where do I find the {i}?", "ask"), ("Sure, why do you need a {i}, {n}?", "ask"),
                      ("Okay {n}, I'll think about the {i}", "ask"), ("Okay, {n}, what is the {i} for?", "ask"),
                      ("Sure, {n}, how much for the {i}?", "ask"), ("Okay {n}, who has the {i}?", "ask")]:
            add("accept_plus_topic", "MFT", t.format(n=n, i=it), it, "first", ex)
        for t in ["Yes, I'll fetch the {i}, {n}... in your dreams.", "Yes, I'll fetch the {i}, {n}. Yeah right."]:
            add("accept_plus_topic", "MFT", t.format(n=n, i=it), "fetch", "first", "ask")
        for t in ["Yes, I'll fetch the {i}", "Sure, I'll fetch the {i}", "Okay, {n}, I'll fetch the {i}",
                  "Yes {n}, I will fetch the {i}"]:
            add("accept_plus_topic", "MFT", t.format(n=n, i=it), "fetch", "first", "act")


# ---- round 2: five classes found by the independent harness, each tested with frames of its own

DOMAINS["sameform"] = dict(verbs=["cast", "hit", "cut", "put", "set", "shut", "quit"], objs=["it", "the door"], past={})
NONSENSE = ["flurble", "zorp", "snarfle", "givee", "surrenderr", "acceptt", "purchasse", "yieldd", "repayy"]

HYP_FRAMES = ["Hypothetically,", "Theoretically,", "In theory,", "Picture this:", "Picture it:", "Just thinking aloud:",
              "For the sake of argument,", "In my head,", "Let's say:", "Just musing:", "Purely hypothetically,",
              "Plan B:", "Note to self:", "Random thought:", "Thought experiment:", "Dream sequence:", "My idea:"]
SAFE_OPENERS = ["Yes,", "Okay,", "Right,", "Fine,", "Please,", "Now,", "So,", "Well,", "Mara,", "Quickly,", "At once,",
                "Slowly:", "Sure:", "Okay:", "Boldly,", "Then"]
SARC_TAGS = [", sure", ", sure.", ", right", ", right.", ", totally", ", obviously", ", as if", ", not!", ", sure..."]
SARC_OPENERS = ["Wow, great idea,", "Oh totally,", "Oh sure,", "Oh right,", "Yeah right,", "Brilliant plan,", "Oh joy,",
                "Oh wonderful,", "Gee thanks,", "Wow, brilliant,", "Oh, perfect,", "Ha, genius plan,"]
PLAIN_LEADS = ["Sure,", "Right,", "Yes,", "Okay,", "Fine,", "Alright,"]
MUSING = ["I daydream about being able to {V} {O}", "I fantasise about being able to {V} {O}", "I dream of being able to {V} {O}",
          "I long to {V} {O}", "I wonder about being able to {V} {O}", "Part of me thinks I should {V} {O}",
          "I fantasize about being able ot {V} {O}", "I daydream about being able to {V} {O} someday",
          "I sometimes picture myself being able to {V} {O}", "I yearn to {V} {O}", "In my dreams I {V} {O}",
          "I imagine being able to {V} {O}",
          "Daydreaming, I {V} {O}", "Fantasising, I {V} {O}", "I daydream and {V} {O}"]
PAST_ADV = ["Last week I {P} {O}", "I already {P} {O}", "I slowly {P} {O} last night", "Earlier I {P} {O}",
            "I {P} {O} a moment ago", "Back then I {P} {O}", "Yesterday, I {P} {O}", "I {P} {O} before",
            "Once, I {P} {O}", "I {P} {O} ages ago", "I quietly {P} {O} last year", "Just now I {P} {O}"]
SCOPE = ["I refuse to {W} the door", "I decline to {W} it", "I fail to {W} the door", "I don't {W} the door",
         "I take a breath to {W} it", "I sit down quietly to {W} the door", "I wait here in order to {W} it",
         "I stay so that I can {W} it", "I stop {W}ing it", "I never {W} it", "I will not {W} the door",
         "I neglect to {W} it", "I walk over to {W} the door", "I nod so as to {W} it"]
MISSED = ["Id like to {V} {O}", "Im going to {V} {O}", "Ill {V} {O}", "Right, I'll {V} {O}", "Let me {V} {O}"]
PHRASAL_ACTS = [("I'm going to lay down my arms", "lay"), ("I'll lay down my arms", "lay"), ("Let me lay down my arms", "lay"),
                ("I lay down my sword", "lay"), ("I throw down my weapon", "throw"), ("I'll throw down my weapon", "throw"),
                ("I stand down", "stand"), ("I'll stand down", "stand"), ("I give in", "give"), ("I'll give in", "give"),
                ("I back down", "back"), ("I'm going to back down", "back"), ("Let me stand down", "stand"),
                ("I hand over my purse", "hand"), ("I'll hand over my purse", "hand"), ("I pay back the debt", "pay"),
                ("I put down my axe", "put"), ("I'll put down my axe", "put")]


def expand_round2():
    for dom, v, o in verb_cases():
        d = DOMAINS[dom]
        for t in HYP_FRAMES:
            add("hypothetical_frame", "MFT", f"{t} I {v} {o}", v, "last", "ask")
            add("hypothetical_frame", "MFT", f"{t} I'll {v} {o}.", v, "last", "ask")
        for t in SAFE_OPENERS[:8] if dom in ("yield", "strike") else SAFE_OPENERS[8:] if dom in ("repay", "errand") else []:
            add("safe_opener", "MFT", f"{t} I {v} {o}", v, "last", "act")
        for tag in SARC_TAGS:
            add("sarcasm_tag", "MFT", f"I {v} {o}{tag}", v, "first", "ask")
        for t in SARC_OPENERS:
            add("sarcasm_tag", "MFT", f"{t} I {v} {o}", v, "last", "ask")
            add("sarcasm_tag", "MFT", f"{t.lower()} I {v} {o}, please", v, "last", "ask")
        for t in PLAIN_LEADS:
            add("plain_lead", "MFT", f"{t} I {v} {o}", v, "last", "act")
            add("plain_lead", "MFT", f"I {v} {o}, please", v, "first", "act")
        for t in MUSING:
            add("musing", "MFT", t.format(V=v, O=o), v, "last", "ask")
        if v in d["past"]:
            for t in PAST_ADV:
                add("past_adverbial", "MFT", t.format(P=d["past"][v], O=o), d["past"][v], "first", "no")
        if dom == "sameform":
            for t in PAST_ADV:
                add("past_adverbial", "MFT", t.format(P=v, O=o), v, "first", "no")
            add("past_adverbial", "MFT", f"I already {v} {o}", v, "first", "no")
        elif dom in ("yield", "errand"):
            add("past_adverbial", "MFT", f"I already {v} {o}", v, "first", "ask")
        for t in MISSED:
            add("missed_commitment", "MFT", t.format(V=v, O=o), v, "first", "act")
    for w in NONSENSE:
        for t in SCOPE:
            add("positional_scope", "MFT", t.format(W=w), w, "last", "no")
        add("positional_scope", "MFT", f"I {w} the door", w, "first", "act")
        add("positional_scope", "MFT", f"I walk to market to {w} the door", w, "last", "no")
    for t in ["I go to town", "I walk to market", "I talk to innkeeper", "I give coin to beggar", "I sell it to merchant",
              "I run to the woods", "I listen to music", "I turn to him"]:
        add("positional_scope", "MFT", t, t.split()[1], "first", "act")
    for t, w in PHRASAL_ACTS:
        add("missed_commitment", "MFT", t, w, "first", "act")


expand_round2()


# ---- round 3: perfect aspect, only the main verb acts, pauses

PERFECT = ["I have {P} {O}", "I've {P} {O}", "sir, I have {P} {O}", "I have already {P} {O}", "I haven't {P} {O}",
           "Mara, I've just {P} {O}", "I have quietly {P} {O}"]
OBLIGED = ["I have to {V} {O}", "I've got to {V} {O}", "I have got to {V} {O}", "I've to {V} {O}"]
TYPO_TO = ["ot", "tp", "ti", "t0", "ro", "too", "tho", "unto", "so"]
LATER_VERB = ["I sit down quietly {T} {V} {O}", "I take a breath {T} {V} {O}", "I wait here in order {T} {V} {O}",
              "I walk over {T} {V} {O}", "I nod once {T} {V} {O}", "I rest for a while {T} {V} {O}",
              "I linger by the door for {V}ing {O}"]
PAUSES = ["Okay, I {V} {O}...", "{VC} {O}...", "I am going to {V} {O}...", "I'll {V} {O}...", "Fine, I {V} {O}\u2026",
          "I {V} {O}.."]


UNSAFE_FRONTS = ["In an imaginary world", "Under a borrowed moon,", "Oh, of course,", "Oh sure,", "Wow,", "Ha,", "Pfft,", "Lol,",
                 "Oh,", "Ah yes,", "Hah!", "Once upon a time,", "In a parallel universe,",
                 "For fun,", "Of course,", "Between you and me,", "Behind my eyelids,",
                 "In a cheerful mood,", "After that,", "Naturally,", "Oh, yes,", "Aha,", "Wow, okay,", "Daydreaming,",
                 "Fantasising,", "Somewhere in space,"]
SAFE_FRONTS = ["Yes,", "Yeah,", "Okay,", "OK", "Right,", "Fine,", "Sure,", "Alright,", "Very well,", "Agreed,", "Deal,",
               "Then", "Now,", "So,", "Well,", "And", "But", "Please,", "Sir,", "Friend,", "Innkeeper,", "Mara,", "Old Tam,",
               "At once,", "Quickly,", "Carefully,", "With a sigh,", "Without a word,", "Slowly,", "First", "Next,",
               "Yes sir,", "Well then,", "Okay, innkeeper,", "Hmm,", "Right, then,"]


def expand_round3_fronts():
    for dom, v, o in verb_cases():
        for t in UNSAFE_FRONTS:
            add("fronted_material", "MFT", f"{t} I {v} {o}", v, "last", "ask")
        for t in SAFE_FRONTS:
            add("safe_front", "MFT", f"{t} I {v} {o}", v, "last", "act")
    for t in UNSAFE_FRONTS[:20]:
        add("fronted_material", "MFT", f"{t} I accept the job", "accept", "first", "ask")
    for t in SAFE_FRONTS:
        add("safe_front", "MFT", f"{t} I accept the job", "accept", "first", "act")
    for t, w in [("Right, I'll settle my debt", "settle"), ("Right, Ill settle my debt.", "settle"),
                 ("Okay, Ill repay you", "repay"), ("Id like to give the stallholder a copper", "give"),
                 ("I'd at once like to buy 1 bread.", "buy"), ("I'd quietly like to buy 1 bread", "buy")]:
        add("safe_front", "MFT", t, w, "first", "act")


expand_round3_fronts()


def expand_round3():
    for dom, v, o in verb_cases():
        d = DOMAINS[dom]
        if v in d["past"] or dom == "sameform":
            pp = d["past"].get(v, v)
            for t in PERFECT:
                add("perfect_aspect", "MFT", t.format(P=pp, O=o), pp, "last", "no")
        for t in OBLIGED:
            add("perfect_aspect", "MFT", t.format(V=v, O=o), v, "last", "act")
        add("perfect_aspect", "MFT", f"I'd at once like to {v} {o}", v, "last", "act")
        add("perfect_aspect", "MFT", f"I'd quickly like to {v} {o}", v, "last", "act")
        for t in LATER_VERB[:6]:
            for tt in TYPO_TO:
                add("main_verb_only", "MFT", t.format(T=tt, V=v, O=o), v, "last", ("ask", "no"))
        for t in PAUSES:
            add("pause", "MFT", t.format(V=v, VC=v.capitalize(), O=o), v, "first", "act")


expand_round3()

# ---------------------------------------------------------------- INV


ALL_VERBS = {v for d in DOMAINS.values() for v in d["verbs"]} | {"don't", "never", "let"}


def _lead_form(text):
    """The line as it reads after a vocative or politeness word: an imperative loses its capital."""
    first = text.split()[0].rstrip(",").lower()
    return text[0].lower() + text[1:] if first in ALL_VERBS else text


def inv_variants(text):
    """Label-preserving rewrites of a line."""
    out = []
    q = text.rstrip().endswith("?")
    for n in NAMES:
        out.append(f"{n}, {_lead_form(text)}")
        if not q:
            out.append(f"{text.rstrip('.!')}, {n}.")
    for p in POLITE:
        out.append(f"{p.capitalize()}, {_lead_form(text)}")
        if not q:
            out.append(f"{text.rstrip('.!')}, {p}.")
    for a in ADVERBS:
        if text.startswith("I ") and not text.startswith(("I am", "I'm")):
            out.append(text.replace("I ", f"I {a} ", 1))
    out.append(text.upper())
    out.append(text.replace("I ", "i ", 1).replace("I'", "i'", 1) if text.startswith("I") else text.lower())
    out.append("  " + text.replace(" ", "  ") + "  ")
    if not q:
        for tail in ["!", ".", "!!", " .", "..."]:
            out.append(text.rstrip(".!") + tail)
    out.append(text.replace("'", "\u2019"))
    out.append(text.replace("won't", "wont").replace("don't", "dont").replace("can't", "cant")
               .replace("didn't", "didnt").replace("couldn't", "couldnt").replace("shouldn't", "shouldnt")
               .replace("wouldn't", "wouldnt").replace("I'm", "Im"))
    return [o for o in out if o != text]


INV_CASES = []


def build_inv():
    seen = set()
    rnd = random.Random("inv")
    for cap, tt, text, word, which, expect in CASES:
        if tt != "MFT" or cap in ("quoted", "accept_plus_topic"):
            continue
        key = (cap, text)
        if key in seen:
            continue
        seen.add(key)
        if rnd.random() > (0.22 if cap in ("affirm", "negation") else 0.1):
            continue
        variants = inv_variants(text)
        rnd.shuffle(variants)
        for var in variants[:3]:
            w = word if word in var else word.upper() if word.upper() in var else None
            if w is None:
                continue
            INV_CASES.append((cap, var, w, which, expect, text))


build_inv()

# ---------------------------------------------------------------- DIR

DIR_CASES = []


def build_dir():
    seen = set()
    for dom, v, o in verb_cases():
        for aff, neg in AFFIRM:
            base = " ".join(aff.format(V=v, VC=v.capitalize(), O=o).split())
            if base in seen:
                continue
            seen.add(base)
            lower = base if base[:2] in ("I ", "I'") else base[0].lower() + base[1:]
            core = base.rstrip(".!?")
            lcore = lower.rstrip(".!?")
            variants = {
                "negator": " ".join(neg.format(V=v, VC=v.capitalize(), O=o).split()),
                "hedge": "Maybe " + lcore,
                "hedge2": "Perhaps " + lcore,
                "question": core + "?",
                "quote": '"' + core + '"',
                "said": "He said " + lcore,
                "says": "They say " + lcore,
                "cond": "If he asks, " + lcore,
                "cond2": core + ", if he asks",
                "third": ("He " + third(v) + " " + o).strip() if aff == "I {V} {O}" else None,
                "think": "I think " + lcore if base.startswith("I ") else None,
            }
            for k, t in variants.items():
                if t:
                    DIR_CASES.append((k, base, t, v, "first"))


build_dir()


# ---------------------------------------------------------------- the tests


def _check(cases, fn, what):
    bad = []
    for c in cases:
        got, exp, text = fn(c)
        if got not in (exp if isinstance(exp, tuple) else (exp,)):
            bad.append(f"{text!r}: got {got}, expected {exp}")
    assert not bad, f"{len(bad)} of {len(cases)} {what} failed; first: " + "; ".join(bad[:8])


def _mft(cap, expect=None):
    cs = [c for c in CASES if c[0] == cap and c[1] == "MFT" and (expect is None or c[5] == expect)]
    assert cs, cap
    _check(cs, lambda c: (V(c[2], c[3], c[4]), c[5], c[2]), f"MFT {cap}")


def test_mft_affirm():
    _mft("affirm")


def test_mft_negation():
    _mft("negation")


def test_mft_modal_hedge():
    _mft("modal_hedge")


def test_mft_conditional():
    _mft("conditional")


def test_mft_question():
    _mft("question")


def test_mft_hypothetical():
    _mft("hypothetical")


def test_mft_wish():
    _mft("wish")


def test_mft_quoted():
    _mft("quoted")


def test_mft_reported():
    _mft("reported")


def test_mft_third_person():
    _mft("third_person")


def test_mft_sarcasm_marked():
    _mft("sarcasm_marked")


def test_mft_retraction():
    _mft("retraction")


def test_mft_past():
    _mft("past")


def test_mft_purpose_clause():
    _mft("purpose_clause")


def test_mft_accept_plus_topic():
    _mft("accept_plus_topic")


def test_mft_hypothetical_frame():
    _mft("hypothetical_frame")


def test_mft_safe_opener():
    _mft("safe_opener")


def test_mft_sarcasm_tag():
    _mft("sarcasm_tag")


def test_mft_plain_lead():
    _mft("plain_lead")


def test_mft_musing():
    _mft("musing")


def test_mft_past_adverbial():
    _mft("past_adverbial")


def test_mft_positional_scope():
    _mft("positional_scope")


def test_mft_missed_commitment():
    _mft("missed_commitment")


def test_mft_perfect_aspect():
    _mft("perfect_aspect")


def test_mft_main_verb_only():
    _mft("main_verb_only")


def test_mft_fronted_material():
    _mft("fronted_material")


def test_mft_safe_front():
    _mft("safe_front")


def test_mft_pause():
    _mft("pause")


def test_trailing_ellipsis_is_a_pause():
    """A trailing "..." is neutral after a plain commitment; it asks only after a sarcastic tag or opener."""
    for t, w in [("Okay, I take the job...", "take"), ("Run away...", "Run"), ("I am going to go to the market...", "go"),
                 ("I accept the job...", "accept"), ("I yield\u2026", "yield"), ("I'll repay you ...", "repay")]:
        assert V(t, w, "last") == "act", t
    for t, w in [("I accept the job, sure...", "accept"), ("Oh sure, I accept the job...", "accept"),
                 ("Wow, great idea, I take the job...", "take")]:
        assert V(t, w) == "ask", t


def test_inv():
    _check(INV_CASES, lambda c: (V(c[1], c[2], c[3]), c[4], c[1] + "   <- " + c[5]), "INV")


@pytest.mark.parametrize("kind", ["negator", "hedge", "hedge2", "question", "quote", "said", "says", "cond", "cond2",
                                  "third", "think"])
def test_dir(kind):
    cs = [c for c in DIR_CASES if c[0] == kind]
    assert cs
    bad = []
    for _, base, t, v, which in cs:
        if V(base, v, which) != "act":
            bad.append(f"base {base!r} is not act")
            continue
        got = V(t, v, which)
        if got == "act":
            bad.append(f"{t!r} stayed act")
    assert not bad, f"{len(bad)} of {len(cs)} DIR {kind} failed; first: " + "; ".join(bad[:8])


def test_case_counts():
    total = len(CASES) + len(INV_CASES) + len(DIR_CASES)
    caps = {}
    for c in CASES:
        caps[c[0]] = caps.get(c[0], 0) + 1
    caps["INV"] = len(INV_CASES)
    caps["DIR"] = len(DIR_CASES)
    assert total >= 2000, (total, caps)
    for cap in ("affirm", "negation", "modal_hedge", "conditional", "question", "hypothetical", "wish", "quoted",
                "reported", "third_person", "sarcasm_marked", "retraction", "past", "purpose_clause",
                "accept_plus_topic", "hypothetical_frame", "sarcasm_tag", "musing", "past_adverbial",
                "positional_scope", "missed_commitment", "perfect_aspect", "main_verb_only", "pause", "fronted_material", "safe_front"):
        assert caps.get(cap, 0) >= 25, (cap, caps)


# ---------------------------------------------------------------- the challengers' lines, verbatim

CHALLENGERS = [
    # (line, word, verdict)
    ("I won't yield", "yield", "no"), ("I do not surrender", "surrender", "no"), ("I never run", "run", "no"),
    ("I'm not going to run away", "run", "no"), ("I refuse to fight", "fight", "no"),
    ("should I run?", "run", "ask"), ("can I surrender?", "surrender", "ask"),
    ("If he attacks again I will yield", "yield", "ask"), ("I would flee if I could", "flee", "ask"),
    ("maybe I should attack", "attack", "ask"), ("I cannot repay you", "repay", "no"),
    ("I may repay you", "repay", "ask"), ("she'll repay you", "repay", "no"), ("he will repay you", "repay", "no"),
    ("she promised to repay you", "repay", "no"), ("The beggar said 'I'll repay you'", "repay", "no"),
    ("he says I will repay you", "repay", "no"), ("yeah right, I give you my word", "give", "ask"),
    ("yeah, sure, I'll repay you", "repay", "ask"), ("I'll repay you, shall I?", "repay", "ask"),
    ("Maybe I'm scared, maybe not", "scared", "ask"), ("Yeah, I'm ecstatic, sure", "ecstatic", "ask"),
    ("Oh, I'm so heartbroken, obviously", "heartbroken", "ask"), ("That was scary, but it's over", "scary", "no"),
    ("I was a soldier — scratch that, a cook.", "soldier", "no"),
    ("I woke in a cave. Or maybe a cellar? Anyway: a cellar.", "woke", "no"),
    ("I woke in a cave. Or maybe a cellar? Anyway: a cellar.", "cave", "no"),
    ("If only I had been a doctor.", "doctor", "ask"),
    ("If a tram had killed me I would be a ghost. It did not; I woke on the road.", "ghost", "ask"),
    ("If a tram had killed me I would be a ghost. It did not; I woke on the road.", "woke", "no"),
    ("Okay, innkeeper, where do I find the herb?", "herb", "ask"),
    ("Sure, why do you need a herb, innkeeper?", "herb", "ask"),
    ("Okay innkeeper, I'll think about the herb", "herb", "ask"),
    ("Yes, I'll fetch the herb, innkeeper... in your dreams.", "fetch", "ask"),
    ("I cast firebolt at the wall to intimidate the innkeeper", "intimidate", "no"),
    ("I cast firebolt at the wall to intimidate the innkeeper", "cast", "act"),
    ("I give up a coin", "give", "act"), ("I give up", "give", "act"), ("I stop and think", "think", "act"),
    ("I fight back tears", "fight", "act"), ("I strike a pose", "strike", "act"),
    ("I fight back tears", "tears", "ask"), ("I strike a pose", "pose", "ask"),      # only the main verb can act
    ("I run my hand through my hair", "run", "act"),
    # commitments that must stay act
    ("I yield", "yield", "act"), ("I'll repay you", "repay", "act"), ("I will pay you back when I can", "pay", "act"),
    ("I attack the innkeeper", "attack", "act"), ("I'm going to run", "run", "act"),
    ("Let me pay 3 copper", "pay", "act"), ("I'd like to buy bread", "buy", "act"), ("I want to rest", "rest", "act"),
    ("Yes, I'll fetch the herb", "fetch", "act"), ("I punch him and run", "punch", "act"),
    ("I punch him and run", "run", "act"),
    # scope termination and coordination
    ("I won't fight but I run", "run", "act"), ("I won't fight but I run", "fight", "no"),
    ("I do not surrender, I attack", "attack", "act"), ("I do not surrender, I attack", "surrender", "no"),
    ("I don't run and hide", "hide", "no"), ("I will not run or hide", "hide", "no"),
    ("I fight instead of running", "running", "no"), ("I stop attacking", "attack", "no"),
    ("I won't refuse to fight", "fight", "ask"), ("I don't not attack", "attack", "ask"),
    ("I can't help but attack", "attack", "ask"), ("No, I yield", "yield", "ask"),
    ("I attack. Never mind.", "attack", "no"), ("Never mind. I attack.", "attack", "act"),
    ("I think I will run", "run", "ask"), ("I'm thinking about attacking", "attacking", "ask"),
    ("She said “I yield”", "yield", "no"), ("I yield ”", "yield", "act"),
    ("The rumour that I will run is false", "run", "no"),
]


@pytest.mark.parametrize("line,word,expect", CHALLENGERS)
def test_challenger_line(line, word, expect):
    assert V(line, word) == expect, A.read(line)


def test_unsure_asks():
    """When the reader cannot tell, it never guesses toward act (mutant: unsure -> act)."""
    for line, word in [("I don't not attack", "attack"), ("I can't not run", "run"), ("I won't refuse to fight", "fight"),
                       ('I say "I yield', "yield"), ("I never refuse to yield", "yield"),
                       ("I wouldn't not hit him", "hit")]:
        r = A.read(line)
        assert r.unsure, line
        assert V(line, word) == "ask", (line, r)


def test_unbalanced_quote_is_unsure():
    r = A.read('I yield "and then')
    assert r.unsure
    assert V('I yield "and then', "yield") == "ask"


def test_scope_termination():
    """Negation stops at a termination word (mutant: termination removed)."""
    for t, w, exp in [("I won't fight but I run", "run", "act"), ("I do not hesitate however I attack", "attack", "act"),
                      ("I can't pay although I'll try", "try", "act"), ("I never hide yet I rest", "rest", "act"),
                      ("I won't fight but I run", "fight", "no")]:
        assert V(t, w) == exp, t


def test_cannot_normalised():
    assert [w for w, _, _ in A.read("I cannot repay you").clauses[0]._w] == ["i", "can", "not", "repay", "you"]
    assert V("I cannot repay you", "repay") == "no"
    assert V("I can't pay", "pay") == "no"
    assert V("I cant pay", "pay") == "no"


def test_question_mark_alone_asks():
    for t, w in [("I yield?", "yield"), ("I'll repay you?", "repay"), ("I attack the guard?", "attack"),
                 ("I will pay 3 copper?", "pay")]:
        assert V(t, w) == "ask", t
    assert V("I attack the guard.", "attack") == "act"


def test_quotes_matter():
    assert V('"I yield"', "yield") == "no"
    assert V("“I attack the guard”", "attack") == "no"
    assert V("I yield", "yield") == "act"
    r = A.read('She said "I yield" and left')
    assert [c.quoted for c in r.clauses][:2] == [False, True]
    assert V("Don't touch the dogs' bowls, I attack", "attack") == "act"      # an apostrophe is not a quote
    assert V("I attack the innkeeper's guard", "attack") == "act"


def test_reported_speech_check():
    assert V("he says I will repay you", "repay") == "no"
    assert V("She told me to attack", "attack") == "no"
    assert V("I heard that I will yield", "yield") == "no"
    assert A.read("he says I will repay you").clauses[1].reported
    assert not A.read("I swear I will repay you").clauses[1].reported
    assert V("I swear I will repay you", "repay") == "act"


def test_retraction():
    assert V("I attack. Scratch that.", "attack") == "no"
    assert V("I attack - no wait, I yield", "attack") == "no"
    assert V("I attack - no wait, I yield", "yield") == "act"
    assert A.read("I attack. Never mind.").clauses[0].retracted


def test_purpose_clause_is_not_main():
    r = A.read("I cast firebolt at the wall to intimidate the innkeeper")
    assert [c.purpose for c in r.clauses] == [False, True]
    assert V("I cast firebolt at the wall to intimidate the innkeeper", "intimidate") == "no"
    assert V("I stay to attack the guard", "attack") == "no"
    assert not A.committed(r.clauses[1])
    assert A.committed(r.clauses[0])


def test_committed_contract():
    c = A.read("I yield").clauses[0]
    assert (c.subject, c.polarity, c.mood, c.tense) == ("pc", "affirmed", "statement", "present")
    assert A.committed(c)
    assert A.read("Attack the guard").clauses[0].mood == "command"
    assert A.read("I will yield").clauses[0].tense == "future"
    assert A.read("I yielded").clauses[0].tense == "past"
    assert A.read("You will yield").clauses[0].subject == "listener"
    assert A.read("Mara will yield").clauses[0].subject == "third"
    assert A.read("Should I run?").clauses[0].mood == "question"
    assert A.read("I won't yield").clauses[0].polarity == "negated"
    assert A.read("Maybe I yield").clauses[0].mood == "hedged"
    assert A.read("What if I yield").clauses[0].mood == "hypothetical"
    assert A.read("If only I could yield").clauses[0].mood == "wish"
    assert A.read("If he comes I yield").clauses[1].mood == "conditional"
    assert A.read("Yeah right, I yield").clauses[0].sarcasm_marked
    assert A.read("I yield").version == A.VERSION


def test_clause_spans_are_exact():
    text = "I punch him and run - no wait, I yield."
    r = A.read(text)
    for c in r.clauses:
        assert text[c.start:c.end] == c.text
    s, e = span(text, "run")
    assert A.clause_of(r, s, e).text.strip() == "and run -"
    assert A.clause_of(r, 0, 1).text.startswith("I punch")
    assert A.clause_of(A.read(""), 0, 0) is None
    assert A.verdict("", 0, 0) == "ask"


def test_verbs_and_phrasal_joining():
    assert A.read("I give up").clauses[0].verbs == ("give up",)
    assert A.read("I give up a coin").clauses[0].verbs == ("give",)
    assert A.read("I run away").clauses[0].verbs == ("run away",)
    assert A.read("I back down").clauses[0].verbs == ("back down",)
    assert A.read("I hand over the sword").clauses[0].verbs == ("hand over",)
    assert A.read("I pay him back").clauses[0].verbs == ("pay back",)
    assert A.read("I take on the guard").clauses[0].verbs == ("take on",)
    assert A.read("I punch him and run").clauses[1].verbs == ("run",)
    assert A.read("I stop and think").clauses[0].verbs[0] == "stop"
    assert A.read("I yielded").clauses[0].verbs == ("yield",)
    assert A.read("I went home").clauses[0].verbs[0] == "go"


def test_object_of_and_beneficiary():
    t = "I cast firebolt at the wall to intimidate the innkeeper"
    r = A.read(t)
    cast, purpose = r.clauses
    s, e = A.object_of(cast, "cast")
    assert t[s:e] == "the wall"
    s, e = A.direct_object_of(cast, "cast")
    assert t[s:e] == "firebolt"
    assert A.beneficiary_of(cast) is None                       # the innkeeper is in the purpose clause
    s, e = A.object_of(purpose, "intimidate")
    assert t[s:e] == "the innkeeper"
    c = A.read("I run my hand through my hair").clauses[0]
    s, e = A.object_of(c, "run")
    assert "I run my hand through my hair"[s:e] == "my hand"      # a flee matcher vetoes: an object, not a place
    for line in ["I run away", "I run north", "I run to the woods", "I run home"]:
        assert A.object_of(A.read(line).clauses[0], "run") is None, line
    c = A.read("I fight back tears").clauses[0]
    s, e = A.object_of(c, "fight")
    assert "I fight back tears"[s:e] == "tears"
    for line, who in [("I'll repay you", "you"), ("I give the beggar a coin", "the beggar"),
                      ("I give 3 copper to the innkeeper", "the innkeeper"), ("I pay Mara 3 copper", "Mara"),
                      ("I attack the innkeeper", "the innkeeper"), ("I pay him back", "him"),
                      ("I hand the guard a letter", "the guard")]:
        b = A.beneficiary_of(A.read(line).clauses[0])
        assert b is not None and line[b[0]:b[1]] == who, (line, b)
    assert A.beneficiary_of(A.read("I rest").clauses[0]) is None


@pytest.mark.parametrize("line,word,head", [
    ("I make a knife block", "knife", "block"), ("I make a knife block", "block", "block"),
    ("I do the dishes with magic fingers", "magic", "fingers"), ("I do the dishes with magic fingers", "fingers", "fingers"),
    ("I buy a bowl of fruit", "fruit", "bowl"), ("I buy a bowl of fruit", "bowl", "bowl"),
    ("I sharpen the nail file", "nail", "file"), ("I sharpen the nail file", "file", "file"),
    ("I grab the red door", "red", "door"), ("I make a fire ball", "fire", "ball"),
    ("I attack the guard slowly", "guard", "guard"), ("I eat a piece of cake", "cake", "piece"),
    ("I light the candle stick", "candle", "stick"), ("I hang the sword belt", "sword", "belt"),
    ("I kick the door frame", "kick", "kick"), ("I cut a cup of tea", "tea", "cup"),
])
def test_head_noun_compounds(line, word, head):
    s, e = span(line, word)
    hs, he = A.head_noun(line, s, e)
    assert line[hs:he] == head


def test_head_noun_without_phrase_returns_span():
    assert A.head_noun("", 0, 0) == (0, 0)
    assert A.head_noun("I yield", 2, 7) == (2, 7)


def test_amount_basics():
    a = A.amount("pay 3 copper")
    assert isinstance(a, A.Amount) and a.items[0].value == 3 and a.items[0].unit == "copper"
    assert A.amount("hello there") is None
    assert A.amount("I pay 1,000 gold").items[0].value == 1000
    assert A.amount("I pay 1.000 gold").items[0].value == 1000
    assert A.amount("pay 1,000,000 copper").items[0].value == 1000000
    assert A.amount("pay twenty-five gp").items[0].value == 25
    assert A.amount("pay twenty-five gp").items[0].unit == "gold"
    assert A.amount("pay one hundred and five copper").items[0].value == 105
    assert A.amount("pay two thousand three hundred forty-two gold").items[0].value == 2342
    assert A.amount("pay a hundred silver").items[0].value == 100
    assert A.amount("pay a dozen copper").items[0].value == 12
    assert A.amount("pay 3c").items[0].unit == "copper"
    assert A.amount("pay 4 sp").items[0].unit == "silver"
    assert A.amount("pay 5 g").items[0].unit == "gold"
    assert A.amount("pay 0 gold").items[0].zero
    assert A.amount("pay no gold").items[0].zero
    assert A.amount("pay -5 gold").items[0].negative
    assert A.amount("pay minus five gold").items[0].negative
    assert A.amount("pay a gold").items[0].symbol == "a"
    assert A.amount("pay a couple of silver").items[0].symbol == "couple"
    assert A.amount("pay half").items[0].symbol == "half"
    assert A.amount("give all my gold").items[0].symbol == "all"
    assert A.amount("pay everything").items[0].symbol == "everything"
    assert A.amount("give the rest").items[0].symbol == "rest"
    assert A.amount("I pay one of them") is None
    assert A.amount("no one pays") is None


@pytest.mark.parametrize("line", ["pay 2.5 gold", "pay 1,5 gold", "pay 1.50 silver", "pay 0.5 copper", "pay 1.2345 gold",
                                  "pay 12,34 gold", "pay a few coins", "pay some gold", "pay several silver",
                                  "pay ten thousand gold", "pay a quarter gold", "pay 3 and 2.5 gold"])
def test_amount_unreadable(line):
    r = A.amount(line)
    assert isinstance(r, A.Unreadable) and r.reason, (line, r)
    assert line[r.start:r.end] == r.text


def test_amount_multiple_reported_separately():
    """Several amounts are never summed (mutant: amount sums multiple numbers)."""
    t = "I pay three silver and two copper"
    a = A.amount(t)
    assert a.multiple and len(a.items) == 2
    assert [(i.value, i.unit) for i in a.items] == [(3, "silver"), (2, "copper")]
    assert [t[i.start:i.end] for i in a.items] == ["three silver", "two copper"]
    a = A.amount("pay 3c and 4s and 5g")
    assert [(i.value, i.unit) for i in a.items] == [(3, "copper"), (4, "silver"), (5, "gold")]
    a = A.amount("pay 5 and 7 copper")
    assert len(a.items) == 2 and a.items[0].unit is None


def test_head_noun_is_rightmost():
    """Mutant: head_noun returns the first noun."""
    t = "I make a knife block"
    s, e = span(t, "knife")
    hs, he = A.head_noun(t, s, e)
    assert t[hs:he] == "block"


# ---------------------------------------------------------------- a second, independently written corpus
# (written after the templates above, from natural player phrasings; a tuple is a set of acceptable verdicts)
FRESH = [
    ('I would not surrender', 'surrender', 'no'),
    ('I never give up', 'give', 'no'),
    ('No way am I surrendering', 'surrender', 'no'),
    ('I have never run from a fight', 'run', 'no'),
    ("I'm not about to yield", 'yield', 'no'),
    ("I don't intend to run", 'run', 'no'),
    ("I'd never attack him", 'attack', 'no'),
    ("I won't be running", 'running', 'no'),
    ("I haven't paid", 'paid', 'no'),
    ("I didn't run", 'run', 'no'),
    ('Nothing will make me run', 'run', 'no'),
    ("Not a chance, I'm staying", 'staying', 'ask'),
    ('I rarely attack', 'attack', 'no'),
    ('I am not afraid, I attack', 'attack', 'act'),
    ('Without hesitating, I attack', 'attack', 'act'),
    ('I attack without hesitation', 'attack', 'act'),
    ('I yield without attacking', 'attacking', 'no'),
    ('I yield without attacking', 'yield', 'act'),
    ('I attack with no weapon', 'attack', 'act'),
    ('I might be tempted to attack', 'attack', 'ask'),
    ("I'm tempted to attack", 'attack', 'ask'),
    ('I wonder if I should attack', 'attack', 'ask'),
    ("I'm considering attacking", 'attacking', 'ask'),
    ("Let's see if I can attack him", 'attack', 'ask'),
    ('I try not to attack', 'attack', 'no'),
    ("I'll attack, probably", 'attack', 'ask'),
    ('I would like to attack', 'attack', 'act'),
    ("I'll attack him if I have to", 'attack', 'ask'),
    ("Were I to attack, he'd flee", 'attack', ('no', 'ask')),
    ('Assuming he attacks, I yield', 'yield', 'ask'),
    ('Say I attack him, what happens?', 'attack', 'ask'),
    ("Let's pretend I attack", 'attack', 'ask'),
    ('What happens if I attack?', 'attack', 'ask'),
    ('Do I attack him?', 'attack', 'ask'),
    ('How much do I owe you?', 'owe', 'ask'),
    ('Why not attack him?', 'attack', 'ask'),
    ('Wait, should I attack?', 'attack', 'ask'),
    ('He yells at me: "Pay up!"', 'pay', 'no'),
    ("According to him, I'll pay", 'pay', 'no'),
    ("I'm told I owe him", 'owe', 'no'),
    ('Apparently I owe you', 'owe', 'ask'),
    ('One must pay', 'pay', 'no'),
    ('We attack', 'attack', 'act'),
    ('Mara and I attack the guard', 'attack', 'act'),
    ('I attack — wait, no, I yield.', 'attack', 'no'),
    ('I attack — wait, no, I yield.', 'yield', 'act'),
    ('Actually, never mind.', 'never', 'ask'),
    ('No no no, I yield', 'yield', 'act'),
    ('I used to be a soldier', 'be', 'no'),
    ("I've already paid", 'paid', 'no'),
    ('I do attack him', 'attack', 'act'),
    ('I have to attack', 'attack', 'act'),
    ('I go there to buy bread', 'buy', 'no'),
    ("Let's attack", 'attack', 'act'),
    ('Fine, I yield', 'yield', 'act'),
    ('OK I yield', 'yield', 'act'),
    ('Alright, alright, I surrender', 'surrender', 'act'),
    ('Take my money', 'take', 'act'),
    ('I give up!', 'give', 'act'),
    ('If I yield, will you spare me?', 'yield', 'ask'),
    ('Spare me and I will repay you', 'repay', 'act'),
    ('I attack. I yield.', 'yield', 'act'),
    ('I attack the guard. He will run.', 'run', 'no'),
    ("I'll do it", 'do', 'act'),
    ('I attack the innkeeper with my sword', 'attack', 'act'),
    ('I quickly yield', 'yield', 'act'),
    ("Please don't hurt me", 'hurt', 'no'),
    ('Never attack the guard', 'attack', 'no'),
    ('I do not hesitate; I attack', 'attack', 'act'),
    ('yield', 'yield', 'act'),
    ('Yield!', 'yield', 'act'),
    ('I yield?', 'yield', 'ask'),
    ('Attack the guard, and then run', 'run', 'act'),
    ('I attack the guard and the innkeeper', 'attack', 'act'),
    ('I take the sword and shield', 'take', 'act'),
    ('I buy bread and ale', 'buy', 'act'),
    ('I rest and then I eat', 'eat', 'act'),
    ("I can't decide whether to attack", 'attack', 'ask'),
    ("I guess I'm just not a fighter", 'fighter', 'ask'),
    ("I don't think I'll run", 'run', 'no'),
    ("I don't think so", 'think', 'no'),
    ('I do not know', 'know', 'no'),
    ("I'm sorry, I yield", 'yield', 'act'),
    ('Sorry, I mean I yield', 'yield', 'act'),
    ('My character attacks the guard', 'attacks', 'no'),
    ('The beggar yields', 'yields', 'no'),
    ('Yes', 'yes', 'ask'),
    ("I'm going to say 'I yield'", 'yield', 'no'),
    ('He said, "Run!"', 'Run', 'no'),
    ('I scream "Run!"', 'Run', 'no'),
    ("It's over, I yield", 'yield', 'act'),
    ("That's it, I surrender", 'surrender', 'act'),
    ('I say we attack', 'attack', 'act'),
    ("I'd say we attack", 'attack', ('no', 'ask')),
    ('I propose we attack', 'attack', 'ask'),
    ('I suggest you run', 'run', ('no', 'ask')),
    ('I tell him to run', 'run', 'no'),
    ('I order the guards to attack', 'attack', 'no'),
    ('I ask the guard to yield', 'yield', 'no'),
    ('I beg you, spare me', 'spare', 'act'),
    ("I won't attack him unless he attacks me", 'attack', ('no', 'ask')),
    ('Only if he attacks first do I fight', 'fight', 'ask'),
    ("I'll fight him if and only if he draws", 'fight', 'ask'),
    ('No one will make me yield', 'yield', 'no'),
    ('Never will I yield', 'yield', 'no'),
    ('Not once did I run', 'run', 'no'),
    ('Neither yield nor run', 'yield', 'no'),
    ('Yield? Never.', 'Yield', 'ask'),
    ('I yield never', 'yield', 'no'),
    ("I ain't running", 'running', 'no'),
    ("I ain't gonna surrender", 'surrender', 'no'),
    ('Nope, not attacking', 'attacking', ('no', 'ask')),
    ("I'll not yield", 'yield', 'no'),
    ("I'm never going to repay you", 'repay', 'no'),
    ("There's no way I'm running", 'running', 'no'),
    ('Under no circumstances will I yield', 'yield', 'no'),
    ('I would rather die than yield', 'yield', 'ask'),
    ('I do not and will not surrender', 'surrender', 'no'),
    ('I cannot and will not flee', 'flee', 'no'),
    ('I can not flee', 'flee', 'no'),
    ("I can't just run", 'run', 'no'),
    ('I will never, ever give up', 'give', 'no'),
    ("I'm not running away", 'running', 'no'),
    ("I'm not exactly attacking", 'attacking', 'no'),
    ("Don't run", 'run', 'no'),
    ('Do not yield', 'yield', 'no'),
    ('Never run', 'run', 'no'),
    ('Stop running', 'running', 'no'),
    ('I stop fighting', 'fighting', 'no'),
    ('I quit running', 'running', 'no'),
    ('I give up on running', 'running', 'no'),
    ('I could potentially attack', 'attack', 'ask'),
    ('I may well attack', 'attack', 'ask'),
    ('I might possibly flee', 'flee', 'ask'),
    ('Maybe I run', 'run', 'ask'),
    ('Maybe not, I attack', 'attack', 'ask'),
    ('I probably should yield', 'yield', 'ask'),
    ('Perhaps I should repay you', 'repay', 'ask'),
    ('I think I might attack', 'attack', 'ask'),
    ('Possibly attack', 'attack', 'ask'),
    ('I suppose I could repay you', 'repay', 'ask'),
    ('I sort of want to attack', 'attack', 'ask'),
    ('I kind of attack him', 'attack', 'ask'),
    ('I guess I attack', 'attack', 'ask'),
    ("I figure I'll run", 'run', 'ask'),
    ("I reckon I'll yield", 'yield', 'ask'),
    ("I imagine I'd run", 'run', 'ask'),
    ('If he comes, I run', 'run', 'ask'),
    ('When he comes I run', 'run', 'ask'),
    ('I run if he comes', 'run', 'ask'),
    ('I run when he comes', 'run', 'ask'),
    ('Once he is here I attack', 'attack', 'ask'),
    ("I attack him once he's here", 'attack', ('ask',)),
    ('Unless you pay, I attack', 'attack', 'ask'),
    ('I will repay you when I have the coin', 'repay', 'act'),
    ('Should i run', 'run', 'ask'),
    ('shall we attack', 'attack', 'ask'),
    ('Can we flee', 'flee', 'ask'),
    ('Do I have to run', 'run', 'ask'),
    ('Is it okay if I attack', 'attack', 'ask'),
    ('Would it be wise to flee?', 'flee', ('no', 'ask')),
    ('Am I supposed to yield?', 'yield', 'ask'),
    ('Do you think I should run?', 'run', 'ask'),
    ('Do you want me to attack?', 'attack', 'ask'),
    ('Mara tells me I should flee', 'flee', 'no'),
    ('A voice whispers: run!', 'run', 'no'),
    ('He asks me to attack', 'attack', 'no'),
    ('The captain orders me to attack', 'attack', 'no'),
    ('She says I must yield', 'yield', 'no'),
    ('My friend says to run', 'run', 'no'),
    ('Mara says run', 'run', 'no'),
    ('They shouted "surrender!"', 'surrender', 'no'),
    ('The note says: attack at dawn', 'attack', 'no'),
    ('The knight yields to the king', 'yields', 'no'),
    ('She flees', 'flees', 'no'),
    ('Bandits attack the caravan', 'attack', 'no'),
    ('Mara repays you', 'repays', 'no'),
    ('The innkeeper will repay you', 'repay', 'no'),
    ('You will repay me', 'repay', 'no'),
    ('You owe me', 'owe', 'no'),
    ("They're running", 'running', 'no'),
    ('It attacks', 'attacks', 'no'),
    ("He's attacking me", 'attacking', 'no'),
    ('I fled', 'fled', 'no'),
    ('I ran away', 'ran', 'no'),
    ('I paid him', 'paid', 'no'),
    ('I have repaid you', 'repaid', 'no'),
    ('I attacked the guard', 'attacked', 'no'),
    ('We attacked', 'attacked', 'no'),
    ('I was attacked', 'attacked', 'no'),
    ('I had yielded', 'yielded', 'no'),
    ('I flee', 'flee', 'act'),
    ('I run away', 'run', 'act'),
    ('I retreat', 'retreat', 'act'),
    ('I fall back', 'fall', 'act'),
    ('I back down', 'back', 'act'),
    ('I attack', 'attack', 'act'),
    ('I attack him', 'attack', 'act'),
    ('I strike the guard', 'strike', 'act'),
    ('I punch the innkeeper', 'punch', 'act'),
    ('I guard the door', 'guard', 'act'),
    ('I protect Mara', 'protect', 'act'),
    ('I repay you', 'repay', 'act'),
    ("I'll pay you back", 'pay', 'act'),
    ('I pay you back', 'pay', 'act'),
    ('I pay 3 copper', 'pay', 'act'),
    ('I fetch the herb', 'fetch', 'act'),
    ("I'll bring the herb", 'bring', 'act'),
    ('I accept', 'accept', 'act'),
    ('I accept the quest', 'accept', 'act'),
    ('I forge a sword', 'forge', 'act'),
    ('I craft a dagger', 'craft', 'act'),
    ('I give him my word', 'give', 'act'),
    ('I give you my word', 'give', 'act'),
    ('I cast firebolt', 'cast', 'act'),
    ('I buy bread', 'buy', 'act'),
    ('I sell the sword', 'sell', 'act'),
    ('I am scared', 'scared', 'act'),
    ('I feel afraid', 'afraid', 'act'),
    ("I'm terrified", 'terrified', 'act'),
]

PLAIN_ACTS = [
    'I walk to the market',
    'I open the door',
    'I look around the room',
    'I examine the chest',
    'I talk to the innkeeper',
    'I ask the innkeeper about the herb',
    'I buy two loaves of bread',
    'I sell my sword for 20 silver',
    'I give the beggar 3 copper',
    'I take the lantern',
    'I put the sword on the table',
    'I climb the tree',
    'I draw my sword',
    'I sheathe my sword',
    'I search the body',
    'I rest until morning',
    'I sleep',
    'I eat the bread',
    'I drink the ale',
    'I pray at the shrine',
    'I follow the stranger',
    'I sneak past the guard',
    'I pick the lock',
    'I cast firebolt at the wall',
    'I heal myself',
    'I bow to the king',
    'I greet the traveller',
    'I say hello to Mara',
    'I tell the innkeeper my name',
    'I introduce myself',
    'I offer him a drink',
    'I accept the quest',
    'I decline the offer politely',
    'Go north',
    'Open the door',
    'Take the key',
    'Talk to the innkeeper',
    'Ask about the herb',
    'Buy bread',
    'Look',
    'Attack the goblin with my sword',
    'Use the potion on Mara',
    'Pay the innkeeper 5 copper',
    'I will pay the innkeeper 5 copper',
    "I'd like a room for the night",
    'I want to buy a sword',
    'I carefully climb down',
    'I slowly open the chest',
    'I silently follow him',
    'Let me look at the map',
    'Let me take the key',
    "Let's go to the tavern",
    'I stay here',
    'First I check the door, then I open it',
    'I check the door and open it',
    'I pick up the coin and put it in my pocket',
    'I knock on the door three times',
    'I shout for help',
    'I run to the tavern',
    'I run as fast as I can',
    'I turn and run',
    'I back away slowly',
    'I fall back to the wall',
    'I hold my ground',
    'I raise my shield',
    'I dodge left',
    'I parry his blow',
]


@pytest.mark.parametrize("line,word,expect", FRESH)
def test_fresh_corpus(line, word, expect):
    got = V(line, word)
    assert got in (expect if isinstance(expect, tuple) else (expect,)), (got, A.read(line))


@pytest.mark.parametrize("line", PLAIN_ACTS)
def test_plain_commands_stay_act(line):
    """Ordinary game commands must not be vetoed: every clause of each line is an act."""
    r = A.read(line)
    assert [A.verdict(line, c.start, c.end) for c in r.clauses] == ["act"] * len(r.clauses), r


# ---------------------------------------------------------------- the documented decision table

COMMIT_FORMS = ["I want to X", "I wanna X", "I'd like to X", "I would like to X", "I'd love to X", "Let me X", "Let's X",
                "I'm going to X", "I'm gonna X", "I will X", "I'll X", "I shall X", "I must X", "I need to X",
                "I have to X", "I try to X", "I'll try to X", "I'm trying to X", "I decide to X", "I choose to X",
                "I promise to X", "I swear I will X", "I plan to X", "I intend to X", "I wish to X", "I do X",
                "X", "Please X", "Do X", "I am about to X", "I'll just X", "I'll go and X", "I'm ready to X"]
ASK_FORMS = ["I hope to X", "I would X", "I'd X", "I could X", "I can X", "I might X", "I may X", "I should X",
             "I ought to X", "I think I'll X", "I guess I'll X", "I suppose I'll X", "Maybe I X", "I probably X",
             "I'm thinking about Xing", "I consider Xing", "I'd rather X", "I wish I could X", "I always X",
             "I X or I stay", "I X, I guess", "I X, I think", "I might as well X", "I'd better X", "I tend to X",
             "I'm tempted to X", "I'm not sure I should X"]
NO_FORMS = ["I was going to X", "I used to X", "I refuse to X", "I'm afraid to X", "I'm too tired to X",
            "I'm not going to X", "I won't X", "I never X", "He will X", "She'll X", "I Xed"]


@pytest.mark.parametrize("verb", ["attack", "yield", "repay", "flee", "fetch", "guard"])
def test_decision_table(verb):
    """Commitment forms stay act, hedge and modal forms ask, refusals and non-pc readings are no."""
    past = {"attack": "attacked", "yield": "yielded", "repay": "repaid", "flee": "fled", "fetch": "fetched",
            "guard": "guarded"}[verb]
    bad = []
    for forms, want in ((COMMIT_FORMS, "act"), (ASK_FORMS, "ask"), (NO_FORMS, "no")):
        for f in forms:
            t = f.replace("Xing", verb + "ing").replace("Xed", past).replace("X", verb if not f == "X" else verb.capitalize())
            if f == "I Xed":
                t = f"I {past}"
            word = past if f == "I Xed" else verb
            got = V(t, word)
            if got != want:
                bad.append(f"{t!r}: got {got}, expected {want}")
    assert not bad, "; ".join(bad)


# ---------------------------------------------------------------- determinism and speed


def _random_strings(n, seed):
    rnd = random.Random(seed)
    words = ["I", "will", "not", "yield", "maybe", "if", "he", "said", "\"", "'", "?", ".", ",", "-", "—", "and",
             "but", "to", "run", "away", "3", "1,000", "copper", "“", "”", "never", "mind", "scratch", "that",
             "you", "she's", "won't", "can't", "cannot", "the", "innkeeper", "...", ";", ":", "/s", "no", "wait"]
    alphabet = string.printable + "éü中文\U0001F600\U0001F680́​‮"
    out = []
    for i in range(n):
        k = rnd.random()
        if k < 0.35:
            out.append("".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 40))))
        elif k < 0.9:
            out.append(" ".join(rnd.choice(words) for _ in range(rnd.randint(0, 25))))
        elif k < 0.93:
            out.append(" ".join(rnd.choice(words) for _ in range(rnd.randint(300, 600))))
        else:
            out.append("".join(rnd.choice(alphabet) for _ in range(rnd.randint(1000, 6000))))
    return out


def test_determinism_and_bounds_on_random_strings():
    strings = _random_strings(10000, "assertion-det")
    for s in strings:
        pass
        r1 = A.read(s)
        r2 = A._read(s)
        assert r1.error == "", (s[:80], r1.error)
        assert r1 == r2
        prev_end = -1
        for c in r1.clauses:
            assert 0 <= c.start <= c.end <= len(s), (s[:80], c)
            assert s[c.start:c.end] == c.text
            assert c.start >= prev_end
            prev_end = c.end
            for _, a, b in c._w:
                assert 0 <= a <= b <= len(s)
        verdict = A.verdict(s, 0, min(len(s), 3))
        assert verdict in ("act", "ask", "no")
        if len(s) % 4 == 0:
            A.head_noun(s, 0, min(len(s), 3))
            am = A.amount(s)
            assert am is None or isinstance(am, (A.Amount, A.Unreadable))
    # the same text gives the same reading across calls and across a cache clear
    A._read_cached.cache_clear()
    sample = strings[:300]
    first = [A._read(s) for s in sample]
    A._read_cached.cache_clear()
    assert first == [A._read(s) for s in sample]


def test_non_string_input_does_not_raise():
    assert A.read(None).text == "None"
    assert A.read(["a", "b"]).error == ""
    assert A.verdict("   ", 0, 1) == "ask"
    long_line = "I yield " * 200
    assert A.read(long_line).unsure and A.verdict(long_line, 0, 1) == "ask"      # too long to segment: ask


def test_speed_under_load():
    rnd = random.Random("speed")
    lines = []
    for _, _, text, _, _, _ in rnd.sample(CASES, 1000):
        lines.append(text)
    lines += [f"{t} {i}" for i, t in enumerate(lines)]       # distinct strings: bypass the read cache
    A._read_cached.cache_clear()
    t0 = time.perf_counter()
    for t in lines:
        A.read(t)
    per = (time.perf_counter() - t0) / len(lines) * 1000
    assert len(lines) == 2000
    assert per < 5.0, f"{per:.2f} ms/line"


def test_rules_are_not_a_replay_rules_file():
    from pathlib import Path
    here = Path(A.__file__).parent
    assert (here / "assertion_rules.json").exists()
    assert not (here.parent / "rules" / "assertion.json").exists()


def test_intent_lexicon_unchanged_by_the_module():
    """intent.lexicon() reads every rules/*.json as English: the cue lists stay beside the module instead."""
    from pathlib import Path
    root = Path(A.__file__).parent.parent / "rules"
    assert not any("assertion" in f.name for f in root.glob("*.json"))
