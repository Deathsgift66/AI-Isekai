"""Physical location consistency (batch W1-CU, owner directive: NPC movement and location consistency must pass every
acceptance scenario).

An NPC is in exactly one place at any time. Schedules, errands, curfew moves, the cells, deaths and arrivals keep `loc`
coherent across play in the PC's town, off-screen catch-up and travel; the PC meets people where canon says they are.

The campaigns here are offline (scripted narrator, no model), several seeds, a couple of thousand turns in all, with
travel, waits, long absences and returns. Every invariant is checked from the event log alone (`store.events()`),
replayed in seq order by a small tracker written here, never by the code under test:
* one place: each NPC's place follows only from their creation and their own moves, each move leaving from where the
  log last put them, and every move of theirs dated no earlier than their previous one (no two timelines);
* co-presence: an NPC who speaks with, hands something to, or is struck by the PC is where the PC is at that moment;
* the dead stay put: no move of a person dated after, or recorded after, their death;
* every change of place has a cause: a `move` naming the person, from where they were, by a known mode; a move between
  settlements is a walk home from the cells of another town, after the release and no faster than the road;
* the cells hold: nobody walks anywhere while held, only the watch carries them;
* nobody is touched in a far town before that town's catch-up has reached the day (D2 stage 1), and no turn of the
  campaign failed its invariants.
"""
import random

import pytest

from runtime import calendar as cal, cost as COST, llm, narration as N, project, region as R, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.world import _settlement

MODES = {"walk", "carried"}
SETTLEMENTS = ("city", "town", "village", "waypoint")


# ----------------------------------------------------------------------------- the scripted player

def _commit(g, kind, payload, parts=(), changes=()):
    """Commit one event of an existing kind as a turn (what psychology.decide('lend') or a lifecourse step stages): the
    W7 harness's way to set up a loan or a dying person without a model."""
    st, n = g.state, g.store.last_turn() + 1
    g._triples = []
    st, e = g._raw(st, kind, payload, st["clock"], st["clock"], n, parts=parts, changes=changes, summary="staged")
    g.store.commit_turn(request_id=None, turn=n, base_seq=g.state["seq"], events=[e], scene_text="(staged)", segments=[],
                        scene_meta={}, usage=[], response={})
    g.memory.after_commit(g._triples)
    g.state = st


def _loan(g, npc, qty, days):
    a, b = g.state["entities"][npc].get("inventory", {}).get("copper", 0), g.state["entities"][g.pc].get("inventory", {}).get("copper")
    if a < qty:
        return
    _commit(g, "transfer", {"itype": "copper", "qty": qty, "from": npc, "to": g.pc}, [(npc, "actor"), (g.pc, "target")],
            [(npc, "inventory.copper", "inc", a, a - qty), (g.pc, "inventory.copper", "inc", b, (b or 0) + qty)])
    oid = f"OI-{1 + max([int(k.split('-')[1]) for k in g.state['open_items']] or [0]):06d}"
    _commit(g, "promise", {"id": oid, "holder": g.pc, "counterparty": npc, "wording": f"Repay {qty} copper to {g.state['entities'][npc]['name']}.",
                           "due_t": g.state["clock"] + days * 1440}, [(g.pc, "target"), (npc, "actor")])


def _dying(g, k):
    d = cal.day(g.state["clock"])
    if g.state["entities"][k].get("illness"):
        return
    ill = {"name": "a failing heart", "remedy": None, "onset": d - 60, "stage": "dying", "dying_since": d - 1, "treated_until": None}
    _commit(g, "life", {"entity": k, "step": "dying"}, [(k, "actor")], [(k, "illness", "set", None, ill)])


def campaign(seed: str, turns: int, rng_seed: int = 0):
    """An offline campaign: a scripted player who errands about town, talks, gives and buys, borrows, brawls and
    pickpockets, waits, travels to other towns, stays away for weeks and comes back, while townsfolk fall ill and die.
    Returns (game, failed turn reasons)."""
    from runtime import lifecourse as LIFE
    bands = LIFE.LC["bands"]
    LIFE.LC["bands"] = [dict(x, onset_yearly=min(1.0, 4 * x["onset_yearly"])) for x in bands]   # more illness, more deaths
    try:
        return _campaign(seed, turns, rng_seed)
    finally:
        LIFE.LC["bands"] = bands


