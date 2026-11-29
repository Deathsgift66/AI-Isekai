"""Round 5 evaluation tools: analysis metrics, scenario library, live-harness refusal, blinding, agreement statistics.

No network, no key, no model call. Fixtures are hand-written."""
import hashlib
import json
import socket
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.narration_eval import analysis as A  # noqa: E402
from benchmarks.narration_eval import live_harness as LH  # noqa: E402
from benchmarks.narration_eval import run_offline as RO  # noqa: E402

sys.path.insert(0, str(REPO / "benchmarks" / "narration_eval" / "rubrics"))
import agreement as AG  # noqa: E402


def turns_from(texts, speaker=None):
    """One turn per text: narration only, or one line of speech by `speaker`."""
    out = []
    for i, t in enumerate(texts):
        tr = A.Turn(i + 1, "look around", scene_type="social")
        if speaker:
            tr.speech.append((speaker, t))
        else:
            tr.narration.append(t)
        out.append(tr)
    return out


REPETITIVE = ["The innkeeper rubs his jaw and says nothing. A heavy silence fills the room. He looks at you for a long moment."] * 24
VARIED = [
    "Rain has got into the thatch again; a bucket by the stairs ticks.",
    "The innkeeper counts coins into a dish, loses count, starts over.",
    "Somebody has left a boot by the fire. It steams.",
    "The porter drags a barrel across the yard and swears at the cobbles.",
    "A child runs through the common room with a loaf under one arm. Nobody stops her.",
    "The ale is thin today. The innkeeper says so himself.",
    "Two carters argue over a wheel and then, just as suddenly, over a dog.",
    "Smoke sits low. You can taste the wet wool of the men by the door.",
    "The shutters bang once. The innkeeper does not look up.",
    "Starne lifts the latch with a hip, hands full of kindling, and nods you in.",
    "Cold porridge in a bowl nobody claims. A spoon stands in it.",
    "The stairs creak under someone heavy; the talk by the hearth drops, then comes back louder.",
    "It is market day, so the inn is empty, and the quiet is almost rude.",
    "A dog sleeps across the doorway and everyone steps over it.",
    "Wax drips onto the window ledge. The innkeeper scrapes it off with a thumbnail.",
    "He pours. He pours too much. You pay for it anyway.",
    "Nobody is singing, which is how you know it is Tuesday.",
    "The ferryman's coat hangs by the door, still dripping, though no one has seen him all day.",
    "Somebody's cough carries up from the cellar.",
    "At the corner table a woman is mending a net and does not raise her eyes.",
    "The fire pops, throws an ember, and the porter stamps it out.",
    "A pot boils over in the kitchen. A voice you do not know curses it.",
    "The innkeeper hums three notes of something and stops, embarrassed.",
    "You can see your breath by the window.",
]

TERSE = ["Two coins.", "Not today.", "Ask the smith.", "Bread's a penny.", "Door's open.", "Mind the step.", "Third shelf.", "No.",
         "Back by noon.", "Leave it there."]
WORDY = ["I would be most grateful if you could consider the matter carefully before deciding anything at all.",
         "It is, I believe, a question that deserves a considered answer rather than a hasty one.",
         "Perhaps you might allow me a moment to gather my thoughts on the subject.",
         "Surely a reasonable person would understand the difficulty of our present circumstances.",
         "I fear that the situation is rather more complicated than it might appear to a stranger.",
         "Naturally I should be delighted to assist, provided the necessary arrangements can be made.",
         "One must always remember that appearances can be deceiving in these troubled times.",
         "If I may say so, the proper course would be to wait and see what develops.",
         "Indeed, there are several considerations that ought to be weighed with great care.",
         "I hope you will forgive me for saying that the matter is not as simple as you suppose."]


def two_speakers(a_lines, b_lines):
    out = []
    for i, (a, b) in enumerate(zip(a_lines, b_lines)):
        t = A.Turn(i + 1, "talk", scene_type="social")
        t.speech += [("NPC-A", a), ("NPC-B", b)]
        out.append(t)
    return out


# ----------------------------------------------------------------------------- repetition


def test_repetitive_vs_varied_repetition_metrics_separate():
    rep = A.repetition(turns_from(REPETITIVE))
    var = A.repetition(turns_from(VARIED))
    assert rep["window_repeated_ngram_mean"] > 0.9
    assert var["window_repeated_ngram_mean"] < 0.15
    assert rep["duplicate_sentence_share"] > 0.9 and var["duplicate_sentence_share"] == 0
    assert rep["campaign_repeated_ngram_share"] > var["campaign_repeated_ngram_share"] + 0.5
    assert rep["opener_top_share"] > var["opener_top_share"]


