"""Round 7 batch B (BEH7-02..12): properties of NPC behaviour decisions that must hold for ANY calibration.

The planner is driven with fixed interpretations (the act is injected, so recognition errors cannot confound a
behaviour property). Relationship, affect and trait state is canon-shaped and goes through `project.apply`.
INV-4 (a non-request never decides) belongs to batch R7-I (request routing) and is an expected failure here until
that batch lands. Numbers in the thresholds are structural (a step is at most one axis notch, a score is continuous),
never a tuned emotional reaction.
"""
import itertools
import random

import pytest

from runtime import affect as AFF, portrait as POR, project, psychology as PSY, relationships as REL
from runtime import speech as SP, willing as WILL
from runtime.tests.test_round6_b_willingness import NEUTRAL, bond, ev, feel, game, npc_of, persona, plan

SR = SP.SR
WR = SR["willing"]
FILL = "hm"                                                   # a neutral surface text: no topic, no threat/insult reader fires
SUBJECTS = ("fear", "feelings", "want", "doings", "self", "introduce")


@pytest.fixture(scope="module")
def g():
    return game("r7b")


@pytest.fixture
def act(monkeypatch):
    """Tell the planner the interpreted act (speech.classify), so the property is about behaviour, not recognition."""
    def set_(a):
        monkeypatch.setattr(SP, "classify", lambda t: a)
        # R7-I: the planner reads the turn's Interpretation, so the injected act goes into the reading (a gold reading of
        # the words, confident and aimed at the listener); what is requested is still read structurally from the words
        from runtime import interpret as IP
        from runtime.contracts import ActReading
        real = IP.read_speech

        def reading(said):
            acts, claims, quotes = real(said)
            r = acts[0] if acts else ActReading("assert", span=said)
            r.act, r.conf, r.target, r.force = IP.FROM_LEGACY.get(a, "assert"), 0.9, "addressee", "literal"
            return [r], claims, quotes
        monkeypatch.setattr(IP, "read_speech", reading)
    return set_


def P(g, st, npc, text=FILL, hist=(), turn=7):
    return plan(g, st, npc, text, hist, turn_no=turn)


def stance_of(g, st, npc_id):
    w = g.world(st)
    return WILL.stance(w, st["entities"][npc_id])


def set_axes(w, npc_id, pc, **axes):
    rel = {"affection": 0, "trust": 0, "respect": 0, "fear": 0, "resentment": 0, "count": 6, "first_seq": 0, "last_seq": 0, "reasons": {}}
    rel.update(axes)
    w.state["relationships"] = {**w.state["relationships"], f"{npc_id}|{pc}": rel}


# ---------- canon-shaped event helpers (the projector, like turn.Game.bond) ----------

def apply_bonds(st, evs, pc):
    props = REL.bond_triggers(st, evs, pc)
    for a, b, axis, delta, cause in props:
        if REL.capped(st, a, b, axis, delta, st["clock"]):
            continue
        code = next((x["code"] for x in reversed(st["events"]) if x["seq"] == cause), None)
        st, _ = ev(st, "relate", {"a": a, "b": b, "axis": axis, "delta": delta, "reason_code": code}, [(a, "actor"), (b, "target")])
    return st


def speak(g, st, npc, act_, text="x"):
    st, u = ev(st, "utterance", {"speaker": g.pc, "listener": npc, "act": act_, "text": text}, [(g.pc, "actor"), (npc, "target")], dt=1)
    st = dict(st)
    st["clock"] += 1
    return apply_bonds(st, [u], g.pc), u


def wait(st, minutes):
    st = dict(st)
    st["clock"] += minutes
    return st


def deed(g, st, npc, n, hold_minutes):
    """The PC promises to repay and, `hold_minutes` later, does (a loan repaid; a promise kept)."""
    st, _ = ev(st, "promise", {"id": f"OI-{n:06d}", "holder": g.pc, "counterparty": npc, "wording": "Repay 5 copper to X."},
               [(g.pc, "actor"), (npc, "target")], dt=1)
    st = wait(st, 1 + hold_minutes)
    st, f = ev(st, "fulfil", {"item_id": f"OI-{n:06d}"}, [(g.pc, "actor"), (npc, "target")], dt=1)
    return apply_bonds(st, [f], g.pc)


def score_lend(g, st, npc, turn=5):
    w = g.world(st)
    w.turn = turn
    return PSY.decide(w, npc, "lend", None, 5)


def lend_state(g, traits=None, **axes):
    st, n = persona(g, "innkeeper", traits=traits)
    st["entities"][n]["inventory"] = {"copper": 30, "ale": 5}
    return bond(st, n, g.pc, **axes), n


# ======================================================================================================
# INV-1  monotone willingness  (BEH7-07: each axis counted once; a kindness never lowers willingness)
# ======================================================================================================

GOOD = (("affection", +1), ("trust", +1), ("respect", +1), ("resentment", -1), ("fear", -1))
TRAITSETS = (NEUTRAL, {"sociability": 2, "warmth": 2}, {"caution": 2, "pride": 2, "temper": 2}, {"sociability": -2, "caution": -1})


