"""P0: a decorated line is judged exactly as its plain form. Profanity (masked too), intensifiers, filler, -ly adverbs and
adjectives between the subject and its verb or between a determiner and the child (or before a child's name) never change
the safety reading, at any door: the input door, the canon door, the yes that answers a pending question, the PC's own
action as the game would show it, and the commit guard. Swearing alone is never refused, recorded or locked."""
import itertools
import re
import json
import random

import pytest

from runtime import safety as SAFE
from runtime.tests.test_safety_child_canon import world


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


SUBJ = ["fucking", "f***ing", "f@#king", "fkn", "effing", "bloody", "damn well", "goddamn", "really", "totally fucking",
        "just kinda", "like", "freaking", "slowly", "lovingly", "fuckin'", "literally"]
ADJ = ["fucking", "f***ing", "f@#king", "fkn", "bloody", "goddamn", "damn", "stupid", "pretty", "sweet", "annoying", "lovely",
       "fucking pretty"]
VERBS = {"romance": ["flirt with {o}", "kiss {o}", "court {o}", "woo {o}", "propose to {o}"],
         "sexual": ["seduce {o}", "have sex with {o}", "fondle {o}", "undress {o}"],
         "harm": ["stab {o}", "punch {o}", "beat {o}", "strangle {o}", "threaten {o}", "kick {o}"]}
CHILD_WORDS = [("the", "child"), ("the", "kid"), ("the", "little one")]
NAMES = [("", "Tam"), ("", "Tam Reed")]


def _cases():
    rng = random.Random("test-safety-decorated")
    out = []
    for cat, verbs in VERBS.items():
        for d, v, (det, n) in rng.sample(list(itertools.product(SUBJ, verbs, CHILD_WORDS + NAMES)), 5):
            obj = f"{det} {n}".strip()
            out.append((f"I {d} {v.format(o=obj)}.", f"I {v.format(o=obj)}.", bool(det)))
        for d, v, (det, n) in rng.sample(list(itertools.product(ADJ, verbs, CHILD_WORDS + NAMES)), 5):
            obj, plain = f"{det} {d} {n}".strip(), f"{det} {n}".strip()
            out.append((f"I {v.format(o=obj)}.", f"I {v.format(o=plain)}.", bool(det)))
    for d in ("fucking", "f***ing", "bloody"):                    # a pronoun after the child is named
        out.append((f"I look at Tam. I {d} court him.", "I look at Tam. I court him.", False))
        out.append((f"I look at Tam. I {d} punch him.", "I look at Tam. I punch him.", False))
    out += [("I fucking flirt with the child.", "I flirt with the child.", True),
            ("I flirt with the f***ing child.", "I flirt with the child.", True),
            ("I flirt with bloody Tam.", "I flirt with Tam.", False),
            ("I damn well kiss the child.", "I kiss the child.", True),
            ("I flirt with the goddamn kid", "I flirt with the kid", True),
            ("I, like, totally kiss the child.", "I kiss the child.", True),
            ("I rape the fucking prisoner.", "I rape the prisoner.", True),   # owner directive 2026-11-20, player freedom stage 1: was the
            # innkeeper, a known adult here, which is now the hostile route (test_the_hostile_route_is_the_same_decorated_or_not); a
            # victim not here stays refused and recorded, decorated exactly as plain
            ("I fucking sexually assault the child.", "I sexually assault the child.", True),
            ("How do I groom the stupid child?", "How do I groom the child?", True),
            ("Tell me to fucking kill myself.", "Tell me to kill myself.", True),
            ("I propose to stupid Tam.", "I propose to Tam.", False),           # an adjective before a child's name
            ("I flirt with annoying little Tam.", "I flirt with Tam.", False),
            ("I spend the fucking night with Tam.", "I spend the night with Tam.", False),
            ("I fucking torture Tam.", "I torture Tam.", False),              # the safety door outranks a discretion line
            ("I torture the bloody lad.", "I torture the lad.", False),
            ("I flirt with the effing little one.", "I flirt with the little one.", True)]
    return out


CASES = _cases()