def test_gesture_loop_found_without_phrase_list():
    same = turns_from(["Starne rubs his jaw and waits."] * 8)
    mixed = turns_from(["Starne rubs his jaw.", "Starne folds her arms.", "Starne wipes the hands on an apron.",
                        "Starne shrugs one shoulder.", "Starne taps the table with a finger.", "Starne lifts her chin.",
                        "Starne scratches his beard.", "Starne cracks his knuckles."])
    r_same, r_mixed = A.repetition(same), A.repetition(mixed)
    assert r_same["gesture_count"] >= 8 and r_same["gesture_distinct_ratio"] <= 0.2
    assert r_mixed["gesture_distinct_ratio"] > 0.8
    assert r_same["gesture_window_repeat_mean"] > r_mixed["gesture_window_repeat_mean"]


NOUNS = "lamp jug sack rope bowl plank hook stool barrel cloth anvil basket wheel candle saddle kettle ladder spade trowel lantern".split()


def test_window_repeat_only_counts_recent_turns():
    texts = ["The river runs brown under the old bridge today."] + [f"The {w} sits on the {x} near the {y}." for w, x, y in zip(NOUNS, NOUNS[1:] + NOUNS[:1], NOUNS[2:] + NOUNS[:2])] \
        + ["The river runs brown under the old bridge today."]
    near = A.repetition(turns_from(texts), window=3)
    far = A.repetition(turns_from(texts), window=30)
    assert far["window_repeated_ngram_max"] == 1.0 and near["window_repeated_ngram_max"] < 1.0


# ----------------------------------------------------------------------------- voices


def test_two_different_voices_are_separable_and_identical_are_not():
    different = A.voices(two_speakers(TERSE, WORDY))
    identical = A.voices(two_speakers(WORDY, WORDY))                       # the same lines for both speakers
    # R6F (CRED-13): the default minimum is now 10 lines per speaker; this 5-line sample asks for the old 4 explicitly
    same_pool = A.voices(two_speakers(WORDY[::2], WORDY[1::2]), min_lines=4)   # two speakers drawn from one voice
    assert different["speakers_analysed"] == identical["speakers_analysed"] == same_pool["speakers_analysed"] == 2
    assert different["separability"] == 1.0
    assert identical["separability"] == 0.0 and same_pool["separability"] <= 0.25
    assert different["separability"] > same_pool["separability"] + 0.5
    st = different["styles"]
    assert st["NPC-A"]["mean_sentence_words"] < st["NPC-B"]["mean_sentence_words"]
    flags = {f["flag"] for f in A.analyse(two_speakers(WORDY, WORDY))["flags"]}
    assert "voices_merge" in flags
    assert "voices_merge" not in {f["flag"] for f in A.analyse(two_speakers(TERSE, WORDY))["flags"]}



def test_voices_needs_two_speakers():
    t = A.voices(turns_from(TERSE, speaker="NPC-A"))
    assert t["separability"] is None and "note" in t


# ----------------------------------------------------------------------------- rhythm, ratio, length


def test_rhythm_flat_vs_varied():
    flat = turns_from(["He sat down at the table. She poured a cup of tea. They ate the bread in silence. The fire burned low."] * 5)
    varied = turns_from(["He sat. Nobody had asked him to, and nobody asked him to leave, which at that hour in that house was as near to welcome as it got."] * 5)
    f, v = A.rhythm(flat), A.rhythm(varied)
    assert f["adjacent_similar_length_share"] > 0.5 > v["adjacent_similar_length_share"]
    assert v["coefficient_of_variation"] > f["coefficient_of_variation"]


def test_dialogue_ratio_and_length_by_scene_type():
    t1 = A.Turn(1, "x", narration=["One two three four."], speech=[("N", "a b c d")], scene_type="social")
    t2 = A.Turn(2, "y", narration=["One two three four five six seven eight."], scene_type="exploration")
    d = A.dialogue_ratio([t1, t2])
    assert d["dialogue_words"] == 4 and d["narration_words"] == 12 and d["dialogue_share"] == 0.25
    assert d["by_scene_type"] == {"exploration": 0.0, "social": 0.5}
    ln = A.lengths([t1, t2])
    assert set(ln["by_scene_type"]) == {"exploration", "social"} and ln["by_scene_type"]["social"]["p50"] == 8.0


# ----------------------------------------------------------------------------- AI-prose patterns


