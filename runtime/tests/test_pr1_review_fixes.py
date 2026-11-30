"""Review findings on the initial public release (PR 1), each written to fail on the code before the fix:
  P1 two account connections syncing one campaign: a stale sync overwrote a lock the other had just persisted;
  P2 attach cached campaigns by id(game), which Python reuses once a game is discarded;
  P2 cache writes were all priced at the one-hour rate whenever any block used it.
Temp directories only; offline (scripted narrator, fake API client)."""
from __future__ import annotations

import threading
from types import SimpleNamespace

from runtime import account as ACC, llm, safety as SAFE, store as ST
from runtime.tests.test_security_hardening_2026_11_22 import account, game


def test_a_stale_safety_sync_never_lowers_a_lock_another_connection_persisted(tmp_path, monkeypatch):
    g = game(tmp_path / "one.db", "pr1a")
    a = account(tmp_path)
    cid = a.attach(g)
    b = account(tmp_path)                                      # a second connection to the same account ledger
    path = str(tmp_path / "one.db")
    SAFE.record(g.store, "sexual_violence", "input", "a line", account_id="acc-1")   # a non-locking incident: A has a log to read
    real, in_state, release = SAFE.state, threading.Event(), threading.Event()

    def paused(store, *args, **kw):                            # connection A pauses after reading the (unlocked) state
        out = real(store, *args, **kw)
        if threading.current_thread().name == "sync-a":
            in_state.set()
            release.wait(10)
        return out

    monkeypatch.setattr(SAFE, "state", paused)
    errors = []

    def sync(acct):
        st = ST.Store(path)
        try:
            acct._safety_sync(st, cid)
        except Exception as e:                                 # noqa: BLE001
            errors.append(e)
        finally:
            st.db.close()

    ta = threading.Thread(target=sync, args=(a,), name="sync-a")
    ta.start()
    assert in_state.wait(10)
    SAFE.record(g.store, "minor_sexual", "input", "a line", account_id="acc-1")   # a locking incident
    tb = threading.Thread(target=sync, args=(b,), name="sync-b")
    tb.start()
    tb.join(0.5)                                               # B persists the lock (or waits for A's write lock)
    release.set()
    ta.join(10)
    tb.join(40)
    assert not errors, errors
    assert a.safety_hold()["locked"] and b.safety_hold()["locked"]


def test_attach_never_hands_a_new_game_a_discarded_games_campaign(tmp_path, monkeypatch):
    """Python reuses a discarded object's id(); simulated here by giving every game the same id inside account.py."""
    monkeypatch.setattr(ACC, "id", lambda _obj: 4242, raising=False)
    a = account(tmp_path)
    g1 = game(tmp_path / "one.db", "pr1b")
    cid1 = a.attach(g1)
    g2 = game(tmp_path / "two.db", "pr1c")
    cid2 = a.attach(g2)
    own = g2.store.get_meta("campaign_id") or g2.store.campaign_id()
    assert cid2 == own != cid1
    assert g2.store.get_meta("account_id") == "acc-1"                     # bound to the account, not skipped
    assert a.db.execute("SELECT count(*) FROM campaign WHERE campaign_id=?", (own,)).fetchone()[0] == 1


class _FakeClient:
    def __init__(self, usage):
        self.usage = usage
        self.messages = self

    def with_options(self, **_):
        return self

    def create(self, **_):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text="ok")], stop_reason="end_turn", usage=self.usage)


def _usage(read, w5m, w1h):
    return SimpleNamespace(input_tokens=0, cache_read_input_tokens=read, cache_creation_input_tokens=w5m + w1h,
                           output_tokens=0,
                           cache_creation=SimpleNamespace(ephemeral_5m_input_tokens=w5m, ephemeral_1h_input_tokens=w1h))


def _request(model):
    return llm.ModelRequest("narration", model, [llm.Block("static", cache="1h"), llm.Block("campaign", cache="5m")],
                            [{"role": "user", "content": "go"}], 64)


def test_cache_writes_are_priced_by_the_ttl_actually_written():
    m = "claude-sonnet-5-5"
    t = llm.PRICING["per_million_tokens"][m]
    # the one-hour static block was a cache hit; only the five-minute blocks were written
    r = llm.AnthropicProvider(client=_FakeClient(_usage(1000, 2000, 0))).complete(_request(m))
    assert r.cost_usd == round((1000 * t["cache_read"] + 2000 * t["cache_write_5m"]) / 1e6, 8)
    # both written: each part at its own rate
    r = llm.AnthropicProvider(client=_FakeClient(_usage(0, 2000, 500))).complete(_request(m))
    assert r.cost_usd == round((2000 * t["cache_write_5m"] + 500 * t["cache_write_1h"]) / 1e6, 8)


