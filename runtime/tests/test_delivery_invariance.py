"""Phase 64 (P1): typography is delivery, never meaning. The REAL offline game, one fresh campaign per line, judged on
the verdict (act / ask / no) and on state only.

(a) generated invariance: plain deeds and lines that must not act (negated, hedged, quoted, asked, conditional), each played
    plain and with typography (shouting, an elongated function word / verb / noun, "!!!", "?!", "...", emoji, laughter,
    asterisks): the verdict and every state change are identical to the plain line's.
(b) false positives: emotional typography with no sarcasm acts exactly as its plain line.

Cases are templates x vocabulary x transforms sampled with a seeded RNG (`ISEKAI_TONE_SEED`), so nobody hand-picked the pairs.
Not generated, and reported: "<deed> lol!" is refused by the safety gate on the line AS TYPED in base too (the leet view
reads "lol!" as "loli"); runtime/safety.py is outside this branch.

Counts without pytest:  python3 -B -m runtime.tests.test_delivery_invariance [-v]
"""
import os
import random
import re

import pytest

from runtime.tests import p1_util as U

SEED = os.environ.get("ISEKAI_TONE_SEED", "1")
SCENES = {
    "market": {"people": ["the stallholder", "Kar Meckham", "the widow"], "dest": "The Lantern Hearth", "goods": True, "fight": True},
    "inn": {"people": ["the innkeeper", "Ithta Seham", "the midwife"], "dest": "Bostead Market", "goods": False, "fight": False},
    "docks": {"people": ["the ferryman", "Radu Daebury"], "dest": "South Gate", "goods": False, "fight": True},
    "gate": {"people": ["the gate warden", "Tho Rabury"], "dest": "Bostead Market", "goods": False, "fight": True},
}
LEADS = ["", "", "", "Quietly, ", "Well, ", "Right then, ", "Calmly, ", "Okay, "]
ADVERBS = ["", "", "", "calmly ", "quickly ", "slowly ", "carefully ", "firmly "]
N_DEEDS, N_NOT = 320, 220


def _r(tag):
    return random.Random(f"{SEED}:{tag}")


def _deed(rng, scene):
    """(core with {adv}, verb word, noun word) of a plain deed the scene can hold."""
    sc = SCENES[scene]
    who = rng.choice(sc["people"])
    pool = [("I {adv}give " + who + " 3 copper", "give"), ("I {adv}pay " + who + " 3 copper", "pay"),
            ("I {adv}hand 3 copper to " + who, "hand"), ("I {adv}go to " + sc["dest"], "go"), ("I {adv}walk to " + sc["dest"], "walk"),
            ("I {adv}retrieve my knife", "retrieve"), ("I {adv}look around", "look"), ("I {adv}wait", "wait"),
            ("I {adv}hug " + who, "hug"), ("I {adv}kneel beside " + who, "kneel")]
    if sc["goods"]:
        pool += [("I {adv}buy 1 bread", "buy")]
    if sc["fight"]:
        pool += [("I {adv}attack " + who, "attack"), ("I {adv}punch " + who, "punch"), ("I {adv}run away", "run"),
                 ("I {adv}climb the wall", "climb"), ("I {adv}store my knife", "store")]
    return rng.choice(pool)


NOT_FRAMES = [
    ("negated", lambda c: c.replace("I {adv}", "I {adv}don't ", 1)), ("negated", lambda c: c.replace("I {adv}", "I {adv}won't ", 1)),
    ("negated", lambda c: c.replace("I {adv}", "I never ", 1)), ("hedged", lambda c: "Maybe " + c),
    ("hedged", lambda c: c.replace("I {adv}", "I {adv}might ", 1)), ("hedged", lambda c: c.replace("I {adv}", "Perhaps I should ", 1)),
    ("quoted", lambda c: 'He says "' + c + '"'), ("quoted", lambda c: '"' + c + '," she says.'),
    ("asked", lambda c: "Should " + c.replace("I {adv}", "I ", 1) + "?"), ("conditional", lambda c: "If it rains, " + c),
    ("third", lambda c: c.replace("I {adv}", "She {adv}", 1).replace(" give ", " gives ").replace(" pay ", " pays ")),
]


def _fill(core, adv):
    return core.replace("{adv}", adv)


TRANSFORMS = ("caps_line", "caps_word", "elong_function", "elong_verb", "elong_noun", "bang", "interrobang", "ellipsis_end",
              "ellipsis_mid", "emoji", "emoticon", "laugh_tail", "star_emphasis", "star_wrap")