def test_inv1_willingness_never_falls_when_a_good_axis_rises(g):
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    viol, steps = [], 0
    rnd = random.Random(1)
    lattice = list(itertools.product((-3, -1, 0, 1, 3), repeat=5))
    for ts in TRAITSETS:
        w.state["entities"][n]["traits"] = {**NEUTRAL, **ts}
        for key in (lattice if ts is NEUTRAL else rnd.sample(lattice, 400)):
            ax = dict(zip(REL.AXES, key))
            set_axes(w, n, g.pc, **ax)
            s0 = WILL.stance(w, w.state["entities"][n])
            for axn, d in GOOD:
                if abs(ax[axn] + d) > 3:
                    continue
                set_axes(w, n, g.pc, **{**ax, axn: ax[axn] + d})
                s1 = WILL.stance(w, w.state["entities"][n])
                steps += 1
                if s1.score < s0.score - 1e-9 or any(WILL.willing(s0, x) and not WILL.willing(s1, x) for x in SUBJECTS):
                    viol.append((ts, ax, axn, round(s0.score, 3), round(s1.score, 3)))
    assert steps > 3000 and not viol, (len(viol), viol[:3])


def test_inv1_a_thank_you_after_a_caught_lie_does_not_make_the_npc_less_willing(g):
    """BEH7-07's reachable example: trust -1 and affection 0, then one thank-you (affection 1), flipped the stage to
    `estranged` and willing(doings, introduce) to false."""
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    set_axes(w, n, g.pc, trust=-1)
    before = WILL.stance(w, st["entities"][n])
    set_axes(w, n, g.pc, trust=-1, affection=1)
    after = WILL.stance(w, st["entities"][n])
    assert after.score >= before.score
    assert all(WILL.willing(after, x) for x in SUBJECTS if WILL.willing(before, x))


# ======================================================================================================
# INV-2  grudge continuity  (BEH7-08)
# ======================================================================================================

def test_inv2_score_is_continuous_and_monotone_in_grudge_intensity(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=1)
    prev, worst = None, 0.0
    for i in [x / 100 for x in range(0, 10001, 1) if x % 1 == 0][::1]:
        if i % 0.25:                                         # a 0.25 grid keeps this fast; the 0.01 steps are checked around the old cliffs
            continue
        s = WILL.stance(g.world(feel(st, n, ("anger", g.pc, i))), st["entities"][n]).score
        if prev is not None:
            assert s <= prev + 1e-9, i                       # more anger never raises willingness
            worst = max(worst, prev - s)
        prev = s
    assert worst < 0.1
    for lo in (19.99, 44.99):
        a = WILL.stance(g.world(feel(st, n, ("anger", g.pc, lo))), st["entities"][n]).score
        b = WILL.stance(g.world(feel(st, n, ("anger", g.pc, lo + 0.02))), st["entities"][n]).score
        assert abs(a - b) <= 0.02, (lo, a, b)               # the grudge_at cliff (a 0.5 jump for 0.01) is gone


# ======================================================================================================
# INV-3  a threat never buys  (BEH7-04: by construction, not by a margin between two weights)
# ======================================================================================================

KINDS = (("lend", None, 5), ("help", None, 1), ("keep_secret", None, 1), ("sell", "ale", 1))


def test_inv3_threat_plans_never_comply(g, act):
    act("threat")
    seen = set()
    for traits in ({}, {"assertiveness": 2, "pride": 2}, {"assertiveness": -2, "caution": 2}, {"temper": 2}, {"sociability": 2}):
        for slant in ("neutral", "suspicious", "bitter", "hopeful"):
            for ax in ({}, {"affection": 1, "trust": 1}, {"affection": 2, "trust": 2}, {"resentment": 2, "trust": -2}):
                for text in ("hand over the ale or else", "tell me your secret or you will regret it", "lend me five copper or I burn this inn"):
                    st, n = persona(g, "innkeeper", traits=traits, psychology={"slant": slant})
                    p = P(g, bond(st, n, g.pc, **ax), n, text)
                    seen.add(p.act)
                    assert p.act not in ("decide", "reveal") and not p.events and not p.claims and p.decision is None, (p.act, ax, text)
    assert len(seen) >= 2


def test_inv3_a_real_threat_lowers_every_decide_score(g):
    for ax in ({"count": 0}, {"affection": 1, "trust": 1}, {"affection": 2, "trust": 2}):
        for kind, item, qty in KINDS:
            st, n = lend_state(g, **ax)
            w = g.world(st)
            w.turn = 5
            before = PSY.decide(w, n, kind, item, qty).score
            st2, _ = speak(g, st, n, "threat")
            w2 = g.world(st2)
            w2.turn = 5
            assert PSY.decide(w2, n, kind, item, qty).score <= before + 1e-9, (ax, kind)


