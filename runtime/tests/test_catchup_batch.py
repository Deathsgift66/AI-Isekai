"""D2 stage 0 (batch W1-CU): an off-screen catch-up is applied as one batch on one private copy of the state.

Owner decision D2 asks for a deterministic, scalable catch-up; the staged plan (docs/proposals/absent_town_catchup_v1.md
section 7) starts with (a) batched in-place application with per-event views for the index, and (c) the daily kernel
kept as `advance_daily`. Stage 0 changes no behaviour: the oracle here is the pre-batch path itself (one `_raw`, so one
full state copy, per proposal), kept in this file, and an index rebuilt from the log."""
import time

import pytest

from runtime import calendar as cal, index, lifecourse as LIFE, offscreen as OFF, project
from runtime.tests.test_w7_xs import game, town, wait_days


def one_by_one(g, staged, props, turn_no):
    """The pre-batch `Game.apply_offscreen`, verbatim in behaviour: one `_raw` per proposal, a `_relate` item caused by
    the step just before it. Returns (state, events, index triples)."""
    g._triples = []
    code, events = None, []
    for p in props:
        if "_relate" in p:
            a, b, axis, d = p["_relate"]
            staged, e = g._raw(staged, "relate", {"a": a, "b": b, "axis": axis, "delta": d, "reason_code": code}, p["at"], p["at"],
                               turn_no, parts=[(a, "actor"), (b, "target")], summary=f"{axis} shifts", vis="private", causes=[code])
        else:
            staged, e = g._raw(staged, p["kind"], p["payload"], p["at"], p["at"], turn_no,
                               parts=[(x["id"], x["role"]) for x in p["participants"]],
                               changes=[(c["entity"], c["path"], c["op"], c["before"], c["after"]) for c in p["changes"]],
                               summary=p["summary"], vis=p["visibility"])
            code = staged["events"][-1]["code"]
        events.append(e)
    return staged, events, list(g._triples)


def span(g, days, town_id=None):
    d0 = cal.day(g.state["clock"])
    props, _ = OFF.advance_daily(g.state, g.region, town_id or town(g), d0, d0 + days, g.seed, pc=g.pc)
    return props


def later_changed(events, final):
    """People who took part in an event and whose status or place differs at the end of the span (an index built from the
    final state alone would perceive them wrongly)."""
    return {p["id"] for e in events for p in e["participants"]
            if final["entities"].get(p["id"], {}).get("type") == "npc"} & \
        {c["entity"] for e in events for c in e["changes"] if c["path"] in ("status", "loc")}


@pytest.mark.parametrize("seed,days", [("cu1", 30), ("cu2", 400), ("cu3", 400), ("cu4", 200)])
def test_batched_catch_up_produces_the_same_events_and_records(seed, days):
    g = game(seed)
    props = span(g, days)
    assert len(props) > 40
    a_state, a_events, _ = one_by_one(g, g.state, props, 99)
    before = project.records(g.state)
    b_state, b_events, triples = OFF.apply_batch(g.state, props, 99, g.now_fn())
    assert b_events == a_events
    assert project.records(b_state) == project.records(a_state)
    assert project.records(g.state) == before, "the input state is never mutated"
    assert [t[2] for t in triples] == b_events


def _index_from_triples(g, triples):
    db = index.open_db()
    index.rebuild(db, g.state, g.store.events())
    with db:
        for before, after, ev in triples:
            index.update(db, before, after, ev, tx=False)
    return db


@pytest.mark.parametrize("seed", ["cu2", "cu3", "cu10"])
def test_the_index_after_a_batched_catch_up_equals_a_rebuild_and_the_one_by_one_index(seed, monkeypatch):
    # more illness than usual, so people who act early in the span die later in it (their earlier events must still be
    # perceived by them, which an index built from the final state alone would get wrong)
    monkeypatch.setitem(LIFE.LC, "bands", [dict(x, onset_yearly=min(1.0, x["onset_yearly"] * 6)) for x in LIFE.LC["bands"]])
    g = game(seed)
    props = span(g, 400)
    b_state, b_events, b_triples = OFF.apply_batch(g.state, props, 99, g.now_fn())
    a_state, a_events, a_triples = one_by_one(g, g.state, props, 99)
    assert later_changed(b_events, b_state), "the span should hold someone whose status or place changes after they acted"
    rebuilt = index.open_db()
    index.rebuild(rebuilt, b_state, g.store.events() + b_events)
    batched, single = _index_from_triples(g, b_triples), _index_from_triples(g, a_triples)
    assert index.checksums(batched) == index.checksums(rebuilt)
    assert index.checksums(batched) == index.checksums(single)
    assert sorted(batched.execute("SELECT * FROM observation").fetchall()) == sorted(single.execute("SELECT * FROM observation").fetchall())


