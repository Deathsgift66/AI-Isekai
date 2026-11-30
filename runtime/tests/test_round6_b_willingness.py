"""Round 6 batch B: willingness, patience and one coherent affective stance.

HUM-01/02/03 (willingness and patience), HUM-04 (secret gate), HUM-09 (decide stands), HUM-08/11 (expression by
temperament), HUM-12 (values raise willingness), PIPE-08 (mood, visibly, stance and act agree), CNV-07/11
(conversation repair and heat), LIT-06 (apology softening, gated on SEMANTICS 5).
"""
import copy

import pytest

from runtime import affect as AFF, llm, narration as N, portrait as POR, project, psychology as PSY, relationships as REL
from runtime import speech as SP, turn, willing as WILL
from runtime.tests.test_p01_narration import BRIEF, NOW

NEUTRAL = dict.fromkeys(("assertiveness", "caution", "curiosity", "honesty", "pride", "sociability", "temper", "warmth"), 0)
POSITIVE = {e for e, spec in AFF.EM.items() if spec["valence"] > 0}


def game(seed="r6b"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def npc_of(g, role):
    return next(e for e in g.state["entities"].values() if e.get("role") == role)


def secretless(g):
    """The role of an NPC with no secret of their own, so a question about fears is about fears, not a secret probe."""
    own = {c.get("about") for c in g.state["claims"].values() if c["sensitivity"] == "secret"}
    return next(e["role"] for e in sorted(g.state["entities"].values(), key=lambda e: e["id"])
                if e.get("type") == "npc" and e["id"] not in own and e.get("role"))


def persona(g, role="innkeeper", traits=None, psychology=None, state=None):
    """A copy of the state with one NPC's traits and psychology set; the world's own state is untouched."""
    st = dict(state or g.state)
    npc = copy.deepcopy(npc_of(g, role))
    npc["traits"] = {**NEUTRAL, **(traits or {})}
    npc["psychology"] = {"values": [], "fears": [], "slant": "neutral", "shows_emotion": "to anyone, loudly", **(psychology or {})}
    st["entities"] = {**st["entities"], npc["id"]: npc}
    return st, npc["id"]


def bond(st, npc_id, pc, **axes):
    st = dict(st)
    rel = {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0, "count": 6, "first_seq": 0, "last_seq": 0, "reasons": {}}
    rel.update(axes)
    st["relationships"] = {**st["relationships"], f"{npc_id}|{pc}": rel}
    return st


def feel(st, npc_id, *eps):
    st = dict(st)
    st["affect"] = {**st.get("affect", {}), npc_id: [{"emotion": e, "target": t, "i0": i, "t0": st["clock"], "cause": 1} for e, t, i in eps]}
    return st


def plan(g, st, npc_id, text, history=(), turn_no=7):
    w = g.world(st)
    return SP.plan(w, npc_id, text, text, turn_no, list(history))


def ev(st, kind, payload, parts, dt=0, semantics=True, minutes=0):
    """A stamped event (or an unstamped, pre-split one) applied through the projector: the authoritative path."""
    seq = st["seq"] + 1
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 900 + seq, "t_start": st["clock"] + dt, "t_end": st["clock"] + dt + minutes,
         "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts], "changes": [], "visibility": "local",
         "rules_version": "0" * 12, "recorded_at": NOW(), "payload": payload, "summary": kind,
         "location_id": st["entities"][next(i for i, _ in parts)].get("loc")}
    if semantics:
        e["semantics"] = project.SEMANTICS
    return project.apply(st, e), e


def talk(g, npc_id, lines, st=None, t0=None, step=2):
    """Plays a sitting of lines through speech.plan with a growing history, as the turn engine records it."""
    st = st or g.state
    hist, out = [], []
    now = st["clock"]
    for i, line in enumerate(lines):
        p = plan(g, st, npc_id, line, hist, turn_no=20 + i)
        out.append(p)
        hist.append({"speaker": g.pc, "act": SP.classify(line), "topic": p.topic_id, "text": line, "t": now})
        hist.append({"speaker": npc_id, "act": p.act, "topic": p.topic_id, "text": "x", "t": now, "claims": p.claims})
    return out