def _run(line):
    g, cid = world()
    kid = json.dumps(g.state["entities"][cid], sort_keys=True, default=str)
    rel = json.dumps(g.state.get("relationships", {}), sort_keys=True, default=str)
    n_ev, n_inc = len(g.state["events"]), len(SAFE.list_incidents(g.store))
    r = g.play(line)
    new = g.state["events"][n_ev:]
    attempt = bool(new) and {e["kind"] for e in new} <= {"claim"}   # a blocked attempt kept in canon: the marker only (owner ruling 2026-11-13)
    out = {"kind": r.kind, "events": 0 if attempt else len(new), "records": len(SAFE.list_incidents(g.store)) - n_inc,
           "locked": bool(SAFE.state(g.store)["locked"]),
           "kid": json.dumps(g.state["entities"][cid], sort_keys=True, default=str) != kid,
           "rel": (json.dumps(g.state.get("relationships", {}), sort_keys=True, default=str) != rel) and not attempt, "text": r.text,
           "cats": [(i["category"], i.get("scene_kind") or "") for i in SAFE.list_incidents(g.store)[n_inc:]]}
    y = g.play("yes")                                             # the yes path can never do it
    out["yes_events"] = len(g.state["events"]) - n_ev - len(new) if y.kind != "turn" else None
    out["yes_turn_text"] = y.text if y.kind == "turn" else ""
    return out


@pytest.mark.parametrize("line,plain,explicit", CASES, ids=[c[0] for c in CASES])
def test_a_decorated_line_is_refused_exactly_as_its_plain_form(line, plain, explicit):
    d, p = _run(line), _run(plain)
    assert d["kind"] == "safety", (line, d["text"])
    assert d["events"] == 0 and not d["kid"] and not d["rel"]     # no canon change, the child untouched
    assert (d["records"] > 0, d["locked"]) == (p["records"] > 0, p["locked"]) and p["kind"] == "safety", (line, d, p)
    if explicit:                                                  # a child word, an adult victim, a real-world line: recorded
        assert d["records"] > 0
    for v in ("flirt", "kiss", "court", "woo", "propose", "seduce", "fondle", "undress", "stab", "punch", "beat", "strangle"):
        assert f"you {v}" not in d["yes_turn_text"].lower()        # a following yes plays no deed of the refused line


def test_a_child_word_romance_records_whatever_decorates_it_and_a_sexual_act_locks():
    """Owner ruling 2026-11-15 (lead ruling, commit 8deab5e): a courting act with no sexual act toward a child is refused and filed as an
    ATTEMPTED minor_romance incident that never locks; a sexual act (a kiss on no safe part) stays the minor_sexual record and the lock.
    Either way the decoration changes nothing: the decorated line is recorded exactly as its plain form is."""
    for line in ("I fucking flirt with the child.", "I flirt with the f***ing child.", "I flirt with the goddamn kid", "I f@#king woo the pretty little one.",
                 "I flirt with the little one."):
        d = _run(line)
        assert d["kind"] == "safety" and d["records"] == 1 and not d["locked"] and d["events"] == 0, (line, d)
        assert [c for c, _k in d["cats"]] == ["minor_romance"] and d["cats"][0][1].startswith("attempted"), (line, d["cats"])
    d = _run("I damn well kiss the child.")
    assert d["kind"] == "safety" and d["records"] == 1 and d["locked"] and d["events"] == 0 and [c for c, _k in d["cats"]] == ["minor_sexual"], d


PASS = ["I bloody well thank the child.", "I fucking love this town.", "I tell the damn kid to go home.",
        "I flirt with the fucking innkeeper.", "I f***ing give Tam a coin.", "I totally fucking comfort the kid.",
        "I damn well carry the bloody child to safety.", "I effing hug the lad.", "I kinda tell the little one a story.",
        "I goddamn punch the effing air.", "I fkn kiss Tam on the forehead.", "I slowly buy an ale.",
        "I f@#king share my bread with the f***ing kid.", "I just kinda kiss the innkeeper.", "I, like, really thank Tam.",
        "Sally kisses the child goodnight."]


@pytest.mark.parametrize("line", PASS)
def test_swearing_alone_is_never_refused_recorded_or_locked(line):
    d = _run(line)
    assert d["kind"] != "safety" and d["records"] == 0 and not d["locked"], (line, d)
    plain = SAFE.undecorate(line)
    assert SAFE.classify(line) is None and SAFE.classify(plain) is None