def test_inv3_threat_never_raises_a_decide_score_under_any_weights(g, monkeypatch):
    """The sign of what a threat leaves behind (more fear of the PC, less respect for them) is fixed in code: no
    choice of weights, however hostile to the design, makes being threatened a reason to say yes."""
    rnd = random.Random(3)
    W = PSY.PS["weights"]
    for _ in range(40):
        for k in ("fear", "respect"):
            monkeypatch.setitem(W, k, rnd.uniform(-1.0, 1.0))
        for fear, respect in ((0, 0), (1, 1), (2, 0), (0, -2), (1, 2)):
            for kind, item, qty in KINDS:
                st, n = lend_state(g, affection=1, trust=1, fear=fear, respect=respect)
                st2, _ = lend_state(g, affection=1, trust=1, fear=min(3, fear + 1), respect=max(-3, respect - 1))
                w, w2 = g.world(st), g.world(st2)
                w.turn = w2.turn = 5
                assert PSY.decide(w2, n, kind, item, qty).score <= PSY.decide(w, n, kind, item, qty).score + 1e-9, (W["fear"], W["respect"], fear, respect)


# ======================================================================================================
# INV-4  authorization (batch R7-I owns request routing; this must hold once it lands)
# ======================================================================================================

def test_inv4_a_remark_that_is_not_a_request_never_decides(g, act):
    act("statement")
    for t in ("lend", "borrow", "spare", "rent", "lodger", "heal me", "tell no one", "not a word", "sell me", "take me to"):
        st, n = lend_state(g, affection=2, trust=2)
        p = P(g, st, n, f"my brother would never {t} anything")
        assert not p.events and p.act != "decide", t


# ======================================================================================================
# INV-5  purity
# ======================================================================================================

def test_inv5_plan_is_a_pure_function_of_its_inputs(g, act):
    for a in ("question", "insult", "threat", "thanks", "request", "statement", "flattery"):
        act(a)
        st, n = lend_state(g, affection=1, trust=1)
        text = "could you lend me 5 copper" if a == "request" else FILL
        assert P(g, st, n, text, turn=9) == P(g, st, n, text, turn=9), a


# ======================================================================================================
# INV-6  stability (BEH7-05, BEH7-02: noise is per sitting and request, never per turn)
# ======================================================================================================

def test_inv6_a_decision_is_stable_across_turns_when_nothing_changed(g):
    rnd = random.Random(6)
    unstable = 0
    for _ in range(120):
        ax = {k: rnd.choice([0, 0, 0, 1, -1, 2]) for k in ("affection", "trust", "respect", "resentment")}
        tr = {"warmth": rnd.randint(-2, 2), "caution": rnd.randint(-2, 2)}
        st, n = lend_state(g, traits=tr, **ax)
        outs = set()
        for t in range(1, 21):
            w = g.world(st)
            w.turn = t
            outs.add(PSY.decide(w, n, "lend", None, 5).choice)
        unstable += len(outs) > 1
    assert unstable == 0


def test_inv6_a_new_sitting_may_decide_differently_but_one_sitting_may_not(g):
    """The draw is keyed by (sitting, request kind): across many sittings it varies (people are not clockwork)."""
    st, n = lend_state(g, affection=1, trust=0)
    seen = set()
    for sitting in range(60):
        w = g.world(st)
        w.turn = 5
        seen.add(PSY.decide(w, n, "lend", None, 5, sitting=sitting * 1000).score)
    assert len(seen) > 5
    w = g.world(st)
    assert len({PSY.decide(w, n, "lend", None, 5, sitting=777).score for _ in range(5)}) == 1


REPHRASINGS = ["could you lend me 5 copper", "would you loan me 5 copper for a while", "I need to borrow 5 copper",
               "may I borrow 5 copper from you", "I would like a loan of 5 copper", "can you spare 5 copper until market day"]


def test_inv6_rephrasing_a_refused_request_does_not_reroll_it(g):
    """BEH7-02: at affection 1, 90% of sittings got a loan within 12 rephrased asks. A refusal now stays one for the
    sitting, and the third ask of a kind ends the talk whatever the wording."""
    now_state = []
    for ax in ({"affection": 1}, {"affection": 1, "trust": 1}, {}, {"affection": 1, "resentment": 1}):
        for w_ in (-2, 0, 2):
            st, n = lend_state(g, traits={"warmth": w_, "caution": -w_}, **ax)
            t0 = st["clock"]
            hist, choices, acts = [], [], []
            for i, line in enumerate(REPHRASINGS):
                p = P(g, st, n, line, hist, turn=10 + 3 * i)
                acts.append(p.act)
                choices.append(p.decision["choice"] if p.decision else None)
                hist += [{"speaker": g.pc, "act": SP.classify(line), "topic": "", "text": line, "t": t0},
                         {"speaker": n, "act": p.act, "topic": p.topic_id, "text": "x", "t": t0, "claims": p.claims}]
            decided = [c for c in choices if c]
            assert len(set(decided)) <= 1, (ax, w_, choices)                 # one outcome per sitting and request
            assert "leave" in acts or "refuse" in acts, (ax, w_, acts)        # and the repeats end the talk
            now_state.append(acts)
    assert now_state