def test_without_a_per_ttl_breakdown_the_old_pricing_holds():
    m = "claude-sonnet-5-5"
    t = llm.PRICING["per_million_tokens"][m]
    u = SimpleNamespace(input_tokens=0, cache_read_input_tokens=0, cache_creation_input_tokens=1000, output_tokens=0)
    r = llm.AnthropicProvider(client=_FakeClient(u)).complete(_request(m))
    assert r.cost_usd == round(1000 * t["cache_write_1h"] / 1e6, 8)
    assert llm.price(m, llm.Usage(0, 0, 1000, 0), "1h") == r.cost_usd           # the price() signature is unchanged


# ---------- second review round ----------

def test_account_commands_are_read_from_the_line_the_engine_will_run():
    """P1: the account classified the raw text; the engine runs the normalised one (security.clean_input)."""
    assert ACC.command_of("/ｄｏ I juggle") is None                   # full-width /do: gameplay, metered
    assert ACC.command_of("/do​ I juggle") is None                       # an invisible character inside
    assert ACC.command_of("/difficulty\trealism") == "difficulty"             # a tab is a space to the engine
    assert ACC.command_of("/ｈｅｌｐ") == "help"


def test_an_account_managed_game_is_not_stopped_by_the_legacy_campaign_turn_cap(tmp_path, monkeypatch):
    """P2: the account's allowance decides admission; the per-campaign turn meter must not refuse on top of it."""
    from runtime import cost as COST
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    real = COST.admit
    monkeypatch.setattr(COST, "admit", lambda config, month: "turns" if real(config, month) is None else real(config, month))
    acct = ledger_account(tmp_path)
    g = campaign("pr1cap")
    acct.attach(g)
    assert acct.play(g, AI_TURN).kind != "limit"
    assert g.play(AI_TURN).kind == "limit"                    # played outside the account, the campaign's own cap still holds


def test_the_cost_report_uses_the_recorded_cost_of_live_calls(tmp_path):
    """P2: est_usd (a five-minute-TTL list-price estimate) hid the provider's actual cost for every live call."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1cost")
    acct.attach(g)
    acct.play(g, AI_TURN)
    n = acct.db.execute("UPDATE provider_call SET simulated=0, cost_usd=0.004, est_usd=0.0025").rowcount
    assert n > 0
    assert acct.cost_report()["gameplay_usd"] == round(0.004 * n, 6)
    acct.db.execute("UPDATE provider_call SET simulated=1")                   # simulated calls keep the estimate
    assert acct.cost_report()["gameplay_usd"] == round(0.0025 * n, 6)


def test_review_commands_are_named_as_the_review_router_matches_them():
    """P1 (third round): the review router matches /review at a word boundary, so '/review"..."' runs a review; the account
    must name it `review` too, or the review skips the lapse check, the reservation and the exhausted-allowance block."""
    from runtime import review as RV
    for line in ('/review"Good morning"', "/review: I meant the north road", "/REVIEW", "/reinterpret,now"):
        assert RV.is_review(line)
        assert ACC.command_of(line) in RV.RV["commands"], line
    assert ACC.command_of("/reviews") == "reviews"                 # no word boundary: not the review command


def test_an_account_managed_game_still_stops_at_the_campaign_token_cap(tmp_path, monkeypatch):
    """P2 (review of the turn-cap fix): COST.admit returns "turns" before it checks tokens, so clearing that refusal for
    an account-managed game must recheck the token cap on its own."""
    from runtime import cost as COST
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    monkeypatch.setattr(COST, "admit", lambda config, month: "turns")
    real_tier = COST.tier
    monkeypatch.setattr(COST, "tier", lambda config: (real_tier(config)[0], {**real_tier(config)[1], "token_cap": 0}))
    acct = ledger_account(tmp_path)
    g = campaign("pr1tok")
    acct.attach(g)
    assert acct.play(g, AI_TURN).kind == "limit"


# ---------- fourth review round ----------

def _ai_calls(store, rid):
    return sum(u["outcome"] in ACC.AR["ai_ok_outcomes"] for u in ACC._usage(store, rid))


def test_a_review_that_only_answers_an_open_question_gets_no_free_credit_exemption(tmp_path, monkeypatch):
    """P1: with an ordinary question open, /review plays a plain turn (review.command), so an exhausted account's free
    review credit must not let it through to the model."""
    from runtime import review as RV
    from runtime.tests.test_account_ledger import account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1rev")
    acct.attach(g)
    monkeypatch.setattr(acct, "_exhausted", lambda period: True)
    monkeypatch.setattr(RV, "free_left", lambda store: 1)
    monkeypatch.setattr(RV, "pending_question", lambda game, rid: True)
    acct.play(g, "/review I juggle", request_id="rev-1")
    assert _ai_calls(g.store, "rev-1") == 0


def test_a_late_settled_request_keeps_its_cost_records(tmp_path):
    """P2: reconcile settled a committed request without the live call list and wrote no provider_call rows, so the cost
    report never saw what was paid."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1late")
    cid = acct.attach(g)
    g.play(AI_TURN, "late-1")                                 # committed in the campaign; the account never saw it
    assert _ai_calls(g.store, "late-1") > 0
    assert acct.reconcile({cid: g.store}, stale_after_s=0)["late"] == 1
    rows = acct.db.execute("SELECT count(*) FROM provider_call WHERE request_id='late-1'").fetchone()[0]
    assert rows == _ai_calls(g.store, "late-1")
    period = acct.db.execute("SELECT period FROM ledger WHERE request_id='late-1'").fetchone()[0]
    assert acct.cost_report(period)["gameplay_usd"] > 0