def test_a_return_after_a_long_absence_commits_a_batched_catch_up_whose_live_index_equals_a_rebuild():
    # a seed whose home town is left alone while the PC is away: an open case or mystery there keeps it synced every turn
    # (the watch acts where it has business, `consistency.watch_towns`), so there would be little to catch up on return.
    # cu6 was that seed until the town's wealthy and their guards (2026-11-22) changed who heard its theft first.
    g = game("cu11")
    home = town(g)
    from runtime import region as R
    away = sorted(R.neighbors(g.region, home), key=lambda x: x[1]["hours"]["foot"])[0][0]
    g.play(f"go to {g.state['entities'][away]['name']}")
    wait_days(g, 45)
    assert cal.day(g.state["clock"]) - g.state["entities"][home]["sim_day"] > 20, "the premise: the home town's days lag"
    n = g.state["seq"]
    g.play(f"go to {g.state['entities'][home]['name']}")
    caught = [e for e in g.store.events(n + 1) if e["t_start"] < g.state["clock"] - 1440]
    assert len(caught) > 20, "the home town's 45 days should be caught up on return"
    db = index.open_db()
    index.rebuild(db, g.state, g.store.events())
    assert index.checksums(db) == index.checksums(g.memory.db)
    assert project.records(project.replay(g.store.events())) == project.records(g.state)


def test_a_rejected_step_drops_the_whole_span_and_records_an_incident():
    g = game("cu1")
    props = span(g, 60)
    mid = next(i for i in range(len(props) // 2, len(props)) if "kind" in props[i])   # a step, not a `_relate` item after one
    bad = dict(props[mid])
    bad["changes"] = [dict(c, before="not what canon holds") for c in bad["changes"]] or \
        [{"entity": g.pc, "path": "hp", "op": "set", "before": -999, "after": 1}]
    props[mid] = bad
    g._triples, g._news = [], ["news that must not stand"]
    st, evs = g.apply_offscreen(g.state, [], props, 99)
    assert st is g.state and evs == [] and g._triples == [] and g._news == []
    assert [x["request_id"] for x in g.store.get_meta("incidents", [])] == ["world-step:offscreen"]


def test_batching_is_much_cheaper_than_one_copy_per_event(monkeypatch):
    """Why it is cheaper, counted exactly: the batch copies the state once, the old path once per event. And how much,
    timed: each side is the best of three runs (CPU time), so a busy machine's noise does not decide it; the bar (3x)
    is unchanged. Under a loaded full-suite run a single timing pair measured 0.21 s vs 0.35 s and failed the bar."""
    g = game("cu2")
    props = span(g, 400)
    copies, real_copy = [0], project._copy
    monkeypatch.setattr(project, "_copy", lambda st: (copies.__setitem__(0, copies[0] + 1), real_copy(st))[1])
    OFF.apply_batch(g.state, props, 99, g.now_fn())
    batch_copies, copies[0] = copies[0], 0
    one_by_one(g, g.state, props, 99)
    assert batch_copies == 1 and copies[0] >= len(props) // 2, (batch_copies, copies[0])
    monkeypatch.setattr(project, "_copy", real_copy)

    def best(f, n=3):
        out = []
        for _ in range(n):
            t = time.process_time()
            f()
            out.append(time.process_time() - t)
        return min(out)
    single = best(lambda: one_by_one(g, g.state, props, 99))
    batched = best(lambda: OFF.apply_batch(g.state, props, 99, g.now_fn()))
    assert batched * 3 < single, (batched, single)


def test_the_daily_kernel_is_kept_as_advance_daily():
    assert OFF.advance_daily is OFF.advance


def test_the_operators_fallback_path_records_the_same_and_indexes_alike(monkeypatch):
    """rules/catchup.json `batch_apply: false` turns the batch off (one copy per event, real before and after states)."""
    g = game("cu3")
    props = span(g, 200)
    a_state, a_events, a_triples = OFF.apply_batch(g.state, props, 99, g.now_fn(), batched=False)
    b_state, b_events, b_triples = OFF.apply_batch(g.state, props, 99, g.now_fn())
    assert a_events == b_events and project.records(a_state) == project.records(b_state)
    assert index.checksums(_index_from_triples(g, a_triples)) == index.checksums(_index_from_triples(g, b_triples))
    monkeypatch.setitem(OFF.CU, "batch_apply", False)
    c_state, c_events, c_triples = OFF.apply_batch(g.state, props, 99, g.now_fn())
    assert c_triples[0][0] is g.state and c_triples[-1][1] is c_state, "the slow path: real states"
