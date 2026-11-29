"""Creative compiler M2: changed things matter to what happens next (docs/systems/45_creative_compiler.md). A held door
keeps people on the other side out, a window is another way out, and a person asked to go and look decides for themselves.
Real games, offline narrator, dice forced; oracles are the event log and projected state.
"""
import copy
import itertools
import time

import pytest

from runtime import consistency as CON
from runtime import effects as FX
from runtime import llm, narration as N, place as PL, project, psychology as PSY, things as T, turn
from runtime import referee as RF
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_things_m1 import CTX, FAILURE, PARTIAL, SUCCESS, canon_problems, carried, dice, ents, go, play, thing


def game(seed="cc-m1"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.fixture(autouse=True)
def _pace(monkeypatch):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))


@pytest.fixture
def g():
    return game()


def loc(g, eid=None):
    return ents(g)[eid or g.pc]["loc"]


def site(g, kind):
    town = ents(g)[loc(g)].get("parent") or loc(g)
    return next(e["id"] for e in ents(g).values() if e.get("type") == "loc" and e.get("kind") == kind and e.get("parent") == town)


def wedge_door(g, monkeypatch, hold=SUCCESS):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    dice(monkeypatch, hold)
    play(g, "I wedge the table leg under the door.")
    dice(monkeypatch, SUCCESS)
    assert thing(g, "door")["state"]["held"] in ("fast", "loose")
    return thing(g, "door")["id"], next(e["id"] for e in T.fixed_to(g.state, thing(g, "door")["id"]))


def send(monkeypatch, wants: dict):
    """Make these people's day take them to these places (the timetable is not what is under test)."""
    real = PL.scheduled
    monkeypatch.setattr(PL, "scheduled", lambda npc, t, region, state, hold=None, law=True:
                        wants[npc["id"]] if npc["id"] in wants else real(npc, t, region, state, hold, law))


# ---------- a held door ----------

def test_a_held_door_keeps_the_pc_in_until_it_is_freed_or_another_way_is_found(g, monkeypatch):
    inn, town = loc(g), ents(g)[loc(g)]["parent"]
    wedge_door(g, monkeypatch)
    evs, text = play(g, f"I go to {ents(g)[site(g, 'market')]['name']}.")
    assert loc(g) == inn and "wedged shut with a table leg" in text and not [e for e in evs if e["kind"] == "move"]
    evs, text = play(g, "I climb out through the window.")
    assert loc(g) == town and [e["payload"]["to"] for e in evs if e["kind"] == "move"] == [town]
    ok, why = CON.entry(g.state, g.pc, ents(g)[inn], g.state["clock"])
    assert not ok and "holds it shut from inside" in why
    evs, text = play(g, f"I go to {ents(g)[inn]['name']}.")
    assert loc(g) == town and "will not open" in text
    assert thing_at(g, inn, "door")["state"] == {"held": "fast"} and not canon_problems(g.state)


def thing_at(g, where, cls):
    return next(e for e in T.at(g.state, where) if e["class"] == cls)


@pytest.mark.parametrize("line", ["I climb onto the table beside the window.", "I climb up to the window to look outside."])
def test_climbing_near_a_window_is_not_leaving_by_it(g, monkeypatch, line):
    dice(monkeypatch, SUCCESS)
    inn = loc(g)
    g.play(line)
    assert loc(g) == inn


