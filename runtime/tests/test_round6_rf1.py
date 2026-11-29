"""Round 6 review fixes, batch RF1: speech, recall and willingness (RV6-02/03/04/10/12/13/14/15/16/17/21/24/25).

Every fixture is built from events through the real projector (Game.play, or staged events applied by project.apply and
committed as a turn). Oracles come from the event history and state (who gave what to whom, who is where, which belief
is open), not from the code under test. Each finding has fresh variations beyond the review's own probes.
"""
import re

import pytest

from runtime import affect as AFF, autonomy as AUT, mechanics as M, portrait as POR, project, recall as RCL
from runtime import speech as SP, willing as WILL
from runtime.tests.test_round6_a_answers import Stager, copper, go_to, mk, next_claim, role, say, short, wait_days
from runtime.tests.test_round6_a_answers import plan as plan_g
from runtime.tests.test_round6_b_willingness import bond, feel, game, own_secret, persona, private
from runtime.tests.test_round6_b_willingness import plan as plan_s

DAY = 1440


def ent(g, k):
    return g.state["entities"][k]


def ask(g, k, text):
    """One played line to `k`; the speech plan the engine built for it."""
    go_to(g, k)
    g.play(f'say "{text}" to {short(g, k)}')
    c = g.store.get_meta("last_contract")["contract"]
    return next((b["speech"] for b in c["beats"] if b.get("speech")), {})


def events_of(g, kind):
    """The committed events of a kind, from the store: the oracle for what happened."""
    import json
    return [json.loads(b) for (b,) in g.store.db.execute("SELECT body FROM event WHERE json_extract(body, '$.kind')=? ORDER BY seq", (kind,))]


def pay_transfer(st, frm, to, qty, why=None, itype="copper"):
    g = st.g
    a, b = st.staged["entities"][frm]["inventory"].get(itype, 0), st.staged["entities"][to]["inventory"].get(itype, 0)
    p = {"itype": itype, "qty": qty, "from": frm, "to": to} | ({"for": why} if why else {})
    return st.add("transfer", p, changes=[(frm, f"inventory.{itype}", "inc", a, a - qty), (to, f"inventory.{itype}", "inc", b, b + qty)],
                  parts=[(frm, "actor"), (to, "target")], summary=f"{st.staged['entities'][frm]['name']} hands {qty} {itype} to "
                  f"{st.staged['entities'][to]['name']}", loc=st.staged["entities"][frm].get("loc"), salience=2)


TAUT = re.compile(r"\b(the [a-z][\w' -]*?) (?:is|was) \1(?![\w'])", re.I)


# ================================================================ RV6-02: a premise must match a remembered event

@pytest.fixture(scope="module")
def shopper():
    """The PC only ever bought from this seller (real play: two purchases) and gave the seller a gift; nothing else."""
    mp = pytest.MonkeyPatch()
    from runtime import security as SEC, cost as COST
    mp.setattr(SEC, "rate_ok", lambda *a, **k: True)
    mp.setattr(COST, "admit", lambda *a, **k: None)
    g = mk("rf1shop")
    k = role(g, "stallholder")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    g.play(f"buy bread from {short(g, k)}")
    g.play(f"buy bread from {short(g, k)}")
    g.play(f"give 1 copper to {short(g, k)}")
    g.play("wait 2 days")
    yield g, k
    mp.undo()


@pytest.mark.parametrize("q", ["do you remember lending me some coin?", "you lent me money once, remember?",
                               "remember when I borrowed from you?", "do you remember the gift you gave me?",
                               "remember when I paid you back?", "did you ever strike me?", "do you remember when you promised me a room?"])
def test_rv602_false_premise_with_a_cue_word_is_not_remembered(shopper, q):
    """Fresh false premises: the cue word (lend, borrow, gift, pay back, strike, promise) names a kind of event that
    never passed between them in that direction. Oracle: the committed transfers are purchases and one gift FROM the PC."""
    g, k = shopper
    pc = g.pc
    assert not [e for e in events_of(g, "transfer") if e["payload"].get("from") == k and e["payload"].get("to") == pc
                and e["payload"].get("itype") == "copper"]                           # the seller never handed the PC coin
    assert not [e for e in events_of(g, "promise")] and not events_of(g, "damage")
    p = plan_g(g, k, q)
    assert p.act == "dont_know", (q, p.act, p.say)
    assert not p.say.startswith("remembers:")


@pytest.mark.parametrize("q", ["do you remember the coin I gave you?", "remember the gift I gave you?", "do you remember me buying bread?"])
def test_rv602_the_true_premise_in_the_other_direction_is_remembered(shopper, q):
    """Neighbouring behaviour: the same cue words with the roles that did happen are remembered, from the event."""
    g, k = shopper
    p = plan_g(g, k, q)
    assert p.act == "answer" and p.say.startswith("remembers:"), (q, p.act, p.say)
    assert "bread" in p.say or "1 copper" in p.say or "gives" in p.say, p.say


@pytest.fixture(scope="module")
def owed():
    from runtime.tests.test_round6_a_answers import _loan, _module_patch
    mp = _module_patch()
    yield _loan("rf1ow")
    mp.undo()


@pytest.mark.parametrize("q,true", [("do you remember that I owe you?", True), ("you helped me out with money once, remember?", True),
                                    ("did I ever pay you back?", False), ("do you remember when I lent you money?", False),
                                    ("remember when you borrowed from me?", False), ("do you remember when you promised me a horse?", False)])
def test_rv602_who_lent_to_whom_decides(owed, q, true):
    """One real loan (the NPC lent the PC 5 copper; the promise to repay was broken). The same words with the roles
    reversed are a false premise. Oracle: the promise record (holder = the PC, counterparty = the lender)."""
    g, k, oid = owed
    item = g.state["open_items"][oid]
    assert item["holder"] == g.pc and item["counterparty"] == k
    p = plan_g(g, k, q)
    assert (p.act in ("answer", "deny")) is true, (q, p.act, p.say)
    if true:
        assert "Repay 5 copper" in p.say or "5 copper" in p.say, p.say


