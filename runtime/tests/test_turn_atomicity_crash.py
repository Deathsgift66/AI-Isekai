"""W1-NA: the turn is atomic across a process kill and across the account ledger.

Crash: a child process plays one model-lane turn on a campaign file and is killed (os._exit, no cleanup, no rollback
code of ours) at one step: after narration, inside the commit transaction, after the commit. The parent reopens the
file. The oracle is a control campaign that never crashed: the reopened campaign holds either nothing of the turn (its
canon equals the control before the turn) or all of it (its canon equals the control after the turn, chain verified,
index equal to a rebuild from the event log). A resend of the same request then leaves exactly one committed turn.

Account: a narration failure under `Account.play` is settled `failed` (0 campaign turns, 0 billable), its allowance hold
released; a transient provider error retried inside the turn takes one reservation, not two (account ledger v1.2).
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from runtime import account as ACC, index as IX, llm, memory as MEM, narration as N, project, turn
from runtime.tests.test_account_ledger import Clock, ai_scenes, rules
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_turn_atomicity import Flaky, canon, snapshot

ROOT = Path(__file__).resolve().parents[2]
LINE, RID = '"Good morning."', "req-crash"

CHILD = r"""
import os, sys
sys.path.insert(0, {root!r})
from runtime import chain, llm, memory as MEM, narration as N, store as ST, turn
from runtime.tests.test_p01_narration import NOW
from runtime.tests.test_turn_atomicity import Flaky
step = {step!r}
die = lambda *a, **k: os._exit(17)
prov = Flaky("unavailable" if step == "narration_failed" else None)
if step == "narrated":                       # the scene is written, nothing is committed yet
    real = N.hold_to_plan
    N.hold_to_plan = lambda *a, **k: (real(*a, **k), die())[0]
elif step == "narration_failed":             # the narration failed; killed before its failure is even recorded
    ST.Store.fail_request = die
elif step == "commit_events":                # inside the commit transaction: events and scene written, not committed
    chain.turn_hash = die
elif step == "commit_meter":                 # inside the commit transaction, at its last write
    ST.Store._meter = die
elif step == "after_commit":                 # committed; the index has not seen the turn
    MEM.MemoryService.after_commit = die
elif step == "after_index":                  # committed and indexed; the dependency scans have not run
    turn.Game.process_jobs = die
