"""Story review, November 2026: four defects in what a new player is given to make a story from.

Each test fails on the code before its fix and passes after. Offline, scripted provider, seed "alpha" of the example brief.
"""
import copy
import itertools
import time
from pathlib import Path

import pytest

from runtime import codex as CDX
from runtime import llm
from runtime import mystery as MYS
from runtime import narration as N
from runtime import opportunity as OPP
from runtime import seed as S
from runtime.turn import Game

BRIEF = Path(__file__).parent / "fixtures" / "brief_example.yaml"


@pytest.fixture
def game(monkeypatch):
    c, real = itertools.count(), time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(c))
    return Game.create(":memory:", S.load_brief(str(BRIEF)), "alpha", llm.ScriptedProvider(N.scripted_narrator))


def _far_town(g):
    ents = g.state["entities"]
    thread = next(e for e in ents.values() if e.get("type") == "thread" and e.get("scope") == "regional")
    name = thread["name"].removeprefix("Word from ")
    town = next(k for k, v in ents.items() if v["type"] == "loc" and v["name"] == name)
    inn = next(k for k, v in ents.items() if v.get("parent") == town and v.get("kind") == "inn")
    return name, inn


def test_far_talk_is_not_offered_in_the_far_town_itself(game):
    name, far_inn = _far_town(game)
    home = [c for c in OPP.candidates(game.world()) if c.motif == "far_talk"]
    assert home and name in home[0].fact                      # control: at home, news from the far town is far talk
    st = copy.deepcopy(game.state)
    st["entities"][game.pc]["loc"] = far_inn
    assert [c for c in OPP.candidates(game.world(st)) if c.motif == "far_talk"] == []


def test_asking_about_the_stolen_thing_by_its_plain_noun_shares_the_clue(game):
    st = game.state
    tid = MYS.open_mysteries(st)[0]
    assert st["entities"][tid]["item"] == "silver locket"
    owner = st["entities"][tid]["participants"][0]
    assert MYS.shareable_clue(st, owner, game.pc, "What do you know about the locket?") is not None
    assert MYS.shareable_clue(st, owner, game.pc, "What do you know about the weather?") is None


def test_a_described_keepsake_is_not_matched_by_its_last_word():
    assert MYS._names_item("ledger of debts", "who took the ledger?")
    assert MYS._names_item("seal ring", "has anyone seen a ring?")
    assert not MYS._names_item("a photograph creased down the middle", "meet me in the middle of the market")


def test_the_place_the_campaign_opens_in_is_one_the_pc_has_been(game):
    assert "never visited" not in game.codex("codex", "Humewick")
    assert game.codex("codex", "Grey Seal").startswith("The Grey Seal")
    assert CDX.place(game, game.state["entities"][game.pc]["loc"])["visited"] is True


def test_the_town_has_no_talk_about_the_pcs_private_want(game):
    game.play("I look around.")
    for _ in range(62):                                       # past the 120 days a personal thread is given
        game.play("I wait two days.")
    ents = game.state["entities"]
    thread = next(e for e in ents.values() if e.get("type") == "thread" and e.get("scope") == "personal")
    assert thread["stage"] == "missed"
    talk = [c["statement"] for c in game.state["claims"].values() if c.get("kind") == "news"]
    assert not any(thread["name"] in s for s in talk)
    assert any("The matter of" in s for s in talk)            # control: a local thread's lapse is still town talk


# ---- second pass: the opening, the bare codex, secrets vs the theft, far talk, the alibi ----

SEEDS = ("alpha", "beta", "gamma", "delta", "eps", "zeta", "eta", "theta")


def _create(seed):
    return Game.create(":memory:", S.load_brief(str(BRIEF)), seed, llm.ScriptedProvider(N.scripted_narrator))


def test_opening_card_is_about_the_pc_and_the_room(game):
    from runtime import presentation as PRES
    card = PRES.opening_card(game)
    ents = game.state["entities"]
    pc, here = ents[game.pc], ents[ents[game.pc]["loc"]]
    assert pc["name"] in card and pc["origin"]["background"] in card          # who you are, and how you came
    assert here["name"] in card                                                # where you woke
    assert pc["origin"]["anchors"]["want"] in card                             # why you are here
    present = {k for k, v in ents.items() if v.get("type") == "npc" and v.get("loc") == here["id"]}
    elsewhere = [v for k, v in ents.items() if v.get("type") == "npc" and k not in present and v.get("tier") != "extra"]
    assert present and elsewhere
    assert not any(v["name"] in card for v in elsewhere)                       # people in other places are not "in the room"
    assert "The matter of" not in card and "Word from" not in card             # internal thread names stay hidden
    assert "Seed `" not in card


def test_the_stored_opening_scene_is_unchanged(game):
    assert game.store.recent_scenes(1)[0]["text"].startswith("# The Lantern and the Seal")


def test_bare_codex_lists_the_opening_place(game):
    assert "Places: none yet" not in game.codex("codex", "")
    assert "The Grey Seal" in game.codex("codex", "").split("Places:")[1].splitlines()[0]


def test_the_alibi_is_where_the_suspects_routine_puts_them_at_night():
    for seed in SEEDS:
        g = _create(seed)
        c = next(c for c in g.state["claims"].values() if c.get("reveal", {}).get("role") == "alibi")
        sp = g.state["entities"][c["about"]]
        n = g.state["entities"][(sp.get("routine") or {}).get("night") or sp["home_loc"]]["name"]
        assert c["statement"] == f"{sp['name']} was at {n} all that night"


def test_far_talk_is_not_offered_for_a_waypoint(game):
    st = copy.deepcopy(game.state)
    thread = next(e for e in st["entities"].values() if e.get("type") == "thread" and e.get("scope") == "regional")
    wp = next(s for s in game.region["settlements"] if s["kind"] == "waypoint")
    thread["name"] = f"Word from {wp['name']}"
    assert [c for c in OPP.candidates(game.world(st)) if c.motif == "far_talk"] == []
