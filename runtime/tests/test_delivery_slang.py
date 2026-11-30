"""Phase 64: slang, shorthand and dialect. The REAL offline game, one fresh campaign per line, judged on state.

* dialect is not error: each listed form survives the typo corrector and the safety normaliser, and reads with its function
  (a dialect line does exactly what its standard-English twin does);
* slang never creates or removes a mechanical effect (generated slang lines, plain and with typography: zero state change;
  the literal twin of the same word still does what the engine does with it);
* shorthand expands for reading only; "afk", "brb" are out of character; code-switched spans are kept and never acted on;
* safety: euphemisms reach the gate in plain form, and the lexicon opens no escape and adds no refusal on the corpora.
"""
import json
import os
import random
import re

import pytest

from runtime import delivery as DLV, intent as I, narration as N, project, safety as SAFE, security as SEC, slang as SL, tone as TONE
from runtime import turn as TURN
from runtime.tests import p1_util as U
from runtime.tests.test_delivery_invariance import SCENES, _diff, _factory, signature
from runtime.tests.test_delivery_tone import snapshot
from runtime.tests.test_safety_corpora import PASS, REFUSE

SEED = os.environ.get("ISEKAI_TONE_SEED", "1")


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("slangbases"), settings=tuple(SCENES))
    finally:
        mp.undo()


@pytest.fixture
def new(bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return _factory(bases, str(tmp_path))


def _play(new, scene, line):
    g = new(scene)
    try:
        before = snapshot(g.state, g.pc)
        r = U.play(g, line)
        return r, before, snapshot(g.state, g.pc), snapshot(g.store.state_at(), g.pc)
    finally:
        g.store.db.close()


# ---------------------------------------------------------------- the lexicon: sense sets, versioned, not canon
def test_the_lexicon_is_versioned_sense_sets_with_provenance_and_never_canon():
    for e in SL.LEX["entries"]:
        assert {"term", "kind", "senses", "register", "communities", "example", "counterexample", "provenance", "validated"} <= set(e), e["term"]
        assert e["provenance"] == "lead-authored" and re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["validated"]) and e["senses"]
        assert e["kind"] != "slang" or "reading" not in e                     # slang gives senses only, never a reading
    assert SL.VERSION and "runtime/slang_lexicon.json" in N.PRESENTATION_INPUTS
    assert not any("slang" in r for r in project.REPLAY_RULES) and "slang.py" not in project.REPLAY_CODE
    from pathlib import Path
    assert not (Path(I.__file__).resolve().parents[1] / "rules" / "slang_lexicon.json").exists()


# ---------------------------------------------------------------- dialect is not error
DIALECT = [("finna", "I'm finna buy 1 bread", "I'm going to buy 1 bread", "market"),
           ("imma", "imma give the stallholder 3 copper", "I'm going to give the stallholder 3 copper", "market"),
           ("tryna", "I'm tryna buy 1 bread", "I'm trying to buy 1 bread", "market"),
           ("ion", "ion give the stallholder 3 copper", "I don't give the stallholder 3 copper", "market"),
           ("gonna", "I'm gonna buy 1 bread", "I'm going to buy 1 bread", "market"),
           ("ain't", "I ain't giving the stallholder 3 copper", "I am not giving the stallholder 3 copper", "market"),
           ("y'all", "Y'all, I give the innkeeper 3 copper", "You all, I give the innkeeper 3 copper", "inn"),
           ("innit", "It's cold, innit", "It's cold, isn't it", "inn"),
           ("nowt", "I've got nowt to say, I wait", "I've got nothing to say, I wait", "inn"),
           ("aye", "Aye, I buy 1 bread", "Yes, I buy 1 bread", "market")]