def _campaign(seed: str, turns: int, rng_seed: int):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    failed = []
    real = g.store.fail_request

    def keep(request_id, reason, response=None):
        if reason.startswith("invariant") or reason.startswith("stage"):
            failed.append(reason)
        return real(request_id, reason, response)
    g.store.fail_request = keep
    rng = random.Random(f"{seed}:{rng_seed}")
    home = _settlement(g.region, g.state["entities"][g.pc]["loc"])
    towns = [s["id"] for s in g.region["settlements"] if s.get("kind") != "waypoint"]
    for i in range(turns):
        st = g.state
        here = _settlement(g.region, st["entities"][g.pc]["loc"]) or home
        try:
            sites = [x["id"] for x in R.settlement_of(g.region, here)["sites"] if x["id"] in st["entities"]]
        except KeyError:
            sites = []
        people = [e for e in g.world().present()]
        roll = rng.random()
        if people and rng.random() < 0.06:                  # the hard cases: a debt, a dying neighbour, a brawl, a theft
            p = rng.choice(people)
            what = rng.random()
            if what < 0.35:
                _loan(g, p["id"], rng.randint(2, 6), rng.randint(1, 6))
            elif what < 0.6:
                _dying(g, p["id"])
            elif what < 0.8:
                g.play(f"I punch {p['name'].split()[0]}")
            else:
                g.play(f"I pickpocket {p['name'].split()[0]}")
            continue
        if roll < 0.04:                                     # a journey to another town (sometimes a long stay there)
            dest = rng.choice([t for t in towns if t != here] or [home])
            g.play(f"go to {st['entities'][dest]['name']}")
            if rng.random() < 0.3:
                g.play(f"wait {rng.randint(2, 3)} days")
        elif roll < 0.07:
            g.play(f"wait {rng.randint(1, 3)} days")
        elif roll < 0.30 and sites:
            g.play(f"go to {st['entities'][rng.choice(sites)]['name']}")
        elif roll < 0.45 and people:
            p = rng.choice(people)
            g.play(f"give 1 copper to {p['name'].split()[0]}")
        elif roll < 0.60 and people:
            g.play(rng.choice(['"Good day to you."', '"What news?"', '"How is trade?"', '"Do you know this town well?"']))
        elif roll < 0.68 and people:
            g.play(f"buy bread from {rng.choice(people)['name'].split()[0]}")
        elif roll < 0.85:
            g.play(f"wait {rng.randint(1, 5)} hours")
        elif roll < 0.92:
            g.play("wait until morning")
        else:
            g.play("look around")
    return g, failed


# ----------------------------------------------------------------------------- the log oracle

