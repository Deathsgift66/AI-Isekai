"""1. Who (owner direction 2026-12-02): who acts, who a deed is aimed at, who is spoken to, who is talked about, who hears.
runtime/who.py reads it from the line and the scene; turn._bind_who hands it to the mechanics. The cases are
benchmarks/who_eval (cases.json, written with the module; heldout.json, written without sight of it)."""
import json
from pathlib import Path

import pytest

from benchmarks.who_eval import run as EV
from runtime import who as WHO
from runtime.tests.test_survival_switch import _fast  # noqa: F401 - autouse fixture

HELD = json.loads((Path(EV.__file__).with_name("heldout.json")).read_text())["cases"]


@pytest.mark.parametrize("case", EV.DATA["cases"] + HELD, ids=lambda c: c["id"])
def test_who_reads_every_case(case):
    EV.MODE = "who"
    g, roles = EV.scene()
    for pre in case.get("prelude", []):
        g.play(pre)
    ok, why = EV.judge(case, EV.module_who(g, case["line"]), roles)
    assert ok, (case["line"], why)


ENGINE = ["role", "short_role", "dup_role_one", "pronoun_him", "self", "shout_at", "whisper_to", "third_person", "absent_known",
          "nonexistent", "ask_about",
          "pronoun_her",          # was held back: the widow was stored "he"; role pronouns are now fixed at creation (owner 2026-12-02)
          "possessive_target"]    # was held back: a typed theft asked first; it is now done (owner 2026-12-02: stop asking)


@pytest.mark.parametrize("cid", ENGINE)
def test_the_game_acts_on_the_right_person(cid):
    EV.MODE = "engine"
    case = next(c for c in EV.DATA["cases"] if c["id"] == cid)
    g, roles = EV.scene()
    for pre in case.get("prelude", []):
        g.play(pre)
    ok, why = EV.judge(case, EV.engine_who(g, case["line"]), roles)
    EV.MODE = "who"
    assert ok, (case["line"], why)


def test_a_whisper_is_heard_by_the_listener_alone_and_words_aloud_by_the_room():
    know = {k["id"]: k for k in EV.knowledge(verbose=False)}
    assert know["whispered"]["ok"] and know["said_aloud"]["ok"] and know["absent_never"]["ok"], know


def test_a_role_word_fixes_the_pronoun_whatever_the_draw():
    assert WHO.pronoun_of({"role": "widow", "pronoun": "he"}) == "she" and WHO.pronoun_of({"role": "fisherman", "pronoun": "she"}) == "he"
    assert WHO.pronoun_of({"role": "innkeeper", "pronoun": "they"}) == "they" and WHO.pronoun_of({"pronoun": "he"}) == "he"


def test_whispers_and_asides_are_hushed_and_read_as_tellings():
    assert WHO.hushed('I whisper to the innkeeper, "The noble is a thief."') and WHO.hushed("lean in and say it in her ear")
    assert not WHO.hushed('"I whisper sweet nothings," I say loudly')
    assert WHO.as_told("whisper to the innkeeper that the noble is a thief") == "tell the innkeeper that the noble is a thief"
    assert WHO.as_told('I whisper, "hi"') == 'I whisper, "hi"'
