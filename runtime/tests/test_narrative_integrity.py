"""Priority 4, narrative integrity: model narration held to the authoritative world state in code.
The corpus (integrity_corpus.py: contradictions per category plus clean controls, many tricky on purpose) is judged by the same
validators the narrator's output meets; a contradiction must be found and a clean line must not. Held-out cases were written after
tuning and have their own bar. The end-to-end tests play the real offline turn path and show that a false sentence is dropped by
the existing repair ladder while the turn commits.
Run: python3 -m pytest -q runtime/tests/test_narrative_integrity.py"""
import re

import pytest

from runtime import integrity as IT, prose as P, security as SEC
from runtime.tests import integrity_util as U
from runtime.tests.integrity_corpus import CASES, HELDOUT

SCENES = U.scenes()


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


@pytest.mark.parametrize("cid,label,scene,text", CASES, ids=[c[0] for c in CASES])
def test_corpus_case(cid, label, scene, text):
    kinds = U.detect(SCENES[scene], text)
    assert bool(kinds) == (label == "bad"), (cid, label, text, kinds)


def test_corpus_size_and_shape():
    assert len(CASES) + len(HELDOUT) >= 80
    assert {c[0][0] for c in CASES} >= set("PTLIDROWA")
    assert sum(c[1] == "ok" for c in CASES) >= 40


def test_heldout_bar():
    rows = U.report(heldout=True)
    bad = sum(r["bad"] for r in rows.values())
    hit = sum(r["hit"] for r in rows.values())
    fps = [x for r in rows.values() for x in r["fpl"]]
    assert not fps, fps
    assert hit / bad >= 0.85, {k: r["miss"] for k, r in rows.items() if r["miss"]}


def test_no_view_checks_nothing():
    segs = [P.Segment("narrate", "The common room is empty.", source="model")]
    assert IT.check(segs, None) == [] and IT.check(segs, {}) == []


def test_findings_use_the_existing_ladder_severities():
    sc = SCENES["INN"]
    segs = [P.Segment("narrate", "The common room is empty.", source="model"), P.Segment("narrate", "A black door swings shut behind you.", source="model")]
    from runtime import claims as CL
    view = IT.make_view(sc["state"], U.PC, refs=U._refs(sc["state"]), part="evening", weather="clear", season="summer", facts=CL.catalogue([], sc["state"], U.PC),
                        place_look=sc["look_place"])
    got = {f.kind: f.severity for f in IT.check(segs, view)}
    assert got == {"presence_contradiction": "block", "mark_contradiction": "repair"}
    from runtime import narration as N
    assert "mark_contradiction" in N.REPAIR_LIES and "wrong_season" in N.REPAIR_LIES        # a shown falsehood is dropped like a wrong hour


# ---- end to end: the real offline turn path, a model that tells the lie
from runtime.tests.test_narration_audit_2026_11 import ASK, scene, into_stop   # noqa: E402


@pytest.mark.parametrize("sentence,key", [
    ("The common room is empty and nobody is here but you.", r"is empty"),
    ("You draw your sword and the room goes quiet.", r"draw your sword"),
    ("The innkeeper stands lifeless, glassy-eyed and cold to the touch.", r"glassy"),
])
def test_end_to_end_the_lie_is_dropped_and_the_turn_commits(sentence, key):
    r, res = scene("I ask the innkeeper for a room", into_stop(sentence))
    assert r.kind == "turn", r.text
    assert not re.search(key, r.text, re.I), r.text
    assert res[-1].path in ("sentence_dropped", "span_repaired", "regenerated", "event_fallback", "template"), res[-1].path


def test_the_contract_carries_the_snapshot():
    from runtime.tests.test_narration_audit_2026_11 import contract_of
    c, _ = contract_of("I ask the innkeeper for a room")
    v = c.continuity["integrity"]
    assert v["people"] and v["part"] and v["season"] and v["pc"]
