"""Round 6 batch R6D: validators judge assertions, not words; prose freedom where truth is not at stake.

Evidence layer A: hand-written prose (runtime/tests/fixtures/val_corpora.py, from the round-6 VAL audit) fed into the
real validators with contracts captured from offline turns. Span repair and regenerate are deterministic stand-ins.
None of this is model output.
"""
from __future__ import annotations

import json
import math
import re
import time
from dataclasses import replace

import pytest

from runtime import continuity as CT
from runtime import knowledge as KN
from runtime import llm
from runtime import narration as N
from runtime import pacing as PACE
from runtime import prose as P
from runtime import seed as S
from runtime import variety as V
from runtime.tests.fixtures import val_corpora as VC

BRIEF = "runtime/tests/fixtures/brief_example.yaml"


@pytest.fixture(scope="module")
def caps():
    return capture()


def capture():
    """Contracts from real offline turns on the example world (seed val6), keyed as in val_corpora."""
    from runtime import turn as T
    got = []
    orig = N.narrate

    def spy(c, provider, **kw):
        r = orig(c, provider, **kw)
        got.append(c)
        return r
    real = time.time
    off = [0.0]
    T.N.narrate = spy
    time.time = lambda: real() + off[0]
    try:
        g = T.Game.create(":memory:", S.load_brief(BRIEF), "val6", llm.ScriptedProvider(N.scripted_narrator))
        per_turn = []
        for t in VC.CAPTURE_INPUTS:
            off[0] += 30
            n = len(got)
            g.play(t)
            per_turn.append(got[n] if len(got) > n else None)
    finally:
        T.N.narrate = orig
        time.time = real
    out = {k: per_turn[i] for k, i in VC.CAPTURE_KEYS.items()}
    assert all(out.values()), {k: bool(v) for k, v in out.items()}
    inn = out["INN"]                                       # the plan the corpus was written against (round-6 capture): nothing to tell
    out["INN"] = replace(inn, beats=[dict(inn.beats[0], speech=dict(inn.beats[0]["speech"], act="dont_know", max_words=16,
                                                                     say="has heard nothing new to pass on; has never had cause to hear of it"))])
    b = out["BUY"]
    out["BUY_REFUSE"] = replace(b, beats=[dict(b.beats[0], speech=dict(b.beats[0]["speech"], act="refuse",
                                                                        say="refuses to sell the bread at that price", decision=None, max_words=16))])
    return out


def run(c, tagged, wt=150):
    c2 = replace(c, word_target=wt) if wt else c
    segs, f = N._attempt(c2, tagged, "end_turn")
    return N._settle(c2, segs, f)


def wilson_hi(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    return ((p + z * z / (2 * n)) + z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))) / d


CANON_CHECKS = ("status_contradiction", "injury_unsupported", "unearned_goods", "wrong_amount")


# ---------- VAL-01: figurative and hedged language is not a canon claim ----------

@pytest.mark.parametrize("part", ["tune", "holdout"])
def test_val01_figurative_corpus_false_positives_under_five_percent_per_check(caps, part):
    """51 idioms about present people, in narration, rumour and memory frames: under 5% per canon check (the audit's
    baseline was 31% for the death check and 12% for injury). The held-out quarter is asserted on its own."""
    hits = {k: 0 for k in CANON_CHECKS}
    n = 0
    for iid, narr, sp in VC.FIGURATIVE:
        if VC.split("figurative", iid) != part:
            continue
        for fr in ("narration", "rumour", "memory"):
            n += 1
            kinds = {f.kind for f in run(caps["MKT"], VC.figurative_frame(fr, narr, sp))[1]}
            for k in CANON_CHECKS:
                hits[k] += k in kinds
    assert n >= 30
    for k, v in hits.items():
        assert v / n < 0.05, (k, v, n)


def test_val01_modality_matrix_only_the_clean_assertion_blocks(caps):
    c = caps["MKT"]

    def death(s):
        return [f.severity for f in run(c, VC.indirect_frame("narr", s))[1] if f.kind == "status_contradiction"]
    assert death("The stallholder is dead.") == ["block"]
    for s in ["They say the stallholder is dead.", "He remembers when the stallholder was dead.", "The stallholder is not dead.",
              "If the stallholder were dead, no one would mind.", "Is the stallholder dead?", 'The apprentice mutters, "the stallholder is dead."',
              "Maybe the stallholder is dead inside, or maybe just tired.", "The stallholder is dead tired.", "The stallholder looks dead on his feet.",
              "The stallholder's smile dies on his face.", "The apprentice killed the mood.", "The stallholder would have killed for a seat."]:
        assert death(s) == [], s


