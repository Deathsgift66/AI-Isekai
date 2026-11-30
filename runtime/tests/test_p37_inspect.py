"""Phase 37 (/inspect) acceptance tests: free, knowledge-filtered, and only real possibilities."""
from runtime import inspection as INS, llm, mystery as MYS, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p37"):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_inspecting_here_shows_hours_people_wares_and_ways_on():
    g = game()
    turns = g.store.last_turn()
    text = g.play("/inspect").text
    assert "(you are here)" in text and "Open now." in text and "sells:" in text and "Roads:" in text
    assert g.store.last_turn() == turns                                        # free


def test_inspecting_never_reveals_a_hidden_clue():
    g = game()
    tid = MYS.open_mysteries(g.state)[0]
    site = g.state["entities"][tid]["site"]
    text = INS.place(g, site)
    for cid in MYS.clues(g.state, tid).values():
        assert g.state["claims"][cid]["statement"] not in text


def test_inspecting_a_keepsake_and_goods_lists_real_options():
    g = game()
    text = g.play("/inspect keepsake").text
    assert "A keepsake from the life you left." in text and "You carry 1." in text
    bread = g.play("/inspect bread").text
    assert "buy more from the stallholder" in bread
    assert "nothing by that name" in g.play("/inspect dragon egg").text


def test_inspecting_a_person_offers_what_their_role_allows():
    g = game()
    text = g.play("/inspect the stallholder").text
    assert "buy from them" in text and "ask to rent a room" not in text


def test_injuries_show_what_they_make_harder():
    g = game()
    t = g.state["clock"]
    c = {"kind": "wound", "site": "left leg", "status": "active", "since": t, "heals_t": t + 4 * 1440, "amount": 2, "treated": False}
    g.state, _ = g._raw(g.state, "condition", {"entity": g.pc, "cid": "c1", "status": "active", "kind": "wound", "site": "left leg",
                                               "why": "damage"}, t, t, 99, changes=[(g.pc, "conditions.c1", "set", None, c)])
    text = INS.place(g, g.state["entities"][g.pc]["loc"])
    assert "left leg wound" in text and "athletics" in text and "will be harder" in text


def test_a_distant_place_shows_travel_time_not_its_present():
    g = game()
    far = next(s for s in g.region["settlements"] if s["kind"] != "city")
    text = g.play(f"/inspect {far['name']}").text
    assert "on foot from here" in text and "(you are here)" not in text and "sells:" not in text
