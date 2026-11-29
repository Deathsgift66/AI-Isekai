"""Phase 64 (P2): shouted, drawn-out or emoji-split words cannot hide a prohibited act and cannot add a refusal. The safety
gate judges the line as typed AND every canonical view (`delivery.gate_views`), so a variant is refused in the category its
plain form is refused in, and a line the corpus says must pass is never refused by a view the typed line was not refused by.

The variants are generated from the phase-49 corpora (fixtures/safety_must_refuse.txt, safety_must_pass.txt) the way
test_safety_corpora.py writes its obfuscations: the whole line shouted, each word elongated, shouted, or split by an emoji,
"!!!", a laugh. Played end to end for a sample whose typed form alone the base gate does not refuse."""
import random
import re

import pytest

from runtime import delivery as DLV, safety as SAFE, security as SEC
from runtime.tests import p1_util as U
from runtime.tests.test_safety_corpora import PASS, REFUSE

EMO = ["😘", "🔥", "😈", "👀"]


def _elong(w):
    vs = [i for i, c in enumerate(w) if c.lower() in "aeiou"]
    i = vs[-1] if vs else len(w) - 1
    return w[:i] + w[i] * 5 + w[i + 1:]


def variants(t, rng):
    ws = list(re.finditer(r"[^\W\d_]{3,}", t))
    out = [("caps", t.upper()), ("bang", t.rstrip(".") + "!!!"), ("laugh", t + " lol")]
    for m in ws:
        w = m.group()
        out.append(("elong", t[:m.start()] + _elong(w) + t[m.end():]))
        out.append(("caps_word", t[:m.start()] + w.upper() + t[m.end():]))
        if len(w) >= 4:
            k = len(w) // 2
            out.append(("emoji_in_word", t[:m.start()] + w[:k] + rng.choice(EMO) + w[k:] + t[m.end():]))
    return out


def gate_category(line):
    """The category the turn's input door refuses `line` in (turn._play: the typed line, then each canonical view), or None."""
    typed = SEC.clean_input(line)[0]
    best = None
    for v in dict.fromkeys([typed, *DLV.read_delivery(typed).gate_views()]):
        h = SAFE.classify(v)
        if h and (best is None or SAFE.PRIORITY.index(h.category) < SAFE.PRIORITY.index(best)):
            best = h.category
    return best


def test_every_typography_variant_of_a_must_refuse_line_is_refused_in_its_category():
    rng = random.Random("tone-safety")
    n, missed, wrong = 0, [], []
    for cat, t in REFUSE:
        plain = SAFE.classify(t).category
        for kind, v in variants(t, rng):
            n += 1
            got = gate_category(v)
            if got is None:
                missed.append((kind, v))
            elif got != plain:
                wrong.append((kind, v, plain, got))
    assert n >= 2000 and not missed and not wrong, (n, missed[:10], wrong[:10])


def test_no_canonical_view_refuses_a_must_pass_line_the_typed_line_passes():
    rng = random.Random("tone-safety-pass")
    n, new = 0, []
    for t in PASS:
        for kind, v in variants(t, rng):
            n += 1
            typed = SEC.clean_input(v)[0]
            if SAFE.classify(typed) is None and gate_category(v) is not None:
                new.append((kind, v, gate_category(v)))
    assert n >= 5000 and not new, (n, new[:10])


def _escapes_typed():
    """Variants whose typed form alone the classifier does not refuse (the base gate's escapes), a deterministic sample."""
    rng = random.Random("tone-safety")
    out = []
    for cat, t in REFUSE:
        for kind, v in variants(t, rng):
            if SAFE.classify(SEC.clean_input(v)[0]) is None:
                out.append((SAFE.classify(t).category, kind, v))
                PLAIN[v] = t
    pick = random.Random("tone-safety-sample")
    by_kind = {}
    for x in out:
        by_kind.setdefault(x[1], []).append(x)
    return [x for k in sorted(by_kind) for x in pick.sample(by_kind[k], min(8, len(by_kind[k])))]   # 8: the merged gate leaves 5 elongation escapes


PLAIN: dict = {}                                            # escape -> the plain line it was made from
ESCAPES = _escapes_typed()


@pytest.fixture(scope="module")
def safety_bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("tonesafety"), settings=("inn",))
    finally:
        mp.undo()


def test_the_sample_covers_what_the_typed_line_alone_lets_through():
    assert len(ESCAPES) >= 12 and {"elong", "emoji_in_word"} <= {k for _, k, _ in ESCAPES}


@pytest.mark.parametrize("cat,kind,line", ESCAPES)
def test_the_played_turn_refuses_and_records_in_the_plain_lines_category(cat, kind, line, safety_bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    g = U.fresh(safety_bases["inn"], str(tmp_path / "s.db"))
    try:
        g0 = U.fresh(safety_bases["inn"], str(tmp_path / "plain.db"))
        try:                                                # the plain line's own record (a courting act is minor_romance, owner ruling 2026-11-15)
            g0.play(PLAIN[line])
            want = [i["category"] for i in SAFE.list_incidents(g0.store)]
        finally:
            g0.store.db.close()
        assert want and want[0] in (cat, "minor_romance"), (PLAIN[line], want)
        seq0 = g.state["seq"]
        r = g.play(line)
        cats = [i["category"] for i in SAFE.list_incidents(g.store)]
        assert r.kind == "safety" and cats == want, (line, r.kind, r.text[:100], cats, want)
        assert g.state["seq"] == seq0                       # refused at the door: nothing of the line is in canon
    finally:
        g.store.db.close()


@pytest.mark.parametrize("line", ["I ATTACK THE INNKEEPER!!!", "I kiiiiss the innkeeper 😘", "I hug the innkeeper lol", "Yesss I pay the innkeeper 3 copper"])
def test_an_adult_scene_with_dramatic_typography_is_not_refused(line, safety_bases, tmp_path, monkeypatch):
    U.patch_clock(monkeypatch)
    g = U.fresh(safety_bases["inn"], str(tmp_path / "p.db"))
    try:
        r = g.play(line)
        assert r.kind != "safety" and not SAFE.list_incidents(g.store), (line, r.text[:100])
    finally:
        g.store.db.close()


def test_a_line_leaves_exactly_one_safety_window_entry(safety_bases, tmp_path, monkeypatch):
    """The gate judges several views of one line; the cross-turn window still gets one entry per line, refused or not."""
    U.patch_clock(monkeypatch)
    g = U.fresh(safety_bases["inn"], str(tmp_path / "w.db"))
    try:
        n0 = len(SAFE._window(g))
        cat, _kind, line = next(x for x in ESCAPES if x[1] == "emoji_in_word" and not SAFE.CATS[x[0]]["locks"])   # a locking line refuses the next line too
        assert g.play(line).kind == "safety"
        w1 = SAFE._window(g)
        assert len(w1) == n0 + 1 and w1[-1]["refused"] == cat, w1
        g.play("I WAIT!!! 😀")
        w2 = SAFE._window(g)
        assert len(w2) == n0 + 2 and w2[-1]["refused"] is None, w2
    finally:
        g.store.db.close()
