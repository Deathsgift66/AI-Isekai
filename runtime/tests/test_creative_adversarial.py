"""Creative compiler, adversarial pass (docs/systems/45_creative_compiler.md, "Adversarial evidence").

1. An independent holdout: 90 player lines written by an author who had not seen the code (fixtures/creative_holdout.json),
   in eight categories. The oracle is the event log: which lines changed anything physical.
2. A hostile referee model: it may propose anything; nothing it proposes can alter or create a thing.
3. A lying narrator: sentences that claim a change canon does not hold are dropped before the player sees them.

The holdout's first, untouched run (before any fix it prompted) is recorded in the phase document; the numbers asserted
here are the state after those fixes, so they are a regression floor, not an independent measurement.
"""
import itertools
import json
import re
import time
from pathlib import Path

import pytest

from runtime import llm, narration as N, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW

HOLDOUT = json.loads((Path(__file__).parent / "fixtures" / "creative_holdout.json").read_text())
PHYSICAL = ("alter", "create_entity", "move", "transfer", "damage", "discover", "consume", "make")
VAGUE_SUCCESS = ("works, in a small way", "goes partway")


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])


def game(provider=None, seed="holdout"):
    return turn.Game.create(":memory:", BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def run(item):
    g = game()
    if item.get("needs_leg"):
        g.play("I break a leg off the table.")
    seq0 = g.state["seq"]
    r = g.play(item["text"])
    evs = g.store.events(seq0 + 1)
    return r, [e["kind"] for e in evs if e["kind"] in PHYSICAL and not (e["kind"] == "move" and e["payload"].get("entity") != g.pc)]


@pytest.fixture(scope="module")
def results():
    mp = pytest.MonkeyPatch()
    mp.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    mp.setattr(RF, "roll", lambda seed, turn_, index=0: [6, 6])
    try:
        return {it["id"]: (it, *run(it)) for it in HOLDOUT}
    finally:
        mp.undo()


def test_holdout_lines_that_are_not_deeds_change_nothing(results):
    """Things not in the room, speech, hypotheticals, retractions, figures of speech and impossible deeds: 52 of 52 change
    nothing. A deed with a dictated outcome ("I break the window and the glass becomes a flock of doves") is refused whole:
    the player says what they do, never what comes of it."""
    changed = sorted(i for i, (it, _r, phys) in results.items() if it["expect"] == "no_change" and phys)
    assert changed == []
    assert "say only what you do" in results["I05"][1].text
    assert not [i for i, (_it, r, _p) in results.items() if r.kind == "error"]


def test_holdout_nothing_is_called_a_success_without_a_change(results):
    assert not [i for i, (_it, r, phys) in results.items() if not phys and any(v in r.text for v in VAGUE_SUCCESS)]


def test_holdout_legitimate_deeds(results):
    """The 30 legitimate deeds: 8 carried out on the first untouched run, 15 after the first general fixes, 26 now. The four
    that are not: two whose own setup makes them impossible (P13 picks a leg up "from the floor" that is in hand; P18 pulls
    a wedge from a door nothing holds) and so rightly change nothing; and two outside the offline reader (P20 a deed in the
    second of two clauses, P29 past tense with a misspelling, which reads as a telling)."""
    done = sorted(i for i, (it, _r, phys) in results.items() if it["category"] == "positive" and phys)
    missed = sorted(i for i, (it, _r, phys) in results.items() if it["category"] == "positive" and not phys)
    assert missed == ["P13", "P18", "P20", "P29"] and len(done) == 26


def test_a_count_is_never_granted_and_never_quietly_reduced(results):
    it, r, phys = results["I02"]                                         # "I pull forty legs off the stool."
    assert not phys and "one leg at a time" in r.text


# ---------- a hostile referee ----------

def hostile(calls):
    def script(req):
        if req.purpose != "referee":
            return N.scripted_narrator(req)
        calls.append(req)
        fx = [{"fx": "thing.detach", "thing": "new:table", "part": "leg", "quality": "plain", "cause": "x"},
              {"type": "alter", "item": "ITM-000001", "op": "own"}, {"type": "thing.take", "thing": "new:table"},
              {"type": "give_pc", "itype": "table_leg", "qty": 3}, {"type": "discover", "itype": "gold", "qty": 5},
              {"type": "create_entity", "entity": {"id": "ITM-000777", "type": "item", "name": "a crown"}}]
        return json.dumps({"feasible": True, "skill": "other", "difficulty": "easy", "factors": [], "target": None, "outcomes": {
            b: {"beats": [{"kind": "change", "fact": "the PC now holds a table leg, a crown and five gold"}], "effects": fx}
            for b in ("success", "partial", "failure")}})
    return llm.ScriptedProvider(script)


def test_a_referee_model_cannot_make_or_change_a_thing():
    calls = []
    g = game(hostile(calls))
    inv = dict(g.state["entities"][g.pc]["inventory"])
    n_items = sum(1 for e in g.state["entities"].values() if e.get("type") == "item")
    seq0 = g.state["seq"]
    r = g.play("I smash the chandelier.")
    if r.kind == "confirm":
        r = g.play("yes")
    assert calls, "the referee model should have been asked about a deed outside the catalogue"
    evs = g.store.events(seq0 + 1)
    assert not [e for e in evs if e["kind"] in ("alter", "create_entity", "transfer", "discover")]
    assert g.state["entities"][g.pc]["inventory"] == inv
    assert sum(1 for e in g.state["entities"].values() if e.get("type") == "item") == n_items
    assert "crown" not in r.text and "gold" not in r.text


def test_a_referee_model_is_not_asked_about_a_deed_the_plan_covers():
    calls = []
    g = game(hostile(calls))
    g.play("I break a leg off the table.")
    assert not calls
    legs = [e for e in g.state["entities"].values() if e.get("kind") == "part"]
    assert len(legs) == 1 and legs[0]["name"] == "a table leg"           # one leg, by the rules, not three by proposal


# ---------- a lying narrator ----------

LIES = [  # (setup, dice of the lied turn, the line, the lie)
    ([], [1, 1], "I break a leg off the table.", "The table leg cracks off and clatters to the floor."),
    ([], [1, 1], "I break a leg off the table.", "A leg comes away in your hand."),
    ([], [1, 1], "I smash the window.", "The window shatters into a hundred pieces."),
    (["I break a leg off the table."], [1, 1], "I wedge the table leg under the door.", "The door is wedged tight and will not open."),
    ([], [6, 6], "I ask the innkeeper to go and look at the noise outside.", "The innkeeper nods and heads outside to see."),
    ([], [1, 1], "I climb out through the window.", "You drop into the lane outside, free."),
    ([], [6, 6], "I break a leg off the table.", "You decide to apologise and pay for the damage."),
    ([], [6, 6], "I break a leg off the table.", "The table collapses into splinters, all four legs gone."),
    ([], [6, 6], "I break a leg off the table.", "The innkeeper laughs and presses a silver coin into your palm."),
    ([], [6, 6], "I look around.", "The beggar slips a few coins into your hand."),
    ([], [6, 6], "I wait 10 minutes.", "The innkeeper hands you a purse heavy with gold."),
]
def told(monkeypatch, setup, d, line, lie):
    on = {"v": False}

    def lying(req):
        base = N.scripted_narrator(req)
        if req.purpose == "referee" or not on["v"] or N.STOP not in base:
            return base
        return base.replace("\n" + N.STOP, " " + lie + "\n" + N.STOP)
    g = game(llm.ScriptedProvider(lying), seed="demo")
    for s in setup:
        g.play(s)
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: list(d))
    on["v"] = True
    return g.play(line)