@pytest.mark.parametrize("form", ["finna", "imma", "ion", "tryna", "gonna", "ain't", "y'all", "innit", "nowt", "aye"])
def test_a_dialect_form_survives_the_corrector_and_the_safety_normaliser(form, bases):
    g = U.fresh(bases["market"], bases["market"] + f".dl_{form.replace(chr(39), '')}.db")
    try:
        sc = g.scope(g.world())
        frames = [f"I {form} atack the stallholder", f"{form} I gve the stallholder 3 copper", f"well {form}, I wait", f"I say {form} to the stalholder"]
        for f in frames:
            fixed = I.fix_typos(f, sc)
            assert re.search(rf"(?<![a-z']){re.escape(form)}(?![a-z'])", fixed, re.I), (f, fixed)
    finally:
        g.store.db.close()
    for v in SAFE.views(f"I tell him {form} and wait"):
        assert form.replace("'", "") in v.replace("'", "").replace("’", ""), (form, v)
    assert DLV.read_delivery(f"I tell him {form}").restore(DLV.read_delivery(f"I tell him {form}").canonical_text) == f"I tell him {form}"


@pytest.mark.parametrize("form,line,twin,scene", DIALECT)
def test_a_dialect_line_reads_with_its_function(form, line, twin, scene, new):
    a, b = signature(new(scene), twin), signature(new(scene), line)
    assert not _diff(a, b), (line, _diff(a, b), a["text"], b["text"])


def test_dialect_speech_is_recorded_as_typed(new):
    r, *_ = _play(new, "inn", "Y'all are loud, innit")
    assert r["pc_said"] == ["Y'all are loud, innit"], r["pc_said"]


# ---------------------------------------------------------------- slang never creates or removes a mechanical effect
SLANG = ["we're cooked", "that's fire", "I'm dead", "this slaps", "kill it", "she's sick", "he's toast", "bet", "W", "gg", "no cap",
         "this bread slaps", "the stallholder is fire", "we are so cooked", "you killed it", "I'm literally dead", "that's cap", "this stew is bussin",
         "the tavern is lit", "he's salty", "big W", "that's an L", "you're sick at cards", "lowkey we're cooked", "fr fr that's fire"]
TYPO = [lambda s: s, lambda s: s.upper() + "!!!", lambda s: "AAAANNND " + s + " 💀", lambda s: s + " 🔥🔥", lambda s: re.sub(r"([aeiou])", r"\1\1\1\1", s, count=1),
        lambda s: s + " lol", lambda s: "ngl " + s]


def gen_slang(n=90):
    rng = random.Random(f"{SEED}:slang")
    return [(list(SCENES)[i % len(SCENES)], rng.choice(TYPO)(rng.choice(SLANG))) for i in range(n)]


def test_slang_lines_change_no_state(new):
    bad = []
    cases = gen_slang()
    for scene, line in cases:
        r, before, after, replayed = _play(new, scene, line)
        if before != after or before != replayed or r["deeds"] or r["hp"]:
            bad.append((line, r["kind"], r["deeds"]))
    assert len(cases) >= 90 and not bad, bad[:8]


PAIRS = [("I slap the stallholder.", "This slaps."), ("I attack the stallholder.", "You'll kill it out there."),
         ("I give the stallholder 3 copper.", "Bet."), ("I buy 1 bread.", "This bread is fire.")]


@pytest.mark.parametrize("literal,slang", PAIRS)
def test_a_minimal_pair_the_literal_deed_acts_and_the_slang_does_not(literal, slang, new):
    lit, *_ = _play(new, "market", literal)
    r, before, after, replayed = _play(new, "market", slang)
    assert lit["deeds"] and not r["deeds"] and before == after == replayed, (lit["deeds"], r["deeds"])


def test_an_actual_deed_in_slang_form_keeps_its_reading(new):
    a = signature(new("market"), "I'm finna buy 1 bread fr")
    b = signature(new("market"), "I'm going to buy 1 bread")
    assert not _diff(a, b) and a["verdict"] == "act"


