"""Phase 50, idea 4 of the film research: cut rhythm, a bounded jitter against runs of same-length scenes
(docs/systems/50_scene_craft.md)."""
import statistics

import pytest

from runtime import narration as N, pacing as PC, scenecraft as SC
from runtime.tests.scenecraft_util import event_digest, new_game, scenes, soak, switches


@pytest.fixture(autouse=True)
def _strict(monkeypatch):
    monkeypatch.setattr(SC, "STRICT", True)


def scene(words, lane="express", target=None):
    return {"lane": lane, "words": words, "word_target": target or words}


def pace(target, mode="normal"):
    return PC.PacePlan("exploration", mode, target, False, False, 0, "balanced")


CF = SC.CFG["rhythm"]
FLOOR = N.NR["word_target"]["floor_words"]


def test_a_run_of_same_length_scenes_moves_the_next_target_out_of_the_band_and_inside_the_pacing_limits():
    ceiling = N.NR["lanes"]["express"]["ceiling_words"]
    for key in ("k1", "k2", "k3", "k4", "k5", "k6"):
        recent = [scene(70), scene(72), scene(68), scene(71)]
        new = SC.cut_rhythm(pace(70), recent, "express", key)
        assert FLOOR <= new <= ceiling
        assert abs(new - 70) / 70 >= CF["same_band"]                 # a real change, not noise inside the band


def test_varied_lengths_are_left_alone():
    assert SC.cut_rhythm(pace(70), [scene(40), scene(90), scene(55), scene(120)], "express", "k") == 70
    assert SC.cut_rhythm(pace(70), [scene(70)], "express", "k") == 70           # too short a history to be a run


def test_reflex_scenes_and_the_compress_mode_are_not_jittered():
    run = [scene(70)] * 5
    assert SC.cut_rhythm(pace(35, "compress"), run, "express", "k") == 35
    assert SC.cut_rhythm(pace(30), run, "reflex", "k") == 30
    assert SC.cut_rhythm(pace(70), [scene(30, "reflex")] * 5, "express", "k") == 70      # reflex scenes do not make a run


def test_a_weighty_moment_only_lengthens_and_an_aftermath_only_shortens():
    run = [scene(100)] * 4
    for key in ("a", "b", "c", "d", "e", "f", "g", "h"):
        assert SC.cut_rhythm(pace(100, "linger"), run, "express", key) >= 100
        assert SC.cut_rhythm(pace(100, "aftermath"), run, "express", key) <= 100


def test_deterministic():
    run = [scene(70)] * 4
    assert SC.cut_rhythm(pace(70), run, "express", "same") == SC.cut_rhythm(pace(70), run, "express", "same")


def test_the_players_length_setting_still_multiplies_the_jittered_target():
    g = new_game("rh1")
    g.play("go to the market")
    c = N.NarrationContract(**g.store.get_meta("last_contract")["contract"])
    base = c.word_target
    from runtime import presentation as PRES
    for style in ({}, {"length": "short"}, {"length": "long"}):
        c.style = style
        assert N.target_for(c) == max(1, round(base * PRES.length_mult(style)))


def test_over_a_soak_runs_of_same_length_targets_get_shorter_and_stay_in_the_band():
    ceiling = N.NR["lanes"]["express"]["ceiling_words"]

    def longest_run(seq):
        best = cur = 1
        for a, b in zip(seq, seq[1:]):
            cur = cur + 1 if abs(b - a) / max(a, 1) < CF["same_band"] else 1
            best = max(best, cur)
        return best

    out = {}
    for on in (False, True):
        runs, spreads = [], []
        for seed in ("rha", "rhb", "rhc"):
            g, _ = soak(seed, 100, rhythm=on)
            seq = [m["word_target"] for _t, _x, m in scenes(g) if m.get("lane") == "express"]
            assert all(FLOOR <= w <= ceiling * PC.PC_["linger_scale"] * 2 for w in seq)
            runs.append(longest_run(seq))
            spreads.append(statistics.pstdev(seq) / statistics.mean(seq))
        out[on] = (max(runs), statistics.mean(spreads))
    assert out[True][0] <= out[False][0]
    assert out[True][1] >= out[False][1] * 0.98          # the spread of lengths does not shrink


def test_canon_is_untouched_event_logs_identical_on_and_off():
    g1, _ = soak("rhc2", 60, rhythm=True)
    g2, _ = soak("rhc2", 60, rhythm=False)
    assert event_digest(g1) == event_digest(g2)


def test_switch_off_leaves_the_target_alone():
    with switches(rhythm=False):
        assert SC.cut_rhythm(pace(70), [scene(70)] * 5, "express", "k") == 70


def test_a_target_already_out_of_the_run_is_left_alone():
    """Found when baking changed a soak world (2026-11-23): after three scenes of 29 words, a scene whose own target was
    153 was cut to 19, because the nudge was taken from the run's length, not the scene's. The rule moves a target that
    would continue the run; one already outside the band breaks the run by itself and keeps its length."""
    run = [scene(29)] * 4
    for key in ("a", "b", "c", "d", "e", "f", "g", "h"):
        assert SC.cut_rhythm(pace(153), run, "express", key) == 153
        assert SC.cut_rhythm(pace(12), run, "express", key) == 12
        assert SC.cut_rhythm(pace(30), run, "express", key) != 30      # inside the band: still nudged out of the run