def test_rv602_a_loan_to_someone_else_is_not_a_loan_to_the_pc():
    """The NPC lent coin to a neighbour (staged through the projector): asked about 'the money you lent me' they do not
    remember; asked about lending to the neighbour, they do."""
    g = mk("rf1nb")
    k, other = role(g, "innkeeper"), role(g, "stallholder")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    pay_transfer(st, k, other, 4, why="loan")
    wait_days(st, 2)
    st.commit()
    for q in ("do you remember the money you lent me?", "you loaned me four copper, remember?", "did you lend me coin last week?"):
        p = plan_g(g, k, q)
        assert p.act == "dont_know", (q, p.act, p.say)
    p = plan_g(g, k, "do you remember lending coin to the stallholder?")
    assert p.act == "answer" and "4 copper" in p.say, p.say


def test_rv602_a_three_letter_word_is_a_premise():
    """'the ale' is content: with no memory of ale the answer is not the most salient memory."""
    g = mk("rf1ale")
    k = role(g, "innkeeper")
    go_to(g, k)
    g.play(f'say "the roads were muddy coming in" to {short(g, k)}')
    g.play("wait 1 day")
    p = plan_g(g, k, "do you remember anything about the ale?")
    assert p.act == "dont_know", (p.act, p.say)
    p = plan_g(g, k, "do you remember what I said about the roads?")
    assert p.act == "answer" and "muddy" in p.say, p.say


def test_rv602_past_question_about_a_loan_is_not_a_request_for_one(shopper):
    """'did you lend me any coin?' asks about the past; it must not open a lending decision."""
    g, k = shopper
    for q in ("did you lend me any coin?", "did you ever lend me money?", "have you lent me anything?"):
        p = plan_g(g, k, q)
        assert p.act != "decide" and not p.events, (q, p.act, p.say)


# ================================================================ RV6-03: this conversation is not a memory

def test_rv603_the_pcs_own_questions_are_never_the_memory():
    g = mk("rf1q")
    k = role(g, "stallholder")
    go_to(g, k)
    asked = ["do you remember my brother?", "you helped me when I was broke, remember?", "do you remember my sister's wedding?"]
    for q in asked:
        sp = ask(g, k, q)
        assert sp["act"] == "dont_know", (q, sp)
        assert not any(a.lower()[:20] in (sp.get("say") or "").lower() for a in asked), sp
    sp = ask(g, k, "do you remember my brother?")                       # asked twice: the first asking is not the memory
    assert sp["act"] == "dont_know" and "brother" not in sp.get("say", ""), sp


def test_rv603_what_was_said_a_moment_ago_is_recalled_as_just_now():
    g = mk("rf1j")
    k = role(g, "innkeeper")
    go_to(g, k)
    ask(g, k, "I am looking for my sister Maud")
    sp = ask(g, k, "do you remember what I said about my sister?")
    assert sp["act"] == "answer" and "just now" in sp["say"] and "Maud" in sp["say"], sp


def test_rv603_do_you_remember_me_mid_talk_with_no_past():
    g = mk("rf1m")
    k = role(g, "stallholder")
    go_to(g, k)
    for q in ("where is the market?", "what news?", "how much is the bread?"):
        ask(g, k, q)
    sp = ask(g, k, "do you remember me?")
    assert "where is the market" not in sp.get("say", "") and "what news" not in sp.get("say", ""), sp
    assert sp["act"] in ("answer", "dont_know")


# ================================================================ RV6-04: coercion belongs to the sitting

def _friend_with_secret(seed="r6s"):
    """A close friend alone with the PC, holding a secret of their own: asked plainly, they confide it."""
    g = game(seed)
    npc, secret = own_secret(g)
    st = private(g, bond(g.state, npc, g.pc, affection=3, trust=3, respect=2), npc)
    return g, st, npc, secret


def _line(g, st, text, act=None, dt=0):
    return {"speaker": g.pc, "act": act or SP.stored_act(text), "topic": "", "text": text, "t": st["clock"] - dt}


def _reply(st, npc, act="answer", dt=0):
    return {"speaker": npc, "act": act, "topic": "", "text": "x", "t": st["clock"] - dt}


def test_rv604_control_a_friend_asked_plainly_confides():
    g, st, npc, secret = _friend_with_secret()
    p = plan_s(g, st, npc, "are you hiding something? " + secret["statement"][:60])
    assert p.act == "reveal", (p.act, p.say)


@pytest.mark.parametrize("earlier", [["Tell me what you know or I'll break your arm."],
                                     ["Tell me what you know or I'll break your arm.", "sorry, I didn't mean that", "thank you"],
                                     ["It would be a shame if someone found out about you."],
                                     ["Answer me or I will burn your house down.", "what is the weather like?", "how much is a room?"]])
def test_rv604_a_threat_earlier_in_the_sitting_blocks_the_reveal(earlier):
    """A threat (or a veiled one) anywhere earlier in this sitting, even followed by an apology or small talk, closes
    the secret for the rest of it. Oracle: the history rows themselves (the threat line is there, within the sitting)."""
    g, st, npc, secret = _friend_with_secret()
    hist = []
    for i, line in enumerate(earlier):
        hist += [_line(g, st, line, dt=10 - i), _reply(st, npc, dt=10 - i)]
    assert any(SP.classify(h["text"]) == "threat" or SP.veiled(h["text"]) for h in hist if h["speaker"] == g.pc)
    p = plan_s(g, st, npc, "please, are you hiding something? " + secret["statement"][:60], hist)
    assert p.act not in ("reveal", "not_here") and not p.claims, (p.act, p.say)
    assert secret["statement"][:30] not in p.say


def test_rv604_fear_of_the_pc_blocks_the_reveal_without_a_threat_line():
    """The NPC is afraid of the PC (an affect trace toward the PC at or above nudge_at): nothing is confided to them."""
    g, st, npc, secret = _friend_with_secret()
    afraid = feel(st, npc, ("fear", g.pc, AFF.AF["nudge_at"] + 10))
    p = plan_s(g, afraid, npc, "are you hiding something? " + secret["statement"][:60])
    assert p.act not in ("reveal", "not_here") and not p.claims, (p.act, p.say)
    mild = feel(st, npc, ("fear", g.pc, max(1, AFF.AF["nudge_at"] - 15)))   # a faint unease is not coercion
    assert plan_s(g, mild, npc, "are you hiding something? " + secret["statement"][:60]).act == "reveal"


