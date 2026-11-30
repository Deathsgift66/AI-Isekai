"""Round 6, player agency: an indirect request or wish is words, never an executed purchase (CNV-05).

"I don't suppose you could spare a bite to eat." used to become an attempt that bought and ate a meal for 2 copper. A modal or
hedged second-person frame, or a wish, aimed at whoever is listening is a request: talk, or a clarification, and coin moves only
on an explicit buy or pay. Probes are hand-written player lines, never model output."""
from __future__ import annotations

import pytest

from runtime import intent as I, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import _no_limits  # noqa: F401  (autouse fixture)

REQUESTS = ["I don't suppose you could spare a bite to eat.", "Could you pass me the salt?", "You wouldn't have a room, would you?",
            "I'd love a hot meal.", "Would you happen to have any ale?", "Any chance of some bread?", "I could do with a drink.",
            "I'd like some supper, if you can.", "Would you mind fetching me a meal?", "I'm after a bed for the night."]
COMMANDS = ["buy bread", "I eat my bread", "pay the innkeeper 2 copper", "I'd like to go to the market", "I drink my ale",
            "I wait an hour", "I go to the market", "I eat at the inn", "look around"]


def game(seed="ir"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def innkeeper_scene(g):
    g.play('say "good morning" to the innkeeper')


def copper(g):
    return g.state["entities"][g.pc].get("inventory", {}).get("copper", 0)


def verb_of(g):
    return g.store.recent_scenes(1)[0]["meta"].get("intent", {}).get("verb")


@pytest.mark.parametrize("line", REQUESTS)
def test_request_frames_are_recognised(line):
    assert I.request_frame(line)


@pytest.mark.parametrize("line", COMMANDS)
def test_commands_are_not_request_frames(line):
    assert not I.request_frame(line)


@pytest.mark.parametrize("line", REQUESTS)
def test_request_is_talk_and_never_spends(line):
    g = game()
    innkeeper_scene(g)
    before = copper(g)
    r = g.play(line)
    assert verb_of(g) == "talk"
    assert copper(g) == before
    assert " bought from " not in r.text and "for 2 copper" not in r.text


def test_the_reported_line_buys_nothing():
    g = game()
    innkeeper_scene(g)
    before = copper(g)
    r = g.play("I don't suppose you could spare a bite to eat.")
    assert copper(g) == before and "bought" not in r.text


def test_explicit_pay_still_moves_coin():
    g = game("ir3")
    innkeeper_scene(g)
    before = copper(g)
    g.play("I pay the innkeeper 2 copper")
    assert copper(g) == before - 2


def test_explicit_buy_still_moves_coin_and_buys():
    g = game("ir4")
    innkeeper_scene(g)
    before = copper(g)
    g.play("buy a meal")
    assert verb_of(g) == "buy" and copper(g) == before - 2


def test_eating_what_you_carry_is_still_an_action():
    g = game("ir5")
    innkeeper_scene(g)
    g.play("I eat my bread")
    assert verb_of(g) == "attempt"
