"""Theft realism step 2 (owner direction 2026-11-22; rules/theft.json, runtime/theft.py, runtime/seed.py): the well-off are
guarded. A merchant keeps a bodyguard or two and works in the open by day; a noble keeps house guards in a manor that admits
invited guests only. A guard makes a lift harder, is named in the question before it, and a thief the guard catches is seized
(hurt, by the difficulty the player chose)."""
import json
from pathlib import Path

import pytest

from runtime import difficulty as DIFF, llm, narration as N, referee as RF, seed as S, theft as TF, turn
from runtime.tests import test_things_m1 as TM

ROOT = Path(__file__).resolve().parents[2]
TH = json.loads((ROOT / "rules" / "theft.json").read_text())
BRIEF = S.load_brief(str(ROOT / "runtime" / "tests" / "fixtures" / "brief_example.yaml"))
FAILURE, SUCCESS = (1, 1), (6, 6)


def retinue(state, role):
    ents = state["entities"]
    head = next(e for e in ents.values() if e.get("role") == role)
    return head, [e for e in ents.values() if e.get("guards") == head["id"]]


def test_the_seed_gives_the_well_off_their_guards_and_leaves_everyone_else_alone():
    out = S.seed_campaign(BRIEF, "p0")
    again = S.seed_campaign(BRIEF, "p0")
    assert [e["payload"] for e in out["events"]] == [e["payload"] for e in again["events"]]     # a pure function of the seed
    merchant, guards = retinue(out["state"], "merchant")
    lo, hi = next(r for r in TH["retinues"] if r["role"] == "merchant")["guards"]
    assert lo <= len(guards) <= hi and all(g["routine"] == merchant["routine"] and g["loc"] == merchant["loc"] for g in guards)
    noble, house = retinue(out["state"], "noble")
    assert len(house) == 2 and out["state"]["entities"][noble["loc"]]["access"] != "public"     # reaching a noble takes a plan
    made = [e["payload"]["entity"]["id"] for e in out["events"] if e["kind"] == "create_entity"]
    party = {merchant["id"], noble["id"]} | {g["id"] for g in guards + house}
    assert set(made[-len(party):]) == party                                                      # made last: no earlier id moves


@pytest.fixture
def g(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    game = turn.Game.create(":memory:", BRIEF, "p0", llm.ScriptedProvider(N.scripted_narrator), now_fn=TM.NOW)
    merchant, _ = retinue(game.state, "merchant")
    game.play(f"I go to {game.state['entities'][merchant['loc']]['name']}")
    assert any(p["id"] == merchant["id"] for p in game.world().present())
    return game


def test_a_guard_makes_the_lift_harder_and_is_named_before_the_yes(g, monkeypatch):
    merchant, guards = retinue(g.state, "merchant")
    w = g.world()
    assert len(TF.guards(w, merchant)) == len(guards)
    assert TF.difficulty(w, merchant) == TH["steps"][min(3, TH["steps"].index("hard") + 1)]
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    r = g.play("I pickpocket the merchant")
    assert r.kind == "confirm" and "close by" in r.text and "the guard will seize you" in r.text, r.text


@pytest.mark.parametrize("lvl", ["easy", "moderate", "realism"])
def test_a_thief_the_guard_catches_is_seized_as_hard_as_the_difficulty_says(g, monkeypatch, lvl):
    DIFF.set_level(g, lvl)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    hp = g.state["entities"][g.pc]["hp"]
    r = g.play("I pickpocket the merchant")
    assert "guard" in r.text, r.text
    assert hp - g.state["entities"][g.pc]["hp"] == TH["guarded"]["hurt"][lvl], (lvl, r.text)


def test_without_their_guards_the_merchant_is_only_as_hard_as_their_station(g):
    merchant, guards = retinue(g.state, "merchant")
    for x in guards:
        g.state["entities"][x["id"]]["loc"] = g.state["entities"][g.pc]["home_loc"] if g.state["entities"][g.pc].get("home_loc") else None
    w = g.world()
    assert TF.guards(w, merchant) == [] and TF.difficulty(w, merchant) == TH["stations"]["merchant"]["difficulty"]


# ---------- fences: stolen goods sell, but only where nobody asks (rules/theft.json `fence`) ----------

from runtime import psychology as PSY  # noqa: E402

ECON = json.loads((ROOT / "rules" / "economy.json").read_text())


@pytest.fixture
def lifted(monkeypatch):
    """A market game in which the PC has just lifted 2 bread, unnoticed, from the stallholder."""
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    game = TM.new_game()
    game.play("go to the market")
    game.play("I steal 2 bread from the stallholder")
    assert game.state["entities"][game.pc]["inventory"].get("bread") == 2
    return game


def who(g, role):
    return next(e["id"] for e in g.state["entities"].values() if e.get("role") == role)


def test_an_honest_trader_will_not_buy_back_what_was_stolen_from_them(lifted):
    d = PSY.decide(lifted.world(), who(lifted, "stallholder"), "buy", "bread", 2)
    assert d.choice == "decline" and d.say == TH["fence"]["theirs"]


def test_an_honest_trader_who_knows_the_pc_for_a_thief_will_not_touch_it(lifted, monkeypatch):
    w = lifted.world()
    st = who(lifted, "stallholder")
    w.state["claims"]["CLM-999999"] = {"deed": "theft", "about": lifted.pc, "kind": "attribution", "statement": "x"}
    monkeypatch.setattr(w, "acquired", lambda holder, key: [r._replace(frm="NPC-OTHER") for r in lifted.world().acquired(holder, key)])
    monkeypatch.setattr(w, "holds", lambda holder, cid: holder == st and cid == "CLM-999999")
    d = PSY.decide(w, st, "buy", "bread", 2)
    assert d.choice == "decline" and d.say == TH["fence"]["known_thief"]
    monkeypatch.setattr(w, "holds", lambda holder, cid: False)                # one who has not heard buys, as from anyone
    assert "stolen goods" not in PSY.decide(w, st, "buy", "bread", 2).reasons


def test_a_fence_buys_stolen_goods_and_anything_else_for_less(lifted):
    w = lifted.world()
    fence = who(lifted, "fence")
    w.state["entities"][fence]["loc"] = w.ent(w.pc)["loc"]
    w.state["entities"][fence]["inventory"]["copper"] = 50
    d = PSY.decide(w, fence, "buy", "bread", 2)
    assert d.choice != "decline", d.say
    assert f"{int(ECON['prices_copper']['bread'] * 2 * TH['fence']['rate'])} copper" in d.say
    w.state["entities"][w.pc]["inventory"]["rope"] = 3                        # goods no honest trader here deals in
    assert PSY.decide(w, fence, "buy", "rope", 3).choice != "decline"


def test_selling_to_the_fence_in_play_pays_the_fence_rate(lifted):
    g = lifted
    g.play("wait until evening")
    fence = g.state["entities"][who(g, "fence")]                              # where the fence keeps the evening
    g.state["entities"][fence["id"]]["inventory"]["copper"] = 50              # the rate is under test, not the fence's purse
    g.play(f"I go to {g.state['entities'][fence['loc']]['name']}")
    assert g.state["entities"][g.pc]["loc"] == fence["loc"]
    assert any(p["id"] == fence["id"] for p in g.world().present())
    g.play("talk to the fence")
    c0 = g.state["entities"][g.pc]["inventory"]["copper"]
    r = g.play('"Will you buy 2 bread?"')
    assert "copper" in r.text, r.text
    g.play("yes")
    assert g.state["entities"][g.pc]["inventory"].get("bread", 0) == 0
    assert g.state["entities"][g.pc]["inventory"]["copper"] - c0 == int(ECON["prices_copper"]["bread"] * 2 * TH["fence"]["rate"])


# ---------- a guard steps into a fight with their charge (rules/theft.json `guarded`) ----------

@pytest.mark.parametrize("band_dice", [SUCCESS, FAILURE])
def test_attacking_a_guarded_merchant_brings_the_guard_in_whatever_the_blow_does(g, monkeypatch, band_dice):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(band_dice))
    hp = g.state["entities"][g.pc]["hp"]
    r = g.play("I punch the merchant")
    assert "guard" in r.text, r.text
    assert g.state["entities"][g.pc]["hp"] < hp, r.text                       # even a landed blow costs the PC