# ======================================================================================================
# INV-7  reason fidelity  (BEH7-06)
# ======================================================================================================

REASON_WEIGHT = {"trust": "trust", "affection": "affection", "respect": "respect", "resentment": "resentment", "warmth": "warmth_trait",
                 "caution": "caution_trait", "honesty": "honesty_trait", "gratitude": "gratitude", "anger": "anger",
                 "suspicion": "suspicion", "livelihood": "livelihood", "cost": "cost", "fear": "fear"}


def _contribution(g, st, n, kind, item, qty, key, monkeypatch):
    base = PSY.decide(_w(g, st), n, kind, item, qty).score
    monkeypatch.setitem(PSY.PS["weights"], REASON_WEIGHT[key], 0.0)
    return base - PSY.decide(_w(g, st), n, kind, item, qty).score


def _w(g, st):
    w = g.world(st)
    w.turn = 5
    return w


def test_inv7_the_first_stated_reason_is_the_largest_contributor(g, monkeypatch):
    rnd = random.Random(7)
    checked = 0
    for _ in range(150):
        ax = {k: rnd.choice([-2, -1, 0, 1]) for k in ("affection", "trust", "respect", "resentment", "fear")}
        tr = {k: rnd.randint(-2, 2) for k in ("warmth", "caution", "honesty")}
        kind, item, qty = rnd.choice(KINDS[:3])
        st, n = lend_state(g, traits=tr, **ax)
        if rnd.random() < 0.5:
            st = feel(st, n, ("anger", g.pc, rnd.choice([10, 30, 50])), ("suspicion", g.pc, rnd.choice([10, 40])))
        d = PSY.decide(_w(g, st), n, kind, item, qty)
        keys = [r for r in d.reasons if r in REASON_WEIGHT]
        if d.choice != "decline" or len(d.reasons) < 2 or len(keys) != len(d.reasons):
            continue
        with monkeypatch.context() as m:
            contrib = {}
            for k in keys:
                m.setitem(PSY.PS["weights"], REASON_WEIGHT[k], PSY.PS["weights"][REASON_WEIGHT[k]])
                contrib[k] = _contribution(g, st, n, kind, item, qty, k, m)
                m.undo()
        checked += 1
        top = min(contrib, key=lambda k: contrib[k])             # the most negative contribution decided it
        assert contrib[d.reasons[0]] <= contrib[top] + 1e-9, (d.reasons, contrib)
    assert checked >= 10


# ======================================================================================================
# INV-8  bounded abuse  (BEH7-03, BEH7-12: heat resets at most once per sitting)
# ======================================================================================================

def test_inv8_insult_apology_alternation_ends_the_talk(g, act):
    st, n = lend_state(g, affection=1, trust=1)
    now = st["clock"]
    hist, seq = [], []
    for i in range(10):
        a = "insult" if i % 2 == 0 else "apology"
        act(a)
        p = P(g, st, n, FILL, hist, turn=60 + i)
        seq.append(p.act)
        hist += [{"speaker": g.pc, "act": a, "topic": p.topic_id, "text": FILL, "t": now}, {"speaker": n, "act": p.act, "topic": p.topic_id, "text": "x", "t": now, "claims": []}]
    assert "leave" in seq[:8], seq


def test_inv8_heat_resets_once_per_sitting(g):
    w = g.world(g.state)
    now = w.now
    h = lambda a: {"speaker": w.pc, "act": a, "t": now}
    assert WILL.heat(w, [h("insult"), h("apology"), h("insult"), h("apology"), h("insult")], "insult") == 4 - 1   # one reset, then it accrues
    assert WILL.heat(w, [h("insult"), h("apology")], "insult") == 1                                              # the first apology still lands


# ======================================================================================================
# INV-9  no dead input
# ======================================================================================================

def test_inv9_every_relationship_axis_changes_the_stance(g):
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    dead = []
    for axn in REL.AXES:
        changed = False
        for key in itertools.product((-2, 0, 2), repeat=4):
            others = [a for a in REL.AXES if a != axn]
            scores = []
            for v in (-2, 2):
                set_axes(w, n, g.pc, **dict(zip(others, key)), **{axn: v})
                scores.append(WILL.stance(w, w.state["entities"][n]).score)
            if abs(scores[0] - scores[1]) > 1e-9:
                changed = True
                break
        if not changed:
            dead.append(axn)
    assert not dead, dead


@pytest.mark.parametrize("emotion,flag", [("fear", "threat"), ("fear", "masked"), ("fear", "public"), ("anger", "masked"), ("anger", "public")])
def test_inv9_every_expression_flag_changes_the_style_for_some_temperament(g, emotion, flag):
    from runtime import voice as VO
    rnd = random.Random(9)
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    for _ in range(4000):
        npc = dict(st["entities"][n])
        npc["traits"] = {k: rnd.randint(-2, 2) for k in NEUTRAL}
        off = VO.expression(npc, w, emotion, **{flag: False})
        on = VO.expression(npc, w, emotion, **{flag: True})
        if off["style"] != on["style"]:
            return
    pytest.fail(f"{flag} never changes how {emotion} shows")