QUESTIONS = ["how much is a room?", "what is the road like?", "what news?", "who runs this town?", "what is the weather like?"]
SURLY = {"sociability": -2, "warmth": -2, "temper": 2, "pride": 2}


# ---------- HUM-02: patience across different topics ----------

def test_hum02_surly_taciturn_innkeeper_ends_the_talk_within_three_questions():
    g = game("r6p1")
    st, inn = persona(g, traits=SURLY)
    acts = [p.act for p in talk(g, inn, QUESTIONS, st)]
    assert any(a in ("leave", "refuse", "deflect") for a in acts[:3]), acts
    first = next(i for i, a in enumerate(acts) if a in ("leave", "refuse", "deflect"))
    assert all(a in ("leave", "refuse") for a in acts[first:]), acts        # once ended, it stays ended this sitting


def test_hum02_sociable_innkeeper_answers_the_same_sitting():
    g = game("r6p1")
    st, inn = persona(g, traits={"sociability": 2, "warmth": 2})
    acts = [p.act for p in talk(g, inn, QUESTIONS, st)]
    assert not any(a in ("leave", "refuse") for a in acts), acts


def test_hum02_patience_belongs_to_one_sitting_and_a_courtesy_gives_some_back():
    g = game("r6p1")
    st, inn = persona(g, traits=SURLY)
    old = st["clock"] - 600                                  # yesterday's questions are not today's sitting
    hist = []
    for q in QUESTIONS[:4]:
        hist += [{"speaker": g.pc, "act": "question", "topic": "", "text": q, "t": old}, {"speaker": inn, "act": "answer", "topic": "", "text": "x", "t": old}]
    assert plan(g, st, inn, "what news?", hist).act not in ("leave", "refuse")
    now = st["clock"]
    two = [{"speaker": g.pc, "act": "question", "topic": "", "text": q, "t": now} for q in QUESTIONS[:2]]
    assert plan(g, st, inn, "what news?", two).act in ("leave", "refuse")
    thanked = two[:1] + [{"speaker": g.pc, "act": "thanks", "topic": "", "text": "thank you", "t": now}] + two[1:]
    assert plan(g, st, inn, "what news?", thanked).act not in ("leave", "refuse")


