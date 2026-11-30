"""W1-NA (owner directive, critical): a narration failure commits nothing, changes nothing and charges nothing.

Ruling (account ledger v1.2, `docs/proposals/account_ledger_v1.md` section 1): "Failed or rolled-back action, model error:
0 (nothing committed), 0". A turn that needed model narration and did not get one (the provider raised, timed out, was
unavailable or its breaker open, the model refused, or every attempt came back empty) commits nothing: no
event, scene, chain row, perceiver or index row, no billing meter count, no pending question spent and no in-memory change.
The player is told plainly that nothing happened and that they can send it again.

P1-4 (owner-approved plan, docs/working/PROVENANCE_AUDIT_AND_PLAN_2026-11-20.md): a turn whose every attempt broke a rule
past repair ("invalid") no longer fails: it commits as staged with the scene the engine writes from its beats
(test_narration_fallback.py). Mode "invalid" is kept in MODES for the injector; the failure tests use FAIL_MODES.

Retry rule: the dice of a turn are a pure function of (seed, turn number) (`referee.roll`), and a failed turn does not
use its turn number, so a retry, of the same words or of anything else, meets the very roll the failed attempt met. A
failed narration therefore never lets a player fish for a better roll. The oracle for retries is a control campaign that
never failed: the event log, scene text and state after "fail, then retry" equal the control's byte for byte.

Turns the engine narrates itself (the reflex lane: looking, waiting, checking one's things, D10a) still commit with no
model at all.

Offline only: the scripted narrator with failures injected per request purpose; nothing reaches a network.
"""
from __future__ import annotations

import copy
import random
import re

import pytest

from runtime import index as IX, llm, narration as N, project, prose as P, referee as RF, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

NARRATION = ("narration", "repair", "regenerate")
OPERATOR_META = {"incidents", "protocol_attempts", "requests_pruned_at", "diagnostics"}   # operator notes, not game state
CANON_TABLES = ("event", "scene", "scene_revision", "scene_hook", "perceiver", "checkpoint", "chain_row", "ledger_digest", "world")
LEAK = "[narrate b1] The PC is here.\n[stop b1] The player waits.\n" + N.STOP    # breaks the meta rules every time
MODES = ("unavailable", "transient", "timeout", "crash", "refusal", "empty", "invalid")
FAIL_MODES = tuple(m for m in MODES if m != "invalid")          # P1-4: "invalid" commits the event-written scene


class Flaky:
    """The scripted narrator with a narration failure injected while `mode` is set. Only narration purposes fail (the
    referee and the rest pass through); `times` limits how many narration calls fail (None: all of them)."""

    model_name = "scripted"

    def __init__(self, mode: str | None = None, times: int | None = None):
        self.inner = llm.ScriptedProvider(N.scripted_narrator)
        self.mode, self.times = mode, times
        self.calls: list[str] = []

    def complete(self, req):
        self.calls.append(req.purpose)
        if self.mode and req.purpose in NARRATION and (self.times is None or self.times > 0):
            if self.times is not None:
                self.times -= 1
            return self._fail(req)
        return self.inner.complete(req)

    def _fail(self, req):
        m = self.mode
        if m == "unavailable":
            raise llm.ProviderError("provider unavailable", False)
        if m == "transient":
            raise llm.ProviderError("overloaded", True)
        if m == "timeout":
            raise TimeoutError("read timed out")
        if m == "crash":
            raise RuntimeError("client crashed")
        r = self.inner.complete(req)
        if m == "refusal":
            r.stop_reason = "refusal"
        elif m == "empty":
            r.text = ""
        elif m == "invalid":
            r.text = LEAK
        return r


def game(seed="na", provider=None, path=":memory:"):
    return turn.Game.create(str(path), BRIEF, seed, provider or Flaky(), now_fn=NOW)