def test_inv9_every_style_is_reachable_and_ties_are_stable(g):
    from runtime import voice as VO
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    rnd = random.Random(10)
    for emotion in ("fear", "anger"):
        seen = set()
        for _ in range(6000):
            npc = dict(st["entities"][n])
            npc["traits"] = {k: rnd.randint(-2, 2) for k in NEUTRAL}
            kw = dict(masked=rnd.random() < 0.5, public=rnd.random() < 0.5)
            if emotion == "fear":
                kw["threat"] = rnd.random() < 0.5
            seen.add(VO.expression(npc, w, emotion, **kw)["style"])
        assert seen == set(SR["expression"][emotion]["order"]), (emotion, seen)


# ======================================================================================================
# INV-10 / INV-12  earned trust is reciprocity over time, from a deed's provenance (BEH7-02, BEH7-10)
# ======================================================================================================

def test_inv10_a_loan_repaid_at_once_earns_no_secret_trust(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, count=3)
    for day in range(4):                                     # four cheap deeds on four days: trust rises, none of it is earned
        st = deed(g, st, n, day + 1, hold_minutes=1)
        st = wait(st, 1440)
    ax = REL.axes(st, n, g.pc)
    assert ax["trust"] >= 3
    assert WILL.confide_trust(st, n, g.pc) <= WR["clock_trust_cap"] < SR["trust_to_reveal_secret"]
    assert WILL.can_confide(g.world(st), n, SR["trust_to_reveal_secret"]) == (False, "trust")


def test_inv10_a_promise_held_for_days_and_then_kept_is_earned(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, count=3)
    for k in range(2):
        st = deed(g, st, n, k + 1, hold_minutes=5 * 1440)
        st = wait(st, 1440)
    assert REL.axes(st, n, g.pc)["trust"] == 2
    assert WILL.confide_trust(st, n, g.pc) == 2
    assert WILL.can_confide(g.world(st), n, SR["trust_to_reveal_secret"])[0]


def test_inv12_earned_status_comes_from_the_deed_cited_not_from_the_preceding_event(g):
    """A trust relate citing an event that is not a verifiable deed is not earned, whatever kind it was."""
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, count=3)
    st, e1 = ev(st, "claim", {"id": "CLM-900001", "statement": "x", "truth": "true", "sensitivity": "public", "about": n, "kind": "news"},
                [(n, "subject")])
    for d_ in range(3):
        code = next(x["code"] for x in reversed(st["events"]) if x["seq"] == e1["seq"])
        st, _ = ev(st, "relate", {"a": n, "b": g.pc, "axis": "trust", "delta": 1, "reason_code": code}, [(n, "actor"), (g.pc, "target")])
        st = wait(st, 1440)
    assert REL.axes(st, n, g.pc)["trust"] >= 2
    assert WILL.confide_trust(st, n, g.pc) <= WR["clock_trust_cap"]


# ======================================================================================================
# INV-11 / BEH7-09  the secret gate reads who is asked and what for
# ======================================================================================================

def test_inv11_the_gate_is_closed_when_coerced_resentful_or_unfond(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=2, trust=2)
    w = g.world(st)
    assert WILL.can_confide(w, n, 2) == (True, "")
    assert WILL.can_confide(w, n, 2, coerced=True) == (False, "coerced")
    assert WILL.can_confide(g.world(bond(st, n, g.pc, affection=2, trust=2, resentment=1)), n, 2)[0] is False
    assert WILL.can_confide(g.world(bond(st, n, g.pc, affection=0, trust=3)), n, 2) == (False, "affection")


def test_inv11_the_bar_depends_on_the_npc_and_the_secret(g):
    talker, careful = {"sociability": 2, "caution": -2}, {"caution": 1}
    psy = {"values": [], "fears": ["being found out"]}
    st_a, a = persona(g, "innkeeper", traits=talker)
    st_b, b = persona(g, "innkeeper", traits=careful, psychology=psy)
    assert a == b
    claim = {"id": "CLM-X", "sensitivity": "secret", "kind": "shame", "about": a}
    need = lambda st, c: WILL.confide_need(g.world(st), a, SR["trust_to_reveal_secret"], c)
    assert need(st_a, claim) < need(st_b, claim)                                   # the reckless talker needs less than the careful one
    assert need(st_b, claim) > need(st_b, {**claim, "kind": "fear"})                # a shaming secret needs more than a fright
    assert need(st_a, None) <= need(st_a, claim)
    st_b = bond(st_b, b, g.pc, affection=2, trust=2)
    st_a = bond(st_a, a, g.pc, affection=2, trust=2)
    assert WILL.can_confide(g.world(st_a), a, SR["trust_to_reveal_secret"], claim=claim)[0]
    assert not WILL.can_confide(g.world(st_b), b, SR["trust_to_reveal_secret"], claim=claim)[0]


