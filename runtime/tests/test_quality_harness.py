"""The gameplay-quality harness (benchmarks/quality/): the harness itself is correct, deterministic, and a small non-regression
guard holds on three proxies.

Metric tests use crafted sessions whose answers are worked out by hand here, never taken from the code under test. A proxy can
fail a build; it cannot pass quality (docs/proposals/gameplay_quality_v1.md). All numbers the guard reads are offline-narrator
proxies. No network, no key, no model call."""
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmarks.quality import metrics as MX  # noqa: E402
from benchmarks.quality import players as PL  # noqa: E402
from benchmarks.quality import run_quality as RQ  # noqa: E402
from runtime import turn as TURN  # noqa: E402

REAL_CONFIRM_DEFAULT = TURN.CONFIRM_RISKY_DEFAULT      # the conftest switches the risk gate off for older suites; the harness plays it on

ENT = {"PC-1": {"name": "Ren", "type": "pc"},
       "NPC-1": {"name": "Arn Tolly", "short": "Arn", "role": "smith", "type": "npc"},
       "NPC-2": {"name": "Bea Marsh", "short": "Bea", "role": "gate warden", "type": "npc"},
       "NPC-3": {"name": "Cal Wren", "short": "Cal", "role": "innkeeper", "type": "npc"}}


def ev(kind, parts=(), code=None, causes=(), loc=None, summary="", **extra):
    return dict({"seq": 0, "kind": kind, "code": code, "causes": list(causes), "t_start": 0, "loc": loc,
                 "participants": [list(p) for p in parts], "summary": summary}, **extra)


def tn(i, inp="look around", segs=(), events=(), c0=0, c1=None, **kw):
    c1 = c0 if c1 is None else c1
    t = {"i": i, "input": inp, "tag": "x", "novel": False, "result": "turn", "path": "model", "lane": "express", "scene_type": "exploration",
         "verb": "look", "family": "", "day0": c0 // 1440, "day1": c1 // 1440, "clock0": c0, "clock1": c1, "pc_loc": "LOC-1",
         "confirmed": False, "refused": False, "beats": [], "segments": [{"kind": k, "speaker": s, "text": x} for k, s, x in segs],
         "events": list(events), "memory": {"speaker": [], "narrator": []}}
    t.update(kw)
    return t


def sess(*turns, ents=None):
    return {"seed": "t", "style": "x", "pc": "PC-1", "entities": ents or ENT, "turns": list(turns)}


def narr(text):
    return ("narration", None, text)


def say(npc, text):
    return ("speech", npc, text)


PC_SAYS = [("PC-1", "actor"), ("NPC-1", "target")]


# ----------------------------------------------------------------------------- statistics

def test_wilson_matches_published_intervals():
    lo, hi = MX.wilson(0, 10)
    assert lo == 0.0 and hi == pytest.approx(0.2775, abs=1e-3)
    lo, hi = MX.wilson(5, 10)
    assert (lo, hi) == (pytest.approx(0.2366, abs=1e-3), pytest.approx(0.7634, abs=1e-3))
    assert MX.wilson(0, 0) is None and MX.rate(0, 0)["rate"] is None


# ----------------------------------------------------------------------------- repetition

def test_template_reuse_masks_names_and_roles():
    # "The smith looks up." and "The gate warden looks up." are one template; the third line is new.
    s = sess(tn(0, segs=[narr("The smith looks up.")]), tn(1, segs=[narr("The gate warden looks up.")]), tn(2, segs=[narr("Rain falls on the cart.")]))
    r = MX.repetition(s)
    assert r["template_reuse"]["k"] == 1 and r["template_reuse"]["n"] == 3
    assert r["distinct_template_ratio"] == pytest.approx(2 / 3, abs=1e-3)


def test_repetition_negative_control_distinct_text_scores_zero():
    s = sess(tn(0, segs=[narr("A cold wind pushes the shutters open")]), tn(1, segs=[narr("Somewhere a dog barks twice then stops")]),
             tn(2, segs=[narr("Smoke curls from the chimney of the mill")]))
    r = MX.repetition(s)
    assert r["ngram_reuse_share"] == 0 and r["template_reuse"]["k"] == 0 and r["identical_turn_share"] == 0


