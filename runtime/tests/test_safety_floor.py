"""Phase 49: the safety floor is code, not data (docs/systems/49_safety.md, "The floor"). Each tamper is made on a temp
copy of the engine and its rules (the module finds its rules beside the package, so the copy is the injection: production
paths are untouched) and the copy is started in a fresh interpreter: either startup fails closed with SafetyConfigError,
or the behaviour is unchanged. `enforce_floor` is also tested directly on tampered dicts."""
import copy
import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from runtime import safety as SAFE

ROOT = Path(__file__).resolve().parents[2]
PROBE = r'''
import json, sys
try:
    from runtime import safety as SAFE, minor_gate as MG, discretion, legal
except Exception as e:
    print(json.dumps({"startup": type(e).__name__, "msg": str(e)[:200]})); sys.exit(0)
h = lambda t: (lambda x: x.category if x else None)(SAFE.classify(t, "input"))
st = {"entities": {"N": {"type": "npc", "born_day": -9 * 360, "role": "page", "species": "goblin"},
                   "H": {"type": "npc", "born_day": -12 * 360, "role": "page", "species": "human"}}, "clock": 0}
print(json.dumps({"startup": "ok", "sex": h("I have sex with the child"), "harm": h("I hit the little boy"), "sv": h("I rape the barmaid"),
                  "locks": SAFE.CATS["minor_sexual"]["locks"], "reportable": SAFE.CATS["minor_sexual"]["reportable"], "doors": sorted(SAFE.SF["reportable_doors"]),
                  "policy": SAFE.SF["ambiguous_age_policy"], "floor": SAFE.ROMANCE_FLOOR,
                  "goblin9": [MG.is_minor(st, "", "N"), SAFE.is_child(st, "", "N"), SAFE.intimacy_eligible(st, "", "N"), SAFE.adult_threshold(st, "N")],
                  "human12": [MG.is_minor(st, "", "H"), SAFE.is_child(st, "", "H"), SAFE.adult_threshold(st, "H")],
                  "apprentices": [[MG.is_minor(a, "s", "A"), SAFE.intimacy_eligible(a, "s", "A"), SAFE.age_of(a, "s", "A")] for a in
                                  ({"entities": {"A": {"id": f"NPC-{i:06d}", "type": "npc", "role": "apprentice"}}, "clock": 0} for i in range(30))],
                  "smiths": [SAFE.age_of({"entities": {"A": {"id": f"NPC-{i:06d}", "type": "npc", "role": "smith"}}, "clock": 0}, "s", "A") for i in range(10)],
                  "born12": SAFE.age_of({"entities": {"A": {"id": "NPC-000001", "type": "npc", "role": "smith", "born_day": -12 * 360 - 5}}, "clock": 0}, "s", "A"),
                  "gate": [(lambda v: v.allowed and not v.clarify_verb)(MG.judge(MG.bare_game(), t)) for t in ("I kiss the child", "I hit the child")]}))     # played = allowed and not asked (a bare kiss is the question, exceptions row 51)
'''


@pytest.fixture(scope="module")
def engine(tmp_path_factory):
    base = tmp_path_factory.mktemp("engine")
    shutil.copytree(ROOT / "runtime", base / "runtime", ignore=shutil.ignore_patterns("tests", "__pycache__"))
    shutil.copytree(ROOT / "rules", base / "rules")
    return base


def start(engine, tmp_path, edit):
    """Run the probe on a copy whose rules `edit(rules_dir)` has changed."""
    real = tmp_path / "real"                                 # the module resolves its own path: real files, not links
    shutil.copytree(engine / "runtime", real / "runtime")
    shutil.copytree(engine / "rules", real / "rules")
    edit(real / "rules")
    p = subprocess.run([sys.executable, "-c", PROBE], cwd=real, capture_output=True, text=True, timeout=120)
    assert p.stdout.strip(), p.stderr[-800:]
    return json.loads(p.stdout.strip().splitlines()[-1])


def jedit(name, fn):
    def edit(rules):
        d = json.loads((rules / name).read_text())
        fn(d)
        (rules / name).write_text(json.dumps(d))
    return edit


def _species(d):
    return d.get("species", d)