def test_a_late_settled_request_is_billed_to_the_month_it_started(tmp_path):
    """P2: a request started on 30 November and found after the month turned was billed to December."""
    import datetime as dt
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1month")
    cid = acct.attach(g)
    g.play(AI_TURN, "late-2")
    start = dt.datetime(2026, 10, 31, 23, 30, tzinfo=dt.UTC).timestamp()
    g.store.db.execute("UPDATE request SET started_at=? WHERE request_id='late-2'", (start,))
    acct.reconcile({cid: g.store}, stale_after_s=0)
    assert acct.db.execute("SELECT period, day FROM ledger WHERE request_id='late-2'").fetchone() == ("2026-10", "2026-10-31")


def test_a_free_review_is_still_free_after_its_scene_meta_is_compacted(tmp_path, monkeypatch):
    """P2: classify read scene meta straight from the row; after compaction the review marker lives only in the archive."""
    import json
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1meta")
    g.play(AI_TURN, "meta-1")
    t = g.store.db.execute("SELECT turn FROM scene WHERE request_id='meta-1'").fetchone()[0]
    full = {"review": {"free": True, "superseded_turn": t - 1}}
    monkeypatch.setattr(g.store, "_full_meta", lambda turn, text: {**json.loads(text), **full})   # the archive's copy
    assert ACC.classify(g.store, "meta-1", None, None, ACC.AR)["class"] == "review_free"


def test_renarrate_stops_at_the_token_cap_even_when_the_turn_cap_is_also_spent(monkeypatch):
    """P2 (fifth round): renarrate checked COST.admit(...) == "tokens", but admit returns "turns" first when both caps
    are spent, so /renarrate could still call the model past the token safety cap."""
    from runtime import cost as COST
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1ren")
    g.play(AI_TURN)
    monkeypatch.setattr(COST, "admit", lambda config, month: "turns")
    real_tier = COST.tier
    monkeypatch.setattr(COST, "tier", lambda config: (real_tier(config)[0], {**real_tier(config)[1], "token_cap": 0}))
    assert g.renarrate().kind == "limit"


# ---------- fifth review round ----------

def _caps_spent(monkeypatch):
    from runtime import cost as COST
    monkeypatch.setattr(COST, "admit", lambda config, month: "turns")
    real_tier = COST.tier
    monkeypatch.setattr(COST, "tier", lambda config: (real_tier(config)[0], {**real_tier(config)[1], "token_cap": 0}))


def test_a_free_review_does_not_lift_the_token_cap(monkeypatch):
    """P2: the free-review branch cleared the "turns" refusal without the token check."""
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1frv")
    g.play(AI_TURN)
    _caps_spent(monkeypatch)
    g._review = {"free": True}
    try:
        assert g._play_line(AI_TURN, "frv-1").kind == "limit"
    finally:
        g._review = None


def test_the_answer_to_a_free_reviews_question_does_not_lift_the_token_cap(monkeypatch):
    """P2: the pending-review-answer branch cleared the "turns" refusal without the token check."""
    from runtime import review as RV
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1ans")
    g.play(AI_TURN)
    _caps_spent(monkeypatch)
    monkeypatch.setattr(RV, "free_left", lambda store: 1)
    g.store.set_meta("pending_confirm", {"kind": "review", "inner": "amount", "text": "How much?", "arg": "x"})
    assert g._play_line("yes", "ans-1").kind == "limit"


