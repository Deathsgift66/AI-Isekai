"""Per-turn cost that grew with the campaign (soak 2026-11-25, P0).

The 10,000-turn soak stopped twice at turn 9,630 on one line ("i have been walking since before light. anything hot in
the kitchen?", 10.2 s and 11.4 s, limit 10 s). Fifteen people were present and the line had no listener, so the addressee
check (interpret.addressee_matters) dry-ran the NPC speech planner for each of them, once per re-reading of the line.
Three costs multiplied there, and two of them grew with play:

1. duplicate work: the same (listener, words, reading) was planned once per re-read (75 plans, 45 distinct);
2. claims x beliefs: speech helpers asked `project._holds` (a scan of every belief) once per claim the PC ever made
   (16,545 scans in that turn; at 120,000 turns about 500 million comparisons per call);
3. regex thrash: a pattern per person and place in the world, built per call; once the world's names outgrew the `re`
   module's cache (512) every call recompiled them (34,671 compiles in that turn).

Each test reproduces one cause against the code before the fix, and checks the fixed code gives the same answers.
"""
from __future__ import annotations

import contextvars
import re
from types import SimpleNamespace

from runtime import interpret as IP
from runtime import project
from runtime import speech as SP
from runtime.tests.test_round7_followup_engine import _two_here

LINE = "i have been walking since before light. anything hot in the kitchen?"


# ---------------------------------------------------------------- 1. the addressee check plans each listener once

def _counting_plan(monkeypatch):
    calls = []
    real = SP.plan

    def plan(w, c, words, speech, turn, history, reading=None, query=None):
        calls.append((c, words, repr(reading)))
        return real(w, c, words, speech, turn, history, reading=reading, query=query)
    monkeypatch.setattr(SP, "plan", plan)
    return calls


def test_the_addressee_check_plans_each_listener_once_per_reading(monkeypatch):
    g, here = _two_here()
    calls = _counting_plan(monkeypatch)
    it = IP.interpret(g, LINE)
    assert calls, "precondition: no listener, so the check plans for each person here"
    assert len(calls) == len(set(calls)), f"{len(calls) - len(set(calls))} duplicate plans of {len(calls)}"
    assert {c for c, _, _ in calls} <= set(here)
    assert not it.clarification.needed and it.addressees[0].role == "room"


def test_the_memo_changes_no_reading(monkeypatch):
    """The same lines read the same with the per-call memo switched off (every re-read plans afresh, as before)."""
    g, _ = _two_here()
    lines = [LINE, "The road was long.", "Can you lend me five copper?", "You are a fool.", "Where can I find a healer?"]
    with_memo = [IP.interpret(g, x).to_dict() for x in lines]
    off = contextvars.ContextVar("off", default=None)
    monkeypatch.setattr(IP, "_PLANNED", SimpleNamespace(set=lambda v: None, reset=lambda t: None, get=off.get))
    assert [IP.interpret(g, x).to_dict() for x in lines] == with_memo


def test_the_memo_lives_for_one_interpretation_only(monkeypatch):
    g, _ = _two_here()
    calls = _counting_plan(monkeypatch)
    IP.interpret(g, LINE)
    first = len(calls)
    IP.interpret(g, LINE)
    assert len(calls) == 2 * first                        # a new line (a new turn's world) is planned afresh
    assert IP._PLANNED.get() is None


# ---------------------------------------------------------------- 2. what a listener holds: one pass, not one per claim

class _Beliefs(list):
    passes = 0

    def __iter__(self):
        type(self).passes += 1
        return super().__iter__()

    def __reversed__(self):
        type(self).passes += 1
        return super().__reversed__()


def _long_memory(n=2000):
    """A listener who has heard n things the PC said, and n beliefs about other things."""
    claims, beliefs = {}, _Beliefs()
    for i in range(n):
        cid = f"CLM-{i:06d}"
        claims[cid] = {"kind": "pc_said", "by": "PC-1", "seq": i, "about": "PC-1",
                       "statement": f'the stranger said: "word{i} about the mill and the barley {i % 7}"'}
        beliefs.append({"holder_id": "NPC-1" if i % 3 else "NPC-2", "claim_id": cid, "valid_to": None if i % 5 else 10,
                        "stance": "true"})
    return SimpleNamespace(state={"claims": claims, "beliefs": beliefs, "entities": {}}, pc="PC-1")


