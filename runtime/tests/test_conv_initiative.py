"""Conversation realism, step 3: initiative. People speak to the PC first for reasons of their own (a debt fallen due,
their own news, a need, a kindness remembered, curiosity), at a modest, rate-limited pace, only when the PC is not
already talking; what they raise is words or terms (an errand binds only on the PC's yes)."""
import collections
import re
import copy

import pytest

from runtime import autonomy as AUT, llm, narration as N, security as SEC, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_rate_limit(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def approaches(g, since=0):
    return [e for e in g.store.events(since + 1) if e["kind"] == "utterance" and e["payload"]["listener"] == g.pc
            and str(e["payload"].get("topic", "")).startswith("approach:")]


def idle_run(seed, n=48, line="I wait for an hour."):
    g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    for _ in range(n):
        g.play(line)
    return g


@pytest.fixture(scope="module")
def runs():
    return [idle_run(s) for s in ("in1", "in2", "in3")]


def test_people_approach_at_a_modest_rate_and_never_twice_a_day(runs):
    total = sum(len(approaches(g)) for g in runs)
    assert 1 <= total <= len(runs) * 48 // 5, total          # some, and far from every turn
    for g in runs:
        per = collections.Counter((e["payload"]["speaker"], e["t_start"] // 1440) for e in approaches(g))
        assert all(v == 1 for v in per.values()), per


def test_an_approach_is_spoken_in_the_speakers_voice_with_a_reason(runs):
    seen = [e for g in runs for e in approaches(g)]
    assert seen
    for e in seen:
        text = e["payload"]["text"]
        assert text and "the PC" not in text and not text.lower().startswith("comes over")
        assert e["payload"]["topic"].split(":", 1)[1] in AUT.AU["approach"]["kind_order"]


def test_an_approach_changes_nothing_but_words_and_offers_need_a_yes(runs):
    for g in runs:
        for e in approaches(g):
            same_turn = [x for x in g.store.events(1) if x.get("turn") == e.get("turn")]
            assert not [x for x in same_turn if x["kind"] in ("transfer", "promise") and
                        (x["payload"].get("from") == g.pc or x["payload"].get("holder") == g.pc)]


def test_the_rate_is_each_persons_own_roll_not_every_chance(monkeypatch):
    """With a reason always to hand, a person present approaches in about `chance` of the time windows, not in all."""
    g = turn.Game.create(":memory:", BRIEF, "in7", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    monkeypatch.setattr(SP, "_town_talk", lambda w, npc: "it is market day")
    monkeypatch.setitem(AUT.AU["approach"], "town_sociability", -9)
    win, hits = AUT.AU["approach"]["window_minutes"], 0
    for k in range(60):
        st = dict(g.state, clock=g.state["clock"] + k * win)
        if AUT.cal.date(st["clock"])["part"] in AUT.AU["night_parts"]:
            continue
        hits += AUT.approach(g.world(st), lambda npc: []) is not None
    n = sum(1 for k in range(60) if AUT.cal.date(g.state["clock"] + k * win)["part"] not in AUT.AU["night_parts"])
    present = len(g.world().present())
    assert 0 < hits < n and hits <= n * (1 - (1 - AUT.AU["approach"]["chance"]) ** present) + 6, (hits, n, present)


def test_the_turn_lets_someone_speak_first_only_when_the_pc_is_not_talking(monkeypatch):
    g = turn.Game.create(":memory:", BRIEF, "in8", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    npc = g.world().present()[0]["id"]
    monkeypatch.setattr(AUT, "approach", lambda w, spoke: {"npc": npc, "kind": "ask"})
    from runtime import mechanics as M
    for verb, speaking, added in (("wait", False, True), ("talk", True, False), ("look", True, False), ("talk", False, False)):
        beats = [M.Beat("b1", "npc", "x", "x", speaker=npc)]
        if speaking:
            beats[0].speech = {"act": "small_talk", "speaker": npc}
        out = M.Outcome(verb, [], beats, "b1", "")
        g.approach(copy.deepcopy(g.state), [], out, 5)
        assert (len(out.beats) == 2) == added, (verb, speaking)


def test_nobody_approaches_while_the_pc_is_talking():
    g = turn.Game.create(":memory:", BRIEF, "in4", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    seq = g.state["seq"]
    for i in range(30):
        g.play(f'"Fine weather for it, number {i}."')
    assert not approaches(g, seq)


def test_someone_cold_toward_the_pc_never_approaches_and_it_is_deterministic():
    g = turn.Game.create(":memory:", BRIEF, "in5", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    w = g.world()
    spoke = lambda npc: []                                     # noqa: E731
    a, b = AUT.approach(w, spoke), AUT.approach(w, spoke)
    assert a == b
    st = copy.deepcopy(g.state)
    for e in st["entities"].values():
        if e.get("type") == "npc":
            st["relationships"][f"{e['id']}|{g.pc}"] = {"affection": 0, "trust": -3, "respect": 0, "fear": 0, "resentment": 3,
                                                        "reasons": {}, "first_seq": None, "last_seq": None, "count": 1}
    for day in range(30):
        st2 = dict(st, clock=st["clock"] + day * 1440)
        assert AUT.approach(g.world(st2), spoke) is None


def test_an_errand_raised_first_is_terms_until_yes():
    """Someone who needs something comes over and asks (seed in3: the stallholder, for bread): the line states the terms,
    nothing binds the PC on that turn, and the PC's yes makes it an errand the PC holds."""
    g = turn.Game.create(":memory:", BRIEF, "in3", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play("go to the market")
    held = lambda: [i for i in g.state.get("open_items", {}).values() if i.get("holder") == g.pc]   # noqa: E731
    for _ in range(48):
        r = g.play("I wait for an hour.")
        need = [e for e in approaches(g) if e["payload"]["topic"] == "approach:need"]
        if need:
            break
    assert need, "no errand was raised in this seed"
    assert not held()
    sc = g.store.recent_scenes(1)[0]
    pl = next(b["speech"] for b in sc["meta"]["contract"]["beats"] if b.get("speech"))
    assert str(pl["offer"]["reward"]) in r.text and re.search(r"\b(?:yes|agree)\b", r.text, re.I)
    g.play("yes")
    assert len(held()) == 1 and held()[0]["counterparty"] == need[0]["payload"]["speaker"]