def snapshot(g) -> dict:
    """Everything a turn may change, read from the store, the index and the Game object: canon tables, game meta
    (pending questions, billing meter, offers), committed usage and requests, index checksums and in-memory state."""
    db = g.store.db
    return {
        "state": project.records(g.state),
        "tables": {t: db.execute(f"SELECT * FROM {t} ORDER BY 1, 2").fetchall() for t in CANON_TABLES},
        "meta": {k: v for k, v in db.execute("SELECT key, value FROM meta ORDER BY key") if k not in OPERATOR_META},
        "usage": db.execute("SELECT * FROM usage WHERE turn IS NOT NULL ORDER BY id").fetchall(),
        "committed": db.execute("SELECT request_id, payload_hash, turn, response FROM request WHERE state='committed' "
                                "ORDER BY request_id").fetchall(),
        "index": IX.checksums(g.memory.db),
        "head": g.store.head(), "last_turn": g.store.last_turn(), "pc": g.pc, "met": sorted(g.met),
        "recent": copy.deepcopy(g.store.recent_scenes(8)),
    }


def canon(g) -> tuple:
    """What a campaign is: its event log, scene texts and state (compared across campaigns)."""
    evs = [project.canonical_json(e) for e in g.store.events()]
    return evs, g.store.scenes_text(), project.records(g.state)


def assert_nothing_happened(g, before: dict, r, rid: str) -> None:
    assert r.kind == "error", r
    assert "nothing happened" in r.text.lower() and "again" in r.text.lower(), r.text
    after = snapshot(g)
    for k in before:
        assert after[k] == before[k], k
    assert g.store.request_state(rid) == "failed"
    reason = g.store.db.execute("SELECT reason FROM request WHERE request_id=?", (rid,)).fetchone()[0]
    assert reason.startswith("narration:"), reason
    assert not g.store.db.execute("SELECT 1 FROM scene WHERE request_id=?", (rid,)).fetchone()
    # only the operator's record of what the failed calls cost may be written, never against a turn
    assert not g.store.db.execute("SELECT 1 FROM usage WHERE request_id=? AND turn IS NOT NULL", (rid,)).fetchone()


# ---------- a narration failure commits nothing ----------

@pytest.mark.parametrize("mode", FAIL_MODES)
def test_a_narration_failure_commits_nothing_and_a_retry_commits_once(mode):
    g, control = game(), game()
    for x in (g, control):
        x.play("go to the market")
    assert canon(g) == canon(control)
    before = snapshot(g)
    g.provider.mode = mode
    r = g.play('"Good morning."', "req-1")
    assert_nothing_happened(g, before, r, "req-1")
    g.provider.mode = None
    again = g.play('"Good morning."', "req-1")                   # the client resends the same request
    want = control.play('"Good morning."', "req-1")
    assert again.kind == "turn" and not again.replayed and again.text == want.text
    assert canon(g) == canon(control)                             # one turn, no duplicate event, same dice and prose
    assert g.play('"Good morning."', "req-1").replayed and canon(g) == canon(control)


def test_an_open_breaker_refuses_model_turns_without_a_call_and_still_plays_reflex_turns():
    g = game()
    g.play("go to the market")
    g._breaker["open_until"] = float("inf")
    before, calls = snapshot(g), len(g.provider.calls)
    r = g.play("I juggle", "req-j")
    assert_nothing_happened(g, before, r, "req-j")
    assert len(g.provider.calls) == calls                        # unavailable: nothing was asked or paid
    for line in ("look around", "wait an hour", "check my inventory"):
        r = g.play(line)
        assert r.kind == "turn" and r.lane == "reflex" and r.path == "template" and r.cost_usd == 0, (line, r)
    assert len(g.provider.calls) == calls


def test_reflex_turns_commit_while_every_model_call_fails():
    """D10a: observation needs no model, so an outage never blocks it."""
    g = game(provider=llm.FailingProvider())
    t0 = g.store.last_turn()
    for line in ("look around", "wait an hour", "check my inventory"):
        r = g.play(line)
        assert r.kind == "turn" and r.lane == "reflex", (line, r)
    assert g.store.last_turn() == t0 + 3 and g.provider.calls == 0 and g.store.verify()["ok"]