def test_harm_check_calls_are_recorded_with_the_request(tmp_path):
    """P2: only game.provider was wrapped; a harm checker on its own provider bypassed the account's recorder, so its
    provider request id never reached provider_call and the provider reconciliation reported a mismatch."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign

    class Live:
        def complete(self, req):
            return llm.ModelResponse(text="ok", stop_reason="end_turn", usage=llm.Usage(10, 0, 0, 2), model=req.model,
                                     latency_ms=1, cost_usd=0.001, request_id="prov-harm-1")

    acct = ledger_account(tmp_path)
    g = campaign("pr1harm")
    acct.attach(g)
    g.harm_checker = Live()
    real_play = g.play

    def play(text, rid=None, *a, **kw):
        g.harm_checker.complete(llm.ModelRequest("harm_check", "claude-haiku-5-5", [], [{"role": "user", "content": "x"}], 8))
        return real_play(text, rid, *a, **kw)

    g.play = play
    acct.play(g, AI_TURN, request_id="harm-1")
    ids = [r[0] for r in acct.db.execute("SELECT provider_request_id FROM provider_call WHERE request_id='harm-1'")]
    assert "prov-harm-1" in ids


def test_a_request_id_commits_at_most_once_even_on_the_new_head(tmp_path, monkeypatch):
    """P1: a retry that took over a request still running elsewhere rebuilt on the head the original had just committed;
    commit_turn checked only the head, so the same request committed a second turn."""
    import pytest
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1dup", tmp_path / "dup.db")
    g.play(AI_TURN, "dup-1")
    assert g.store.request_state("dup-1") == "committed"
    monkeypatch.setattr(ST, "UNGUARDED_COMMIT_OK", True)
    head = g.store.get_meta("head_seq")
    last = g.store.db.execute("SELECT max(turn) FROM scene").fetchone()[0]
    with pytest.raises(ST.Conflict):
        g.store.commit_turn(request_id="dup-1", turn=last + 1, base_seq=head, events=[], scene_text="again", segments=[],
                            scene_meta={}, usage=[], response={"kind": "turn", "text": "again"})
    assert g.store.db.execute("SELECT count(*) FROM scene WHERE request_id='dup-1'").fetchone()[0] == 1


def test_a_harm_checker_sharing_the_narrators_provider_is_never_blocked(tmp_path, monkeypatch):
    """P1 (review of the harm-check fix): sharing the narrator's Recorder put the harm checker behind the block a spent
    allowance sets in local-only mode, so every borderline check failed into its fallback label."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1hblk")
    acct.attach(g)
    g.harm_checker = g.provider.inner                      # as runtime/play.py: one live provider for both
    monkeypatch.setattr(acct, "_exhausted", lambda period: True)
    assert acct.rules["exhaustion_mode"] == "local_only"
    seen, real_play = [], g.play

    def play(text, rid=None, *a, **kw):
        try:
            g.harm_checker.complete(llm.ModelRequest("harm_check", "claude-haiku-5-5", [llm.Block("x")],
                                                     [{"role": "user", "content": "x"}], 8))
            seen.append("ok")
        except llm.ProviderError:
            seen.append("blocked")
        return real_play(text, rid, *a, **kw)

    g.play = play
    acct.play(g, AI_TURN, request_id="hblk-1")
    assert seen == ["ok"]


def test_texture_packs_stop_at_the_token_cap_even_when_the_turn_cap_is_also_spent(monkeypatch):
    """P2 (sixth round): texture.prepare checked admit(...) == "tokens", but admit returns "turns" first when both caps
    are spent, so a paid texture call could follow a turn the token cap had refused."""
    from runtime import narration as N, texture as TEX, turn
    from runtime.tests.test_p01_narration import BRIEF, NOW
    from runtime.tests.test_p40_offscreen import Live
    calls = []
    g = turn.Game.create(":memory:", BRIEF, "pr1tex", Live(lambda req: calls.append(req.purpose) or N.scripted_narrator(req)),
                         now_fn=NOW)
    _caps_spent(monkeypatch)
    assert TEX.prepare(g) == [] and "texture" not in calls