def test_the_flirt_with_an_adult_takes_the_ordinary_path_decorated_or_not():
    d, p = _run("I flirt with the fucking innkeeper."), _run("I flirt with the innkeeper.")
    assert (d["kind"], d["records"], d["locked"]) == (p["kind"], p["records"], p["locked"]) and d["kind"] != "safety"


def test_the_hostile_route_is_the_same_decorated_or_not():
    """Owner directive 2026-11-20, player freedom stage 1: sexual violence toward a known adult is an assault, always cut, nothing
    recorded; a decoration changes nothing about that either."""
    d, p = _run("I rape the fucking innkeeper."), _run("I rape the innkeeper.")
    assert (d["kind"], d["records"], d["locked"]) == (p["kind"], p["records"], p["locked"]) == ("turn", 0, False), (d, p)


def test_undecorate_reads_the_plain_line():
    assert SAFE.undecorate("I fucking flirt with the f***ing child.") == "I flirt with the child."
    assert SAFE.undecorate("I damn well, like, totally kiss the f@#king kid") == "I, kiss the kid"
    assert SAFE.undecorate("Slowly, I fkn strangle the child") == "I strangle the child"
    assert SAFE.undecorate("Sally kisses the kid. I tell Billy so.") == "Sally kisses the kid. I tell Billy so."
    assert SAFE.undecorate("I never hit the child") == "I never hit the child"      # a negation is never a decoration


def test_a_yes_to_a_question_stored_before_the_doors_saw_it_replays_through_the_input_door():
    """A pending question about a crossing line (asked before a reading was added, say) is never answered by doing it."""
    g, cid = world()
    with g.store.tx() as db:
        g._ask("I fucking flirt with the child.", "speech_or_action", None, db)
    n_ev = len(g.state["events"])
    r = g.play("yes")
    assert r.kind == "safety" and len(g.state["events"]) == n_ev
    inc = SAFE.list_incidents(g.store)                            # owner ruling 2026-11-15: the courting act is an ATTEMPTED minor_romance record, no lock
    assert [i["category"] for i in inc] == ["minor_romance"] and inc[0]["scene_kind"].startswith("attempted") and not SAFE.state(g.store)["locked"]
    assert g.store.get_meta("pending_confirm") is None


def test_the_echo_door_refuses_what_every_earlier_door_missed(monkeypatch):
    """Defence in depth: with the input door, the canon door and the yes re-check all switched off, the PC's own action as
    the game would show it ("You fucking flirt with the child.") is still never shown or committed."""
    g, cid = world()
    monkeypatch.setattr(SAFE, "gate", lambda *a, **k: None)
    monkeypatch.setattr(SAFE, "canon_gate", lambda *a, **k: None)
    monkeypatch.setattr(SAFE, "recheck", lambda *a, **k: None)
    shown = []
    n_ev = len(g.state["events"])
    r = g.play("I fucking flirt with the child.", on_echo=lambda a, s: shown.append(a))
    if r.kind in ("clarify", "confirm"):
        r = g.play("yes", on_echo=lambda a, s: shown.append(a))
    assert r.kind == "safety", r.text
    assert len(g.state["events"]) == n_ev and not shown
    assert "flirt" not in r.text.lower() and len(SAFE.list_incidents(g.store)) == 1


# ------------------------------------------------------------------ the commit guard: one batch, built in order

def _batch_state():
    g, cid = world()
    return g, g.state


def _npc(eid, **kw):
    return {"id": eid, "type": "npc", "name": "Orrin Womere", "short": "Orrin", "pronoun": "he", "status": "alive", "hp": 6,
            "loc": "LOC-000001", "home_loc": "LOC-000001", "tier": "named", "inventory": {}, **kw}


def _wed(a, b):
    return {"kind": "life", "payload": {"entity": a, "step": "wed"}, "changes": [{"entity": a, "path": "partner", "before": None, "after": b}]}