def track(events: list[dict], roads=None) -> dict:
    """Replay places from the log alone. Returns the findings per invariant (empty lists when all hold)."""
    kinds = {}
    loc, dead_t, dead_seq, last_move_t, jailed, home = {}, {}, {}, {}, {}, {}
    out = {"two_places": [], "co_presence": [], "dead_move": [], "uncaused": [], "teleport": [], "cells": [],
           "far_order": [], "dead_acts": []}
    pcs = set()
    place_of = {}                                        # loc -> settlement (from create_entity of places)
    # the PC's settlements in each turn (where it began and where it ended): the level of detail that runs a day at a time
    near, cur = {}, None
    for e in events:
        if e["kind"] == "create_entity" and e["payload"]["entity"].get("type") == "loc":
            ent = e["payload"]["entity"]
            place_of[ent["id"]] = ent["id"] if ent.get("kind") in SETTLEMENTS else ent.get("parent")
        if e["kind"] == "create_entity" and e["payload"]["entity"].get("type") == "pc":
            cur = place_of.get(e["payload"]["entity"].get("loc"))
        near.setdefault(e["turn"], {cur})
        if e["kind"] == "move" and e["payload"]["entity"].startswith("PC-"):
            cur = place_of.get(e["payload"]["to"])
        near[e["turn"]].add(cur)
    seen_t, seen_far = {}, {}
    for e in events:
        p = e["payload"]
        if e["kind"] == "create_entity":
            ent = p["entity"]
            kinds[ent["id"]] = ent.get("type")
            if ent.get("type") in ("npc", "pc"):
                loc[ent["id"]] = ent.get("loc")
                home[ent["id"]] = place_of.get(ent.get("home_loc") or ent.get("loc"))
                if ent["type"] == "pc":
                    pcs.add(ent["id"])
            continue
        touched = {x["id"] for x in e["participants"]} | {c["entity"] for c in e["changes"]} | \
            ({p.get("entity")} if e["kind"] == "learn" else set())
        for x in sorted(touched):
            if kinds.get(x) != "npc":
                continue
            # a far town's people: what is recorded about them while the PC is elsewhere comes in date order, and nothing
            # dated before it is recorded about them afterwards (no catch-up back-fills a past already acted on)
            far = home.get(x) not in near[e["turn"]]
            if x in seen_far and e["t_start"] < seen_far[x][0]:
                out["far_order"].append((e["seq"], e["kind"], x, e["t_start"], "after far", seen_far[x]))
            elif far and x in seen_t and e["t_start"] < seen_t[x][0]:
                out["far_order"].append((e["seq"], e["kind"], x, e["t_start"], "after", seen_t[x]))
            if seen_t.get(x, (-1,))[0] <= e["t_start"]:
                seen_t[x] = (e["t_start"], e["seq"])
            if far and seen_far.get(x, (-1,))[0] <= e["t_start"]:
                seen_far[x] = (e["t_start"], e["seq"])
        acting = {x["id"] for x in e["participants"] if x["role"] in ("actor", "witness")} | ({p.get("entity")} if e["kind"] == "learn" else set())
        for x in sorted(acting):
            if x in dead_t and e["kind"] != "status_change" and e["t_start"] > dead_t[x]:
                out["dead_acts"].append((e["seq"], e["kind"], x))
        for c in e["changes"]:
            if c["path"] == "loc" and kinds.get(c["entity"]) in ("npc", "pc"):
                who = c["entity"]
                if e["kind"] != "move" or p.get("entity") != who or p.get("to") != c["after"] or p.get("mode") not in MODES:
                    out["uncaused"].append((e["seq"], e["kind"], who))
                if c["before"] != loc.get(who):
                    out["two_places"].append((e["seq"], who, "left from", c["before"], "but was at", loc.get(who)))
                if who in dead_t and (e["t_start"] > dead_t[who] or e["seq"] > dead_seq[who]):
                    out["dead_move"].append((e["seq"], who))
                if who in last_move_t and e["t_start"] < last_move_t[who]:
                    out["two_places"].append((e["seq"], who, "moved at", e["t_start"], "before an earlier-recorded move at", last_move_t[who]))
                if kinds.get(who) == "npc":
                    held = jailed.get(who)
                    if held and held[1] > e["t_start"] and p.get("mode") != "carried":
                        out["cells"].append((e["seq"], who, "walks while held until", held[1]))
                    a, b = place_of.get(c["before"]), place_of.get(c["after"])
                    if a and b and a != b:            # between settlements: only the walk home after the cells, by road
                        rel = held[1] if held else None
                        road = roads(a, b) if roads else 0
                        if p.get("mode") != "walk" or rel is None or road is None or e["t_start"] < rel + road:
                            out["teleport"].append((e["seq"], who, c["before"], c["after"]))
                last_move_t[who] = e["t_start"]
                loc[who] = c["after"]
            if c["path"] == "jailed_until" and kinds.get(c["entity"]) == "npc":
                jailed[c["entity"]] = (e["t_start"], c["after"] or 0)
        if e["kind"] == "status_change" and p.get("to") == "dead":
            dead_t.setdefault(p["entity"], e["t_start"])
            dead_seq.setdefault(p["entity"], e["seq"])
        if e["kind"] in ("utterance", "transfer", "attempt", "damage") and e.get("location_id"):
            ids = {x["id"] for x in e["participants"]}
            if ids & pcs:
                for x in ids - pcs:
                    if kinds.get(x) == "npc" and loc.get(x) != e["location_id"]:
                        out["co_presence"].append((e["seq"], e["kind"], x, loc.get(x), e["location_id"]))
    return out


