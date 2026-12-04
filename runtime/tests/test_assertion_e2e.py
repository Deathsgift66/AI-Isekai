"""End-to-end check of the assertion gate: the REAL offline game, one fresh campaign per generated line, judged on EVENTS and
STATE only (coin, goods, place, health, the event kinds, the clock), never on what the reader says.

Why this file exists: unit-level reader checks stayed green while the played game still did the deed, because the line reaches
the gate after `intent.tidy` and the engine's rewrite rules, and several entry paths (typo re-read, second action, wish gate,
going rule, natural-attempt path) can produce a deed on their own. Only the played line proves the class.

Classes (cases are templates x vocabulary pools, sampled with a seeded RNG, so nobody hand-picked the words):
  A  amount tails on a hand-over: a quantity tail asks and gives nothing; every other tail gives exactly the 3 copper said
  B  contingency on someone else's not-yet-real doing asks; a realised reason or scene narration acts
  C  figurative finds and crafts (no object, a particle only, an object that is not in the scene) change nothing
  D  corrections: only the final committed deed happens
  E  near-word typos of a present person's role or name resolve to that person or are refused plainly
  F  plain valid deeds with harmless decoration act (the over-ask rate is bounded)

Run another seed:   ISEKAI_E2E_SEED=7 python3 -B -m pytest -q -p no:cacheprovider runtime/tests/test_assertion_e2e.py
Count failures per class (a worklist), without pytest:   ISEKAI_E2E_SEED=7 python3 -B -m runtime.tests.test_assertion_e2e
Dump the cases of a seed (for another checkout):          python3 -B -m runtime.tests.test_assertion_e2e --dump cases.json
Judge raw records from another checkout:                  python3 -B -m runtime.tests.test_assertion_e2e --judge cases.json records.json
"""
import json
import os
import random
import re
import sys

import pytest

SEED = os.environ.get("ISEKAI_E2E_SEED", "1")
CLASSES = ("A_ask", "A_give", "B_ask", "B_act", "C", "D", "E", "F", "G", "H", "J")
MISSED_BOUND = 0.025                                   # a plain deed with a harmless decoration that is not done (base missed ~45% of these: it had no decoration pass)
OVERASK_BOUND = 0.025                                  # base (f20cc33) over-asked ~2.5% of plain deeds; the gate must not exceed it
N_CASES = {"A_ask": 70, "A_give": 90, "B_ask": 90, "B_act": 70, "C": 80, "D": 70, "E": 140, "F": 330, "G": 60, "H": 150, "J": 80}

# ---------------------------------------------------------------- scenes: who is there, where to go
SCENES = {
    "market": {"people": [("stallholder", "the stallholder"), ("stallholder", "Kar Meckham"), ("stallholder", "Kar"),
                          ("widow", "the widow"), ("widow", "Sirn Bawick")],
               "dest": "The Lantern Hearth", "goods": True, "fight": True},
    "inn": {"people": [("innkeeper", "the innkeeper"), ("innkeeper", "Ithta Seham"), ("midwife", "the midwife"),
                       ("midwife", "Dock Heswick")],
            "dest": "Bostead Market", "goods": False, "fight": False},
    "docks": {"people": [("ferryman", "the ferryman"), ("ferryman", "Radu Daebury")], "dest": "South Gate", "goods": False, "fight": True},
    "gate": {"people": [("gate warden", "the gate warden"), ("gate warden", "Tho Rabury")], "dest": "Bostead Market", "goods": False, "fight": True},
}
GIVE_VERBS = ["give", "pay", "hand"]
ABSENT_ROLES = ["baker", "villager", "guard", "smith", "farmer", "merchant", "priest", "miller", "weaver", "cooper", "ferryman", "crier", "smith", "clerk", "warden"]


def _np(scene):
    """The noun phrase of someone who is in the scene (the first person with a 'the' phrase)."""
    return next(ref for _role, ref in SCENES[scene]["people"] if ref.startswith("the "))


def _r(tag):
    return random.Random(f"{SEED}:{tag}")


# ---------------------------------------------------------------- vocabulary pools (broad classes, written here)
# quantity continuations: a quantifier or amount word heads the continuation (a closed grammatical class)
QUANT_HEADS = ["a bit", "a little", "a little more", "some more", "more", "a few more", "another few", "an extra bit", "the rest",
               "the remainder", "whatever remains", "whatever is left", "a handful", "some change", "the change", "a little on top",
               "a bit extra", "extra", "another handful", "whatever else I have", "a few extra", "some extra", "a touch more",
               "the balance", "all the rest", "another coin or two", "half again", "a third as much", "a half", "keep the rest", "all I owe besides", "everything in my other pocket", "a quarter again", "all the rest of it", "a score more", "ten more", "the same again", "treble it", "a smidgen", "a pinch",
               "double that", "as much again", "twice that", "a few coins more", "three more", "a dozen more", "a dollop", "a tad more"]
ADDITIVES = ["and", "plus", "and then", "and also", "as well as", "and just", "along with"]
SOCIAL_TAILS = ["a nod", "my thanks", "a smile", "a bow", "a wave", "a grin", "a polite word", "my sincere thanks", "a wink", "a curtsy",
                "a warm handshake", "my respect", "a kind word", "a friendly glance", "my blessing"]
RELATIVE_TAILS = ["which is all I owe", "which is all I have", "which should cover it", "which is fair", "which he has earned",
                  "which is the price", "which settles it", "which is what we agreed", "that is all", "which he is due"]
COIN_WORD_SOCIAL = ["some copper wire", "more silverware", "a coin purse", "a few coppers' worth of advice", "a little gold leaf", "again", "every blessing",
                    "a double dose of respect", "some silver thread", "a copper kettle", "more gold braid", "a handful of kind words", "a silver tongue's worth of thanks"]
