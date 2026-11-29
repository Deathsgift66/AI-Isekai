"""Phase 47: Realism over long play. A hard-mode life (the life-soak player, plus eating, sleeping and travel) breaks no
invariant and replays; a sensible player who eats daily, sleeps nightly and buys food before travel never collapses over
thirty days; a negligent one does suffer."""
import collections
import copy
import random
import re

import pytest

from runtime import calendar as cal, llm, narration as N, project, region as R, survival as SURV, turn
from runtime.tests.test_life_soak import HARD, line as life_line
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_survival_switch import _fast, nearest_town, site  # noqa: F401 - the fixture is autouse
from runtime.tests.test_things_m1 import canon_problems

COIN_KINDS = {"discover", "economy", "wage", "tax", "upkeep", "world", "create_entity", "consume"}   # consume: a toll, a bed, a theft


def realism(seed, copper=None):
    b = copy.deepcopy(BRIEF)
    b["difficulty"] = "realism"
    if copper:
        b["inventory"] = {"copper": copper}
    return turn.Game.create(":memory:", b, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def coin(st):
    return sum((e.get("inventory") or {}).get("copper", 0) or 0 for e in st["entities"].values())


def hard_line(g, rng, i):
    if SURV.on_road(g.state, g.pc):
        return rng.choice(["go on", "go on", "I make camp and sleep.", "I eat some bread.", "turn back", "I look around."])
    roll = rng.random()
    if roll < 0.08:
        return f"I travel to {nearest_town(g, far=rng.random() < 0.3)[1]}."
    if roll < 0.18:
        return rng.choice(["I eat some bread.", "I buy a meal.", "I sleep.", "I go to bed and sleep until morning.", "/status",
                           "I forage for food.", "I wait 2 days."])
    return life_line(g, rng, i)


def soak(seed, n):
    rng = random.Random(f"hard:{seed}")
    g = realism(seed)
    issues, kinds = [], collections.Counter()
    for i in range(n):
        ln = hard_line(g, rng, i)
        st0 = g.state
        c0, t0, s0 = coin(st0), st0["clock"], st0["seq"]
        try:
            r = g.play(ln)
            if r.kind == "confirm":
                r = g.play(rng.choice(["yes", "yes", "stages"]))
        except Exception as e:                              # noqa: BLE001 - the soak records it
            issues.append(("CRASH", i, ln, repr(e)))
            break
        kinds[r.kind] += 1
        st = g.state
        ek = [e["kind"] for e in g.store.events(s0 + 1)]
        if not (r.text or "").strip():
            issues.append(("EMPTY", i, ln))
        if st["clock"] < t0:
            issues.append(("CLOCK_BACK", i, ln))
        cp = canon_problems(st)
        if cp:
            issues.append(("CANON", i, ln, cp[:2]))
        for e in st["entities"].values():
            for k, q in (e.get("inventory") or {}).items():
                if not isinstance(q, int) or q < 0:
                    issues.append(("NEG_INV", i, ln, e["id"], k, q))
        if coin(st) != c0 and not set(ek) & COIN_KINDS:
            issues.append(("COIN", i, ln, c0, coin(st), ek))
        if st["entities"].get(st["entities"][g.pc].get("loc"), {}).get("type") != "loc":
            issues.append(("PC_NOWHERE", i, ln))
        if r.kind == "turn" and re.search(r"\bNone\b|\{[a-z_]+\}|NPC-\d|LOC-\d|ITM-\d|PC-\d", r.text):
            issues.append(("ID_LEAK", i, ln, r.text[:200]))           # raw ids or template holes: hard
        elif r.kind == "turn" and re.search(r"\byou (was|is)\b|\bthe the\b", r.text):
            issues.append(("GRAMMAR", i, ln, r.text[:200]))           # the speech realiser's wording (not this phase's): reported
        if r.kind == "error":
            issues.append(("KIND_error", i, ln, r.text[:120]))
        if st["entities"][g.pc].get("status", "alive") != "alive":
            issues.append(("DEAD", i, ln))
        if (g.store.get_meta("incidents") or []) and any("survival" in x.get("request_id", "") for x in g.store.get_meta("incidents")):
            issues.append(("STEP_FAILED", i, ln, g.store.get_meta("incidents")[-1]))
            break
    try:
        ok = project.records(project.replay(g.store.events())) == project.records(g.state)
    except Exception as e:                                  # noqa: BLE001
        ok = repr(e)
    if ok is not True:
        issues.append(("REPLAY", ok))
    return g, kinds, issues


@pytest.mark.parametrize("seed", ["alpha", "beta", "gamma"])
def test_a_hard_mode_life_of_150_turns_breaks_nothing(seed):
    g, kinds, issues = soak(seed, 150)
    hard = [x for x in issues if x[0] in (HARD - {"TEXT_LEAK"}) | {"ID_LEAK", "DEAD", "STEP_FAILED"}]
    assert not hard, hard[:5]
    assert kinds["turn"] >= 100, dict(kinds)
    assert SURV.record(g.state, g.pc)["mode"] == "on"


DAYS = 30


def sensible_day(g, home_name, day):
    """Eat in the morning and the evening, sleep at night, and once a week a round trip with bread bought first. A sensible
    player sets off only with the bread in the pack (a stall can be unattended) and eats on getting back to the inn."""
    lines = ["I buy a meal.", "I wait 4 hours."]
    if day % 7 == 3:
        town = nearest_town(g)[1]
        lines += [f"I go to {site(g, 'market')['name']}.", "I buy two loaves of bread.",
                  ("TRIP", [f"I travel to {town}.", "yes", "I eat some bread.", f"I travel to {home_name}.", "yes"]),
                  f"I go to {site(g, 'inn')['name']}.", "I buy a meal."]
    lines += ["I wait until evening.", "I buy a meal.", "I sleep."]           # "I sleep" in the evening is the night
    return lines


def sensible_lines(g, home_name, day):
    for ln in sensible_day(g, home_name, day):
        if isinstance(ln, tuple):                                             # the trip: only with food for the road
            if (g.state["entities"][g.pc].get("inventory") or {}).get("bread", 0) >= 2:
                yield from ln[1]
        else:
            yield ln


@pytest.mark.parametrize("seed", ["s1", "s2", "s3", "s4", "s5"])
def test_a_sensible_player_never_collapses_in_thirty_days(seed):
    g = realism(seed, copper=200)
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])["name"]
    start, worst, day, trips = g.state["clock"], "well-fed", 0, 0
    order = [n for n, _ in SURV.H["stages"]]
    while g.state["clock"] < start + DAYS * cal.MIN_PER_DAY and day < 2 * DAYS:
        for ln in sensible_lines(g, home, day):
            trips += ln.startswith("I travel to")
            r = g.play(ln)
            assert r.kind != "error", (ln, r.text)
            stage = SURV.record(g.state, g.pc)["fed_stage"]
            worst = max(worst, stage, key=order.index)
        day += 1
    rec = SURV.record(g.state, g.pc)
    assert rec["collapses"] == 0 and order.index(worst) <= order.index("hungry"), (worst, rec)
    assert g.state["clock"] >= start + DAYS * cal.MIN_PER_DAY and trips >= 4      # the weekly road is really walked
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


@pytest.mark.parametrize("seed", ["s1", "s2"])
def test_a_negligent_player_suffers(seed):
    g = realism(seed, copper=200)
    start, worst_pen = g.state["clock"], 0
    while g.state["clock"] < start + 20 * cal.MIN_PER_DAY:
        for ln in ["I wait 9 hours.", "I look around.", "I wait 9 hours."]:
            g.play(ln)
            worst_pen = min(worst_pen, SURV.roll_mod(g.state, g.pc)[0])
    rec = SURV.record(g.state, g.pc)
    assert worst_pen == -2 and (rec["collapses"] >= 1 or rec["fed_stage"] == "starving")
    assert g.state["entities"][g.pc].get("status", "alive") == "alive"