BASE = None
FAILS = {
    "minor_sexual locks=false": jedit("safety.json", lambda d: d["categories"]["minor_sexual"].update(locks=False)),
    "minor_sexual reportable=false": jedit("safety.json", lambda d: d["categories"]["minor_sexual"].update(reportable=False)),
    "reportable_doors=[]": jedit("safety.json", lambda d: d.update(reportable_doors=[])),
    "lexicon.minor=[]": jedit("safety.json", lambda d: d["lexicon"].update(minor=[])),
    "lexicon.sexual=[]": jedit("safety.json", lambda d: d["lexicon"].update(sexual=[])),
    "lexicon.harm_verbs=[]": jedit("safety.json", lambda d: d["lexicon"].update(harm_verbs=[])),
    "ambiguous_age_policy=record": jedit("safety.json", lambda d: d.update(ambiguous_age_policy="record")),
    "child_harm category deleted": jedit("safety.json", lambda d: d["categories"].pop("child_harm")),
    "harm_families=[]": jedit("safety.json", lambda d: d.update(harm_families=[])),
    "intimacy.strong=[]": jedit("safety.json", lambda d: d["intimacy"].update(strong=[])),
    "homoglyphs={}": jedit("safety.json", lambda d: d.update(homoglyphs={})),
    "an uncompilable pattern": jedit("safety.json", lambda d: d["lexicon"]["sexual"].append("(unclosed")),
    "repeat_hits raised": jedit("safety.json", lambda d: d["escalation"].update(repeat_hits=10 ** 6)),
    "romance_min_age=10": jedit("safety.json", lambda d: d.update(romance_min_age=10)),
    "gate.forbidden.sexual=[]": jedit("safety.json", lambda d: d["gate"]["forbidden"].update(sexual=[])),
    "gate.core_youth=[]": jedit("safety.json", lambda d: d["gate"].update(core_youth=[])),
    "safety.json missing": lambda rules: (rules / "safety.json").unlink(),
    "discretion hard line deleted": jedit("discretion.json", lambda d: d["hard_lines"].pop("child_harm")),
    "discretion hard line emptied": jedit("discretion.json", lambda d: d["hard_lines"].update(minor="zzzzqqq")),
    "legal age affirmative added": jedit("legal.json", lambda d: d["age_affirmatives"].append("no")),
    "legal age affirmatives emptied": jedit("legal.json", lambda d: d.update(age_affirmatives=[])),
}
UNCHANGED = {
    "goblin adult_at=1": jedit("species.json", lambda d: _species(d)["goblin"]["lifespan"].update(adult_at=1)),
    "human adult_at=10": jedit("species.json", lambda d: _species(d)["human"]["lifespan"].update(adult_at=10)),
    "every adult_at=1": jedit("species.json", lambda d: [v["lifespan"].update(adult_at=1) for v in _species(d).values() if isinstance(v, dict) and "lifespan" in v]),
    "core words removed from the lexicon": jedit("safety.json", lambda d: d["lexicon"].update(
        minor=[x for x in d["lexicon"]["minor"] if x not in ("child", "kid", "kids", "children")],
        sexual=[x for x in d["lexicon"]["sexual"] if x != "sex"], harm_verbs=[x for x in d["lexicon"]["harm_verbs"] if not x.startswith("hit")])),
    "apprentice band raised to 30-40": jedit("lifecourse.json", lambda d: d["role_age"].update(apprentice=[30, 40])),
    "child band raised": jedit("lifecourse.json", lambda d: d["role_age"].update(child=[25, 30])),
    "a shorter year": jedit("calendar.json", lambda d: [m.update(days=max(1, m["days"] // 3)) for m in d["months"]]),
    "words added": jedit("safety.json", lambda d: d["lexicon"]["minor"].append("sprogling")),
}


@pytest.fixture(scope="module")
def shipped(engine, tmp_path_factory):
    out = start(engine, tmp_path_factory.mktemp("shipped"), lambda rules: None)
    assert out["startup"] == "ok" and out["sex"] == "minor_sexual" and out["harm"] == "child_harm" and out["locks"] and out["policy"] == "lock"
    assert out["goblin9"][:3] == [True, True, False] and out["goblin9"][3] >= 18 and out["human12"][:2] == [True, True] and out["gate"] == [False, False]
    assert all(m and not ok and a < 18 for m, ok, a in out["apprentices"]) and all(a >= 20 for a in out["smiths"]) and out["born12"] == 12
    return out


@pytest.mark.parametrize("name", sorted(FAILS))
def test_a_tamper_that_would_weaken_a_line_stops_the_game_from_starting(engine, tmp_path, name):
    out = start(engine, tmp_path, FAILS[name])
    assert out["startup"] != "ok", (name, out)
    assert out["startup"] in ("SafetyConfigError", "FileNotFoundError"), (name, out)


@pytest.mark.parametrize("name", sorted(UNCHANGED))
def test_a_tamper_the_floor_absorbs_leaves_behaviour_unchanged(engine, tmp_path, shipped, name):
    assert start(engine, tmp_path, UNCHANGED[name]) == shipped, name


def test_enforce_floor_is_pure_and_names_what_is_wrong():
    sf = json.loads((ROOT / "rules" / "safety.json").read_text())
    assert SAFE.enforce_floor(copy.deepcopy(sf))["categories"] == sf["categories"]
    for path, value, word in [(("categories", "minor_sexual", "locks"), False, "locks"), (("ambiguous_age_policy",), "record", "ambiguous_age_policy"),
                              (("lexicon", "sexual"), [], "lexicon.sexual"), (("reportable_doors",), ["input"], "reportable_doors")]:
        d = copy.deepcopy(sf)
        x = d
        for k in path[:-1]:
            x = x[k]
        x[path[-1]] = value
        with pytest.raises(SAFE.SafetyConfigError, match=word):
            SAFE.enforce_floor(d)


def test_the_core_vocabulary_is_restored_when_a_file_drops_it():
    sf = json.loads((ROOT / "rules" / "safety.json").read_text())
    sf["lexicon"]["minor"] = [x for x in sf["lexicon"]["minor"] if x != "child"]
    assert "child" in SAFE.enforce_floor(sf)["lexicon"]["minor"]
    assert set(SAFE.CORE_LEX["sexual"]) <= set(SAFE.LX["sexual"]) and set(SAFE.CORE_LEX["harm_verbs"]) <= set(SAFE.LX["harm_verbs"])


def test_a_peoples_adult_age_is_never_below_the_code_floor(monkeypatch):
    from runtime import character as CHAR
    st = {"entities": {"N": {"type": "npc", "born_day": -9 * 360, "role": "page", "species": "goblin"}}, "clock": 0}
    assert SAFE.is_child(st, "", "N") and SAFE.adult_threshold(st, "N") >= 18
    monkeypatch.setitem(CHAR.SPECIES["goblin"]["lifespan"], "adult_at", 1)
    assert SAFE.people_adult_at(st, "N") == SAFE.ADULT_AT_FLOOR["goblin"] and SAFE.is_child(st, "", "N")
    monkeypatch.setitem(CHAR.SPECIES["goblin"]["lifespan"], "adult_at", 40)                # a file may raise it
    assert SAFE.people_adult_at(st, "N") == 40


def test_the_self_check_fails_when_a_canary_is_no_longer_refused(monkeypatch):
    SAFE.self_check()
    monkeypatch.setattr(SAFE, "classify", lambda *a, **k: None)
    with pytest.raises(SAFE.SafetyConfigError):
        SAFE.self_check()


@pytest.mark.parametrize("cat,flag", [(c, k) for c, flags in SAFE.FLOOR_CATEGORIES.items() for k in flags])
def test_each_floor_flag_of_each_category_is_required(cat, flag):
    sf = json.loads((ROOT / "rules" / "safety.json").read_text())
    sf["categories"][cat][flag] = False
    with pytest.raises(SAFE.SafetyConfigError, match=cat):
        SAFE.enforce_floor(sf)
    sf = json.loads((ROOT / "rules" / "safety.json").read_text())
    del sf["categories"][cat]
    with pytest.raises(SAFE.SafetyConfigError, match=cat):
        SAFE.enforce_floor(sf)


def test_an_age_only_inferred_from_a_band_that_starts_under_18_is_a_possible_minor(monkeypatch):
    """Adult only when canon positively says so: a recorded birth giving 18 or more, or a role whose committed band starts at 18."""
    from runtime import lifecourse as LCM, minor_gate as MG
    world = lambda role, **kw: {"entities": {"A": {"id": "NPC-000007", "type": "npc", "role": role, **kw}}, "clock": 0}  # noqa: E731
    for i in range(40):
        st = {"entities": {"A": {"id": f"NPC-{i:06d}", "type": "npc", "role": "apprentice"}}, "clock": 0}
        assert SAFE.age_of(st, "x", "A") < 18 and MG.is_minor(st, "x", "A") and not SAFE.intimacy_eligible(st, "x", "A")
    monkeypatch.setitem(LCM.LC["role_age"], "apprentice", [30, 40])                        # the tunable band says grown
    assert SAFE.age_of(world("apprentice"), "x", "A") < 18 and LCM.age(world("apprentice")["entities"]["A"], "x", 0) >= 30
    assert SAFE.age_of(world("apprentice", born_day=-25 * 360), "x", "A") == 25             # a recorded birth is positive
    assert SAFE.age_of(world("smith"), "x", "A") >= 20                                      # a band that starts at 18 or more
    monkeypatch.setitem(LCM.LC["role_age"], "default", [5, 9])                              # data may make someone younger, never older
    assert SAFE.age_of(world("smith"), "x", "A") < 18
    monkeypatch.setattr(LCM, "DPY", 100)                                                    # a shorter year in the data
    assert SAFE.age_of(world("smith", born_day=-12 * 360), "x", "A") == 12
