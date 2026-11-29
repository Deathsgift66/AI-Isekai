"""Effect core stage E1: the typed effect algebra and its validation (docs/systems/effect_core.md;
outclass_ai_dungeon_v1.md 3.2-3.7, acceptance rows CC-4, CC-5 and CC-12).

CC-4 is a labelled case table (data, below): each row is a world set-up, a list of typed effects whose last one is the
subject, the turn's authorisation context, and the expected outcome (`accept`, `project`, or `<check>:<code>`).
Accepted rows are also applied through the projector, so canon, not the core, says the events are valid. Every hand
mutant of every check (MUTANTS, source-level edits of runtime/effects.py) must make at least one row fail.

CC-5 recomputes the plausibility budget in the test from rules/economy.json, rules/effects.json and
rules/progression.json and checks 3,000 random creations: none accepted over budget, every over-budget ambition that
passes the other checks becomes a project, and none is ever compiled.
"""
import copy
import json
import math
import random
import re
import sys
import types
from fractions import Fraction
from pathlib import Path

import pytest

from runtime import effects as FX
from runtime import llm, narration as N, project, region as R, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

ROOT = Path(__file__).resolve().parents[2]
RULES = {n: json.loads((ROOT / "rules" / f"{n}.json").read_text()) for n in ("effects", "economy", "progression", "law")}


# ---------------------------------------------------------------------------------------------------------------
# the base world and the case runner
# ---------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def base():
    g = turn.Game.create(":memory:", BRIEF, "fx-e1", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    st, pc = g.state, g.pc
    here = st["entities"][pc]["loc"]
    present = [e["id"] for e in g.world().present()]
    npc = next(x for x in present if (st["entities"][x].get("inventory") or {}).get("bread", 0) >= 8)
    npc2 = next(x for x in present if x != npc)
    absent = next(k for k, e in st["entities"].items() if e.get("type") == "npc" and e.get("loc") != here and e.get("status", "alive") == "alive")
    sites = [s["id"] for s in R.settlement_of(g.region, here)["sites"] if s["id"] != here and s["id"] in st["entities"]]
    from runtime import consistency as CON
    near = next(s for s in sites if CON.entry(st, pc, st["entities"][s] | {"id": s}, st["clock"] + 5)[0])
    near_day = next(s for s in sites if st["entities"][s].get("hours") == "day" and st["entities"][s].get("access", "public") == "public")
    town = R.settlement_of(g.region, here)["id"]
    far = next(k for k, e in st["entities"].items() if e.get("type") == "loc" and k not in sites and k != here and k != town
               and R.settlement_of(g.region, k)["id"] != town)
    from runtime import mystery as MYS
    clue = MYS.clues(st, MYS.open_mysteries(st)[0])["physical"]
    clue_site = st["claims"][clue]["reveal"]["site"]
    known = next((c for c in st["claims"] if project._holds(st, pc, c)), None)
    if known is None:                                   # make the PC hold one claim, through the projector
        known = next(c for c in sorted(st["claims"]) if c != clue)
        st = project.apply(st, full_event(st, {"kind": "learn", "payload": {"entity": pc, "claim_id": known, "route": "witnessed"},
                                               "changes": [], "participants": [{"id": pc, "role": "actor"}], "minutes": 0,
                                               "summary": "x", "visibility": "private", "salience": 1}))
    marks = {"$PC": pc, "$HERE": here, "$NPC": npc, "$NPC2": npc2, "$ABSENT": absent, "$NEAR": near, "$NEAR_DAY": near_day,
             "$FAR": far, "$CLUE": clue, "$CLUE_SITE": clue_site, "$KNOWN": known}
    return {"g": g, "state": st, "marks": marks}


def full_event(st, e, turn_=99):
    seq = st["seq"] + 1
    out = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": turn_, "t_start": st["clock"], "t_end": st["clock"] + e["minutes"],
           **project.stamp(), "recorded_at": NOW(),
           **{k: e[k] for k in ("kind", "payload", "changes", "participants", "summary", "visibility", "salience")}}
    for k in ("location_id", "causes"):
        if k in e:
            out[k] = e[k]
    return out


def resolve(x, marks):
    if isinstance(x, str) and x.startswith("$"):
        return marks[x]
    if isinstance(x, dict):
        return {resolve(k, marks): resolve(v, marks) for k, v in x.items()}
    if isinstance(x, list):
        return [resolve(v, marks) for v in x]
    return x


def light(state, *eids):
    """A copy of the state deep enough for set-up edits to the named entities (the rest is shared and only read)."""
    st = dict(state)
    st["entities"] = dict(state["entities"])
    for e in eids:
        st["entities"][e] = copy.deepcopy(state["entities"][e])
    return st