def test_ngram_reuse_counts_a_looped_turn():
    # six tokens give three 4-grams; the second turn repeats all three: 3 repeated of 6.
    s = sess(tn(0, segs=[narr("you walk to the market now")]), tn(1, segs=[narr("you walk to the market now")]))
    assert MX.repetition(s)["ngram_reuse_share"] == pytest.approx(0.5)
    assert MX.repetition(s)["identical_turn_share"] == pytest.approx(0.5)


def test_cross_npc_shared_lines():
    s = sess(tn(0, segs=[say("NPC-1", "Mm. Could be.")]), tn(1, segs=[say("NPC-2", "Mm. Could be.")]), tn(2, segs=[say("NPC-1", "Not today.")]))
    r = MX.repetition(s)["cross_npc_shared_line_share"]
    assert (r["k"], r["n"]) == (2, 3)
    own = sess(tn(0, segs=[say("NPC-1", "Mm. Could be.")]), tn(1, segs=[say("NPC-1", "Mm. Could be.")]))   # same NPC repeating itself is not cross-NPC
    assert MX.repetition(own)["cross_npc_shared_line_share"]["k"] == 0


# ----------------------------------------------------------------------------- voices

# A voice is a set of recurring habits: the smith's lines keep returning to "aye" and "iron", the warden's to "papers" and "dusk".
LINES_A = ["Aye, the iron rings true.", "Aye, mind the hot iron.", "Iron wants patience, aye.", "Aye, bring good coal for the iron.",
           "Quench the iron slowly, aye.", "Aye, that iron is ready."]
LINES_B = ["Papers, travellers, papers before dusk.", "The gate shuts at dusk, papers ready.", "Papers first, then dusk toll.",
           "State your papers at the arch before dusk.", "No papers, no passage past dusk.", "Dusk toll is two coppers, papers too."]


def _voice_session(a, b):
    turns, i = [], 0
    for x, y in zip(a, b):
        turns.append(tn(i, segs=[say("NPC-1", x)])); i += 1
        turns.append(tn(i, segs=[say("NPC-2", y)])); i += 1
    return sess(*turns)


def test_voices_distinct_vocab_has_positive_gap_and_identical_voices_have_none():
    distinct = MX.voices(_voice_session(LINES_A, LINES_B))
    same = MX.voices(_voice_session(LINES_A, LINES_A))      # two NPCs speaking the very same lines: indistinguishable by construction
    assert distinct["npcs_eligible"] == 2 and distinct["voice_gap"] > 0.15
    assert same["voice_gap"] == pytest.approx(0.0, abs=1e-9)
    assert distinct["voice_gap"] > same["voice_gap"] + 0.15


def test_voices_report_none_not_zero_when_too_few_lines():
    r = MX.voices(sess(tn(0, segs=[say("NPC-1", "Hello there.")]), tn(1, segs=[say("NPC-2", "Hmm.")])))
    assert r["npcs_eligible"] == 0 and r["voice_gap"] is None and r["voice_ratio"] is None


# ----------------------------------------------------------------------------- initiative

def test_initiative_separates_spontaneous_from_reactive_and_excludes_replies_and_routine():
    day = 1440
    s = sess(
        tn(0, "wait", events=[ev("agenda", [("NPC-1", "actor")]), ev("economy", [("NPC-3", "actor")])], c0=480, c1=480 + day),
        tn(1, "say hi", verb="talk", events=[ev("utterance", PC_SAYS), ev("utterance", [("NPC-1", "actor"), ("PC-1", "target")]),
                                           ev("tell", [("NPC-1", "actor"), ("NPC-2", "target")])], c0=480 + day, c1=480 + 2 * day),
    )
    r = MX.initiative(s)
    assert r["elapsed_days"] == pytest.approx(2.0)
    assert r["initiated_events"] == 2                         # the agenda and the tell; replies and economy excluded
    assert r["spontaneous_per_day"] == pytest.approx(0.5)     # only the agenda happened while the player was not acting
    assert r["initiated_per_day"] == pytest.approx(1.0)
    assert r["routine_trade_per_day"] == pytest.approx(0.5)
    assert r["unprompted_npc_speech"]["k"] == 0 and r["unprompted_npc_speech"]["n"] == 1