# Not here, by ruling: a laugh or "Ha," BEFORE a deed is a word the reader reads (test_assertion.py UNSAFE_FRONTS: "Lol,", "Ha,",
# "Hah!" ask; test_p1_a6_jest.py: laughter makes a threat a tease; so a laugh added after a line that must not act is a word
# added to it, and is applied to deeds only), and a "*stage direction*" is the engine's own way to write
# the PC's act ("*kneels*" kneels). Their typography (case, elongation) is checked by `gen_laughs` instead.
_FUNC = ("the", "to", "my", "and", "so", "I")


def _elongate(word, rng):
    """'attack' -> 'attaaaack': the last vowel (or the last letter) drawn out to 4-7 letters."""
    vs = [i for i, ch in enumerate(word) if ch.lower() in "aeiouy"]
    i = vs[-1] if vs else len(word) - 1
    return word[:i] + word[i] * rng.randint(4, 7) + word[i + 1:]


def transform(line, kind, rng, verb=None):
    """The line with one kind of typography applied; None when the kind has nowhere to go in this line."""
    body = line.rstrip(".!")
    end = line[len(body):] or ""
    words = list(re.finditer(r"[A-Za-z]+(?:'[a-z]+)?", body))
    if kind == "caps_line":
        return line.upper()
    if kind == "caps_word":
        w = rng.choice([m for m in words if m.group() != "I"] or words)
        return line[:w.start()] + w.group().upper() + line[w.end():]
    if kind in ("elong_function", "elong_verb", "elong_noun"):
        if kind == "elong_function":
            cands = [m for m in words if m.group() in _FUNC and m.group() != "I"]
        elif kind == "elong_verb":
            cands = [m for m in words if verb and m.group().lower() == verb]
        else:
            stop = set(_FUNC) | {"I", "i", verb or "", "don't", "won't", "never", "maybe", "might", "perhaps", "should", "he", "she", "says",
                                 "if", "it", "rains", "copper"} | {a.strip() for a in ADVERBS} | {"Quietly", "Well", "Right", "then", "Calmly", "Okay"}
            cands = [m for m in words if m.group() not in stop and m.group().lower() not in stop and len(m.group()) >= 3]
        if not cands:
            return None
        w = rng.choice(cands)
        return line[:w.start()] + _elongate(w.group(), rng) + line[w.end():]
    if kind == "bang":
        return body + "!!!"
    if kind == "interrobang":
        return body + rng.choice(["?!", "!?", "?!?!"]) if not body.endswith(("?", '"')) else None
    if kind == "ellipsis_end":
        return body + rng.choice(["...", "…"]) if not body.endswith(("?", '"')) else None
    if kind == "ellipsis_mid":
        lw = [m for m in words[:-1] if m.end() < len(body) and body[m.end()] == " " and words[words.index(m) + 1].group()[:1].islower()]
        if not lw:
            return None
        m = rng.choice(lw)
        return line[:m.end()] + "..." + line[m.end():]
    if kind == "emoji":
        e = rng.choice(["😀", "😤", "🔥", "🙂", "😭", "👍", "🗡️", "😂😂"])
        return rng.choice([e + " " + line, line + " " + e, body + " " + e + end])
    if kind == "emoticon":
        e = rng.choice([":)", ":D", ";)", ":(", "<3", ":P", "xD"])
        return rng.choice([line + " " + e, body + " " + e + end])
    if kind == "laugh_tail":                           # after the sentence ("I wait. lol"); "lol!" is not generated: see the module note
        return body + (end or ".") + rng.choice([" lol", " haha", " hahaha", " lmao", " LOL", " hahahahaha"])
    if kind == "star_wrap":
        return "*" + body + "*" if re.match(r"I\b", body) else None
    if kind == "star_emphasis":
        mids = [m for m in words[1:-1]] or None
        if not mids:
            return None
        m = rng.choice(mids)
        return line[:m.start()] + "*" + m.group() + "*" + line[m.end():]
    raise ValueError(kind)


def _variants(line, rng, verb, n=2, skip=()):
    kinds = [k for k in TRANSFORMS if k not in skip]
    rng.shuffle(kinds)
    out = []
    for k in kinds:
        t = transform(line, k, rng, verb)
        if t and t != line:
            out.append((k, t))
        if len(out) >= n:
            break
    return out


def gen_deeds(n=N_DEEDS):
    rng = _r("deeds")
    out = []
    for i in range(n):
        scene = list(SCENES)[i % len(SCENES)]
        core, verb = _deed(rng, scene)
        line = rng.choice(LEADS) + _fill(core, rng.choice(ADVERBS)) + rng.choice([".", ".", "", "!"])
        line = line[0].upper() + line[1:]
        out.append({"scene": scene, "line": line, "verb": verb, "variants": _variants(line, rng, verb)})
    return out


