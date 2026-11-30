"""Phase 28 (Reliability) acceptance tests: clean failure, retry, breaker, health, backup, crash recovery."""
import time

from runtime import llm, narration as N, project, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


def game(seed="p28", provider=None, path=":memory:"):
    g = turn.Game.create(path, BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    return g


def test_an_internal_error_commits_nothing_and_the_request_can_be_retried(monkeypatch):
    g = game()
    before = project.records(g.state)
    turn_no = g.store.last_turn()
    boom = {"on": True}
    orig = N.narrate

    def flaky(*a, **k):
        if boom["on"]:
            raise RuntimeError("narration crashed")
        return orig(*a, **k)
    monkeypatch.setattr(N, "narrate", flaky)
    r = g.play("look around", "req-1")
    assert r.kind == "error" and project.records(g.state) == before and g.store.last_turn() == turn_no
    assert g.store.request_state("req-1") == "failed"
    assert g.store.get_meta("incidents")[-1]["error"].startswith("RuntimeError")
    boom["on"] = False
    assert g.play("look around", "req-1").kind == "turn" and g.store.last_turn() == turn_no + 1


def test_an_error_after_commit_returns_the_committed_turn(monkeypatch):
    g = game()

    def broken(*a, **k):
        raise RuntimeError("index exploded")
    monkeypatch.setattr(g.memory, "after_commit", broken)
    r = g.play("look around", "req-2")
    assert r.kind == "turn" and r.replayed and g.store.request_state("req-2") == "committed"


def test_breaker_opens_after_repeated_provider_failures_and_closes_after_cooldown(monkeypatch):
    g = game()                                    # W1-NA: an outage no longer moves the PC (the market turn would not commit),
    g.provider = llm.FailingProvider()            # so the outage starts once the PC is at the market
    for _ in range(4):
        g.play("talk to the stallholder")
    assert g.provider_for_turn() is None
    calls = g.provider.calls
    turn_no = g.store.last_turn()
    r = g.play('"Hello there."')
    # W1-NA: while open, a turn that needs the narrator commits nothing (it was a template turn); reflex turns still play
    assert r.kind == "error" and g.provider.calls == calls and g.store.last_turn() == turn_no   # no paid retries while open
    assert g.play("wait an hour").kind == "turn" and g.store.last_turn() == turn_no + 1
    g._breaker["open_until"] = time.time() - 1
    assert g.provider_for_turn() is g.provider


def test_health_passes_and_detects_divergence():
    g = game()
    for line in ("talk to the stallholder", '"How much is bread?"', "wait an hour", "go to the inn"):
        g.play(line)
    h = g.health()
    assert h["ok"], h["problems"]
    assert "All checks passed" in g.play("/health").text
    g.state["entities"][g.pc]["inventory"]["copper"] += 999           # simulate an in-memory corruption
    assert not g.health()["ok"]


def test_backup_is_consistent_and_verified(tmp_path):
    g = game(path=str(tmp_path / "live.db"))
    g.play("wait an hour")
    v = g.store.backup(str(tmp_path / "copy.db"))
    assert v["ok"] and v["events"] == g.state["seq"] + 1
    g2 = turn.Game.open(str(tmp_path / "copy.db"), llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert project.records(g2.state) == project.records(g.state)


def test_crash_between_commit_and_index_update_is_repaired_on_reopen(tmp_path, monkeypatch):
    path = str(tmp_path / "c.db")
    g = game(path=path)
    monkeypatch.setattr(g.memory, "after_commit", lambda triples: None)  # the process "died" before indexing
    g.play("wait an hour")
    g.play("look around")
    g2 = turn.Game.open(path, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    assert g2.memory.indexed_seq() == g2.store.head()[0] and g2.health()["ok"]