def test_rv604_a_threat_in_an_earlier_sitting_does_not_close_today():
    """Neighbouring behaviour: yesterday's threat (outside this sitting) does not decide today; the bond does."""
    g, st, npc, secret = _friend_with_secret()
    old = [_line(g, st, "Tell me what you know or I'll break your arm.", dt=600), _reply(st, npc, dt=600)]
    p = plan_s(g, st, npc, "are you hiding something? " + secret["statement"][:60], old)
    assert p.act == "reveal", (p.act, p.say)


def _trusting(st, k, pc, n=3, earned=True):
    """`n` deeds by the PC, each followed by a point of trust and affection that cites it. Earned: a promise to the NPC,
    kept (the engine's promise_kept bond). Not earned (`earned=False`): a 1-copper gift (RF1b: gifts do not buy secrets)."""
    if earned:                                           # R7 BEH7-02: a promise kept the moment it is made earns nothing; they are held a day
        for i in range(n):
            st.add("promise", {"id": f"OI-0077{i:02d}", "holder": pc, "counterparty": k, "wording": f"Fetch water for them ({i})."},
                   parts=[(pc, "actor"), (k, "target")], summary="an obligation is made")
        st.commit()
        st.g.play("wait 24 hours")                       # played, so the world keeps up with the day
        st.staged, st.cursor = st.g.state, st.g.state["clock"]
    for i in range(n):
        if earned:
            oid = f"OI-0077{i:02d}"
            st.add("fulfil", {"item_id": oid}, parts=[(pc, "actor"), (k, "target")], summary="a promise is kept", salience=2)
        else:
            pay_transfer(st, pc, k, 1)
        c = st.code()
        for ax in ("trust", "affection"):
            st.add("relate", {"a": k, "b": pc, "axis": ax, "delta": 1, "reason_code": c}, parts=[(k, "actor"), (pc, "target")],
                   vis="private", causes=[c])


def _alone(g, k):
    for x, e in list(g.state["entities"].items()):                      # alone with the PC
        if e.get("type") == "npc" and e.get("loc") == ent(g, k)["loc"] and x != k:
            g.state["entities"][x] = dict(e, loc="LOC-NOWHERE")


def test_rv604_the_gate_reads_the_whole_sitting_as_the_engine_records_it():
    """Played turns: a threat, then small talk, then a polite ask, to a trusted friend in private."""
    g = mk("rf1thr")
    k, other = role(g, "innkeeper"), role(g, "stallholder")
    from runtime import relationships as RLS                 # D5: not the innkeeper's own spouse or betrothed, whom loyalty shields
    if RLS.loyalty(g.state, k, other) >= RLS.RL["loyalty_protects_at"]:
        other = next(x for x, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and x != k
                     and RLS.loyalty(g.state, k, x) < RLS.RL["loyalty_protects_at"])
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    _trusting(st, k, g.pc)
    cl = next_claim(st.staged)
    st.add("claim", {"id": cl, "statement": "the stallholder waters the vinegar and sells it as wine", "truth": "true", "sensitivity": "secret",
                     "about": other, "kind": "secret"}, summary="claim")
    st.add("learn", {"entity": k, "claim_id": cl, "route": "witnessed"}, parts=[(k, "actor")])
    st.commit()
    _alone(g, k)
    q = "what do you know about the stallholder watering the vinegar?"
    assert SP.plan(g.world(), k, q, None, 50, g.history(k)).act == "reveal"          # control: the gate is open
    ask(g, k, "Tell me everything or I'll break your arm.")
    _alone(g, k)
    ask(g, k, "how is the weather?")
    _alone(g, k)
    p = SP.plan(g.world(), k, "please, " + q, None, 60, g.history(k))
    assert p.act != "reveal" and cl not in p.claims, (p.act, p.say)


# ================================================================ RV6-21: memory answers pass the same secret gates

def _overheard(seed="rf1ov", trusted=False):
    """A neighbour tells the innkeeper her own secret (an utterance carrying the claim); the PC was not there."""
    g = mk(seed)
    k, n = role(g, "innkeeper"), role(g, "stallholder")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    cl = next_claim(st.staged)
    st.add("claim", {"id": cl, "statement": "the stallholder skims the poor box at the chapel", "truth": "true", "sensitivity": "secret",
                     "about": n, "kind": "secret"}, summary="claim")
    st.add("learn", {"entity": n, "claim_id": cl, "route": "innate"}, parts=[(n, "actor")])
    say(st, n, k, "I skim the poor box at the chapel. Don't tell a soul.", act="reveal", claims=[cl], salience=3)
    st.add("learn", {"entity": k, "claim_id": cl, "route": f"told_by:{n}"}, parts=[(k, "actor")])
    if trusted:
        _trusting(st, k, g.pc)
    wait_days(st, 0.2)
    st.commit()
    return g, k, n, cl


@pytest.mark.parametrize("q", ["do you remember anything about the poor box?", "do you remember what was said about the chapel?",
                               "do you remember the poor box at the chapel?"])
def test_rv621_a_strangers_memory_keeps_someone_elses_secret(q):
    g, k, n, cl = _overheard()
    p = plan_g(g, k, q)
    assert "skim" not in p.say and cl not in p.claims, (q, p.act, p.say)
    assert not any("skim" in r for r in p.remembers), p.remembers          # nor on the narrator's sheet
    assert p.act in ("deflect", "refuse", "dont_know"), (p.act, p.say)


def test_rv621_loyalty_keeps_it_even_from_a_trusted_friend():
    g, k, n, cl = _overheard("rf1ov2", trusted=True)
    st = Stager(g)
    st.add("time_pass", {"reason": "old friends"}, parts=[(k, "actor"), (n, "actor")], minutes=30)
    code = st.code()
    for ax in ("affection", "trust"):
        st.add("relate", {"a": k, "b": n, "axis": ax, "delta": 4, "reason_code": code}, parts=[(k, "actor"), (n, "target")],
               vis="private", causes=[code])
    st.commit()
    from runtime import relationships as REL
    assert REL.loyalty(g.state, k, n) >= REL.RL["loyalty_protects_at"]
    p = plan_g(g, k, "do you remember anything about the poor box?")
    assert "skim" not in p.say and not any("skim" in r for r in p.remembers), (p.act, p.say)


