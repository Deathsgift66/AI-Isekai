"""R7-F2: longitudinal tests (TST7-16). Two 300-turn played campaigns (seeded, adaptive to who is in the room, scripted narrator, no model),
with assertions at a checkpoint every 50 turns on identity persistence, relationship continuity, knowledge provenance and the size of the
context handed to the narrator.

Every oracle reads the event log; every one has a negative control (a deliberately broken snapshot the same oracle must flag).
Runtime is about 15 s for both campaigns; there is no flag, they run in the default suite.
"""
from __future__ import annotations

import copy
import json

import pytest

from runtime import llm, narration as N, security as SEC, turn
from runtime.tests import r7_f2_play as P

TURNS, EVERY = 300, 50
PROVENANCE_KINDS = ("learn", "tell", "claim")


def _snapshot(g, i: int) -> dict:
    st = g.state
    cm = g.store.get_meta("last_contract")
    view, _ = N.budgeted_view(N.NarrationContract(**cm["contract"]), 0)
    return {"i": i, "seq": st["seq"], "entities": {k: {"name": e.get("name"), "type": e.get("type")} for k, e in st["entities"].items()},
            "rels": copy.deepcopy(st["relationships"]), "beliefs": copy.deepcopy(st["beliefs"]),
            "names_known": set(st.get("names_known", {}).get(g.pc, [])), "tokens": llm.estimate_tokens(json.dumps(view, ensure_ascii=False))}


@pytest.fixture(scope="module", params=["L1", "L2"])
def campaign(request):
    mp = pytest.MonkeyPatch()
    mp.setitem(SEC.SR, "turns_per_minute", 10 ** 9)
    mp.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    g = P.game(request.param)
    snaps = [dict(_snapshot_start(g))]
    P.adaptive(g, request.param, TURNS, after=lambda gg, i: snaps.append(_snapshot(gg, i)), every=EVERY)
    mp.undo()
    return g, snaps, g.store.events()


def _snapshot_start(g) -> dict:
    st = g.state
    return {"i": 0, "seq": st["seq"], "entities": {k: {"name": e.get("name"), "type": e.get("type")} for k, e in st["entities"].items()},
            "rels": copy.deepcopy(st["relationships"]), "beliefs": copy.deepcopy(st["beliefs"]),
            "names_known": set(st.get("names_known", {}).get(g.pc, [])), "tokens": 0}


# ------------------------------------------------------------------ oracles

def identity_breaks(first: dict, later: dict) -> list[str]:
    """Every entity of the first snapshot still exists, with the same name and type."""
    bad = []
    for k, e in first["entities"].items():
        now = later["entities"].get(k)
        if now is None:
            bad.append(f"{k} vanished")
        elif now != e:
            bad.append(f"{k} changed from {e} to {now}")
    return bad


def relationship_breaks(a: dict, b: dict, events: list[dict]) -> list[str]:
    """A pair's relationship differs between two checkpoints only if a `relate` event on that pair lies between them in the log."""
    related = {f"{e['payload']['a']}|{e['payload']['b']}" for e in events[a["seq"] + 1:b["seq"] + 1] if e["kind"] == "relate"}
    return [f"{k} changed with no relate event between seq {a['seq']} and {b['seq']}" for k, v in b["rels"].items()
            if v != a["rels"].get(k) and k not in related]


def provenance_breaks(snap: dict, events: list[dict]) -> list[str]:
    """Every belief names a source event that exists, precedes the checkpoint, is a learn/tell/claim, and involves the holder and the claim."""
    bad = []
    for b in snap["beliefs"]:
        s = b["source_event"]
        if not isinstance(s, int) or not 0 <= s < len(events) or s > snap["seq"]:
            bad.append(f"{b['holder_id']}/{b['claim_id']}: source {s!r} is not an event of the log")
            continue
        e, p = events[s], events[s]["payload"]
        if e["kind"] not in PROVENANCE_KINDS:
            bad.append(f"{b['holder_id']}/{b['claim_id']}: source event {s} is a {e['kind']}")
        elif b["claim_id"] not in (p.get("claim_id"), p.get("id")) or b["holder_id"] not in (p.get("entity"), p.get("listener"), p.get("by"), p.get("speaker")):
            bad.append(f"{b['holder_id']}/{b['claim_id']}: source event {s} is about {p.get('claim_id') or p.get('id')} for {p.get('entity') or p.get('listener')}")
    return bad


