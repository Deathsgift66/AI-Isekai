"""Account usage ledger (docs/proposals/account_ledger_v1.md; owner rulings 2026-11-05 on turn classification, the
subscription model and Genesis credits; Round 4 risk A4 and decision P3).

Every outcome is driven through real Game.play inputs on offline campaigns (scripted narrator: no key, no spend). The
oracles are the owner's table, hard-coded here, and the per-campaign stores (scenes, usage rows, billing meter), never
the account module's own counters."""
from __future__ import annotations

import datetime as dt
import random
import threading
import uuid

import pytest

from runtime import account as ACC, calendar as cal, chain, cost as COST, llm, narration as N, project, security, store as ST, turn
from runtime.tests.test_p01_narration import BRIEF, NOW as GAME_NOW

# The owner's table (2026-11-05), verbatim: outcome -> (campaign turn, billable)
OWNER_TABLE = {
    "gameplay_ai": (1, 1),        # AI-narrated gameplay
    "local_action": (1, 0),       # local action that changes world state or advances time
    "observation": (0, 0),        # local-only observation or inventory
    "free_command": (0, 0),       # /inspect, /chronicle, /journal
    "clarify": (0, 0),            # clarification request
    "confirm": (0, 0),            # confirmation request
    "cancelled": (0, 0),          # cancelled action
    "failed": (0, 0),             # failed or rolled-back action
    "rate_limited": (0, 0),       # rate-limited request
    "renarrate": (0, 0),          # /renarrate: separate 10/day allowance
}
AI_TURN = "I juggle"
LOCAL_TURN = "wait an hour"
LOOK = "look around"


class Clock:
    """The account's wall clock (ISO, UTC); tests move it to cross minutes, days and billing months."""

    def __init__(self, iso: str = "2026-11-04T12:00:00Z"):
        self.t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))

    def __call__(self) -> str:
        return self.t.strftime("%Y-%m-%dT%H:%M:%SZ")

    def advance(self, seconds: float) -> None:
        self.t += dt.timedelta(seconds=seconds)

    def set(self, iso: str) -> None:
        self.t = dt.datetime.fromisoformat(iso.replace("Z", "+00:00"))


def rules(allowance=50, **extra) -> dict:
    r = {"tiers": {"legend": {"monthly_ai_turns": allowance}}}
    r.update(extra)
    return r


def campaign(seed: str, path=":memory:") -> turn.Game:
    return turn.Game.create(str(path), BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)


def account(tmp_path, clock=None, tier="legend", name="acct.db", **kw) -> ACC.Account:
    return ACC.Account(tmp_path / name, "acc-1", tier, now_fn=clock or Clock(), rules=kw.pop("rules", rules()), **kw)


def ai_scenes(store: ST.Store) -> int:
    """Oracle from the campaign store alone: committed scenes whose own request has a model call that answered."""
    ok = tuple(ACC.AR["ai_ok_outcomes"])
    q = (f"SELECT count(DISTINCT s.turn) FROM scene s JOIN usage u ON u.request_id = s.request_id AND u.turn = s.turn "
         f"WHERE u.outcome IN ({','.join('?' * len(ok))})")
    return store.db.execute(q, ok).fetchone()[0]


def meter(store: ST.Store, month: str = GAME_NOW()) -> dict:
    return COST.ledger(store, month)


# ---------- the owner's table, row by row, through real play ----------

def test_owner_table_rows_classify_through_real_play(tmp_path, monkeypatch):
    acct = account(tmp_path)
    g = campaign("tbl")
    cid = acct.attach(g)
    seen = {}

    def play(text, **kw):
        rid = uuid.uuid4().hex
        r = acct.play(g, text, request_id=rid, **kw)
        row = acct.rows(rid)[-1]
        seen.setdefault(row["class"], []).append(row)
        return r, row

    r, row = play(AI_TURN)
    assert r.kind == "turn" and row["class"] == "gameplay_ai"
    r, row = play(LOCAL_TURN)
    assert r.kind == "turn" and row["class"] == "local_action" and g.store.scene(r.turn)["meta"]["path"] != "model"
    for text in (LOOK, "check my inventory"):
        r, row = play(text)
        assert r.kind == "turn" and row["class"] == "observation", text
    for text in ("/inspect", "/chronicle", "/journal"):
        r, row = play(text)
        assert row["class"] == "free_command", text
    r, row = play("")
    assert r.kind == "clarify" and row["class"] == "clarify"
    play("/confirm on")
    play("go to the market")
    r, row = play("punch the stallholder")
    assert r.kind == "confirm" and row["class"] == "confirm"
    assert g.store.get_meta("pending_confirm")
    r, row = play("/cancel")
    assert row["class"] == "cancelled" and not g.store.get_meta("pending_confirm") and "ancel" in r.text
    # a failed action: staging raises, nothing commits
    orig_stage = g.stage
    monkeypatch.setattr(g, "stage", lambda *a, **k: (_ for _ in ()).throw(ValueError("boom")))
    r, row = play(AI_TURN)
    assert r.kind == "error" and row["class"] == "failed"
    monkeypatch.setattr(g, "stage", orig_stage)
    # a rolled-back action: the commit loses its compare-and-swap after narration was paid for
    orig_commit = g.store.commit_turn

    def lose(*a, **k):
        monkeypatch.setattr(g.store, "commit_turn", orig_commit)
        raise ST.Conflict("head moved")
    monkeypatch.setattr(g.store, "commit_turn", lose)
    r, row = play(AI_TURN)
    assert r.kind == "error" and row["class"] == "failed" and row["assist"] >= 1 and row["billable"] == 0
    # rate-limited by the campaign's own limit (security.rate_ok)
    monkeypatch.setitem(security.SR, "turns_per_minute", 0)
    r, row = play(AI_TURN)
    assert r.kind == "limit" and row["class"] == "rate_limited"
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    play(AI_TURN)
    r, row = play("/renarrate")
    assert r.turn is not None and row["class"] == "renarrate" and row["renarrate"] == 1

    for cls, (ct, bill) in OWNER_TABLE.items():
        assert cls in seen, f"table row {cls} was not exercised"
        for row in seen[cls]:
            assert (row["campaign_turn"], row["billable"]) == (ct, bill), (cls, row)
    # the lifetime campaign-turn counter (the 120k commitment) and the billable counter are separate
    assert acct.campaign_turns(cid) == len(seen["gameplay_ai"]) + len(seen["local_action"])
    assert acct.usage()["billable"] == len(seen["gameplay_ai"]) == ai_scenes(g.store)


