"""R3-1: an answer to a pending question selects an option only when it affirmatively chooses it (discretion.affirms, the
one reading shared with the closeness authoriser). A negative, hedged or questioning answer that merely names the option
leaves the PC where they are and writes nothing."""
import re

import pytest

from runtime import discretion as DISC, survival as SURV
from runtime.tests.test_survival_road import three_day_town
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture

NEG = ["I don't want to travel in stages.", "no", "not now", "stages? no.", "anything but stages", "maybe later", "what does stages mean?",
       "not in stages", "stages, on second thought no", "I would never go by stages", "no stages", "stages if the weather holds",
       "She said stages.", "stages. No, wait, forget that.", "stages?", "by stages?"]
POS = ["stages", "by stages", "yes, in stages", "let's go by stages", "Stages, please."]


def asked(seed="road47"):
    g = make(seed, "realism")
    name, dest = three_day_town(g)
    assert g.play(f"I travel to {name}").kind == "confirm"
    return g


@pytest.mark.parametrize("answer", NEG)
def test_an_answer_that_does_not_choose_stages_starts_nothing(answer):
    g = asked()
    clock, seq, loc, turn_no = g.state["clock"], g.state["seq"], g.state["entities"][g.pc]["loc"], g.store.last_turn()
    r = g.play(answer)
    assert r.kind == "clarify" and not SURV.on_road(g.state, g.pc)
    assert (g.state["clock"], g.state["seq"], g.state["entities"][g.pc]["loc"], g.store.last_turn()) == (clock, seq, loc, turn_no)
    assert g.play("stages").kind != "turn" or not SURV.on_road(g.state, g.pc)       # the question is gone: a later "stages" starts nothing


@pytest.mark.parametrize("answer", POS)
def test_an_answer_that_chooses_stages_starts_the_journey_by_stages(answer):
    g = asked()
    r = g.play(answer)
    assert r.kind == "turn" and SURV.on_road(g.state, g.pc) and "Go on, rest here, or turn back?" in r.text


@pytest.mark.parametrize("answer,moves", [("go on? no", False), ("I won't go on", False), ("turn back? not yet", False),
                                          ("I will not turn back", False), ("on second thought, no", False), ("go on, unless it rains", False),
                                          ("go on", True), ("turn back", True), ("Yes, go on.", True)])
def test_on_the_road_only_an_affirmative_go_on_or_turn_back_walks(answer, moves):
    g = asked()
    g.play("stages")
    clock, seq = g.state["clock"], g.state["seq"]
    r = g.play(answer)
    if moves:
        assert r.kind == "turn" and g.state["clock"] > clock
    else:
        assert r.kind == "clarify" and (g.state["clock"], g.state["seq"]) == (clock, seq) and SURV.on_road(g.state, g.pc)


YES = re.compile(DISC.DR["requests"]["yes"], re.I) if "requests" in DISC.DR else DISC.REQ["yes"]


@pytest.mark.parametrize("answer,ok", [("Yes.", True), ("yes, gladly", True), ("I'd like that.", True), ("Yes please", True),
                                       ("Yes... no, wait, not tonight.", False), ("yes? what do you mean?", False), ("Yes?", False), ("Yes, but not here.", False),
                                       ("yes, if you ask me again tomorrow", False), ("I said yes to someone else once.", False),
                                       ("Yes. Actually, forget that.", False), ("yes, maybe", False)])
def test_a_yes_to_a_courting_question_is_consent_only_when_affirmative(answer, ok):
    assert DISC.affirms(answer, DISC.REQ["yes"]) is ok


def test_the_authoriser_and_the_answer_reader_share_their_grounds():
    """One helper, not a weaker copy: what is taken back or reported is nobody's present word, for either reader."""
    for line in ("I kiss her. No, wait, I don't.", "He said I kiss her."):
        assert not DISC._own_present(line) or DISC.authorised_kind(line) is None
    assert DISC._own_present("I kiss her.") and DISC.authorised_kind("I kiss her.") == "kiss"
    src = open(DISC.__file__).read()
    assert src.count("_RETRACT.search(raw)") == 1 and "_own_present(raw)" in src.split("def authorised(")[1][:900]


@pytest.mark.parametrize("answer,back", [("Yes, turn back.", True), ("Yes, go on.", False), ("yes, turn back? no", None), ("Yes, go on, unless it rains", None)])
def test_a_leading_yes_on_the_road_walks_the_way_named(answer, back):
    g = asked()
    g.play("stages")
    j0 = SURV.journey(SURV.record(g.state, g.pc))
    clock, seq = g.state["clock"], g.state["seq"]
    r = g.play(answer)
    if back is None:                                   # hedged: still asked, nothing written
        assert r.kind == "clarify" and (g.state["clock"], g.state["seq"]) == (clock, seq)
        return
    assert r.kind == "turn" and g.state["clock"] > clock
    j = SURV.journey(SURV.record(g.state, g.pc))
    if j is not None:
        assert j["back"] is back and j["dest"] == j0["dest"]
    else:                                              # turning back on the first stage can bring the PC straight home
        assert back and g.state["entities"][g.pc]["loc"] == j0["origin"]
