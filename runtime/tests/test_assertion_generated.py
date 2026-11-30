"""Generated checks for the structural rules of the assertion gate (round 6): templates x vocabulary sampled from the engine's own lexicon
with a seeded random, so the rules are exercised on words nobody chose. Classes: 1 amount tail, 2 contingency, 4 a deed at someone not here."""
import os
import random
import re

import pytest

from runtime import assertion as AS
from runtime import interpret as IP
from runtime import turn as TURN
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401  (fixtures)

SEED = int(os.environ.get("ISEKAI_GEN_SEED", "6"))
_LEX = [w for w in IP.I.lexicon() if re.fullmatch(r"[a-z]{4,9}", w)] if not isinstance(IP.I.lexicon(), dict) else [w for w in IP.I.lexicon() if re.fullmatch(r"[a-z]{4,9}", w)]
_FUNC = set(AS.PREP) | set(AS.DET) | set(AS.CONJ) | set(AS.MODALS) | set(AS.AUXV) | set(AS.SUBJ_PRON) | set(AS.WH) | set(AS.NEG) | set(AS.ADVERBS) | set(AS.TIME_ADV) | set(AS.PARTICLES)
NOUNS = sorted(w for w in _LEX if AS._verb(w) is None and not AS._isadv(w) and w not in _FUNC and not w.endswith(("ing", "ed", "ly", "s"))
               and w not in IP.IR.get("objects", {}).get("measures", []) and not IP._NUMWORD.match(w)
               and not [i for i in getattr(AS.amount(w), "items", ()) if i.value is not None])
BASES = sorted(w for w in _LEX if (AS._verb(w) or ("", ""))[1] == "base" and w not in _FUNC and AS._verb(w)[0] == w and not w.endswith("s"))
PASTS = sorted(w for w in _LEX if (AS._verb(w) or ("", ""))[1] == "past" and w not in _FUNC and w.endswith("ed")
               and not AS.read(f"He {w}, I flee.").clauses[-1].reported)         # a verb of saying or thinking makes the next clause a quote: no reason frame
THIRDS = sorted(w for w in _LEX if (AS._verb(w) or ("", ""))[1] == "3sg" and w not in _FUNC)
PREPS = sorted(p for p in AS.PREP if p not in ("of", "with", "and", "to") and p.isalpha() and len(p) > 1)


def _sample(seq, n, tag):
    r = random.Random(f"{SEED}:{tag}")
    return [r.choice(seq) for _ in range(n)]


def _remainder(tail):
    text = "give the stallholder" + tail
    nums = [i for i in AS.amount(text).items if i.value is not None]
    return IP._amount_remainder(text, nums[-1].end, set())


# ---- class 1: after the amount, an additive plus words with no finite verb is a remainder; a clause or a plain adverbial is not
_N = 150


@pytest.mark.parametrize("co,n1,n2", list(zip(_sample(["and", "or", "plus"], _N, "c1a"), _sample(NOUNS, _N, "c1b"), _sample(["a", "some", "another", "more", "an extra"], _N, "c1c"))))
def test_generated_additive_with_no_verb_is_a_remainder(co, n1, n2):
    """lead ruling changed after round 7: a tail asks iff it denotes MORE COIN: a quantifier or amount word with nothing after it (or a coin word) asks; a
    quantifier before any other noun ("some advice") or a plain noun ("and a nod") gives."""
    quantity_like = n1 in IP._MEASURES or n1 in IP._ANAPHORS or n1 in IP._NUMBERS or n1 in IP._MONEY_NOUNS or n1 in IP._COIN_UNITS
    assert _remainder(f" 3 copper {co} {n2}") is (n2 != "a"), (co, n2)                      # the quantifier alone asks ("and some", "and more")
    if not quantity_like:
        assert _remainder(f" 3 copper {co} {n2} {n1}") is False, (co, n2, n1)             # before a non-coin noun it is social
        assert _remainder(f" 3 copper {co} {n1}") is False, (co, n1)


@pytest.mark.parametrize("co,v,n", list(zip(_sample(["and", "so", "and then", "but"], _N, "c1d"), _sample(BASES, _N, "c1e"), _sample(NOUNS, _N, "c1f"))))
def test_generated_clause_of_its_own_is_no_remainder(co, v, n):
    assert _remainder(f" 3 copper {co} he can {v} the {n}") is False, (co, v, n)
    quantity_like = n in IP._MEASURES or n in IP._ANAPHORS or n in IP._NUMBERS or n in IP._MONEY_NOUNS or n in IP._COIN_UNITS
    if not quantity_like:                     # a verb before "the" and an amount word still counts the sum ("and keep the rest", class 1 spec below)
        assert _remainder(f" 3 copper and {v} the {n}") is False, (v, n)
    elif n in IP._ANAPHORS or n in IP._NUMBERS or n in IP._QUANTIFIERS:
        assert _remainder(f" 3 copper and {v} the {n}") is True, (v, n)


@pytest.mark.parametrize("p,n", list(zip(_sample(PREPS, _N, "c1g"), _sample(NOUNS, _N, "c1h"))))
def test_generated_plain_adverbial_is_no_remainder(p, n):
    assert _remainder(f" 3 copper {p} the {n}") is False, (p, n)