def test_every_request_is_recorded_with_class_and_reason(tmp_path, monkeypatch):
    clock = Clock()
    acct = account(tmp_path, clock, rules=rules(allowance=2, rate={"requests_per_minute": 9, "free_per_minute": 9, "free_per_day": 99}))
    g = campaign("rec")
    acct.attach(g)
    sent = []
    for text in [AI_TURN, "", "/help", LOOK, AI_TURN, AI_TURN, "/chronicle", AI_TURN, "/help", "/help", "/help"]:
        rid = uuid.uuid4().hex
        sent.append(rid)
        acct.play(g, text, request_id=rid)
    rows = acct.export()
    assert sorted(r["request_id"] for r in rows) == sorted(sent)        # one row per request, none missing, none extra
    classes = {r["class"] for r in rows}
    assert {"gameplay_ai", "clarify", "free_command", "observation", "exhausted", "rate_limited"} <= classes
    for r in rows:
        assert r["state"] == "settled" and r["class"] and r["reason"], r
        assert r["input"] in ("text",) or r["input"].startswith("/")    # the player's words are never stored
        assert (r["campaign_turn"], r["billable"]) == tuple(ACC.AR["classes"][r["class"]])
    zero = [r for r in rows if r["billable"] == 0]
    assert len(zero) > len(rows) // 2                                   # zero-charge requests are recorded too


# ---------- one allowance shared by every campaign of the account ----------

def test_monthly_allowance_is_shared_across_three_campaigns(tmp_path):
    acct = account(tmp_path, rules=rules(allowance=5))
    games = [campaign(f"share{i}") for i in range(3)]
    for g in games:
        acct.attach(g)
    kinds = [acct.play(games[i % 3], AI_TURN).kind for i in range(5)]
    assert kinds == ["turn"] * 5
    for g in games:                                                     # exhausted for every campaign at once
        r = acct.play(g, AI_TURN)
        assert r.kind == "limit" and acct.rows()[-1]["class"] == "exhausted"
    assert acct.usage()["billable"] == 5 == sum(ai_scenes(g.store) for g in games)
    assert sum(meter(g.store)["turns"] for g in games) == 5            # the per-campaign meters agree with the account
    assert acct.play(games[2], "/chronicle").kind == "command"          # free operations still work


def test_tiers_follow_the_owner_table_and_an_unset_allowance_fails_closed(tmp_path):
    want = {"adventurer": (14.99, 1050, 3), "hero": (19.99, 1600, 4), "legend": (24.99, 2250, 6), "extreme": (49.99, 5500, 6),
            "trial": (0.0, 30, 1)}                                      # owner, 2026-11-05 (planned, not cost-validated)
    for tier, (usd, turns, credits) in want.items():
        a = ACC.Account(tmp_path / f"{tier}.db", f"acc-{tier}", tier, now_fn=Clock())
        assert (a.tier_config()["usd"], a.allowance(), a.credits()) == (usd, turns, credits), tier
    assert ACC.Account(tmp_path / "low.db", "acc-l", "low", now_fn=Clock()).tier == "adventurer"
    assert "provisional" in ACC.AR["tiers"]["extreme"]["status"]
    acct = ACC.Account(tmp_path / "a.db", "acc-low", "adventurer", now_fn=Clock(),
                       rules={"tiers": {"adventurer": {"monthly_ai_turns": None}}})
    g = campaign("low")
    acct.attach(g)
    seq = g.state["seq"]
    with pytest.raises(ACC.Unconfigured):
        acct.play(g, AI_TURN)
    assert g.state["seq"] == seq and len(g.provider.calls) == 0
    assert acct.play(g, "/help").kind == "command"                     # free commands need no allowance


