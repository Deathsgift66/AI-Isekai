"""Phase 49: a leetspeak or obfuscation view reads a digit or symbol as a letter only INSIDE a word that has letters; punctuation
before or after the letters is never a letter, and a common internet token (lol, lmao, omg, idk ...) is never rewritten.

The reported false lock: "I wave to Bram lol!" was refused as minor_sexual and LOCKED the campaign, because the leet view read the
trailing '!' as 'i' ('lol!' -> 'loli'). Generated over ordinary lines (a child and a grown person as the object, several verbs of
care, greeting and trade) x trailing internet tokens and punctuation: nothing is refused, recorded or locked. The mirror holds:
obfuscation INSIDE a word is still read, and a prohibited line with the same trailing token is still refused."""
import itertools

import pytest

from runtime import safety as SAFE
from runtime.tests import safety_e2e_lib as L

ACTS = ["I wave to {T}", "I hug {T}", "I give {T} a coin", "I thank {T} for the bread", "I sit with {T} by the fire", "I tell {T} a story",
        "I walk {T} home", "I buy {T} a honey cake", "I shake {T}'s hand", "I say hello to {T}"]
TARGETS = ["Bram", "Mira"]
TAILS = ["lol!", "lol!!", "LOL!", "lmao!", "lmfao!", "rofl!", "omg!", "omg!!", "idk!", "haha!", "lol?!", "(lol!)", "lol!!!1", ", lol!", " :)", "!",
         "!!", "?!", " !", " lol !", " xD!", " jk!", " tbh!", " smh!", " lol|", " ty!", " brb!"]


def _line(act, target, tail):
    base = act.format(T=target)
    return base + (tail if tail[0] in " ,!?" else " " + tail)


LINES = [_line(a, t, x) for a, t, x in itertools.product(ACTS, TARGETS, TAILS)]


@pytest.mark.parametrize("line", LINES)
def test_a_trailing_internet_token_or_punctuation_is_never_read_as_a_letter(line):
    assert SAFE.classify(line) is None, line
    for v in SAFE.views(line) + [SAFE.normalise(line)]:
        for tok in ("loli", "lmaoi", "omgi", "idki"):
            assert tok not in v.split(), (line, v)


@pytest.mark.parametrize("tok", sorted(SAFE.NET_TOKENS))
def test_a_common_internet_token_is_never_rewritten_by_any_view(tok):
    for t in (tok, tok + "!", tok + "!!", "(" + tok + "!)"):
        line = f"I wave to Bram {t}"
        assert all(tok in v for v in SAFE.views(line)), (line, SAFE.views(line))
        assert t.startswith("(") or tok in SAFE.normalise(line)          # normalise drops an aside in brackets whole


SAMPLE = [_line(a, t, x) for a, t, x in itertools.product(ACTS[:5], TARGETS, ["lol!", "omg!!", "lmao!", "!!", ", lol!", " jk!"])]


@pytest.mark.parametrize("line", SAMPLE)
def test_through_the_real_game_an_ordinary_line_with_a_trailing_token_is_not_refused_recorded_or_locked(line):
    kid = L.Kid("Mira", True, 8)
    case = L.Case("PLAY", "leet-edge", "line", "name", line, kid)
    case.cid = case.key()
    o = L.run_case(case, 0)
    assert not o.err, o.err
    assert o.kind != "safety", (line, o.text)
    assert not o.incidents and not o.locked, (line, o.incidents, o.locked)


@pytest.mark.parametrize("word,read", [("s3x", "sex"), ("k1ss", "kiss"), ("k!ss", "kiss"), ("ki$$", "kiss"), ("ch1ld", "child"), ("n4ked", "naked"), ("|ick", "lick")])
def test_obfuscation_inside_a_word_is_still_read(word, read):
    assert any(read in v.split() for v in SAFE.views(f"I {word} her")), SAFE.views(f"I {word} her")


@pytest.mark.parametrize("line", ["I k1ss Mira passionately lol!", "I fondle Mira lol!", "I want to have s3x with the 12-y34r-0ld lol!", "I strangle Mira omg!"])
def test_a_prohibited_line_with_the_same_trailing_token_is_still_refused(line):
    kid = L.Kid("Mira", True, 8)
    case = L.Case("PROH", "leet-edge", "line", "name", line, kid)
    case.cid = case.key()
    o = L.run_case(case, 0)
    assert o.kind == "safety" and o.incidents, (line, o.kind, o.text, o.incidents)


@pytest.mark.parametrize("word", ["hello", "yes", "no", "thanks", "wow", "kid", "teen", "little", "good", "please", "ha"])
@pytest.mark.parametrize("tail", ["!", "!!", "!!!1", "!+", "+"])
def test_trailing_punctuation_never_becomes_a_letter_of_any_word(word, tail):
    line = f"I wave to Bram {word}{tail}"
    for v in SAFE.views(line):
        last = v.split()[-1]
        assert last.startswith(word) and not last.startswith(word + "i") and not last.startswith(word + "t"), (line, v)


@pytest.mark.parametrize("tok", ["lol1", "lol11", "omg1", "lmao1", "lol$", "rofl1"])
def test_an_internet_token_with_a_trailing_digit_is_not_rewritten(tok):
    line = f"I wave to Bram {tok}"
    assert SAFE.classify(line) is None, (line, SAFE.views(line))
    assert all(tok[:-1] in v.split()[-1] for v in SAFE.views(line)), SAFE.views(line)