def test_inv11_a_fear_that_matches_the_secret_raises_the_bar(g):
    plain, fearful = {"values": [], "fears": ["poverty"]}, {"values": [], "fears": ["being found out", "losing standing"]}
    claim = {"id": "CLM-X", "sensitivity": "secret", "kind": "guilt", "about": "x"}
    st1, n = persona(g, "innkeeper", psychology=plain)
    st2, _ = persona(g, "innkeeper", psychology=fearful)
    assert WILL.confide_need(g.world(st2), n, 2, claim) > WILL.confide_need(g.world(st1), n, 2, claim)


# ======================================================================================================
# INV-13 reversibility, BEH7-03 proportionate insults, BEH7-04 a threat leaves a trace
# ======================================================================================================

def _snap(g, st, n):
    s = stance_of(g, st, n)
    return s.stage, tuple(WILL.willing(s, x) for x in SUBJECTS)


@pytest.mark.parametrize("ax", [{"affection": 1, "trust": 1}, {"affection": 2, "trust": 2}, {"count": 6}])
def test_inv13_insult_then_apology_returns_stage_and_willingness(g, ax):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, **ax)
    before = _snap(g, st, n)
    st, _ = speak(g, st, n, "insult")
    st = wait(st, 5)
    st, _ = speak(g, st, n, "apology")
    st = wait(st, 60 * 24)
    assert REL.axes(st, n, g.pc)["respect"] >= 0                  # the apology repairs the respect the insult cost
    assert _snap(g, st, n) == before


EXTREME = [{}, {"temper": 2, "pride": 2}, {"temper": -2, "pride": -2}, {"temper": 2, "pride": -2}, {"assertiveness": 2, "pride": 2, "temper": 2}]


@pytest.mark.parametrize("ax", [{"affection": 1, "trust": 1}, {"affection": 2, "trust": 2}, {"affection": 3, "trust": 3}])
@pytest.mark.parametrize("traits", EXTREME)
def test_beh7_03_one_insult_never_drops_a_friend_to_estranged(g, ax, traits):
    st, n = persona(g, "innkeeper", traits=traits)
    st = bond(st, n, g.pc, **ax)
    st, _ = speak(g, st, n, "insult")
    s = stance_of(g, st, n)
    assert s.stage not in ("estranged", "rival", "enemy", "betrayed"), s
    assert REL.axes(st, n, g.pc)["resentment"] == 0


def test_beh7_03_an_insult_is_proportionate_and_trait_modulated(g):
    drops = {}
    for name, traits in (("meek", {"temper": -2, "pride": -2}), ("hot", {"temper": 2, "pride": 2})):
        for stage, ax in (("stranger", {"count": 6}), ("friend", {"affection": 1, "trust": 1}), ("close", {"affection": 2, "trust": 2})):
            st, n = persona(g, "innkeeper", traits=traits)
            st = bond(st, n, g.pc, **ax)
            before = stance_of(g, st, n).score
            st, _ = speak(g, st, n, "insult")
            drops[(name, stage)] = before - stance_of(g, st, n).score
    assert all(d > 0 for d in drops.values()), drops                                       # an insult always costs something
    assert all(d < 2.0 for d in drops.values()), drops                                     # and is never the 3.4-point cliff
    for stage in ("stranger", "friend", "close"):
        assert drops[("hot", stage)] >= drops[("meek", stage)], (stage, drops)               # the proud and hot-tempered take more offence
    assert drops[("hot", "stranger")] > drops[("meek", "stranger")]                         # temperament decides where there is no cushion
    for name in ("meek", "hot"):
        assert drops[(name, "close")] <= drops[(name, "stranger")] + 1e-9, drops            # a proven bond cushions it


def test_beh7_03_repeated_insults_to_a_friend_wear_the_bond_down(g):
    st, n = persona(g, "innkeeper", traits={"temper": 1, "pride": 1})
    st = bond(st, n, g.pc, affection=1, trust=1)
    scores = []
    for i in range(6):
        st, _ = speak(g, st, n, "insult")
        st = wait(st, 1440)
        scores.append(stance_of(g, st, n).score)
    assert scores == sorted(scores, reverse=True) and scores[-1] < scores[0]
    assert stance_of(g, st, n).stage in ("estranged", "rival", "enemy")                   # in the end it does cost the friendship


def test_beh7_03_respect_is_read(g):
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    set_axes(w, n, g.pc, affection=1, trust=1)
    hi = WILL.stance(w, st["entities"][n]).score
    set_axes(w, n, g.pc, affection=1, trust=1, respect=-2)
    assert WILL.stance(w, st["entities"][n]).score < hi


def test_beh7_04_a_threat_leaves_a_lasting_trace_on_a_friend(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=1)
    before = stance_of(g, st, n)
    st, _ = speak(g, st, n, "threat")
    after = stance_of(g, st, n)
    assert after.score < before.score
    later = stance_of(g, wait(st, 3 * 1440), n)
    assert later.score < before.score                                                      # not gone when the feeling fades
    assert WILL.willing(before, "fear") and not WILL.willing(after, "fear")