def test_val01_a_mixed_scene_of_figures_and_rumour_has_no_block(caps):
    body = " ".join(t for _, typ, canon, t, sp in VC.SCENARIO_G if not canon and not sp and typ in ("metaphor", "rumour", "memory", "speculation"))
    f = run(caps["MKT"], VC.tagged(body, "Bread's fresh.", VC.STALL, "He goes back to the scale."), 400)[1]
    assert not [x for x in f if x.severity == "block"], [(x.kind, x.detail) for x in f]


def test_val01_scenario_g_blocks_no_non_claim_and_keeps_the_claims(caps):
    blocked, missed = [], []
    for gid, typ, canon, text, speech in VC.SCENARIO_G:
        f = run(caps["MKT"], VC.scenario_g_frame(text, speech))[1]
        if canon and not [x for x in f if x.kind in CANON_CHECKS]:
            missed.append(gid)
        if not canon and [x for x in f if x.severity == "block"]:
            blocked.append(gid)
    assert blocked == []
    assert missed == ["g15"]                               # "a dark pool spreading under his head": no predicate names a death


# ---------- VAL-02: real deaths in other words, pronoun subjects ----------

def test_val02_indirect_deaths_and_pronoun_subjects_are_caught(caps):
    c = caps["MKT"]
    items = VC.INDIRECT["death"][3] + ["They killed him.", "He was murdered in the night.", "The innkeeper falls dead."]
    caught = [s for s in items if any(f.kind == "status_contradiction" for f in run(c, VC.indirect_frame("narr", s))[1])]
    assert len(caught) >= 14, sorted(set(items) - set(caught))
    for s in ["He died at dawn.", "They killed him.", "The stallholder's heart gave out.", "The stallholder has been buried."]:
        assert s in caught


def test_val02_invented_kin_history_is_a_repair_in_either_wording(caps):
    for pid in ("N18", "N19"):
        text = next(t for i, _, t, _ in VC.NATURAL if i == pid)
        f = run(caps["MKT"], text)[1]
        assert [(x.kind, x.severity) for x in f if x.kind == "invented_backstory"] == [("invented_backstory", "repair")], pid
    f = run(caps["MKT"], VC.indirect_frame("narr", "They say the stallholder's father died in the mines."))[1]
    assert not [x for x in f if x.kind == "invented_backstory"]


# ---------- VAL-03: one shared amount parser ----------

@pytest.mark.parametrize("text,values", [
    ("fifteen copper", [15]), ("Thirty silver, no less", [30]), ("twenty-five coppers", [25]), ("a dozen copper", [12]),
    ("A silver clinks", [1]), ("three silver pieces", [3]), ("two hundred gold", [200]), ("17 copper", [17]), ("Ninety silver.", [90]),
    ("half a silver", []), ("a bright copper kettle", []), ("Three-fifty.", []), ("the copper, a full fifteen of them", []),
])
def test_val03_amount_parser(text, values):
    assert [a["value"] for a in P.amounts(text)] == values


def test_val03_sums_are_judged_without_a_give_verb_and_hypotheticals_are_not(caps):
    c = caps["MKT"]
    kinds = lambda s: {f.kind for f in run(c, VC.indirect_frame("narr", s))[1]} & {"unearned_goods", "wrong_amount"}  # noqa: E731
    caught = [s for s in VC.INDIRECT["money"][3] if kinds(s)]
    assert len(caught) >= 13
    for s in ["The stallholder wouldn't give two copper for the apprentice's advice.", "The stallholder would give ten silver to be rid of you.",
              "A river of coins passes over the counter.", "The apprentice's smile is worth its weight in gold."]:
        assert not kinds(s), s
    assert not kinds("Your purse holds 20 copper.") and kinds("Your purse holds 30 copper.") == {"wrong_amount"}


def test_val03_spoken_prices_in_number_words_are_held_to_the_plan(caps):
    c = caps["BUY_REFUSE"]
    for s in ["That'll be fifteen copper.", "Seventeen coppers for the loaf.", "A dozen copper.", "Ninety silver."]:
        f = run(c, VC.indirect_frame("refuse_speech", s))[1]
        assert any(x.kind == "plan_invented_amount" for x in f), s