def test_the_fight_question_names_the_guard(g, monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    r = g.play("I punch the merchant")
    assert r.kind == "confirm" and "will step in" in r.text, r.text


def test_on_easy_the_guard_only_shoves(g, monkeypatch):
    DIFF.set_level(g, "easy")
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(SUCCESS))
    hp = g.state["entities"][g.pc]["hp"]
    r = g.play("I punch the merchant")
    assert "shoves" in r.text and g.state["entities"][g.pc]["hp"] == hp, r.text


# ---------- heat: recent theft puts a town on its guard (rules/theft.json `heat`) ----------

def caught_on_two_days(g):
    """A caught hand today and another tomorrow (the same incident twice in one day is the same talk: one claim)."""
    g.play("I pickpocket the merchant")
    g.state["clock"] += 1440
    g.play("I pickpocket the merchant")

def test_heat_rises_with_theft_in_a_town_and_fades(g, monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    merchant, _ = retinue(g.state, "merchant")
    w = g.world()
    assert TF.heat(w) == 0
    caught_on_two_days(g)                                                    # two hands caught, a day apart
    w = g.world()
    assert TF.heat(w) >= TH["heat"]["per_step"] and TF.heat_steps(w) == 1
    days = TH["by_difficulty"]["unset"]["heat_days"]
    g.state["clock"] += days * 1440                                          # the town forgets in time
    assert TF.heat(g.world()) == 0


@pytest.mark.parametrize("lvl", ["easy", "moderate", "realism"])
def test_how_long_heat_lasts_follows_the_difficulty(g, monkeypatch, lvl):
    DIFF.set_level(g, lvl)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    caught_on_two_days(g)
    days = TH["by_difficulty"][lvl]["heat_days"]
    if days == 0:
        assert TF.heat(g.world()) == 0
        return
    g.state["clock"] += (days - 1) * 1440
    assert TF.heat(g.world()) > 0
    g.state["clock"] += 1440
    assert TF.heat(g.world()) == 0


def test_a_hot_town_is_named_before_the_yes(g, monkeypatch):
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(FAILURE))
    caught_on_two_days(g)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    r = g.play("I pickpocket the merchant")
    assert TH["heat"]["tell"] in r.text, r.text