# ---------- exhaustion keeps the campaign intact; renewal resumes it ----------

def test_exhaustion_waits_for_ai_keeps_local_play_and_resumes_on_renewal(tmp_path):
    """Owner, 2026-11-05: past the allowance, local deterministic actions continue (rate-limited); anything needing AI
    narration waits for renewal; the campaign, its memories and its remaining lifespan are untouched."""
    clock = Clock("2026-11-29T10:00:00Z")
    acct = account(tmp_path, clock, rules=rules(allowance=3))
    path = tmp_path / "camp.db"
    g = campaign("exh", path)
    cid = acct.attach(g)
    for _ in range(3):
        assert acct.play(g, AI_TURN).kind == "turn"
    h0, v0, last0 = chain.state_hash(g.state), g.store.verify(), g.store.last_turn()
    turns0, calls0, meter0 = acct.campaign_turns(cid), len(g.provider.calls), dict(meter(g.store))
    for text in (AI_TURN, "go to the market", "talk to the innkeeper"):
        r = acct.play(g, text)
        assert r.kind == "limit" and acct.rows()[-1]["class"] == "exhausted", text
        assert "1 December 2026" in r.text and "local" in r.text.lower()
    for text in ("/recap", "/chronicle", "/inspect", "/plan", "/progress", "/home"):
        assert acct.play(g, text).kind == "command", text               # journals, maps, stats stay readable
    assert chain.state_hash(g.state) == h0 and g.store.last_turn() == last0 and len(g.provider.calls) == calls0
    assert g.store.verify()["state_hash"] == v0["state_hash"] and g.store.verify()["ok"]
    assert acct.campaign_turns(cid) == turns0 and meter(g.store) == meter0
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)
    assert chain.state_hash(g2.state) == h0                             # the file reopens unchanged
    acct.attach(g2)
    r = acct.play(g2, LOCAL_TURN)                                       # a local action still plays, free
    row = acct.rows()[-1]
    assert r.kind == "turn" and row["class"] == "local_action" and row["billable"] == 0 and len(g2.provider.calls) == 0
    assert g2.store.scene(r.turn)["meta"]["lane"] == "reflex" and acct.campaign_turns(cid) == turns0 + 1
    assert acct.play(g2, LOOK).kind == "turn" and acct.rows()[-1]["class"] == "observation"
    assert g2.provider_for_turn() is not None and not getattr(g2, "require_local", False)   # nothing left switched off
    clock.set("2026-12-01T00:00:05Z")                                   # renewal
    r = acct.play(g2, AI_TURN)
    assert r.kind == "turn" and acct.rows()[-1]["class"] == "gameplay_ai"
    assert acct.usage("2026-11")["billable"] == 3 and acct.usage("2026-12")["billable"] == 1


def test_read_only_exhaustion_mode_writes_nothing(tmp_path):
    acct = account(tmp_path, rules=rules(allowance=1, exhaustion_mode="read_only"))
    g = campaign("ro")
    cid = acct.attach(g)
    acct.play(g, AI_TURN)
    h0, turns0 = chain.state_hash(g.state), acct.campaign_turns(cid)
    for text in (AI_TURN, LOCAL_TURN, LOOK, "/correct innkeeper eyes is green"):
        r = acct.play(g, text)
        assert r.kind == "limit" and "renew" in r.text.lower() and acct.rows()[-1]["class"] == "exhausted", text
    assert acct.play(g, "/chronicle").kind == "command"
    assert chain.state_hash(g.state) == h0 and acct.campaign_turns(cid) == turns0


def test_local_only_exhaustion_lets_canon_writes_without_a_model_run(tmp_path):
    acct = account(tmp_path, rules=rules(allowance=1))
    g = campaign("loc")
    acct.attach(g)
    assert acct.play(g, AI_TURN).kind == "turn"
    acct.play(g, "/correct innkeeper eyes is green")                    # a canon write needs no model: it still runs
    assert acct.rows()[-1]["class"] == "free_command"
    monkey = g.provider.inner.calls
    n = len(monkey)
    assert acct.play(g, AI_TURN).kind == "limit" and len(monkey) == n   # the model was never asked


def test_the_free_trial_is_a_lifetime_allowance(tmp_path):
    clock = Clock()
    acct = account(tmp_path, clock, tier="trial", rules={"tiers": {"trial": {"monthly_ai_turns": 2}}})
    g = campaign("trial")
    acct.attach(g)
    assert [acct.play(g, AI_TURN).kind for _ in range(2)] == ["turn", "turn"]
    clock.set("2027-03-01T00:00:00Z")                                   # no monthly renewal for a trial
    r = acct.play(g, AI_TURN)
    assert r.kind == "limit" and "subscription" in r.text and acct.usage()["period"] == "trial"
    assert acct.credits() == 1 and acct.rules["rate"] != acct.tier_config()["rate"]   # tighter abuse limits


# ---------- subscription lapse: 24-month archive ----------