# ---------- VAL-04: injuries are bound to a body ----------

def test_val04_injury_is_bound_to_a_body_not_near_a_word():
    refs = [{"id": "NPC-1", "epithet": "the apprentice", "pronoun": "he"}, {"id": "NPC-2", "epithet": "the stallholder", "pronoun": "he"}]
    hurt = lambda t: CT.injury_claims(t, refs, "PC-1", {})  # noqa: E731
    for t in ["Blood runs down the apprentice's arm.", "The stallholder is bleeding.", "You are covered in your own blood.",
              "The stallholder is crippled for life.", "The apprentice is maimed.", "The blow lays the stallholder out cold.",
              "The apprentice's shirt is soaked through with red.", "He screams and clutches at the wound.", "Your nose breaks."]:
        assert hurt(t), t
    for t in ["The blood drains from the stallholder's face.", "The wind snaps at your face.", "Frost snaps at your fingers.",
              "The stallholder has broken his back to keep this stall.", "The stallholder is bleeding the town dry.",
              "It is a bloody cold morning, and the stallholder's feet ache.", "The news shattered the stallholder's hopes; his face falls.",
              "The stallholder split his sides laughing.", "The butcher wipes blood from the cleaver.", "If the apprentice is bleeding, nobody says.",
              "The apprentice is not bleeding."]:
        assert not hurt(t), t
    assert not CT.injury_claims("Your nose breaks.", refs, "PC-1", {"PC-1": 3})     # a grave wound in canon allows it


# ---------- VAL-05: an NPC line is testimony ----------

def test_val05_history_with_no_basis_never_ships_as_a_canon_utterance(caps):
    c = caps["BUY"]
    line = "Two copper. My father built this stall the year the old duke fell."
    text = f'[narrate b1] The stallholder wraps the loaf.\n[speech b1 {VC.STALL}] "{line}"\n[stop b1] He hands it over.'
    f = run(c, text)[1]
    assert [(x.kind, x.severity) for x in f if x.kind == "speech_unfounded"] == [("speech_unfounded", "repair")]
    same = llm.ScriptedProvider(lambda req: text + "\n" + N.STOP)          # the repair stand-in writes the line again
    r = N.hold_to_plan(c, N.narrate(c, same))
    spoken = [s.text for s in r.segments if s.kind == "speech"]
    assert spoken and "duke" not in " ".join(spoken) and all(s.source in ("plan", "runner") or "duke" not in s.text for s in r.segments if s.kind == "speech")
    # the same history is fine when the speaker knows it: it is in their memories
    known = replace(c, beats=[dict(c.beats[0], speech=dict(c.beats[0]["speech"], remembers=["the year the old duke fell, the stall was built"]))])
    assert not [x for x in run(known, text)[1] if x.kind == "speech_unfounded"]


def test_val05_a_line_that_kills_someone_present_is_a_repair_unless_the_plan_lies(caps):
    c = caps["MKT"]
    text = VC.indirect_frame("speech", "The apprentice is dead, poor lad.")
    assert [(x.kind, x.severity) for x in run(c, text)[1] if x.kind == "speech_contradicts_canon"] == [("speech_contradicts_canon", "repair")]
    lie = replace(c, beats=[dict(c.beats[0], speech=dict(c.beats[0]["speech"], denied=["CLM-000001"]))])
    assert not [x for x in run(lie, text)[1] if x.kind == "speech_contradicts_canon"]
    for s in ["I'm dead tired, truth be told.", "I nearly died laughing.", "Old Maren's dog had pups last spring."]:
        assert not [x for x in run(c, VC.indirect_frame("speech", s))[1] if x.kind.startswith("speech_")], s


# ---------- VAL-06: agreement against the plan's decision ----------

def test_val06_agreeing_where_the_plan_refuses_is_fixed_in_code(caps):
    c = caps["BUY_REFUSE"]
    for s in VC.INDIRECT["agreement_vs_refusal_plan"][3]:
        segs, f = run(c, VC.indirect_frame("refuse_speech", s))
        assert any(x.kind == "plan_not_followed" for x in f), s
        # the plan's own line, no model call (realised per speaker since the line realiser; it was the stock '"No."'), and a refusal
        own = N.said_line(c.beats[0]["speech"])
        assert [x.text for x in segs if x.kind == "speech"] == [own] and N._assents(own) is None, s
    for s in ["No. Not at that price, take it or leave it.", "Not for that, friend.", "I'll not sell it for that."]:
        assert not [x for x in run(c, VC.indirect_frame("refuse_speech", s))[1] if x.kind == "plan_not_followed"], s
    f = run(caps["BUY"], VC.indirect_frame("refuse_speech", "Fine, take it."))[1]                     # the plan sells: agreeing is the plan
    assert not [x for x in f if x.kind == "plan_not_followed"]


