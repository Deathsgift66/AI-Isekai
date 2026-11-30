"""While a staged journey is open the PC is on the road: canon keeps their `loc` at the place they set out from, but nobody
there is with them. No command and no engine line may reach the people left behind (the family of the movement fix)."""
from runtime import difficulty as D, peoples as PEOP, survival as SURV
from runtime.tests.test_p0_journey_authorisation import town_at
from runtime.tests.test_survival_switch import _fast, make  # noqa: F401 - autouse fixture


def on_the_road(seed="p0-1-mid", **pro):
    g = make(seed, "realism", **pro)
    origin = g.state["entities"][g.pc]["loc"]
    left = sorted(e["id"] for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == origin
                  and e.get("status", "alive") == "alive")
    assert left, "fixture changed: nobody at the start"
    g.state["entities"][g.pc].setdefault("inventory", {})["copper"] = 60
    name, _dest = town_at(g, 26 * 60)
    g.play(f"I travel to {name}")
    g.play("stages")
    assert SURV.on_road(g.state, g.pc) and g.state["entities"][g.pc]["loc"] == origin      # the shape under test
    return g, origin, left


def about(g, seq0, ids):
    return [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] in ("transfer", "relate", "damage", "utterance", "tell", "author")
            and (any(p["id"] in ids for p in e["participants"]) or e["kind"] == "author" and "fed" in str(e["payload"].get("section")))]


def test_the_presence_view_is_empty_on_the_road_for_every_reader():
    g, origin, left = on_the_road()
    assert g.world().present() == [] and PEOP._present(g.state, origin) == []
    assert all(PEOP._match_present(g, g.state["entities"][k].get("role") or "x") is None for k in left)
    assert SURV._keeper_offer(g, g.state) == ""


def test_a_vampire_cannot_feed_on_or_pay_the_innkeeper_left_behind():
    g, origin, left = on_the_road(species="vampire")
    role = g.state["entities"][left[0]].get("role")
    seq0, copper = g.state["seq"], g.state["entities"][g.pc]["inventory"]["copper"]
    for line in (f"/feed {role} pay", f"/feed {role}"):
        r = g.play(line)
        assert r.kind == "clarify", r.text
    assert not about(g, seq0, set(left)) and g.state["entities"][g.pc]["inventory"]["copper"] == copper


def test_a_gift_cannot_be_aimed_at_someone_left_behind():
    g, origin, left = on_the_road(species="drakekin")
    role = g.state["entities"][left[0]].get("role")
    seq0 = g.state["seq"]
    r = g.play(f"/gift ember_breath {role}")
    assert "within reach" in r.text and not about(g, seq0, set(left))
    assert not any(f"{k}|{g.pc}" in g.state["relationships"] and g.state["relationships"][f"{k}|{g.pc}"].get("fear") for k in left)


def test_nobody_left_behind_speaks_to_offers_or_notices_the_pc_on_the_road():
    g, origin, left = on_the_road()
    seq0, shown = g.state["seq"], []
    for line in ("wait until morning", "I sleep", "wait 1 hour", "look around", "wait until morning"):
        shown.append(g.play(line).text)
    text = " ".join(shown)
    assert "innkeeper" not in text.lower() and "comes over" not in text
    assert not [e for e in g.store.events() if e["seq"] > seq0 and e["kind"] in ("utterance", "tell")
                and any(p["id"] in left for p in e["participants"])]
    assert SURV.on_road(g.state, g.pc)