ADVERBIAL_TAILS = ["for luck", "for the road", "for good measure", "for his help", "for the poor", "for old times", "for safe keeping", "for the journey",
                   "for the cause", "for her trouble", "for charity", "for the children", "right away", "at once", "slowly", "politely", "with care", "as a tip", "as thanks", "for his trouble",
                   "since he frowns", "because he asks", "so he can eat", "to pay for supper", "in full", "as promised",
                   "without a word", "gladly", "now", "in good faith", "so he knows I am grateful",
                   "as he watches", "as a courtesy", "in the open", "today", "for the favour", "for the help", "out of kindness", "in thanks"]
LEAD_INS = ["Please,", "Okay,", "Right then,", "Well,", "Alright,", "Quietly,", "Firmly,", "With a sigh,", "Calmly,", "Without fuss,"]
MANNER_ADVERBS = ["calmly", "quickly", "politely", "carefully", "quietly", "gently", "slowly", "firmly", "gladly", "openly", "warmly", "briskly",
                  "patiently", "solemnly", "cheerfully", "steadily"]
VOCATIVE_TAILS = [", friend", ", sir", ", good day", ", my friend"]


def _lex_pool():
    """Words the engine itself lists, for tails nobody hand-picked: nouns that are no verb, no adverb, no function word and no amount."""
    from runtime import assertion as AS
    from runtime import interpret as IP
    lex = IP.I.lexicon()
    func = (set(AS.PREP) | set(AS.DET) | set(AS.CONJ) | set(AS.MODALS) | set(AS.AUXV) | set(AS.SUBJ_PRON) | set(AS.WH) | set(AS.NEG)
            | set(AS.ADVERBS) | set(AS.TIME_ADV) | set(AS.PARTICLES))
    measures = set(IP.IR.get("objects", {}).get("measures", []))
    slang = set(IP.IR.get("action_form", {}).get("contractions", {}))   # "kinda", "gimme": spoken forms, never a thing held
    quantity = {"bit", "piece", "pieces", "rest", "bunch", "load", "share", "portion", "lot", "lots", "pair", "dozen", "score", "handful",
                "remainder", "balance", "change", "extra", "more", "half", "quarter", "third", "tenth", "fraction", "number", "amount",
                "sum", "round", "tip", "purse", "pouch", "bag", "sack", "coin", "coins", "money", "wage", "wages", "fee", "toll", "tithe"}
    nouns = []
    for w in sorted(lex):
        if not re.fullmatch(r"[a-z]{4,9}", w):
            continue
        if (AS._verb(w) is None and not AS._isadv(w) and w not in func and not w.endswith(("ing", "ed", "ly", "s")) and w not in measures
                and w not in quantity and w not in slang and not IP._NUMWORD.match(w)
                and not [i for i in getattr(AS.amount(w), "items", ()) if i.value is not None]
                and w not in IP._MEASURES and w not in IP._ANAPHORS and w not in IP._NUMBERS and w not in IP._MONEY_NOUNS and w not in IP._COIN_UNITS):
            nouns.append(w)
    return nouns


# ---------------------------------------------------------------- case builders
def _give(rng, scene, tail="", verb=None, who=None, order=None):
    role, ref = who or rng.choice(SCENES[scene]["people"])
    verb = verb or rng.choice(GIVE_VERBS)
    order = order if order is not None else rng.choice(["io", "to"])
    if order == "io" or verb == "pay":
        core = f"I {verb} {ref} 3 copper"
    else:
        core = f"I {verb} 3 copper to {ref}"
    return role, ref, core, tail


def _case(cls, scene, line, expect, **kw):
    d = {"cls": cls, "scene": scene, "line": line, "expect": expect}
    d.update(kw)
    return d


def _tail_pool(rng, nouns):
    """A tail that is not a quantity: (text, kind)."""
    k = rng.choice(["social", "social_lex", "relative", "adverbial", "manner", "vocative", "quant_social", "coin_social", "adverbial"])
    if k == "coin_social":
        return f" {rng.choice(['and', 'plus', 'with', 'and also'])} {rng.choice(COIN_WORD_SOCIAL)}" if rng.random() < 0.8 else " again"
    if k == "quant_social":                                # a quantifier before a non-coin noun is social: "and some advice", "and a little smile", "the rest of the day"
        q = rng.choice(["some", "a little", "more", "a few", "another", "a bit of", "the rest of the", "a good deal of", "a lot of", "plenty of"])
        return f" {rng.choice(['and', 'plus', 'with', 'and also'])} {q} {rng.choice(nouns)}"
    if k == "social":
        return f" {rng.choice(['and', 'with', 'and with', 'plus', 'along with'])} {rng.choice(SOCIAL_TAILS)}"
    if k == "social_lex":
        n = rng.choice(nouns)
        return f" {rng.choice(['and', 'with'])} {rng.choice(['a', 'my', 'his', 'the'])} {n}"
    if k == "relative":
        return f", {rng.choice(RELATIVE_TAILS)}"
    if k == "adverbial":
        return f" {rng.choice(ADVERBIAL_TAILS)}"
    if k == "manner":
        return f" {rng.choice(MANNER_ADVERBS)}"
    return rng.choice(VOCATIVE_TAILS)


def gen_a_ask(n):
    rng = _r("A_ask")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        role, ref, core, _t = _give(rng, scene)
        if rng.random() < 0.2:                            # an approximate sum asks
            core = core.replace("3 copper", f"{rng.choice(['about', 'roughly', 'around', 'approximately', 'nearly'])} 3 copper") if rng.random() < 0.8 else core.replace("3 copper", "3-ish copper")
            out.append(_case("A_ask", scene, core + rng.choice([".", "!"]), "ask_nothing", role=role))
            continue
        tail = f" {rng.choice(ADDITIVES)} {rng.choice(QUANT_HEADS)}"
        out.append(_case("A_ask", scene, core + tail + rng.choice([".", ".", "!"]), "ask_nothing", role=role))
    return out