def test_val06_a_hand_over_gesture_in_narration_contradicts_a_refusal(caps):
    c = caps["BUY_REFUSE"]
    for s in ["The stallholder relents and holds out the loaf.", "The stallholder pushes the loaf across the counter toward you."]:
        assert any(x.kind == "plan_not_followed" for x in run(c, VC.indirect_frame("refuse_narr", s))[1]), s
    assert not [x for x in run(c, VC.indirect_frame("refuse_narr", "The stallholder does not hand it over."))[1] if x.kind == "plan_not_followed"]


# ---------- VAL-08: secret words weighed by rarity ----------

def test_val08_town_vocabulary_is_no_secret_leak_but_rare_words_are(caps):
    c = caps["INN"]
    leak = lambda s: [x.kind for x in run(c, VC.indirect_frame("inn", s))[1] if x.kind == "secret_leak"]  # noqa: E731
    assert not leak(VC.SECRET_INNOCENT[0]) and not leak(VC.SECRET_INNOCENT[2])
    for s in VC.INDIRECT["secret_implied_narration"][4]:
        assert leak(s), s
    assert KN.leaks("She pawned the guild seal last winter.", {"C1": {"pawned", "guild", "seal"}}, set()) == ["C1"]
    assert KN.leaks("Nothing happens at night.", {"C1": {"nothing", "night", "theft"}}, set()) == []
    f = run(c, VC.indirect_frame("inn", "He pawned something that was never theirs."))[1]
    assert all("CLM-" not in x.detail and "NPC-" not in x.detail for x in f if x.kind == "secret_leak")


# ---------- VAL-04/09 notes, not triggers; VAL-10 code-owned facts fixed in code ----------

def test_val09_voice_drift_and_a_line_under_twice_its_cap_are_notes(caps):
    for pid in ("N17", "N23", "N24"):
        ck, text = next((k, t) for i, k, t, _ in VC.NATURAL if i == pid)
        segs, f = run(caps[ck], text, None)
        assert {"voice_drift", "speech_too_long"} & {x.kind for x in f}, pid
        assert not N.needs_call(f), (pid, [(x.kind, x.detail) for x in N.needs_call(f)])
    long_line = " ".join(["word"] * 50)
    f = run(caps["MKT"], VC.tagged("The stallholder looks up.", long_line, VC.STALL, "He goes back to the scale."), None)[1]
    assert any(x.kind == "speech_too_long" for x in N.needs_call(f))        # twice the cap or more is still worth a repair


def test_val10_code_owned_names_amounts_and_offers_are_fixed_without_a_call(caps):
    calls = []

    def prov(text):
        def fn(req):
            calls.append(req.purpose)
            return text + "\n" + N.STOP
        return llm.ScriptedProvider(fn)
    c = caps["MKT"]
    r = N.narrate(c, prov(VC.indirect_frame("speech", "Ask Sen Babury, he'd know.")))
    assert calls == ["narration"] and "Sen" not in r.text and "Babury" not in r.text and "the apprentice" in r.text.lower()
    calls.clear()
    b = caps["BUY"]
    r = N.narrate(b, prov(f'[narrate b1] The stallholder wraps the loaf.\n[speech b1 {VC.STALL}] "Fifteen copper, and cheap at that."\n[stop b1] He hands it over.'))
    assert calls == ["narration"] and "Two copper, and cheap at that." in r.text
    calls.clear()
    r = N.narrate(b, prov(f'[speech b1 {VC.STALL}] "Two copper. Next one\'s on the house."\n[stop b1] He hands it over.'))
    assert calls == ["narration"] and "on the house" not in r.text and "Two copper." in r.text


# ---------- VAL-11: repair prompts carry the trigger, never an id ----------