# ------------------------------------------------------------------ the longitudinal assertions

def test_the_campaign_really_ran_long(campaign):
    g, snaps, events = campaign
    assert [s["i"] for s in snaps] == [0, 50, 100, 150, 200, 250, 300]
    assert snaps[-1]["seq"] > snaps[0]["seq"] + 400 and sum(e["kind"] == "utterance" for e in events) > 150


def test_identity_persists_at_every_checkpoint(campaign):
    g, snaps, events = campaign
    for s in snaps[1:]:
        assert identity_breaks(snaps[0], s) == [], s["i"]
    assert all(a["names_known"] <= b["names_known"] for a, b in zip(snaps, snaps[1:]))       # what the PC has learned is never unlearned
    assert len(snaps[-1]["entities"]) > len(snaps[0]["entities"])                              # and the world grew: the check saw new people too


def test_relationships_change_only_through_relate_events(campaign):
    g, snaps, events = campaign
    moved = 0
    for a, b in zip(snaps, snaps[1:]):
        assert relationship_breaks(a, b, events) == [], (a["i"], b["i"])
        moved += sum(1 for k, v in b["rels"].items() if v != a["rels"].get(k))
    assert moved >= 3, "no relationship moved over the run: the property was not exercised"


def test_every_belief_has_a_provenance_in_the_log(campaign):
    g, snaps, events = campaign
    for s in snaps[1:]:
        assert provenance_breaks(s, events) == [], s["i"]
    assert len(snaps[-1]["beliefs"]) >= 5 and any(b["holder_id"] != g.pc for b in snaps[-1]["beliefs"])


def test_context_handed_to_the_narrator_does_not_grow_with_history(campaign):
    g, snaps, events = campaign
    hard = N.EF["uncached_budget_tokens"]["deliberate"] + 400      # the largest per-turn budget plus the part the trim never touches
    toks = [s["tokens"] for s in snaps[1:]]
    assert max(toks) <= hard, toks
    early, late = max(toks[:3]), max(toks[3:])
    assert late <= max(2 * early, 300), (early, late)             # a 300-turn history is not in the prompt


# ------------------------------------------------------------------ negative controls: the oracles can fail

def test_identity_oracle_reports_a_rename_and_a_vanished_entity(campaign):
    g, snaps, events = campaign
    bad = copy.deepcopy(snaps[-1])
    k = next(k for k, e in bad["entities"].items() if e["type"] == "npc")
    bad["entities"][k]["name"] = "Someone Else"
    del bad["entities"][next(x for x in bad["entities"] if x != k and x in snaps[0]["entities"])]
    assert len(identity_breaks(snaps[0], bad)) == 2


def test_relationship_oracle_reports_a_change_with_no_event(campaign):
    g, snaps, events = campaign
    bad = copy.deepcopy(snaps[2])
    k = next(iter(bad["rels"]))
    bad["rels"][k] = dict(bad["rels"][k], trust=bad["rels"][k].get("trust", 0) + 3)
    related = {f"{e['payload']['a']}|{e['payload']['b']}" for e in events[snaps[1]["seq"] + 1:snaps[2]["seq"] + 1] if e["kind"] == "relate"}
    if k in related:                                               # pick a pair with no relate event in the interval
        k = next(x for x in bad["rels"] if x not in related)
        bad["rels"][k] = dict(bad["rels"][k], trust=bad["rels"][k].get("trust", 0) + 3)
    assert relationship_breaks(snaps[1], bad, events)


def test_provenance_oracle_reports_a_wrong_source(campaign):
    g, snaps, events = campaign
    bad = copy.deepcopy(snaps[-1])
    b = bad["beliefs"][0]
    b["source_event"] = next(e["seq"] for e in events if e["kind"] == "move")
    assert provenance_breaks(bad, events)
    bad["beliefs"][0]["source_event"] = 10 ** 9
    assert provenance_breaks(bad, events)