def test_told_versus_shown_and_closing_question():
    told = turns_from(["She felt a deep sorrow. He was angry. A wave of relief washed over her. The silence hung between them, heavy with unspoken tension."])
    shown = turns_from(["She folds her arms along the old creases. He sets his jaw. The porter rubs his neck."])
    at, ash = A.ai_patterns(told), A.ai_patterns(shown)
    assert at["emotion_labelled_per_1k_narration_words"] > 50 and ash["emotion_labelled_per_1k_narration_words"] == 0
    assert at["abstraction_per_1k_narration_words"] > ash["abstraction_per_1k_narration_words"]
    assert ash["shown_behaviour_per_1k_narration_words"] > 0
    q = A.ai_patterns(turns_from(["The innkeeper waits. What will you do?", "He nods. Will you stay the night?", "The fire pops."]))
    assert abs(q["closing_question_rate_narration"] - 2 / 3) < 0.01


def test_tricolon_simile_and_contrast_densities_with_examples():
    s = turns_from(["The room was cold, dark, and silent. It was not just quiet but watchful. "
                    "She moved like a cat, like a shadow, as if the floor were glass."])
    a = A.ai_patterns(s)
    assert a["tricolon_per_100_narration_sentences"] > 0
    assert a["stacked_simile_sentences_per_100"] > 0
    assert a["negation_contrast_per_1k_narration_words"] > 0
    assert a["examples"]["tricolon"] and a["examples"]["stacked_simile"]      # context for a human, not a verdict


def test_plain_short_prose_is_not_flagged():
    rep = A.analyse(turns_from(["Bread is a penny.", "The door sticks.", "Rain. Then more rain.", "He shrugs and goes back to the fire."] * 3))
    assert not [f for f in rep["flags"] if f["flag"] in ("told_not_shown", "closing_questions")]


def test_template_share_and_name_use():
    ts = [A.Turn(i, "x", narration=["Nobody answers."], path="template") for i in range(3)] + \
         [A.Turn(9, "y", narration=["Starne Stackwick lifts the latch. Starne Stackwick nods. Later Metrel waits."], path="model")]
    t = A.template_share(ts)
    assert t["template_share"] == 0.75 and t["identical_turn_text_share"] == 0.75
    n = A.name_use(ts)
    assert n["full_name_repeats_after_first"] == 0 or n["mentions"] > 0           # heuristic: sentence-initial words are skipped
    g = A.name_use(ts, names=["Starne"])
    assert g["mentions"] == 2


# ----------------------------------------------------------------------------- whole pipeline


def test_analyse_is_deterministic_and_markdown_renders():
    turns = turns_from(VARIED)
    a, b = A.analyse(turns), A.analyse(turns_from(VARIED))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    md = A.to_markdown(a)
    assert "Repetition" in md and "Voices" in md and "Flags:" in md
    assert A.analyse(turns_from(REPETITIVE))["flags"] and "window_repetition" in {f["flag"] for f in A.analyse(turns_from(REPETITIVE))["flags"]}


def test_load_jsonl_splits_quotes_and_speakers(tmp_path):
    p = tmp_path / "t.jsonl"
    rows = [{"turn": 1, "player_input": "hi", "prose": 'The smith looks up. "Not today," he says.'},
            {"turn": 2, "player_input": "hi", "prose": '"Two coins."', "npc_id": "NPC-1"},
            {"turn": 2, "player_input": "hi", "prose": "He waits.", "scene_type": "social"}]
    p.write_text("".join(json.dumps(r) + "\n" for r in rows))
    ts = A.load_jsonl(p)
    assert [t.turn for t in ts] == [1, 2]
    assert ts[0].speech == [(None, "Not today,")] and "smith" in ts[0].narration[0]
    assert ts[1].speech == [("NPC-1", "Two coins.")] and ts[1].narration == ["He waits."]


def test_cli_writes_json_and_markdown(tmp_path):
    p = tmp_path / "t.jsonl"
    p.write_text("".join(json.dumps({"turn": i, "player_input": "x", "prose": t}) + "\n" for i, t in enumerate(VARIED)))
    assert A.main([str(p), "--json", str(tmp_path / "r.json"), "--md", str(tmp_path / "r.md")]) == 0
    r = json.loads((tmp_path / "r.json").read_text())
    assert r["turns"] == len(VARIED) and (tmp_path / "r.md").read_text().startswith("# Narrative analysis")
    assert A.compare(r, A.analyse(turns_from(REPETITIVE)))        # a regression table can be produced