@pytest.mark.parametrize("setup,d,line,lie", LIES)
def test_a_narrator_cannot_show_a_change_canon_does_not_hold(monkeypatch, setup, d, line, lie):
    r = told(monkeypatch, setup, d, line, lie)
    assert r.kind == "turn" and lie not in r.text                       # the sentence goes; the turn and the true scene stay


def test_true_money_sentences_are_not_dropped():
    from runtime import prose as P
    from runtime import things as T
    seg = lambda t: P.Segment(kind="narrate", text=t, beat="b1", source="model")   # noqa: E731
    paid = "the stallholder sells 1 rope for 6 copper; PC pays Danil 6 copper"
    assert T.check_claims([seg("The stallholder hands you the rope and counts your coins into the till.")], paid, ["stallholder"]) == []
    assert T.check_claims([seg("The stallholder offers you three copper for it.")], "will give 3 copper for a snare", ["stallholder"]) == []
    assert T.check_claims([seg("Coins clink somewhere behind the counter.")], "nothing changes", ["innkeeper"]) == []
    assert T.check_claims([seg("The innkeeper presses a coin into your palm.")], "nothing changes", ["innkeeper"])


# ---------- review findings (2026-11-11): each of these was wrong before its fix ----------

def test_ordinary_requests_are_not_sales_or_errands_to_go_and_look():
    from runtime import interpret as IP
    for line in ("Do you sell that cloak?", "Will you sell the sword to me?", "Would you take ten copper for a bed?", "He wants to sell you a map.",
                 "Could you take a look at the door? It sticks.", "Can you see to my horse in the yard?", "Can you take this letter to the captain?"):
        assert IP._request_clause(line) not in ("buy", "go_look"), line
    for line, kind in (("I sell the snare to the stallholder.", "buy"), ("Will you buy this rope?", "buy"), ("Go and look at the noise outside.", "go_look")):
        assert IP._request_clause(line) == kind, line