def test_a_game_built_without_a_narrator_keeps_its_template_narration():
    """The offline evaluation twin (no provider at all) narrates every lane with the engine's template: that is its
    configured narrator, not a failure, so its turns commit (benchmarks/narration_eval compares canon against it)."""
    g = turn.Game.create(":memory:", BRIEF, "na", None, now_fn=NOW)
    t0 = g.store.last_turn()
    r = g.play("go to the market")
    assert r.kind == "turn" and r.lane != "reflex" and r.path == "template" and g.store.last_turn() == t0 + 1


@pytest.mark.parametrize("transient", ["transient", "timeout"])
def test_a_transient_error_is_retried_inside_the_turn_once(transient):
    g, control = game(), game()
    for x in (g, control):
        x.play("go to the market")
    g.provider.mode, g.provider.times = transient, 1             # fails once (an overload, a client timeout), then answers
    r = g.play('"Good morning."', "req-t")
    assert r.kind == "turn" and g.provider.calls[-2:] == ["narration", "narration"]
    control.play('"Good morning."', "req-t")
    assert canon(g) == canon(control)
    g.provider.mode, g.provider.times = "unavailable", 1          # not retryable: one call, then nothing happens
    n = len(g.provider.calls)
    assert g.play("I juggle", "req-u").kind == "error" and len(g.provider.calls) - n == 1


# ---------- retry semantics: the dice ----------

def test_a_retry_meets_the_same_roll_so_a_failed_narration_cannot_fish_for_dice(monkeypatch):
    seen: list[tuple] = []
    orig = RF.roll
    monkeypatch.setattr(RF, "roll", lambda seed, t, i=0: (seen.append((seed, t, i)), orig(seed, t, i))[1])
    g, control = game(), game()
    g.provider.mode = "empty"
    r = g.play("I juggle", "req-d")
    failed = list(seen)
    assert r.kind == "error" and failed                          # the failed attempt rolled
    assert not any(str(d) in r.text for d in orig(*failed[0]))   # and the player was told nothing of it
    g.provider.mode = None
    seen.clear()
    assert g.play("I juggle", "req-d").kind == "turn"
    assert seen == failed                                        # the retry meets the very same roll
    seen.clear()
    control.play("I juggle", "req-d")
    assert seen == failed and canon(g) == canon(control)
    # a different action after a failure is the same turn slot, so the same roll again: no rerolling by rewording
    h = game()
    h.provider.mode = "unavailable"
    seen.clear()
    h.play("I juggle")
    first = list(seen)
    h.provider.mode = None
    seen.clear()
    h.play("I try to juggle three apples")
    assert [s[:2] for s in seen] == [s[:2] for s in first] == [(h.seed, 1)]


# ---------- the pending question, /do and the turn's other writes ----------

def test_a_failed_turn_keeps_the_pending_confirmation(monkeypatch):
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    g = game()
    g.play("go to the market")
    assert g.play("I punch the stallholder").kind == "confirm"
    asked = g.store.get_meta("pending_confirm")
    before = snapshot(g)
    g.provider.mode = "unavailable"
    r = g.play('"Good morning."', "req-p")                        # anything else would cancel it, had it happened
    assert_nothing_happened(g, before, r, "req-p")
    assert g.store.get_meta("pending_confirm") == asked
    g.provider.mode = None
    done = g.play("yes")                                          # the question still stands: a yes does it
    assert done.kind == "turn" and g.store.get_meta("pending_confirm") is None
    kinds = [e["kind"] for e in g.store.events() if e["turn"] == done.turn]
    assert "attempt" in kinds and "roll" in kinds                 # the punch the player said yes to, rolled and done
    assert g.store.scene(done.turn)["meta"]["intent"]["text"] == "I punch the stallholder"
    assert any(a["authoriser"] == "confirm" for a in g.store.scene(done.turn)["meta"]["authority"])


def test_a_committed_other_input_still_cancels_the_pending_confirmation(monkeypatch):
    """Negative control for the test above: the cancel is part of the turn, so it happens when the turn commits."""
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", True)
    g = game()
    g.play("go to the market")
    assert g.play("I punch the stallholder").kind == "confirm"
    assert g.play('"Good morning."').kind == "turn"
    assert g.store.get_meta("pending_confirm") is None and g.store.get_meta("pending_proposal") is None


