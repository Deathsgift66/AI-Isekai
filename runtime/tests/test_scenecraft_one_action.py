"""Phase 50, idea 1 of the film research: one action, one focus per beat (docs/systems/50_scene_craft.md)."""
import dataclasses

import pytest

from runtime import llm, narration as N, prose as P, scenecraft as SC
from runtime.tests.scenecraft_util import event_digest, new_game, scenes, soak, switches


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setattr(SC, "STRICT", True)


CRAMMED = [
    ("The smith nods and the child runs off.", "The smith nods. The child runs off."),
    ("The innkeeper wipes a cup, and the beggar shifts on his stool.", "The innkeeper wipes a cup. The beggar shifts on his stool."),
    ("The scribe sands the page, while the crier clears his throat.", "The scribe sands the page. The crier clears his throat."),
    ("The innkeeper serves you an ale, and you drink it there.", "The innkeeper serves you an ale. You drink it there."),
    ("Rain drums on the roof, and the stallholder hauls a tarp over the bread.", "Rain drums on the roof. The stallholder hauls a tarp over the bread."),
]
LEFT_ALONE = [
    "The smith nods and hands over the horseshoe.",                    # one subject, two steps of one deed
    "The stall holds bread and cheese and rope.",                      # a list, not a second subject
    "The innkeeper says, \"Come in, and the fire is yours.\"",          # inside a quote
    "The scribe looks up and she smiles.",                              # a pronoun: the same person
    "Bread and cheese, salt and rope.",
    "The smith nods.",
    "Stew and spilled ale from the kitchen; low talk and the knock of cups on wood.",    # a list of sounds
    "You can see the smith hammer and the scribe write.",                              # a list of sights
    "The door closes; the room goes on as before.",                                    # a bare semicolon is not a join
]


@pytest.mark.parametrize("before,after", CRAMMED)
def test_a_sentence_with_two_actions_by_different_subjects_is_split(before, after):
    assert SC.split_cram(before) == after


@pytest.mark.parametrize("text", LEFT_ALONE)
def test_one_subject_lists_quotes_and_pronouns_are_left_alone(text):
    assert SC.split_cram(text) == text


def test_engine_sentences_with_two_actions_are_split_in_plain_and_fact():
    beats = [{"id": "b1", "kind": "consequence", "fact": "the search turns up nothing, and the crier watches the PC poking about with open suspicion",
              "plain": "The search turns up nothing, and the crier watches you poking about with open suspicion.", "mandatory": True}]
    assert SC.lint_beats(beats) == 2
    assert beats[0]["plain"] == "The search turns up nothing. The crier watches you poking about with open suspicion."
    assert beats[0]["fact"] == "the search turns up nothing. The crier watches the PC poking about with open suspicion"


def _beat(i, kind, **kw):
    return {"id": f"b{i}", "kind": kind, "fact": f"f{i}", "plain": f"p{i}.", "mandatory": True, **kw}


def test_past_the_cap_scenery_beats_become_optional_but_speech_and_stop_never():
    cap = SC.CFG["one_action"]["max_beats"]
    beats = [_beat(1, "change"), _beat(2, "npc", speaker="NPC-1"), _beat(3, "change"), _beat(4, "observe"), _beat(5, "change"),
             _beat(6, "change"), _beat(7, "change")]
    c = type("C", (), {"beats": beats, "stop": "b7"})()
    n = SC.cap_beats(c)
    assert n == len(beats) - cap
    assert beats[1]["mandatory"] and beats[6]["mandatory"]                   # the speaker and the stop beat
    assert sum(1 for b in beats if b["mandatory"]) == cap
    c2 = type("C", (), {"beats": [_beat(i, "change") for i in range(1, cap + 1)], "stop": f"b{cap}"})()
    assert SC.cap_beats(c2) == 0                                             # at the cap nothing changes


def _contract_with_two_people():
    g = new_game("oa1")
    g.play("go to the inn")
    g.play("look around")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    return g, c


def test_a_crammed_model_sentence_is_split_in_code_with_no_second_call():
    g, c = _contract_with_two_people()
    sheet = [r for r in c.refs if r["id"] in c.present]
    a, b = sheet[0]["epithet"], sheet[1]["epithet"]
    sentence = f"{a.capitalize()} wipes a cup and {b} shifts on a stool."
    text = f"[stop {c.stop}] {sentence}\n{N.STOP}"
    p = llm.ScriptedProvider(lambda req: text)
    r = N.narrate(dataclasses.replace(c, lane="express", beats=[dict(x) for x in c.beats[:1]], stop=c.beats[0]["id"]), p)
    assert len(p.calls) == 1 and len(r.responses) == 1                     # never a regeneration
    shown = " ".join(s.text for s in r.segments if s.source == "model")
    assert f"{a.capitalize()} wipes a cup. {b.capitalize()} shifts on a stool." in shown
    assert any(f.kind == "two_actions" and f.severity == "auto" for f in r.findings)


def test_the_split_never_adds_a_blocking_or_repair_finding_on_a_corpus():
    g, c = _contract_with_two_people()
    c = dataclasses.replace(c, lane="express")
    sheet = [r for r in c.refs if r["id"] in c.present]
    a, b = sheet[0]["epithet"], sheet[1]["epithet"]
    for form in ("{a} wipes a cup and {b} shifts on a stool.", "{a} looks up, while {b} turns away.", "{a} nods; {b} coughs."):
        s = form.format(a=a.capitalize(), b=b)
        segs = [P.Segment("stop", s, c.stop, source="model")]
        before = [f for f in N._validate(c, segs) if f.severity in ("block", "repair")]
        out, notes = SC.tidy(c, [P.Segment("stop", s, c.stop, source="model")])
        after = [f for f in N._validate(c, out) if f.severity in ("block", "repair")]
        assert len(after) <= len(before), (s, before, after)


def test_template_fallbacks_do_not_increase_on_the_scripted_corpora():
    rates = {}
    for on in (False, True):
        fb = model = 0
        for seed in ("oas1", "oas2", "oas3"):
            g, _ = soak(seed, 100, one_action=on)
            for _t, _x, m in scenes(g):
                if m.get("lane") not in (None, "reflex"):
                    model += 1
                    fb += m.get("path") == "template"
        rates[on] = fb / model
    assert rates[True] <= rates[False]


def test_canon_is_untouched_event_logs_identical_on_and_off():
    g1, _ = soak("oac", 60, one_action=True)
    g2, _ = soak("oac", 60, one_action=False)
    assert event_digest(g1) == event_digest(g2)


def test_switch_off_leaves_sentences_alone():
    with switches(one_action=False):
        g, c = _contract_with_two_people()
        sheet = [r for r in c.refs if r["id"] in c.present]
        a, b = sheet[0]["epithet"], sheet[1]["epithet"]
        s = f"{a.capitalize()} wipes a cup and {b} shifts on a stool."
        out, notes = SC.tidy(c, [P.Segment("stop", s, c.stop, source="model")])
        assert out[0].text == s and not notes