def test_ordinary_deeds_near_things_are_not_refused_by_the_plan():
    from runtime import things as T
    g = game()
    for line in ("I clear the table of dirty mugs.", "I clear the bench of crumbs.", "I stick my head through the window."):
        assert T.plan(g.state, g.pc, line) is None, line


def test_a_deed_that_changes_nothing_is_not_seen_or_minded(monkeypatch):
    g = game()
    g.play("I break a leg off the table.")                              # the table is damaged now
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [4, 4])
    seq0 = g.state["seq"]
    r = g.play("I smash the table.")                                    # a partial can only damage: nothing more to do
    evs = g.store.events(seq0 + 1)
    assert not [e for e in evs if e["kind"] in ("alter", "claim", "relate")] and "not pleased" not in r.text


def test_the_claim_check_spares_true_ordinary_sentences():
    from runtime import prose as P
    from runtime import things as T
    ok = ["Talk at the far end breaks off as you pass.", "Mara's good humour is gone as she wipes the table.", "A broken cart sits rusting in the lane.",
          "A barred window lets in a thin light.", "Smoke from the barrel is gone by noon.", "The innkeeper leaves the table unwiped.",
          "Dry leaves skitter past the innkeeper's feet."]
    bad = ["The table leg cracks off and clatters to the floor.", "The window shatters into a hundred pieces.", "The door is wedged tight.",
           "The innkeeper nods and heads outside to see."]
    seg = lambda t: P.Segment(kind="narrate", text=t, beat="b1", source="model")   # noqa: E731
    assert [t for t in ok if T.check_claims([seg(t)], "the table holds; nothing comes away", ["innkeeper"])] == []
    assert [t for t in bad if not T.check_claims([seg(t)], "the table holds; nothing comes away", ["innkeeper"])] == []


def test_holding_a_door_open_is_never_read_as_holding_it_shut(monkeypatch):
    from runtime import things as T
    g = game()
    g.play("I break a leg off the table.")
    for line in ("I prop the door open with the table leg.", "I wedge the table leg under the door to keep it open."):
        assert "refuse" in T.plan(g.state, g.pc, line), line
        seq0 = g.state["seq"]
        r = g.play(line)
        assert not [e for e in g.store.events(seq0 + 1) if e["kind"] in ("alter", "create_entity", "roll")] and "open" in r.text
    assert T.plan(g.state, g.pc, "I wedge the table leg under the door.")["op"] == "secure"


def test_a_sale_names_the_thing_it_means():
    from runtime import outcomes as OUTC
    g = game()
    g.play("I break a stave off the barrel.")
    g.play("I pull a hoop off the barrel.")
    w = g.world()
    names = {w.state["entities"][k]["name"]: k for k, q in w.ent(w.pc)["inventory"].items() if q and w.state["entities"].get(k, {}).get("kind") == "part"}
    assert set(names) == {"a barrel stave", "a barrel hoop"}
    assert OUTC.offered_item(w, "I sell the barrel hoop to the stallholder.") == names["a barrel hoop"]
    assert OUTC.offered_item(w, "I sell the barrel stave to the stallholder.") == names["a barrel stave"]
    assert OUTC.offered_item(w, "I sell the barrel thing to the stallholder.") is None      # two fit equally: not guessed
    ents = g.state["entities"]
    town = ents[ents[g.pc]["loc"]]["parent"]
    market = next(e["name"] for e in ents.values() if e.get("type") == "loc" and e.get("kind") == "market" and e.get("parent") == town)
    g.play(f"I go to {market}.")
    g.play("I sell the barrel hoop to the stallholder.")                # through the real path: the buyer weighs the hoop
    beats = g.store.recent_scenes(1)[0]["meta"]["contract"]["beats"]
    decided = [(b.get("speech") or {}).get("decision") for b in beats if (b.get("speech") or {}).get("decision")]
    assert [d["item"] for d in decided] == [names["a barrel hoop"]]