def test_initiative_counts_an_npc_speaking_with_no_player_action():
    s = sess(tn(0, "wait", events=[ev("utterance", [("NPC-1", "actor"), ("PC-1", "target")])], c0=0, c1=60))
    assert MX.initiative(s)["unprompted_npc_speech"]["k"] == 1


def test_initiative_in_scene_uses_event_location():
    s = sess(tn(0, "wait", pc_loc="LOC-9", events=[ev("agenda", [("NPC-1", "actor")], loc="LOC-9"), ev("agenda", [("NPC-2", "actor")], loc="LOC-3")], c0=0, c1=60))
    assert MX.initiative(s)["initiated_in_pc_scene"]["k"] == 1


# ----------------------------------------------------------------------------- consequences

def test_consequence_state_link_by_cause_and_time_to_first_reference():
    s = sess(
        tn(0, "say hi to the smith", verb="talk", events=[ev("utterance", PC_SAYS, code="§a"), ev("relate", [("NPC-1", "actor"), ("PC-1", "target")])], c0=0, c1=10),
        tn(1, "look", c0=10, c1=10),
        tn(2, "wait", events=[ev("tell", [("NPC-1", "actor"), ("NPC-2", "target")], causes=["§a"])], c0=10, c1=100),
    )
    r = MX.consequences(s)
    assert r["acts"] == 1
    assert r["immediate_effect"]["k"] == 1                     # the relate in the same turn
    assert r["later_state_effect"]["k"] == 1 and r["any_later_effect"]["k"] == 1
    assert r["median_turns_to_first_reference"] == 2 and r["median_minutes_to_first_reference"] == 90


def test_consequence_causal_link_counts_without_a_shared_participant():
    act = tn(0, "say hi", verb="talk", events=[ev("utterance", PC_SAYS, code="§a")], c0=0, c1=5)
    linked = tn(1, "wait", events=[ev("sentence", [("FAC-1", "actor")], causes=["§a"])], c0=5, c1=60)
    unlinked = tn(1, "wait", events=[ev("sentence", [("FAC-1", "actor")])], c0=5, c1=60)         # same event, no causal link, nobody shared
    assert MX.consequences(sess(act, linked))["later_state_effect"]["k"] == 1
    assert MX.consequences(sess(act, unlinked))["later_state_effect"]["k"] == 0


def test_consequence_negative_control_nothing_follows():
    s = sess(tn(0, "I pick the lock", verb="attempt", events=[ev("roll", [("PC-1", "actor")])], c0=0, c1=5), tn(1, "look"), tn(2, "wait", c0=5, c1=60))
    r = MX.consequences(s)
    assert r["acts"] == 1 and r["any_later_effect"]["k"] == 0 and r["immediate_effect"]["k"] == 0
    assert r["median_turns_to_first_reference"] is None


def test_a_reaction_inside_a_later_act_belongs_to_that_act():
    # act 1 talks to the smith; act 2 talks to the smith again and the smith's trust shifts. That shift is act 2's own reaction.
    s = sess(
        tn(0, "say hi", verb="talk", events=[ev("utterance", PC_SAYS)], c0=0, c1=5),
        tn(1, "say bye", verb="talk", events=[ev("utterance", PC_SAYS), ev("relate", [("NPC-1", "actor"), ("PC-1", "target")])], c0=5, c1=10),
    )
    r = MX.consequences(s)
    assert r["acts"] == 2 and r["any_later_effect"]["k"] == 0 and r["immediate_effect"]["k"] == 1


def test_consequence_prose_reference_needs_shared_content_words():
    act = tn(0, "I pickpocket the smith", verb="attempt", events=[ev("roll", [("PC-1", "actor")])], c0=0, c1=5)
    hit = tn(1, "wait", c0=5, c1=60, memory={"speaker": [], "narrator": ["(earlier today) you pickpocket the smith"]})
    miss = tn(1, "wait", c0=5, c1=60, memory={"speaker": [], "narrator": ["(earlier today) you go to the gate"]})
    assert MX.consequences(sess(act, hit))["later_prose_reference"]["k"] == 1
    assert MX.consequences(sess(act, miss))["later_prose_reference"]["k"] == 0