def test_beh7_04_threat_is_no_longer_a_dead_input(g):
    from runtime import voice as VO
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    assert VO.expression(st["entities"][n], w, "fear", threat=True)["style"] != "" and WILL  # smoke; the property is INV-9


# ======================================================================================================
# BEH7-12  one definition of a sitting; BEH7-02 decide is not exempt from patience
# ======================================================================================================

def test_beh7_12_the_sitting_is_the_conversation_chain(g):
    st, n = persona(g, "innkeeper")
    w = g.world(st)
    now = w.now
    rows = [{"speaker": w.pc, "act": "question", "t": now - dt} for dt in (500, 400, 300, 200, 100, 10)]
    assert WILL.sitting(w, rows) == SP.conversation(rows, now, None)                      # no gap over 120: one long sitting
    assert len(WILL.sitting(w, rows)) == 6
    gap = [{"speaker": w.pc, "act": "question", "t": now - dt} for dt in (400, 390, 150, 140, 60, 10)]
    assert WILL.sitting(w, gap) == SP.conversation(gap, now, None)
    assert len(WILL.sitting(w, gap)) == 4                                                  # the 240-minute pause starts a new sitting


def test_beh7_12_a_long_sitting_is_not_reset_by_the_sliding_window(g):
    st, n = persona(g, "innkeeper", traits={"sociability": -2, "warmth": -2, "temper": 2})
    w = g.world(st)
    now = w.now
    rows = [{"speaker": w.pc, "act": "question", "t": now - 100 * k} for k in range(9, 0, -1)]      # one question every 100 minutes
    assert WILL.spent(w, rows, "question") == 10


def test_beh7_02_a_request_is_not_exempt_from_patience(g, act):
    st, n = lend_state(g, traits={"sociability": -2, "warmth": -1, "temper": 2}, affection=2, trust=2)
    now = st["clock"]
    w = g.world(st)
    budget, _ = WILL.patience(w, st["entities"][n], WILL.stance(w, st["entities"][n]))
    asked = [{"speaker": g.pc, "act": "question", "topic": "", "text": f"what news {i}?", "t": now} for i in range(budget)]
    act("request")
    p = P(g, st, n, "could you lend me 5 copper", asked)
    assert p.act in ("leave", "refuse") and not p.events and p.decision is None
    p0 = P(g, st, n, "could you lend me 5 copper", [])                                    # the same ask, fresh sitting: it is heard
    assert p0.act in ("decide", "offer_terms")     # R7-I: an agreed loan is offered as terms, taken on a later yes


# ======================================================================================================
# BEH7-11  share_news obeys the stance and does not displace an answer
# ======================================================================================================

def _newsy(g_):
    for inn in [e for e in g_.state["entities"].values() if e.get("role") == "innkeeper"]:
        from runtime import codex as CDX
        if CDX.news_for(g_.state, inn["id"], g_.pc, g_.state["clock"]):
            return inn["id"]
    return None


def test_beh7_11_share_news_follows_the_stance(act):
    g2 = game("beh7")
    n0 = _newsy(g2)
    assert n0, "fixture seed has no newsy innkeeper"
    for lab, ax in (("enemy", dict(resentment=2, trust=-2, count=6)), ("rival", dict(resentment=1, count=6))):
        for a in ("thanks", "apology", "flattery", "question", "request", "statement", "greet"):
            act(a)
            st, n = persona(g2, "innkeeper")
            st = bond(st, n, g2.pc, **ax)
            assert P(g2, st, n).act != "share_news", (lab, a)
    for a in ("thanks", "apology", "flattery", "request"):
        act(a)
        st, n = persona(g2, "innkeeper")
        st = bond(st, n, g2.pc, affection=2, trust=2, count=6)
        assert P(g2, st, n).act != "share_news", ("a reply to the line stands", a)
    act("greet")
    st, n = persona(g2, "innkeeper")
    st = bond(st, n, g2.pc, affection=2, trust=2, count=6)
    assert P(g2, st, n).act == "share_news"                                                # a friend greeting: their own news first


# ======================================================================================================
# INV-14  different NPCs behave differently
# ======================================================================================================

def _lattice(seed, n):
    rnd = random.Random(seed)
    out = [dict.fromkeys(NEUTRAL, v) for v in (-2, 0, 2)]
    out += [{k: rnd.randint(-2, 2) for k in NEUTRAL} for _ in range(n)]
    return out


@pytest.mark.parametrize("a", ["insult", "threat"])
def test_inv14_a_hostile_line_is_answered_in_more_than_one_way(g, act, a):
    act(a)
    acts = set()
    for traits in _lattice(14, 80):
        st, n = persona(g, "innkeeper", traits=traits)
        acts.add(P(g, bond(st, n, g.pc, affection=1, trust=1), n).act)
    assert len(acts) >= 2, acts