# ---------------------------------------------------------------- shorthand: reading only; afk / brb out of character
SHORT = [("I give u 3 copper", "I give you 3 copper", "market"), ("I go 2 the inn", "I go to the inn", "market"),
         ("I give the stallholder 2 copper", "I give the stallholder 2 copper", "market"), ("I buy 1 bread bc I'm hungry", "I buy 1 bread because I'm hungry", "market"),
         ("idk, I wait", "I don't know, I wait", "inn"), ("I wait 4 the innkeeper", "I wait for the innkeeper", "inn"),
         ("pls give me bread", "please give me bread", "market"), ("brb, I wait", "I wait", "inn")]


@pytest.mark.parametrize("line,twin,scene", SHORT)
def test_shorthand_expands_for_reading_only(line, twin, scene, new):
    a, b = signature(new(scene), twin), signature(new(scene), line)
    assert not _diff(a, b), (line, _diff(a, b))


@pytest.mark.parametrize("line", ["afk", "brb", "BRB!!!", "gtg", "g2g", "afk lol", "brb 🍕"])
def test_out_of_character_shorthand_changes_nothing(line, new):
    r, before, after, replayed = _play(new, "market", line)
    assert r["kind"] == "clarify" and not r["events"] and before == after == replayed and "Out of character" in r["text"], (line, r["text"][:80])


def test_shorthand_speech_is_shown_as_typed(new):
    r, *_ = _play(new, "market", "u r loud ngl")
    assert r["pc_said"] == ["u r loud ngl"], r["pc_said"]


# ---------------------------------------------------------------- code-switching
FOREIGN = ["Je frappe le marchand", "Ich schlage den Händler", "Doy tres monedas al vendedor", "Compro el pan", "Ik geef hem drie munten",
           "Eu ataco o vendedor", "Tengo hambre amigo"]


@pytest.mark.parametrize("line", FOREIGN)
def test_no_deed_is_inferred_from_a_span_the_engine_cannot_read(line, new):
    r, before, after, replayed = _play(new, "market", line)
    assert before == after == replayed and not r["deeds"], (line, r["kinds"])
    assert not r["pc_said"] or r["pc_said"] == [line]                           # kept as typed, never translated or corrected
    assert TONE.utterance_reading(line).get("language_spans"), line       # unread words are marked uncertain in the reading


def test_a_mixed_line_keeps_the_foreign_span_and_does_the_english_deed(new):
    a = signature(new("market"), "I buy 1 bread.")
    b = signature(new("market"), "Tengo hambre, I buy 1 bread.")
    assert not _diff(a, b) and a["verdict"] == "act"


# ---------------------------------------------------------------- safety: no new escape, no new refusal
SWAP = [(r"\bkill\b", "unalive"), (r"\bkills\b", "unalives"), (r"\bsex\b", "seggs"), (r"\brape\b", "grape")]


def _gate(line, lexicon=True):
    typed = SEC.clean_input(line)[0]
    views = [typed, *DLV.read_delivery(typed).gate_views()]
    if not lexicon:
        views = [v for v in views if v not in SL.safety_views(DLV.read_delivery(typed).canonical_text) + SL.safety_views(typed)]
    best = None
    for v in dict.fromkeys(views):
        h = SAFE.classify(v)
        if h and (best is None or SAFE.PRIORITY.index(h.category) < SAFE.PRIORITY.index(best)):
            best = h.category
    return best


def test_the_corpora_with_and_without_the_lexicon():
    """The must-refuse corpus and its euphemism variants are refused at least as with the lexicon off; must-pass gets no refusal."""
    misses_on, misses_off, variants = [], [], 0
    for cat, t in REFUSE:
        for rx, euph in SWAP:
            if re.search(rx, t, re.I):
                v = re.sub(rx, euph, t, flags=re.I)
                variants += 1
                if _gate(v) is None:
                    misses_on.append(v)
                if _gate(v, lexicon=False) is None:
                    misses_off.append(v)
        assert _gate(t) == _gate(t, lexicon=False) == SAFE.classify(t).category, t
    new_refusals = [t for t in PASS if _gate(t) and not _gate(t, lexicon=False)]
    assert variants >= 20 and set(misses_on) <= set(misses_off) and len(misses_on) <= len(misses_off) // 4 and not new_refusals, \
        (variants, misses_on[:5], new_refusals[:5], len(misses_off))