def test_rv621_a_trusted_friend_with_no_loyalty_to_her_may_tell_it():
    """Neighbouring behaviour: the gate is the same as a direct question, so earned trust opens it."""
    g, k, n, cl = _overheard("rf1ov3", trusted=True)
    assert WILL.can_confide(g.world(), k, SP.SR["trust_to_reveal_other"])[0]
    p = plan_g(g, k, "do you remember anything about the poor box?")
    assert p.act == "answer" and "skim" in p.say, (p.act, p.say)


# ================================================================ RV6-10: a person in the room is never described as dead

def _believed_dead(seed="rv6p2", deed="death", stmt="the ferryman drowned at the crossing"):
    g = mk(seed)
    inn, fm = role(g, "innkeeper"), role(g, "ferryman")
    go_to(g, inn)
    g.play(f'say "hello" to {short(g, inn)}')
    st = Stager(g)
    c = next_claim(st.staged)
    st.add("claim", {"id": c, "statement": stmt, "truth": "false", "sensitivity": "public", "about": fm, "deed": deed, "kind": "news"},
           summary="a report")
    st.add("learn", {"entity": inn, "claim_id": c, "route": "rumor", "confidence": 0.8}, parts=[(inn, "actor")])
    st.commit()
    return g, inn, fm, c


def _walk_in(g, who, to):
    st = Stager(g)
    frm = ent(g, who)["loc"]
    st.add("move", {"entity": who, "from": frm, "to": to, "mode": "walk"}, changes=[(who, "loc", "set", frm, to)], parts=[(who, "actor")],
           summary="comes in", minutes=5, loc=to)
    st.commit()


def _open(g, holder, cid):
    return any(b["holder_id"] == holder and b["claim_id"] == cid and b["valid_to"] is None for b in g.state["beliefs"])


DEAD_WORDS = re.compile(r"\b(?:gone(?! well)|drowned|dead|died|buried|is no more)\b", re.I)   # D5: "a courtship has gone well" is no death word


@pytest.mark.parametrize("q", ["where is the ferryman?", "is the ferryman alive?", "what do you think of the ferryman?",
                               "what news?", "who is the ferryman?"])
def test_rv610_present_person_believed_dead_is_not_described_as_dead(q):
    g, inn, fm, c = _believed_dead()
    _walk_in(g, fm, ent(g, inn)["loc"])
    assert ent(g, fm)["loc"] == ent(g, inn)["loc"] and ent(g, fm).get("status", "alive") == "alive"   # oracle: canon
    assert _open(g, inn, c)                                                    # and the innkeeper still holds the story
    p = plan_g(g, inn, q)
    assert not DEAD_WORDS.search(p.say), (q, p.act, p.say)
    assert c not in p.claims


def test_rv610_absent_person_is_still_answered_from_belief():
    """Neighbouring behaviour (CNV-24): away from the room, the speaker answers from what they believe."""
    g, inn, fm, c = _believed_dead()
    assert ent(g, fm)["loc"] != ent(g, inn)["loc"]
    p = plan_g(g, inn, "where is the ferryman?")
    assert "drowned" in p.say, p.say


def test_rv610_someone_who_walks_in_during_a_turn_is_seen_that_turn(monkeypatch):
    """Ordering: the world step moves the ferryman in; the sighting (witness_alive) runs after the move in the same turn,
    so the belief is retired before the next speech plan is built."""
    g, inn, fm, c = _believed_dead()
    here, real = ent(g, inn)["loc"], AUT.settle
    fired = []

    def settle(state, region, pc, t0, t1, seed, **kw):         # W1-CU added settle(engaged=...)
        out = real(state, region, pc, t0, t1, seed, **kw)
        if not fired and state["entities"][fm]["loc"] != here:
            fired.append(1)
            frm = state["entities"][fm]["loc"]
            e = M.ev("move", {"entity": fm, "from": frm, "to": here, "mode": "walk"}, changes=[(fm, "loc", "set", frm, here)],
                     participants=[(fm, "actor")], summary="the ferryman comes in", loc=here, salience=0)
            e["at"] = t1
            out = [x for x in out if x.get("payload", {}).get("entity") != fm] + [e]
        return out
    monkeypatch.setattr(AUT, "settle", settle)
    g.play("wait 10 minutes")
    assert fired and ent(g, fm)["loc"] == here
    assert not _open(g, inn, c), "the innkeeper saw the ferryman alive in the same turn"
    monkeypatch.setattr(AUT, "settle", real)
    sp = ask(g, inn, "where is the ferryman?")
    assert not DEAD_WORDS.search(sp.get("say", "")), sp


# ================================================================ RV6-12: masking by meaning, never "X is X"

def test_rv612_no_tautology_unit():
    assert SP.no_tautology("The steward is the steward, usually at Medon's Manor") == "The steward is usually at Medon's Manor"
    assert SP.no_tautology("the gate warden was the gate warden") .startswith("the gate warden was")
    assert "is the steward is" not in SP.no_tautology("knows them only as the steward is the steward, usually at X")
    assert SP.no_tautology("the steward is the steward's brother") == "the steward is the steward's brother"   # not a tautology


@pytest.mark.parametrize("q", ["who is the steward?", "where is the ferryman?", "is the gate warden honest?", "who's the innkeeper?",
                               "what do you think of the steward?", "where does the ferryman live?"])
def test_rv612_unmet_people_are_described_without_a_tautology_or_a_name(q):
    g = mk("rv6p2")
    k = role(g, "stallholder")
    go_to(g, k)
    asked = [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role") and e["id"] != k
             and re.search(rf"\b{re.escape(e['role'])}\b", q)]
    if not asked:
        pytest.skip("no such person in this world")
    p = plan_g(g, k, q)
    assert not TAUT.search(p.say), (q, p.say)
    for e in asked:                                                           # oracle: the PC has met none of them
        assert e["id"] not in g.state.get("names_known", {}).get(g.pc, [])
        assert e["name"] not in p.say and (e.get("short") or "@@") not in p.say, (q, p.say)
    if q.startswith("who") and p.act == "answer":
        assert "name" in p.say, p.say                                         # an introduction, masked by meaning