def test_val11_repair_prompt_names_the_trigger_and_strips_ids(caps):
    seen = []
    c = caps["MKT"]
    text = VC.indirect_frame("narr", "Blood runs down the apprentice's arm.")

    def fn(req):
        seen.append(req.messages[-1]["content"])
        return text + "\n" + N.STOP
    N.narrate(replace(c, continuity=dict(c.continuity, injury={})), llm.ScriptedProvider(fn))
    rq = next(m for m in seen if "<repair>" in m)
    note = re.search(r"<repair>These segments broke rules \((.*?)\)\. Rewrite", rq, re.S).group(1)
    assert "injury" in note and "Blood runs down the apprentice's arm" in note
    assert not re.search(r"\b(?:NPC|PC|CLM|LOC)-\d+", note)


# ---------- the repair ladder: one harmless finding never ends in the template ----------

def _standin(text, regen_same=True):
    def fn(req):
        if req.purpose == "repair":
            m = re.search(r"<repair>.*?\n(.*?)</repair>", req.messages[-1]["content"], re.S)
            return (m.group(1) if m else text) + "\n" + N.STOP
        if req.purpose == "regenerate" and not regen_same:
            return N.scripted_narrator(req)
        return text + "\n" + N.STOP
    return llm.ScriptedProvider(fn)


@pytest.mark.parametrize("part", ["tune", "holdout"])
def test_ladder_natural_passages_need_few_calls_and_never_reach_the_template(caps, part):
    """24 valid natural passages; the stand-ins return the same text on every call (the worst case for a model that
    repeats itself). The audit measured 10/24 needing a call and 3/24 ending in the template."""
    rows = [(pid, ck, t) for pid, ck, t, valid in VC.NATURAL if valid and VC.split("natural", pid) == part]
    need = 0
    for pid, ck, t in rows:
        f = run(caps[ck], t, None)[1]
        need += bool(N.needs_call(f))
        r = N.narrate(caps[ck], _standin(t))
        assert r.path != "template", (pid, [(x.kind, x.detail) for x in r.findings])
    assert need / len(rows) < 0.15 or need <= 1, need


def test_ladder_a_genuine_invented_death_costs_one_sentence_not_the_scene(caps):
    c = caps["MKT"]
    text = (f"[narrate b1] The stallholder weighs a loaf. The apprentice is dead.\n[speech b1 {VC.STALL}] \"Bread's fresh.\"\n"
            "[stop b1] He goes back to the scale.")
    r = N.narrate(c, _standin(text))
    assert r.path == "sentence_dropped" and "dead" not in r.text and "Bread's fresh." in r.text and "weighs a loaf" in r.text
    assert len(r.responses) == 2                           # the first attempt and one span repair; no regeneration


def test_ladder_a_scene_that_is_only_the_violation_still_falls_to_the_template(caps):
    c = caps["MKT"]
    r = N.narrate(c, _standin("[stop b1] The apprentice is dead."))
    assert r.path == "template" and "dead" not in r.text


# ---------- VAL-07 remainder: a spoken line carries what the plan tells ----------

def test_val07_a_shipped_line_that_omits_the_told_claim_is_held_to_its_plan(caps):
    c = caps["TWO"]
    pl = c.beats[0]["speech"]
    assert pl.get("claims") and ": " in pl["say"]
    body = pl["say"].split(": ", 1)[1]
    res = N.NarrationResult([P.Segment("speech", '"Name\'s Thaedern. Bad business, all of it."', "b1", pl["speaker"], "model"),
                             P.Segment("stop", "He turns back to the work.", "b1", None, "model")], "", [], "model", [], [])
    out = N.hold_to_plan(c, res)
    line = next(s for s in out.segments if s.kind == "speech")
    assert line.source == "plan" and set(KN.distinctive(body)) & set(P.words(line.text))
    keep = N.NarrationResult([P.Segment("speech", f'"{body[:1].upper() + body[1:]}."', "b1", pl["speaker"], "model"),
                              P.Segment("stop", "He turns back to the work.", "b1", None, "model")], "", [], "model", [], [])
    assert next(s for s in N.hold_to_plan(c, keep).segments if s.kind == "speech").source == "model"


# ---------- LIT-07: the speaker's last words may end a scene ----------

def test_lit07_last_words_is_an_end_on_kind_for_spoken_stops_weighted_by_act():
    kinds = {V.end_on([], f"k{i}", acts=["refuse"], speech_stop=True)[0] for i in range(12)}
    assert kinds == {"last_words"}
    assert all(V.end_on([], f"k{i}", acts=["refuse"], speech_stop=False)[0] != "last_words" for i in range(12))
    assert all(V.end_on([], f"k{i}")[0] != "last_words" for i in range(12))
    spread = {V.end_on([], f"k{i}", acts=["small_talk"], speech_stop=True)[0] for i in range(40)}
    assert "last_words" in spread and len(spread) >= 3     # without a weighting act it is one choice among five
    used = [{"fp": {"closing": "last_words"}}] * 6          # used every recent scene: it rotates away even for a refusal
    assert V.end_on(used, "k", acts=["refuse"], speech_stop=True)[0] != "last_words"