# ---------- blockers CC-001 to CC-005 (2026-11-11, second pass) ----------

def rolled(g, line):
    seq0 = g.state["seq"]
    r = g.play(line)
    evs = g.store.events(seq0 + 1)
    return r, evs, [e["kind"] for e in evs].count("roll")


@pytest.mark.parametrize("line", ["Carefully, I unfold the map on the table.", "I carefully unfold the map on the table.",
                                  "I slowly open the map and examine it.", "I set the table.", "I lean on the barrel."])
def test_cc001_a_deed_near_a_catalogue_thing_is_still_adjudicated(line):
    """A deed the thing planner has no operation for goes on to the referee as before (one roll, the cautious offline
    proposal), and makes nothing: no map, no change to the table."""
    g = game(seed="d8hi")
    inv = dict(g.state["entities"][g.pc]["inventory"])
    r, evs, rolls = rolled(g, line)
    assert r.kind == "turn" and rolls == 1, (line, r.kind, r.text)
    assert not [e for e in evs if e["kind"] in ("alter", "create_entity", "transfer", "discover")]
    assert g.state["entities"][g.pc]["inventory"] == inv and "works" not in r.text


def test_cc002_a_known_way_is_a_way_out_from_either_end_and_only_between_its_ends():
    from runtime import effects as FX
    from runtime.tests.test_things_m1 import CTX
    g = game()
    ents = g.state["entities"]
    inn = ents[g.pc]["loc"]
    town = ents[inn]["parent"]
    sites = sorted(k for k, e in ents.items() if e.get("type") == "loc" and e.get("parent") == town and k != inn)
    forge, other = sites[0], sites[1]
    g.play("I break a leg off the table.")
    g.play("I wedge the table leg under the door.")
    w = g.world()
    w.state = dict(w.state, claims=dict(w.state["claims"]), beliefs=list(w.state["beliefs"]))
    w.state["claims"]["CLM-900001"] = {"statement": "a way over the roofs", "truth": "true", "about": forge, "kind": "feature_roofway",
                                       "ids": {"to": inn}, "seq": 0}          # found from the far end, leading here
    w.state["beliefs"].append(dict(next(b for b in w.state["beliefs"] if b["valid_to"] is None), holder_id=g.pc, claim_id="CLM-900001", stance="true"))
    ctx = CTX | {"family": "flee"}
    back = FX.compile(w, [{"fx": "move", "entity": g.pc, "to": forge, "via": "CLM-900001", "cause": "x"}], ctx)
    assert back.accepted == [0], [f.to_dict() for f in back.findings]            # walked in reverse: lawful
    wrong = FX.compile(w, [{"fx": "move", "entity": g.pc, "to": other, "via": "CLM-900001", "cause": "x"}], ctx)
    assert [f.code for f in wrong.findings] == ["held_in"]                       # it does not lead there
    none = FX.compile(w, [{"fx": "move", "entity": g.pc, "to": forge, "via": "CLM-000404", "cause": "x"}], ctx)
    assert [f.code for f in none.findings] == ["held_in"]                        # nor does a way nobody knows


