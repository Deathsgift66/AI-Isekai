"""Phase 47 (docs/systems/47_survival.md): the switch. Survival runs only on Realism; with it off nothing is written.

The difficulty (rules/difficulty.json) is chosen once at the start (the opening, the brief's `difficulty`, `--difficulty` or
`--hard`) and changed later only by `/difficulty`, which records the change. A campaign without survival plays exactly as
it would with phase 47 removed: the same scripted session, journey included, gives the same event log.
"""
import copy
import hashlib
import io
import itertools
import time

import pytest

from runtime import difficulty as D, llm, narration as N, play as PLAY, project, region as R, survival as SURV, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    from runtime import security
    monkeypatch.setitem(security.SR, "turns_per_minute", 10 ** 9)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))


def make(seed="s47", level=None, **pro):
    b = copy.deepcopy(BRIEF)
    b["protagonist"].update(pro)
    if level:
        b["difficulty"] = level
    return turn.Game.create(":memory:", b, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def rec(g):
    return SURV.record(g.state, g.pc)


def site(g, kind):
    E = g.state["entities"]
    town = E[E[g.pc]["loc"]].get("parent") or E[g.pc]["loc"]
    return next((e for e in E.values() if e.get("type") == "loc" and e.get("parent") == town and e.get("kind") == kind), None)


def nearest_town(g, far=False):
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])
    opts = sorted((R.travel_minutes(g.region, home["id"], s["id"]), s["name"], s["id"]) for s in g.region["settlements"] if s["id"] != home["id"])
    return opts[-1] if far else opts[0]


def survival_events(g):
    return [e for e in g.store.events() if (e["kind"] == "author" and e["payload"].get("section") in ("survival", "difficulty"))
            or (e["kind"] == "time_pass" and str(e["payload"].get("reason", "")).startswith(("the PC sleeps", "the PC is on the road",
                                                                                               "the PC lies collapsed")))
            or (e.get("payload") or {}).get("source") in ("hunger", "fed again")]


def log_hash(g):
    ev = [{k: v for k, v in e.items() if k not in ("rules_version", "recorded_at")} for e in g.store.events()]
    return hashlib.sha256(project.canonical_json(ev).encode()).hexdigest()


def replays(g):
    return project.records(project.replay(g.store.events())) == project.records(g.state)


SESSION = ["I look around.", "I go to the market", "I buy a loaf of bread", "I eat the bread", "I wait 5 hours", "I go to the inn",
           "I buy a meal", "I sleep", "I wait until evening", "I wait until morning", "I check my pack.", "I wait 2 days", "I sleep",
           "I go to the market", "I buy two loaves of bread", "I travel to NEAR", "yes", "I look around.", "I wait 3 hours",
           "I sleep", "I travel to HOME", "yes", "I look around.", "I buy a meal", "I eat some bread", "I wait 10 hours",
           "I try to climb the wall", "I wait 20 hours", "I sleep", "I look around."]


def play_session(g, n=60):
    near = nearest_town(g)[1]
    home = R.settlement_of(g.region, g.state["entities"][g.pc]["loc"])["name"]
    out = []
    for line in itertools.islice(itertools.cycle(SESSION), n):
        r = g.play(line.replace("NEAR", near).replace("HOME", home))
        out.append(r.text)
    return out


# ---------- off means nothing ----------

def _stub_phase47(monkeypatch):
    """Phase 47 removed: every hook is the identity."""
    monkeypatch.setattr(SURV, "active", lambda game: False)
    monkeypatch.setattr(SURV, "step", lambda game, st, ev, out, turn: (st, ev))
    monkeypatch.setattr(SURV, "reply", lambda game, text, pending: (text, None))
    monkeypatch.setattr(SURV, "journey_question", lambda *a: None)
    monkeypatch.setattr(SURV, "roll_mod", lambda st, pc: (0, None))
    monkeypatch.setattr(SURV, "cue", lambda st, pc: [])
    monkeypatch.setattr(SURV, "allowed_body", lambda st, pc: None)
    monkeypatch.setattr(SURV, "away", lambda game, out: False)
    monkeypatch.setattr(SURV, "note", lambda out: "")


@pytest.mark.parametrize("level", [None, "moderate", "easy"])
def test_with_survival_off_a_60_turn_session_with_a_journey_writes_what_it_would_without_phase_47(monkeypatch, level):
    g = make("off47", level)
    shown = play_session(g)
    assert not survival_events(g) and rec(g) is None
    assert any(e["kind"] == "move" and e["t_end"] - e["t_start"] > 60 * 6 for e in g.store.events())   # the journey was one move
    with monkeypatch.context() as m:
        _stub_phase47(m)
        g2 = make("off47", level)
        shown2 = play_session(g2)
    assert log_hash(g) == log_hash(g2) and shown == shown2
    assert replays(g)


