"""A day in the life: a player living in the world for days in ordinary words, with invariants checked every turn.

Hard invariants (must hold on every turn of every seed): no exception and no failed turn, every item in exactly one
place, no negative holdings, coin only changes through an event that says so, the PC is always somewhere, no raw ids or
template holes in the shown text, the clock never runs back, and the campaign replays to the same state.
"""
import collections
import itertools
import random
import re
import time

import pytest

from runtime import llm, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_things_m1 import canon_problems

HARD = {"CRASH", "KIND_error", "EMPTY", "CLOCK_BACK", "CANON", "NEG_INV", "COIN", "PC_NOWHERE", "TEXT_LEAK", "REPLAY", "BUY_NO_SALE",
        "SPEECH_NO_UTTERANCE"}

def coin(st): return sum((e.get("inventory") or {}).get("copper", 0) or 0 for e in st["entities"].values())

def line(g, rng, day_turn):
    E = g.state["entities"]; pc = E[g.pc]; here = E[pc["loc"]]
    present = [p for p in g.world().present()]
    roles = [p["role"] for p in present]
    town = here.get("parent") or here["id"]
    sites = [e for e in E.values() if e.get("type") == "loc" and e.get("parent") == town and e["id"] != here["id"]]
    inv = {k: v for k, v in (pc.get("inventory") or {}).items() if v}
    opts = ["I look around.", "I wait a while.", "I listen to the talk in the room.", "I sit down and rest for an hour.",
            "What time is it?", "I check what I'm carrying.", "I think about what to do next."]
    if sites:
        s = rng.choice(sites)["name"]
        opts += [f"I go to {s}.", f"I walk over to {s}.", f"I head to {s} to see what's there."]
    if here.get("parent"): opts += ["I go outside.", "I step out for some air."]
    for r in roles:
        opts += [f"I greet the {r}.", f'I ask the {r} "How is business today?"', f'I ask the {r} "Is there any work going?"',
                 f'I say to the {r} "Cold morning, isn\'t it?"', f'I ask the {r} "What news is there in town?"',
                 f'I ask the {r} "Do you remember me?"', f'I ask the {r} "Who should I talk to about a place to sleep?"',
                 f"I thank the {r} and nod.", f'I tell the {r} "I am new here and looking for honest work."']
    if "innkeeper" in roles:
        opts += ["I buy an ale.", "I buy a meal.", "I order a meal and eat it.", 'I ask the innkeeper "How much for a bed tonight?"',
                 "I pay for a room for the night.", "I go to bed and sleep until morning.", "I drink my ale slowly and watch the room."]
    if any(r in roles for r in ("stallholder", "baker", "trader", "merchant", "smith")):
        r = next(r for r in roles if r in ("stallholder", "baker", "trader", "merchant", "smith"))
        opts += ["I buy a loaf of bread.", "I buy a torch.", "I buy some rope.", f'I ask the {r} "What do you sell?"',
                 f"I ask the {r} how much the bread is.", "I buy two loaves of bread."]
        if inv.get("bread"): opts += [f"I sell a loaf of bread to the {r}.", "I eat some bread."]
    if "beggar" in roles: opts += ["I give 1 copper to the beggar.", "I give the beggar a coin."]
    opts += ["I pick up the stool and look under it.", "I open the door.", "I close the door.", "I look out of the window.",
             "I sit by the fire.", "I search the room.", "I wash my face.", "I stretch and yawn.", "I count my coins.",
             "I sleep.", "I wait until evening.", "I wait until morning."]
    return rng.choice(opts)

def run(seed, n):
    rng = random.Random(f"life:{seed}")
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    issues, kinds, last_npc = [], collections.Counter(), collections.deque(maxlen=6)
    for i in range(n):
        ln = line(g, rng, i); st0 = g.state; c0, t0, s0 = coin(st0), st0["clock"], st0["seq"]
        try: r = g.play(ln)
        except Exception as e:
            issues.append(("CRASH", i, ln, repr(e))); break
        if r.kind == "confirm":
            try: r = g.play("yes")
            except Exception as e: issues.append(("CRASH", i, ln + " /yes", repr(e))); break
        kinds[r.kind] += 1; st = g.state; evs = list(g.store.events(s0 + 1)); ek = [e["kind"] for e in evs]
        txt = r.text or ""
        if not txt.strip(): issues.append(("EMPTY", i, ln))
        if st["clock"] < t0: issues.append(("CLOCK_BACK", i, ln))
        cp = canon_problems(st)
        if cp: issues.append(("CANON", i, ln, cp[:2]))
        for e in st["entities"].values():
            for k, q in (e.get("inventory") or {}).items():
                if not isinstance(q, int) or q < 0: issues.append(("NEG_INV", i, ln, e["id"], k, q))
        if coin(st) != c0 and not set(ek) & {"discover", "economy", "wage", "tax", "upkeep", "world", "create_entity"}:
            issues.append(("COIN", i, ln, c0, coin(st), ek))
        loc = st["entities"][g.pc].get("loc")
        if st["entities"].get(loc, {}).get("type") != "loc": issues.append(("PC_NOWHERE", i, ln, loc))
        if r.kind == "turn":
            if "nothing that lasts comes of it" in txt: issues.append(("FILLER", i, ln, txt[:120]))
            if re.search(r"\byou (was|is)\b|\bthe the\b|\ba a\b|\bNone\b|\{[a-z_]+\}|NPC-\d|LOC-\d|ITM-\d|PC-\d", txt): issues.append(("TEXT_LEAK", i, ln, txt[:200]))
            if re.match(r"You buy", txt) and "transfer" not in ek and "sells" not in txt: issues.append(("BUY_NO_SALE", i, ln, txt[:160]))
            if "don't understand" in txt.lower() or "did not understand" in txt.lower(): issues.append(("NOT_UNDERSTOOD", i, ln, txt[:100]))
            for q in re.findall(r'"([^"]{12,})"', txt):
                if q in last_npc and q not in ln: issues.append(("REPEAT_LINE", i, ln, q[:80]))
                last_npc.append(q)
            if re.search(r"^I (ask|say|tell|greet|thank)", ln) and "utterance" not in ek: issues.append(("SPEECH_NO_UTTERANCE", i, ln, txt[:140]))
            if re.search(r"^I (go to|walk over to|head to)", ln) and "move" not in ek and "know of no" not in txt: issues.append(("MOVE_NOT_DONE", i, ln, txt[:140]))
            if re.search(r"until (evening|morning)|^I sleep", ln) and st["clock"] - t0 < 3600 // (60 if st["clock"] < 10**7 else 1): issues.append(("WAIT_SHORT", i, ln, st["clock"] - t0, txt[:100]))
        elif r.kind == "clarify": issues.append(("CLARIFY", i, ln, txt[:120]))
        elif r.kind not in ("command",): issues.append(("KIND_" + r.kind, i, ln, txt[:120]))
    try:
        ok = project.records(project.replay(g.store.events())) == project.records(g.state)
    except Exception as e: ok = repr(e)
    if ok is not True: issues.append(("REPLAY", ok))
    return kinds, issues, g.state["clock"]


@pytest.mark.parametrize("seed", ["alpha", "beta", "gamma"])
def test_a_week_of_ordinary_life_breaks_nothing(monkeypatch, seed):
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    kinds, issues, _clock = run(seed, 120)
    hard = [x for x in issues if x[0] in HARD]
    assert not hard, hard[:5]
    assert kinds["turn"] >= 100, dict(kinds)