def world_for(b, setup):
    m, pc = b["marks"], b["marks"]["$PC"]
    st = light(b["state"], pc, m["$NPC"], m["$HERE"], m["$CLUE_SITE"])
    me = st["entities"][pc]
    for k, v in (setup or {}).items():
        if k == "inv":
            me["inventory"] = {**me.get("inventory", {}), **v}
        elif k == "npc_inv":
            st["entities"][m["$NPC"]]["inventory"] = {**st["entities"][m["$NPC"]].get("inventory", {}), **v}
        elif k == "skills":
            me["skills"] = dict(v)
        elif k in ("hp", "status"):
            me[k] = v
        elif k == "loc":
            me["loc"] = resolve(v, m)
        elif k == "clock":
            st["clock"] = st["clock"] // 1440 * 1440 + v
        elif k == "tags":
            st["entities"][me["loc"]]["tags"] = list(v)
        elif k in ("lifted", "paid"):                   # lifts or wages already recorded today, as canon's history holds them
            st["events"] = list(st.get("events") or []) + [
                {"seq": -1, "kind": "transfer", "t_start": st["clock"], "summary": f"{v} copper " + ("lifted" if k == "lifted" else "paid for the work")}]
        elif k == "made":
            st["entities"]["ITM-900001"] = {"id": "ITM-900001", "type": "item", "name": "earlier work", "value": v, "made_by": pc,
                                             "made_day": st["clock"] // 1440, "owner": pc, "loc": me["loc"]}
        elif k == "purse":                              # what the victim has on them now (theft.py), set through what was lifted today
            pass
        else:
            raise KeyError(k)
    w = b["g"].world(st)
    if "purse" in (setup or {}):
        from runtime import theft as TF
        npc = m["$NPC"]
        draw = TF.carried(w, dict(w.ent(npc), inventory={"copper": 10 ** 6}))   # today's purse, before anything lifted
        assert draw >= setup["purse"], (draw, setup["purse"])
        w.lifts = lambda who, since, left=draw - setup["purse"]: left if who == npc else 0
    return w


CTX = {
    "open": {"attempt": True, "family": None, "roll": "EVT-ROLL"},
    "craft": {"attempt": True, "family": "craft", "roll": "EVT-ROLL"},
    "search": {"attempt": True, "family": "search", "roll": "EVT-ROLL"},
    "climb": {"attempt": True, "family": "climb", "roll": "EVT-ROLL"},
    "fight": {"attempt": True, "family": "fight", "roll": "EVT-ROLL"},
    "dance": {"attempt": True, "family": "dance", "roll": "EVT-ROLL"},
    "noroll": {"attempt": True, "family": None},
    "talk": {"verb": "talk", "attempt": True, "family": None, "roll": "EVT-ROLL"},
    "none": {},
    # MA-004 Stage 2: the referee's adjudication (family, rolled band, the person the words aimed at) is what grounds a wage,
    # a lift, warmth from an open attempt and the failure-band rule; marks resolve like effects
    "open_t": {"attempt": True, "family": None, "roll": "EVT-ROLL", "target": "$NPC"},
    "open_tf": {"attempt": True, "family": None, "roll": "EVT-ROLL", "target": "$NPC", "band": "failure"},
    "work_s": {"attempt": True, "family": "work", "roll": "EVT-ROLL", "target": "$NPC", "band": "success"},
    "work_p": {"attempt": True, "family": "work", "roll": "EVT-ROLL", "target": "$NPC", "band": "partial"},
    "work_f": {"attempt": True, "family": "work", "roll": "EVT-ROLL", "target": "$NPC", "band": "failure"},
    "steal_s": {"attempt": True, "family": "steal", "roll": "EVT-ROLL", "target": "$NPC", "band": "success"},
    "steal_p": {"attempt": True, "family": "steal", "roll": "EVT-ROLL", "target": "$NPC", "band": "partial"},
}

T = lambda m=30: {"fx": "time.pass", "minutes": m, "cause": "the work takes a while"}  # noqa: E731
PAY = lambda q=3, frm="$PC", to="$NPC", it="copper": {"fx": "transfer", "from": frm, "to": to, "itype": it, "qty": q, "cause": "payment"}  # noqa: E731


def make(proto, inputs=None, minutes=120, at="$HERE", owner="$PC"):
    return {"fx": "entity.create", "proto": proto, "at": at, "owner": owner, "inputs": inputs or {}, "minutes": minutes, "cause": "the PC builds it"}


# The labelled case table (CC-4). Columns: id, ctx, setup, effects (the last is the subject), expected outcome.
CASES = [
    # --- accepted controls: every family the core compiles, at its boundary where it has one ---
    ("A1", "open", {}, [T(30)], "accept"),
    ("A2", "open", {}, [{"fx": "move", "entity": "$PC", "to": "$NEAR", "cause": "walks over"}], "accept"),
    # A3-A6 and A13 expected an attempt to move someone else, to spend the PC's coin, to take an NPC's goods with nobody's
    # decision, to warm someone it was not aimed at and to pass goods between two other people: each was an unauthorised
    # effect (MA-004). They now hold the rule; the accepted controls for those ops are A18-A21 and N7.
    ("A3", "open", {}, [{"fx": "move", "entity": "$NPC2", "to": "$NEAR", "cause": "sent on an errand"}], "authority:others"),
    ("A4", "open", {}, [PAY(3) | {"for": "bread"}], "authority:no_basis"),
    ("A5", "open", {}, [PAY(1, "$NPC", "$PC", "bread")], "authority:no_consent"),
    ("A6", "open", {}, [{"fx": "relation", "npc": "$NPC", "axis": "trust", "delta": 1, "cause": "fair dealing"}], "authority:not_aimed"),
    ("A7", "open", {"loc": "$CLUE_SITE"}, [{"fx": "knowledge.reveal", "claim_id": "$CLUE", "cause": "looks closely"}], "accept"),
    ("A8", "climb", {}, [{"fx": "hazard", "entity": "$PC", "amount": 2, "kind": "fall", "cause": "the wall gives way"}], "accept"),
    ("A9", "open", {"inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "accept"),          # 5 + 0.5 x 2h = 6
    ("A10", "open", {"skills": {"craft": 5}, "tags": []}, [make("snare", {}, 180)], "accept"),                  # 0 + 1 x 3h = 3
    ("A11", "open", {"skills": {"craft": 5}, "inv": {"rope": 1, "torch": 2}, "tags": []}, [make("torch_rack", {"torch": 2}, 240)], "accept"),
    ("A12", "open", {"skills": {"craft": 15}, "inv": {"rope": 2, "torch": 2}, "tags": ["craft"]},
     [make("horseshoe_set", {"rope": 2, "torch": 2}, 240)], "accept"),                                         # 16 + 1.5 x 4 x 1.5 = 25
    ("A13", "noroll", {}, [PAY(2, "$NPC", "$NPC2", "bread")], "authority:no_basis"),                            # other people's goods
    ("A14", "craft", {"inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "accept"),
    ("A15", "open", {"clock": 1240}, [{"fx": "move", "entity": "$PC", "to": "$NEAR_DAY", "cause": "walks over"}], "accept"),
    ("A16", "open", {"made": 54, "inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "accept"),   # 60 a day exactly
    ("A17", "open", {"hp": 1}, [{"fx": "hazard", "entity": "$PC", "amount": 3, "kind": "fall", "cause": "slips"}], "accept"),
    ("A18", "open_t", {}, [{"fx": "relation", "npc": "$NPC", "axis": "trust", "delta": 1, "cause": "fair dealing"}], "accept"),
    ("A19", "work_s", {}, [PAY(2, "$NPC", "$PC")], "accept"),                                                  # a day's wage, success
    ("A20", "work_p", {}, [PAY(1, "$NPC", "$PC")], "accept"),                                                  # partial pays less
    ("A21", "steal_s", {}, [PAY(3, "$NPC", "$PC", "bread")], "accept"),                                        # a successful lift
    ("A22", "work_f", {}, [{"fx": "relation", "npc": "$NPC", "axis": "respect", "delta": -1, "cause": "the work went badly"}], "accept"),
    # --- schema ---
    ("S1", "open", {}, ["time"], "schema:not_an_effect"),
    ("S2", "open", {}, [{"fx": "teleport", "cause": "magic"}], "schema:unknown_op"),
    ("S3", "open", {}, [{"fx": "capability", "entity": "$PC", "ability": "command_wolf", "cause": "taming"}], "schema:pending"),
    ("S4", "open", {}, [{"fx": "status.apply", "entity": "$NPC", "cause": "calms the horse"}], "schema:pending"),
    ("S5", "open", {}, [{"fx": "time.pass", "minutes": 30}], "schema:no_cause"),
    ("S6", "open", {}, [{"fx": "time.pass", "minutes": 30, "cause": "   "}], "schema:no_cause"),
    ("S7", "open", {}, [PAY("2")], "schema:bad_field"),
    ("S8", "open", {}, [PAY(True)], "schema:bad_field"),
    ("S9", "open", {}, [PAY(21)], "schema:out_of_bounds"),
    ("S10", "open", {}, [{"fx": "relation", "npc": "$NPC", "axis": "trust", "delta": 0, "cause": "nothing"}], "schema:out_of_bounds"),
    ("S11", "open", {}, [{"fx": "relation", "npc": "$NPC", "axis": "trust", "delta": 2, "cause": "great deed"}], "schema:out_of_bounds"),
    ("S12", "open", {"inv": {"rope": 1}}, [make("lean_to", {"rope": 0})], "schema:bad_field"),
    ("S13", "open", {}, [T(241)], "schema:out_of_bounds"),
    ("S14", "open", {}, [{"fx": "time.pass", "minutes": 30, "cause": "x" * 81}], "schema:no_cause"),
    # --- canon ---
    ("C1", "open", {}, [{"fx": "move", "entity": "$PC", "to": "$NPC", "cause": "walks"}], "canon:not_a_place"),
    ("C2", "open", {}, [PAY(1, "$NPC", "$PC", "Bread")], "canon:not_goods"),
    ("C3", "open", {}, [PAY(1, "$PC", "$PC")], "canon:self_transfer"),
    ("C4", "open", {}, [PAY(1, "$PC", "$HERE")], "canon:unknown_entity"),
    ("C5", "open", {}, [PAY(1) | {"for": "Bad Thing"}], "canon:bad_purpose"),
    ("C6", "open", {}, [{"fx": "relation", "npc": "$NPC", "axis": "love", "delta": 1, "cause": "smiles"}], "canon:bad_axis"),
    ("C7", "open", {}, [{"fx": "relation", "npc": "$PC", "axis": "trust", "delta": 1, "cause": "smiles"}], "canon:unknown_entity"),
    ("C8", "open", {}, [{"fx": "knowledge.reveal", "claim_id": "CLM-999999", "cause": "looks"}], "canon:unknown_claim"),
    ("C9", "open", {}, [{"fx": "knowledge.reveal", "claim_id": "$KNOWN", "cause": "looks"}], "canon:already_known"),
    ("C10", "open", {}, [{"fx": "hazard", "entity": "$PC", "amount": 1, "kind": "lava", "cause": "steps in it"}], "canon:unknown_hazard"),
    ("C11", "open", {}, [make("castle")], "canon:unknown_proto"),
    ("C12", "open", {}, [make("_note")], "canon:unknown_proto"),
    ("C13", "open", {}, [make("lean_to", owner="$NPC")], "canon:owner"),
    ("C14", "open", {"inv": {"rope": 1}}, [make("lean_to", {"Rope": 1})], "canon:not_goods"),
    ("C15", "open", {}, [make("lean_to", at="$NPC")], "canon:not_a_place"),
    ("C16", "open", {}, [{"fx": "hazard", "entity": "$HERE", "amount": 1, "kind": "fall", "cause": "x"}], "canon:unknown_entity"),
    ("C17", "open", {}, [{"fx": "move", "entity": "NPC-999999", "to": "$NEAR", "cause": "walks"}], "canon:unknown_entity"),
    # --- causality ---
    ("K1", "open", {"status": "dead"}, [T(5)], "causality:actor_gone"),
    ("K2", "open", {"hp": 0}, [T(5)], "causality:actor_down"),
    ("K3", "open", {}, [PAY(1, "$ABSENT", "$PC", "copper")], "causality:out_of_reach"),
    ("K4", "open", {}, [{"fx": "relation", "npc": "$ABSENT", "axis": "trust", "delta": 1, "cause": "kindness"}], "causality:out_of_reach"),
    ("K5", "open", {}, [{"fx": "move", "entity": "$PC", "to": "$FAR", "cause": "walks"}], "causality:not_nearby"),
    ("K6", "open", {}, [{"fx": "move", "entity": "$PC", "to": "$HERE", "cause": "walks"}], "causality:not_nearby"),
    ("K7", "open", {"clock": 1258}, [{"fx": "move", "entity": "$PC", "to": "$NEAR_DAY", "cause": "walks"}], "causality:no_entry"),
    ("K8", "open", {"clock": 1240}, [T(30), {"fx": "move", "entity": "$PC", "to": "$NEAR_DAY", "cause": "walks"}], "causality:no_entry"),
    ("K9", "open", {}, [{"fx": "knowledge.reveal", "claim_id": "$CLUE", "cause": "looks closely"}], "causality:not_perceivable"),
    ("K10", "open", {}, [make("lean_to", at="$NEAR")], "causality:not_nearby"),
    ("K11", "open", {}, [{"fx": "hazard", "entity": "$ABSENT", "amount": 1, "kind": "fall", "cause": "x"}], "causality:out_of_reach"),
    ("K12", "open", {}, [{"fx": "move", "entity": "$ABSENT", "to": "$NEAR", "cause": "sent away"}], "causality:out_of_reach"),
    # --- prerequisite ---
    ("P1", "open", {"skills": {"craft": 0}}, [make("snare", {}, 180)], "prerequisite:rank"),
    ("P2", "open", {"skills": {"craft": 5}, "inv": {"rope": 1, "torch": 2}}, [make("torch_rack", {"torch": 2, "rope": 1}, 240)], "prerequisite:tools"),
    ("P3", "open", {"skills": {"craft": 5}, "inv": {"torch": 2}}, [make("torch_rack", {"torch": 2}, 240)], "prerequisite:tools"),
    ("P4", "open", {"skills": {"craft": 15}, "inv": {"rope": 2, "torch": 2}, "tags": []},
     [make("horseshoe_set", {"rope": 2, "torch": 2}, 240)], "prerequisite:place"),
    ("P5", "open", {"skills": {"craft": 4}, "tags": []}, [make("snare", {}, 180)], "prerequisite:rank"),       # 4 points: still untried
    # --- authority ---
    ("U1", "none", {}, [T(5)], "authority:unauthorised"),
    ("U2", "search", {}, [PAY(1)], "authority:family"),
    ("U3", "open", {}, [{"fx": "hazard", "entity": "$NPC", "amount": 2, "kind": "blow", "cause": "a punch"}], "authority:route_combat"),
    ("U4", "fight", {}, [{"fx": "hazard", "entity": "$NPC", "amount": 2, "kind": "fall", "cause": "a shove"}], "authority:family"),
    ("U5", "noroll", {}, [PAY(1)], "authority:no_basis"),                                                       # was ledger: no basis comes first
    ("U6", "talk", {}, [{"fx": "move", "entity": "$PC", "to": "$NEAR", "cause": "walks"}], "authority:ledger"),  # talk moves nobody
    ("U7", "noroll", {}, [T(5)], "authority:ledger"),
    ("U8", "dance", {}, [T(5)], "authority:family"),
    ("U9", "search", {"inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "authority:family"),
    ("U10", "open", {}, [{"fx": "hazard", "entity": "$NPC", "amount": 2, "kind": "fall", "cause": "a shove"}], "authority:others"),
    ("U11", "work_s", {}, [PAY(3, "$NPC", "$PC")], "authority:no_consent"),                                     # more than the wage
    ("U12", "work_f", {}, [PAY(1, "$NPC", "$PC")], "authority:failed"),                                          # no pay for failing
    ("U13", "work_s", {}, [PAY(2, "$NPC2", "$PC")], "authority:no_consent"),                                    # not who was helped
    ("U14", "open_tf", {}, [{"fx": "relation", "npc": "$NPC", "axis": "trust", "delta": 1, "cause": "x"}], "authority:failed"),
    ("U15", "steal_p", {}, [PAY(3, "$NPC", "$PC", "bread")], "authority:no_consent"),                           # a lift that did not come off
    ("U16", "work_s", {}, [PAY(2, "$NPC", "$PC", "bread")], "authority:no_consent"),                            # wages are coin
    ("U17", "work_s", {}, [PAY(2, "$NPC", "$PC"), PAY(1, "$NPC", "$PC")], "authority:no_consent"),             # the wage once
    ("U19", "steal_s", {}, [PAY(2, "$NPC", "$NPC2", "bread")], "authority:no_basis"),                           # a lift is for the lifter
    ("U18", "work_s", {}, [PAY(2, "$NPC", "$PC") | {"for": "work", "basis": "wage"}, PAY(2, "$NPC2", "$PC") | {"for": "work"}], "authority:no_consent"),
    # --- conservation ---
    # N1-N4 and N7 moved from open payments (no longer an outcome, MA-004) to lifts, the authorised transfer conservation guards
    ("N1", "steal_s", {"npc_inv": {"copper": 5}}, [PAY(6, "$NPC", "$PC")], "conservation:lacks"),
    ("N2", "steal_s", {}, [PAY(9, "$NPC", "$PC", "bread")], "conservation:lacks"),
    ("N3", "steal_s", {"npc_inv": {"copper": 3}}, [PAY(2, "$NPC", "$PC"), PAY(2, "$NPC", "$PC")], "conservation:lacks"),
    ("N4", "steal_s", {"inv": {"rope": 9}, "npc_inv": {"rope": 5}}, [PAY(2, "$NPC", "$PC", "rope")], "conservation:carry"),
    ("N5", "open", {"inv": {"rope": 0}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "conservation:lacks"),
    ("N6", "open", {"inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120), make("lean_to", {"rope": 1}, 120)], "conservation:lacks"),
    ("N7", "steal_s", {"npc_inv": {"copper": 3}}, [PAY(3, "$NPC", "$PC")], "accept"),                          # all they carry
    # --- plausibility budget: over budget is a project, never a grant ---
    ("B1", "open", {}, [T(200), T(41)], "budget:too_long"),
    ("B2", "open", {"inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 119)], "project"),
    ("B3", "open", {"skills": {"craft": 15}, "inv": {"rope": 1}}, [make("workshop", {"rope": 1}, 240)], "project"),
    ("B4", "open", {"skills": {"persuade": 15}}, [make("mercenary_company", {}, 0)], "project"),
    ("B5", "open", {"made": 55, "inv": {"rope": 1}, "tags": []}, [make("lean_to", {"rope": 1}, 120)], "project"),
    ("B6", "open", {"inv": {"rope": 1}, "tags": []}, [T(60), make("lean_to", {"rope": 1}, 200)], "project"),
    ("B7", "open", {"skills": {"craft": 5}, "tags": []}, [make("snare", {}, 179)], "project"),
    ("B8", "open", {"skills": {"craft": 5}, "inv": {"rope": 2}, "tags": []}, [make("snare", {}, 120)], "accept"),   # rope helps: 1.5 x 2h
    ("B9", "open", {"skills": {"craft": 5}, "inv": {"rope": 1}, "tags": ["trade"]}, [make("snare", {}, 160)], "accept"),   # 1 x 1.5 x 1.1 x 8/3 h
    ("B10", "open", {"skills": {"craft": 5}, "inv": {"rope": 1}, "tags": ["trade"]}, [make("snare", {}, 109)], "project"),
    ("B11", "open", {"skills": {"craft": 35}, "inv": {"rope": 8}, "tags": []}, [make("shrine", {"rope": 8}, 0)], "accept"),   # 40 in, 30 out
    ("B12", "open", {"skills": {"craft": 70}, "inv": {"rope": 9}, "tags": []}, [make("workshop", {"rope": 9}, 240)], "project"),
    ("B13", "open", {"skills": {"craft": 15}, "inv": {"silver": 5}}, [make("handcart", {"silver": 5}, 60)], "project"),  # paid for, but too big for one go
    ("B14", "open", {"skills": {"persuade": 5}, "inv": {"copper": 20}}, [make("mutual_aid_society", {"copper": 20}, 60)], "project"),  # organisations take time
    ("B15", "open", {"made": 50, "inv": {"rope": 2}, "tags": []}, [make("lean_to", {"rope": 1}, 120), make("lean_to", {"rope": 1}, 120)], "project"),
    # MA-004 Stage 2: one attempt's gains are one bundle; wages and lifts recorded today count toward the day
    # theft (owner direction 2026-11-21, test_s8_theft_realism): a lift is bounded by what the victim carries, not by an allowance
    ("B16", "steal_s", {"npc_inv": {"copper": 60}, "purse": 3}, [PAY(2, "$NPC", "$PC"), PAY(2, "$NPC", "$PC")], "budget:not_carried"),
    ("B17", "steal_s", {"npc_inv": {"copper": 3}, "lifted": 55}, [PAY(3, "$NPC", "$PC")], "accept"),            # the thief's day bounds nothing
    ("B18", "work_s", {"paid": 59}, [PAY(2, "$NPC", "$PC")], "budget:over_day"),
    ("B22", "work_s", {"paid": 59}, [PAY(1, "$NPC", "$PC"), PAY(1, "$NPC", "$PC")], "budget:over_day"),   # the attempt's own wage counts toward the day
    ("B23", "work_s", {"lifted": 59}, [PAY(2, "$NPC", "$PC")], "accept"),                  # a morning's thefts do not shorten a day's pay
    ("B19", "steal_s", {"npc_inv": {"copper": 3}, "lifted": 54}, [PAY(3, "$NPC", "$PC")], "accept"),
    ("B21", "steal_s", {"npc_inv": {"copper": 60}, "purse": 2}, [PAY(3, "$NPC", "$PC")], "budget:not_carried"),  # more than they carry
    ("B20", "steal_s", {"npc_inv": {"copper": 60}, "purse": 3}, [PAY(1, "$NPC", "$PC"), PAY(2, "$NPC", "$PC")], "accept"),  # the purse exactly
]


def run_case(mod, b, case, built):
    cid, ctx, setup, fxs, expect = case
    if cid not in built:
        built[cid] = (world_for(b, setup), resolve(fxs, b["marks"]))
    w, effects = built[cid]
    res = mod.compile(w, copy.deepcopy(effects), resolve(dict(CTX[ctx]), b["marks"]))
    last = len(effects) - 1
    assert res.accepted == list(range(last)) + ([last] if last in res.accepted else []), f"{cid}: set-up effects refused {res.findings}"
    got = res.outcome(last)
    if got != "refused":
        assert {"accepted": "accept"}.get(got, got) == expect, f"{cid}: {got} {res.findings}"
    else:
        f = next(f for f in res.findings if f.index == last)
        assert f"{f.check}:{f.code}" == expect, f"{cid}: {f}"
    if got == "accepted":                               # canon, not the core, judges the events (the projector)
        st = w.state
        for e in res.events:
            if "_relate" not in e:
                st = project.apply(st, full_event(st, e))
        assert all(n >= 0 for x in st["entities"].values() for n in (x.get("inventory") or {}).values() if isinstance(n, int)), cid
    made = sum(1 for i in res.accepted if isinstance(effects[i], dict) and effects[i].get("fx") == "entity.create")
    assert made == sum(1 for e in res.events if e.get("kind") == "create_entity"), f"{cid}: something made that was not accepted"
    return got


def test_cc4_case_table_is_complete():
    """Every check has refusal rows, every compiled family has an accepted row, and the ids are unique."""
    ids = [c[0] for c in CASES]
    assert len(ids) == len(set(ids))
    checks = {c[4].split(":")[0] for c in CASES if ":" in c[4]}
    assert checks == set(FX.CHECKS), checks
    accepted_ops = {c[3][-1]["fx"] for c in CASES if c[4] == "accept"}
    assert accepted_ops == set(FX.SHAPES), accepted_ops
    assert sum(c[4] == "project" for c in CASES) >= 6


@pytest.mark.parametrize("case", CASES, ids=[c[0] for c in CASES])
def test_cc4_labelled_cases(base, case):
    run_case(FX, base, case, {})


# ---------------------------------------------------------------------------------------------------------------
# CC-4 mutation evidence: every hand mutant of every check is killed by the case table
# ---------------------------------------------------------------------------------------------------------------

MUTANTS = [
    # schema
    ("schema", 'if op in FX["pending"] and not op.startswith("_"):', "if False:"),
    ("schema", "or not cause.strip() or", "or"),
    ("schema", "len(cause) > B[\"cause_chars\"]", "False"),
    ("schema", 'ok = {"int": _is_int(v),', 'ok = {"int": isinstance(v, int),'),
    ("schema", "if bound and not _within(fx[bound[0]], bound[1]):", "if False:"),
    ("schema", 'if op == "relation" and fx["delta"] == 0:', "if False:"),
    ("schema", "if op not in OP_FAMILY:", "if op not in OP_FAMILY and False:"),
    # canon
    ("canon", 'if (ents.get(fx["to"]) or {}).get("type") != "loc":', "if False:"),
    ("canon", 'if not RFM.ITYPE_RE.fullmatch(fx["itype"]):', "if False:"),
    ("canon", 'if fx["from"] == fx["to"]:', "if False:"),
    ("canon", 'if fx.get("for") is not None and', "if False and"),
    ("canon", 'for k in ("from", "to")):', 'for k in ("from",)):'),
    ("canon", 'if fx["axis"] not in AXES:', "if False:"),
    ("canon", 'if (ents.get(fx["npc"]) or {}).get("type") != "npc":', "if False:"),
    ("canon", 'if fx["claim_id"] not in cx.w.state.get("claims", {}):', "if False:"),
    ("canon", 'if _holds(cx.w.state, cx.actor, fx["claim_id"]) is not None:', "if False:"),
    ("canon", 'if fx["kind"] not in FX["hazards"] and fx["kind"] not in FX["violent"]:', "if False:"),
    ("canon", 'or fx["proto"].startswith("_")', ""),
    ("canon", 'if fx["owner"] != cx.actor:', "if False:"),
    ("canon", 'if any(not RFM.ITYPE_RE.fullmatch(k) for k in fx["inputs"]):', "if False:"),
    ("canon", 'if (ents.get(fx["at"]) or {}).get("type") != "loc":', "if False:"),
    ("canon", 'if (ents.get(fx["entity"]) or {}).get("hp") is None:', "if False:"),
    ("canon", 'if fx["entity"] not in ents:', "if False:"),
    # causality
    ("causality", 'if a.get("status", "alive") != "alive":', "if False:"),
    ("causality", "cx.hp[cx.actor] <= 0", "cx.hp[cx.actor] < 0"),
    ("causality", "if x not in cx.reach:", "if False:"),
    ("causality", "if not same or to == here:", "if not same:"),
    ("causality", "cx.w.now + cx.minutes + 5)", "cx.w.now + 5)"),
    ("causality", "            if not ok:\n                return Finding(i, \"causality\", \"no_entry\"", "            if False:\n                return Finding(i, \"causality\", \"no_entry\""),
    ("causality", 'if op == "knowledge.reveal" and not RFM._clue_ok(cx.w, fx["claim_id"]):', "if False:"),
    ("causality", 'if op == "entity.create" and fx["at"] != cx.here:', "if False:"),
    ("causality", "same = R.settlement_of(cx.w.region, here)[\"id\"] == R.settlement_of(cx.w.region, to)[\"id\"]", "same = True"),
    # prerequisite
    ("prerequisite", 'if rank < proto["rank"]:', 'if rank < proto["rank"] - 1:'),
    ("prerequisite", "if _spare(cx, t, fx[\"inputs\"]) < 1]", "if cx.inv[cx.actor].get(t, 0) < 1]"),
    ("prerequisite", "if _spare(cx, t, fx[\"inputs\"]) < 1]", "if False]"),
    ("prerequisite", 'if proto["place_tags"] and not', "if False and not"),
    # authority
    ("authority", 'if not cx.ctx.get("attempt"):', "if False:"),
    ("authority", 'if fx["fx"] == "hazard" and fx["kind"] in FX["violent"]:', "if False:"),
    ("authority", 'if not isinstance(allowed, list) or OP_FAMILY[fx["fx"]] not in allowed:', "if not isinstance(allowed, list):"),
    ("authority", 'if not isinstance(allowed, list) or OP_FAMILY[fx["fx"]] not in allowed:', "if False:"),
    ("authority", 'fam = cx.ctx.get("family") or "open"', 'fam = "open"'),
    ("authority", "        bad = _ledger_ok(i, timed + events, cx)", "        bad = None"),
    ("authority", "        bad = _ledger_ok(i, timed + events, cx)", "        bad = _ledger_ok(i, events, cx)"),
    ("authority", '"verb": cx.ctx.get("verb", "attempt")', '"verb": "attempt"'),
    ("authority", 'if op in ("hazard", "move") and fx["entity"] != actor:', "if False:"),
    ("authority", 'if op == "relation" and fam == "open" and fx["npc"] != ctx.get("target"):', "if False:"),
    ("authority", 'if ctx.get("band") == "failure" and _is_gain(fx, cx):', "if False:"),
    ("authority", 'if op == "transfer" and transfer_basis(fx, cx) is None:', "if False:"),
    ("authority", 'cx.wage_paid + fx["qty"] <= WAGE[band]', "True"),
    ("authority", 'fx["itype"] == w["itype"] and', ""),
    ("authority", 'if fam == t["family"] and band in t["bands"]:', 'if fam == t["family"]:'),
    ("authority", 'or src != ctx.get("target") or', "or"),
    ("authority", 'if fx.get("to") != cx.actor or src == cx.actor', "if src == cx.actor"),
    # conservation
    ("conservation", 'if not _is_int(have) or have < fx["qty"]:', "if False:"),
    ("conservation", 'if not can_carry(cx.inv[fx["to"]], fx["itype"], fx["qty"], limit=_pc_limit(cx, fx["to"])):', "if False:"),
    ("conservation", "        if short:\n            return Finding(i, \"conservation\"", "        if False:\n            return Finding(i, \"conservation\""),
    ("conservation", "                cx.inv[c[\"entity\"]][c[\"path\"][len(\"inventory.\"):]] = c[\"after\"]", "                pass"),
    # budget
    ("budget", 'elif v_out > v_in + labour:', "elif v_out >= v_in + labour + 1:"),
    ("budget", 'elif v_out > v_in + labour:', "elif v_out >= v_in + labour:"),
    ("budget", 'elif v_out > BUD["per_attempt_copper"]:', "elif False:"),
    ("budget", 'elif cx.made_today + v_out > BUD["per_day_copper"]:', "elif False:"),
    ("budget", 'elif cx.minutes + minutes > BUD["attempt_max_minutes"]:', "elif minutes > BUD[\"attempt_max_minutes\"]:"),
    ("budget", 'if proto.get("project_only"):', "if False:"),
    ("budget", 'if fx["fx"] == "time.pass" and cx.minutes + fx["minutes"] > BUD["attempt_max_minutes"]:', "if False:"),
    ("budget", "if any(_spare(cx, h, inputs) > 0 for h in", "if any(_spare(cx, h, {}) > 0 for h in"),
    ("budget", "for t in tags if t in BUD[\"place_factor\"]]", "for t in [] if t in BUD[\"place_factor\"]]"),
    ("budget", "rate = Fraction(str(rates[min(rank, len(rates) - 1)]))", "rate = Fraction(str(rates[min(rank + 1, len(rates) - 1)]))"),
    ("budget", "cx.made_today += FX[\"protos\"][fx[\"proto\"]][\"value_copper\"]", "pass"),
    ("budget", "self.made_today = made_today(w.state, self.actor, w.now)", "self.made_today = 0"),
    ("budget", "        if finding and finding.code == \"over_budget\":", "        if False:"),
    ("budget", 'if cx.gained + v > BUD["per_attempt_copper"]:', "if False:"),
    ("budget", 'day_gains(cx.w.state, cx.actor, cx.w.now, "wage") + cx.day_gained + v > BUD', "cx.day_gained + v > BUD"),
    ("budget", 'day_gains(cx.w.state, cx.actor, cx.w.now, "wage") + cx.day_gained + v > BUD', 'day_gains(cx.w.state, cx.actor, cx.w.now, "wage") + v > BUD'),
    ("budget", 'day_gains(cx.w.state, cx.actor, cx.w.now, "wage") + cx.day_gained', "day_gains(cx.w.state, cx.actor, cx.w.now) + cx.day_gained"),   # lifts would shorten a day's pay
    ("budget", 'if fx["itype"] == "copper" and cx.lifted.get(', "if False and cx.lifted.get("),   # no purse bound on a lift
    ("budget", '            cx.lifted[(fx["from"], fx["itype"])] = cx.lifted.get((fx["from"], fx["itype"]), 0) + fx["qty"]\n', "            pass\n"),   # split lifts
    ("budget", "    cx.gained += gain_value(fx, cx)\n", "\n"),
    ("budget", "            cx.wage_paid += fx[\"qty\"]\n", "            pass\n"),
]


def mutant_module(old: str, new: str):
    src = (ROOT / "runtime" / "effects.py").read_text()
    assert src.count(old) == 1, f"mutant site moved: {old!r}"
    mod = types.ModuleType("runtime._effects_mutant")
    mod.__package__ = "runtime"
    mod.__file__ = str(ROOT / "runtime" / "effects.py")
    sys.modules[mod.__name__] = mod                    # dataclasses resolve their module while the class is made
    try:
        exec(compile(src.replace(old, new), "<effects mutant>", "exec"), mod.__dict__)  # noqa: S102 - a test-only mutant
    finally:
        del sys.modules[mod.__name__]
    return mod


def test_cc4_every_check_has_mutants():
    assert {m[0] for m in MUTANTS} == set(FX.CHECKS)


def attempt_bundle_holds(mod, b):
    """One attempt brings in one bundle (budget.per_attempt_copper), summed across its effects. Since a theft is bounded by its
    victim's purse instead (owner direction 2026-11-21), no lawful row of the table reaches that bound: canon allows one find
    per place a day, a wage is 2 copper. It stays as a backstop for any gain, so it is held here directly: three finds of
    the dearest goods in one compile, the third past the bound."""
    w = world_for(b, {})
    cx = mod._Cx(w, {"attempt": True, "family": "search", "roll": "EVT-ROLL"})
    dear = max(RULES["economy"]["prices_copper"], key=RULES["economy"]["prices_copper"].get)
    fx = {"fx": "resource.gather", "at": b["marks"]["$HERE"], "itype": dear, "qty": 3, "claim_id": "CLM-000001", "cause": "a find"}
    per = mod.gain_value(fx, cx)
    cap = RULES["effects"]["budget"]["per_attempt_copper"]
    for i in range(cap // per):
        assert mod._gain_cap(i, fx, cx) is None
        mod._take(fx, [], cx)
    f = mod._gain_cap(cap // per, fx, cx)
    assert f is not None and f.code == "over_attempt", f


@pytest.mark.parametrize("check,old,new", MUTANTS, ids=[f"{m[0]}-{i}" for i, m in enumerate(MUTANTS)])
def test_cc4_hand_mutants_are_killed(base, check, old, new):
    mod = mutant_module(old, new)
    built: dict = {}
    for case in CASES:
        try:
            run_case(mod, base, case, built)
        except Exception:  # noqa: BLE001 - a failed row, or a crash, kills the mutant
            return
    try:
        attempt_bundle_holds(mod, base)
    except Exception:  # noqa: BLE001
        return
    pytest.fail(f"{check} mutant survived: {old!r} -> {new!r}")


def test_cc4_the_unmutated_module_passes_through_the_harness(base):
    """Negative control for the harness itself: an identity 'mutant' survives every row."""
    mod = mutant_module("CHECKS = (", "CHECKS = (")
    built: dict = {}
    for case in CASES:
        run_case(mod, base, case, built)
    attempt_bundle_holds(mod, base)


# ---------------------------------------------------------------------------------------------------------------
# CC-5: the plausibility budget, recomputed here from the rules files
# ---------------------------------------------------------------------------------------------------------------

def oracle_budget(st, pc, here, fx, prior_minutes):
    """The section 3.4 formula from economy.json, effects.json and progression.json (not from the core)."""
    E, ECO, PG = RULES["effects"], RULES["economy"], RULES["progression"]
    bud, proto = E["budget"], E["protos"][fx["proto"]]
    me = st["entities"][pc]
    pts = (me.get("skills") or {}).get(proto["skill"], 0)
    rank = max(i for i, t in enumerate(PG["thresholds"]) if pts >= t)
    rate = Fraction(str(bud["rate_copper_per_hour"][min(rank, len(bud["rate_copper_per_hour"]) - 1)]))
    held = me.get("inventory") or {}
    tool = Fraction(str(bud["tool_factor"])) if any(held.get(h, 0) - fx["inputs"].get(h, 0) > 0 for h in proto["helps"]) else 1
    tags = st["entities"][here].get("tags") or []
    place = max([Fraction(str(bud["place_factor"][t])) for t in tags if t in bud["place_factor"]] or [Fraction(str(bud["default_place_factor"]))])
    value = lambda k: ECO["currency"].get(k, ECO["prices_copper"].get(k, 0))  # noqa: E731
    v_in = sum(value(k) * q for k, q in fx["inputs"].items())
    labour = rate * Fraction(fx["minutes"], 60) * tool * place
    made = sum(e.get("value", 0) for e in st["entities"].values() if e.get("made_by") == pc and e.get("made_day") == st["clock"] // 1440)
    v_out = proto["value_copper"]
    over = bool(proto.get("project_only")) or prior_minutes + fx["minutes"] > bud["attempt_max_minutes"] \
        or v_out > bud["per_attempt_copper"] or v_out > v_in + labour or made + v_out > bud["per_day_copper"]
    return over, {"v_in": v_in, "labour": labour, "v_out": v_out, "rate": rate, "tool": tool, "place": place}


def test_cc5_budget_property(base):
    """3,000 random creations: 0 accepted over budget; 100% of over-budget ambitions that pass the other checks become
    projects (with a labour gate that matches the shortfall); every other refusal names its check; none is granted."""
    rng = random.Random("CC-5")
    m, pc = base["marks"], base["marks"]["$PC"]
    protos = [k for k in RULES["effects"]["protos"] if not k.startswith("_")]
    goods = ["rope", "torch", "arrow", "herb", "bread", "copper", "silver"]
    tally = {"accepted": 0, "project": 0, "refused": 0, "over": 0, "over_refused_earlier": 0}
    for n in range(3000):
        setup = {"skills": {"craft": rng.choice([0, 5, 15, 35, 70]), "persuade": rng.choice([0, 15])},
                 "inv": {k: rng.randint(0, 6) for k in goods}, "tags": rng.choice([[], ["craft"], ["trade"], ["goods", "trade"], ["craft", "goods"]])}
        if rng.random() < 0.3:
            setup["made"] = rng.randint(0, 70)
        w = world_for(base, setup)
        fx = make(rng.choice(protos), {k: rng.randint(1, 4) for k in rng.sample(goods[:5], rng.randint(0, 3))}, rng.choice(range(0, 301, 15)))
        fx = resolve(fx, m)
        lead = [T(rng.choice([15, 60, 120]))] if rng.random() < 0.25 else []
        res = FX.compile(w, lead + [fx], dict(CTX[rng.choice(["open", "craft"])]))
        i = len(lead)
        prior = lead[0]["minutes"] if lead and 0 in res.accepted else 0
        over, terms = oracle_budget(w.state, pc, m["$HERE"], fx, prior)
        got = res.outcome(i)
        tally[got] += 1
        created = [e for e in res.events if e.get("kind") == "create_entity"]
        if got == "accepted":
            assert not over, (n, fx, terms)                                          # 0 accepted over budget
            assert len(created) == 1 and created[0]["payload"]["entity"]["value"] == terms["v_out"]
        else:
            assert not created, (n, fx)                                              # never silently granted
        if over:
            tally["over"] += 1
            f = next(f for f in res.findings if f.index == i)
            if f.check == "budget":
                assert got == "project", (n, f)                                      # 100% of over-budget ambitions
                proj = next(p for p in res.projects if p["index"] == i)
                labour = next((g for g in proj["milestones"] if g["gate"] == "labour"), None)
                per = terms["rate"] * terms["tool"] * terms["place"]
                if per > 0:
                    assert labour["hours"] == math.ceil(max(0, terms["v_out"] - terms["v_in"]) / per)
                assert any(g["gate"] == "skill" for g in proj["milestones"]) and proj["value_copper"] == terms["v_out"]
            else:
                assert f.check in FX.CHECKS[:-1] and got == "refused"
                tally["over_refused_earlier"] += 1
        elif got == "project":
            pytest.fail(f"a project that fits the budget: {fx} {terms}")
    assert tally["accepted"] >= 150 and tally["project"] >= 300, tally
    print("CC-5", tally)


# ---------------------------------------------------------------------------------------------------------------
# CC-12 and the experience check
# ---------------------------------------------------------------------------------------------------------------

def test_cc12_the_core_is_outside_replay():
    """The projector never reads the core or its tunables, and the core emits only kinds the projector already has,
    so old campaigns project exactly as before (the golden guards in test_project.py stay unchanged)."""
    assert "effects.py" not in project.REPLAY_CODE and "effects.json" not in project.REPLAY_RULES
    compiled = {"time_pass", "move", "transfer", "learn", "damage", "consume", "create_entity", "relate"}
    assert compiled <= set(project.HANDLERS) and compiled <= FX.CARRIERS
    assert not re.search(r"^\s*(from|import)\s+.*\beffects\b", (ROOT / "runtime" / "project.py").read_text(), re.M)


def test_experience_refusals_say_what_is_wrong_in_plain_words(base):
    """A refusal is something the narrator can show: plain words, no ids or field names, distinct for distinct
    problems, and naming the missing thing (not one canned line for every refusal)."""
    reasons = {}
    for case in CASES:
        if ":" not in case[4]:
            continue
        w = world_for(base, case[2])
        effects = resolve(case[3], base["marks"])
        res = FX.compile(w, effects, resolve(dict(CTX[case[1]]), base["marks"]))
        f = next(f for f in res.findings if f.index == len(effects) - 1)
        assert not re.search(r"[A-Z]{2,4}-\d{6}|\bfx\b|_[a-z]|\{|\}", f.reason), (case[0], f.reason)
        assert 8 <= len(f.reason) <= 160 and f.reason == f.reason.strip(), (case[0], f.reason)
        reasons.setdefault(f"{f.check}:{f.code}", set()).add(f.reason)
    distinct = {r for rs in reasons.values() for r in rs}
    assert len(distinct) >= 0.8 * len(reasons), (len(distinct), len(reasons))
    lacks = reasons["conservation:lacks"]
    assert any("6 copper" in r for r in lacks) and any("1 rope" in r for r in lacks), lacks   # names what is missing
    print("distinct reasons", len(distinct), "for", len(reasons), "codes")