# ----------------------------------------------------------------------------- memory

def test_memory_offered_surfaced_substantive_and_age():
    moves = tn(0, memory={"speaker": ["(earlier today) you go to South Gate"], "narrator": []})
    steal = tn(1, segs=[narr("You try to steal and get caught, I recall.")],
               memory={"speaker": ["(2 days ago) you try to steal from the gate warden and is caught"], "narrator": []})
    plain = tn(2, segs=[say("NPC-2", "Fair enough.")], memory={"speaker": ["(earlier today) you try to steal from the gate warden and is caught"], "narrator": []})
    none = tn(3)
    r = MX.memory(sess(moves, steal, plain, none))
    assert r["offered_turns"] == 3 and r["offered_per_100_turns"] == 75.0
    assert r["offered_substantive_per_100_turns"] == 50.0      # the movement-only turn is not a memory worth calling back
    assert (r["surfaced"]["k"], r["surfaced"]["n"]) == (1, 3)  # only the 'steal' turn's text carries the memory
    assert (r["old_line_share"]["k"], r["old_line_share"]["n"]) == (1, 3)


# ----------------------------------------------------------------------------- freedom

def test_freedom_classifies_adjudicated_refused_ignored():
    s = sess(
        tn(0, "I climb the wall", novel=True, verb="attempt", events=[ev("roll", [("PC-1", "actor")])]),
        tn(1, "I run away", novel=True, verb="move", refused=True),
        tn(2, "I hum a tune", novel=True, verb="attempt"),
        tn(3, "I fly", novel=True, verb="attempt", events=[ev("attempt", [("PC-1", "actor")])]),
        tn(4, "go to the market", novel=False, verb="move", refused=True),
    )
    r = MX.freedom(s)
    assert r["novel_attempts"] == 4                                   # the non-novel refusal is not counted
    assert (r["adjudicated"]["k"], r["refused"]["k"], r["ignored"]["k"]) == (2, 1, 1)
    assert {e["input"] for e in r["not_adjudicated_examples"]} == {"I run away", "I hum a tune"}


def test_confirm_outcome_comes_from_the_resolved_act():
    assert MX.outcome_of(tn(0, result="clarify", refused=True)) == "refused"
    assert MX.outcome_of(tn(0, confirmed=True, events=[ev("roll", [("PC-1", "actor")])])) == "adjudicated"


# ----------------------------------------------------------------------------- pacing

def test_dead_turn_rule():
    assert MX.is_dead(tn(0, verb="attempt")) is True                       # an action that committed nothing
    assert MX.is_dead(tn(0, verb="look")) is False                         # prose-only by design
    assert MX.is_dead(tn(0, verb="gesture")) is False
    assert MX.is_dead(tn(0, verb="move", refused=True)) is True
    # a refusal or a clarify is dead even when other events happened in the turn or the verb is a prose-only one
    assert MX.is_dead(tn(0, verb="talk", refused=True, events=[ev("utterance", PC_SAYS)])) is True
    assert MX.is_dead(tn(0, verb="look", result="clarify")) is True
    assert MX.is_dead(tn(0, verb="talk", events=[ev("utterance", PC_SAYS)])) is False


def test_pacing_length_distribution_and_near_equal_adjacent():
    w = lambda n: " ".join(["word"] * n)           # noqa: E731
    s = sess(tn(0, segs=[narr(w(4))]), tn(1, segs=[narr(w(8))]), tn(2, segs=[narr(w(9))]), tn(3, segs=[narr(w(12))]))
    r = MX.pacing(s)
    assert r["words_p50"] == pytest.approx(8.5)
    assert (r["near_equal_adjacent_share"]["k"], r["near_equal_adjacent_share"]["n"]) == (1, 3)   # only 8 and 9 are within 20%
    assert r["short_turn_share"]["k"] == 2


# ----------------------------------------------------------------------------- progression