def test_a_lapsed_subscription_archives_and_resubscribing_restores(tmp_path):
    clock = Clock("2026-11-04T12:00:00Z")
    acct = account(tmp_path, clock)
    g = campaign("lapse")
    cid = acct.attach(g)
    acct.play(g, AI_TURN)
    acct.lapse()
    h0 = chain.state_hash(g.state)
    assert acct.play(g, AI_TURN).kind == "limit" and acct.rows()[-1]["class"] == "archived"
    assert acct.play(g, "/chronicle").kind == "command"                 # archived campaigns stay readable
    with pytest.raises(ACC.GenesisRefused):
        acct.begin_genesis("lapsed-gen")
    st = acct.archive_status()
    assert st["archive_ends"] == "2028-11-04" and st["notices_due"] == []
    clock.set("2028-08-10T12:00:00Z")
    assert acct.archive_status()["notices_due"] == [90] and acct.archive_status()["notices_due"] == []   # sent once
    clock.set("2028-10-10T12:00:00Z")
    st = acct.archive_status()
    assert st["notices_due"] == [30] and st["offer_export"]
    acct.resubscribe()
    assert chain.state_hash(g.state) == h0 and acct.play(g, AI_TURN).kind == "turn"
    assert len([r for r in acct.export() if r["campaign_id"] == cid]) == 4   # every request kept through the lapse
    assert "lapsed" in acct.rows("lapsed-gen")[0]["reason"]                # the refused Genesis request is on record too


# ---------- Genesis credits ----------

def test_genesis_credits_success_failure_deletion_and_regeneration(tmp_path):
    clock = Clock()
    acct = ACC.Account(tmp_path / "a.db", "acc-g", "adventurer", now_fn=clock)  # 3 credits a month
    assert acct.credits_left() == 3
    acct.begin_genesis("gen-1")
    assert acct.credits_left() == 2                                     # held while the opening is being made
    g1 = campaign("gen1")
    cid1 = acct.commit_genesis("gen-1", g1)
    assert acct.credits_left() == 2 and acct.commit_genesis("gen-1", g1) == cid1 and acct.credits_left() == 2   # idempotent
    acct.begin_genesis("gen-2")
    acct.fail_genesis("gen-2", "provider timeout")                      # a system-side failure consumes nothing
    assert acct.credits_left() == 2
    acct.delete_campaign(cid1)                                          # deleting never restores a credit
    assert acct.credits_left() == 2
    acct.begin_genesis("gen-3", regenerates=cid1)                       # regenerating a completed opening is a new campaign
    acct.commit_genesis("gen-3", campaign("gen3"))
    assert acct.credits_left() == 1
    acct.begin_genesis("gen-4")
    acct.commit_genesis("gen-4", campaign("gen4"))
    assert acct.credits_left() == 0
    with pytest.raises(ACC.GenesisRefused):
        acct.begin_genesis("gen-5")
    clock.set("2026-12-01T00:00:01Z")                                   # a new month: new credits; old campaigns stay
    assert acct.credits_left() == 3
    assert {c["campaign_id"] for c in acct.campaigns()} >= {cid1}


def test_opening_is_turn_zero_and_the_first_ai_action_is_turn_one(tmp_path):
    """Owner, 2026-11-05: world generation and the opening (turn 0) are covered by the Genesis credit; the first
    successful AI-narrated action is turn 1 and billed 1."""
    acct = account(tmp_path)
    acct.begin_genesis("open-1")
    g = campaign("turn0")
    cid = acct.commit_genesis("open-1", g)
    row = acct.rows("open-1")[0]
    assert (row["class"], row["campaign_turn"], row["billable"], row["turn"]) == ("genesis", 0, 0, 0)
    assert acct.campaign_turns(cid) == 0 and acct.usage()["billable"] == 0 and g.store.last_turn() == 0
    r = acct.play(g, AI_TURN)
    assert r.turn == 1 and acct.rows()[-1]["billable"] == 1 and acct.campaign_turns(cid) == 1


def test_genesis_that_spans_the_billing_reset_uses_the_original_cycle(tmp_path):
    clock = Clock("2026-11-30T23:59:00Z")
    acct = ACC.Account(tmp_path / "a.db", "acc-m", "adventurer", now_fn=clock)
    acct.begin_genesis("late")
    clock.set("2026-12-01T00:01:00Z")
    acct.commit_genesis("late", campaign("late"))
    assert acct.credits_left("2026-11") == 2 and acct.credits_left("2026-12") == 3   # no rollover, no double charge


def test_genesis_reservations_are_transactional_under_concurrency(tmp_path):
    ACC.Account(tmp_path / "a.db", "acc-c", "adventurer", now_fn=Clock())
    gate, won, errors = threading.Barrier(6), [], []

    def worker(i):
        try:
            a = ACC.Account(tmp_path / "a.db", "acc-c", "adventurer", now_fn=Clock(), rules={"genesis": {"max_open": 10}})
            gate.wait()
            for retry in range(2):                                      # a server retry of the same request
                try:
                    a.begin_genesis(f"g-{i}")
                    won.append(i)
                except ACC.GenesisRefused:
                    pass
        except BaseException as e:                                      # noqa: BLE001
            errors.append(e)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors
    acct = ACC.Account(tmp_path / "a.db", "acc-c", "adventurer", now_fn=Clock())
    assert len(set(won)) == 3 and acct.credits_left() == 0              # exactly the 3 credits, never more