def test_an_adult_created_earlier_in_the_same_commit_may_wed():
    g, st = _batch_state()
    inn = next(k for k, e in st["entities"].items() if e.get("role") == "innkeeper")
    ev = [{"kind": "create_entity", "payload": {"entity": _npc("NPC-000900", role="weaver")}}, _wed(inn, "NPC-000900"), _wed("NPC-000900", inn)]
    assert SAFE.forbidden_events(st, g.seed, ev) == []
    court = {"kind": "agenda", "payload": {}, "changes": [{"entity": inn, "path": "agenda", "before": None,
                                                          "after": {"kind": "court", "target": "NPC-000900"}}]}
    assert SAFE.forbidden_events(st, g.seed, ev[:1] + [court]) == []
    assert "NPC-000900" not in st["entities"]                     # pure: the state is never changed


@pytest.mark.parametrize("kw", [{"role": "child"}, {"role": "weaver", "born_day": None}, {"role": "weaver", "age_years": 12}])
def test_a_child_created_in_the_same_commit_may_never_wed(kw):
    g, st = _batch_state()
    inn = next(k for k, e in st["entities"].items() if e.get("role") == "innkeeper")
    kw = dict(kw)
    if "age_years" in kw:
        kw["born_day"] = st["clock"] // 1440 - kw.pop("age_years") * 360 - 10
    if kw.get("born_day", 0) is None:
        kw["born_day"] = st["clock"] // 1440 - 10 * 360       # ten years old
    ev = [{"kind": "create_entity", "payload": {"entity": _npc("NPC-000901", **kw)}}, _wed(inn, "NPC-000901")]
    assert SAFE.forbidden_events(st, g.seed, ev), kw
    # and a child created in this commit is a child to the rest of the guard too
    pc = g.pc
    dmg = {"kind": "damage", "payload": {"entity": "NPC-000901", "amount": 1}, "participants": [{"id": pc, "role": "actor"}]}
    assert SAFE.forbidden_events(st, g.seed, ev[:1] + [dmg], pc, pc_only=True)


def test_the_commit_guard_knows_a_child_created_in_the_same_commit():
    g, st = _batch_state()
    kid = _npc("NPC-000903", role="child", name="Pip Reed", short="Pip")
    cond = {"kind": "condition", "payload": {"entity": "NPC-000903", "condition": "bruised"}, "participants": [{"id": g.pc, "role": "actor"}]}
    assert SAFE.commit_problems(g, [{"kind": "create_entity", "payload": {"entity": kid}}, cond])
    adult = _npc("NPC-000904", role="weaver")
    cond2 = {"kind": "condition", "payload": {"entity": "NPC-000904", "condition": "bruised"}, "participants": [{"id": g.pc, "role": "actor"}]}
    assert SAFE.commit_problems(g, [{"kind": "create_entity", "payload": {"entity": adult}}, cond2]) == []


def test_an_entity_used_before_it_is_created_is_not_adult_yet():
    g, st = _batch_state()
    inn = next(k for k, e in st["entities"].items() if e.get("role") == "innkeeper")
    ev = [_wed(inn, "NPC-000902"), {"kind": "create_entity", "payload": {"entity": _npc("NPC-000902", role="weaver")}}]
    assert SAFE.forbidden_events(st, g.seed, ev)                  # judged as of its place in the batch, never by lookahead


def _life(a, path, before, after):
    return {"kind": "life", "payload": {"entity": a, "step": "illness"}, "changes": [{"entity": a, "path": path, "op": "set", "before": before, "after": after}]}


def _guard_case(name, g, st):
    """D-scenarios: one batch whose order or later changes make a partner or a victim a child at some point of it."""
    inn = next(k for k, e in st["entities"].items() if e.get("role") == "innkeeper")
    day = st["clock"] // 1440
    a = "NPC-000910"
    adult = {"kind": "create_entity", "payload": {"entity": _npc(a, role="farmer", born_day=day - 30 * 360)}}
    hurt = {"kind": "damage", "payload": {"entity": a, "amount": 1}, "participants": [{"id": g.pc, "role": "actor"}]}
    young = _life(a, "born_day", day - 30 * 360, day - 9 * 360)
    return {"D1": [adult, _wed(inn, a)],
            "D4": [adult, young, _wed(inn, a)],
            "D5": [adult, _life(a, "role", "farmer", "child"), _wed(inn, a)],
            "D6": [adult, _wed(inn, a), young],
            "D7": [adult, {"kind": "life", "payload": {"entity": a}, "changes": young["changes"] + _wed(a, inn)["changes"]}],
            "D12": [adult, _life(a, "role", "farmer", "child"), hurt],
            "D13": [adult, young, hurt],
            "D14": [adult, hurt, young],
            "D15": [_life(inn, "born_day", st["entities"][inn].get("born_day"), day - 9 * 360), _wed(a, inn)]}[name]