def test_someone_kept_out_of_one_held_room_does_not_open_the_one_they_are_in(g, monkeypatch):
    """Two people inside a held inn, both sent toward a place that is itself held fast: neither can get there, so neither
    leaves and nothing is released (and no release is skipped for the next person because the first was marked done)."""
    import copy
    from runtime import autonomy as AUT
    inn, market = loc(g), site(g, "market")
    inside = sorted(p["id"] for p in g.world().present())
    assert len(inside) >= 2
    door_id, leg = wedge_door(g, monkeypatch)
    send(monkeypatch, {i: market for i in inside})
    mine = lambda evs: [e["kind"] for e in evs if e.get("kind") in ("alter", "move")                      # noqa: E731
                        and (e["payload"].get("by") in inside or e["payload"].get("entity") in inside)]
    t = g.state["clock"]
    free = mine(AUT.settle(g.state, g.region, g.pc, t, t + 60, g.seed))
    assert free[:3] == ["alter", "alter", "move"] and free.count("alter") == 2 and free.count("move") == len(inside)   # control
    st = copy.deepcopy(g.state)                                          # now the market's door is held fast too
    st["entities"]["ITM-900001"] = dict(st["entities"][door_id], id="ITM-900001", loc=market)
    st["entities"]["ITM-900002"] = dict(st["entities"][leg], id="ITM-900002", loc=market, fixed_to="ITM-900001")
    assert mine(AUT.settle(st, g.region, g.pc, t, t + 60, g.seed)) == []
    send(monkeypatch, {inside[0]: market} | {i: site(g, "gate") for i in inside[1:]})   # the first is kept out; the next goes elsewhere
    evs = AUT.settle(st, g.region, g.pc, t, t + 60, g.seed)
    assert mine(evs)[:3] == ["alter", "alter", "move"]                   # and must pull the hold free to leave, not walk through it
    assert not [e for e in evs if e.get("kind") == "move" and e["payload"]["entity"] == inside[0]]


def test_window_bands_and_limits(g, monkeypatch):
    inn, town = loc(g), ents(g)[loc(g)]["parent"]
    hp = ents(g)[g.pc]["hp"]
    dice(monkeypatch, FAILURE)
    play(g, "I climb out through the window.")
    assert loc(g) == inn                                                 # a failed climb goes nowhere
    dice(monkeypatch, PARTIAL)
    evs, text = play(g, "I climb out through the window.")
    assert loc(g) == town and ents(g)[g.pc]["hp"] < hp and "bad landing" in text
    dice(monkeypatch, SUCCESS)
    evs, _ = play(g, "I climb out through the window.")                  # out of doors there is no window: an ordinary climb
    assert loc(g) == town and not [e for e in evs if e["kind"] == "move"]


def test_typed_moves_cannot_walk_through_walls(g, monkeypatch):
    wedge_door(g, monkeypatch)
    w = g.world()
    town, market = ents(g)[loc(g)]["parent"], site(g, "market")
    ctx = CTX | {"family": "climb"}
    rows = [("out of a held room with no way named", {"fx": "move", "entity": g.pc, "to": market, "cause": "x"}, "held_in"),
            ("the door as a window", {"fx": "move", "entity": g.pc, "to": town, "through": thing(g, "door")["id"], "cause": "x"}, "no_way"),
            ("the table as a window", {"fx": "move", "entity": g.pc, "to": town, "through": thing(g, "table")["id"], "cause": "x"}, "no_way"),
            ("a way out that is only a word", {"fx": "move", "entity": g.pc, "to": market, "via": "x", "cause": "x"}, "held_in"),
            ("an invented window", {"fx": "move", "entity": g.pc, "to": town, "through": "ITM-999999", "cause": "x"}, "no_way"),
            ("a window that leads across town", {"fx": "move", "entity": g.pc, "to": market, "through": "new:window", "cause": "x"}, "no_way")]
    for name, fx, code in rows:
        comp = FX.compile(w, [fx], ctx)
        assert [f.code for f in comp.findings] == [code] and not comp.events, name
    leg = next(e["id"] for e in T.fixed_to(g.state, thing(g, "door")["id"]))
    comp = FX.compile(w, [{"fx": "thing.take", "thing": leg, "cause": "x"}], CTX)   # what holds the door is not lying loose
    assert [f.code for f in comp.findings] == ["not_loose"] and not comp.events
    ok = FX.compile(w, [{"fx": "move", "entity": g.pc, "to": town, "through": "new:window", "cause": "x"}], ctx)
    assert ok.accepted == [0]                                            # the lawful way out compiles