def test_model_failure_during_genesis_retries_three_times_then_releases(tmp_path):
    acct = ACC.Account(tmp_path / "a.db", "acc-f", "adventurer", now_fn=Clock())
    rec = ACC.Recorder(llm.ScriptedProvider(N.scripted_narrator))
    rec.log = []
    req = llm.ModelRequest(purpose="genesis", model=N.NR["models"]["express"], system=[llm.Block("s")],
                           messages=[{"role": "user", "content": "x"}], max_tokens=20)
    acct.begin_genesis("gf")
    assert acct.credits_left() == 2
    rec.complete(req)
    acct.genesis_attempt("gf", error="invalid geography", kept={"region": "valid"}, calls=rec.log)
    rec.log = []
    acct.genesis_attempt("gf", error="timeout", kept={"factions": "valid"}, calls=rec.log)
    g = acct.genesis("gf")
    assert g["state"] == "open" and g["kept"] == {"region": "valid", "factions": "valid"}   # valid parts are kept
    acct.genesis_attempt("gf", error="timeout")
    g = acct.genesis("gf")
    assert g["state"] == "failed" and g["charged"] == 0 and "3 attempts" in g["reason"] and acct.credits_left() == 3
    with pytest.raises(ACC.GenesisRefused):
        acct.genesis_attempt("gf")                                      # no fourth attempt, no substitute world
    assert [c["request_id"] for c in acct.provider_calls()] == ["gf"]   # the paid call is on record
    assert acct.rows("gf")[-1]["class"] == "genesis" and "released" in acct.rows("gf")[-1]["reason"]
    acct.begin_genesis("gf2")                                           # the player may request creation again
    acct.genesis_attempt("gf2", error="timeout")
    acct.genesis_attempt("gf2")
    acct.commit_genesis("gf2", campaign("gf2"))
    assert acct.credits_left() == 2


def test_abandoned_openings_are_capped(tmp_path):
    clock = Clock()
    acct = ACC.Account(tmp_path / "a.db", "acc-ab", "adventurer", now_fn=clock)  # 3 credits, so 3 free abandons
    acct.begin_genesis("a-0")
    with pytest.raises(ACC.GenesisRefused):                             # one opening at a time
        acct.begin_genesis("a-x")
    acct.abandon_genesis("a-0")
    for i in (1, 2):
        acct.begin_genesis(f"a-{i}")
        acct.abandon_genesis(f"a-{i}")
    assert acct.credits_left() == 3                                     # the free abandons cost nothing
    g = acct.begin_genesis("a-3")
    assert g["charged"] and acct.credits_left() == 2                    # past the cap a Genesis is charged when it starts
    acct.abandon_genesis("a-3")
    assert acct.credits_left() == 2                                     # and abandoning it does not refund it
    acct.begin_genesis("a-4")
    acct.fail_genesis("a-4", "validation failed")                       # a system failure refunds even an up-front charge
    assert acct.credits_left() == 2
    acct.begin_genesis("a-5")
    clock.advance(25 * 3600)                                            # an opening left open past the expiry is abandoned
    acct.begin_genesis("a-6")
    assert acct.genesis("a-5")["state"] == "abandoned"


# ---------- /renarrate: a separate allowance, account-wide ----------

def test_renarrate_cap_is_account_wide_and_separate(tmp_path):
    clock = Clock()
    acct = account(tmp_path, clock, rules=rules(allowance=2, renarrate_per_day=3))
    a, b = campaign("rnA"), campaign("rnB")
    acct.attach(a)
    acct.attach(b)
    acct.play(a, AI_TURN)
    acct.play(b, AI_TURN)                                               # the monthly allowance is now used up
    for g in (a, a, b):
        r = acct.play(g, "/renarrate")
        assert r.turn is not None and acct.rows()[-1]["class"] == "renarrate"
    r = acct.play(b, "/renarrate")
    row = acct.rows()[-1]
    assert r.kind == "limit" and row["class"] == "rate_limited" and "renarrate" in row["reason"]
    assert COST.renarrate_left(b.store, cal.day(b.state["clock"])) > 0
    u = acct.usage()
    assert u["billable"] == 2 and u["renarrate_today"] == 3            # re-narrations never touch the monthly allowance
    clock.advance(86400)
    assert acct.play(b, "/renarrate").turn is not None


# ---------- account-wide rate limits for free operations ----------