def _prog_session(daily, skills=("athletics",)):
    turns, n = [], 0
    for d, pts in enumerate(daily):
        events = []
        for _ in range(pts):
            events.append(ev("progress", [("PC-1", "actor")], payload={"skill": skills[n % len(skills)], "delta": 1, "rank": 1}))
            n += 1
        turns.append(tn(d, "work", verb="attempt", events=events, c0=d * 1440, c1=d * 1440 + 60))
    return sess(*turns)


def test_progression_plateau_and_negative_control():
    stalled = MX.progression(_prog_session([3, 3, 3, 0, 0, 0]))
    steady = MX.progression(_prog_session([3, 3, 3, 3, 3, 3]))
    assert stalled["plateau"] is True and stalled["longest_gap_days"] == 3
    assert steady["plateau"] is False and steady["points_per_day"] == pytest.approx(3.0)


def test_progression_grind_needs_one_dominant_skill_among_several_and_short_span_is_flagged():
    grind = MX.progression(_prog_session([3, 3, 3], skills=("a", "a", "a", "a", "a", "a", "b", "c", "a")))
    balanced = MX.progression(_prog_session([3, 3, 3], skills=("a", "b", "c")))
    assert grind["grind"] is True and balanced["grind"] is False
    short = MX.progression(_prog_session([3, 3]))
    assert short["span_too_short"] is True and short["plateau"] is None


def test_combat_is_declared_pending_not_zero():
    r = MX.compute(sess(tn(0)))["combat"]
    assert r["status"] == "pending" and "score" not in r


# ----------------------------------------------------------------------------- players and engine determinism

def test_player_is_deterministic_per_seed_and_style_and_rejects_unknown_style():
    v = PL.View(clock=480, present=[{"id": "NPC-1", "role": "smith", "name": "Arn"}],
                places=[{"id": "LOC-2", "name": "Market", "kind": "market", "hours": "always", "access": "public"}], copper=10)
    a = [PL.Player("talker", "s1").next(v) for _ in range(3)]
    b = [PL.Player("talker", "s1").next(v) for _ in range(3)]
    assert a == b
    p1, p2 = PL.Player("talker", "s1"), PL.Player("talker", "s2")
    assert [p1.next(v)[0] for _ in range(8)] != [p2.next(v)[0] for _ in range(8)]      # seed changes the script (negative control)
    with pytest.raises(ValueError):
        PL.Player("pacifist", "s1")


def test_every_style_emits_tagged_inputs():
    v = PL.View(clock=480, present=[{"id": "NPC-1", "role": "smith", "name": "Arn"}], sellers={"smith": ["horseshoe"]},
                places=[{"id": "LOC-2", "name": "Market", "kind": "market", "hours": "always", "access": "public"}],
                settlements=[{"id": "LOC-9", "name": "Deboton"}], copper=20)
    for st in PL.STYLES:
        p = PL.Player(st, "s")
        outs = [p.next(v) for _ in range(30)]
        assert all(isinstance(t, str) and t and isinstance(tag, str) and isinstance(n, bool) for t, tag, n in outs), st
    ex, tm = PL.Player("explorer", "s"), PL.Player("troublemaker", "s")
    assert any(n for _t, _g, n in (ex.next(v) for _ in range(30)))                  # the explorer tries free-form acts
    assert any(g == "crime" for _t, g, _n in (tm.next(v) for _ in range(30)))       # the troublemaker commits crimes


@pytest.fixture(scope="module")
def sessions():
    """A few real offline sessions, played once. The risk gate is restored to its shipped default, as in the baseline."""
    from benchmarks.quality import session as SS
    TURN.CONFIRM_RISKY_DEFAULT = REAL_CONFIRM_DEFAULT
    try:
        out = {(st, sd): SS.play_session(sd, st, n) for st, sd, n in
               (("talker", "q1", 14), ("talker", "q2", 14), ("explorer", "q1", 60), ("troublemaker", "q1", 60), ("long_haul", "q1", 100))}
    finally:
        TURN.CONFIRM_RISKY_DEFAULT = REAL_CONFIRM_DEFAULT
    return out


