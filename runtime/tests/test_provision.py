"""Goal-level crafting lines play out (owner, 2026-11-23): "I buy the materials I need and craft the item" buys what the
recipe lacks from someone here and makes the thing, in one scene, each step under its own rules (runtime/provision.py).

Before: the line was spoken aloud as words, "buy what I need to make a torch" bought a finished torch, "craft the item"
named nothing and "gather what I need" asked whether it was said or done."""
import pytest

from benchmarks.voy import world as W
from runtime import provision as P


def market(tmp_path, seed="soak-r2"):
    """A run standing in Enford Market: a stallholder (bread, herb, torch, rope) and nobody selling cloth or meat."""
    run = W.Run(str(tmp_path / "p.db"), seed, "tidal", now=W.Clock())
    run.say("go to " + next(p for p in run.places() if "Market" in p))
    assert "stallholder" in {e.get("role") for e in run.g.world().present()}
    return run


def inv(run):
    return dict(run.g.state["entities"][run.pc]["inventory"])


def new_kinds(run, seq0):
    return [e["kind"] for e in run.g.store.events(seq0 + 1)]


@pytest.mark.parametrize("line", ["I buy everything I need to brew some tea.", "I buy the ingredients and craft some tea",
                                  "buy what I need to brew some tea, then brew it", "I gather the ingredients for tea and brew it",
                                  "Let me get the supplies I need and brew some tea"])
def test_buying_the_makings_and_making_it_is_one_scene(tmp_path, line):
    run = market(tmp_path)
    before, seq0 = inv(run), run.g.state["seq"]
    r = run.say(line)
    kinds = new_kinds(run, seq0)
    assert r.kind == "turn", r.text
    assert "transfer" in kinds and kinds.count("roll") == 1, kinds               # paid for, then rolled as any craft
    assert inv(run)["copper"] < before["copper"] and "Not yet done" not in r.text, r.text


def test_what_is_already_in_the_pack_is_not_bought_again(tmp_path):
    run = market(tmp_path)
    run.say("buy 1 herb from the stallholder")
    seq0 = run.g.state["seq"]
    r = run.say("I gather the ingredients and brew some tea")
    kinds = new_kinds(run, seq0)
    assert r.kind == "turn" and kinds.count("roll") == 1, (r.text, kinds)
    assert not [e for e in run.g.store.events(seq0 + 1) if e["kind"] == "transfer" and e["payload"].get("itype") == "copper"]


@pytest.mark.parametrize("line,want", [("I buy the materials I need and make a torch", "To make a torch you need 1 cloth. Nobody here sells cloth; a merchant sells cloth."),
                                       ("I gather what I need and cook a stew", "To cook a stew you need 1 meat. Nobody here sells meat; a drover sells meat.")])
def test_a_material_nobody_here_sells_is_named_with_who_sells_it_and_nothing_is_bought(tmp_path, line, want):
    run = market(tmp_path)
    seq0 = run.g.state["seq"]
    r = run.say(line)
    assert r.kind == "clarify" and r.text == want, r.text
    assert run.g.state["seq"] == seq0


def test_the_item_is_the_thing_last_spoken_of_and_asked_for_when_there_is_none(tmp_path):
    run = market(tmp_path)
    r = run.say("I buy the materials needed and craft the item")
    assert r.kind == "clarify" and r.text == P.ASK
    run.say('ask the stallholder "Do you sell herbs? I mean to brew some tea."')
    seq0 = run.g.state["seq"]
    r = run.say("I buy the materials needed and craft the item")
    assert r.kind == "turn" and new_kinds(run, seq0).count("roll") == 1, r.text


@pytest.mark.parametrize("line", ["I buy some bread", "buy a torch", "I buy the goods", "I buy a torch and make a stew",
                                  "I gather my thoughts", "get the materials", "I buy rope to make a snare"])
def test_lines_that_are_not_goal_crafting_are_left_alone(tmp_path, line):
    run = market(tmp_path)
    assert P.expand(line, run.g.world(), []) is None, line