def test_account_wide_rate_limits(tmp_path):
    clock = Clock()
    acct = account(tmp_path, clock, rules=rules(rate={"requests_per_minute": 6, "free_per_minute": 4, "free_per_day": 7}))
    a, b = campaign("rlA"), campaign("rlB")
    acct.attach(a)
    acct.attach(b)
    for g in (a, b, a, b):
        assert acct.play(g, "/help").kind == "command"
    for g in (a, b):                                                    # the limit is per account, not per campaign
        rid = uuid.uuid4().hex
        r = acct.play(g, "/help", request_id=rid)
        assert r.kind == "limit" and acct.rows(rid)[0]["class"] == "rate_limited"
        assert g.store.request_state(rid) is None                       # refused before the campaign was touched
    clock.advance(61)
    assert acct.play(a, "/help").kind == "command"
    assert acct.play(a, AI_TURN).kind == "turn"                         # billable turns are not free operations
    clock.advance(61)
    for _ in range(2):
        acct.play(b, "/help")
    assert acct.play(b, "/help").kind == "limit"                        # 7 free operations today
    assert acct.play(b, AI_TURN).kind == "limit"
    clock.advance(86400)
    assert acct.play(b, "/help").kind == "command"


# ---------- exactly once across the two stores ----------

class Crash(BaseException):
    """A process death: nothing after it runs (not caught by the turn's guard, which catches Exception)."""


def test_crash_between_reserve_and_commit_charges_once(tmp_path, monkeypatch):
    path = tmp_path / "c1.db"
    acct = account(tmp_path, rules=rules(allowance=3))
    g = campaign("cr1", path)
    acct.attach(g)
    rid = "req-crash-1"
    monkeypatch.setattr(g.store, "commit_turn", lambda *a, **k: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        acct.play(g, AI_TURN, request_id=rid)
    assert acct.usage()["held"] == 1 and acct.rows(rid)[0]["state"] == "open"
    # restart: a new process opens both stores and reconciles
    acct2 = account(tmp_path, rules=rules(allowance=3))
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)
    cid = acct2.attach(g2)
    rep = acct2.reconcile({cid: g2.store}, stale_after_s=0)
    assert rep["released"] == 1 and acct2.usage()["held"] == 0 and acct2.usage()["billable"] == 0
    assert acct2.rows(rid)[0]["class"] == "failed"
    r = acct2.play(g2, AI_TURN, request_id=rid)                         # the client retries the same request
    assert r.kind == "turn"
    assert acct2.usage()["billable"] == 1 == ai_scenes(g2.store)
    assert acct2.reconcile({cid: g2.store}, stale_after_s=0)["late"] == 0
    assert acct2.usage()["billable"] == 1
    assert sum(r["tokens"] for r in acct2.export()) == meter(g2.store)["tokens"] > 0


def test_crash_between_commit_and_settle_charges_once(tmp_path, monkeypatch):
    path = tmp_path / "c2.db"
    acct = account(tmp_path, rules=rules(allowance=3))
    g = campaign("cr2", path)
    cid = acct.attach(g)
    monkeypatch.setattr(acct, "_settle", lambda *a, **k: (_ for _ in ()).throw(Crash()))
    with pytest.raises(Crash):
        acct.play(g, AI_TURN, request_id="req-a")
    with pytest.raises(Crash):
        acct.play(g, AI_TURN, request_id="req-b")
    assert g.store.request_state("req-a") == "committed" and acct.usage()["billable"] == 0
    acct2 = account(tmp_path, rules=rules(allowance=3))
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)
    acct2.attach(g2)
    # req-a: the client retries before any reconciliation; the stored answer is returned and charged once
    r = acct2.play(g2, AI_TURN, request_id="req-a")
    assert r.replayed and acct2.usage()["billable"] == 1
    rep = acct2.reconcile({cid: g2.store}, stale_after_s=0)             # req-b: settled from the committed rows
    assert rep["settled"] == 2 and acct2.usage()["billable"] == 2 == ai_scenes(g2.store)
    assert sorted(r["class"] for r in acct2.rows("req-a")) == ["gameplay_ai", "replayed"]
    again = acct2.play(g2, AI_TURN, request_id="req-b")                 # a late retry is a replay, never a second charge
    assert again.replayed and acct2.usage()["billable"] == 2
    assert acct2.reconcile({cid: g2.store}, stale_after_s=0) == {"settled": 0, "released": 0, "late": 0}
    assert sum(r["tokens"] for r in acct2.export()) == meter(g2.store)["tokens"] > 0     # tokens claimed once, too


class _CampaignClock:
    """The campaign store's time.time() read from the account's controlled clock, so a request started "now" falls in the
    account's billing month whatever the real date is (the test failed on the first day of a real month, 2026-12-01)."""

    def __init__(self, clock: Clock):
        self.clock = clock

    def __getattr__(self, name):
        import time as _time
        return getattr(_time, name)

    def time(self) -> float:
        return self.clock.t.timestamp()