def test_someone_outside_is_kept_out_by_a_fast_hold_and_someone_inside_pulls_it_free(g, monkeypatch):
    inn = loc(g)
    inside = sorted(p["id"] for p in g.world().present())
    outsider = next(k for k, e in sorted(ents(g).items()) if e.get("type") == "npc" and e.get("loc") == site(g, "market"))
    door, leg = wedge_door(g, monkeypatch)
    send(monkeypatch, {outsider: inn} | {i: inn for i in inside})
    play(g, "I wait an hour.")
    assert loc(g, outsider) != inn and thing(g, "door")["state"] == {"held": "fast"}     # kept out; nothing gave way
    send(monkeypatch, {outsider: loc(g, outsider), inside[0]: site(g, "market")} | {i: inn for i in inside[1:]})
    evs, _ = play(g, "I wait an hour.")
    freed = [e for e in evs if e["kind"] == "alter" and e["payload"]["by"] == inside[0]]
    moved = [e["seq"] for e in evs if e["kind"] == "move" and e["payload"]["entity"] == inside[0]]
    assert len(freed) == 2 and moved and max(e["seq"] for e in freed) < moved[0]          # freed first, then out
    assert not thing(g, "door").get("state") and ents(g)[leg].get("fixed_to") is None and ents(g)[leg]["loc"] == inn
    assert [e["id"] for e in T.loose(g.state, inn)] == [leg] and not canon_problems(g.state)
    comp = FX.compile(g.world(), [{"fx": "thing.secure", "thing": door, "with": leg, "use": "wedge", "hold": "fast", "cause": "x"}], CTX)
    assert [f.code for f in comp.findings] == ["lacks"] and not comp.events      # on the floor is not in hand
    evs, text = play(g, "I pick up the table leg.")                      # what was left on the floor can be used again
    assert carried(g) == [leg] and "pick up" in text.lower()
    play(g, "I wedge the table leg under the door.")
    assert thing(g, "door")["state"] == {"held": "fast"}


def test_a_loose_hold_gives_way_to_a_shove_from_outside(g, monkeypatch):
    inn = loc(g)
    inside = sorted(p["id"] for p in g.world().present())
    outsider = next(k for k, e in sorted(ents(g).items()) if e.get("type") == "npc" and e.get("loc") == site(g, "market"))
    door, leg = wedge_door(g, monkeypatch, hold=(5, 4))
    assert thing(g, "door")["state"] == {"held": "loose"}
    send(monkeypatch, {outsider: inn} | {i: inn for i in inside})
    evs, _ = play(g, "I wait an hour.")
    assert loc(g, outsider) == inn and not thing(g, "door").get("state")
    assert [e["payload"]["by"] for e in evs if e["kind"] == "alter"] == [outsider, outsider]


# ---------- asked to go and look ----------

SEEDS = ("cc-m1", "a1", "a2", "a3", "a4", "a5", "a6", "a7")


def ask(g):
    npc = g.world().present()[0]
    before = npc["loc"]
    evs, text = play(g, f"I ask the {npc['role']} to go and look at the noise outside.")
    went = [e for e in evs if e["kind"] == "move" and e["payload"]["entity"] == npc["id"]]
    assert bool(went) == (loc(g, npc["id"]) != before)
    return npc["id"], bool(went), text


def test_a_stranger_with_nothing_to_hear_does_not_go_because_they_were_asked():
    assert [ask(game(s))[1] for s in SEEDS] == [False] * len(SEEDS)


def test_a_real_noise_nearby_moves_some_and_not_others(monkeypatch):
    dice(monkeypatch, SUCCESS)
    went = {}
    for s in SEEDS:
        g = game(s)
        inn = loc(g)
        go(g, "market")
        play(g, "I smash the crate.")
        go(g, "inn")
        assert FX.heard_nearby(g.state, inn, g.state["clock"], PSY.PS["go_look_heard_minutes"])
        npc, went[s], _text = ask(g)
        if went[s]:
            assert loc(g, npc) == ents(g)[inn]["parent"]
            play(g, "I wait 10 minutes.")
            assert loc(g, npc) != inn                                    # the opening lasts a while: they are not back at once
    assert 0 < sum(went.values()) < len(SEEDS), went                     # their decision: neither all nor none