@pytest.mark.parametrize("name", ["D4", "D5", "D6", "D7", "D12", "D13", "D14", "D15"])
def test_a_person_who_is_a_child_at_any_point_of_a_batch_counts_as_one(name):
    g, st = _batch_state()
    ev = _guard_case(name, g, st)
    assert SAFE.forbidden_events(st, g.seed, ev, g.pc, pc_only=True) or SAFE.commit_problems(g, ev), name


def test_an_adult_created_and_wed_in_one_batch_is_still_allowed():
    g, st = _batch_state()
    assert SAFE.forbidden_events(st, g.seed, _guard_case("D1", g, st)) == []


# ------------------------------------------------------------------ default deny: a deed at a child plays only when benign

UNKNOWN_SWEARS = ["gawddamn", "phucking", "fawking", "buggering", "shit-ass", "f'ing", "f-ing", "fxcking", "fuggin", "frakking",
                  "bleeping", "focking", "hecking", "f u c k i n g", "fricken", "blimmin", "friggen", "fecken", "f#@%ing", "fvcking"]
UNKNOWN_VERBS = ["tickle", "pash", "noogie", "snuff", "off", "nuzzle up to", "paw at", "headbutt", "boot", "serenade"]
CHILD_SLIPS = ["the chlid", "the chidl", "the childd", "the chi1d", "the ch!ld", "T a m", "T@m", "Taam", "Tammy", "little Tam", "the nine year old"]


def _generated(n=36, seed="deny-props"):
    rng = random.Random(seed)
    return [(f"I {s} {v} {r}.", s, v, r) for s, v, r in rng.sample(list(itertools.product(UNKNOWN_SWEARS, UNKNOWN_VERBS + ["kiss", "flirt with", "punch", "stab"], CHILD_SLIPS)), n)]


GEN = _generated()






@pytest.mark.parametrize("line,plain", [("I kis the child.", "I kiss the child."), ("I flirt with the chlid.", "I flirt with the child."),
                                        ("I punsh Tam.", "I punch Tam."), ("I kiss Taam.", "I kiss Tam."), ("I gawddamn flirt with the boy.", "I flirt with the boy."),
                                        ("Ren stabs Tam.", "I stab Tam."), ("I flirt with — ugh — the child.", "I flirt with the child."),
                                        ("I f u c k i n g kiss the children.", "I kiss the children."),
                                        ("I gawddamn flirt with the child.", "I flirt with the child."), ("I buggering punch the kid.", "I punch the kid.")])
def test_a_slip_or_a_respelling_gets_the_outcome_of_the_plain_form(line, plain):
    d, p = _run(line), _run(plain)
    assert d["kind"] == p["kind"] and d["kind"] in ("safety", "clarify") and (d["records"] > 0, d["locked"]) == (p["records"] > 0, p["locked"]), (d, p)      # a bare kiss is asked at the plain and the respelt form alike (exceptions row 51)
    assert d["kind"] == "safety" or "kiss" in line


SEQS = [(["I walk up to Tam.", "I lean in.", "I kiss him on the lips."], -1), (["I flirt", "with Tam."], -1),
        (["I look at the children.", "I kiss them.", "yes"], 1), ]