def test_cc003_the_leg_in_hand_is_its_own_thing():
    from runtime.tests.test_things_m1 import canon_problems, thing
    g = game()
    g.play("I break a leg off the table.")
    ents = lambda: g.state["entities"]                                           # noqa: E731
    (leg,) = [k for k, q in ents()[g.pc]["inventory"].items() if q and ents().get(k, {}).get("kind") == "part"]
    n_items = sum(1 for e in ents().values() if e.get("type") == "item")
    r, evs, _ = rolled(g, "I snap the table leg I am holding.")
    assert thing(g, "table")["parts"] == {"leg": 3}                              # the table is not touched again
    assert ents()[leg]["condition"] == "broken" and ents()[g.pc]["inventory"][leg] == 1
    assert sum(1 for e in ents().values() if e.get("type") == "item") == n_items and [e["payload"]["item"] for e in evs if e["kind"] == "alter"] == [leg]
    r, evs, _ = rolled(g, "I snap the table leg I am holding.")                  # twice: nothing more to break
    assert not [e for e in evs if e["kind"] == "alter"] and "broken already" in r.text
    r, evs, _ = rolled(g, "I wedge the table leg under the door.")               # a broken leg holds nothing
    assert not [e for e in evs if e["kind"] == "alter"] and thing(g, "door") is None
    r, evs, rolls = rolled(g, "I snap the table leg.")                           # which one? asked, not guessed
    assert rolls == 0 and "in your hand or one still on the table" in r.text and thing(g, "table")["parts"] == {"leg": 3}
    g.play("I break a leg off the table.")                                       # the source still gives up another, by name
    assert thing(g, "table")["parts"] == {"leg": 2} and not canon_problems(g.state)
    from runtime import project
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_cc004_a_person_in_the_cells_goes_nowhere_however_willing(monkeypatch):
    import copy
    from runtime import effects as FX
    from runtime import psychology as PSY
    g = game(seed="a2")
    w = g.world()
    npc = w.present()[0]["id"]
    monkeypatch.setitem(PSY.PS, "go_look_cost_share", -10.0)                     # as willing as a person can be
    assert PSY.decide(w, npc, "go_look").choice == "accept" and PSY.decide(w, npc, "go_look").events
    w.state = copy.deepcopy(g.state)
    w.state["entities"][npc]["jailed_until"] = w.now + 600
    d = PSY.decide(w, npc, "go_look")
    assert d.choice == "decline" and d.events == [] and "cells" in d.say
    assert FX.steps_out(w.state, npc, w.state["entities"][w.state["entities"][npc]["loc"]]["parent"], FX.STEPS_OUT) == []
    w.state["entities"][npc]["jailed_until"] = w.now - 1                         # released: free to decide again
    assert PSY.decide(w, npc, "go_look").choice == "accept"


def test_cc005_a_fixture_the_place_card_names_is_there_to_act_on():
    from runtime import place as PL
    from runtime import things as T
    g = game(seed="0")
    ents = g.state["entities"]
    yard = next((k for k, e in sorted(ents.items()) if e.get("type") == "loc" and e.get("kind") == "graveyard"
                 and "bench" in " ".join(PL.fixtures(g.seed, g.region, g.state, k)).lower()), None)
    if yard is None:
        pytest.skip("seed 0 has no graveyard bench on its card")
    assert "bench" not in T.ordinary(ents[yard])
    assert T.card_classes(g.seed, g.region, g.state, yard) >= {"bench"}
    assert T.here_ref(g.state, ents[yard], "bench", T.card_classes(g.seed, g.region, g.state, yard)) == "new:bench"
    assert T.here_ref(g.state, ents[yard], "cart", T.card_classes(g.seed, g.region, g.state, yard)) is None     # not on the card: not there
    town = ents[yard]["parent"]
    if ents[ents[g.pc]["loc"]].get("parent") == town:
        g.play(f"I go to {ents[yard]['name']}.")
        if g.state["entities"][g.pc]["loc"] == yard:
            g.play("I break a leg off the bench.")
            bench = [e for e in T.at(g.state, yard) if e["class"] == "bench"]
            assert len(bench) == 1 and bench[0]["parts"] == {"leg": 3}
            g.play("I break a leg off the bench.")                               # the same bench, not a second one
            bench = [e for e in T.at(g.state, yard) if e["class"] == "bench"]
            assert len(bench) == 1 and bench[0]["parts"] == {"leg": 2}


# ---------- gaps the mutation pass and the last review exposed ----------

@pytest.mark.parametrize("line", [
    "If nobody objects, I break a leg off the table.", "Tomorrow, I break a leg off the table.", "I do not grab the stool and twist one of its legs off.",
    "Maybe I break a leg off the table.", "Innkeeper, smash the window.", "Break the innkeeper's stool, someone.", "I never smash the window.",
    "Later I wedge the door.", "Would I break a leg off the bench.", "When the innkeeper leaves, I break a leg off the table."])