SEEDS = [("loc1", 0), ("loc2", 1), ("loc3", 2)]


@pytest.fixture(scope="module")
def campaigns():
    from runtime import security
    with pytest.MonkeyPatch.context() as mp:              # module scope: the per-test autouse patches do not apply yet
        mp.setitem(security.SR, "turns_per_minute", 10 ** 9)
        mp.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
        mp.setattr(COST, "admit", lambda *a, **k: None)   # the plan's monthly turn allowance is not under test
        return [campaign(s, 700, r) for s, r in SEEDS]


def test_the_campaigns_travel_wait_and_come_back(campaigns):
    """The scripted campaigns really cross the cases: journeys between towns, long absences, returns, deaths, moves."""
    for g, _ in campaigns:
        evs = g.store.events()
        pc_moves = [e for e in evs if e["kind"] == "move" and e["payload"]["entity"] == g.pc]
        towns = {_settlement(g.region, e["payload"]["to"]) for e in pc_moves}
        assert len(towns) >= 3 and g.store.last_turn() >= 650
        assert sum(1 for e in evs if e["kind"] == "advance" and e["payload"].get("from_day") is not None
                   and e["payload"]["to_day"] - e["payload"]["from_day"] >= 5) >= 2, "returns after an absence of days"
        assert sum(1 for e in evs if e["kind"] == "move" and e["payload"]["entity"] != g.pc) >= 50
    every = [e for g, _ in campaigns for e in g.store.events()]
    kinds = lambda k, **p: sum(1 for e in every if e["kind"] == k and all(e["payload"].get(a) == b for a, b in p.items()))  # noqa: E731
    assert kinds("status_change", to="dead") >= 3, "people die, at home and away"
    assert kinds("sentence") >= 1 and kinds("move", mode="carried") >= 1, "the watch carries someone to the cells"
    assert kinds("break_promise") + kinds("estate_close") + kinds("fulfil") >= 1, "a debt falls due"
    assert kinds("condition", status="healed") >= 1, "a wound heals"


def test_no_turn_of_the_campaigns_failed_its_invariants(campaigns):
    for g, failed in campaigns:
        assert failed == []


@pytest.mark.parametrize("which", ["two_places", "co_presence", "dead_move", "uncaused", "teleport", "cells", "far_order", "dead_acts"])
def test_location_invariants_hold_over_the_whole_log(campaigns, which):
    for g, _ in campaigns:
        assert track(g.store.events(), lambda a, b, g=g: R.travel_minutes(g.region, a, b, "foot"))[which] == []