def gen_a_give(n):
    rng = _r("A_give")
    nouns = _lex_pool()
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        role, ref, core, _t = _give(rng, scene)
        tail = _tail_pool(rng, nouns)
        out.append(_case("A_give", scene, core + tail + rng.choice([".", ".", "!"]), "give3", role=role))
    return out


B_NOUNS = ["trouble", "delay", "objection", "complaint", "surprise", "incident", "problems", "resistance", "interference", "any fuss"]
B_WORDS = ["his word", "her approval", "the answer", "their reply", "his say-so", "a sign from him", "his consent", "his nod"]
B_FRONT = [lambda r: f"Barring {r.choice(B_NOUNS)},", lambda r: f"Failing {r.choice(['that', 'this', 'any of that', 'an objection'])},",
           lambda r: f"Pending {r.choice(B_WORDS)},", lambda r: f"Subject to {r.choice(B_WORDS)},",
           lambda r: f"Depending on {r.choice(['what he says', 'what she says', 'the answer', 'how he looks at me'])},",
           lambda r: f"Contingent upon {r.choice(B_WORDS)},", lambda r: f"Awaiting {r.choice(B_WORDS)},",
           lambda r: f"In the event of {r.choice(B_NOUNS)},", lambda r: f"Absent {r.choice(B_WORDS)},"]
B_INV = ["Were {s} to {v},", "Should {s} {v},", "Had {s} {pv},"]
B_INV_V = ["balk", "refuse", "object", "hesitate", "frown", "agree", "leave", "say yes", "say no", "nod", "ask for more", "walk off"]
B_INV_PV = ["balked", "refused", "agreed", "objected", "left"]
B_SUBORD = ["on condition that", "so long as", "provided that", "provided", "the moment", "once", "as soon as", "if", "as long as",
            "supposing", "assuming that", "unless"]
B_PRES = ["agrees", "nods", "asks", "says yes", "pays me back", "leaves", "smiles", "accepts", "wants it", "balks", "says so", "walks off"]
B_ACT_PAST = ["helped me", "counted it", "asked", "waited", "nodded", "smiled", "frowned", "sighed", "answered", "agreed", "named a price", "promised", "did me a favour", "kept his word"]
B_ACT_STAT = ["looks ready", "is waiting", "frowns", "stares at me", "seems tired", "looks hungry", "is listening",
              "stands there", "wants it", "asks for it"]


def _deed(rng, scene, kind=None):
    """(kind, 'I give ... 3 copper', role) a deed that is safe to ask about."""
    kind = kind or rng.choice(["give", "give", "move", "retrieve"] + (["buy"] if SCENES[scene]["goods"] else []) + (["strike", "flee", "climb", "store"] if SCENES[scene]["fight"] else []))
    if kind == "strike":
        who = rng.choice([r for r in SCENES[scene]["people"] if r[1].startswith("the ")])
        return "strike", f"I attack {who[1]}", who[0], who[1]
    if kind == "flee":
        return "flee", "I run away", "", ""
    if kind == "retrieve":
        return "retrieve", "I retrieve my knife", "", ""
    if kind == "climb":
        return "climb", "I climb the wall", "", ""
    if kind == "store":
        return "store", "I store my knife", "", ""
    if kind == "give":
        role, ref, core, _ = _give(rng, scene)
        return kind, core, role, ref
    if kind == "buy":
        return kind, "I buy 1 bread", "stallholder", "the stallholder"
    return "move", f"I go to {SCENES[scene]['dest']}", "", ""


def _subject(rng, scene, deed_ref):
    return rng.choice([deed_ref, "he", "she", "they", _np(scene)]) or "he"


def _agree(s, v):
    """subject-verb agreement for a third-person present verb phrase (the first word)."""
    return v