def test_a_failed_do_command_leaves_no_question_behind():
    g = game()
    g.play("go to the market")
    before = snapshot(g)
    g.provider.mode = "unavailable"
    r = g.play("/do juggle three apples", "req-do")
    assert_nothing_happened(g, before, r, "req-do")
    assert g.store.get_meta("pending_confirm") is None
    g.provider.mode = None
    assert g.play("/do juggle three apples", "req-do").kind == "turn"
    assert g.store.get_meta("pending_confirm") is None


def test_a_failed_turn_leaves_no_custom_breach_behind(monkeypatch):
    """A breach of local custom judged during a turn that then failed never happened: no apology can answer it."""
    from runtime import language as LANG
    g = game()
    g.play("go to the market")
    npc = next(e["id"] for e in g.state["entities"].values() if e.get("type") == "npc"
               and e.get("loc") == g.state["entities"][g.pc]["loc"])
    norm = LANG.LG["customs"][0]
    monkeypatch.setattr(LANG, "breaches", lambda *a, **k: [(norm, npc)])
    monkeypatch.setattr(LANG, "knows_custom", lambda *a, **k: True)   # a known custom: offence is taken and remembered
    g.provider.mode = "unavailable"
    before = snapshot(g)
    r = g.play('"Good morning."', "req-b")
    assert_nothing_happened(g, before, r, "req-b")
    assert g.store.get_meta("last_breach") is None
    g.provider.mode = None
    done = g.play('"Good morning."', "req-b")                     # committed, the breach is recorded with its turn
    assert done.kind == "turn" and g.store.get_meta("last_breach") == {"npc": npc, "norm": norm["id"], "turn": done.turn}


def test_a_failed_turn_leaves_the_scene_memo_as_a_fresh_reader_sees_it(tmp_path):
    """Hooks a failed turn's targets would have engaged stay unengaged: the in-memory scene memo equals a fresh read."""
    from runtime.store import Store
    path = tmp_path / "hooks.db"
    g = game("h1", path=path)
    for line in ("go to the market", "look around", "wait an hour", '"Good morning."', "talk to the stallholder",
                 '"How much is bread?"', "go to the inn"):
        g.play(line)
    hooked = [sc for sc in g.store.recent_scenes(8) if sc["meta"].get("hooks")]
    assert hooked, "no scene offered a hook: the path under test was not reached"
    via = hooked[-1]["meta"]["hooks"][0]["via"]
    name = g.state["entities"][via]["short"] if g.state["entities"][via].get("short") else g.state["entities"][via]["name"]
    g.provider.mode = "unavailable"
    r = g.play(f'"Good evening," I say to the {g.state["entities"][via].get("role") or name}.', "req-h")
    assert r.kind == "error"
    fresh = Store(path).recent_scenes(8)
    assert g.store.recent_scenes(8) == fresh
    assert not any(h.get("engaged") for sc in g.store.recent_scenes(8) for h in sc["meta"].get("hooks", []))


# ---------- property: random failures, retried, equal a campaign that never failed ----------

INPUTS = ("go to the market", '"Good morning."', "I juggle", "talk to the stallholder", '"How much is bread?"',
          "wait an hour", "look around", "I pick the stallholder's pocket", "go to the inn", '"Any rooms tonight?"')


@pytest.mark.parametrize("seed", ["na-p1", "na-p2", "na-p3"])
def test_property_random_narration_failures_retried_equal_a_clean_run(seed):
    rnd = random.Random(seed)
    g, control = game(seed), game(seed)
    failures = attempts = 0
    for n, line in enumerate(INPUTS):
        rid = f"r{n}"
        want = control.play(line, rid)
        while True:
            attempts += 1
            g.provider.mode = rnd.choice(FAIL_MODES) if rnd.random() < 0.5 else None
            before = snapshot(g)
            r = g.play(line, rid)
            if r.kind != "error" or r.text == want.text:
                break
            failures += 1
            assert attempts < 200
            for k in before:
                assert snapshot(g)[k] == before[k], (seed, line, k)
        assert r.text == want.text and r.kind == want.kind, (seed, line)
    assert failures > 0 and canon(g) == canon(control)
    assert g.store.last_turn() == control.store.last_turn() and g.store.verify()["ok"]
    assert IX.checksums(g.memory.db) == IX.checksums(control.memory.db)