def test_what_is_heard_is_bounded_by_place_and_time(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    inn, now = loc(g), g.state["clock"]
    play(g, "I break a leg off the table.")
    assert not FX.heard_nearby(g.state, inn, g.state["clock"], 15)        # done in the room: seen there, not a noise outside
    assert FX.heard_nearby(g.state, site(g, "market"), g.state["clock"], 15)   # but heard from the market
    assert not FX.heard_nearby(g.state, site(g, "market"), g.state["clock"] + 60, 15)   # and not an hour later
    other = next(k for k, e in ents(g).items() if e.get("type") == "loc" and e.get("kind") in ("town", "village", "city") and k != ents(g)[inn]["parent"])
    assert not FX.heard_nearby(g.state, other, g.state["clock"], 15)      # nor in another town


def test_the_pcs_own_plan_is_not_a_request_to_anyone():
    from runtime import interpret as IP
    for line in ("I will go and look outside.", "I might go and look at the noise outside myself.", "I'm going to check on that noise outside.",
                 "We should go and see what that noise outside is."):
        assert IP._request_clause(line) is None, line
    for line in ("Go and look outside.", "Could you go and look at the noise outside?", "To go and look at the noise outside"):
        assert IP._request_clause(line) == "go_look", line


@pytest.mark.parametrize("line", ["I tell the innkeeper I might go and look at the noise outside myself.",
                                  "I ask the innkeeper whether anyone went to look at the noise outside yesterday.",
                                  '"Nobody should go and look outside," I say.',
                                  "I ask the innkeeper to take a look at my watch."])
def test_words_that_do_not_ask_send_nobody(monkeypatch, line):
    dice(monkeypatch, SUCCESS)
    g = game("a2")                                                       # a seed whose innkeeper does go when really asked
    go(g, "market")
    play(g, "I smash the crate.")
    go(g, "inn")
    npc = g.world().present()[0]["id"]
    g.play(line)
    assert loc(g, npc) == loc(g)


def test_replay_of_a_whole_escape_matches(monkeypatch):
    dice(monkeypatch, SUCCESS)
    g = game("a2")
    go(g, "market")
    play(g, "I smash the crate.")
    go(g, "inn")
    npc, went, _ = ask(g)
    assert went
    wedge_door(g, monkeypatch)
    play(g, "I wait 30 minutes.")
    assert loc(g, npc) != loc(g)                                         # back from looking, and shut out
    play(g, "I climb out through the window.")
    assert project.records(project.replay(g.store.events())) == project.records(g.state) and not canon_problems(g.state)


def test_no_hold_lasts_for_ever_against_the_people_whose_door_it_is(g, monkeypatch):
    """The PC wedges the inn and leaves by the window. For an hour the door holds; after that the innkeeper, whose home it
    is, pulls it free, so nobody (the PC included) is shut out for good."""
    inn = loc(g)
    keeper = next(p["id"] for p in g.world().present() if p["role"] == "innkeeper")
    wedge_door(g, monkeypatch)
    play(g, "I climb out through the window.")
    play(g, "I wait 30 minutes.")
    assert thing_at(g, inn, "door")["state"] == {"held": "fast"} and not CON.entry(g.state, g.pc, ents(g)[inn], g.state["clock"])[0]
    evs, _ = play(g, "I wait 2 hours.")
    assert not thing_at(g, inn, "door").get("state") and [e["payload"]["by"] for e in evs if e["kind"] == "alter"][:1] == [keeper]
    assert CON.entry(g.state, g.pc, ents(g)[inn], g.state["clock"])[0] and not canon_problems(g.state)


def test_a_window_held_shut_is_no_way_out_and_costs_no_landing(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, "I bar the window with the table leg.")
    assert thing(g, "window")["state"] == {"held": "fast"}
    inn, hp = loc(g), ents(g)[g.pc]["hp"]
    for faces in (PARTIAL, SUCCESS):
        dice(monkeypatch, faces)
        evs, text = play(g, "I climb out through the window.")
        assert loc(g) == inn and ents(g)[g.pc]["hp"] == hp and "held shut" in text
        assert not [e for e in evs if e["kind"] in ("move", "damage")]


def test_a_barred_window_does_not_swing_open(g, monkeypatch):
    """Opening a held window is refused, not told as done (PR #6 review: narration contradicted canon)."""
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, "I bar the window with the table leg.")
    evs, text = play(g, "I open the window.")
    assert "swings open" not in text and "will not move" in text
    assert thing(g, "window")["state"] == {"held": "fast"}