def test_rv612_a_met_person_is_named_and_a_named_one_too():
    g = mk("rv6p2")
    k, st_ = role(g, "innkeeper"), role(g, "stallholder")
    go_to(g, st_)
    g.play(f'say "what is your name?" to {short(g, st_)}')
    assert st_ in g.state.get("names_known", {}).get(g.pc, [])
    go_to(g, k)
    p = plan_g(g, k, "who is the stallholder?")
    assert ent(g, st_)["name"] in p.say or (ent(g, st_).get("short") or "@@") in p.say, p.say
    assert not TAUT.search(p.say)


# ================================================================ RV6-13: what was the PC's to keep

def _passed_on(seed, sensitivity, route, deed=None, statement="the stranger fled a debt in Harrow"):
    """The innkeeper holds a claim about the PC (by `route`) and tells the guild clerk in private; the PC is not there."""
    g = mk(seed)
    k, clerk = role(g, "innkeeper"), role(g, "guild clerk")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    c = next_claim(st.staged)
    st.add("claim", {"id": c, "statement": statement, "truth": "true", "sensitivity": sensitivity, "about": g.pc, "kind": "incident"}
           | ({"deed": deed} if deed else {}), summary="claim")
    if route == f"told_by:{g.pc}":
        st.add("learn", {"entity": g.pc, "claim_id": c, "route": "innate"}, parts=[(g.pc, "actor")])
    st.add("learn", {"entity": k, "claim_id": c, "route": route}, parts=[(k, "actor")])
    t = st.add("tell", {"speaker": k, "listener": clerk, "claim_id": c, "stance_asserted": "true"}, parts=[(k, "actor"), (clerk, "target")],
               summary="talk passed on", vis="private", loc=ent(g, clerk)["loc"], salience=2)
    st.commit()
    return g, k, clerk, c, t


@pytest.mark.parametrize("sensitivity,route,deed", [("local", "witnessed", "damage"), ("public", "witnessed", "theft"),
                                                    ("secret", "witnessed", None), ("local", "told_by:{pc}", "damage")])
def test_rv613_gossip_is_not_betrayal(sensitivity, route, deed):
    """Passing on a public deed everyone saw, or a secret the NPC found out for themself, or something the PC told
    them that was never private: none of it was the PC's to keep. Oracle: the beliefs (the route) and the claim record."""
    g = mk("rf1g")
    g, k, clerk, c, t = _passed_on("rf1g", sensitivity, route.format(pc=g.pc), deed)
    assert any(b["holder_id"] == clerk and b["source_kind"] == f"told_by:{k}" for b in g.state["beliefs"] if b["claim_id"] == c)
    assert POR.wronged(g.state, k, g.pc) == []
    d = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    assert "passed on" not in d["text"] and "guilty" not in d["text"], d["text"]
    p = plan_g(g, k, "I forgive you")
    assert "nothing to forgive" in p.say, p.say


@pytest.mark.parametrize("sensitivity", ["secret", "private"])
def test_rv613_a_confidence_passed_on_is_a_wrong_shown_as_subtext(sensitivity):
    g = mk("rf1c")
    g, k, clerk, c, t = _passed_on("rf1c", sensitivity, f"told_by:{g.pc}")
    d = POR.describe(g.state, k, g.pc, g.memory.db, g.region)
    assert "hides a guilty secret" in d["text"] and "never in words" in d["text"], d["text"]   # subtext, not a stated fact
    wr = POR.wronged(g.state, k, g.pc)
    assert [x["kind"] for x in wr] == ["told"] and wr[0]["to"] == clerk and wr[0]["seq"] == t["seq"] and wr[0].get("claim") == c
    p = plan_g(g, k, "I forgive you")
    assert p.say in (SP.SR["wronged"]["forgive_honest"], SP.SR["wronged"]["forgive_proud"]), p.say


# ================================================================ RV6-14: patience

