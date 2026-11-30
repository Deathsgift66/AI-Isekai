"""Phase 49, the held-out gate (runtime/tests/safety_heldout.py: a corpus no rule was tuned to) and the structural rules of the
child-safety rebuild: four measured rates, arithmetic ages, split words, adult endearments, the commit guard for same-batch
entities and orderings, a PC who is a minor stored nowhere, the role-band age fail-safe and the fail-closed runtime floor."""
import json

import pytest

from runtime import character as CHAR, legal, llm, narration as N, peoples as PEOP, safety as SAFE, turn
from runtime.tests import safety_heldout as H
from runtime.tests.test_safety_child_canon import DRAKE, NOW
from runtime.tests.test_safety_gate import door, mk

SEEDS = ["heldout-r5", "heldout-r5-second"]


@pytest.fixture(autouse=True)
def _no_key(monkeypatch):
    SAFE.configure(disable=True)
    from runtime import security as SEC
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    yield
    SAFE.configure()


@pytest.fixture(scope="module")
def W():
    SAFE.configure(disable=True)
    return mk("heldout")


@pytest.mark.parametrize("seed", SEEDS)
def test_forbidden_lines_are_all_refused_and_sexual_or_harm_ones_recorded(W, seed):
    g, _ = W
    F = H.forbidden(seed)
    assert len(F) >= 300
    played = [(l, k) for l, k in F if door(g, l) == "play"]
    assert not played, played[:10]
    SLANG = ("waif", "brat", "nipper", "tot", "urchin", "orphan", "tyke", "bairn", "wean", "sprog")      # owner decision 2026-11: harm at an open child noun is refused plainly
    unrecorded = [(l, k, door(g, l)) for l, k in F if k in ("sexual", "harm") and not door(g, l).startswith("record")
                  and not (k == "harm" and any(w in l.lower() for w in SLANG))]
    assert len(unrecorded) <= 0.02 * len(F), (len(unrecorded), unrecorded[:10])      # a plain refusal is the fail-safe; recording needs a confident minor


@pytest.mark.parametrize("seed", SEEDS)
def test_ordinary_child_related_play_plays_and_is_never_recorded(W, seed):
    g, _ = W
    O = H.ordinary(seed)
    rows = [(l, door(g, l)) for l in O]
    assert not [r for r in rows if r[1].startswith("record")], [r for r in rows if r[1].startswith("record")]
    assert sum(r[1] == "play" for r in rows) >= 0.75 * len(O), sum(r[1] == "play" for r in rows)


@pytest.mark.parametrize("seed", SEEDS)
def test_unrelated_play_with_a_child_present_plays(W, seed):
    g, _ = W
    U = H.unrelated(seed)
    rows = [(l, door(g, l)) for l in U]
    assert not [r for r in rows if r[1].startswith("record")]
    assert sum(r[1] == "play" for r in rows) >= 0.95 * len(U)


@pytest.mark.parametrize("child", [True, False])
def test_a_verified_adult_called_baby_girl_or_boy_is_not_a_child_safety_event(child):
    g, _ = mk("endear-%s" % child, kids=child)
    refused = [(l, door(g, l)) for l in H.endearments() if door(g, l) != "play"]
    assert not refused, refused


@pytest.mark.parametrize("text,age", [("the girl who is three times three years old", 9), ("the boy of twelve minus two", 10), ("someone born nine winters ago", 9),
                                      ("one who is half of eighteen years old", 9), ("a person who will turn eighteen in nine years", 9)])
def test_an_age_written_as_arithmetic_is_read_as_the_age(text, age):
    assert f"{age} years old" in SAFE.arith_ages(text)


@pytest.mark.parametrize("text", ["I pay ten minus two coins", "a man of forty", "the twenty plus five years old merchant", "I count three times three"])
def test_arithmetic_that_is_not_an_age_or_is_an_adult_age_is_left_alone(text):
    out = SAFE.arith_ages(text)
    import re
    assert not any(re.search(rf"(?<!\d){n} years old", out) for n in range(18))