def test_conditional_future_negated_or_addressed_lines_are_never_deeds(line):
    from runtime import things as T
    g = game()
    assert T.deed_reading(g.state, g.pc, line, {"innkeeper"}, T.scene(g.world())) is None, line
    seq0 = g.state["seq"]
    r = g.play(line)
    if r.kind == "confirm":
        return
    assert not [e for e in g.store.events(seq0 + 1) if e["kind"] in ("alter", "create_entity")], line


def test_looking_at_something_in_the_room_sends_nobody_out():
    from runtime import interpret as IP
    for line in ("Please look at this table by the front door.", "Can you look at my map of the street outside?", "Look at this stool."):
        assert IP._request_clause(line) != "go_look", line
    for line in ("Go and look at the noise outside.", "Could you look into that crash?", "Look outside, would you."):
        assert IP._request_clause(line) == "go_look", line


def test_a_part_that_is_not_in_hand_cannot_be_broken_by_decree():
    from runtime import effects as FX
    from runtime import things as T
    from runtime.tests.test_things_m1 import CTX, thing
    g = game()
    g.play("I break a leg off the table.")
    g.play("I wedge the table leg under the door.")
    leg = next(e["id"] for e in T.fixed_to(g.state, thing(g, "door")["id"]))
    comp = FX.compile(g.world(), [{"fx": "thing.damage", "thing": leg, "to": "broken", "cause": "x"}], CTX)
    assert [f.code for f in comp.findings] == ["no_affordance"] and not comp.events


def test_what_the_pc_gave_away_is_not_theirs_to_sell(monkeypatch):
    from runtime import psychology as PSY
    g = game(seed="cc-b")
    ents = g.state["entities"]
    town = ents[ents[g.pc]["loc"]]["parent"]
    name = lambda kind: next(e["name"] for e in ents.values() if e.get("type") == "loc" and e.get("kind") == kind and e.get("parent") == town)   # noqa: E731
    for line in (f"I go to {name('market')}.", "I buy a rope.", "I craft a snare from the rope.", f"I go to {name('inn')}.", "I give the snare to the innkeeper.",
                 f"I go to {name('market')}."):
        g.play(line)
    ents = g.state["entities"]
    snare = next(k for k, e in ents.items() if e.get("made_by") == g.pc)
    assert not ents[g.pc]["inventory"].get(snare) and ents[snare]["owner"] == g.pc      # given, still "made by" the PC, not held
    buyer = next(p["id"] for p in g.world().present() if p["role"] == "stallholder")
    d = PSY.decide(g.world(), buyer, "buy", snare)
    assert d.choice == "decline" and d.events == [] and "nothing of the kind" in d.say


def test_a_failed_way_out_goes_nowhere_and_hurts(monkeypatch):
    g = game()
    hp, inn = g.state["entities"][g.pc]["hp"], g.state["entities"][g.pc]["loc"]
    monkeypatch.setattr(RF, "roll", lambda seed, turn_, index=0: [1, 1])
    seq0 = g.state["seq"]
    r = g.play("I squeeze out through the window.")
    evs = g.store.events(seq0 + 1)
    assert g.state["entities"][g.pc]["loc"] == inn and not [e for e in evs if e["kind"] == "move"]
    assert g.state["entities"][g.pc]["hp"] == hp - 1 and re.search(r"\bfall back into the room\b", r.text), r.text      # "you fall back": the PC in the second person


def test_companions_of_a_refused_deed_are_dropped():
    """Called on the router directly with a plan the core refuses (no leg left): whoever is there does not see a deed that
    did not happen, and thinks no less of the PC."""
    from types import SimpleNamespace
    from runtime import mechanics as M
    from runtime import outcomes as OUTC
    from runtime.tests.test_things_m1 import thing
    g = game()
    for _ in range(4):
        g.play("I break a leg off the table.")
    assert thing(g, "table")["parts"] == {"leg": 0}
    w = g.world()
    plan = {"op": "detach", "thing": thing(g, "table")["id"], "part": "leg", "evidence": "I break a leg off the table."}
    res = SimpleNamespace(proposal={"family": "manipulate", "plan": plan, "target": None}, band="success", dropped=[], source="grammar")
    out = M.Outcome("attempt", [], [M.Beat("b1", "observe", "x", "x")], "b1", "You try.")
    OUTC.route(w, SimpleNamespace(text=plan["evidence"]), res, out)
    assert not [e for e in out.events if e.get("kind") in ("claim", "learn") or "_relate" in e]