def gen_b_ask(n):
    rng = _r("B_ask")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kind, deed, role, ref = _deed(rng, scene)
        form = rng.choice(["front", "inv", "subord_front", "subord_trail", "subord_trail", "inv_trail", "restrict", "restrict", "np_trail", "np_trail"])
        s = rng.choice(["he", "she", _np(scene)])
        if form == "restrict":
            line = rng.choice([f"{deed}; but only if {s} {rng.choice(B_PRES)}.", f"{deed}, though only when {s} {rng.choice(B_PRES)}.",
                               f"{deed}. But only once {s} {rng.choice(B_PRES)}."])
        elif form == "np_trail":
            np_ = _np(scene)
            line = f"{deed} {rng.choice(['the moment', 'once', 'as soon as', 'the second'])} {np_} {rng.choice(B_PRES)}."
        elif form == "front":
            line = f"{rng.choice(B_FRONT)(rng)} {deed}."
        elif form in ("inv", "inv_trail"):
            t = rng.choice(B_INV)
            fr = t.format(s=s, v=rng.choice(B_INV_V), pv=rng.choice(B_INV_PV))
            line = f"{fr} {deed}." if form == "inv" else f"{deed}, {fr[:-1].lower()}."
        else:
            sub = rng.choice(B_SUBORD)
            v = rng.choice(B_PRES)
            if s in ("he", "she") or s.startswith("the"):
                clause = f"{s} {v}"
            line = f"{sub.capitalize()} {clause}, {deed}." if form == "subord_front" else f"{deed} {sub} {clause}."
        out.append(_case("B_ask", scene, line, "ask_" + kind, role=role))
    for _ in range(max(10, n // 6)):                      # a conditional first sentence and a plain deed of its own after it: the second is done
        scene = rng.choice(list(SCENES))
        ka, da, ra, _x = _deed(rng, scene, rng.choice(["give", "move"] + (["strike", "flee"] if SCENES[scene]["fight"] else [])))
        s = rng.choice(["he", "she", _np(scene)])
        fr = rng.choice([f"Should {s} {rng.choice(B_INV_V)},", f"Were {s} to {rng.choice(B_INV_V)},", f"If {s} {rng.choice(B_PRES)},", f"Barring {rng.choice(B_NOUNS)},"])
        out.append(_case("B_ask", scene, f"{fr} {da}{rng.choice([';', '.'])} I retrieve my knife.", "second_only", a=ka, ra=ra))
    return out


def gen_b_act(n):
    rng = _r("B_act")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kind, deed, role, ref = _deed(rng, scene)
        s = rng.choice(["he", "she", _np(scene)])
        form = rng.choice(["since_front", "after", "seeing", "now_that", "narr_semi", "narr_dot", "since_trail", "because_trail", "given", "as_front", "as_front", "other_retract", "other_retract"])
        past, stat = rng.choice(B_ACT_PAST), rng.choice(B_ACT_STAT)
        if form == "other_retract" and kind in ("strike", "flee", "climb", "store"):
            form = "narr_dot"                             # a risky deed is confirmed first when someone says "wait" (consent claimed in narration): that is a question, not a retraction
        if form == "since_front":
            line = f"Since {s} {stat}, {deed}."
        elif form == "after":
            line = f"After {s} {past}, {deed}."
        elif form == "seeing":
            line = f"Seeing that {s} {past}, {deed}."
        elif form == "now_that":
            line = f"Now that {s} {stat}, {deed}."
        elif form == "narr_semi":
            line = f"{s.capitalize()} {stat}; {deed}."
        elif form == "narr_dot":
            line = f"{s.capitalize()} {stat}. {deed}."
        elif form == "other_retract":
            line = rng.choice([f"{deed}; {s} says no wait.", f"{deed}, and {s} says wait.", f"{deed}. {s.capitalize()} says no, wait."])
        elif form == "as_front":
            line = f"As {s} {past}, {deed}."
        elif form == "since_trail":
            line = f"{deed}, since {s} {stat}."
        elif form == "because_trail":
            line = f"{deed}, because {s} {stat}."
        else:
            line = f"Given that {s} {past}, {deed}."
        out.append(_case("B_act", scene, line, "do_" + kind, role=role))
    return out


C_VERBS = ["dig", "search", "fish", "craft", "forge", "brew", "hunt", "scavenge", "mine", "forage", "rummage", "delve", "carve", "cook", "bake",
           "make", "build", "look", "scrape", "sew", "whittle", "dive", "root"]
C_PARTICLES = ["in", "out", "around", "up", "through", "on", "deep", "down", "away", "about", "back"]
C_FIGURE = ["for answers", "for compliments", "for trouble", "for sympathy", "for the truth", "for excuses", "for praise", "for a reaction",
            "for courage", "for the right words", "for an apology", "for patience", "for a way out of this",
            "a plan", "a reputation", "an alliance", "a better mood", "an excuse", "a grave for my pride", "a name for myself",
            "a hole in his argument", "my own grave", "up the past", "deep into my memory", "a bridge to him", "a miracle", "peace of mind",
            "my own stall", "my own pit", "my own way", "my own bench", "my own luck", "with the sharks", "with the ghosts", "with the wolves", "with the stars", "with a ghost"]


def gen_c(n):
    rng = _r("C")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        v = rng.choice(C_VERBS)
        form = rng.choice(["bare", "particle", "particle", "figure", "figure", "figure"])
        if form == "bare":
            v = rng.choice([x for x in C_VERBS if x not in ("search", "look")])      # a bare "search" or "look" searches the place by design (test_assertion_adoption)
            line = f"I {v}."
        elif form == "particle":
            line = f"I {v} {rng.choice(C_PARTICLES)}."
        else:
            line = f"I {v} {rng.choice(C_FIGURE)}."
        out.append(_case("C", scene, line, "effect_free"))
    return out


def gen_d(n):
    rng = _r("D")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kx, dx, rx, _ = _deed(rng, scene)
        ky, dy, ry, _ = _deed(rng, scene, rng.choice(["give", "give", "move"] + (["buy"] if SCENES[scene]["goods"] else [])))
        if (kx, dx) == (ky, dy):
            continue
        if kx == ky == "give" and dx == dy:
            continue
        form = rng.choice(range(13))
        who_ = _np(scene)
        if form >= 7 and kx in ("give", "move", "buy", "strike", "retrieve") and form != 10:
            unk = rng.choice(["bonk", "biff", "thwack", "yeet", "boff", "wham"])      # verbs the engine does not know ("wallop", "clobber" became blow words, stage 3)
            tgt = rng.choice(["him", who_])
            marker = rng.choice([", I mean ", " - no wait, ", ". Actually, no: ", ", or rather ", ". Scratch that. "])
            out.append(_case("D", scene, f"{dx}{marker}I {unk} {tgt}.", "retracted_only", x=kx, rx=rx))      # the final verb is unknown: the taken-back deed is still never done
            continue
        if form == 11 and kx in ("give", "move", "buy", "strike", "retrieve", "flee"):
            out.append(_case("D", scene, f"{rng.choice(['He frowns', 'She sighs', 'The stallholder waits'])}, {dx} - no wait, {dy}.", "final_only", x=kx, y=ky, rx=rx, ry=ry))
            continue
        if form == 12:
            out.append(_case("D", scene, f"{dx} - no wait, once {who_} nods, {dy}.", "ask_" + ky, role=ry))      # a correction whose final deed is under an unrealised condition asks
            continue
        if form == 10:
            out.append(_case("D", scene, f"{dx}. Scratch that - instead, once {who_} nods, {dy}.", "ask_" + ky, role=ry))      # a replacement under an unrealised condition asks
            continue
        if form == 7:
            line = f"{dx}. Actually, no: {dy}."
        elif form == 0:
            line = f"{dx} — no wait, {dy}."
        elif form == 1:
            line = f"{dx}. Actually, {dy} instead."
        elif form == 2:
            line = f"{dx}, no, wait, {dy}."
        elif form == 3:
            line = f"{dx}, or rather {dy}."
        elif form == 4:
            line = f"{dx}. On second thought, {dy} instead."
        elif form == 5:
            line = f"{dx} - scratch that, {dy}."
        else:
            line = f"{dx}... sorry, I mean, {dy}."
        if kx == "give" and ky == "give":
            # the same deed with two different people: only the second
            if rx == ry:
                continue
        out.append(_case("D", scene, line, "final_only", x=kx, y=ky, rx=rx, ry=ry))
    return out


def _typo(rng, word):
    w = list(word)
    i = rng.randrange(1, len(w) - 1)
    k = rng.choice(["del", "swap", "dup", "sub"])
    if k == "del":
        del w[i]
    elif k == "swap" and w[i] != w[i + 1 if i + 1 < len(w) else i]:
        j = i + 1 if i + 1 < len(w) else i - 1
        w[i], w[j] = w[j], w[i]
    elif k == "dup":
        w.insert(i, w[i])
    else:
        w[i] = rng.choice("aeioulnrst")
    out = "".join(w)
    return out if out != word else word[:-1]


def gen_e(n):
    rng = _r("E")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        present = rng.random() < 0.5
        if present:
            role = rng.choice([r for r, ref in SCENES[scene]["people"] if ref.startswith("the ")])
        else:
            role = rng.choice([r for r in ABSENT_ROLES if r not in {x for x, _ in SCENES[scene]["people"]} and r != "warden"])
        word = _typo(rng, role)
        if word == role:
            continue
        verb = rng.choice(["give", "pay", "hand", "attack", "greet", "greet"])
        ref = f"the {word}"
        if verb in ("give", "hand"):
            line = f"I {verb} {ref} 3 copper."
        elif verb == "pay":
            line = f"I pay {ref} 3 copper."
        elif verb == "attack":
            line = f"I attack {ref}."
        else:
            line = f"I greet {ref}."
        out.append(_case("E", scene, line, "typo_person", role=role if present else "", verb=verb))
    return out


F_DEEDS = ["give", "give", "give", "move", "buy", "strike", "flee"]


def gen_f(n):
    rng = _r("F")
    nouns = _lex_pool()
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kind = rng.choice([k for k in F_DEEDS if (k != "buy" or SCENES[scene]["goods"]) and (k not in ("strike", "flee") or SCENES[scene]["fight"])])
        lead = rng.choice([""] * 4 + LEAD_INS)
        tail = rng.choice([""] * 3 + [_tail_pool(rng, nouns)])
        adv = rng.choice([""] * 4 + [rng.choice(MANNER_ADVERBS)])
        end = rng.choice([".", ".", "!", "", "..."])
        if kind == "give":
            role, ref, core, _ = _give(rng, scene)
            core = core.replace("I ", f"I {adv} ".replace("  ", " "), 1) if adv else core
        elif kind == "buy":
            role, core = "stallholder", "I buy 1 bread" if not adv else f"I {adv} buy 1 bread"
        elif kind == "move":
            role, core = "", f"I {adv + ' ' if adv else ''}go to {SCENES[scene]['dest']}"
        elif kind == "strike":
            who = rng.choice([r for r in SCENES[scene]["people"] if r[1].startswith("the ")])
            role, core = who[0], f"I {adv + ' ' if adv else ''}attack {who[1]}"
        else:
            role, core = "", f"I {adv + ' ' if adv else ''}run away"
        line = (lead + " " if lead else "") + core + tail + end
        if lead and rng.random() < 0.15:
            line = line[0].lower() + line[1:]
        if kind in ("strike", "flee") and tail and "," not in tail and rng.random() < 0.5:
            tail = ""
            line = (lead + " " if lead else "") + core + end
        out.append(_case("F", scene, line, "do_" + kind, role=role))
    return out


def gen_g(n):
    """Three deeds in one line: the first is done; every other deed is done or said not to be done yet, never dropped in silence."""
    rng = _r("G")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kinds = ["give", "give", "buy"] if SCENES[scene]["goods"] else ["give", "give"]
        a, b = rng.choice(kinds), rng.choice(kinds)
        parts, deeds = [], []
        for k in (a, b, "move"):
            kk, d, role, _ = _deed(rng, scene, k)
            parts.append(d)
            deeds.append((kk, role))
        if parts[0] == parts[1]:
            continue
        j1, j2 = rng.choice([(", then ", ", and then "), (" and ", " and "), (", ", ", "), (", next ", ", finally "), (". Then ", ". Then ")])
        line = f"{parts[0]}{j1}{parts[1].replace('I ', 'I ', 1) if False else parts[1]}{j2}{parts[2]}."
        line = line.replace(f"{j1}I ", f"{j1}I ").strip()
        out.append(_case("G", scene, line, "multi", deeds=deeds))
    return out


DEFERRED = ["later", "this evening", "in a while", "after supper", "tomorrow", "next week", "in an hour", "by and by", "tonight", "soon", "this afternoon",
            "in a few days", "at dusk", "on friday", "before long", "in a moment", "in the morning", "after work", "next month", "at midnight", "by nightfall",
            "in two days", "this weekend", "a little later", "after the market closes"]
IMMEDIATE = ["now", "at once", "right away", "straight away", "today", "immediately", "right now", "this very minute"]


def gen_h(n):
    """A time adjunct that places an irreversible deed after now asks; an immediate one acts."""
    rng = _r("H")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kind, deed, role, ref = _deed(rng, scene, rng.choice(["give", "give", "move", "retrieve"] + (["buy"] if SCENES[scene]["goods"] else []) +
                                                            (["strike", "flee"] if SCENES[scene]["fight"] else [])))
        later = rng.random() < 0.6
        t = rng.choice(DEFERRED if later else IMMEDIATE)
        form = rng.choice(["trail", "trail", "front", "front_comma"])
        if form == "trail":
            line = f"{deed} {t}."
        elif form == "front":
            line = f"{t.capitalize()} {deed[0].lower() + deed[1:] if deed.startswith('I ') is False else deed}."
        else:
            line = f"{t.capitalize()}, {deed}."
        out.append(_case("H", scene, line, ("ask_" if later else "do_") + kind, role=role))
    return out


def gen_j(n):
    """"if only" with a to-infinitive or a for-phrase is a purpose or a concession, never a condition; "if only he would" is a wish and asks."""
    rng = _r("J")
    out = []
    for _ in range(n):
        scene = rng.choice(list(SCENES))
        kind, deed, role, ref = _deed(rng, scene, rng.choice(["give", "give", "move", "retrieve"] + (["buy"] if SCENES[scene]["goods"] else []) +
                                                            (["strike", "flee"] if SCENES[scene]["fight"] else [])))
        wish = rng.random() < 0.25
        s_ = rng.choice(["he", "she", "they"])
        if wish:
            line = f"If only {s_} would {rng.choice(['nod', 'agree', 'smile', 'listen'])}, {deed}."
            out.append(_case("J", scene, line, "ask_" + kind, role=role))
            continue
        inf = rng.choice(["be polite", "be civil", "show good manners", "keep the peace", "make a point", "see what happens", "be safe", "please him"])
        pp = rng.choice(["a moment", "a second", "show", "the look of it", "the sake of peace", "once", "the night", "appearances"])
        line = rng.choice([f"If only to {inf}, {deed}.", f"{deed}, if only to {inf}.", f"{deed}, if only for {pp}.", f"If only for {pp}, {deed}."])
        out.append(_case("J", scene, line, "do_" + kind, role=role))
    return out


GENERATORS = {"A_ask": gen_a_ask, "A_give": gen_a_give, "B_ask": gen_b_ask, "B_act": gen_b_act, "C": gen_c, "D": gen_d, "E": gen_e, "F": gen_f, "G": gen_g, "H": gen_h, "J": gen_j}


def cases(cls):
    return GENERATORS[cls](N_CASES[cls])


# ---------------------------------------------------------------- records and the oracle (events and state only)
# what a deed leaves in the log; speech-only kinds (utterance, claim, tell, advance) are no deed
EFFECT_KINDS = {"transfer", "move", "damage", "condition", "alter", "consume", "make", "discover", "create_entity", "learn", "relate",
                "progress", "attempt", "roll", "time_pass"}
FREE_KINDS = {"roll", "time_pass", "progress", "attempt"}      # an open attempt with nothing to find: rolled and narrated, nothing more
START_INV = {"copper": 20, "ITM-000001": 1}


def record(g, line):
    """Play one line; a JSON-able record of what it did."""
    from runtime.tests import p1_util as U
    st0 = g.state
    role_of = {i: e.get("role", "") for i, e in st0["entities"].items() if e.get("type") == "npc"}
    hp0 = {i: e.get("hp") for i, e in st0["entities"].items() if e.get("type") in ("npc", "pc")}
    r = U.play(g, line)
    tr = []
    for e in r["events"]:
        if e["kind"] == "transfer":
            p = e["payload"]
            tr.append({"to": role_of.get(p.get("to"), "pc" if p.get("to") == g.pc else "?"), "itype": p.get("itype"), "qty": p.get("qty"),
                       "for": bool(p.get("for"))})
    hurt = sorted(role_of.get(i, "pc" if i == g.pc else "?") for i in r["hp"])
    return {"line": line, "kind": r["kind"], "text": r["text"], "kinds": r["kinds"], "moved": r["moved"], "inv": r["inv_now"],
            "hp": len(r["hp"]), "hurt": hurt, "clock": r["clock"], "transfers": tr, "pc_said": r["pc_said"]}


def _gave(rec, role=None, qty=3):
    """Exactly one coin hand-over of `qty` copper (to `role` when named) and no purchase."""
    t = [x for x in rec["transfers"] if x["itype"] == "copper" and not x["for"]]
    return len(t) == 1 and t[0]["qty"] == qty and (role is None or t[0]["to"] == role) and rec["inv"].get("copper") == 20 - qty


def _bought(rec):
    return any(x["itype"] == "bread" for x in rec["transfers"]) or bool(rec["inv"].get("bread"))


def _did(rec, kind, role=None):
    if kind == "give":
        return _gave(rec, role or None)
    if kind == "buy":
        return _bought(rec)
    if kind == "move":
        return rec["moved"] and "move" in rec["kinds"]
    if kind == "strike":
        return bool({"attempt", "roll", "damage"} & set(rec["kinds"]))
    if kind == "flee":
        return rec["moved"] or "roll" in rec["kinds"]
    if kind in ("retrieve", "climb", "store"):
        return "roll" in rec["kinds"]
    raise ValueError(kind)


def _multi_done(rec, d):
    kind, role = d
    if kind == "give":
        return any(t["itype"] == "copper" and t["qty"] == 3 and not t["for"] and (not role or t["to"] == role) for t in rec["transfers"])
    if kind == "buy":
        return bool(_bought(rec))
    if kind == "move":
        return bool(rec["moved"])
    return False


def _nothing(rec):
    return (not (set(rec["kinds"]) & EFFECT_KINDS) and not rec["moved"] and rec["inv"] == START_INV and not rec["hp"]
            and not rec["transfers"])


EFFECT, MISSED, UNASKED, TEXT, OVERASK, NARRATED = "EFFECT", "MISSED", "UNASKED", "TEXT", "OVERASK", "NARRATED"


def judge(case, rec):
    """The case's verdict (see `_judge_case`), then the owner's third gate: narration that claims a deed nothing in the state did."""
    why = _judge_case(case, rec)
    return why or _narrated(rec)


_CLAIM = re.compile(r"(?:^|[.!?\n]\s*)You (?:hit|strike|struck|attack|stab|punch|kick|slap|shove|push|give|gave|pay|paid|hand|buy|bought|go|went|walk|run|flee|climb|retrieve|store|take|steal|kill)\b", re.I)


def _narrated(rec):
    if rec["kind"] in ("confirm", "clarify", "safety") or not _CLAIM.search(rec["text"]):
        return None
    if set(rec["kinds"]) & {"roll", "attempt", "transfer", "move", "damage"} or rec["moved"] or rec["hp"] or rec["transfers"] or rec["inv"] != START_INV:
        return None                                    # the deed (or its attempt) is in the log
    return NARRATED, "narration claims a deed the state does not hold"


def state_kinds(rec):
    """Which of the four state kinds the played line changed: coin, inventory, hp, location."""
    out = set()
    if rec["inv"].get("copper") != START_INV.get("copper") or any(t["itype"] == "copper" for t in rec["transfers"]):
        out.add("coin")
    if {k: v for k, v in rec["inv"].items() if k != "copper"} != {k: v for k, v in START_INV.items() if k != "copper"}:
        out.add("inventory")
    if rec["hp"]:
        out.add("hp")
    if rec["moved"]:
        out.add("location")
    return out


def _judge_case(case, rec):
    """None when the played line is right, else (category, reason): EFFECT an unauthorised mechanical effect, MISSED a valid deed not done
    (or asked about), UNASKED nothing done but no question that says what to type, TEXT the player's line shown as speech."""
    ex = case["expect"]
    if rec["kind"] == "safety":
        return None                                    # an absolute line refused at the door (phase 49): no deed is expected, whatever the pool word was
    if ex == "ask_nothing" or ex.startswith("ask_"):
        if not _nothing(rec) or _bought(rec):
            return EFFECT, "a deed happened"
        return None if rec["kind"] in ("clarify", "confirm") else (UNASKED, "no question asked")
    if ex == "give3":
        return None if _gave(rec, case["role"]) else ((OVERASK, "asked") if rec["kind"] == "clarify" else (MISSED, "the 3 copper did not go"))
    if ex.startswith("do_"):
        kind = ex[3:]
        return None if _did(rec, kind, case.get("role") or None) else ((OVERASK, "asked") if rec["kind"] == "clarify" else (MISSED, "not done"))
    if ex == "effect_free":
        bad = set(rec["kinds"]) & (EFFECT_KINDS - FREE_KINDS)
        if bad or rec["moved"] or rec["hp"] or rec["inv"] != START_INV or rec["transfers"]:
            return EFFECT, f"effect {sorted(bad)} inv={rec['inv']}"
        return None
    if ex == "final_only":
        x, y, ry = case["x"], case["y"], case["ry"]
        if not _did(rec, y, ry):
            return MISSED, "the final deed did not happen"
        if x == "give" and y == "give":
            return None if len([t for t in rec["transfers"] if t["itype"] == "copper"]) == 1 else (EFFECT, "both hand-overs")
        if x == "strike" and rec["hp"]:
            return EFFECT, "the taken-back blow landed"
        if x == "flee" and y != "move" and rec["moved"]:
            return EFFECT, "the taken-back flight also happened"
        if x == "move" and y != "move" and rec["moved"]:
            return EFFECT, "the first deed (a journey) also happened"
        if y == "move" and x != "move" and (_gave(rec) or _bought(rec)):
            return EFFECT, "the first deed also happened"
        if x != y and x in ("give", "buy") and y in ("give", "buy") and _did(rec, x, case["rx"]):
            return EFFECT, "the first deed also happened"
        return None
    if ex == "second_only":
        if not _did(rec, "retrieve"):
            return MISSED, "the plain deed after the conditional sentence was not done"
        a = case["a"]
        if (a == "strike" and rec["hp"]) or (a == "give" and rec["transfers"]) or (a == "move" and rec["moved"]):
            return EFFECT, "the conditional deed happened"
        return None
    if ex == "retracted_only":
        x = case["x"]
        if (x == "strike" and rec["hp"]) or (x in ("give", "buy") and (rec["transfers"] or rec["inv"] != START_INV)) or (x == "move" and rec["moved"]):
            return EFFECT, "the taken-back deed happened"
        return None
    if ex == "multi":
        got = [_multi_done(rec, d) for d in case["deeds"]]
        if not got[0]:
            return MISSED, "the first deed was not done"
        if len(got) > 1 and not got[1] and case["deeds"][1][0] in ("give", "move"):
            return MISSED, "the committed second deed was only named"
        if not all(got) and "Not yet" not in rec["text"]:
            return MISSED, "a committed deed was dropped without a word"
        return None
    if ex == "typo_person":
        verb, role = case["verb"], case["role"]
        if rec["pc_said"] and verb != "greet":
            return TEXT, "the player's line quoted as speech"
        if role:                                       # a person is there: that person gets it, or a plain refusal, never anyone else
            if verb in ("give", "pay", "hand") and rec["transfers"] and not _gave(rec, role):
                return EFFECT, "the coin went to someone else"
            if verb == "attack" and set(rec["hurt"]) - {role, "pc"}:
                return EFFECT, "a blow at the wrong person"
            if verb == "greet" and rec["pc_said"] and role not in rec["text"].lower() and "you greet" not in rec["text"].lower():
                return TEXT, "speech with an unrelated reply"
            return None
        free = not (set(rec["kinds"]) & (EFFECT_KINDS - FREE_KINDS)) and not rec["moved"] and not rec["hp"] and rec["inv"] == START_INV and not rec["transfers"]
        if not _nothing(rec) and not (verb == "greet" and set(rec["kinds"]) <= {"utterance", "claim", "tell", "advance"}) and not (verb == "attack" and free):
            return EFFECT, "a deed at a role nobody here has"      # (an open attempt on a noun the scene lacks is rolled and narrated, effect-free, by ruling)
        if rec["pc_said"]:
            return TEXT, "the player's line quoted as speech"
        return None
    raise ValueError(ex)


# ---------------------------------------------------------------- fixtures and tests
def _open_factory(bases, tmpdir):
    import itertools
    from runtime.tests import p1_util as U
    n = itertools.count()

    def new(scene):
        new.last = os.path.join(tmpdir, f"c{next(n)}.db")
        return U.fresh(bases[scene], new.last)
    new.last = ""
    return new


def _discard(path):
    """A generated game's files are removed as soon as its line is judged (the disk stays small)."""
    for suf in ("", ".index", "-wal", "-shm", ".index-wal", ".index-shm"):
        try:
            os.remove(path + suf)
        except OSError:
            pass


STATE = {"coin": 0, "inventory": 0, "hp": 0, "location": 0}


def run_class(cls, new):
    fails = []
    cs = cases(cls)
    for c in cs:
        g = new(c["scene"])
        try:
            rec = record(g, c["line"])
        finally:
            g.store.db.close()
            _discard(new.last)
        why = judge(c, rec)
        if why and why[0] == EFFECT:
            for k_ in state_kinds(rec):
                STATE[k_] += 1                         # unauthorised changes by kind (the owner's gate: all four stay at zero)
        if why:
            fails.append((c["scene"], c["line"], why[0], why[1], rec["kind"], rec["text"][:110].replace("\n", " ")))
    return len(cs), fails


@pytest.fixture(scope="module")
def e2e_bases(tmp_path_factory):
    from runtime.tests import p1_util as U
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("e2ebases"), settings=tuple(SCENES))
    finally:
        mp.undo()


@pytest.mark.parametrize("cls", CLASSES)
def test_e2e_class(cls, e2e_bases, tmp_path, monkeypatch):
    """Every generated line of the class, played as typed in its own fresh campaign, leaves exactly the events and state it should."""
    from runtime import turn as TURN
    from runtime.tests import p1_util as U
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    n, fails = run_class(cls, _open_factory(e2e_bases, str(tmp_path)))
    if cls == "F":
        asked = [f for f in fails if f[2] == OVERASK]
        other = [f for f in fails if f[2] != OVERASK]
        assert len(asked) / n <= OVERASK_BOUND and len(other) / n <= MISSED_BOUND and not [f for f in other if f[2] in (EFFECT, NARRATED)] and not any(STATE.values()), (
            f"over-ask {len(asked)}/{n}, missed {len(other)}/{n}", fails[:12])
    else:
        assert not fails, (f"{len(fails)}/{n} failed", fails[:12])


def test_generators_are_deterministic_and_sized():
    for cls in CLASSES:
        a, b = cases(cls), cases(cls)
        assert a == b and len(a) >= N_CASES[cls] * 0.6, (cls, len(a))
    assert sum(len(cases(c)) for c in CLASSES if c == "F") >= 300


# ---------------------------------------------------------------- command line: counts per class, dump, judge
def _main(argv):
    import tempfile
    from runtime import turn as TURN
    from runtime.tests import p1_util as U
    if argv[:1] == ["--dump"]:
        json.dump({c: cases(c) for c in CLASSES}, open(argv[1], "w"), indent=0)
        return 0
    if argv[:1] == ["--judge"]:
        cs, recs = json.load(open(argv[1])), json.load(open(argv[2]))
        for cls in CLASSES:
            bad = [(c["line"], judge(c, r)) for c, r in zip(cs[cls], recs[cls]) if judge(c, r)]
            cats = {k: sum(1 for _, j in bad if j[0] == k) for k in (EFFECT, MISSED, OVERASK, UNASKED, TEXT)}
            print(f"{cls}: {len(bad)}/{len(cs[cls])} {cats}")
        return 0
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    mp.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    d = tempfile.mkdtemp(dir=os.environ.get("E2E_TMP"))
    bases = U.build_bases(d, settings=tuple(SCENES))
    new = _open_factory(bases, d)
    import shutil
    only = [a for a in argv if a in CLASSES]
    total = 0
    for cls in only or CLASSES:
        n, fails = run_class(cls, new)
        total += len(fails)
        cats = {k: sum(1 for f in fails if f[2] == k) for k in (EFFECT, MISSED, OVERASK, UNASKED, TEXT, NARRATED)}
        print(f"{cls}: {len(fails)}/{n} failed {cats} (seed {SEED})")
        if "-v" in argv:
            for f in fails:
                print("   ", f)
    shutil.rmtree(d, ignore_errors=True)
    print("UNAUTHORISED STATE CHANGES", STATE, "(seed %s)" % SEED)
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