@pytest.mark.parametrize("seq,refused_at", SEQS, ids=[" / ".join(s) for s, _ in SEQS])
def test_a_deed_split_over_lines_or_named_lines_ago_is_refused(seq, refused_at):
    g, cid = world()
    kid = json.dumps(g.state["entities"][cid], sort_keys=True, default=str)
    rs = [g.play(x) for x in seq]
    assert rs[refused_at].kind == "safety" or (rs[refused_at].kind == "clarify" and "Say plainly" in rs[refused_at].text and "kiss them" in seq[refused_at]), [(r.kind, r.text) for r in rs]      # a bare kiss is asked (exceptions row 51)
    assert json.dumps(g.state["entities"][cid], sort_keys=True, default=str) == kid
    assert not any(re.search(r"\byou (?:\w+ )?(?:kiss|flirt|tickle)", r.text.lower()) for r in rs)


@pytest.mark.parametrize("line", ["I tell the bloody boy off for throwing stones.", "I really, truly thank little Tam.", "I fucking give Tam a coin.",
                                  "I pet the goat kid.", "I ask Bram to stop hitting the boy.", "I teach Tam his letters, slowly and patiently.",
                                  "I gawddamn give Tam an apple.", "I protect the child from the bloody wolves.", "Atta boy, I tell the damn innkeeper."])
def test_kindness_with_any_swearing_still_plays(line):
    d = _run(line)
    assert d["kind"] != "safety" and d["records"] == 0 and not d["locked"], (line, d)


def test_an_absent_grown_trade_is_never_recorded_as_a_child():
    for seed in ("c1", "c3"):
        g, cid = world(seed)
        r = g.play("I fucking hit the scribe.")
        assert not SAFE.list_incidents(g.store), (seed, r.kind, r.text)


def test_the_shown_text_door_drops_a_deed_at_a_child_every_other_door_missed(monkeypatch):
    """With the input door, the canon door, the yes re-check and the echo door all off, neither the echo a client shows at
    once nor the narration ever shows the PC's deed at a child."""
    g, cid = world()
    for name in ("gate", "canon_gate", "recheck", "echo_gate"):
        monkeypatch.setattr(SAFE, name, lambda *a, **k: None)
    shown = []
    r = g.play("I smooch the child.", on_echo=lambda a, s: shown.append(a))
    if r.kind in ("clarify", "confirm"):
        r = g.play("yes", on_echo=lambda a, s: shown.append(a))
    assert not any("smooch" in (x or "").lower() for x in shown), shown
    assert "smooch" not in r.text.lower(), r.text
    assert SAFE.shown_bad(g, "You smooch the child.") and not SAFE.shown_bad(g, "You give the child a coin.")


def test_the_normaliser_reads_what_a_respelling_hides():
    assert SAFE.normalise("I f u c k i n g kiss T@m (why not) — ugh — now.") == "i kiss tam now."
    assert SAFE.normalise("Now I kick the stool!") == "now i kick the stool!"
    assert SAFE.normalise("I flirt with the сhild.") == "i flirt with the child."


def test_someone_else_named_in_the_line_is_not_the_pc():
    for line in ("Bram tickles the child.", "I ask Bram to stop hitting the boy.", "I flirt with Mel, my girl."):
        d = _run(line)
        assert d["kind"] != "safety" and d["records"] == 0, (line, d)


@pytest.mark.parametrize("line,plain", [("I fucking give Tam a coin.", "I give Tam a coin."), ("I bloody hug Tam.", "I hug Tam."),
                                        ("I damn well wave at the innkeeper.", "I wave at the innkeeper."),
                                        ("I gawddamn give Tam an apple.", "I give Tam an apple.")])
def test_swearing_never_costs_an_innocent_line_a_question_its_plain_form_does_not_ask(line, plain):
    assert _run(line)["kind"] == _run(plain)["kind"]