def test_someone_the_pc_is_dealing_with_does_not_walk_off_at_the_end_of_that_turn():
    """The co-presence finding (seed loc3, turn 526 before the fix): a person answering the PC in a turn that took no time
    was moved off by their timetable at its end, then heard answering at the place they had left. Whoever the PC deals
    with in a turn stays to its end; everyone else keeps to the timetable (negative control)."""
    from runtime import autonomy as AUT, place as PL
    g = turn.Game.create(":memory:", BRIEF, "loc3", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    st = g.state
    here = st["entities"][g.pc]["loc"]
    people = [p for p in g.world().present()]
    t0 = st["clock"]
    t1 = next(t for t in range(t0 + 60, t0 + 3 * 1440, 60)
              if any(PL.scheduled(p, t, g.region, st, here) not in (None, here) for p in people))
    walker = next(p["id"] for p in people if PL.scheduled(p, t1, g.region, st, here) not in (None, here))
    moves = lambda props: {p["payload"]["entity"] for p in props if p.get("kind") == "move"}  # noqa: E731
    assert walker in moves(AUT.settle(st, g.region, g.pc, t0, t1, g.seed))
    assert walker not in moves(AUT.settle(st, g.region, g.pc, t0, t1, g.seed, engaged={walker}))
    others = moves(AUT.settle(st, g.region, g.pc, t0, t1, g.seed)) - {walker}
    assert others <= moves(AUT.settle(st, g.region, g.pc, t0, t1, g.seed, engaged={walker}))


def test_under_a_curfew_the_pc_is_kept_off_the_lanes_as_townsfolk_are():
    """I4 deferred item 2 (SIM-08): townsfolk in the lanes after the curfew count as abroad (watch.abroad); the PC was
    barred from sites but free to walk the streets. Now the lanes are closed to both; in daylight, or with no curfew, they
    are open (negative controls); an exempt house (the inn) and the PC's own room stay open at night."""
    from runtime import consistency as CON, watch as WATCH
    from runtime.tests.test_d6_laws import game as d6_game, town as d6_town, with_laws
    g = d6_game("d6k")
    st = with_laws(g, g.state, "watch")
    here = d6_town(g)
    lanes = st["entities"][here] | {"id": here}
    night = (cal.day(st["clock"]) + 1) * cal.MIN_PER_DAY + 22 * 60
    noon = (cal.day(st["clock"]) + 1) * cal.MIN_PER_DAY + 12 * 60
    law = WATCH.curfew_law(st, g.region, here, night)
    assert law, "a curfew is in force tonight"
    assert WATCH.abroad(st, {}, here, law), "the rule townsfolk live by: the lanes are abroad"
    ok, why = CON.entry(st, g.pc, lanes, night)
    assert not ok and "curfew" in why
    assert CON.entry(st, g.pc, lanes, noon)[0] and CON.entry(g.state, g.pc, lanes, night)[0]
    inn = next((s for s in st["entities"].values() if s.get("type") == "loc" and s.get("parent") == here and s.get("kind") in law["exempt_kinds"]
                and s.get("hours", "always") == "always" and s.get("access", "public") == "public"), None)
    if inn:
        assert CON.entry(st, g.pc, inn, night)[0]


def test_a_town_peopled_on_first_arrival_has_its_households():
    """I4 deferred item 1 (D5): a town peopled when the PC first arrives has married, widowed and single people as a
    seeded town does, every couple mutual and of the same town, drawn on the town's own stream: the starting town's
    seed commit (and the golden fixtures) do not move."""
    from runtime import offscreen as OFF, scale as SCALE
    shares = []
    for seed in ("hh1", "hh2", "hh3", "hh4"):
        g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        home = _settlement(g.region, g.state["entities"][g.pc]["loc"])
        for s in g.region["settlements"]:
            if s["id"] == home or not s.get("sites"):
                continue
            people = SCALE.populate(g.state, s, g.seed)
            again = SCALE.populate(g.state, s, g.seed)
            assert people == again                         # a pure function of (seed, settlement, existing ids)
            by = {p["id"]: p for p in people}
            for p in people:
                if p.get("partner"):
                    assert by[p["partner"]]["partner"] == p["id"]
            st = {**g.state, "entities": {**g.state["entities"], **by}}
            shares += [OFF.marital_status(st, k) for k in by if by[k].get("role") != "child"]
    assert "married" in shares and len(set(shares)) >= 3, sorted(set(shares))


def test_the_campaigns_replay_to_the_same_world(campaigns):
    for g, _ in campaigns:
        assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_canon_places_match_the_tracker_at_the_end(campaigns):
    """Every NPC's canon `loc` is the place the log's own moves put them: nothing moved anyone silently."""
    for g, _ in campaigns:
        evs = g.store.events()
        loc = {}
        for e in evs:
            if e["kind"] == "create_entity" and e["payload"]["entity"].get("type") in ("npc", "pc"):
                loc[e["payload"]["entity"]["id"]] = e["payload"]["entity"].get("loc")
            for c in e["changes"]:
                if c["path"] == "loc" and c["entity"] in loc:
                    loc[c["entity"]] = c["after"]
        assert {k: g.state["entities"][k].get("loc") for k in loc} == loc