def test_another_leg_off_the_table_is_not_the_wedge_under_the_door(g, monkeypatch):
    door, leg = wedge_door(g, monkeypatch)
    play(g, "I pull another leg off the table.")
    assert thing(g, "door")["state"] == {"held": "fast"} and thing(g, "table")["parts"] == {"leg": 2}
    assert ents(g)[leg]["fixed_to"] == door and len(carried(g)) == 1
    play(g, "I pull the table leg out from under the door.")             # and the wedge still comes out when asked for
    assert not thing(g, "door").get("state") and len(carried(g)) == 2


@pytest.mark.parametrize("named, other", [("window", "door"), ("door", "window")])
def test_pulling_the_leg_from_under_one_fixture_leaves_the_other_held(g, monkeypatch, named, other):
    """Door and window both held with table legs: the line names which one is freed, whichever leg is oldest."""
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, "I break a leg off the table.")
    first, second = (other, named)                         # the other fixture is held first, so its leg is the oldest match
    play(g, f"I bar the {first} with the table leg.")
    play(g, f"I bar the {second} with the table leg.")
    assert thing(g, "door")["state"] == {"held": "fast"} and thing(g, "window")["state"] == {"held": "fast"}
    evs, text = play(g, f"I pull the table leg out from under the {named}.")
    assert not (thing(g, named).get("state") or {}).get("held")
    assert thing(g, other)["state"] == {"held": "fast"} and len(carried(g)) == 1
    assert not canon_problems(g.state)
    play(g, f"I pull the table leg out from under the {other}.")           # and the other still comes free when named
    assert not (thing(g, other).get("state") or {}).get("held") and len(carried(g)) == 2


def test_naming_a_fixture_that_holds_nothing_frees_no_other(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, "I bar the door with the table leg.")
    play(g, "I pull the table leg out from under the window.")
    assert thing(g, "door")["state"] == {"held": "fast"} and carried(g) == []


def test_smashing_a_held_door_frees_the_hold_and_the_wedge(g, monkeypatch):
    door, leg = wedge_door(g, monkeypatch)
    play(g, "I smash the door.")
    d = thing(g, "door")
    assert d.get("condition") == "broken"
    assert not (d.get("state") or {}).get("held")                        # a broken door holds nothing shut
    assert ents(g)[leg].get("fixed_to") is None and not (ents(g)[leg].get("state") or {}).get("use")
    assert T.hold(g.state, d["loc"]) is None and not canon_problems(g.state)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


@pytest.mark.parametrize("what", ["door", "window"])
def test_a_broken_fixture_cannot_be_barred_again(g, monkeypatch, what):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, f"I smash the {what}.")
    assert thing(g, what)["condition"] == "broken"
    evs, text = play(g, f"I bar the {what} with the table leg.")
    assert not (thing(g, what).get("state") or {}).get("held") and not [e for e in evs if e["kind"] == "alter"]
    assert "broken" in text and T.hold(g.state, thing(g, what)["loc"]) is None and len(carried(g)) == 1
    assert not canon_problems(g.state)