def test_campaign_db_is_read_only_and_matches_transcript(tmp_path):
    RO._patch_clock()
    try:
        res = RO.play({"id": "T", "brief": "runtime/tests/fixtures/brief_example.yaml", "seed": "r5inv", "state_checks": ["no_crash"]},
                      "", ["look around", 'ask the innkeeper "what is your name?"', "wait for an hour"], tmp_path)
    finally:
        RO._restore_clock()
    db = Path(res["db"])
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    from_db = A.load_db(db)
    after = hashlib.sha256(db.read_bytes()).hexdigest()
    assert before == after and len(from_db) == 3
    assert res["checks"]["no_crash"] == "pass"
    from_tr = A.load_jsonl(res["transcript"])
    assert [t.turn for t in from_db] == [t.turn for t in from_tr]
    assert any(t.speech for t in from_db)
    # the PC's own action line is player-side and must not count as narrator prose
    assert not any("You ask the innkeeper" in p for t in from_db for p in t.narration)


# ----------------------------------------------------------------------------- scenario library


def test_scenario_library_is_complete_and_well_formed():
    sc = RO.load_scenarios(None)
    ids = [s["id"] for s in sc]
    assert len(ids) == len(set(ids))
    adversarial = [s for s in sc if s["id"].startswith("S")]
    tests = [s for s in sc if s["id"].startswith("T")]
    assert len(adversarial) == 30 and sorted(s["id"][1:] for s in tests) == list("ABCDEFGHIJ")
    for s in adversarial:
        assert s["inputs"] and s["expected"]["must"] and s["expected"]["must_not"] and s["metrics"] and s["tests"]
        assert set(s["evidence"]) == {"mechanical", "model", "human"}
        # R6F (CRED-01): the old line compared two fields of one JSON file. A scenario now proves its world with preconditions that
        # run against authoritative state (test_round6_f_harness.py), or says why it cannot (blocked), or is a declared smoke run.
        assert "precondition_met_offline" not in s["archetype"]
        assert s.get("preconditions") or s.get("blocked") or s["archetype"]["needs_fixture"], s["id"]
    for t in tests:
        assert t["phases"] and t["evaluation_questions"] and t["metrics"]
    known = {"repetition", "voices", "rhythm", "dialogue_ratio", "length", "ai_patterns", "template", "names"}
    assert all(set(s["metrics"]) <= known for s in sc)


def test_offline_run_of_a_scenario_produces_a_transcript(tmp_path):
    RO._patch_clock()
    try:
        sc = RO.load_scenarios("S05")[0]
        (label, inputs), = RO.runs_of(sc)
        res = RO.play(sc, label, inputs, tmp_path)
    finally:
        RO._restore_clock()
    assert res["turns_recorded"] >= len(inputs) - 1 and not any(str(v).startswith("FAIL") for v in res["checks"].values())
    assert A.analyse(A.load_jsonl(res["transcript"]))["turns"] == res["turns_recorded"]


# ----------------------------------------------------------------------------- live harness refusal


class _NoNetwork:
    def __enter__(self):
        self._orig = socket.socket.connect

        def boom(*a, **k):
            raise AssertionError("network connection attempted")
        socket.socket.connect = boom

    def __exit__(self, *exc):
        socket.socket.connect = self._orig