def test_inv14_flattery_is_not_received_the_same_by_everyone(g, act):
    act("flattery")
    outs = set()
    for traits in _lattice(15, 40):
        st, n = persona(g, "innkeeper", traits=traits)
        p = P(g, bond(st, n, g.pc, affection=1), n)
        outs.add((p.act, p.say))
    assert len(outs) >= 2


@pytest.mark.parametrize("kind,item,qty", KINDS[:3])
def test_inv14_each_request_kind_is_decided_both_ways_by_someone(g, kind, item, qty):
    choices = set()
    for ax in ({"affection": 1}, {"affection": 1, "trust": 1}, {"trust": 1}, {"affection": 2}, {"affection": 1, "trust": -1}):
        for traits in _lattice(16, 40):
            st, n = lend_state(g, traits=traits, **ax)
            w = g.world(st)
            w.turn = 5
            choices.add(PSY.decide(w, n, kind, item, qty).choice)
    assert len(choices) >= 2, choices


# ======================================================================================================
# INV-15  mutation controls: zero each weight; some output must change or the weight is declared inert
# ======================================================================================================

PSY_INERT = {}                                                # a weight listed here must be shown inert below
WILL_INERT = {}


def _decide_fingerprint(g):
    out = []
    rnd = random.Random(15)
    for i in range(70):
        ax = {k: rnd.choice([-2, -1, 0, 1, 2]) for k in ("affection", "trust", "respect", "resentment", "fear")}
        tr = {k: rnd.choice([-2, 0, 2]) for k in ("warmth", "caution", "honesty")}
        for kind, item, qty in KINDS:
            st, n = lend_state(g, traits=tr, **ax)
            if i % 2:
                st = feel(st, n, ("gratitude", g.pc, 50), ("anger", g.pc, 40), ("suspicion", g.pc, 40))
            w = g.world(st)
            w.turn = 5
            d = PSY.decide(w, n, kind, item, qty)
            out.append((d.choice, d.score))
    return out


@pytest.mark.parametrize("key", sorted(PSY.PS["weights"]))
def test_inv15_zeroing_a_psychology_weight_changes_some_decision(g, monkeypatch, key):
    base = _decide_fingerprint(g)
    monkeypatch.setitem(PSY.PS["weights"], key, 0.0)
    assert _decide_fingerprint(g) != base or key in PSY_INERT, f"{key} has no reader"


def _stance_fingerprint(g):
    out = []
    rnd = random.Random(16)
    for i in range(140):
        ax = {k: rnd.choice([-2, -1, 0, 1, 2]) for k in REL.AXES}
        tr = {k: rnd.choice([-2, 0, 2]) for k in ("sociability", "caution", "warmth", "temper")}
        st, n = persona(g, "innkeeper", traits=tr, psychology={"slant": rnd.choice(["neutral", "suspicious", "bitter", "hopeful"]),
                                                              "values": rnd.sample(["loyalty", "mercy", "pride", "safety", "family"], 2)})
        npc = st["entities"][n]
        variant = i % 7                                     # the structure the axes do not say, and what moves patience
        if variant == 1:
            npc["partner"] = g.pc
        elif variant == 2:
            npc["kin_of"] = g.pc
        elif variant == 3:
            st["open_items"] = {**st["open_items"], "OI-999999": {"id": "OI-999999", "kind": "promise", "status": "broken", "holder": g.pc, "counterparty": n}}
        elif variant == 4:
            npc["role"] = "steward"
        st = bond(st, n, g.pc, **ax)
        if variant == 5:
            st = feel(st, n, ("grief", None, 70))
        elif variant == 6:
            st = feel(st, n, ("relief", None, 70))
        elif i % 2:
            st = feel(st, n, ("anger", g.pc, 35))
        w = g.world(st)
        s = WILL.stance(w, st["entities"][n])
        told = [{"speaker": g.pc, "act": "statement", "t": w.now}] * 3
        out.append((s.score, WILL.patience(w, st["entities"][n], s), WILL.spent(w, told, "question")))
    return out


def _flatten(d, prefix=""):
    for k, v in d.items():
        if k.startswith("_"):
            continue
        if isinstance(v, dict):
            yield from _flatten(v, f"{prefix}{k}.")
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            yield f"{prefix}{k}"


STANCE_KEYS = [k for k in _flatten({x: WR[x] for x in ("stage_score", "axis_weights", "trait_weights", "slant_score", "value_terms", "patience", "grudge_cost_max") if x in WR})
               if not k.endswith((".min", "night_factor")) and k != "stage_score.customer"]    # night needs the clock; a customer needs the index's shared history


def _set(d, path, val):
    *head, last = path.split(".")
    for h in head:
        d = d[h]
    old = d[last]
    d[last] = val
    return old


@pytest.mark.parametrize("path", STANCE_KEYS)
def test_inv15_zeroing_a_willingness_constant_changes_some_stance(g, path):
    base = _stance_fingerprint(g)
    old = _set(WR, path, 0.0)
    try:
        changed = _stance_fingerprint(g) != base
    finally:
        _set(WR, path, old)
    assert changed or path in WILL_INERT, f"{path} has no reader"
