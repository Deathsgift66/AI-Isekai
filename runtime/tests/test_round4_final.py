"""Round-4 final batch: NPC-09 trace cap (event-time semantics), /renarrate billing and cap, request retention,
the 110,000-turn notice, violence-confirmation idioms, and exactly-once /flag."""
import time
import pytest
from runtime import affect, agency, calendar as cal, cost as COST, llm, narration as N, project, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _gates(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


class Echo(llm.ScriptedProvider):
    def complete(self, req):
        r = super().complete(req)
        r.model = req.model                      # the routed model is the one that answered
        return r


def game(provider=None):
    return turn.Game.create(":memory:", BRIEF, "fin", provider or Echo(N.scripted_narrator), now_fn=NOW)


# ---- NPC-09 -------------------------------------------------------------------------------------------------
def _grief(sem, monkeypatch):
    st = {}
    for i in range(30):
        ev = {"t_start": 100 + i, "id": f"E{i}", **({"semantics": sem} if sem is not None else {})}
        monkeypatch.setattr(affect, "appraise", lambda s, e, i=i: [("NPC-1", "grief", "NPC-DEAD", 95, f"reminder {i}")])
        affect.update(st, ev)
    return st["traces"]["NPC-1"]


def test_npc09_new_events_keep_two_traces_per_pair(monkeypatch):
    assert len(_grief(project.SEMANTICS, monkeypatch)) == project.TRACES_PER_PAIR


def test_npc09_old_events_replay_as_before(monkeypatch):
    assert len(_grief(None, monkeypatch)) == 20 and len(_grief(2, monkeypatch)) == 20 and project.SEMANTICS >= 3


# ---- P3 renarrate -------------------------------------------------------------------------------------------
def test_renarrate_counts_premium_and_is_capped():
    g = game()
    g.play("look around")
    last = g.store.get_meta("last_contract")
    last["contract"]["lane"], last["contract"]["model"] = "deliberate", "claude-opus-5-5"
    # W1-NF: a re-narration whose narration fails now saves nothing; the reflex scene's token budget cut the model's scene off
    # (a failure that used to store the template), so the contract gets a model-sized budget for a real re-narration
    last["contract"]["max_tokens"] = 600
    g.store.set_meta("last_contract", last)
    before = COST.ledger(g.store, NOW())["premium"]
    assert g.play("/renarrate").kind == "command"
    assert COST.ledger(g.store, NOW())["premium"] == before + 1
    for _ in range(9):
        assert g.play("/renarrate").kind == "command"
    r = g.play("/renarrate")
    assert r.kind == "limit" and "per game day" in r.text
    assert g.store.db.execute("SELECT count(*) FROM scene_revision").fetchone()[0] == 10


def test_renarrate_cap_resets_next_game_day():
    g = game()
    g.play("look around")
    g.store.set_meta("renarrate_days", {str(cal.day(g.state["clock"])): 10})
    assert g.play("/renarrate").kind == "limit"
    g.play("wait 1 day")
    assert g.play("/renarrate").kind == "command"


# ---- P2 retention -------------------------------------------------------------------------------------------
def test_request_rows_are_pruned_by_age_and_kind():
    g = game()
    now = time.time()
    rows = [("old-refused", "failed", "refused: limit", now - 90000), ("new-refused", "failed", "refused: limit", now - 100),
            ("mid-failed", "failed", "stage: x", now - 5 * 86400), ("old-failed", "failed", "stage: x", now - 31 * 86400),
            ("old-committed", "committed", None, now - 400 * 86400)]
    for rid, st, why, at in rows:
        g.store.db.execute("INSERT INTO request(request_id, payload_hash, state, reason, started_at) VALUES (?,?,?,?,?)", (rid, "h", st, why, at))
    g.store.set_meta("requests_pruned_at", 0)
    g.store.begin_request("trigger", {"text": "x"})
    left = {r[0] for r in g.store.db.execute("SELECT request_id FROM request")}
    assert {"new-refused", "mid-failed", "old-committed"} <= left and not ({"old-refused", "old-failed"} & left)
    g.store.db.execute("INSERT INTO request(request_id, payload_hash, state, reason, started_at) VALUES ('x','h','failed','refused: a',?)", (now - 90000,))
    g.store.begin_request("trigger2", {"text": "y"})                     # within the hour: no second sweep
    assert g.store.request_state("x") == "failed"


# ---- P4 notice ----------------------------------------------------------------------------------------------
def test_turn_limit_notice_shows_once(monkeypatch):
    monkeypatch.setattr(turn, "TURN_NOTICE_AT", 2)
    g = game()
    texts = [g.play(t).text for t in ("look around", "wait 1 hour", "look around")]
    hit = [i for i, t in enumerate(texts) if "120,000" in t]
    assert len(hit) == 1 and "export" in texts[hit[0]]
    assert g.store.get_meta("turn_limit_notice")


# ---- AGY-02 idioms ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("t", ["kill time", "I hit the road", "strike a deal with the smith", "beat the heat",
                               "steal a glance at her", "hit the hay"])
def test_idioms_do_not_ask_for_confirmation(t):
    assert agency.risky_family(t) is None


@pytest.mark.parametrize("t,f", [("kill the guard", "fight"), ("hit him", "fight"), ("strike the man", "fight"),
                                 ("rob the merchant", "steal"), ("cut his throat", "fight"), ("kill time and then kill him", "fight")])
def test_real_violence_still_asks(t, f):
    assert agency.risky_family(t) == f


# ---- /flag exactly once -------------------------------------------------------------------------------------
def test_flag_is_exactly_once_and_atomic(monkeypatch):
    g = game()
    assert "Flagged" in g.play("/flag one", "req-flag").text
    again = g.play("/flag one", "req-flag")
    assert again.replayed and len(g.store.get_meta("agency_reports")) == 1

    def boom(*a, **k):
        raise RuntimeError("crash")
    monkeypatch.setattr(g.store, "finish_free", boom)
    g.play("/flag two", "req-two")
    assert len(g.store.get_meta("agency_reports")) == 1                 # the report rolled back with the request