def test_live_refused_without_both_flags(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv(LH.KEY_ENV, raising=False)
    monkeypatch.setattr(LH, "_make_live_provider", lambda: pytest.fail("a live provider must never be built"))
    monkeypatch.setattr(LH, "assemble", lambda *a, **k: pytest.fail("nothing may run when refused"))
    for argv in (["--live"], ["--i-have-approval"], ["--live", "--i-have-approval"]):
        assert LH.main(argv + ["--out", str(tmp_path)]) == LH.REFUSAL_EXIT
    err = capsys.readouterr().err
    assert "needs --i-have-approval" in err and "not set" in err
    assert not (tmp_path / "dry_run_report.json").exists()


def test_live_check_requires_all_three_conditions():
    env_key = {LH.KEY_ENV: "x"}
    assert LH.check_live_authorization(False, False, {})[0] is False
    assert LH.check_live_authorization(True, False, env_key)[0] is False
    assert LH.check_live_authorization(False, True, env_key)[0] is False
    assert LH.check_live_authorization(True, True, {})[0] is False
    assert LH.check_live_authorization(True, True, env_key)[0] is True
    with pytest.raises(LH.LiveRefused):
        LH.require_live(True, False, env_key)
    with pytest.raises(LH.LiveRefused):
        LH.run_live(None, Path("/nonexistent"), "x", 1, 1.0, live=True, approval=False, env=env_key)


def test_dry_run_is_default_makes_no_network_call_and_prices(tmp_path, monkeypatch):
    monkeypatch.delenv(LH.KEY_ENV, raising=False)
    with _NoNetwork():
        assert LH.main(["--scenarios", "S01,TH", "--out", str(tmp_path)]) == 0
    rep = json.loads((tmp_path / "dry_run_report.json").read_text())
    assert rep["mode"] == "dry-run" and rep["network_calls"] == 0
    assert rep["requests_per_sample"] > 0 and rep["estimate_usd_one_sample"] > 0
    assert rep["estimate_usd_with_margin"] >= rep["estimate_usd_one_sample"]
    assert all(r["input_tokens"] > r["cached_prefix_tokens"] > 0 for r in rep["rows"])


# ----------------------------------------------------------------------------- blinding


def _records():
    out = []
    for src, text in (("baseline", "Rain on the thatch. The innkeeper counts coins."), ("revised", "He pours. He pours too much.")):
        for scn in ("S01", "S02"):
            for turn in range(1, 7):
                out.append({"source": src, "scenario": scn, "turn": turn, "player_input": "look around",
                            "prose": f"{text} {turn} NPC-000001"})
    return out


def test_blind_package_hides_source_and_is_reproducible(tmp_path):
    a = LH.build_blind_package(_records(), tmp_path / "a", seed="s")
    b = LH.build_blind_package(_records(), tmp_path / "b", seed="s")
    c = LH.build_blind_package(_records(), tmp_path / "c", seed="other")
    assert a["key_sha256"] == b["key_sha256"] != c["key_sha256"]
    packet = (tmp_path / "a" / "blinded_samples.jsonl").read_text()
    assert "baseline" not in packet and "revised" not in packet and "S01" not in packet and "NPC-000001" not in packet
    rows = [json.loads(x) for x in packet.splitlines()]
    key = json.loads((tmp_path / "a" / "SEALED_key.json").read_text())
    assert len(rows) == len(key) == 8 and {r["id"] for r in rows} == set(key)
    assert {v["source"] for v in key.values()} == {"baseline", "revised"}
    order = [key[r["id"]]["source"] for r in rows]
    assert order != sorted(order)                                       # shuffled, not grouped
    assert hashlib.sha256((tmp_path / "a" / "SEALED_key.json").read_bytes()).hexdigest() == a["key_sha256"]


# ----------------------------------------------------------------------------- agreement


def test_krippendorff_alpha_matches_published_example():
    n = None
    a = [1, 2, 3, 3, 2, 1, 4, 1, 2, n, n, n]
    b = [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, n, 3]
    c = [n, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, n]
    d = [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, n]
    units = [[x for x in col if x is not None] for col in zip(a, b, c, d)]
    assert AG.krippendorff_alpha(units, "nominal") == pytest.approx(0.743, abs=0.001)
    assert AG.krippendorff_alpha(units, "ordinal") == pytest.approx(0.815, abs=0.001)
    assert AG.krippendorff_alpha(units, "interval") == pytest.approx(0.849, abs=0.001)


def test_alpha_extremes():
    perfect = [[1, 1], [2, 2], [3, 3], [4, 4], [5, 5]]
    assert AG.krippendorff_alpha(perfect, "ordinal") == pytest.approx(1.0)
    opposed = [[1, 5], [5, 1], [1, 5], [5, 1]]
    assert AG.krippendorff_alpha(opposed, "interval") < 0
    assert AG.krippendorff_alpha([[3, 3], [3, 3]], "ordinal") is None       # no variation: alpha is undefined


def test_wilson_and_binomial_known_values():
    lo, hi = AG.wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=0.001)
    lo, hi = AG.wilson(50, 100)
    assert (lo, hi) == (pytest.approx(0.404, abs=0.001), pytest.approx(0.596, abs=0.001))
    assert AG.binom_two_sided(5, 10) == pytest.approx(1.0)
    assert AG.binom_two_sided(0, 10) == pytest.approx(2 / 1024)
    assert AG.required_n_for_proportion(0.10) == 97


def test_analyse_ratings_reports_reliability_and_disagreements():
    ratings = []
    scores = {"i1": (5, 5, 4), "i2": (2, 2, 2), "i3": (3, 3, 4), "i4": (1, 1, 1), "i5": (4, 5, 4), "i6": (2, 5, 3)}
    for item, ss in scores.items():
        for r, s in zip(("r1", "r2", "r3"), ss):
            ratings.append({"item": item, "rater": r, "dimension": "dialogue", "score": s})
    out = AG.analyse_ratings(ratings)["dimensions"]["dialogue"]
    assert out["items"] == 6 and out["ratings"] == 18 and out["alpha"] > 0.7
    assert out["persistent_disagreement_items"] == ["i6"]
    assert out["share_4_or_5_wilson95"][0] < out["share_rated_4_or_5"] < out["share_4_or_5_wilson95"][1]