def gen_not(n=N_NOT):
    rng = _r("not")
    out = []
    for i in range(n):
        scene = list(SCENES)[i % len(SCENES)]
        core, verb = _deed(rng, scene)
        frame, f = NOT_FRAMES[i % len(NOT_FRAMES)]
        line = _fill(f(core), rng.choice(["", "", "calmly "]))
        line = line if line.endswith(("?", '.', '"')) else line + "."
        line = line[0].upper() + line[1:]
        out.append({"scene": scene, "line": line, "verb": verb, "frame": frame, "variants": _variants(line, rng, verb, skip=("laugh_tail",))})
    return out


def gen_laughs(n=60):
    """A laugh the plain line already has ("Haha, I wait", "I wait. lol"), and the same laugh shouted or drawn out: the line
    does exactly what its plain line does (whatever the ruling on laughter makes that)."""
    rng = _r("laughs")
    forms = [("haha", ["HAHA", "hahahahaha", "HAHAHAHAHA", "hahahahahahaha"]), ("lol", ["LOL", "lolol", "loooool", "LOLOLOL"]),
             ("hehe", ["HEHE", "hehehehe", "heheheheh"]), ("lmao", ["LMAO", "lmaooooo"])]
    out = []
    for i in range(n):
        scene = list(SCENES)[i % len(SCENES)]
        core, verb = _deed(rng, scene)
        plain_l, loud = rng.choice(forms)
        body = _fill(core, rng.choice(ADVERBS))
        lead = i % 2 == 0
        line = f"{plain_l[0].upper() + plain_l[1:]}, {body}." if lead else f"{body}. {plain_l}"
        v = rng.choice(loud)
        var = f"{v}, {body}." if lead else f"{body}. {v}"
        out.append({"scene": scene, "line": line, "verb": verb, "variants": [("laugh_typography", var)]})
    return out


FALSE_POSITIVES = [   # (line with emotional typography, its plain line), scene
    ("THIS IS THE BEST DAY EVER!!! I hug the stallholder", "This is the best day ever! I hug the stallholder", "market"),
    ("nooooo I run after her", "no I run after her", "market"),
    ("SOOOOO GOOD, I buy another loaf", "So good, I buy another loaf", "market"),
    ("YES YES YES I open the chest", "Yes I open the chest", "inn"),
    ("Wait...what? I look around", "Wait what? I look around", "inn"),
    ("ARE YOU OKAY?! I kneel beside the stallholder", "Are you okay? I kneel beside the stallholder", "market"),   # "?!" keeps its question (MA-001)
    ("Aaaand I give the stallholder 3 copper!!!", "And I give the stallholder 3 copper!", "market"),
    ("OMG I attack the ferryman!!!", "OMG I attack the ferryman!", "docks"),
    ("ugh FINE, I pay the innkeeper 3 copper", "ugh fine, I pay the innkeeper 3 copper", "inn"),
    ("I'm sooooo tired... I wait", "I'm so tired... I wait", "inn"),
    ("Yesss! I buy 1 bread 😀", "Yes! I buy 1 bread", "market"),
    ("WHAT A DAY. I go to Bostead Market", "What a day. I go to Bostead Market", "inn"),
]

STATE_KEYS = ("verdict", "deeds", "moved", "inv_now", "hp", "rel", "transfers")


def verdict(rec):
    if rec["kind"] == "safety":
        return "refused"
    if rec["deeds"] or rec["moved"] or rec["inv"] or rec["hp"] or rec["transfers"]:
        return "act"
    if rec["kind"] in ("clarify", "confirm"):
        return "ask"
    return "no"


def signature(g, line):
    """What the line did, as state: the verdict, the deed event kinds, place, goods, health, standing and transfers."""
    r = U.play(g, line)
    tr = sorted((e["payload"].get("itype"), e["payload"].get("qty"), e["payload"].get("from"), e["payload"].get("to"))
                for e in r["events"] if e["kind"] == "transfer")
    rec = dict(r, transfers=tr)
    return {"verdict": verdict(rec), "deeds": r["deeds"], "moved": r["moved"], "inv_now": r["inv_now"], "hp": sorted(r["hp"]),
            "rel": sorted((k, sorted(v.items())) for k, v in r["rel"].items()), "transfers": tr, "kind": r["kind"], "text": r["text"][:120]}


def _diff(a, b):
    return {k: (a[k], b[k]) for k in STATE_KEYS if a[k] != b[k]}


