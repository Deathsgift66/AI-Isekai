"""The three ways to play: the flag table, the words that name a level, and that an unset campaign is unchanged."""
from runtime import difficulty as D, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def test_three_levels_and_what_each_switches():
    assert D.LEVELS == ("easy", "moderate", "realism")
    assert D.flags_for("easy") == {"survival": False, "prejudice": False, "weaknesses": False, "power_cap": False}
    assert D.flags_for("moderate") == {"survival": False, "prejudice": True, "weaknesses": True, "power_cap": True}
    assert D.flags_for("realism") == {"survival": True, "prejudice": True, "weaknesses": True, "power_cap": True}
    assert D.flags_for(None)["survival"] is False                     # a campaign with no level never grows a hunger clock


def test_a_players_word_names_a_level():
    assert D.parse("Hard") == "realism" and D.parse("2") == "moderate" and D.parse(" story ") == "easy" and D.parse("nightmare") is None


def test_a_campaign_records_its_level_and_one_without_is_unset():
    g = turn.Game.create(":memory:", BRIEF, "diff", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert D.level(g) is None and D.flags(g) == D.DF["unset"] and D.daily_uses(g) == 1
    D.set_level(g, "easy")
    assert D.level(g) == "easy" and not D.on(g, "weaknesses") and D.daily_uses(g) == 3
    D.set_level(g, "realism")
    assert D.on(g, "survival") and D.daily_uses(g) == 1
    assert len(D.describe()) == 3 and all(says for _id, _name, says in D.describe())