def _old_told_by_pc(w, npc_id, question):
    """The answer as it was computed before the fix (one `_holds` scan per claim), for comparison."""
    want = SP._stems(re.sub(r"\bown(?:ed)? up(?: to)?\b", " ", question, flags=re.I)) \
        - {"tell", "told", "said", "say", "remember", "yesterday", "today", "earlier"} - SP._TELLING_STEMS
    best = None
    for cid, c in w.state["claims"].items():
        if c.get("kind") != "pc_said" or c.get("by") != w.pc or project._holds(w.state, npc_id, cid) is None:
            continue
        shared = len(want & SP._stems(c.get("statement", "").split(":", 1)[-1]))
        if shared and (best is None or (shared, c.get("seq", 0)) > best[0]):
            best = ((shared, c.get("seq", 0)), cid, c["statement"])
    return (best[1], best[2]) if best else None


def test_what_the_pc_told_a_listener_is_found_in_one_pass_over_the_beliefs():
    w = _long_memory()
    for q in ("what did I tell you about the barley?", "what did I say about word1234?", "what did I tell you about the moon?"):
        _Beliefs.passes = 0
        got = SP._told_by_pc(w, "NPC-1", q)
        assert _Beliefs.passes <= 1, f"{_Beliefs.passes} passes over the beliefs for one question (one per claim before the fix)"
        assert got == _old_told_by_pc(w, "NPC-1", q), q


def test_the_other_holders_of_the_pcs_words_are_read_in_one_pass():
    w = _long_memory()
    _Beliefs.passes = 0
    got = SP._held_pc_said(w, "NPC-1")
    assert _Beliefs.passes <= 1
    assert [cid for cid, _ in got] == sorted((cid for cid in w.state["claims"] if project._holds(w.state, "NPC-1", cid)),
                                             key=lambda k: w.state["claims"][k]["seq"])


# ---------------------------------------------------------------- 3. name patterns compile only for names in the line