g = turn.Game.open({path!r}, prov, now_fn=NOW)
g.play({line!r}, {rid!r})
os._exit(0)
"""
NOTHING = ("narrated", "narration_failed", "commit_events", "commit_meter")
EVERYTHING = ("after_commit", "after_index")


def prepared(tmp_path, name):
    g = turn.Game.create(str(tmp_path / name), BRIEF, "na-crash", Flaky(), now_fn=NOW)
    g.play("go to the market")
    return g


def index_is_rebuilt_state(g) -> bool:
    db = IX.open_db()
    MEM.rebuild(db, g.store)
    return IX.checksums(db) == IX.checksums(g.memory.db)


@pytest.fixture(scope="module")
def control(tmp_path_factory):
    g = prepared(tmp_path_factory.mktemp("control"), "control.db")
    before = canon(g)
    g.play(LINE, RID)
    return before, canon(g)


@pytest.mark.parametrize("step", NOTHING + EVERYTHING)
def test_a_kill_at_any_step_recovers_to_all_of_the_turn_or_none(tmp_path, step, control):
    want_before, want_after = control
    g = prepared(tmp_path, f"{step}.db")
    assert canon(g) == want_before
    path = g.store.path
    g.store.db.close()
    g.memory.db.close()
    code = subprocess.run([sys.executable, "-c", CHILD.format(root=str(ROOT), step=step, path=path, line=LINE, rid=RID)],
                          cwd=str(ROOT), timeout=600).returncode
    assert code == 17, f"the fault at {step} was not reached"
    g2 = turn.Game.open(path, Flaky(), now_fn=NOW)
    assert g2.store.verify()["ok"] and index_is_rebuilt_state(g2)
    if step in NOTHING:
        assert canon(g2) == want_before and g2.store.request_state(RID) != "committed"
    else:
        assert canon(g2) == want_after and g2.store.request_state(RID) == "committed"
    r = g2.play(LINE, RID)                                       # the client resends: exactly one committed turn
    assert r.kind == "turn" and r.replayed == (step in EVERYTHING)
    assert canon(g2) == want_after and g2.store.verify()["ok"] and index_is_rebuilt_state(g2)
    assert g2.store.db.execute("SELECT count(*) FROM request WHERE request_id=? AND state='committed'", (RID,)).fetchone()[0] == 1


# ---------- the account ledger ----------

def account(tmp_path, allowance=3):
    return ACC.Account(tmp_path / "acct.db", "acc-na", "legend", now_fn=Clock(), rules=rules(allowance=allowance))


def test_a_narration_failure_under_the_account_charges_nothing_and_releases_its_hold(tmp_path):
    acct = account(tmp_path)
    fl = Flaky()
    g = turn.Game.create(":memory:", BRIEF, "na-acct", fl, now_fn=NOW)
    acct.attach(g)
    acct.play(g, "go to the market", request_id="r0")
    used = acct.usage()
    before = snapshot(g)
    fl.mode = "empty"                                             # the model answers, every answer empty (P1-4: "invalid" now commits)
    r = acct.play(g, LINE, request_id="r1")
    assert r.kind == "error" and "nothing happened" in r.text
    after = snapshot(g)
    assert all(after[k] == before[k] for k in before)
    u = acct.usage()
    assert (u["billable"], u["held"], u["campaign_turns"]) == (used["billable"], 0, used["campaign_turns"])
    [row] = acct.rows("r1")
    assert (row["state"], row["class"], row["campaign_turn"], row["billable"], row["hold"]) == ("settled", "failed", 0, 0, None)
    assert row["reason"].startswith("narration:")
    calls = [c for c in acct.provider_calls() if c["request_id"] == "r1"]
    assert len(calls) == 2 and row["assist"] == 2                # the operator's cost of the failed calls is on record (an
    #                                                               empty answer has nothing to repair: first try, regeneration)
    fl.mode = None
    assert acct.play(g, LINE, request_id="r1").kind == "turn"    # the retry: one turn, charged once
    assert acct.play(g, LINE, request_id="r1").replayed
    u = acct.usage()
    assert u["billable"] == used["billable"] + 1 == ai_scenes(g.store) and u["held"] == 0
    assert sorted(r["class"] for r in acct.rows("r1")) == ["failed", "gameplay_ai", "replayed"]


def test_a_transient_error_retried_inside_the_turn_reserves_once(tmp_path):
    acct = account(tmp_path)
    fl = Flaky()
    g = turn.Game.create(":memory:", BRIEF, "na-acct2", fl, now_fn=NOW)
    acct.attach(g)
    acct.play(g, "go to the market", request_id="r0")
    held: list[int] = []
    real = fl.complete

    def watching(req):
        held.append(acct.usage()["held"])
        return real(req)
    fl.complete = watching
    fl.mode, fl.times = "transient", 1
    r = acct.play(g, LINE, request_id="r1")
    assert r.kind == "turn"
    assert held and set(held) == {1}                              # one hold for the request, through the retry
    [row] = acct.rows("r1")
    assert (row["class"], row["billable"], row["attempt"]) == ("gameplay_ai", 1, 1)
    calls = [c for c in acct.provider_calls() if c["request_id"] == "r1" and c["purpose"] == "narration"]
    assert [c["outcome"].startswith("error") for c in calls] == [True, False]
    assert acct.usage()["held"] == 0 and acct.usage()["billable"] == 2


def test_exhaustion_still_refuses_before_narration_and_keeps_reflex_play(tmp_path):
    """Adjacent: the local-only gate (allowance used up) is unchanged; a reflex turn commits with no model."""
    acct = account(tmp_path, allowance=1)
    fl = Flaky()
    g = turn.Game.create(":memory:", BRIEF, "na-acct3", fl, now_fn=NOW)
    acct.attach(g)
    assert acct.play(g, "go to the market", request_id="r0").kind == "turn"
    n = len(fl.calls)
    before = snapshot(g)
    assert acct.play(g, LINE, request_id="r1").kind == "limit" and len(fl.calls) == n
    assert all(snapshot(g)[k] == before[k] for k in before)
    assert acct.play(g, "wait an hour", request_id="r2").kind == "turn" and len(fl.calls) == n
    assert [r["class"] for r in acct.rows("r1")] == ["exhausted"]
