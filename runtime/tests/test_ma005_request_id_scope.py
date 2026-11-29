"""MA-005 (audit A8-01): a request id names one operation of one campaign of an account.

A turn committed in campaign B under an id that campaign A already committed used to settle as a free "replay" (billable 0).
Now the id belongs to the campaign that first used it: another campaign's use is refused before it runs, a genuine retry in
the owning campaign stays free, and a commit that reached a campaign without the account wrapper is billed once.

Oracles are independent of runtime.account: the expected billing is written out from what each test submits, and it is
checked against raw SQL on the account ledger file and on each campaign file (committed request rows, scenes, usage rows
with a model answer), never against Account.usage()."""
from __future__ import annotations

import datetime as dt
import sqlite3
import threading

import pytest

from runtime import account as ACC, llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW as GAME_NOW

AI = "I juggle"
ANSWERED = ("end_turn", "stop_sequence", "max_tokens")
NO_RATE = {"requests_per_minute": 10**6, "free_per_minute": 10**6, "free_per_day": 10**6}


class Clock:
    def __init__(self, iso="2026-11-04T12:00:00Z"):
        self.set(iso)

    def __call__(self):
        return self.t.strftime("%Y-%m-%dT%H:%M:%SZ")

    def set(self, iso):
        self.t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def acct(tmp_path, clock, allowance=50):
    return ACC.Account(tmp_path / "acct.db", "acc-ma005", "legend", now_fn=clock,
                       rules={"tiers": {"legend": {"monthly_ai_turns": allowance}}, "rate": NO_RATE})


def campaigns(tmp_path, names="ABC"):
    return {n: turn.Game.create(str(tmp_path / f"{n}.db"), BRIEF, f"ma005-{n}", llm.ScriptedProvider(N.scripted_narrator),
                                now_fn=GAME_NOW) for n in names}


def reopen(tmp_path, name):
    return turn.Game.open(tmp_path / f"{name}.db", llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)


# ---------- raw-SQL oracles ----------

def _q(path, sql, args=()):
    db = sqlite3.connect(path)
    try:
        return db.execute(sql, args).fetchall()
    finally:
        db.close()


def cid(tmp_path, name):
    return _q(tmp_path / f"{name}.db", "SELECT json_extract(value,'$') FROM meta WHERE key='campaign_id'")[0][0]


def ai_requests(tmp_path, name) -> set:
    """Request ids committed in this campaign file with a scene whose model call answered."""
    q = (f"SELECT DISTINCT s.request_id FROM scene s JOIN request r ON r.request_id=s.request_id AND r.state='committed' "
         f"JOIN usage u ON u.request_id=s.request_id AND u.turn=s.turn WHERE s.turn>0 AND u.outcome IN ({','.join('?' * len(ANSWERED))})")
    return {r[0] for r in _q(tmp_path / f"{name}.db", q, ANSWERED)}


def has_request(tmp_path, name, rid) -> bool:
    return bool(_q(tmp_path / f"{name}.db", "SELECT 1 FROM request WHERE request_id=?", (rid,)))


def billed(tmp_path, name, period=None) -> tuple[int, int]:
    """(billable, campaign_turn) on the raw ledger rows of one campaign (optionally one period)."""
    sql = "SELECT coalesce(sum(billable),0), coalesce(sum(campaign_turn),0) FROM ledger WHERE campaign_id=?"
    args = [cid(tmp_path, name)]
    if period:
        sql += " AND period=?"
        args.append(period)
    return tuple(_q(tmp_path / "acct.db", sql, args)[0])


def billed_rows(tmp_path, name, rid) -> int:
    return _q(tmp_path / "acct.db", "SELECT count(*) FROM ledger WHERE campaign_id=? AND request_id=? AND billable=1",
              (cid(tmp_path, name), rid))[0][0]


def open_rows(tmp_path) -> int:
    return _q(tmp_path / "acct.db", "SELECT count(*) FROM ledger WHERE state='open'")[0][0]


def assert_books(tmp_path, expected: dict, period=None):
    """expected: campaign name -> set of request ids I expect to have run as AI turns (each billed exactly once)."""
    for name, want in expected.items():
        assert ai_requests(tmp_path, name) == want, name
        assert billed(tmp_path, name, period) == (len(want), len(want)), name
        for rid in want:
            assert billed_rows(tmp_path, name, rid) == 1, (name, rid)
    assert open_rows(tmp_path) == 0


# ---------- the reproduced class ----------

def test_an_id_committed_in_A_is_refused_in_B_and_C_and_A_retries_stay_free(tmp_path):
    a = acct(tmp_path, Clock())
    G = campaigns(tmp_path)
    for g in G.values():
        a.attach(g)
    for rid in ("rid-1", "a-0", "a-1"):
        assert a.play(G["A"], AI, request_id=rid).kind == "turn"
    for name in "BCBC":                                  # the A8-01 reproduction: A's ids sent again from B and C
        for rid in ("rid-1", "a-0", "a-1"):
            r = a.play(G[name], f"{AI} again", request_id=rid)
            assert r.kind != "turn" and not r.replayed
    for name in "BC":
        for rid in ("rid-1", "a-0", "a-1"):
            assert not has_request(tmp_path, name, rid)  # nothing reached the campaign
    for rid in ("rid-1", "a-0", "a-1"):                  # A's genuine retries after the reuse: answered, free
        r = a.play(G["A"], AI, request_id=rid)
        assert r.kind == "turn" and r.replayed
    for name in "BC":                                    # fresh ids in B and C play and are billed
        assert a.play(G[name], AI, request_id=f"{name}-own").kind == "turn"
    assert_books(tmp_path, {"A": {"rid-1", "a-0", "a-1"}, "B": {"B-own"}, "C": {"C-own"}})
    rej = _q(tmp_path / "acct.db", "SELECT count(*), sum(billable), sum(campaign_turn) FROM ledger WHERE class='rejected'")[0]
    assert rej == (12, 0, 0)