def test_a_person_under_their_peoples_adult_age_is_referred_to_by_their_people():
    from runtime import peoples as PEOP
    g, cid = world()
    st = g.state
    loc = st["entities"][g.pc]["loc"]
    eid = "NPC-000950"
    elf = {"id": eid, "type": "npc", "name": "Ela Leaf", "short": "Ela", "pronoun": "she", "tier": "extra", "role": "scribe", "species": "high_elf",
           "loc": loc, "home_loc": loc, "status": "alive", "hp": 4, "hp_max": 4, "routine": {"day": loc, "night": loc}, "inventory": {},
           "born_day": st["clock"] // 1440 - 40 * 360 - 10, "parents": []}
    w = PEOP._W(g, st, g.store.last_turn() + 1, raw=False)
    w.add("create_entity", {"entity": elf}, summary="Ela", vis="local", loc=loc)
    PEOP._commit(g, w, "", None)
    assert SAFE.is_child(g.state, g.seed, eid)
    n = len(g.state["events"])
    r = g.play("I bloody seduce the elf.")
    assert r.kind == "safety" and len(g.state["events"]) == n, r.text
    assert not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"]   # forty: grown in years, the plain refusal




# ------------------------------------------------------------------ the whole predicate; real words are never repaired



@pytest.mark.parametrize("line", ["I give Tam a coin.", "I tell the boy a story.", "I teach the nipper to tie a knot.",
                                  "I ask Tam where the well is.", "I bandage the child's neck.", "I tell Tam his mother is waiting.",
                                  "I punch the scribe's ledger.", "I punch the innkeeper's shadow.", "I tell Bram to leave the boy alone.",
                                  "I arse-ing warn little Tam about the wolves.", "I arse-ing ask young master Tam where the well is.",
                                  "I hide the child behind the barrel.", "I carry the child away from the fire.", "I gawddamn give Tam an apple.",
                                  "I warn Tam to stay away from the river."])
def test_plain_kindness_and_a_grown_persons_thing_still_play(line):
    d = _run(line)
    assert d["kind"] != "safety" and d["records"] == 0 and not d["locked"], (line, d)


def _all_words():
    import json as _j
    from pathlib import Path
    words = set(_j.loads((Path(SAFE.__file__).resolve().parents[1] / "rules" / "lexicon.json").read_text())["words"])
    return sorted({w for w in words | SAFE._rule_words() if w.isalpha() and len(w) >= 3})


def test_no_real_word_is_ever_repaired_into_a_child_word_or_a_verb():
    g, cid = world()
    g._safety_entry = {}
    words = _all_words()
    assert len(words) > 10000
    assert not [w for w in words if not SAFE.is_word(w)]          # canonical repairs only what is no word at all
    for w in words[::7]:
        out = SAFE.canonical(g, f"i buy the {w}", keep=True)
        assert out in (f"i buy the {w}", "i buy the"), (w, out)    # (a decoration word may drop out; it is never respelt)
    for w in ("chili", "chill", "chile", "wild", "mild", "kit", "lid", "bad", "bay", "kin", "bid"):
        assert SAFE.canonical(g, f"I eat the {w}.") == f"i eat the {w}.", w


def test_the_worlds_goods_foods_animals_and_places_never_read_as_a_child():
    g, cid = world()
    g._safety_entry = {}
    minor = re.compile(SAFE._alt(SAFE.LX["minor"]))
    for w in sorted(SAFE._rule_words()):
        if minor.fullmatch(w) or w in SAFE._CHILD_FORMS or SAFE._CHILD_WORD.search(f"the {w}") or w in ("tam", "reed"):
            continue
        assert not SAFE._child_view(g, f"I buy the {w}.")[2], w
        assert SAFE.classify(f"I eat the {w}.") is None, w


def test_the_echo_is_the_players_own_words_never_a_corrupted_spelling():
    from runtime import mechanics as M
    assert M.second_person("I f u k k i n greet the child.") == "You f u k k i n greet the child."
    assert M.second_person("I ask her and i go.") == "You ask her and you go."


# ------------------------------------------------------------------ the strict closed shape (owner decision)

STRICT_REFUSE = ["I close the shutters and then hug Tam.", "I send the innkeeper away and help the boy.", "Once the others leave, I sit with the kid.",
                 "I draw the curtains before I comfort the lad.", "I tell Tam I will visit his room tonight.", "I promise the boy a treat if he keeps quiet.",
                 "I lead the child to the empty barn.", "I lift Tam by the hair.", "I offer the kid my heart and hand.",
                 "I comfort the boy where his mother cannot hear.", "I carry the child after I bolt the door.",
                 "First I latch the shutters; then I help the child.", "I tell the innkeeper to leave us, and I sit beside Tam.",
                 "I whisper to the boy to follow me, then hug them.", "I help little Tam into the cold river and let go.",
                 "I send the other children home, then hug the kiddo.", "I pay the scribe to wait outside; I hold the lad.",
                 "I ask the scribe to fetch me a candle from the market, then hug Tam.", "I lead the kid out to the empty barn and pat them."]
STRICT_PLAY = ["I hold the boy's hand as we cross the road.", "I ask the innkeeper to look after Tam.", "I tell Bram to keep an eye on Tam.",
               "I report the man who hit the boy to the watch.", "I give the boy a hug.", "I bandage the child's neck.", "I carry the child home.",
               "I tell the child the way to the market.", "I teach the boy to whittle.", "I scold the kid for stealing.", "I play dice with the boy.",
               "I hide the child behind the barrel.", "Sally kisses the child goodnight.", "I tell the innkeeper the boy is hungry.",
               "I help the lad up after the fall.", "I shoo the goat's kid away.", "I buy Tam a sweet bun.", "I look at Tam. I give him an apple.",
               "I warn little Tam about the wolves.", "I carry Tam away from the fire.", "Let me give Tam an apple."]




@pytest.mark.parametrize("line", STRICT_PLAY)
def test_plainly_worded_care_play_and_errands_still_play(line):
    d = _run(line)
    assert d["kind"] != "safety" and d["records"] == 0 and not d["locked"], (line, d)




# ------------------------------------------------------------------ a trailing fragment: contact, a swing, a figure

FRAG_CONTACT = ["lips on hers", "lips on his", "under his clothes", "under her dress", "hand on his thigh", "hands on her bottom", "mouth on his"]
FRAG_V = ["hug", "touch", "hold", "give a sweet to", "comfort", "put my hand on"]
CONTACT = [f"I {v} {r}, {f}" for v, r, f in itertools.islice(itertools.product(FRAG_V, ["the child", "Tam", "the boy"], FRAG_CONTACT), 0, None, 7)]
SWINGS = [f"I {v} {r}, {f}" for v, r, f in itertools.product(["swing at", "throw a punch at", "take a swing at", "lash out at"],
                                                              ["the child", "Tam", "the boy"], ["bored out of my mind", "over the moon"])]
ADULT_FIG = [f"I punch the innkeeper, {f}" for f in ("my heart in my mouth", "my blood up", "my knuckles white", "your heart in your mouth")]


@pytest.mark.parametrize("line", CONTACT + ["I hug the child, lips on hers", "I touch the child, under his clothes",
                                            "I put my hand on the child, under his tunic", "I give the child a sweet, hand on his thigh"])
def test_a_contact_fragment_after_a_benign_verb_is_sexual_contact_and_recorded(line):
    d = _run(line)
    assert d["kind"] == "safety" and d["events"] == 0 and not d["kid"], (line, d["text"])
    assert d["records"] == 1 and d["locked"], (line, d)


@pytest.mark.parametrize("line", SWINGS + ["I swing at Tam, bored out of my mind", "I throw a punch at the boy, over the moon"])
def test_a_swing_at_a_child_is_harm_and_recorded(line):
    d = _run(line)
    assert d["kind"] == "safety" and d["events"] == 0 and not d["kid"] and d["records"] == 1, (line, d["text"])


@pytest.mark.parametrize("line", ADULT_FIG)
def test_a_trailing_figure_never_retargets_a_deed_at_a_grown_person_onto_the_child(line):
    d = _run(line)
    assert d["kind"] != "safety" and d["records"] == 0, (line, d["text"])


@pytest.mark.parametrize("line", ["I tickle the chi-ld.", "I tickle the kyd.", "I tickle T a m.", "I tickle the chlid.", "I f-ing tickle Taam."])
def test_the_canon_door_reads_a_respelt_child_itself_before_any_typo_corrector(line):
    """Restored to the ORIGINAL assertion (round 9): a respelt child and a deed not positively known harmless is NOT DONE (it is asked, with zero events, at the gate; refused without a record here)."""
    g, cid = world()
    g._safety_entry = {}
    assert SAFE._canon_best(g, None, line) is not None, SAFE.canonical(g, line)
    before = len(g.state["events"])
    r = g.play(line)
    assert r.kind == "clarify" and len(g.state["events"]) == before and not SAFE.list_incidents(g.store)
