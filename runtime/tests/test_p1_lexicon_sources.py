"""Phase 1 (interpretation), lexicon sources: the corrector's vocabulary comes from DECLARED sources only.

`intent.lexicon()` used to read every `rules/*.json`, so any new rules file silently changed typo correction and the
"understood" check (a magic file changed "I levitate with joy"; foreign word lists stopped non-English lines being
refused). The sources are now named in one place, `rules/lexicon.json` `sources`; an undeclared file contributes nothing."""
import json
import re
import shutil
from pathlib import Path

from runtime import intent as I

RULES = Path(__file__).resolve().parents[2] / "rules"
# the rules files of the base this was built on (integ-next f20cc33): each contributed every word, and still must
BASE_FILES = """account adaptation affect agency agendas autonomy calendar catchup character chronicle classes codex conditions
consequences continuity demography difficulty disciplines discretion economy effects efficiency emergence factions home interpret
language law legal lexicon lifecourse mechanics memory mystery narration opportunity origins outcomes pacing peoples personality
place presentation pricing progression psychology realiser recall referee relationships reliability rumor scale scenecraft
security social species speech speed survival things variety watch weakness world""".split()
ODD = {"zzgrobnik": ["levitatex", "quorblefy"], "verbs": {"typed": ["snarfle"], "untyped": ["wibblex"]}, "goods": ["flumph"]}


def _old_walk(d, out):
    if isinstance(d, dict):
        for k, v in d.items():
            _old_walk(k, out)
            _old_walk(v, out)
    elif isinstance(d, list):
        for v in d:
            _old_walk(v, out)
    elif isinstance(d, str):
        out.update(re.findall(r"[a-z]+(?:'[a-z]+)?", d.lower().replace("\\b", " ").replace("\\s", " ")))


def _old_words(names):
    """The vocabulary as the base built it (every file, interpret.json without `tidy`, no safety.json), over `names`."""
    out = set()
    for n in names:
        d = json.loads((RULES / f"{n}.json").read_text())
        if n == "interpret":
            d = {k: v for k, v in d.items() if k not in ("tidy", "phase1")}
        if n == "lexicon":
            d = {k: v for k, v in d.items() if k not in ("sources", "sources_note")}
        _old_walk(d, out)
    return out


def _copy(tmp_path):
    dst = tmp_path / "rules"
    shutil.copytree(RULES, dst)
    return dst


def test_every_base_file_is_declared_and_safety_is_not():
    declared = [s["file"] for s in json.loads((RULES / "lexicon.json").read_text())["sources"]]
    assert len(declared) == len(set(declared))
    assert {f"{n}.json" for n in BASE_FILES} <= set(declared)
    assert "safety.json" not in declared


def test_the_vocabulary_of_the_base_files_is_what_the_old_directory_walk_gave():
    base_only = [s for s in json.loads((RULES / "lexicon.json").read_text())["sources"] if s["file"][:-5] in BASE_FILES]
    got = set()
    for s in base_only:                                   # the declared reading of the base files, one by one
        d = json.loads((RULES / s["file"]).read_text())
        d = {k: v for k, v in d.items() if k not in s.get("except", [])}
        _old_walk(d, got)
    assert got == _old_words(BASE_FILES)
    assert got <= I.lexicon()


def test_an_undeclared_new_rules_file_contributes_nothing(tmp_path):
    rules = _copy(tmp_path)
    before = I.source_words(rules)
    (rules / "zz_magic.json").write_text(json.dumps(ODD))
    (rules / "aa_first.json").write_text(json.dumps({"words": ["levitate", "snarfle", "thank", "sit"]}))
    after = I.source_words(rules)
    assert after == before
    assert not {"zzgrobnik", "levitatex", "snarfle", "flumph", "quorblefy"} & after


def test_a_declared_file_contributes_only_the_paths_it_names(tmp_path):
    rules = _copy(tmp_path)
    before = I.source_words(rules)
    (rules / "zz_magic.json").write_text(json.dumps(ODD))
    lex = json.loads((rules / "lexicon.json").read_text())
    lex["sources"].append({"file": "zz_magic.json", "paths": ["verbs.typed", "goods", "no.such.path"]})
    (rules / "lexicon.json").write_text(json.dumps(lex))
    after = I.source_words(rules)
    assert after - before == {"snarfle", "flumph"}
    lex["sources"][-1] = {"file": "zz_magic.json", "except": ["verbs"]}
    (rules / "lexicon.json").write_text(json.dumps(lex))
    assert I.source_words(rules) - before == {"zzgrobnik", "levitatex", "quorblefy", "flumph"}


def test_no_reading_changes_when_a_file_is_added(tmp_path, monkeypatch):
    """The words a new file would have made 'known' stay unknown, so the same lines are corrected or refused as before."""
    lines = ["I goe to the vollcano", "I levitatex with joy", "I snarfle the flumph", "i serch the crate", "I wate an hour"]
    want = [(I.fix_typos(x), I.known_share(x)) for x in lines]
    rules = _copy(tmp_path)
    (rules / "zz_magic.json").write_text(json.dumps(ODD))
    monkeypatch.setattr(I, "_LEX", set())
    monkeypatch.setattr(I, "lexicon", lambda: I._LEX or I._LEX.update(I.source_words(rules) | {w.lower() for w in __import__(
        "runtime.contracts", fromlist=["IR"]).IR["tidy"]["words"]} | set(__import__("runtime.prose", fromlist=["IRREGULAR"]).IRREGULAR)
        | set(__import__("runtime.prose", fromlist=["IRREGULAR"]).IRREGULAR.values())) or I._LEX)
    assert [(I.fix_typos(x), I.known_share(x)) for x in lines] == want
    assert not I.known_word("levitatex") and not I.known_word("snarfle") and I.known_word("volcano")


def test_the_live_vocabulary_is_the_declared_one():
    assert I.source_words(RULES) <= I.lexicon()
    assert not I.known_word("zzgrobnik")