def test_a_same_campaign_retry_is_never_billed_twice(tmp_path):
    a = acct(tmp_path, Clock())
    G = campaigns(tmp_path, "A")
    a.attach(G["A"])
    first = a.play(G["A"], AI, request_id="once")
    again = [a.play(G["A"], AI, request_id="once") for _ in range(3)]
    assert first.kind == "turn" and not first.replayed and all(r.replayed for r in again)
    assert_books(tmp_path, {"A": {"once"}})


class Boom(Exception):
    pass


def test_a_failed_turn_is_free_and_its_id_stays_with_its_campaign(tmp_path):
    a = acct(tmp_path, Clock())
    G = campaigns(tmp_path, "AB")
    for g in G.values():
        a.attach(g)
    real, calls = G["A"].store.commit_turn, []

    def flaky(*args, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise Boom("disk hiccup")
        return real(*args, **kw)
    G["A"].store.commit_turn = flaky
    assert a.play(G["A"], AI, request_id="f1").kind == "error"
    assert ai_requests(tmp_path, "A") == set() and billed(tmp_path, "A") == (0, 0)
    assert a.play(G["B"], AI, request_id="f1").kind != "turn"          # B cannot take over A's failed id
    assert not has_request(tmp_path, "B", "f1")
    r = a.play(G["A"], AI, request_id="f1")                             # A's retry runs, billed once
    assert r.kind == "turn" and not r.replayed
    assert a.play(G["A"], AI, request_id="f1").replayed
    assert_books(tmp_path, {"A": {"f1"}, "B": set()})


def test_reuse_across_the_billing_boundary(tmp_path):
    clock = Clock("2026-11-30T23:59:50Z")
    a = acct(tmp_path, clock, allowance=2)
    G = campaigns(tmp_path)
    for g in G.values():
        a.attach(g)
    assert a.play(G["A"], AI, request_id="n1").kind == "turn"
    assert a.play(G["A"], AI, request_id="n2").kind == "turn"          # November is used up
    assert a.play(G["B"], AI, request_id="n1").kind != "turn"          # reuse cannot buy a third November turn
    assert a.play(G["B"], AI, request_id="n3").kind == "limit"
    clock.set("2026-12-01T00:00:01Z")
    assert a.play(G["A"], AI, request_id="n2").replayed                 # a December retry of a November turn: free
    assert a.play(G["C"], AI, request_id="n2").kind != "turn"
    assert a.play(G["B"], AI, request_id="n3").kind == "turn"          # B's own id, refused for the allowance, now plays
    assert_books(tmp_path, {"A": {"n1", "n2"}, "B": {"n3"}, "C": set()})
    assert billed(tmp_path, "A", "2026-11") == (2, 2) and billed(tmp_path, "A", "2026-12") == (0, 0)
    assert billed(tmp_path, "B", "2026-12") == (1, 1)


def test_a_bypassing_commit_under_another_campaigns_id_is_billed_once(tmp_path):
    a = acct(tmp_path, Clock())
    G = campaigns(tmp_path, "AB")
    for g in G.values():
        a.attach(g)
    assert a.play(G["A"], AI, request_id="z1").kind == "turn"
    G["B"].play(AI, "z1")                                               # straight to the engine, no account wrapper
    stores = {cid(tmp_path, n): G[n].store for n in "AB"}
    assert [a.reconcile(stores, stale_after_s=0)["late"] for _ in range(3)] == [1, 0, 0]
    assert a.play(G["B"], AI, request_id="z1").kind == "error"         # the id is A's: B's wrapper retry is refused, free
    assert a.play(G["A"], AI, request_id="z1").replayed
    assert_books(tmp_path, {"A": {"z1"}, "B": {"z1"}})


@pytest.mark.parametrize("same_id", [True, False])
def test_concurrent_requests_cannot_both_take_the_last_turn(tmp_path, same_id):
    a = acct(tmp_path, Clock(), allowance=3)
    G = campaigns(tmp_path)
    for g in G.values():
        a.attach(g)
    assert a.play(G["A"], AI, request_id="u1").kind == "turn"
    assert a.play(G["A"], AI, request_id="u2").kind == "turn"          # one turn left
    rids = {n: ("last" if same_id else f"last-{n}") for n in "ABC"}
    gate, out, errors = threading.Barrier(3), {}, []

    def worker(name):
        try:
            mine = acct(tmp_path, Clock(), allowance=3)                 # its own connection, as another process would
            g = reopen(tmp_path, name)
            mine.attach(g)
            gate.wait(timeout=30)
            out[name] = mine.play(g, AI, request_id=rids[name]).kind
        except BaseException as e:                                      # noqa: BLE001 - reported below
            errors.append(e)
    ts = [threading.Thread(target=worker, args=(n,), daemon=True) for n in "ABC"]
    for t in ts:
        t.start()
    for t in ts:
        t.join(timeout=60)
    assert not errors and len(out) == 3, (errors, out)
    ran = {n: ai_requests(tmp_path, n) - {"u1", "u2"} for n in "ABC"}
    winners = [n for n in "ABC" if ran[n]]
    assert len(winners) == 1 and list(out.values()).count("turn") == 1, (out, ran)
    expected = {n: ({"u1", "u2"} if n == "A" else set()) | ran[n] for n in "ABC"}
    assert all(ran[n] == ({rids[n]} if n in winners else set()) for n in "ABC")
    assert_books(tmp_path, expected)
    assert _q(tmp_path / "acct.db", "SELECT sum(billable) FROM ledger WHERE period='2026-11'")[0][0] == 3