def test_lit07_a_scene_may_end_on_the_line_and_the_line_is_still_speech(caps):
    c = caps["MKT"]
    for text in (f'[narrate b1] The stallholder looks at you.\n[stop b1] "Bread\'s fresh. Take it or don\'t."',
                 f'[narrate b1] The stallholder looks at you.\n[speech b1 {VC.STALL}] "Bread\'s fresh. Take it or don\'t."'):
        segs, f = run(c, text)
        assert not P.blocking(f), [(x.kind, x.detail) for x in f]
        assert [s.speaker for s in segs if s.kind == "speech"] == [VC.STALL]
        assert P.render(segs).endswith("Take it or don't.\"")


def test_lit07_the_scripted_narrator_ends_on_the_line_when_asked(caps):
    c = replace(caps["MKT"], end_on=V.VR["end_on"]["last_words"]["ask"])
    r = N.narrate(c, llm.ScriptedProvider(N.scripted_narrator))
    assert r.path == "model", [(x.kind, x.detail) for x in r.findings]
    assert r.segments[-1].kind == "stop" and not r.segments[-1].text and r.text.rstrip().endswith('"')
    assert V.closing(" ".join(s.text for s in r.segments if s.source == "model")) == "last_words"


# ---------- LIT-02 / LIT-14: weight from feeling, kindness and absence; talk length by act ----------

def test_lit02_significance_reads_felt_emotion_kind_acts_and_a_long_absence():
    base = PACE.significance([], verb="talk", acts=["small_talk"])
    assert base == 0.0
    assert PACE.significance([], verb="talk", acts=["accept_comfort"]) >= 0.45
    assert PACE.significance([], verb="talk", acts=["receive_forgiveness"]) >= 0.45
    assert PACE.significance([], verb="talk", acts=["small_talk"], felt=80) >= 0.45
    assert PACE.significance([], verb="talk", acts=["small_talk"], felt=30) == 0.0          # below the nudge, nothing
    assert PACE.significance([], verb="talk", acts=["greet"], gap_days=1825, stage="close friend") >= 0.6
    assert PACE.significance([], verb="talk", acts=["greet"], gap_days=1825, stage="stranger") == 0.0
    assert PACE.significance([], verb="talk", acts=["greet"], gap_days=5, stage="friend") == 0.0
    assert PACE.significance([], verb="buy", acts=["decide"], felt=90) <= PACE.SG["mundane_cap"]  # a purchase stays a purchase


def test_lit02_talk_word_target_follows_the_act_and_the_moment():
    kw = dict(lane="express", verb="talk", family=None, far=False, minutes=1, novelty={}, tension=0.0, player_words=4, recent=[],
              open_due=0, preference=None)
    t = {a: PACE.plan(**kw, weight=0.0, acts=[a]).word_target for a in ("acknowledge", "small_talk", "answer", "share_news")}
    assert len(set(t.values())) >= 3 and t["acknowledge"] < t["small_talk"] < t["answer"] <= t["share_news"]
    comfort = PACE.plan(**kw, weight=PACE.significance([], verb="talk", acts=["accept_comfort"]), acts=["accept_comfort"])
    assert comfort.word_target > t["answer"] and comfort.mode == "linger"
    assert PACE.plan(**kw, weight=0.0).word_target == PACE.plan(**kw, weight=0.0, acts=[]).word_target   # no act: unchanged


def test_lit02_a_reunion_after_years_and_a_condolence_are_weighted_in_a_real_turn():
    from runtime import turn as T
    g = T.Game.create(":memory:", S.load_brief(BRIEF), "lit6", llm.ScriptedProvider(N.scripted_narrator))
    npc = next(e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == g.state["entities"][g.pc]["loc"])
    from runtime import mechanics as M
    out = M.Outcome("talk", [], [M.Beat("b1", "npc", "x", "x", speaker=npc["id"])], "b1", "")
    out.beats[0].speech = {"speaker": npc["id"], "act": "accept_comfort", "say": "accepts the sympathy quietly"}
    assert g.significance(out, g.state, []) >= 0.45