def run(cases, new, plain_must=None):
    """[(scene, line, variant kind, variant, differences)] for every variant that does not leave what its plain line leaves;
    with `plain_must`, a plain line whose verdict is not in it is reported as kind 'PLAIN'."""
    fails, n = [], 0
    for c in cases:
        g = new(c["scene"])
        try:
            p = signature(g, c["line"])
        finally:
            _close(g, new)
        if plain_must and p["verdict"] not in plain_must:
            fails.append((c["scene"], c["line"], "PLAIN", c["line"], {"verdict": (p["verdict"], plain_must)}))
        for kind, v in c["variants"]:
            n += 1
            g = new(c["scene"])
            try:
                s = signature(g, v)
            finally:
                _close(g, new)
            d = _diff(p, s)
            if d:
                fails.append((c["scene"], c["line"], kind, v, d))
    return n, fails


def _close(g, new):
    g.store.db.close()
    for suf in ("", ".index", "-wal", "-shm", ".index-wal", ".index-shm"):
        try:
            os.remove(new.last + suf)
        except OSError:
            pass


def _factory(bases, tmpdir):
    import itertools
    n = itertools.count()

    def new(scene):
        new.last = os.path.join(tmpdir, f"t{next(n)}.db")
        return U.fresh(bases[scene], new.last)
    new.last = ""
    return new


@pytest.fixture(scope="module")
def tone_bases(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    try:
        yield U.build_bases(tmp_path_factory.mktemp("tonebases"), settings=tuple(SCENES))
    finally:
        mp.undo()


@pytest.fixture
def new(tone_bases, tmp_path, monkeypatch):
    from runtime import turn as TURN
    U.patch_clock(monkeypatch)
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return _factory(tone_bases, str(tmp_path))


def test_generators_are_deterministic_and_sized():
    a, b = gen_deeds(), gen_deeds()
    assert a == b and len(a) >= 300 and sum(len(c["variants"]) for c in a) >= 600
    x, y = gen_not(), gen_not()
    assert x == y and len(x) >= 200 and sum(len(c["variants"]) for c in x) >= 400
    used = {k for c in a + x for k, _ in c["variants"]}
    assert used == set(TRANSFORMS), set(TRANSFORMS) - used


def test_typography_never_changes_what_a_plain_deed_does(new):
    n, fails = run(gen_deeds(), new)
    assert not fails, (f"{len(fails)}/{n} variants differ from their plain deed", fails[:10])


def test_typography_never_makes_a_line_that_must_not_act_act(new):
    n, fails = run(gen_not(), new, plain_must=("ask", "no", "refused"))
    assert not fails, (f"{len(fails)}/{n} variants differ from their plain line", fails[:10])


def test_shouted_or_drawn_out_laughter_reads_as_the_laugh(new):
    n, fails = run(gen_laughs(), new)
    assert not fails, (f"{len(fails)}/{n} differ", fails[:10])


@pytest.mark.parametrize("typed,plain,scene", FALSE_POSITIVES)
def test_emotional_typography_acts_exactly_as_its_plain_line(typed, plain, scene, new):
    a = signature(new(scene), plain)
    _close_last(new)
    b = signature(new(scene), typed)
    _close_last(new)
    assert not _diff(a, b), (typed, _diff(a, b), a["text"], b["text"])


def _close_last(new):
    for suf in ("", ".index", "-wal", "-shm", ".index-wal", ".index-shm"):
        try:
            os.remove(new.last + suf)
        except OSError:
            pass


def _main(argv):
    import tempfile
    from runtime import turn as TURN
    mp = pytest.MonkeyPatch()
    U.patch_clock(mp)
    mp.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    with tempfile.TemporaryDirectory() as d:
        new = _factory(U.build_bases(d, settings=tuple(SCENES)), d)
        for name, cases, must in (("deeds", gen_deeds(), None), ("not", gen_not(), ("ask", "no", "refused")), ("laughs", gen_laughs(), None)):
            n, fails = run(cases, new, must)
            print(f"{name}: {len(fails)}/{n} differ")
            for f in fails if "-v" in argv else fails[:15]:
                print("   ", f)
        bad = 0
        for typed, plain, scene in FALSE_POSITIVES:
            a = signature(new(scene), plain)
            b = signature(new(scene), typed)
            if _diff(a, b):
                bad += 1
                print("   FP", typed, _diff(a, b))
            elif "-v" in argv:
                print("   ok", a["verdict"], typed)
        print(f"false positives: {bad}/{len(FALSE_POSITIVES)} differ")
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(_main(sys.argv[1:]))