def test_the_hooks_are_never_entered_with_survival_off(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a survival hook ran with survival off")
    for name in ("mark_sleep", "journey_outcome", "_write", "_stage_plan", "sleep_quality", "pieces"):
        monkeypatch.setattr(SURV, name, boom)
    g = make("hooks47", "moderate")
    play_session(g, 40)
    assert not survival_events(g)


# ---------- the switch: brief, flag, opening, command ----------

def test_the_brief_sets_realism_and_the_clocks_start_with_the_story():
    g = make("brief47", "realism")
    assert D.level(g) == "realism" and D.on(g, "survival")
    r = rec(g)
    assert r["mode"] == "on" and r["since"] == g.state["clock"] and r["fed_stage"] == "well-fed" and r["rest_stage"] == "rested"
    first = [e for e in g.store.events() if e["turn"] == 0]
    assert first[-1]["kind"] == "author" and first[-1]["payload"]["section"] == "survival"
    assert replays(g)
    plain = make("brief47")
    assert D.level(plain) is None and rec(plain) is None
    assert [e["kind"] for e in plain.store.events()] == [e["kind"] for e in first[:-1]]   # realism adds exactly one event at creation


def test_the_flag_and_hard_set_the_level(tmp_path, monkeypatch, capsys):
    path = "runtime/tests/fixtures/brief_example.yaml"
    for flags, want in ((["--hard"], "realism"), (["--difficulty", "easy"], "easy"), (["--difficulty", "3"], "realism"), ([], None)):
        db = tmp_path / f"c{len(flags)}{want}.db"
        feed = iter(["/quit"])
        monkeypatch.setattr("builtins.input", lambda _p="": next(feed))
        monkeypatch.setattr("sys.stdin", io.StringIO(""))
        PLAY.main(["--new", path, "--seed", "f47", "--db", str(db), "--offline", "--no-create"] + flags)
        capsys.readouterr()
        g = turn.Game.open(str(db), llm.ScriptedProvider(N.scripted_narrator))
        assert D.level(g) == want
        assert (rec(g) is not None) == (want == "realism")
    with pytest.raises(SystemExit):
        PLAY.main(["--new", path, "--seed", "f47", "--db", str(tmp_path / "bad.db"), "--offline", "--no-create", "--difficulty", "nightmare"])


def test_the_opening_asks_how_to_play_and_its_default_is_moderate(tmp_path, monkeypatch, capsys):
    path = "runtime/tests/fixtures/brief_example.yaml"
    for answer, want in (("3", "realism"), ("", "moderate")):
        feed = iter(["", answer, "", "", "/quit"])
        monkeypatch.setattr("builtins.input", lambda _p="": next(feed))
        db = tmp_path / f"o{want}.db"
        PLAY.main(["--new", path, "--seed", "o47", "--db", str(db), "--offline", "--create"])
        shown = capsys.readouterr().out
        assert "== 2. How you want to play ==" in shown and all(name in shown for _i, name, _s in D.describe())
        g = turn.Game.open(str(db), llm.ScriptedProvider(N.scripted_narrator))
        assert D.level(g) == want and (rec(g) is not None) == (want == "realism")


def test_difficulty_command_shows_and_changes_with_a_record(monkeypatch):
    g = make("cmd47", "moderate")
    shown = g.play("/difficulty").text
    assert "Moderate" in shown and "Realism" in shown
    g.play("I wait 5 hours")
    t = g.state["clock"]
    r = g.play("/difficulty realism")
    assert "count from now" in r.text and D.level(g) == "realism"
    assert rec(g)["since"] == t and rec(g)["fed"] == 0.0                     # the clocks start at the change, not at the start
    assert "Moderate to Realism" in g.state["prose"][g.pc]["difficulty"]
    g.play("I wait 10 hours")
    assert rec(g)["fed_stage"] == "peckish"
    r = g.play("/difficulty easy")
    assert "no longer count" in r.text and rec(g)["mode"] == "off"
    n = len(survival_events(g))
    g.play("I wait 3 days")
    g.play("I sleep")
    assert len(survival_events(g)) == n and SURV.roll_mod(g.state, g.pc) == (0, None)
    assert g.play("/difficulty nonsense").text.startswith("Choose")
    assert replays(g)