# ---------- what the player reads ----------

def test_the_player_is_told_plainly_and_never_shown_internals():
    texts = {}
    for mode in FAIL_MODES:
        g = game()
        g.play("go to the market")
        g.provider.mode = mode
        texts[mode] = g.play('"Good morning."').text
    for mode, t in texts.items():
        assert "nothing happened" in t and "again" in t and "allowance" in t, (mode, t)
        assert not re.search(r"(?i)provider|exception|timeout|traceback|refus|invalid|status|\w+Error|narration:", t), (mode, t)
    assert {texts[m] for m in ("unavailable", "transient", "timeout", "crash")} == {turn.NARRATOR_DOWN_TEXT}
    assert {texts[m] for m in ("refusal", "empty")} == {turn.NARRATION_FAILED_TEXT}


def test_the_failure_mark_survives_holding_speech_to_the_canon_lines():
    seg = P.Segment("speech", '"Mm."', "b1", "NPC-000001", source="model")
    r = N.NarrationResult([P.Segment("stop", "x", "b1")], "x", [], "template", [], [], failure="invalid")
    assert N.lock_speech(r, [seg]).failure == "invalid"


def test_a_failed_turn_under_a_presentation_style_leaves_no_display_behind():
    """U1 display pass (merged batch UC): a styled scene that failed is neither stored ('display' meta) nor shown."""
    g, control = game(), game()
    for x in (g, control):
        x.play("go to the market")
        assert x.play("/style pov third").kind != "error"
        x.play("/style tense past")
    before = snapshot(g)
    g.provider.mode = "empty"
    r = g.play('"Good morning."', "req-s")
    assert_nothing_happened(g, before, r, "req-s")
    assert r.text == turn.NARRATION_FAILED_TEXT
    assert not g.store.db.execute("SELECT 1 FROM scene WHERE json_extract(meta, '$.display') IS NOT NULL AND turn > ?",
                                  (before["last_turn"],)).fetchone()
    g.provider.mode = None
    again, want = g.play('"Good morning."', "req-s"), control.play('"Good morning."', "req-s")
    assert again.kind == "turn" and again.text == want.text and canon(g) == canon(control)
    shown = g.store.scene(again.turn)["meta"].get("display")
    assert shown is not None and shown == control.store.scene(want.turn)["meta"].get("display")   # styled once, on commit


def test_a_speaker_who_answers_then_walks_off_still_gets_a_scene(monkeypatch):
    """Liveness under W1-NA: the plan has the stallholder answer and the world step then walks them off. A compliant
    narrator's scene must pass, or the turn could never commit (it was a template turn before W1-NA)."""
    from runtime import autonomy as AUT
    g = game()
    g.play("go to the market")
    here = g.state["entities"][g.pc]["loc"]
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == here)
    away = next(k for k, e in g.state["entities"].items() if e.get("type") == g.state["entities"][here]["type"] and k != here)
    settle = AUT.settle

    def walk_off(st, region, pc, t0, t1, seed, **kw):          # W1-CU added settle(engaged=...)
        return settle(st, region, pc, t0, t1, seed, **kw) + [{
            "kind": "move", "payload": {"entity": npc["id"], "from": here, "to": away, "mode": "walk"}, "at": t1,
            "participants": [{"id": npc["id"], "role": "actor"}],
            "changes": [{"entity": npc["id"], "path": "loc", "op": "set", "before": here, "after": away}],
            "location_id": here, "summary": "goes about their day", "visibility": "local"}]
    monkeypatch.setattr(AUT, "settle", walk_off)
    r = g.play('"Good morning."', "req-w")
    assert r.kind == "turn", r.text
    evs = [e for e in g.store.events() if e["turn"] == r.turn]
    assert any(e["kind"] == "utterance" and e["payload"]["speaker"] == npc["id"] for e in evs)
    assert g.state["entities"][npc["id"]]["loc"] == away
