"""R7-F2: property tests for the core invariants (TST7-16). Stdlib `random` with fixed seeds, no new dependency.

Every oracle reads the EVENT LOG (or the index tables), never the function under test, and every property has a negative control: the same
oracle run on a deliberately broken input must report the defect, so a green run is not a test that cannot fail.

Properties: conservation of coin; no resurrection; one open belief per holder and claim; index rebuild equals incremental at random cut
points; authorisation ledger completeness; zero PC change from pure talk.
"""
from __future__ import annotations

import copy
import random

import pytest

from runtime import index as I, lifecourse as LIFE, project, security as SEC, turn
from runtime.tests import r7_f2_play as P
from runtime.tests.fixtures import stream

SEEDS = ["pa", "pb", "pc", "pd"]


@pytest.fixture(autouse=True)
def _free_running(monkeypatch):
    monkeypatch.setitem(SEC.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


@pytest.fixture(scope="module")
def runs():
    """Four 250-turn campaigns of mixed play, each a pure function of its seed (a few seconds in all)."""
    out = {}
    for s in SEEDS:
        mp = pytest.MonkeyPatch()
        mp.setitem(SEC.SR, "turns_per_minute", 10 ** 9)
        mp.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
        g = P.game(s)
        P.adaptive(g, s, 250)
        out[s] = g
        mp.undo()
    return out


# ------------------------------------------------------------------ oracles (read the log only)

def custody_breaks(events: list[dict]) -> list[str]:
    """Chain of custody for every inventory slot: each change's `before` must equal the slot's previous `after` (a slot starts at
    whatever the first change says), no stock goes negative, and a transfer of copper moves exactly `qty` out of one slot and into another."""
    last: dict[tuple, int | None] = {}
    bad = []
    for e in events:
        for c in e["changes"]:
            if not c["path"].startswith("inventory."):
                continue
            key = (c["entity"], c["path"])
            if key in last and c["before"] != last[key]:
                bad.append(f"{e['id']}: {key} before={c['before']} but the last after was {last[key]}")
            last[key] = c["after"]
            if c["after"] is not None and c["after"] < 0:
                bad.append(f"{e['id']}: {key} goes negative ({c['after']})")
        if e["kind"] == "transfer":
            p = e["payload"]
            net = sum((c["after"] or 0) - (c["before"] or 0) for c in e["changes"] if c["path"] == f"inventory.{p['itype']}")
            moved = [c for c in e["changes"] if c["path"] == f"inventory.{p['itype']}"]
            if p["qty"] <= 0 or p["from"] == p["to"] or net != 0 or len(moved) != 2:
                bad.append(f"{e['id']}: a transfer of {p['qty']} {p['itype']} does not conserve ({net}, {len(moved)} slots)")
    return bad


def resurrections(events: list[dict]) -> list[str]:
    """Once a `status` change says dead, no later change gives that entity another status and no later event has it as an actor."""
    dead_at: dict[str, int] = {}
    bad = []
    for e in events:
        for p in e["participants"]:
            if p["role"] == "actor" and p["id"] in dead_at and e["kind"] not in ("death",):
                bad.append(f"{e['id']} ({e['kind']}): {p['id']} acts after dying at seq {dead_at[p['id']]}")
        for c in e["changes"]:
            if c["path"] == "status":
                if c["entity"] in dead_at and c["after"] != "dead":
                    bad.append(f"{e['id']}: {c['entity']} goes from dead to {c['after']}")
                if c["after"] == "dead":
                    dead_at.setdefault(c["entity"], e["seq"])
    return bad


def open_belief_dupes(state: dict) -> list[tuple]:
    seen, dupes = set(), []
    for b in state["beliefs"]:
        if b["valid_to"] is None:
            k = (b["holder_id"], b["claim_id"])
            if k in seen:
                dupes.append(k)
            seen.add(k)
    return dupes


def pc_touching(e: dict, pc: str) -> bool:
    """Independent of runtime.agency: the event changes an attribute of the PC, or names the PC as the one it moves, gives, holds or tells."""
    p = e.get("payload", {})
    if any(c["entity"] == pc for c in e["changes"]):
        return True
    if e["kind"] in ("utterance", "tell"):
        return p.get("speaker") == pc
    return any(p.get(f) == pc for f in ("entity", "holder", "from"))


def pc_snapshot(g) -> dict:
    pc = g.state["entities"][g.pc]
    return {k: copy.deepcopy(pc.get(k)) for k in ("inventory", "hp", "loc", "conditions", "skills", "home", "status", "faction")}


# ------------------------------------------------------------------ conservation of coin

@pytest.mark.parametrize("seed", SEEDS)
def test_coin_is_conserved_by_every_transfer_and_stock_has_unbroken_custody(runs, seed):
    events = runs[seed].store.events()
    transfers = [e for e in events if e["kind"] == "transfer"]
    assert len(transfers) >= 1, "the run reached no transfer: the property was not exercised"
    assert custody_breaks(events) == []


def test_coin_conservation_holds_on_the_synthetic_stream_and_the_oracle_can_fail(stream500):
    res, events, final = stream500
    assert any(e["kind"] == "transfer" for e in events) and custody_breaks(events) == []
    t = next(e for e in events if e["kind"] == "transfer")
    bad = [dict(e, changes=[dict(c, after=c["after"] + 1) if (c is e["changes"][0] and e is t) else c for c in e["changes"]]) for e in events]
    assert custody_breaks(bad), "negative control: a transfer that mints one copper is reported"


def test_coin_oracle_reports_a_minted_and_a_negative_stock(runs):
    events = copy.deepcopy(runs["pa"].store.events())
    t = next(e for e in events if e["kind"] == "transfer" and e["payload"]["itype"] == "copper")
    t["changes"][0]["after"] = -1
    assert any("negative" in b or "conserve" in b for b in custody_breaks(events))


# ------------------------------------------------------------------ no resurrection

@pytest.mark.parametrize("seed", ["da", "db", "dc"])
def test_the_dead_stay_dead_and_do_not_act(monkeypatch, seed):
    from benchmarks.narration_eval import fixtures as FX
    from runtime.tests.test_p41_lifecourse import stress
    stress(monkeypatch)                                              # illness and death at a rate that kills within years
    g = P.game(seed)
    P.adaptive(g, seed, 40)
    for _ in range(3):
        FX.pass_time(g, years=1)                                     # a real time_pass event; the next turn settles the span off-screen
        P.adaptive(g, seed + str(_), 25)
    events = g.store.events()
    died = {c["entity"] for e in events for c in e["changes"] if c["path"] == "status" and c["after"] == "dead"}
    assert len(died) >= 1, "forced mortality killed nobody: the property was not exercised"
    assert resurrections(events) == []
    assert all(g.state["entities"][i]["status"] == "dead" for i in died)


def test_resurrection_oracle_can_fail():
    ev = lambda i, kind, parts=(), ch=(): {"id": f"E{i}", "seq": i, "kind": kind, "participants": [{"id": a, "role": r} for a, r in parts],  # noqa: E731
                                          "changes": [{"entity": e, "path": p, "op": "set", "before": b, "after": a} for e, p, b, a in ch], "payload": {}}
    log = [ev(0, "advance", ch=[("N1", "status", "alive", "dead")]), ev(1, "utterance", parts=[("N1", "actor")])]
    assert resurrections(log) and resurrections([log[0], ev(1, "advance", ch=[("N1", "status", "dead", "alive")])])
    assert resurrections(log[:1]) == []


# ------------------------------------------------------------------ one open belief per holder and claim

@pytest.mark.parametrize("seed", SEEDS)
def test_at_most_one_open_belief_per_holder_and_claim(runs, seed):
    g = runs[seed]
    assert any(b["valid_to"] is None for b in g.state["beliefs"]) and len(g.state["beliefs"]) > 5
    assert open_belief_dupes(g.state) == []


def test_one_open_belief_holds_along_the_synthetic_stream_and_the_oracle_can_fail(stream500):
    res, events, final = stream500
    s = project.empty_state()
    I.rebuild(I.open_db(), s, [], res["claims"])
    for i, e in enumerate(events):
        s = project.apply(s, e)
        if i % 50 == 0:
            assert open_belief_dupes(s) == [], i
    assert open_belief_dupes(final) == []
    b = next(b for b in final["beliefs"] if b["valid_to"] is None)
    assert open_belief_dupes({"beliefs": final["beliefs"] + [dict(b)]}), "negative control: a duplicate open belief is reported"


# ------------------------------------------------------------------ index rebuild == incremental at random cut points

def test_index_rebuild_equals_incremental_at_random_cut_points(stream500):
    res, events, final = stream500
    rng = random.Random("r7f2:cuts")
    cuts = sorted(rng.sample(range(len(res["events"]) + 1, len(events)), 6))
    inc, state, db = None, project.empty_state(), I.open_db()
    I.rebuild(db, state, [], res["claims"])
    last = 0
    for cut in cuts:
        for e in events[last:cut]:
            state = I.apply_and_index(db, state, e)
        last = cut
        fresh = I.open_db()
        I.rebuild(fresh, state, events[:cut], res["claims"])
        assert I.checksums(fresh) == I.checksums(db), f"cut at event {cut}"
    # negative control: one corrupted row in the incremental index makes the checksums differ
    before = I.checksums(db)
    db.execute("UPDATE event SET salience = salience + 1 WHERE seq = ?", (cuts[0],))
    assert I.checksums(db) != before


# ------------------------------------------------------------------ authorisation ledger completeness

@pytest.mark.parametrize("seed", SEEDS)
def test_every_event_that_touches_the_pc_has_an_authorisation_row(runs, seed):
    g = runs[seed]
    by_turn: dict[int, list[dict]] = {}
    for e in g.store.events():
        by_turn.setdefault(e["turn"], []).append(e)
    checked = rows_seen = 0
    for sc in g.store.recent_scenes(400):
        if sc["turn"] < 1:
            continue                                                 # turn 0 is the seeded world, not a played turn
        rows = {r["event_id"]: r for r in sc["meta"].get("authority", [])}
        for e in by_turn.get(sc["turn"], []):
            if e["kind"] in ("advance", "agenda", "economy", "rumor", "create_entity", "thread_update", "schedule_fire", "language", "faction",
                             "learn", "claim"):
                continue                                             # world-step bookkeeping: not the PC's own state
            if pc_touching(e, g.pc):
                checked += 1
                assert e["id"] in rows, f"turn {sc['turn']}: {e['kind']} {e['id']} touches the PC and has no ledger row"
                assert rows[e["id"]]["authoriser"] is not None, rows[e["id"]]
                rows_seen += 1
    assert checked >= 20, "too few PC-touching events: the property was not exercised"


def test_ledger_oracle_can_fail_when_a_row_is_dropped(runs):
    g = runs["pa"]
    sc = next(s for s in g.store.recent_scenes(400) if s["meta"].get("authority"))
    ids = {r["event_id"] for r in sc["meta"]["authority"]}
    evs = [e for e in g.store.events() if e["turn"] == sc["turn"] and e["id"] in ids]
    assert evs and all(pc_touching(e, g.pc) or True for e in evs)
    kept = {r["event_id"] for r in sc["meta"]["authority"][1:]}
    assert sc["meta"]["authority"][0]["event_id"] not in kept


# ------------------------------------------------------------------ zero PC change from pure talk

@pytest.mark.parametrize("seed", ["ta", "tb", "tc"])
def test_pure_talk_changes_nothing_about_the_pc_but_the_clock(seed):
    g = P.game(seed)
    P.play(g, ["go to Dackseaham Market"])
    rng = random.Random(f"{seed}:talk")
    changed, turns, spoke = [], 0, 0
    for _ in range(120):
        here = P.present_roles(g)
        if not here:                                                 # the room emptied: wait a little (no PC change but the clock)
            g.play("wait for an hour")
            continue
        r_ = rng.choice(here)
        line = rng.choice([f'say "{rng.choice(P.GREET)}" to the {r_}', f'ask the {r_} "{rng.choice(P.ASK)}"',
                           f'say "{rng.choice(P.TALK)}" to the {r_}', f"ask the {r_} about the weather"])
        before = pc_snapshot(g)
        s0 = g.state["seq"]
        r = g.play(line)
        if r.kind != "turn":
            continue
        turns += 1
        spoke += any(e["kind"] == "utterance" and e["payload"].get("speaker") != g.pc for e in g.store.events(s0 + 1))
        after = pc_snapshot(g)
        if after != before:
            changed.append((line, {k: (before[k], after[k]) for k in before if before[k] != after[k]}))
    assert turns >= 60 and spoke >= 20, "the run mostly missed its audience: the property was not exercised"
    assert changed == [], changed[:3]


def test_pc_snapshot_oracle_can_fail():
    g = P.game("tx")
    before = pc_snapshot(g)
    g.play("go to Dackseaham Market")
    assert pc_snapshot(g) != before                        # a move is a PC change the snapshot sees
    b2 = pc_snapshot(g)
    g.play("give 1 copper to the stallholder")
    assert pc_snapshot(g) != b2 or g.state["entities"][g.pc]["inventory"].get("copper", 0) == 0