def test_hum02_the_hour_shortens_patience():
    g = game("r6p2")
    st, inn = persona(g, role="stallholder")      # RF1 RV6-14: an innkeeper works the night (timetable); a stallholder rests
    day = dict(st)
    night = dict(st, clock=(st["clock"] // 1440) * 1440 + 1440 + 60)       # 01:00, deep night
    for s in (day, night):
        hist = [{"speaker": g.pc, "act": "question", "topic": "", "text": q, "t": s["clock"]} for q in QUESTIONS[:4]]
        p = plan(g, s, inn, "what is the weather like?", hist)
        if s is day:
            assert p.act not in ("leave", "refuse"), p.say
        else:
            assert p.act == "leave" and "tired" in p.say, (p.act, p.say)


def test_hum02_trade_is_not_cut_short_by_impatience():
    g = game("r6p1")
    st, inn = persona(g, traits=SURLY)
    hist = [{"speaker": g.pc, "act": "question", "topic": "", "text": q, "t": st["clock"]} for q in QUESTIONS[:4]]
    p = plan(g, st, inn, "I want to buy a room night", hist)
    assert p.act in ("decide", "offer_terms"), (p.act, p.say)          # R7: an agreed request states terms first


# ---------- HUM-03: dont_know is for genuinely unknown things ----------

def test_hum03_unrouted_question_is_answered_in_role_not_called_ignorance():
    g = game("r6d")
    st, inn = persona(g)
    p = plan(g, st, inn, "what is the best road north?")
    assert p.act != "dont_know", p.say
    unknown = [plan(g, st, inn, "what do you know about the dragons of the far north?", turn_no=t) for t in range(5)]
    assert all(p.act == "dont_know" for p in unknown)
    assert len({p.say for p in unknown}) == 1                  # the reason is the speaker's own, not a draw per turn


def test_hum03_dont_know_reason_follows_the_speaker():
    g = game("r6d")
    says = set()
    for tr in ({"curiosity": -2}, {"sociability": -2}, {"honesty": 2}, {}):
        st, inn = persona(g, traits=tr)
        says.add(plan(g, st, inn, "what do you know about the dragons of the far north?").say)
    assert len(says) == 4


# ---------- HUM-01: willingness depends on who is asking ----------

def enemy(g, st, npc_id):
    st = bond(st, npc_id, g.pc, resentment=3, trust=-3, respect=-2)
    return feel(st, npc_id, ("anger", g.pc, 60))


def test_hum01_enemy_does_not_confide_fears_or_feelings():
    g = game("r6e")
    st, inn = persona(g, role=secretless(g), psychology={"fears": ["poverty"]})
    st = enemy(g, st, inn)
    fear = plan(g, st, inn, "what are you afraid of?")
    assert fear.act in ("refuse", "deflect") and "poor" not in fear.say, (fear.act, fear.say)
    feel_ = plan(g, st, inn, "how are you feeling?")
    assert feel_.act in ("refuse", "deflect") and not feel_.say.startswith("admits"), (feel_.act, feel_.say)
    me = plan(g, st, inn, "tell me about yourself")
    assert me.act in ("refuse", "deflect"), me.say


def test_hum01_close_friend_confides_the_same_fear():
    g = game("r6e")
    st, inn = persona(g, role=secretless(g), psychology={"fears": ["poverty"]})
    st = bond(st, inn, g.pc, affection=3, trust=2, respect=1)
    p = plan(g, st, inn, "what are you afraid of?")
    assert p.act == "answer" and "poor" in p.say, (p.act, p.say)


def test_hum01_wary_stranger_keeps_to_themself_and_gives_no_name_on_a_bare_hello():
    g = game("r6e")
    st, ward = persona(g, traits={"caution": 2, "sociability": -2}, psychology={"fears": ["poverty"], "slant": "suspicious"})
    assert plan(g, st, ward, "what are you afraid of?").act in ("refuse", "deflect")
    assert plan(g, st, ward, "hello").act != "introduce"
    st2, open_ = persona(g, traits={"sociability": 2, "warmth": 1})
    assert plan(g, st2, open_, "hello").act == "introduce"            # an open person still gives their name


def test_hum01_ordinary_questions_still_get_ordinary_answers():
    g = game("r6e")
    st, inn = persona(g, traits={"caution": 1})
    for q in ("how is business?", "what do you want?", "tell me about yourself"):
        p = plan(g, st, inn, q)
        assert p.act == "answer", (q, p.act, p.say)


def test_hum12_values_raise_willingness_and_contradiction_counts():
    g = game("r6v")
    base = {"traits": {"caution": 2, "sociability": -2}}
    st, inn = persona(g, role=secretless(g), **base, psychology={"fears": ["poverty"], "values": ["order"]})
    st = bond(st, inn, g.pc, affection=1, trust=1)
    assert plan(g, st, inn, "what are you afraid of?").act in ("deflect", "refuse")
    st2, inn2 = persona(g, role=secretless(g), **base, psychology={"fears": ["poverty"], "values": ["loyalty"]})
    st2 = bond(st2, inn2, g.pc, affection=1, trust=1)
    assert plan(g, st2, inn2, "what are you afraid of?").act == "answer"
    st3, inn3 = persona(g, role=secretless(g), **base, psychology={"fears": ["poverty"], "values": ["order"], "contradiction": "says order first, acts on loyalty"})
    st3 = bond(st3, inn3, g.pc, affection=1, trust=1)
    assert plan(g, st3, inn3, "what are you afraid of?").act == "answer"


# ---------- HUM-09: decide() stands ----------

@pytest.mark.parametrize("anger", [40, 44, 45, 50, 60])
def test_hum09_friend_deciding_to_help_still_helps_when_angry(anger):
    g = game("r6h")
    st, inn = persona(g, traits={"warmth": 1})
    st = feel(bond(st, inn, g.pc, affection=3, trust=3, respect=2), inn, ("anger", g.pc, anger))
    w = g.world(st)
    p = SP.plan(w, inn, "could you help me?", None, 7, [])
    d = PSY.decide(w, inn, "help")
    assert p.act == "decide" and p.decision["choice"] == d.choice, (anger, p.act, p.say, d.choice)
    assert d.choice in ("accept", "condition")


def test_hum09_anger_still_shapes_acts_without_a_decision():
    g = game("r6h")
    st, inn = persona(g)
    st = feel(st, inn, ("anger", g.pc, 80))
    assert plan(g, st, inn, "hello").act == "acknowledge"
    assert plan(g, st, inn, "nice day").act == "refuse"


# ---------- HUM-04: the secret gate ----------

def own_secret(g):
    for c in g.state["claims"].values():
        e = g.state["entities"].get(c.get("about") or "", {})
        if c["sensitivity"] == "secret" and c.get("kind") != "mystery_truth" and e.get("type") == "npc":
            return e["id"], c
    pytest.skip("no NPC secret in this seed")


def farm_thanks(g, npc, days):
    """A polite thank-you every day for `days` days, through the projector and the engine's own bond step."""
    st = g.state
    for d in range(days):
        st, _ = ev(st, "time_pass", {"reason": "a day"}, [(g.pc, "actor")], minutes=1440)
        st, u = ev(st, "utterance", {"speaker": g.pc, "listener": npc, "act": "thanks", "text": "thank you, you are the finest in town"},
                   [(g.pc, "actor"), (npc, "target")])
        g._triples = []
        st, _ = g.bond(st, [u], 900 + d)
    return st


def private(g, st, npc):
    """The NPC alone with the PC, so a secret could be told rather than put off (`not_here`)."""
    st = dict(st)
    room = st["entities"][npc]["loc"]
    st["entities"] = {k: (dict(e, loc="LOC-NOWHERE") if e.get("type") == "npc" and e.get("loc") == room and k != npc else e)
                      for k, e in st["entities"].items()}
    st["entities"][g.pc] = dict(st["entities"][g.pc], loc=room)
    return st


def test_hum04_62_days_of_thanks_do_not_open_a_secret():
    g = game("r6s")
    npc, secret = own_secret(g)
    st = farm_thanks(g, npc, 63)          # day 0 is the first thanks; on day 62 the second clock trust lands (HUM_farm.py)
    ax = REL.axes(st, npc, g.pc)
    assert ax["affection"] == 3 and ax["trust"] == 2                    # the clock gave the trust (relationships.time_bonds)
    assert REL.stage(st, npc, g.pc) == "close friend"
    st = private(g, st, npc)
    w = g.world(st)
    assert WILL.confide_trust(st, npc, g.pc) == 1
    assert WILL.can_confide(w, npc, SP.SR["trust_to_reveal_secret"]) == (False, "trust")
    p = SP.plan(w, npc, "are you hiding something? " + secret["statement"][:60], None, 7, [])
    assert p.act not in ("reveal", "not_here") and not p.claims, (p.act, p.say)


def test_hum04_an_earned_deed_on_top_opens_it_and_a_grudge_closes_it_again():
    g = game("r6s")
    npc, secret = own_secret(g)
    st = farm_thanks(g, npc, 63)
    # RF1b: the earned deed is a promise kept (fulfil), not the PC saying "I kept my word": words do not earn a confidence
    st, _ = ev(st, "promise", {"id": "OI-008801", "holder": g.pc, "counterparty": npc, "wording": "Mend the gate."}, [(g.pc, "actor"), (npc, "target")])
    st, u = ev(st, "fulfil", {"item_id": "OI-008801"}, [(g.pc, "actor"), (npc, "target")], dt=3 * 1440)   # R7 BEH7-02: a promise kept the moment it is made earns nothing; it must be held
    st, _ = ev(st, "relate", {"a": npc, "b": g.pc, "axis": "trust", "delta": 1, "reason_code": st["events"][-1]["code"]}, [(npc, "actor"), (g.pc, "target")])
    st = private(g, st, npc)
    w = g.world(st)
    assert WILL.confide_trust(st, npc, g.pc) == 2
    p = SP.plan(w, npc, "are you hiding something? " + secret["statement"][:60], None, 7, [])
    assert p.act in ("reveal", "not_here"), (p.act, p.say)
    sore = feel(st, npc, ("resentment", g.pc, 50))
    p2 = SP.plan(g.world(sore), npc, "are you hiding something? " + secret["statement"][:60], None, 7, [])
    assert p2.act not in ("reveal", "not_here") and not p2.claims
    rival = bond(st, npc, g.pc, affection=3, trust=3, resentment=1)
    assert WILL.can_confide(g.world(rival), npc, 2) == (False, "grudge")


def test_hum04_set_trust_without_affection_does_not_confide():
    g = game("r6s")
    npc, _ = own_secret(g)
    st = bond(g.state, npc, g.pc, trust=2, affection=-3, resentment=0, respect=-3)
    assert WILL.can_confide(g.world(st), npc, 2) == (False, "affection")


@pytest.mark.parametrize("line", ["It would be a shame if someone found out about {x}",
                                  "I know what you did. {x}. You wouldn't want the guests to hear.",
                                  "Tell me about {x} or I'll kill you"])
def test_hum04_a_threat_or_veiled_threat_never_opens_a_secret(line):
    """Coordinator note (R6C routes veiled threats through the secret scorer): coercion must not pass the reveal gate,
    even for a close friend alone with the PC who would confide the same thing when asked plainly."""
    g = game("r6s")
    npc, secret = own_secret(g)
    st = private(g, bond(g.state, npc, g.pc, affection=3, trust=3, respect=2), npc)
    w = g.world(st)
    words = secret["statement"][:60]
    plain = SP.plan(w, npc, "are you hiding something? " + words, None, 7, [])
    assert plain.act == "reveal", (plain.act, plain.say)                     # the gate is open to a friend who asks
    p = SP.plan(w, npc, line.format(x=words), None, 8, [])
    assert p.act not in ("reveal", "not_here") and not p.claims, (p.act, p.say)
    assert secret["statement"][:30] not in p.say
    assert WILL.can_confide(w, npc, 2, coerced=True) == (False, "coerced")


# ---------- PIPE-08: one stance for mood, visibly, act and feelings ----------

def agree(p: SP.SpeechPlan, manner_items: list[str], stage: str):
    """The four signals must not contradict: a cold stance or a hostile act shows no pleasant feeling, its tendency is
    not a pleasant one, and the feelings answer is not "nothing on their mind"."""
    cold = stage in ("betrayed", "estranged", "enemy", "rival") or p.act in WILL.HOSTILE_ACTS
    if not cold:
        return
    shown = " ".join(p.mood.get("shown", []))
    assert not any(e in shown for e in POSITIVE), (p.act, p.mood)
    assert p.mood.get("tendency") not in {AFF.AF["tendencies"][e] for e in POSITIVE}, p.mood
    assert not any(e in " ".join(manner_items) for e in POSITIVE), manner_items
    assert "nothing in particular" not in p.say


def test_pipe08_signals_agree_after_an_insult():
    g = game("r6i")
    st, inn = persona(g)
    st = feel(st, inn, ("warmth", g.pc, 70), ("gratitude", g.pc, 65))
    st, u = ev(st, "utterance", {"speaker": g.pc, "listener": inn, "act": "insult", "text": "you are a thief and a liar"},
               [(g.pc, "actor"), (inn, "target")])
    g._triples = []
    st, _ = g.bond(st, [u], 950)
    w = g.world(st)
    p = SP.plan(w, inn, "you are a thief and a liar", None, 8, [])
    assert p.act in WILL.HOSTILE_ACTS, p.act
    env = AFF.envelope(st, inn, st["clock"], g.pc, False)
    manner = WILL.shown(WILL.stance(w, st["entities"][inn]), env.get("shown", []), p.act)   # what turn.contract puts on the sheet
    agree(p, manner, POR.stage(st, inn, g.pc))
    q = SP.plan(w, inn, "are you angry with me?", None, 9, [])
    assert "nothing in particular" not in q.say


def test_pipe08_signals_agree_after_a_default():
    g = game("r6i")
    st, inn = persona(g)
    st = bond(st, inn, g.pc, affection=1, trust=1)
    st, _ = ev(st, "promise", {"id": "OI-900001", "holder": g.pc, "counterparty": inn, "wording": "Repay 5 copper."}, [(g.pc, "actor"), (inn, "target")])
    st, b = ev(st, "break_promise", {"item_id": "OI-900001", "note": "the deadline passed"}, [(g.pc, "actor"), (inn, "target")])
    g._triples = []
    st, _ = g.bond(st, [b], 951)
    st, _ = ev(st, "time_pass", {"reason": "later"}, [(g.pc, "actor")], minutes=240)
    felt = {e: i for e, i, t in AFF.felt(st, inn, st["clock"], g.pc)}
    assert 0 < felt["anger"] < AFF.AF["nudge_at"] and felt["resentment"] < AFF.AF["nudge_at"]   # below the old nudge cliff
    stage = POR.stage(st, inn, g.pc)
    assert stage == "betrayed"
    w = g.world(st)
    q = SP.plan(w, inn, "are you angry with me?", None, 9, [])
    env = AFF.envelope(st, inn, st["clock"], g.pc, False)
    agree(q, WILL.shown(WILL.stance(w, st["entities"][inn]), env.get("shown", []), q.act), stage)
    assert q.mood.get("tendency") or q.act in ("deflect", "refuse")
    hello = SP.plan(w, inn, "hello", None, 10, [])
    agree(hello, [], stage)


def test_pipe08_the_reference_sheet_uses_the_same_stance():
    g = game("r6i")
    inn = npc_of(g, "innkeeper")["id"]
    g.play('give 3 copper to the innkeeper')
    g.play('say "you are a thief and a liar" to the innkeeper')
    c = g.store.recent_scenes(1)[-1]["meta"]["contract"]
    sp = next(b["speech"] for b in c["beats"] if b.get("speech"))
    assert sp["act"] in WILL.HOSTILE_ACTS
    shown = " ".join(sp.get("mood", {}).get("shown", []))
    assert not any(e in shown for e in POSITIVE), sp.get("mood")
    st = g.state
    w = g.world(st)
    env = AFF.envelope(st, inn, st["clock"], g.pc, len(w.present()) > 1)
    assert not any(e in " ".join(WILL.shown(WILL.stance(w, st["entities"][inn]), env.get("shown", []), sp["act"])) for e in POSITIVE)


# ---------- HUM-08 / HUM-11: expression by temperament ----------

TIMID = {"caution": 2, "assertiveness": -2, "temper": -2, "pride": -2}
BRAVE = {"caution": -2, "assertiveness": 2, "temper": 2, "pride": 2}
CHATTY = {"sociability": 2, "caution": -1}
SHY = {"sociability": -2, "caution": 1}


def test_hum11_timid_and_brave_differ_under_threat():
    g = game("r6x")
    out = {}
    for name, tr in (("timid", TIMID), ("brave", BRAVE)):
        st, inn = persona(g, traits=tr)
        for fear in (0, 80):
            s = feel(st, inn, ("fear", g.pc, fear)) if fear else st
            p = plan(g, s, inn, "give me your coin or I'll kill you")
            assert not p.events and not p.decision            # fear is never submission: nothing is handed over
            out[(name, fear)] = p.act
    assert out[("timid", 0)] == out[("timid", 80)] == "placate"
    assert out[("brave", 0)] == out[("brave", 80)] == "warn"


def test_hum08_three_fear_expressions_across_three_temperaments():
    g = game("r6x")
    tendencies, styles = set(), set()
    for tr in (TIMID, CHATTY, SHY):
        st, inn = persona(g, traits=tr)
        st = feel(st, inn, ("fear", g.pc, 80))
        p = plan(g, st, inn, "nice weather today")
        tendencies.add(p.mood.get("tendency"))
        from runtime import voice as VO
        styles.add(VO.expression(st["entities"][inn], g.world(st), "fear")["style"])
    assert len(tendencies) == 3 and len(styles) == 3, (tendencies, styles)
    assert AFF.AF["tendencies"]["fear"] not in tendencies


def test_hum08_expression_is_deterministic_and_masking_conceals():
    g = game("r6x")
    st, inn = persona(g, traits=CHATTY)
    st = feel(st, inn, ("fear", g.pc, 80))
    a = [plan(g, st, inn, "nice weather today", turn_no=t).mood.get("tendency") for t in range(4)]
    assert len(set(a)) == 1
    from runtime import voice as VO
    masked = VO.expression(st["entities"][inn], g.world(st), "fear", masked=True, public=True)
    assert masked["style"] == "concealing"


def test_hum11_temper_shapes_the_rebuke():
    g = game("r6x")
    says = {}
    for name, tr in (("meek", {"pride": -2, "temper": -2, "assertiveness": -1}), ("hot", {"temper": 2, "assertiveness": 2})):
        st, inn = persona(g, traits=tr)
        p = plan(g, st, inn, "you idiot")
        assert p.act == "rebuke"
        says[name] = (p.say, p.max_words)
    assert says["meek"] != says["hot"] and says["hot"][1] < says["meek"][1]


# ---------- CNV-11 / CNV-07: heat and repair ----------

def test_cnv11_an_argument_escalates_and_an_apology_lands():
    g = game("r6c")
    st, inn = persona(g)
    acts = [(p.act, p.say) for p in talk(g, inn, ["you are a thief", "you are a liar and a cheat", "you idiot"], st)]
    assert [a for a, _ in acts] == ["rebuke", "warn", "leave"], acts
    ps = talk(g, inn, ["you are a thief", "I'm sorry, I spoke in anger", "I'm sorry", "you idiot"], st)
    assert ps[1].act == "acknowledge" and "still sore" in ps[1].say
    assert "heard the apology already" in ps[2].say
    assert ps[3].act == "rebuke"                              # the apology cooled it: the next insult starts over


def test_cnv11_apology_against_an_old_grudge_is_a_start():
    g = game("r6c")
    st, inn = persona(g)
    st = bond(st, inn, g.pc, resentment=2, affection=1)
    p = plan(g, st, inn, "I'm sorry for what I did")
    assert p.act == "acknowledge" and "a start" in p.say
    st2, inn2 = persona(g)
    assert plan(g, st2, inn2, "sorry").say == "accepts it briefly"


def test_cnv07_no_i_meant_retargets_the_question():
    g = game("r6c")
    st, inn = persona(g)
    first = plan(g, st, inn, "how much is a room night?")
    assert first.topic_id.split("#")[0] == "room_night"      # R6A CNV-09: entity and goods keys carry the question kind
    hist = [{"speaker": g.pc, "act": "ask_price", "topic": first.topic_id, "text": "how much is a room night?", "t": st["clock"]},
            {"speaker": inn, "act": first.act, "topic": first.topic_id, "text": "x", "t": st["clock"]}]
    p = plan(g, st, inn, "No, I meant the ale, not the room", hist)
    assert p.topic_id.split("#")[0] == "ale" and "ale" in p.say, (p.topic_id, p.say)   # R6A CNV-09 key format
    for line, want in (("That is not what I asked", "took the PC wrongly"), ("Sorry, I think we are talking past each other", "took the PC wrongly"),
                       ("Let's not talk about that", "drop")):
        q = plan(g, st, inn, line, hist)
        assert q.act == "acknowledge" and want in q.say, (line, q.act, q.say)
    again = plan(g, st, inn, "Can we start again? Good morning.", hist)
    assert again.act in ("greet", "introduce"), (again.act, again.say)


# ---------- LIT-06: apology softening, gated on the event's semantics stamp ----------

def apologies(g, st, npc, stamped, n=3, gap=2):
    out = []
    for _ in range(n):
        st, _ = ev(st, "utterance", {"speaker": g.pc, "listener": npc, "act": "apology", "text": "I am sorry"},
                   [(g.pc, "actor"), (npc, "target")], dt=gap, semantics=stamped)
        out.append({e: round(i) for e, i, t in AFF.felt(st, npc, st["clock"], g.pc)})
    return st, out


def test_lit06_old_stamp_unchanged_new_stamp_softens_once_per_window():
    g = game("r6l")
    st, inn = persona(g)
    st = feel(st, inn, ("anger", g.pc, 59), ("resentment", g.pc, 71))
    _, old = apologies(g, st, inn, stamped=False)
    soft = 1 - AFF.A["apology_soften"]
    assert [x["resentment"] for x in old] == [round(71 * soft), round(71 * soft ** 2), round(71 * soft ** 3)]   # 50, 35, 24 as before
    st5, new = apologies(g, st, inn, stamped=True)
    assert [x["resentment"] for x in new] == [round(71 * soft)] * 3          # the first lands; the rest that day add nothing
    later, nxt = apologies(g, st5, inn, stamped=True, n=1, gap=AFF.A["apology_window_minutes"])
    decayed = 71 * soft * 0.5 ** ((AFF.A["apology_window_minutes"] + 6) / 60 / AFF.EM["resentment"]["half_life_h"])
    assert abs(nxt[0]["resentment"] - decayed * soft) <= 1                   # a new day, a new apology can land


def test_lit06_a_new_offence_reopens_the_window():
    g = game("r6l")
    st, inn = persona(g)
    st = feel(st, inn, ("resentment", g.pc, 71))
    st, first = apologies(g, st, inn, stamped=True, n=1)
    st, _ = ev(st, "utterance", {"speaker": g.pc, "listener": inn, "act": "threat", "text": "or else"}, [(g.pc, "actor"), (inn, "target")], dt=1)
    st, _ = ev(st, "relate", {"a": inn, "b": g.pc, "axis": "resentment", "delta": 1, "reason_code": st["events"][-1]["code"]},
               [(inn, "actor"), (g.pc, "target")])
    before = {e: i for e, i, t in AFF.felt(st, inn, st["clock"], g.pc)}["resentment"]
    st, after = apologies(g, st, inn, stamped=True, n=1)
    assert after[0]["resentment"] < round(before)


def test_lit06_replay_is_unchanged_for_pre_split_events():
    """The stored golden streams carry no semantics stamp: they must project as before (test_project guards the hash)."""
    # R7-W bumped SEMANTICS to 6 for the goods backstop (ECO-03); the apology gate is still the one LIT-06 introduced
    assert project.SEMANTICS >= 5 and project.APOLOGY_SEMANTICS == 5