def _crowded(n=1500):
    ents = {"PC-1": {"id": "PC-1", "type": "pc", "name": "Wren"}}
    for i in range(n):
        ents[f"NPC-{i:06d}"] = {"id": f"NPC-{i:06d}", "type": "npc", "name": f"Person{i:04d} Name{i:04d}",
                                "short": f"Person{i:04d}", "role": "drover"}
    for i in range(n // 3):
        ents[f"LOC-{i:06d}"] = {"id": f"LOC-{i:06d}", "type": "loc", "name": f"Placeton{i:04d} Ford{i:04d}", "kind": "ford"}
    return SimpleNamespace(state={"entities": ents}, pc="PC-1")


def _compiles(monkeypatch):
    seen = []
    real = re._compiler.compile

    def compile_(p, flags=0):
        seen.append(p)
        return real(p, flags)
    monkeypatch.setattr(re._compiler, "compile", compile_)
    return seen


def test_a_world_of_many_names_compiles_only_the_names_a_line_uses(monkeypatch):
    w = _crowded()
    low = "have you seen person0042 or anyone from placeton0007 ford0007 lately?"
    SP._rx.cache_clear()
    re.purge()
    seen = _compiles(monkeypatch)
    got = SP.mentions(w, low, None)
    ids, _ = SP._named_places(w, low)
    assert len(seen) <= 10, f"{len(seen)} patterns compiled for a line naming one person and one place"
    assert [n for n, _ in got] == ["person0042"] and "LOC-000007" in ids
    seen.clear()
    for _ in range(3):                                   # the same names again: nothing is compiled twice
        SP.mentions(w, low, None)
        SP._named_places(w, low)
    assert seen == []


def test_the_prefilter_finds_what_the_pattern_finds():
    """The literal test before each pattern never hides a match: the pattern needs the literal."""
    for n, low, want in [("don", "don's here", True), ("don", "don't go", False), ("thomas", "thomas' cart", True),
                         ("mae", "maeve came", False), ("ash", "the ash tree", True), ("ash", "nothing here", False)]:
        assert SP._said(n, low) is want, (n, low)
        assert (re.search(SP._name_rx(n), low) is not None) is want, (n, low)


# ---------------------------------------------------------------- 4. the soak records cost and memory as it goes

def test_trend_reads_a_growing_cost_as_a_slope_and_a_flat_one_as_none():
    from benchmarks.voy import soak as SK
    flat = [{"turns": t, "p50_ms": 200.0, "p95_ms": 900.0, "max_s": 3.0, "rss_mb": 300.0, "py_objects": 270000}
            for t in range(500, 10001, 500)]
    grow = [dict(iv, p95_ms=900.0 + iv["turns"] * 0.2) for iv in flat]
    tf, tg = SK.trend(flat), SK.trend(grow)
    assert tf["p95_ms_per_1000_turns"] == 0 and tf["p95_last_over_first"] == 1.0
    assert tg["p95_ms_per_1000_turns"] == 200.0 and tg["p95_last_over_first"] > 2
    assert SK.trend(flat[:2]) == {}


def test_a_short_soak_reports_each_interval(monkeypatch, tmp_path):
    from benchmarks.voy import soak as SK
    monkeypatch.setattr(SK, "INTERVAL", 20)
    res = SK.soak(str(tmp_path / "s.db"), "longrun-cost", "rich", 60, log=lambda s: None)
    assert res["ok"], res.get("why")
    ivs = res["intervals"]
    assert [iv["turns"] for iv in ivs] == [20, 40, 60]
    for iv in ivs:
        assert iv["rss_mb"] > 0 and iv["py_objects"] > 0 and iv["lines"] >= 20
        assert iv["p50_ms"] <= iv["p95_ms"] <= iv["max_s"] * 1000
    assert ivs[-1]["events"] > ivs[0]["events"]
    assert set(res["trend"]) >= {"p50_ms_per_1000_turns", "p95_ms_per_1000_turns", "rss_mb_per_1000_turns"}


# ---------------------------------------------------------------- 5. round 2 (10,000-turn soak, intervals): what grew with the world
# p95 grew 315 ms per 1,000 turns and the process 49 MB per 1,000 turns. A profile of 300 turns at 1,500 and at 10,000
# turns put the growth in five places, each a pass over a table that grows with play, repeated many times a turn:
# project.apply deep-copied every person on every event (about 30 applies a turn: 9,621 copies of 444 people in 300
# turns), the child-safety commit check projected each batch three times at authorise and three times in the commit,
# the claim gate's history view built a row for every belief of the people present (2.1 million rows in 300 turns, cut
# to 400 after), the reputation view scanned every belief in the world once per person per call, and "since your last
# visit" replayed history from the nearest checkpoint (1 s a call at 10,000 turns, tens of seconds at 120,000).

def test_an_event_copies_only_the_rows_it_touches_and_never_changes_the_state_before(stream500):
    res, events, final = stream500
    s = project.empty_state()
    worst = 0
    for i, ev in enumerate(events):
        if i % 7 == 0:                                   # the state before is never written (apply is pure)
            frozen = project.canonical_json(s)
        after = project.apply(s, ev)
        if i % 7 == 0:
            assert project.canonical_json(s) == frozen, f"event {ev['seq']} ({ev['kind']}) changed the state before it"
        for k in getattr(project, "COW", ()):
            assert type(after.get(k, {})) is dict, f"{k}: a copy-on-touch table left in a published state"
        if len(s["entities"]) > 40:
            fresh = sum(1 for k, e in after["entities"].items() if s["entities"].get(k) is not e)
            worst = max(worst, fresh)
        s = after
    assert len(s["entities"]) >= 40 and worst <= 8, f"{worst} of {len(s['entities'])} rows copied for one event"
    assert project.records(s) == project.records(final)
    assert project.records(project.replay(events)) == project.records(final)      # in-place replay agrees with event by event


def test_a_snapshot_taken_mid_fold_is_not_written_by_the_fold(stream500):
    """supersede.Fold keeps the state before a superseded batch while it folds on in place: the two never share a row
    that either writes (a table replay code made with setdefault is a plain dict until the fork)."""
    res, events, final = stream500
    s = project._copy(project.empty_state())
    for ev in events[:len(events) // 2]:
        s = project._apply_inplace(s, ev)
    snap = project._fork(s)
    frozen = project.canonical_json(project._settle(project._copy(snap)))
    for ev in events[len(events) // 2:]:
        s = project._apply_inplace(s, ev)
    assert project.canonical_json(project._settle(project._copy(snap))) == frozen
    assert project.records(project._settle(s)) == project.records(final)


def test_the_child_safety_check_projects_a_batch_once(monkeypatch, stream500):
    from runtime import safety as SAFE
    res, events, final = stream500
    st = project.replay(events[:-6])
    evs = events[-6:]
    calls = []
    real = project.apply
    monkeypatch.setattr(project, "apply", lambda s, e: calls.append(e["seq"]) or real(s, e))
    if hasattr(SAFE, "_PROJECTED"):
        SAFE._PROJECTED[:] = [None, None, None]
    view = SimpleNamespace(state=st, seed="s500", pc=res["pc_id"], store=None)
    first = SAFE.batch_problems(view, evs), SAFE.minor_effects(view, evs)
    assert len(calls) == len(evs), f"{len(calls)} projections of a {len(evs)}-event batch"
    assert (SAFE.batch_problems(view, evs), SAFE.minor_effects(view, evs)) == first and len(calls) == len(evs)
    changed = [dict(e, summary=e.get("summary", "") + "!") for e in evs]          # another batch is projected afresh
    SAFE.batch_problems(view, changed)
    assert len(calls) == 2 * len(evs)


def test_the_claim_history_view_builds_no_row_past_its_cap(monkeypatch):
    from runtime import claims as CL
    w = _long_memory(3000)
    st = dict(w.state, entities={"PC-1": {"type": "pc"}, "NPC-1": {"type": "npc"}, "NPC-2": {"type": "npc"}})
    for c in st["claims"].values():
        c["about"], c["truth"] = "PC-1", "true"
    built = []
    real = CL._belief_row
    monkeypatch.setattr(CL, "_belief_row", lambda *a: built.append(a) or real(*a))
    got = CL.history(None, st, "PC-1", holders=["NPC-1", "NPC-2"], cap=50)
    assert len(got["beliefs"]) == 50 and len(built) <= 60, f"{len(built)} rows built for 50 kept"
    monkeypatch.setattr(CL, "_belief_row", real)
    full = CL.history(None, st, "PC-1", holders=["NPC-1", "NPC-2"], cap=10 ** 6)
    assert got["beliefs"] == full["beliefs"][:50] and got["pc_knows"] == full["pc_knows"][:50]


def test_what_a_person_has_heard_of_the_pc_reads_only_their_own_beliefs():
    from runtime import consequence as CQ, knows as KW
    w = _long_memory(3000)
    st = dict(w.state, entities={"PC-1": {"type": "pc", "name": "Wren"}, "NPC-1": {"type": "npc"}, "NPC-2": {"type": "npc"}},
              place_claims={})
    for i, c in enumerate(st["claims"].values()):
        c.update(about="PC-1", deed="theft" if i % 4 else None, truth="true")
    for b in st["beliefs"]:
        b.update(source_kind="witnessed", valid_from=0)

    def old(npc):                                        # the scan before the fix
        out = []
        for b in st["beliefs"]:
            c = st["claims"].get(b["claim_id"])
            if b["holder_id"] == npc and b["valid_to"] is None and c and c.get("about") == "PC-1" and c.get("deed"):
                out.append((c["deed"], CQ.CQ["witness_weight"] * CQ._decay(100 - b["valid_from"])))
        return out
    getattr(KW, "_HELD", []).clear()
    _Beliefs.passes = 0
    for _ in range(5):
        for npc in ("NPC-1", "NPC-2"):
            assert CQ.views(st, {}, npc, "PC-1", 100) == old(npc)
    assert _Beliefs.passes <= 1 + 10, "the grouping is built once for the list, not once per person per call"
    _Beliefs.passes = 0
    for _ in range(5):
        CQ.views(st, {}, "NPC-1", "PC-1", 100)
    assert _Beliefs.passes == 0


def test_since_your_last_visit_works_back_from_now_and_agrees_with_a_replay():
    from benchmarks.voy import soak as SK, world as W, phrasing as PH
    from runtime import recall as RCL, lifecourse as LC
    import tempfile, os
    W.unlimit_rate()
    run = W.Run(os.path.join(tempfile.mkdtemp(), "v.db"), "since-visit", "rich", now=W.Clock())
    L = PH.Lines("since-visit")
    places = run.places()
    home = run.g.state["entities"][run.g.state["entities"][run.pc]["loc"]]["name"]
    done = 0
    while done < 120:
        done += run.say(SK._line(L, run, home, places, False).text).kind == "turn"
    g = run.g
    g.memory.catch_up()
    st, head = g.state, g.store.head()[0]
    ids = [k for k, e in st["entities"].items() if e.get("type") in ("npc", "pc")]
    reads = []
    real = g.store.db.execute
    for x in sorted({head // 5, head // 3, head // 2, head - 40, head - 3}):
        got = RCL.people_at(g.memory, g.store, st, ids, x, staged=[])
        assert RCL.people_at(g.memory, g.store, st, ids, x) is None          # a state no turn vouches for is replayed
        want = g.store.state_at(x)
        assert got is not None
        assert {k: _pruned(v) for k, v in got.items()} == {k: _pruned(want["entities"][k]) for k in ids if k in want["entities"]}, x
        keep = set(ids) - {g.pc}
        assert LC.summary({"entities": got}, st, g.pc, keep=keep, limit=50) == LC.summary(want, st, g.pc, keep=keep, limit=50)


def _pruned(x):
    """An intermediate dict that undoing a change leaves empty reads as absent (the recap reads truthiness only)."""
    if isinstance(x, dict):
        return {k: _pruned(v) for k, v in x.items() if _pruned(v) != {}}
    return x


class _EveryRow:
    """The link view the checks had before: every person's links worked out in every state of the batch."""

    def __init__(self, seq):
        from runtime import safety as SAFE
        self.seq, self.S = seq, SAFE

    def links(self, j):
        st = self.seq[j]
        return {k: ls for k in st["entities"] if (ls := self.S._links(st, k))}

    def referring(self, ids, j):
        return set(self.seq[j]["entities"])


def test_the_child_safety_checks_read_only_the_rows_a_batch_changes_and_say_the_same(monkeypatch, stream500):
    from runtime import safety as SAFE
    res, events, final = stream500
    pc = res["pc_id"]
    states = [project.empty_state()]
    for ev in events:
        states.append(project.apply(states[-1], ev))
    batches = 0
    for start in range(len(events) - 520, len(events) - 4, 9):
        evs = events[start:start + 4]
        st = states[start]
        view = SimpleNamespace(state=st, seed="s500", pc=pc, store=None)
        SAFE._PROJECTED[:] = [None, None, None]
        got = (SAFE.state_problems(st, "s500", evs, pc), SAFE.minor_effects(view, evs), SAFE.batch_problems(view, evs))
        with monkeypatch.context() as m:
            m.setattr(SAFE, "_link_view", _EveryRow)
            SAFE._PROJECTED[:] = [None, None, None]
            want = (SAFE.state_problems(st, "s500", evs, pc), SAFE.minor_effects(view, evs), SAFE.batch_problems(view, evs))
        assert got == want, start
        batches += 1
    assert batches > 50
    lv = SAFE._LinkView(states[-6:])
    for j in range(6):                                  # the view itself: equal to every row worked out
        assert lv.links(j) == _EveryRow(states[-6:]).links(j)


def test_a_new_partner_link_to_a_minor_is_still_seen_through_an_unchanged_row():
    """The one way an untouched row's links change: it names a person the batch creates (the target's type test). A
    stranger row that names an id in a field the engine does not know, and the batch then makes that id a child."""
    from runtime import safety as SAFE
    st = project.empty_state()
    st["entities"] = {"PC-1": {"id": "PC-1", "type": "pc", "age": 30},
                      "NPC-1": {"id": "NPC-1", "type": "npc", "age": 30, "betrothed": "NPC-9"}}
    kid = {"id": "NPC-9", "type": "npc", "age": 9}
    after = dict(st, entities=dict(st["entities"], **{"NPC-9": kid}))
    seq = [st, after]
    lv = SAFE._LinkView(seq)
    assert lv.links(0) == {} and lv.links(1) == {"NPC-1": ["NPC-9"]}
    assert lv.links(1) == _EveryRow(seq).links(1)


def test_who_the_pc_struck_is_read_from_the_blows_not_from_every_event_of_the_pc():
    """claims.history's harm query scanned every posting of the PC (34 ms at 10,000 turns, growing): it now starts
    from the damage events (index event_kind) and gives the same people."""
    import random
    from runtime import claims as CL, index as IX
    db = IX.open_db()
    rng = random.Random(7)
    people = ["PC-1"] + [f"NPC-{i}" for i in range(12)]
    for seq in range(1, 3000):
        kind = rng.choice(["damage"] + ["utterance", "move", "transfer"] * 6)
        db.execute("INSERT INTO event(seq, kind) VALUES (?,?)", (seq, kind))
        who = rng.sample(people, 3)
        for r, e in zip(("actor", "target", "witness"), who):
            db.execute("INSERT INTO event_entity VALUES (?,?,?)", (e, seq, r))
    old = ("SELECT DISTINCT ee2.entity_id FROM event_entity ee JOIN event e ON e.seq=ee.seq JOIN event_entity ee2 ON ee2.seq=ee.seq "
           "WHERE ee.entity_id=? AND ee.role='actor' AND e.kind='damage' AND ee2.entity_id<>?")
    for who in people:
        got = set(db.execute(CL._HARM_SQL, (who, who)))
        assert got and got == set(db.execute(old, (who, who)))
    plan = " ".join(str(r) for r in db.execute("EXPLAIN QUERY PLAN " + CL._HARM_SQL, ("x", "x")))
    assert "event_kind" in plan and "SCAN" not in plan, plan


def test_a_dropped_campaign_leaves_nothing_of_its_turns_alive(tmp_path):
    """Memory that grows in a long run is the campaign's own state, never what play leaves behind: after the game is
    dropped no turn result, reading or speech plan of it is still reachable but through a bounded memo (the soak harness
    kept every result in its log, 2026-11-26)."""
    import gc
    from benchmarks.voy import soak as SK, world as W, phrasing as PH
    names = ("TurnResult", "Game", "Reading", "SpeechActs")
    gc.collect()
    before = {n: sum(1 for o in gc.get_objects() if type(o).__name__ == n) for n in names}   # other tests' games, if any
    W.unlimit_rate()
    run = W.Run(str(tmp_path / "d.db"), "dropped", "rich", now=W.Clock())
    L = PH.Lines("dropped")
    places = run.places()
    home = run.g.state["entities"][run.g.state["entities"][run.pc]["loc"]]["name"]
    done = 0
    while done < 40:
        done += run.say(SK._line(L, run, home, places, False).text).kind == "turn"
    assert run.log and all(set(x) == {"turn", "text", "kind", "request_id"} for x in run.log)
    run.g.store.db.close()
    run.g.memory.db.close()
    del run.g
    import sys
    caches = [v for name, m in list(sys.modules.items()) if name.startswith("runtime.") and not name.startswith("runtime.tests")
              for v in vars(m).values() if hasattr(v, "cache_info")]
    assert caches and all(c.cache_info().maxsize for c in caches), "every memo in the runtime is bounded"
    for c in caches:                                     # what the bounded memos hold (a reading per wording) is not left over
        c.cache_clear()
    gc.collect()
    left = {n: sum(1 for o in gc.get_objects() if type(o).__name__ == n) - before[n] for n in names}
    assert all(v <= 0 for v in left.values()), left