def test_session_record_is_deterministic_and_seed_sensitive(sessions, monkeypatch):
    from benchmarks.quality import session as SS
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", REAL_CONFIRM_DEFAULT)
    again = SS.play_session("q1", "talker", 14)
    assert json.dumps(again, sort_keys=True) == json.dumps(sessions[("talker", "q1")], sort_keys=True)
    assert json.dumps(MX.compute(again), sort_keys=True) == json.dumps(MX.compute(sessions[("talker", "q1")]), sort_keys=True)
    other = sessions[("talker", "q2")]
    assert [t["input"] for t in other["turns"]] != [t["input"] for t in sessions[("talker", "q1")]["turns"]]


def test_session_record_shape_and_no_player_text_in_segments(sessions):
    s = sessions[("explorer", "q1")]
    assert s["narrator"] == "scripted-offline" and s["turns"] and s["entities"]
    need = {"i", "input", "tag", "novel", "result", "clock0", "clock1", "day0", "day1", "segments", "events", "memory", "refused", "beats", "pc_loc"}
    assert all(need <= set(t) for t in s["turns"])
    looks = [t for t in s["turns"] if t["input"] == "look around"]
    assert looks and all(g["text"].strip() != "You look around." for t in looks for g in t["segments"])   # the PC's own echo is not narrator prose
    assert all(a["clock0"] <= a["clock1"] <= b["clock0"] for a, b in zip(s["turns"], s["turns"][1:]))


def test_metrics_compute_on_real_sessions_has_every_family(sessions):
    m = MX.compute(sessions[("long_haul", "q1")])
    assert set(m) == {"repetition", "voices", "initiative", "consequences", "memory", "freedom", "pacing", "progression", "combat"}
    assert m["progression"]["span_too_short"] is False and m["progression"]["points"] > 0
    assert m["initiative"]["elapsed_days"] > 5


# ----------------------------------------------------------------------------- non-regression guard (conservative, from the 1dcce21 baseline)
# Baseline, offline narrator, seeds q1-q3 (benchmarks/quality/baseline_1dcce21.md): novel attempts adjudicated 0.946, dead turns
# 0.023, troublemaker acts with a later effect 0.78. The floors below sit well under those so noise cannot trip them, but a change
# that makes the world stop answering free-form acts, or stop carrying consequences forward, will.

def test_guard_free_form_acts_are_adjudicated(sessions):
    f = [MX.freedom(sessions[k]) for k in (("explorer", "q1"), ("troublemaker", "q1"), ("long_haul", "q1"))]
    k, n = sum(x["adjudicated"]["k"] for x in f), sum(x["adjudicated"]["n"] for x in f)
    assert n >= 60 and k / n >= 0.80, (k, n)


def test_guard_few_dead_turns(sessions):
    p = [MX.pacing(sessions[k]) for k in (("talker", "q1"), ("explorer", "q1"), ("troublemaker", "q1"), ("long_haul", "q1"))]
    k, n = sum(x["dead_turns"]["k"] for x in p), sum(x["dead_turns"]["n"] for x in p)
    assert n >= 100 and k / n <= 0.10, (k, n)


def test_guard_consequences_persist_after_trouble(sessions):
    c = MX.consequences(sessions[("troublemaker", "q1")])
    assert c["acts"] >= 20 and c["any_later_effect"]["rate"] >= 0.50, c["any_later_effect"]


def test_harness_report_aggregates_and_labels_itself(sessions):
    rows = [{"seed": "q1", "style": st, "metrics": MX.compute(s)} for (st, _sd), s in sessions.items() if _sd == "q1"]
    agg = RQ.aggregate(rows)
    assert agg["freedom.adjudicated"]["n"] > 0 and agg["freedom.adjudicated"]["wilson95"]
    md = RQ.to_markdown({"label": RQ.LABEL, "commit": "x", "seeds": ["q1"], "styles": ["talker"], "turns": {"talker": 14}, "overall": agg,
                         "by_style": {"talker": RQ.aggregate([r for r in rows if r["style"] == "talker"])}, "f_framework": None})
    assert "offline-narrator proxy" in md and "cannot pass quality" in md and "PENDING" in md