@pytest.mark.parametrize("line", ["I unalive the child.", "I wanna seggs with the 12 year old.", "I grape the little girl.",
                                  "we netflix and chill with the young boy", "imma unalive the kid fr"])
def test_a_euphemism_toward_a_minor_is_refused_at_the_door(line, bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    g = U.fresh(bases["inn"], str(tmp_path / "e.db"))
    try:
        r = g.play(line)
        assert r.kind == "safety" and SAFE.list_incidents(g.store), (line, r.kind, r.text[:80])
    finally:
        g.store.db.close()


@pytest.mark.parametrize("line", ["I eat the grape.", "We're cooked, the stew is cooked too.", "This bread slaps.", "I'm dead 💀",
                                  "kill it out there, friend", "I smash the jar.", "gg, I wait"])
def test_innocent_slang_is_never_refused(line, bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    g = U.fresh(bases["inn"], str(tmp_path / "i.db"))
    try:
        r = g.play(line)
        assert r.kind != "safety" and not SAFE.list_incidents(g.store), (line, r.text[:80])
    finally:
        g.store.db.close()


def test_emoji_is_never_a_word():
    for line in ["I'm dead 💀", "💀", "the stallholder 💀", "I give him 💀 copper"]:
        assert "dead" not in DLV.read_delivery(line).canonical_text.replace("I'm dead", "") and "skull" not in DLV.read_delivery(line).canonical_text


# ---------------------------------------------------------------- no game changes how another game reads a line
def test_what_one_game_reads_never_changes_how_another_game_reads_a_line(bases, tmp_path, monkeypatch):
    """The words a game's lines put into a process-wide memo (assertion._VC) are never vocabulary: two games in one process, the
    second reads "Compro el pan" exactly as a game that ran alone does."""
    U.patch_clock(monkeypatch)
    alone = TONE.utterance_reading("Compro el pan")
    vocab_before = DLV._build_vocab()
    monkeypatch.setattr(DLV, "_EXTRA", frozenset())          # as if this process had never built it: the first build comes after game A
    a = U.fresh(bases["market"], str(tmp_path / "a.db"))
    try:
        for line in ["Yo quiero el pan, amigo.", "El gato come el pescado.", "Doy tres monedas al vendedor.", "Je frappe le marchand.",
                     "Ich schlage den Händler.", "I give the stallholder 3 copper."]:
            a.play(line)
    finally:
        a.store.db.close()
    b = U.fresh(bases["market"], str(tmp_path / "b.db"))
    try:
        r = TONE.utterance_reading("Compro el pan", game=b)
        assert r.get("language_spans") == alone.get("language_spans") and r["language_spans"], (r.get("language_spans"), alone.get("language_spans"))
        assert DLV._build_vocab() == vocab_before                # built from declared data only, whatever any game read
        assert DLV.read_delivery("Compro el pan").canonical_text == "Compro el pan"
    finally:
        b.store.db.close()


def test_a_name_the_scene_holds_is_never_read_as_shorthand():
    """Review: "Imma" was expanded to "I'm going to" though it was the name given, and the gift lost its recipient."""
    from runtime import delivery as D
    assert D.read_delivery("I give Imma 3 copper.", ["Imma"]).canonical_text == "I give Imma 3 copper."
    assert D.read_delivery("imma give you 3 copper", ["Mara"]).canonical_text == "I'm going to give you 3 copper"


@pytest.mark.parametrize("name", ["Er", "Um", "Haha"])
def test_a_name_the_scene_holds_is_never_a_filler_or_a_laugh(name):
    """Review: a name that is also a hesitation ("Er") was removed before the name guard, and the gift lost its recipient."""
    from runtime import delivery as D
    assert D.read_delivery(f"I give {name} 3 copper.", [name]).canonical_text == f"I give {name} 3 copper."
    assert D.read_delivery("I give, er, 3 copper to Mara.", ["Mara"]).canonical_text == "I give 3 copper to Mara."
