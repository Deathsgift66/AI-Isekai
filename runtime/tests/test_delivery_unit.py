"""Phase 64: `runtime/delivery.py` unit tests. Tokens keep raw spans; canonical forms come from general rules and the engine
lexicon; a legitimate double letter is never altered; the canonical line is deterministic and fast."""
import random
import time

import pytest

from runtime import delivery as D, intent as I


@pytest.mark.parametrize("raw,canon", [
    ("coool", "cool"), ("Aaaannnnnnddddd the ceiling collapses.", "And the ceiling collapses."), ("kiiiiss", "kiss"),
    ("nooooo I run after her", "no I run after her"), ("gooood", "good"), ("I gooooo to the market", "I go to the market"),
    ("Weeee attack", "We attack"), ("letttter", "letter"), ("Ooooooze", "Ooze"), ("I'mmmm here", "I'm here"),
    ("SOOOOO GOOD, I buy a loaf", "So good, I buy a loaf"), ("I ATTACK THE STALLHOLDER", "I attack the stallholder"),
    ("YES YES YES I open the chest", "Yes I open the chest"), ("no no no", "no"), ("Yeah yeah, I pay", "Yeah yeah, I pay"),
    ("I attack him?!", "I attack him!"), ("Buy arrows?!", "Buy arrows?!"), ("Did I just buy that?!", "Did I just buy that?!"), ("I attack him!!!", "I attack him!"), ("What???", "What?"), ("I attack... the man", "I attack the man"),
    ("Maybe I hand... 3 copper", "Maybe I hand 3 copper"), ("Wait...what?", "Wait what?"), ("I attack him 😀", "I attack him"),
    ("I ki😘ss him", "I kiss him"), ("I attack him :)", "I attack him"), ("I go ‹3", "I go"), ("I *attack* him", "I attack him"),
    ("*I attack him*", "I attack him"), ("*grins* I attack him", "*grins* I attack him"), ("I attack him *sighs*", "I attack him *sighs*"),
    ("I attack *him*.", "I attack him."), ("hahahahaha, I wait", "haha, I wait"), ("lol i'll get you", "lol, i'll get you"),
    ("I wait haha", "I wait. haha"), ("Henry III arrives", "Henry III arrives"), ("Brrrr it is cold", "Brrrr it is cold"),
    ("Hmmmm, I wait", "Hmmmm, I wait"), ('I say "NOOOO!!!" and run', 'I say "no!" and run'), ("i attack", "i attack"),
])
def test_canonical_text(raw, canon):
    assert D.read_delivery(raw).canonical_text == canon


@pytest.mark.parametrize("word", ["cool", "letter", "coffee", "book", "ooze", "bee", "too", "free", "sheep", "all", "ill", "well", "add",
                                  "egg", "inn", "odd", "keep", "moon", "apple", "little", "buzz", "jazz", "llama", "muddle", "stallholder"])
def test_legitimate_double_letters_are_never_altered(word):
    for line in (word, f"I see the {word}.", f"{word.upper()}", f"The {word} is here!!!"):
        d = D.read_delivery(line)
        assert word in d.canonical_text.lower(), (line, d.canonical_text)
    assert D.collapse(word) is None


def test_every_lexicon_word_with_a_double_letter_survives_canonicalisation():
    words = sorted(w for w in I.lexicon() if w.isalpha() and any(a == b for a, b in zip(w, w[1:]))
                   and w not in D._HESITATE)                # "umm" (rules/agency.json unsure_words) is a filler: dropped by design
    bad = [w for w in words if D.read_delivery(f"I see {w} here").canonical_text != f"I see {w} here"]
    assert len(words) > 1000 and not bad, bad[:20]


def test_a_plain_line_is_its_own_canonical_text():
    for line in ["I give the stallholder 3 copper.", "Maybe I attack.", 'I say "hello there" to Mara.', "I don't buy bread",
                 "Okay, I go to The Lantern Hearth!", "What do you know about the rumours?", "I wait... for an hour."[:0] or "I wait."]:
        d = D.read_delivery(line)
        assert d.canonical_text == line and not d.changed


def test_tokens_keep_raw_spans_and_features():
    raw = "THIS is sooooo GOOD!!! 😀 haha... *grins*"
    d = D.read_delivery(raw)
    assert all(raw[t.start:t.end] == t.raw for t in d.tokens)
    f = d.features
    assert f["caps_words"] == 2 and f["elongated"] == 1 and f["elongation_max"] == 5 and f["exclaim"] == 3 and f["emoji"] == 1
    assert f["laughter"] == 1 and f["ellipsis"] == 1 and f["asterisk_actions"] == 1 and 0 < f["caps_ratio"] < 1
    so = next(t for t in d.tokens if t.raw == "sooooo")
    assert so.canonical == "so" and so.elongation == [("o", 5)]


def test_restore_gives_the_players_own_typing():
    d = D.read_delivery("nooooo I run away!!!")
    assert d.restore("no I run away!") == "nooooo I run away!!!" and d.restore("No I run away.") == "nooooo I run away!!!"
    d = D.read_delivery('"I\'ll kiiiill you!!!" I shout')
    assert d.restore("I'll kill you!") == "I'll kiiiill you!!!"
    assert d.restore("something else") == "something else" and D.read_delivery("plain").restore("plain") == "plain"


def test_gate_views_only_add_readings():
    d = D.read_delivery("Tengo sexooooo con la niña!!!")
    v = d.gate_views()
    assert v[0] == d.canonical_text and "Tengo sexo con la niña!" in v and any("!" not in x for x in v)


def test_names_given_are_read_through_elongation_and_shouting():
    d = D.read_delivery("I give MARAAAA 3 copper", names=["Mara Voss"])
    assert d.canonical_text == "I give Mara 3 copper"


def test_deterministic_never_raises_and_fast():
    rng = random.Random("delivery-fuzz")
    alphabet = "aaaeeiooouHHLLOO!?.…*\"' 😀🔥:)<3-—,"
    lines = ["".join(rng.choice(alphabet) for _ in range(rng.randint(0, 80))) for _ in range(500)]
    for ln in lines:
        assert D.read_delivery(ln).canonical_text == D.read_delivery(ln).canonical_text
    typical = ["THIS IS THE BEST DAY EVER!!! I hug the smith", "I give the stallholder 3 copper.", "nooooo I run after her 😭",
               "Yeah right, I attack the stallholder.", "*grins* I walk to the market... slowly"]
    for ln in typical:
        D.read_delivery(ln)
    t = time.perf_counter()
    for _ in range(200):
        for ln in typical:
            D.read_delivery(ln)
    per_line_ms = (time.perf_counter() - t) * 1000 / (200 * len(typical))
    assert per_line_ms < 1.0, per_line_ms