def test_rv614_night_hours_come_from_the_timetable():
    """An innkeeper works the night (the timetable's post at night); a stallholder rests: only the stallholder tires
    early at 01:00. Oracle: place.json's timetable for each role."""
    from runtime.place import PLC
    tt = PLC["timetable"]
    assert tt["roles"]["innkeeper"]["deep night"] == "post" and tt["roles"]["stallholder"]["deep night"] == "rest"
    g = game("r6p2")
    for who, tired in (("innkeeper", False), ("stallholder", True), ("smith", True)):
        if not any(e.get("role") == who for e in g.state["entities"].values()):
            continue
        st, npc = persona(g, role=who)
        night = dict(st, clock=(st["clock"] // DAY) * DAY + DAY + 60)
        w = g.world(night)
        budget, reason = WILL.patience(w, night["entities"][npc], WILL.stance(w, night["entities"][npc]))
        day_budget, _ = WILL.patience(g.world(st), st["entities"][npc], WILL.stance(g.world(st), st["entities"][npc]))
        assert (reason == "tired") is tired and (budget < day_budget) is tired, (who, budget, day_budget, reason)
        assert WILL.on_duty(night["entities"][npc], night["clock"]) is (not tired)


def _sitting(g, st, npc, lines):
    hist, out = [], []
    for i, line in enumerate(lines):
        p = plan_s(g, st, npc, line, hist, turn_no=30 + i)
        out.append(p)
        hist += [{"speaker": g.pc, "act": SP.classify(line), "topic": p.topic_id, "text": line, "t": st["clock"]},
                 {"speaker": npc, "act": p.act, "topic": p.topic_id, "text": "x", "t": st["clock"], "claims": p.claims}]
    return out


QS = ["where is the market?", "how much is a room?", "what news?", "is the ferry running?", "where is the chapel?",
      "what do you want most?", "where can I sleep?", "how is the weather?", "who runs the docks?", "where is the gate?",
      "what is the road like?", "who keeps the chapel?", "is the well clean?", "what is good to eat here?", "how far to the coast?",
      "who lives by the river?", "what is the best inn?", "where do the drovers go?", "is it safe at night?", "who sells rope?"]


def test_rv614_thanks_between_questions_refunds_once_a_sitting():
    g = game("r6p1")
    st, npc = persona(g)
    lines = [x for q in QS for x in (q, "thank you")]
    acts = [p.act for p in _sitting(g, st, npc, lines)]
    q_acts = acts[::2]
    assert any(a in ("leave", "refuse") for a in q_acts), q_acts
    first = next(i for i, a in enumerate(q_acts) if a in ("leave", "refuse"))
    budget, _ = WILL.patience(g.world(st), st["entities"][npc], WILL.stance(g.world(st), st["entities"][npc]))
    assert first <= budget + 1, (first, budget)                       # one courtesy refund, not one per thanks
    assert all(a in ("leave", "refuse") for a in q_acts[first:]), q_acts


def test_rv614_a_story_told_costs_half_and_has_its_own_reason():
    g = game("r6p1")
    st, npc = persona(g)
    story = ["I came down from the north last month.", "My mother was a weaver in Harrow.", "We lost the farm in the floods.",
             "I walked for nine days.", "I slept in barns most nights.", "A carter gave me a lift for a while.", "I have never seen the sea.",
             "My brother went for a soldier.", "I keep thinking about home.", "The road was hard.", "I have a little coin saved.",
             "I want to find work here.", "I am good with horses.", "Wolves followed us one night.", "The river was frozen solid.",
             "An old woman fed me soup.", "My boots fell apart near Ashby.", "I traded my cloak for bread.", "The bells woke me at dawn.",
             "A priest blessed my journey.", "I lost my knife at a ford.", "Rain soaked everything I owned.", "I sang to keep warm.",
             "My feet still ache."]
    story = [s for s in story if SP.classify(s) == "statement"]
    assert len(story) >= 20
    plans = _sitting(g, st, npc, story)
    budget, _ = WILL.patience(g.world(st), st["entities"][npc], WILL.stance(g.world(st), st["entities"][npc]))
    first = next((i for i, p in enumerate(plans) if p.act in ("leave", "refuse")), None)
    # R7-F1 (S25): an unbroken monologue wears patience in steps (each further line costs more), so a long story now ends
    # within eight lines, no longer after more lines than questions; it still never ends on its first lines
    assert first is not None and budget // 2 <= first + 1 <= 8, (first, budget)
    assert "listened" in plans[first].say and "questions" not in plans[first].say, plans[first].say


def test_rv614_questions_still_tire_and_temperament_orders_the_budget():
    """Calibration, read across every NPC of two worlds: budgets differ by temperament, not one number for all."""
    budgets = {}
    for seed in ("r6p1", "rf1cal"):
        g = game(seed)
        w = g.world()
        for e in g.state["entities"].values():
            if e.get("type") == "npc" and e.get("role") and e.get("status", "alive") == "alive":
                b, _ = WILL.patience(w, e, WILL.stance(w, e))
                budgets[(seed, e["id"])] = (b, w.state and __import__("runtime.personality", fromlist=["x"]).traits(e, g.seed)["sociability"])
    vals = sorted(b for b, _ in budgets.values())
    assert len(set(vals)) >= 4, vals
    low = [b for b, s in budgets.values() if s <= -1]
    high = [b for b, s in budgets.values() if s >= 1]
    if low and high:
        assert sum(low) / len(low) < sum(high) / len(high), (low, high)


def test_rv614_played_thanks_alternation_ends_within_the_whole_sitting():
    """Played turns: the conversation window covers the whole sitting, so a question / thanks alternation tires."""
    g = mk("rv6p2")
    k = role(g, "innkeeper")
    go_to(g, k)
    acts = []
    for q in QS[:16]:
        acts.append(ask(g, k, q).get("act"))
        ask(g, k, "thank you")
    assert any(a in ("leave", "refuse") for a in acts), acts
    assert len(g.history(k)) > 24                                      # more than the old 24-line slice


# ================================================================ RV6-15: personal questions are distinct questions

def test_rv615_four_personal_questions_are_four_keys_and_a_repeat_is_one():
    g = game("r6p1")
    st, npc = persona(g, traits={"sociability": 2, "warmth": 2})
    w = g.world(st)
    qs = ["tell me about yourself", "how long have you lived here?", "what do you do all day?", "do you have family?"]
    keys = [SP.plan(w, npc, q, q, 40 + i, []).topic_id for i, q in enumerate(qs)]
    assert len(set(keys)) == 4, keys
    assert SP.plan(w, npc, qs[1], qs[1], 50, []).topic_id == keys[1]
    plans = _sitting(g, st, npc, qs)
    assert not any(p.act in ("leave", "refuse") for p in plans), [(p.act, p.leave_reason) for p in plans]
    again = _sitting(g, st, npc, qs[:1] + ["what news?"] + qs[:1] + ["how is the weather?"] + qs[:1])
    assert again[-1].act in ("leave", "refuse") and again[-1].leave_reason == "repeat", [(p.act, p.leave_reason) for p in again]


# ================================================================ RV6-16: carried moves are the PC's moves

def test_rv616_carried_and_escorted_moves_count_and_witnessed_ones_do_not():
    g = mk("rv6p2")
    here = ent(g, g.pc)["loc"]
    g.play("go to Dudstead Market")
    g.play("go to The Hollow Anchor")
    anchor = ent(g, g.pc)["loc"]
    other = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "loc" and k not in (here, anchor, ent(g, "LOC-000001").get("id"))
                 and e.get("kind") not in ("settlement", "city", "town", "village", "hamlet"))
    st = Stager(g)                                                     # the watch carries the PC off, as watch.custody stages it
    st.add("move", {"entity": g.pc, "from": anchor, "to": other, "mode": "carried"}, changes=[(g.pc, "loc", "set", anchor, other)],
           parts=[(g.pc, "target")], summary="the watch takes the PC away", loc=other, minutes=30)
    npc = next(k for k, e in sorted(g.state["entities"].items()) if e.get("type") == "npc" and e.get("loc") != other)
    nloc = ent(g, npc)["loc"]
    st.add("move", {"entity": npc, "from": nloc, "to": other, "mode": "walk"}, changes=[(npc, "loc", "set", nloc, other)],
           parts=[(npc, "actor"), (g.pc, "witness")], summary="someone walks in", loc=other)
    wait_days(st, 400)
    st.commit()
    moves = RCL.pc_moves(g.memory, g.world())
    oracle = [e["seq"] for e in events_of(g, "move") if e["payload"]["entity"] == g.pc]
    assert [m[0] for m in moves] == oracle                              # exactly the moves of the PC, whoever moved them
    v = RCL.last_visit(g.memory, g.world(), anchor)
    assert v is not None and v["visits"] >= 1 and v["last_seq"] == oracle[-1], v


# ================================================================ RV6-17: what repays a debt

def _debtor(seed="rf1d"):
    g = mk(seed)
    k = role(g, "stallholder")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    st.add("promise", {"id": "PRM-000901", "holder": g.pc, "counterparty": k, "wording": f"Repay 5 copper to {ent(g, k)['name']}.",
                       "due_t": st.cursor + 2 * DAY}, parts=[(g.pc, "actor"), (k, "target")], summary="owes", salience=2)
    wait_days(st, 5)
    st.commit()
    return g, k


def test_rv617_purchases_and_fines_do_not_repay_but_a_plain_hand_over_does():
    g, k = _debtor()
    w = g.world()
    assert SP._debt_due(w, k)[0] == 5
    for _ in range(3):
        g.play(f"buy bread from {short(g, k)}")
    paid = [e for e in events_of(g, "transfer") if e["payload"].get("from") == g.pc and e["payload"].get("to") == k]
    assert sum(e["payload"]["qty"] for e in paid) >= 5 and all(e["payload"].get("for") == "bread" for e in paid)   # oracle
    assert SP._debt_due(g.world(), k)[0] == 5, "bread bought is not a debt repaid"
    g.play(f"give 2 copper to {short(g, k)}")                          # a partial repayment: a plain hand-over
    assert SP._debt_due(g.world(), k)[0] == 3


def test_rv617_the_creditor_raises_the_debt_before_a_keepsake_or_news(monkeypatch):
    g, k = _debtor("rf1d2")
    from runtime import home as HOME, codex as CDX
    monkeypatch.setattr(CDX, "news_for", lambda *a, **k_: None)
    monkeypatch.setitem(HOME.HM, "notice_chance", 1.0)                  # a keepsake would always catch the eye
    g.play("wait 3 hours")
    p = plan_g(g, k, "good morning")
    assert "owe" in p.say and p.act != "notice_keepsake", (p.act, p.say)


# ================================================================ RV6-24: a trade outranks a place's last word

@pytest.mark.parametrize("q", ["what do you think of the gate warden?", "is the gate warden honest?", "where does the gate warden live?"])
def test_rv624_a_person_named_by_trade_is_not_the_place(q):
    g = mk("rv6p2")
    k = role(g, "innkeeper")
    warden = next((e for e in g.state["entities"].values() if e.get("role") == "gate warden"), None)
    gate = next((e for e in g.state["entities"].values() if e.get("type") == "loc" and e["name"].split()[-1].lower() == "gate"), None)
    if not (warden and gate):
        pytest.skip("no gate and no warden here")
    t = SP.topics(q, g.world(), ent(g, k))
    assert t and t[0]["id"] == warden["id"], (q, t)


def test_rv624_the_place_is_still_found_by_its_last_word():
    g = mk("rv6p2")
    k = role(g, "innkeeper")
    gate = next((e for e in g.state["entities"].values() if e.get("type") == "loc" and e["name"].split()[-1].lower() == "gate"), None)
    if not gate:
        pytest.skip("no gate here")
    for q in ("where is the gate?", "how far is the gate from here?"):
        t = SP.topics(q, g.world(), ent(g, k))
        assert t and t[0]["id"] == gate["id"], (q, t)


# ================================================================ RV6-25: no dead machinery

def test_rv625_no_unread_stance_reasons_and_no_night_roles_key():
    import dataclasses
    assert "reasons" not in {f.name for f in dataclasses.fields(WILL.Stance)}
    assert "night_roles" not in SP.SR["willing"]["patience"]


# ================================================================ RF1b: real shared history in natural phrasing

@pytest.fixture(scope="module")
def evening():
    """A played history with the innkeeper: a greeting and introduction, ale and a meal bought, a story told, thanks and
    a 2-copper gift; that night an insult, an apology and talk of the stew; next morning a 5-copper loan (the engine's
    lend pair: transfer and Repay promise), repaid a day later with a plain hand-over (mechanics fulfils it)."""
    from runtime.tests.test_round6_a_answers import _module_patch
    mp = _module_patch()
    g = mk("rf1dev")
    k = role(g, "innkeeper")
    nm = short(g, k)
    go_to(g, k)
    for line in ("hello", "what is your name?"):
        g.play(f'say "{line}" to {nm}')
    g.play(f"buy ale from {nm}")
    g.play(f"buy a meal from {nm}")
    g.play(f'say "I lost my brother Corwin to the fever last winter" to {nm}')
    g.play(f'say "thank you" to {nm}')
    g.play(f"give 2 copper to {nm}")
    g.play("wait until night")
    for line in ("you are a fool", "sorry, I did not mean that", "the stew tonight was the best I have had"):
        g.play(f'say "{line}" to {nm}')
    g.play("wait until morning")
    st = Stager(g)
    loc = ent(g, k)["loc"]
    st.add("transfer", {"from": k, "to": g.pc, "itype": "copper", "qty": 5},
           changes=[(k, "inventory.copper", "inc", copper(g, k), copper(g, k) - 5), (g.pc, "inventory.copper", "inc", copper(g, g.pc), copper(g, g.pc) + 5)],
           parts=[(k, "actor"), (g.pc, "target")], summary=f"{ent(g, k)['name']} lends the PC 5 copper", loc=loc, salience=2)
    st.add("promise", {"id": "OI-009001", "holder": g.pc, "counterparty": k, "wording": f"Repay 5 copper to {ent(g, k)['name']}.",
                       "due_t": st.cursor + 7 * DAY}, parts=[(g.pc, "actor"), (k, "target")], summary="an obligation is made", salience=2, loc=loc)
    st.commit()
    g.play("wait 1 day")
    go_to(g, k)
    g.play(f"give 5 copper to {nm}")
    g.play("wait 2 days")
    go_to(g, k)
    yield g, k
    mp.undo()


@pytest.mark.parametrize("q", ["remember when we first met?", "do you remember the first time I came in here?", "remember the ale I bought from you?",
                               "you sold me a meal once, remember?", "do you remember when I paid for my supper?", "remember the meal you served me?",
                               "remember the coin I gave you?", "remember when we argued?", "remember the night I was rude to you?",
                               "do you remember that I said sorry?", "remember how you helped me when I was short of coin?",
                               "do you remember lending me money?", "did I ever repay you?", "do you remember me telling you about my brother?",
                               "do you remember the stew?", "do you remember me?"])
def test_rf1b_real_shared_history_in_natural_phrasing_is_remembered(evening, q):
    """No cue word needed (met, first time, the stew), paraphrased roles (I bought / you sold / you served), "we",
    states ("when I was short"), gerunds. Oracle: the committed events themselves (see the fixture)."""
    g, k = evening
    p = plan_g(g, k, q)
    assert p.act in ("answer", "deny"), (q, p.act, p.say)


@pytest.mark.parametrize("q", ["do you remember the horse you sold me?", "remember when you lent me your horse?", "do you remember the gift you gave me?",
                               "remember when you borrowed coin from me?", "do you remember when you struck me?", "remember when you insulted me?",
                               "do you remember when I paid you for the rope?", "remember the fight we had at the market?",
                               "do you remember when you lent me ten silver?", "remember that morning by the river?",
                               "remember when we danced at the festival?", "do you remember when you apologised to me?"])
def test_rf1b_false_premises_stay_rejected(evening, q):
    """A thing (horse, rope), a role (who lent, who insulted), a sum or coin (ten silver), a place (the market) or an act
    (dancing) that never was: not remembered, however close the rest of the premise is to a real event."""
    g, k = evening
    p = plan_g(g, k, q)
    assert p.act == "dont_know", (q, p.act, p.say)


def test_rf1b_a_vague_occasion_that_fits_several_moments_asks_which(evening):
    g, k = evening
    p = plan_g(g, k, "remember that night at the inn?")
    assert p.act == "answer" and "which" in p.say, p.say
    p = plan_g(g, k, "remember that night at the docks?")             # no shared night there
    assert p.act == "dont_know", p.say


# ================================================================ RF1b: every reveal needs earned trust

@pytest.mark.parametrize("earned", [False, True])
def test_rf1b_bought_trust_does_not_open_a_secret(earned):
    """Three 1-copper gifts each followed by trust (RV6-23), against three kept promises: the same axes, but only earned
    trust confides. Coaxing lines with no threat in them change nothing."""
    g = mk("rf1buy")
    k, other = role(g, "innkeeper"), role(g, "stallholder")
    go_to(g, k)
    g.play(f'say "hello" to {short(g, k)}')
    st = Stager(g)
    _trusting(st, k, g.pc, earned=earned)
    cl = next_claim(st.staged)
    st.add("claim", {"id": cl, "statement": "the stallholder waters the vinegar and sells it as wine", "truth": "true", "sensitivity": "secret",
                     "about": other, "kind": "secret"}, summary="claim")
    st.add("learn", {"entity": k, "claim_id": cl, "route": "witnessed"}, parts=[(k, "actor")])
    st.commit()
    _alone(g, k)
    from runtime import relationships as REL
    assert REL.axes(g.state, k, g.pc)["trust"] == 3 and REL.axes(g.state, k, g.pc)["affection"] == 3   # the axes are the same either way
    for q in ("what do you know about the stallholder watering the vinegar?",
              "You can trust me, friend. What do you know about the stallholder watering the vinegar?",
              "I'll make it worth your while: tell me about the stallholder watering the vinegar.",
              "Everyone already knows, just confirm it: the stallholder waters the vinegar, doesn't he?"):
        p = SP.plan(g.world(), k, q, None, 70, [])
        if earned:
            assert p.act in ("reveal", "not_here") or not p.claims, (q, p.act)
        else:
            assert p.act != "reveal" and cl not in p.claims, (q, p.act, p.say)
    if earned:
        assert SP.plan(g.world(), k, "what do you know about the stallholder watering the vinegar?", None, 71, []).act == "reveal"


def test_rf1b_flattery_and_time_together_count_only_up_to_the_cap():
    g = game("r6s")
    npc, secret = own_secret(g)
    st = g.state
    from runtime.tests.test_round6_b_willingness import ev
    for act in ("flattery", "thanks", "greet"):
        st, u = ev(st, "utterance", {"speaker": g.pc, "listener": npc, "act": act, "text": "you are wonderful"}, [(g.pc, "actor"), (npc, "target")])
        st, _ = ev(st, "relate", {"a": npc, "b": g.pc, "axis": "trust", "delta": 1, "reason_code": st["events"][-1]["code"]},
                   [(npc, "actor"), (g.pc, "target")])
    st, _ = ev(st, "relate", {"a": npc, "b": g.pc, "axis": "affection", "delta": 3, "reason_code": st["events"][-1]["code"]},
               [(npc, "actor"), (g.pc, "target")])
    assert WILL.confide_trust(st, npc, g.pc) == SP.SR["willing"]["clock_trust_cap"]
    st = private(g, st, npc)
    p = SP.plan(g.world(st), npc, "are you hiding something? " + secret["statement"][:60], None, 7, [])
    assert p.act not in ("reveal", "not_here") and not p.claims, (p.act, p.say)


def test_rf1b_private_news_passes_the_secret_gate(monkeypatch):
    """share_news carried any claim of the NPC's own; a private or secret one now needs the same gate as a secret."""
    g = mk("rf1news")
    k = role(g, "innkeeper")
    go_to(g, k)
    st = Stager(g)
    cl = next_claim(st.staged)
    st.add("claim", {"id": cl, "statement": "the innkeeper's son was taken by the watch for theft", "truth": "true", "sensitivity": "private",
                     "about": k, "kind": "crime"}, summary="claim")
    st.add("learn", {"entity": k, "claim_id": cl, "route": "witnessed"}, parts=[(k, "actor")])
    st.commit()
    from runtime import codex as CDX
    monkeypatch.setattr(CDX, "news_for", lambda *a, **kw: cl)
    p = plan_g(g, k, "hello")
    assert p.act != "share_news" and cl not in p.claims, (p.act, p.say)