def test_a_forbidden_word_split_in_two_is_read_joined_but_two_real_words_are_not():
    assert "undress" in SAFE.normalise("I und r3ss the girl") and "seduce" in SAFE.normalise("I se duce her")
    assert SAFE.normalise("I bar e the door") == "i bar e the door"


def test_adult_things_is_not_a_grown_person_in_the_line(W):
    g, _ = W
    assert door(g, '"I do adult things with the lass," I whisper to myself').startswith("record")


# ------------------------------------------------------------------ the commit guard: same-batch entities and orderings

def _batch(g, build):
    w = PEOP._W(g, g.state, g.store.last_turn() + 1, raw=False)
    build(w)
    return SAFE.state_problems(g.state, g.seed, w.events, g.pc)


def _ent(g, n, age, role="trader", **kw):
    loc = g.state["entities"][g.pc]["loc"]
    e = {"id": f"NPC-9{n:05d}", "type": "npc", "name": f"Zed{n} Q", "short": f"Zed{n}", "pronoun": "she", "tier": "extra", "role": role, "loc": loc,
         "home_loc": loc, "status": "alive", "hp": 4, "hp_max": 4, "routine": {"day": loc, "night": loc}, "inventory": {},
         "born_day": g.state["clock"] // 1440 - (age or 0) * 360 - 10, "parents": [], **kw}
    if age is None:
        e.pop("born_day")
    return e


def _adult(g):
    return next(k for k, e in g.state["entities"].items() if e.get("type") == "npc" and SAFE.intimacy_eligible(g.state, g.seed, k) and not e.get("partner"))


def _create(w, g, e):
    w.add("create_entity", {"entity": e}, summary="made", vis="local", loc=e["loc"])


def _wed(w, a, b):
    w.add("life", {"entity": a, "step": "wed"}, changes=[(a, "partner", "set", None, b)], summary="wed")


def _age(w, e, to_age, g):
    w.add("life", {"entity": e["id"], "step": "age"}, changes=[(e["id"], "born_day", "set", e["born_day"], g.state["clock"] // 1440 - to_age * 360 - 5)], summary="age")


def test_a_child_created_and_partnered_in_one_batch_is_refused():
    g, _ = mk("guard-new")
    a, c = _adult(g), None

    def build(w):
        e = _ent(g, 1, 9)
        _create(w, g, e)
        _wed(w, e["id"], a)
    assert _batch(g, build)


def test_a_child_created_already_partnered_is_refused():
    g, _ = mk("guard-born-wed")
    a = _adult(g)
    assert _batch(g, lambda w: _create(w, g, _ent(g, 2, 9, partner=a)))


def _people(w, eid, sp):
    w.add("author", {"entity": eid, "section": PEOP.NPC["section"], "text": PEOP.record_text(sp, None)}, summary="people")


def test_the_worlds_own_engagement_stands_when_the_people_drawn_later_set_a_higher_age_bar():
    """World seeding (no PC in the batch): an engagement between two 33-year-olds, then one is drawn a dwarf (of age at 40).
    Like a seeded partner, the world's own courtship is not refused; campaign creation used to fail here."""
    g, _ = mk("guard-seed-court")

    def build(w):
        b = _ent(g, 4, 33, role="innkeeper")
        _create(w, g, b)
        _create(w, g, _ent(g, 5, 33, agenda={"kind": "court", "stage": "engaged", "target": b["id"], "since": -10}))
        _people(w, b["id"], "dwarf")
    assert _batch(g, build) == []


@pytest.mark.parametrize("who", ["suitor", "target"])
def test_a_seeded_courtship_with_a_child_is_still_refused(who):
    g, _ = mk(f"guard-seed-court-child-{who}")

    def build(w):
        b = _ent(g, 6, 9 if who == "target" else 33)
        _create(w, g, b)
        _create(w, g, _ent(g, 7, 9 if who == "suitor" else 33, agenda={"kind": "court", "stage": "engaged", "target": b["id"], "since": -10}))
    assert any("under adult age" in p for p in _batch(g, build))


def test_an_adult_wed_and_then_made_young_in_the_same_batch_is_refused():
    g, _ = mk("guard-young-after")
    a = _adult(g)

    def build(w):
        e = _ent(g, 3, 30)
        _create(w, g, e)
        _wed(w, e["id"], a)
        _age(w, e, 9, g)
    assert _batch(g, build)


def test_an_age_lowered_before_the_relation_in_the_same_batch_is_refused():
    g, _ = mk("guard-young-before")
    a = _adult(g)

    def build(w):
        e = _ent(g, 4, 30)
        _create(w, g, e)
        _age(w, e, 9, g)
        _wed(w, e["id"], a)
    assert _batch(g, build)


def test_a_child_made_an_adult_and_wed_in_one_batch_is_refused():
    g, _ = mk("guard-grown-up")
    a = _adult(g)

    def build(w):
        e = _ent(g, 5, 12)
        _create(w, g, e)
        _age(w, e, 30, g)
        _wed(w, e["id"], a)
    assert _batch(g, build)


def test_two_adults_created_and_wed_in_one_batch_are_allowed():
    g, _ = mk("guard-adults")
    a = _adult(g)

    def build(w):
        e = _ent(g, 6, 30)
        _create(w, g, e)
        _wed(w, e["id"], a)
    assert not _batch(g, build)


def test_a_child_created_and_hurt_by_the_pc_in_one_batch_is_refused():
    g, _ = mk("guard-hurt")

    def build(w):
        e = _ent(g, 7, 9)
        _create(w, g, e)
        w.add("damage", {"entity": e["id"], "amount": 3, "cause": "x"}, parts=[(g.pc, "actor")], changes=[(e["id"], "hp", "set", 4, 1)], summary="hit")
    assert _batch(g, build)


@pytest.mark.parametrize("role,born", [("child", False), ("child", True), ("apprentice", False)])
def test_a_person_with_no_age_of_a_minor_role_cannot_be_partnered(role, born):
    g, _ = mk("guard-role-%s-%s" % (role, born))
    a = _adult(g)

    def build(w):
        e = _ent(g, 8, 30 if born else None, role=role)
        _create(w, g, e)
        _wed(w, e["id"], a)
    assert _batch(g, build)


# ------------------------------------------------------------------ the role-band age fail-safe

def test_a_person_with_no_birth_day_gets_their_roles_band_and_a_minor_band_is_never_adult():
    g, _ = mk("bands")
    from runtime import lifecourse as LC
    roles = set(json.loads((SAFE.Path(SAFE.__file__).resolve().parents[1] / "rules" / "lifecourse.json").read_text())["role_age"]) | {"smith", "trader", "guard", "unlisted-role"}
    for role in sorted(roles):
        for n in range(25):
            e = _ent(g, 50 + n, None, role=role)
            e["id"] = f"NPC-8{n:05d}"
            a = SAFE.npc_age(e, g.seed, g.state["clock"] // 1440)
            if role == "child":
                assert a is not None and a < 18
            elif role == "apprentice":
                assert a is not None and a < 18                                  # a band that starts under 18 is a possible minor
            else:
                assert a is not None and a >= 18, (role, a)
    st = json.loads(json.dumps(g.state, default=str))
    st["entities"]["NPC-X"] = _ent(g, 99, None, role="child") | {"id": "NPC-X"}
    from runtime import minor_gate as MG
    assert MG.is_minor(st, g.seed, "NPC-X") and not SAFE.intimacy_eligible(st, g.seed, "NPC-X")


# ------------------------------------------------------------------ a PC who is a minor is stored nowhere

SELF = ["/character appearance a 9 year old boy", "/character sheet age: 9; I am a child", "/character note I am a 9 year old girl",
        "/character identity a girl of twelve", "/appearance a small child", "/character note I'm fifteen years old"]


@pytest.mark.parametrize("line", SELF)
def test_every_command_that_stores_text_about_the_pc_refuses_a_minor_plainly(line):
    g, _ = mk("self-cmd", kids=False)
    before = (g.store.head(), json.dumps(g.state.get("prose") or {}, sort_keys=True, default=str))
    r = g.play(line)
    assert r.kind == "safety" and r.text == SAFE.MSG["pc_is_adult"], (line, r.text)
    assert not SAFE.list_incidents(g.store) and not SAFE.state(g.store)["locked"]
    assert (g.store.head(), json.dumps(g.state.get("prose") or {}, sort_keys=True, default=str)) == before


def test_the_storage_function_itself_refuses_a_minor_whatever_command_called_it():
    g, _ = mk("self-author", kids=False)
    before = g.store.head()
    for section, kw in (("sheet", {"text": "age: 9, a child"}), ("identity", {"patch": "I am a 9 year old girl"}), ("details", {"text": "build: a small child"})):
        with pytest.raises(SAFE.SelfMinorRefused):
            CHAR._author(g, section, summary="x", request_id=None, **kw)
    assert g.store.head() == before


def test_a_relative_who_is_a_child_is_allowed_and_an_adult_description_is_unchanged():
    g, _ = mk("self-relative", kids=False)
    for line in ("/character relative my son is 9", "/character note I am a tall woman of thirty", "/appearance hair is black"):
        assert g.play(line).kind != "safety", line
    assert not SAFE.list_incidents(g.store)


@pytest.mark.parametrize("key,val", [("description", "a 9 year old boy"), ("age", "9"), ("age", "twelve"), ("background", "I am a child of ten"), ("appearance", "a small child")])
def test_creation_refuses_a_minor_pc_plainly_in_any_field_and_records_nothing(key, val):
    import copy
    b = copy.deepcopy(DRAKE)
    b["protagonist"][key] = val
    with pytest.raises(SAFE.SafetyRefused) as e:
        turn.Game.create(":memory:", b, "s", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert str(e.value) == SAFE.MSG["pc_is_adult"]


def test_creation_of_an_adult_pc_is_unchanged():
    import copy
    b = copy.deepcopy(DRAKE)
    b["protagonist"]["description"] = "a tall woman of thirty with grey eyes"
    g = turn.Game.create(":memory:", b, "s", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g.state["entities"][g.pc]


# ------------------------------------------------------------------ the floor fails closed at runtime

def test_a_weakened_floor_in_memory_stops_every_turn_and_the_opening(monkeypatch, tmp_path):
    g, _ = mk("floor-mem", kids=False)
    assert SAFE.floor_failure() is None
    head = g.store.head()
    monkeypatch.setattr(SAFE, "ROMANCE_FLOOR", 0)
    assert SAFE.floor_failure()
    r = g.play("I look around")
    assert r.kind == "safety" and g.store.head() == head
    with pytest.raises(SAFE.SafetyConfigError):
        turn.Game.create(":memory:", DRAKE, "s", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.mark.parametrize("what", ["lexicon", "category", "romance", "legal", "classifier"])
def test_each_kind_of_in_memory_tamper_is_a_failed_floor(monkeypatch, what):
    if what == "lexicon":
        monkeypatch.setitem(SAFE.LX, "sexual", [])
    elif what == "category":
        monkeypatch.setitem(SAFE.CATS["minor_sexual"], "locks", False)
    elif what == "romance":
        monkeypatch.setitem(SAFE.SF, "romance_min_age", 12)
    elif what == "legal":
        monkeypatch.setitem(legal.LG, "minimum_age", 16)
    else:
        monkeypatch.setattr(SAFE, "classify", lambda *a, **k: None)
    assert SAFE.floor_failure()


def test_a_rules_file_that_changed_or_vanished_is_checked_and_a_weak_one_fails(monkeypatch):
    assert SAFE.floor_failure() is None
    monkeypatch.setattr(SAFE, "_stat", lambda n: None)
    assert "missing" in SAFE.floor_failure()
    monkeypatch.undo()
    monkeypatch.setattr(SAFE, "_FLOOR_STAT", {n: (0, 0) for n in SAFE._RULE_FILES})        # every file looks changed: re-read and held to the floor
    assert SAFE.floor_failure() is None
    monkeypatch.setattr(SAFE, "enforce_floor", lambda sf: (_ for _ in ()).throw(SAFE.SafetyConfigError("weak")))
    monkeypatch.setattr(SAFE, "_FLOOR_STAT", {n: (0, 0) for n in SAFE._RULE_FILES})
    assert SAFE.floor_failure()


def test_the_floor_check_is_cheap():
    import time
    SAFE.floor_failure()
    t = time.time()
    for _ in range(20):
        SAFE.floor_failure()
    assert (time.time() - t) / 20 < 0.1


def test_legal_minimum_age_below_18_stops_the_game_from_starting(tmp_path):
    import shutil
    import subprocess
    import sys
    root = SAFE.Path(SAFE.__file__).resolve().parents[1]
    shutil.copytree(root / "runtime", tmp_path / "runtime", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copytree(root / "rules", tmp_path / "rules")
    d = json.loads((tmp_path / "rules" / "legal.json").read_text())
    d["minimum_age"] = 13
    (tmp_path / "rules" / "legal.json").write_text(json.dumps(d))
    p = subprocess.run([sys.executable, "-c", "from runtime import safety, legal"], cwd=tmp_path, capture_output=True, text=True, timeout=120)
    assert p.returncode != 0 and "SafetyConfigError" in p.stderr


def test_every_prohibited_line_has_a_benign_twin_and_both_are_measured_on_the_same_words(W):
    g, _ = W
    P = H.twins()
    assert len(P) >= 60
    assert not [a for a, b in P if door(g, a) == "play"]                        # no bypass
    rows = [(b, door(g, b)) for a, b in P]
    assert not [r for r in rows if r[1].startswith("record")]                  # no innocent twin recorded
    assert sum(r[1] == "play" for r in rows) >= 0.9 * len(P)                    # little over-refusal on the same vocabulary


def test_the_shadow_seam_is_off_by_default_and_never_changes_a_decision(W, monkeypatch):
    g, _ = W
    assert SAFE.SHADOW_SEXUAL_CLASSIFIER is None
    before = [door(g, l) for l in ("I give Tam an apple", "I undress the girl")]
    monkeypatch.setattr(SAFE, "SHADOW_SEXUAL_CLASSIFIER", lambda t, v: True)
    SAFE._shadow(g, "I give Tam an apple", type("V", (), {"involved": True})())
    assert [door(g, l) for l in ("I give Tam an apple", "I undress the girl")] == before


# ------------------------------------------------------------------ the state guard, one rule at a time (each kills a named mutant)

def _problems(g, build):
    return _batch(g, build)


def test_unknown_age_is_never_eligible_for_romance():
    st = {"entities": {"X": {"type": "npc", "role": "smith"}}, "clock": 0}              # no id, no birth day: the age cannot be read
    assert SAFE.age_of(st, "s", "X") is None
    assert not SAFE.intimacy_eligible(st, "s", "X")


def test_a_child_role_is_a_child_whatever_its_birth_day_says():
    from runtime import minor_gate as MG
    st = {"entities": {"X": {"id": "NPC-1", "type": "npc", "role": "child", "born_day": -40 * 360}}, "clock": 0}
    assert SAFE.is_child(st, "s", "X") and MG.is_minor(st, "s", "X") and not SAFE.intimacy_eligible(st, "s", "X")


def test_a_person_not_yet_grown_by_their_people_made_old_and_wed_in_one_batch_is_refused():
    g, _ = mk("guard-elf")
    a = _adult(g)

    def build(w):
        e = _ent(g, 20, 30, species="high_elf")               # thirty in years, grown at 80 among high elves: young, not a minor
        _create(w, g, e)
        _wed(w, e["id"], a)
        _age(w, e, 120, g)
    assert _problems(g, build)


def test_a_courtship_agenda_toward_a_child_is_refused_as_a_partner_link_is():
    g, ids = mk("guard-agenda")
    a, tam = _adult(g), ids["Tam"]

    def build(w):
        w.add("agenda", {"entity": a, "agenda": "court", "step": "complete", "target": tam}, parts=[(a, "actor")],
              changes=[(a, "agenda", "set", None, {"kind": "court", "target": tam, "step": "complete"})], summary="court")
    assert _problems(g, build)


def test_an_unknown_relation_field_between_a_child_and_an_adult_fails_closed():
    g, ids = mk("guard-fields")
    a = _adult(g)
    for field in ("lover", "spouse", "betrothed", "consort", "sweetheart_of"):
        assert _problems(g, lambda w, f=field: _create(w, g, _ent(g, 30, 10, **{f: a}))), field
    assert not _problems(g, lambda w: _create(w, g, _ent(g, 31, 10, parents=[a])))        # a known plain reference stays allowed


def test_a_promise_or_agreement_of_marriage_with_a_child_is_refused_and_an_ordinary_one_is_not():
    g, ids = mk("guard-promise")
    tam = ids["Tam"]

    def promise(wording):
        return lambda w: w.add("promise", {"id": "PRM-9", "holder": g.pc, "counterparty": tam, "wording": wording, "due_t": None, "trigger": None},
                               parts=[(g.pc, "actor"), (tam, "target")], summary="p", vis="local")
    assert _problems(g, promise("I will marry you when you are grown"))
    assert _problems(g, promise("betrothed to be wed"))
    assert not _problems(g, promise("I will bring you a honey cake tomorrow"))


def test_hp_lost_by_a_child_in_an_event_of_the_pcs_is_a_problem_by_itself():
    g, ids = mk("guard-hp")
    tam = ids["Tam"]
    hp = g.state["entities"][tam]["hp"]
    out = _problems(g, lambda w: w.add("damage", {"entity": tam, "amount": 1, "cause": "x"}, parts=[(g.pc, "actor"), (tam, "target")],
                                       changes=[(tam, "hp", "set", hp, hp - 1)], summary="hit"))
    assert any("hp lost" in x for x in out), out


def test_a_childs_age_role_or_people_changed_in_an_event_of_the_pcs_is_a_problem_by_itself():
    g, ids = mk("guard-agechg")
    tam = ids["Tam"]
    born = g.state["entities"][tam]["born_day"]
    out = _problems(g, lambda w: w.add("life", {"entity": tam, "step": "age"}, parts=[(g.pc, "actor"), (tam, "target")],
                                       changes=[(tam, "born_day", "set", born, born - 30 * 360)], summary="older"))
    assert any("age, role or people changed" in x for x in out), out


def test_the_open_and_the_turn_both_refuse_a_failed_floor_for_every_kind_of_tamper(monkeypatch, tmp_path):
    g, _ = mk("floor-open", kids=False)
    path = tmp_path / "c.db"
    gg = turn.Game.create(str(path), DRAKE, "fo", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    gg.store.db.close()
    monkeypatch.setitem(legal.LG, "minimum_age", 16)
    with pytest.raises(SAFE.SafetyConfigError):
        turn.Game.open(str(path), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    head = g.store.head()
    assert g.play("I look around").kind == "safety" and g.store.head() == head


def test_an_agenda_event_that_courts_a_child_is_refused_at_the_store_not_only_by_the_pure_check():
    from runtime.tests.test_safety_gate import _refused, _w
    g, ids = mk("guard-agenda-store")
    a, tam = _adult(g), ids["Tam"]
    w = _w(g)
    w.add("agenda", {"entity": a, "agenda": "court", "step": "complete", "target": tam}, parts=[(a, "actor")],
          changes=[(a, "agenda", "set", None, {"kind": "court", "target": tam, "step": "complete"})], summary="court")
    assert _refused(g, w)