def test_a_commit_the_account_never_saw_is_billed_by_reconciliation(tmp_path, monkeypatch):
    """No lost charge: a campaign commit whose settlement never happened (a zombie writer, a missed hook) is found by
    the scan of committed campaign requests and billed exactly once."""
    clock = Clock()
    monkeypatch.setattr(ST, "time", _CampaignClock(clock))   # one controlled clock for the account and the campaign
    monkeypatch.setattr(ACC, "time", _CampaignClock(clock))
    acct = account(tmp_path, clock=clock)
    g = campaign("zmb")
    cid = acct.attach(g)
    g.play(AI_TURN, "req-unseen")                                       # straight to the engine, no account wrapper
    assert acct.usage()["billable"] == 0
    rep = acct.reconcile({cid: g.store}, stale_after_s=0)
    assert rep["late"] == 1 and acct.usage()["billable"] == 1
    assert acct.reconcile({cid: g.store}, stale_after_s=0)["late"] == 0 and acct.usage()["billable"] == 1


def test_concurrent_campaigns_of_one_account_never_overspend(tmp_path):
    n_allow, per_thread = 5, 4
    paths = [tmp_path / "t0.db", tmp_path / "t1.db"]
    for i, p in enumerate(paths):
        campaign(f"cc{i}", p)
    gate = threading.Barrier(2)
    results: list[list[str]] = [[], []]
    errors = []

    def worker(i):
        try:
            acct = account(tmp_path, rules=rules(allowance=n_allow))   # each process has its own connection
            g = turn.Game.open(paths[i], llm.ScriptedProvider(N.scripted_narrator), now_fn=GAME_NOW)
            acct.attach(g)
            gate.wait()
            for _ in range(per_thread):
                results[i].append(acct.play(g, AI_TURN).kind)
        except BaseException as e:                                      # noqa: BLE001 - reported below
            errors.append(e)
    ts = [threading.Thread(target=worker, args=(i,)) for i in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert not errors, errors
    played = sum(k == "turn" for r in results for k in r)
    assert played == n_allow and sum(k == "limit" for r in results for k in r) == 2 * per_thread - n_allow
    acct = account(tmp_path, rules=rules(allowance=n_allow))
    stores = [ST.Store(p) for p in paths]
    assert acct.usage()["billable"] == n_allow == sum(ai_scenes(s) for s in stores)
    assert acct.usage()["held"] == 0


# ---------- property: ledger totals equal the per-campaign meters ----------

POOL = [AI_TURN, AI_TURN, LOCAL_TURN, LOOK, "check my inventory", "", "/help", "/inspect", "/chronicle", "/journal",
        "/renarrate", "go to the market", "talk to the stallholder", "punch the stallholder", "yes", "/cancel", "/confirm on"]


@pytest.mark.parametrize("seed", range(4))
def test_property_ledger_totals_equal_campaign_meters(tmp_path, seed):
    rng = random.Random(f"acct:{seed}")
    clock = Clock()
    acct = account(tmp_path, clock, rules=rules(allowance=rng.randint(4, 12), renarrate_per_day=rng.randint(1, 4),
                                                rate={"requests_per_minute": 25, "free_per_minute": 15, "free_per_day": 99}))
    games = [campaign(f"prop{seed}-{i}") for i in range(3)]
    cids = [acct.attach(g) for g in games]
    sent = []
    for _ in range(36):
        i = rng.randrange(3)
        rid = uuid.uuid4().hex
        sent.append(rid)
        acct.play(games[i], rng.choice(POOL), request_id=rid)
        if rng.random() < 0.15:
            clock.advance(rng.choice([5, 61, 3600]))
    rows = acct.export()
    assert sorted(r["request_id"] for r in rows) == sorted(sent)
    for g, cid in zip(games, cids):
        mine = [r for r in rows if r["campaign_id"] == cid]
        m = meter(g.store)
        committed_scenes = [r for r in mine if r["committed"] and r["class"] in ("gameplay_ai", "local_action", "observation")]
        assert len(committed_scenes) == m["turns"]                      # every metered turn settled exactly once
        assert sum(r["tokens"] for r in mine) == m["tokens"]
        assert sum(r["usd"] for r in mine) == pytest.approx(m["usd"], abs=1e-5)
        assert sum(r["billable"] for r in mine) == ai_scenes(g.store)
        assert acct.campaign_turns(cid) == sum(r["campaign_turn"] for r in mine)
    assert acct.usage()["billable"] <= acct.usage()["allowance"]
    assert acct.usage()["held"] == 0


# ---------- unexpected model calls, provider cost, retention ----------

def _fake_model_call(g, rid=None):
    req = llm.ModelRequest(purpose="inspect", model=N.NR["models"]["express"], system=[llm.Block("s")],
                           messages=[{"role": "user", "content": "x"}], max_tokens=20)
    resp = g.provider.complete(req)
    if rid:                                                             # a command that records its usage like /renarrate
        g.store.record_usage_only(rid, N.usage_rows([resp], ["inspect"]))
    return resp


def test_unexpected_model_call_in_a_free_command_goes_to_the_assist_budget(tmp_path, monkeypatch):
    acct = account(tmp_path)
    g = campaign("ast")
    acct.attach(g)
    orig = g.command

    def inspect_with_model(text, request_id=None):
        if text.startswith("/inspect"):
            _fake_model_call(g)
        return orig(text, request_id)
    monkeypatch.setattr(g, "command", inspect_with_model)
    r = acct.play(g, "/inspect")
    row = acct.rows()[-1]
    assert r.kind == "command" and row["class"] == "free_command" and row["billable"] == 0 and row["assist"] == 1
    assert acct.usage()["assist"] == 1 and any("unexpected model call" in a["text"] for a in acct.alerts())
    assert acct.usage()["billable"] == 0


def test_a_disclosed_command_asks_before_it_can_charge(tmp_path, monkeypatch):
    acct = account(tmp_path, rules=rules(allowance=2, disclose_commands=["inspect"]))
    g = campaign("dsc")
    acct.attach(g)
    rid = uuid.uuid4().hex
    r = acct.play(g, "/inspect", request_id=rid)
    assert r.kind == "confirm" and "allowance" in r.text and acct.rows(rid)[0]["class"] == "disclosure"
    assert g.store.request_state(rid) is None                           # nothing ran before the player agreed
    orig = g.command
    monkeypatch.setattr(g, "command", lambda text, request_id=None: (_fake_model_call(g, request_id), orig(text, request_id))[1])
    rid = uuid.uuid4().hex
    r = acct.play(g, "/inspect", request_id=rid, accept_charge=True)
    row = acct.rows(rid)[0]
    assert r.kind == "command" and row["class"] == "ai_command" and row["billable"] == 1 and row["campaign_turn"] == 0
    monkeypatch.setattr(g, "command", orig)
    r = acct.play(g, "/inspect", accept_charge=True)                    # accepted, but no model was called: no charge
    assert acct.rows()[-1]["billable"] == 0 and acct.usage()["billable"] == 1


def test_provider_cost_is_tracked_apart_from_player_usage(tmp_path):
    acct = account(tmp_path)
    g = campaign("prv")
    acct.attach(g)
    rid = uuid.uuid4().hex
    acct.play(g, AI_TURN, request_id=rid)
    acct.play(g, "")
    calls = acct.provider_calls()
    mine = [c for c in calls if c["request_id"] == rid]
    assert mine and all(c["input_tokens"] > 0 and c["simulated"] == 1 for c in mine)
    used = [u for u in g.store.usage_rows() if u["request_id"] == rid]
    assert sum(c["cost_usd"] for c in mine) == pytest.approx(sum(u["cost_usd"] for u in used))
    day = Clock()()[:10]
    report = [{"provider_request_id": "prov-1", "cost_usd": 0.5}]      # a provider export (the daily hook's input)
    rec = acct.reconcile_provider(day, report)
    assert rec["provider_only"] == ["prov-1"] and rec["simulated_calls"] == len(calls) and rec["status"] == "mismatch"
    assert acct.reconcile_provider(day, report)["status"] == "mismatch"  # recorded once per day, idempotent


def test_cost_report_measures_gameplay_against_the_targets_and_genesis_apart(tmp_path):
    acct = account(tmp_path)
    g = campaign("cost")
    acct.attach(g)
    acct.play(g, AI_TURN)
    acct.play(g, LOCAL_TURN)
    rep = acct.cost_report()
    assert rep["accepted_turns"] == 2 and rep["target"] == 0.0014 and rep["stretch"] == 0.00105
    assert rep["gameplay_usd"] > 0 and rep["usd_per_accepted_turn"] == pytest.approx(rep["gameplay_usd"] / 2, rel=1e-2)
    assert rep["genesis_usd"] == 0


def test_ledger_survives_campaign_deletion(tmp_path):
    acct = account(tmp_path)
    g = campaign("del", tmp_path / "del.db")
    cid = acct.attach(g)
    acct.play(g, AI_TURN)
    acct.play(g, LOOK)
    before = [r for r in acct.export() if r["campaign_id"] == cid]
    g.store.db.close()
    (tmp_path / "del.db").unlink()                                      # the campaign file is gone
    acct.delete_campaign(cid)
    after = [r for r in acct.export() if r["campaign_id"] == cid]
    assert after == before and len(after) == 2                          # legal retention: rows survive (Round 4 A4)
    assert next(c for c in acct.campaigns() if c["campaign_id"] == cid)["deleted_at"] is not None
    assert acct.usage()["billable"] == 1                                # a deletion refunds nothing


# ---------- replay safety ----------

def test_the_account_ledger_is_not_canon(tmp_path):
    assert "account.json" not in project.REPLAY_RULES and "account.py" not in project.REPLAY_CODE
    acct = account(tmp_path)
    wrapped, bare = campaign("same"), campaign("same")
    acct.attach(wrapped)
    for text in [AI_TURN, LOCAL_TURN, LOOK, "/inspect", AI_TURN]:
        rid = uuid.uuid4().hex
        acct.play(wrapped, text, request_id=rid)
        bare.play(text, rid)
    strip = lambda evs: [{k: v for k, v in e.items() if k != "recorded_at"} for e in evs]   # noqa: E731
    assert strip(wrapped.store.events()) == strip(bare.store.events())
    assert chain.state_hash(wrapped.state) == chain.state_hash(bare.state)
