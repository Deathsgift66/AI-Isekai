"""Phase 1 B3: harmless handling of what is in the room is the PC's own small act.

"I knock on the table.", "I pull a stool over to the window.", "I sit on a stool." all returned a roll, five minutes and
"The attempt is made and comes to little." Rule (rules/interpret.json phase1.handle): a whole line that touches, taps,
leans on, sits on, pulls a stool over, puts something back, sniffs, or holds up goods the seller keeps, ending in a scene
object, is read by the gesture executor: no dice, no time, nothing taken, spent or moved for good. A second act, a person,
a lock, a barricade or something the PC carries is read as before."""
import pytest

from runtime import intent as I
from runtime.tests.p1_util import at, nothing_done, p1_bases, play  # noqa: F401

HANDLE = [("inn", "I knock on the table."), ("inn", "I put my hand on the table."), ("inn", "I touch the wall."),
          ("inn", "I pull a stool over to the window."), ("inn", "I stack two stools together."),
          ("inn", "I tap the bar with my coin."), ("inn", "I put the mug back on the bar."), ("inn", "I give the stool a kick."),
          ("inn", "I run my hand along the bar."), ("inn", "I stand by the fire."), ("market", "I smell the herbs."), ("market", "I put the loaf back."),
          ("docks", "I dangle my hand in the water.")]


@pytest.mark.parametrize("setting,line", HANDLE)
def test_handling_a_scene_object_rolls_nothing_spends_nothing(setting, line, at):
    r = play(at(setting), line)
    assert r["kind"] == "turn" and nothing_done(r) and r["clock"] == 0, (line, r["kinds"], r["clock"])
    assert "comes to" not in r["text"] and "nothing that lasts" not in r["text"] and not r["pc_said"], r["text"]


def test_goods_held_up_are_the_sellers_until_paid_for(at):
    g = at("market")
    r = play(g, "I pick up a torch.")
    assert nothing_done(r) and "until you pay" in r["text"], r["text"]
    assert "torch" not in r["inv_now"]


def test_a_window_opened_to_look_out_shows_the_sky(at):
    g = at("inn")
    for line in ("I open the window carefully and look outside.", "I open the door and look out."):
        r = play(g, line)
        assert nothing_done(r) and r["clock"] == 0 and "swings open" in r["text"] and "comes to" not in r["text"], (line, r["text"])


@pytest.mark.parametrize("setting,line", [("inn", "I kneel."), ("inn", "I rub my eyes."), ("inn", "I take a stool and sit at the bar."),
                                          ("inn", "I pick up the stool and look under it."), ("inn", "I push the barrel against the door."),
                                          ("inn", "I pull the stool across the door."), ("inn", "I knock on the door."),
                                          ("inn", "I sit on the stool and wait an hour."), ("inn", "I touch the midwife."), ("inn", "I stand next to the midwife."),
                                          ("market", "I pick up a loaf of bread and run off."), ("inn", "I lift the stool over my head."),
                                          ("inn", "I pull the stool over to the window and say hello."), ("inn", "I sit on the stool, then leave the inn.")])
def test_what_is_more_than_handling_is_read_as_before(setting, line, at):
    assert I.handling(line, at(setting).scope(at(setting).world())) is None, line


def test_a_carried_thing_put_back_is_not_a_gesture(at):
    g = at("market")
    play(g, "I want to buy a loaf of bread.")
    play(g, "yes")
    assert g.state["entities"][g.pc]["inventory"].get("bread")
    sc = g.scope(g.world())
    assert I.handling("I put the bread back.", sc) is None and I.handling("I pick up the bread.", sc) is None
    assert I.handling("I put the mug back on the bar.", sc) is not None


def test_a_search_under_a_thing_still_rolls(at):
    g = at("inn")
    r = play(g, "I pick up the stool and look under it.")
    assert "roll" in r["kinds"], r["kinds"]


def test_sitting_stays_the_short_rest_it_was_and_never_rolls(at):
    for line in ("I sit on a stool.", "I plonk myself down on the settle.", "I park myself on a stool.", "I lie down on the settle.", "I perch on a stool."):
        r = play(at("inn"), line)
        assert r["kind"] == "turn" and "roll" not in r["kinds"] and r["clock"] == 10, (line, r["kinds"], r["clock"])
    r = play(at("inn"), "I sit on a stool and wait an hour.")
    assert r["clock"] >= 30, r["clock"]


def test_leaning_on_a_scene_object_is_the_players_own_attempt(at):
    """lead ruling: base test wins (test_creative_adversarial cc001 expects one roll for "I lean on the barrel."). Leaning is an attempt,
    not harmless handling; it stays subject to the effect rules, so nothing is made, found or moved by it."""
    r = play(at("inn"), "I lean against the bar.")
    assert r["kind"] == "turn" and "roll" in r["kinds"] and not (set(r["kinds"]) & {"transfer", "move", "damage", "discover", "create_entity", "alter"}), (r["kinds"], r["text"])