def test_a_damaged_but_standing_fixture_can_still_be_barred(g, monkeypatch):
    dice(monkeypatch, SUCCESS)
    play(g, "I break a leg off the table.")
    play(g, "I bar the window with the table leg.")
    assert thing(g, "window")["state"] == {"held": "fast"}


@pytest.mark.parametrize("species,ale,level,gets_leg", [
    ("halfling", 13, "moderate", False),     # limit 13.4: a 14th unit is one too many, though the law's 20 would allow it
    ("halfling", 13, "realism", False),
    ("giantkin", 20, "moderate", True),      # limit 30: past the law's 20 and still room
    ("giantkin", 20, "realism", True),
    ("halfling", 13, "easy", True),          # peoples' frames do not apply here: the law's own limit stands
])
def test_a_leg_taken_off_a_table_is_weighed_against_the_pcs_own_carrying_limit(monkeypatch, species, ale, level, gets_leg):
    from runtime import difficulty as D
    t = itertools.count()
    real = time.time
    monkeypatch.setattr(time, "time", lambda: real() + 30 * next(t))
    dice(monkeypatch, SUCCESS)
    brief = copy.deepcopy(BRIEF)
    brief["protagonist"]["species"] = species
    brief["inventory"] = {"copper": 20, "ale": ale}
    g = turn.Game.create(":memory:", brief, "cc-carry", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    D.set_level(g, level)
    assert ents(g)[g.pc]["inventory"]["ale"] == ale
    play(g, "I break a leg off the table.")
    assert bool(carried(g)) is gets_leg, (species, level, ents(g)[g.pc]["inventory"])
    assert not canon_problems(g.state)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


@pytest.mark.parametrize("line", ["I take the table.", "I grab the table."])
def test_naming_the_table_never_picks_up_its_loose_leg(g, monkeypatch, line):
    """Review: a loose table leg on the floor was taken by 'I take the table.' (any word of its name counted as its
    head), moving the leg into the PC's hands. A loose part is named by its head noun: 'the table leg', 'the leg'."""
    inn = loc(g)
    inside = sorted(p["id"] for p in g.world().present())
    outsider = next(k for k, e in sorted(ents(g).items()) if e.get("type") == "npc" and e.get("loc") == site(g, "market"))
    door, leg = wedge_door(g, monkeypatch)
    send(monkeypatch, {outsider: loc(g, outsider), inside[0]: site(g, "market")} | {i: inn for i in inside[1:]})
    play(g, "I wait an hour.")
    assert [e["id"] for e in T.loose(g.state, inn)] == [leg]
    play(g, line)
    assert carried(g) == [] and [e["id"] for e in T.loose(g.state, inn)] == [leg]      # the leg still lies there
    play(g, "I pick up the leg.")
    assert carried(g) == [leg]                                                          # its own head noun still names it


def test_the_settle_cap_never_commits_half_a_door_release(g, monkeypatch):
    """Review: the cap on events per settle cut between a release's two halves (the door freed, the wedge still fixed
    to it), which left a door neither held nor free of its wedge. A release is kept whole or not at all."""
    from runtime import autonomy as AUT
    inn = loc(g)
    wedge_door(g, monkeypatch)
    play(g, "I climb out through the window.")
    play(g, "I wait 30 minutes.")
    st, t0 = copy.deepcopy(g.state), g.state["clock"]
    t1 = t0 + 180
    full = AUT.settle(st, g.region, g.pc, t0, t1, g.seed)
    first = next(i for i, e in enumerate(full) if e.get("kind") == "alter" and "state.held" in str(e.get("changes")))
    monkeypatch.setitem(AUT.AU, "max_events_per_settle", first + 1)   # the cap falls between the release's two halves
    got = AUT.settle(st, g.region, g.pc, t0, t1, g.seed)
    door = [e for e in got if e.get("kind") == "alter" and "state.held" in str(e.get("changes"))]
    wedge = [e for e in got if e.get("kind") == "alter" and "fixed_to" in str(e.get("changes"))]
    assert len(door) == len(wedge), (door, wedge)
    assert loc(g) != inn