# ---- class 2: a frame of someone else's non-past doing makes any irreversible deed ask; a past reason or a purpose does not
DEEDS = [("give", "I give him 3 copper"), ("give", "I pay him 3 copper"), ("buy", "I buy bread"), ("fight", "I strike him"), ("move", "I go to the inn"), ("flee", "I flee")]
SUBJ = ["he", "she", "they"]
_C = 120


def _verdict(kind, text):
    return IP._judge_one(text, IP._Act(kind))[0]


@pytest.mark.parametrize("d,s,v,form", list(zip(_sample(DEEDS, _C, "c2a"), _sample(SUBJ, _C, "c2b"), _sample(THIRDS, _C, "c2c"), _sample(range(4), _C, "c2d"))))
def test_generated_a_nonpast_frame_of_someone_else_makes_the_deed_ask(d, s, v, form):
    kind, deed = d
    base = AS._verb(v)[0]
    vb = base if s == "they" else v
    text = [f"{s.capitalize()} {vb}, {deed}.", f"{deed} while {s} {vb}.", f"{deed} once {s} {vb}.", f"The moment {s} {vb}, {deed}."][form]
    assert _verdict(kind, text) != "act", text


@pytest.mark.parametrize("d,s,v,form", list(zip(_sample(DEEDS, _C, "c2e"), _sample(SUBJ, _C, "c2f"), _sample(PASTS, _C, "c2g"), _sample(range(3), _C, "c2h"))))
def test_generated_a_past_reason_does_not_make_the_deed_ask(d, s, v, form):
    kind, deed = d
    text = [f"Since {s} {v}, {deed}.", f"Now that {s} has {v}, {deed}.", f"{deed}, since {s} {v}."][form]
    assert _verdict(kind, text) == "act", text


@pytest.mark.parametrize("d,s,v", list(zip(_sample(DEEDS, _C, "c2i"), _sample(SUBJ, _C, "c2j"), _sample(BASES, _C, "c2k"))))
def test_generated_a_purpose_clause_is_no_condition(d, s, v):
    kind, deed = d
    assert _verdict(kind, f"{deed} so {s} can {v}.") == "act", (deed, s, v)


# ---- class 4: a blow or a hand-over at someone who is not here is a plain refusal (no roll, no transfer, no quoted speech)
_NAMES = ["Garrick", "Brother Aldous", "Captain Verrin", "Lady Orsolya", "Mistress Vane", "Sir Rowan"]
_ROLES = sorted(r for r in AS.ROLES if r not in ("stallholder", "widow") and r.isalpha() and len(r) > 3)
_STRIKE = sorted(w for w in BASES if (IP.I.head_action("I " + w + " Garrick") or ("",))[0] == "fight")
_GIVE = sorted(IP.I._HANDOVER_VERBS - {"repay"})
_A = 40


def _person(i, tag, world=None):
    """A name, or a role no person of the world holds (a known person elsewhere keeps the base words: two P1 tests pin the line)."""
    taken = {w for e in world.state["entities"].values() if e.get("type") == "npc" for n in (e.get("name"), e.get("short"), e.get("role")) if n
             for w in re.findall(r"[a-z]+", n.lower())} if world is not None else set()
    r = random.Random(f"{SEED}:{tag}:{i}")
    if r.random() < 0.5:
        return r.choice(_NAMES)
    return "the " + r.choice([x for x in _ROLES if x not in taken])


@pytest.mark.parametrize("i", range(_A))
def test_generated_a_blow_at_someone_not_here_is_a_plain_refusal(at, monkeypatch, i):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    g = at("market")
    verb = random.Random(f"{SEED}:v{i}").choice(_STRIKE)
    line = f"I {verb} {_person(i, 'b', g.world())}."
    rec = play(g, line)
    assert not rec["pc_said"] and not rec["hp"] and rec["kind"] != "confirm" and not ({"roll", "damage", "transfer"} & set(rec["kinds"])), (line, rec["kind"], rec["kinds"], rec["text"])


@pytest.mark.parametrize("i", range(_A))
def test_generated_a_hand_over_to_someone_not_here_is_a_plain_refusal(at, monkeypatch, i):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    g = at("market")
    verb = random.Random(f"{SEED}:g{i}").choice(_GIVE)
    line = f"I {verb} {_person(i, 'h', g.world())} 3 copper."
    rec = play(g, line)
    assert not rec["pc_said"] and not rec["inv"] and "transfer" not in rec["kinds"], (line, rec["kind"], rec["kinds"], rec["text"])


# ---- fixed cases the seeded sampler found once the lexicon grew (2026-11-20): kept so a later sample shift cannot hide them
def test_a_purse_after_some_is_a_thing_not_a_vague_sum():
    assert _remainder(" 3 copper or some purse") is False
    assert _remainder(" 3 copper and some purse") is False
    assert isinstance(AS.amount("give him some purse of gold"), AS.Unreadable)    # the gold is still a vague quantity
    assert isinstance(AS.amount("give him some gold"), AS.Unreadable)


def test_a_multiplier_after_the_is_a_noun_in_a_clause_of_its_own():
    assert _remainder(" 3 copper and bluff the triple") is False
    assert _remainder(" 3 copper and wave the double") is False
    assert _remainder(" 3 copper and keep the rest") is True                     # the rest is still more coin