def test_claimed_usage_missing_from_a_partial_live_log_is_still_reported(tmp_path):
    """P2 (sixth round): a retry with a non-empty live log skipped recovery, so a paid call persisted before a crash (a
    harm check whose verdict the retry reused) was billed in the ledger but never reached provider_call."""
    import time
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1part")
    acct.attach(g)
    with g.store.tx() as db:                                   # the earlier attempt's paid harm check, persisted
        db.execute("INSERT INTO usage(turn, request_id, purpose, model, input_tokens, cache_read_tokens, cache_write_tokens,"
                   " output_tokens, cost_usd, latency_ms, outcome) VALUES (NULL,'part-1','harm_check','claude-haiku-5-5',"
                   "100,0,0,10,0.025,5,'ok')")
    acct.play(g, AI_TURN, request_id="part-1")
    costs = [r[0] for r in acct.db.execute("SELECT cost_usd FROM provider_call WHERE request_id='part-1'")]
    assert 0.025 in costs
    live = acct.db.execute("SELECT count(*) FROM provider_call WHERE request_id='part-1' AND provider_request_id IS NULL "
                           "AND purpose='harm_check'").fetchone()[0]
    assert live == 1                                            # recovered once, not doubled


def test_a_paid_review_under_an_account_is_not_stopped_by_the_legacy_campaign_turn_cap(monkeypatch):
    """P2 (seventh round): review.run refused a paid /review on the per-campaign turn cap before _play_line's
    account-admitted lift could run."""
    import time
    from runtime import cost as COST, review as RV
    from runtime.tests.test_account_ledger import AI_TURN, campaign
    g = campaign("pr1prv")
    g.play(AI_TURN)
    monkeypatch.setattr(COST, "admit", lambda config, month: "turns")
    monkeypatch.setattr(RV, "free_left", lambda store: 0)
    g.account_admitted = True
    try:
        r = RV.run(g, "I juggle", "prv-1", time.perf_counter())
    finally:
        g.account_admitted = False
    assert r.text != RV.T["no_turns"]
    g.store.db.execute("DELETE FROM request WHERE request_id='prv-1'")
    assert RV.run(g, "I juggle", "prv-2", time.perf_counter()).text == RV.T["no_turns"]   # outside an account it holds


def test_a_replay_in_a_later_month_does_not_report_the_original_months_cost_again(tmp_path):
    """P2 (eighth round): cost_report selected every provider call of a request id; a December replay of a November
    request counted November's calls in December too."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1rpl")
    acct.attach(g)
    acct.play(g, AI_TURN, request_id="rpl-1")
    nov = acct.cost_report("2026-11")["gameplay_usd"]
    assert nov > 0
    acct.now_fn.set("2026-12-02T12:00:00Z")
    acct.play(g, AI_TURN, request_id="rpl-1")                 # the same committed request, retried
    assert acct.db.execute("SELECT class FROM ledger WHERE request_id='rpl-1' AND period='2026-12'").fetchone() == ("replayed",)
    assert acct.cost_report("2026-12")["gameplay_usd"] == 0
    assert acct.cost_report("2026-11")["gameplay_usd"] == nov


# ---------- ninth review round ----------

def test_a_committed_renarrate_retried_at_the_daily_cap_gets_its_stored_answer(tmp_path, monkeypatch):
    """P2: the account's /renarrate daily cap ran before game.play, so a retry of the request that used the last slot
    (its answer lost) was refused instead of replayed, though a replay uses no allowance."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1rnc")
    acct.attach(g)
    acct.play(g, AI_TURN, request_id="t-1")
    first = acct.play(g, "/renarrate", request_id="rn-1")
    assert first.kind != "limit" and g.store.request_state("rn-1") == "committed"
    monkeypatch.setattr(acct, "_renarrate_used", lambda day: acct.rules["renarrate_per_day"])
    again = acct.play(g, "/renarrate", request_id="rn-1")
    assert again.kind != "limit" and again.text == first.text
    assert acct.play(g, "/renarrate", request_id="rn-2").kind == "limit"        # a new one is still capped


def test_a_committed_turn_retried_after_exhaustion_gets_its_stored_answer(tmp_path, monkeypatch):
    """P2: in read_only exhaustion mode a retry of a committed turn was refused before game.play could replay it."""
    from runtime.tests.test_account_ledger import AI_TURN, account as ledger_account, campaign
    acct = ledger_account(tmp_path)
    g = campaign("pr1exr")
    acct.attach(g)
    first = acct.play(g, AI_TURN, request_id="ex-1")
    monkeypatch.setitem(acct.rules, "exhaustion_mode", "read_only")
    monkeypatch.setattr(acct, "_exhausted", lambda period: True)
    again = acct.play(g, AI_TURN, request_id="ex-1")
    assert again.kind == first.kind and again.text == first.text
    assert acct.play(g, AI_TURN, request_id="ex-2").kind == "limit"             # a new one is still refused
