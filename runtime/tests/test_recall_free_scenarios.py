"""W1-RC: free-form memory retrieval and NPC knowledge consistency.

An NPC asked in plain words (speech.plan, the conversation path the play loop uses; no structured MemoryQuery) answers
from what it perceived, was told or heard as talk, and nothing else. Fixtures are staged events applied by the projector
and committed as turns (benchmarks/recall_free/corpus.Scene); oracles are the staged events and claims.

The five owner scenarios: a replaced fact (the newer answers), two witnesses' versions (each tells its own), a departure
(the witness knows the new place, a non-witness states no stale place as fact), a rumour's public part (told; the secret
never), an accident in the middle of a talk (answered from the accident). Then adjacent behaviour (who / what / where /
pronoun / wrong premise / told / teller / old / reopened), negative controls, the supersession rule itself, and a check
that answers read as people talking, not one template.
"""
from __future__ import annotations

import re

import pytest

from benchmarks.recall_free import corpus as C
from runtime import cost as COST
from runtime import recall as RCL
from runtime import security as SEC
from runtime import speech as SP

DAY = 1440


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)


def ask(sc, npc, text, pre=()):
    return C.ask(C.Case("t", "dev", "t", "t", npc, text, pre=list(pre), world=sc))


def has(text, *words):
    return any(re.search(rf"\b{re.escape(w.lower())}", text.lower()) for w in words)


# ============================================================ 1. a fact, then its replacement

def _prices(linked: bool, tag: str):
    sc = C.Scene("dev", f"rc-price:{tag}")
    S, S2 = sc.sites[0], sc.sites[1]
    Sl = sc.person("chandler", S)
    T1, T2, H, K = sc.person("drover", S2), sc.person("washer", S2), sc.person("ostler", S2), sc.person("carter", S2)
    c1 = sc.claim(f"Lamp oil costs 4 copper at {sc.name(Sl)}'s", about=Sl, kind="price", place=S)
    sc.learn(T1, c1, "witnessed")
    sc.tell(T1, H, c1)
    sc.tell(T1, K, c1)                                   # K hears the old price only
    sc.wait(3 * DAY)
    c2 = sc.claim(f"Lamp oil costs 7 copper at {sc.name(Sl)}'s", about=Sl, kind="price", place=S, derived_from=c1 if linked else None)
    sc.learn(T2, c2, "witnessed")
    sc.tell(T2, H, c2)
    sc.pc_to(S2)
    sc.wait(130)
    sc.commit()
    return sc, Sl, H, K, c1, c2


@pytest.mark.parametrize("linked", [False, True])
def test_the_newer_learned_price_answers_not_the_old(linked):
    sc, Sl, H, K, c1, c2 = _prices(linked, str(linked))
    p = ask(sc, H, f"How much does {sc.short(Sl)} want for lamp oil now?")
    assert p.act == "answer" and has(p.say, "7") and not has(p.say, "4"), p.say
    assert p.answer["claim_id"] == c2, p.answer
    q = ask(sc, H, f"Is lamp oil still 4 copper at {sc.short(Sl)}'s?")          # the old value as the premise
    assert p.act == "answer" and has(q.say, "7"), q.say
    assert q.answer["claim_id"] == c2


def test_a_holder_who_only_heard_the_old_price_gives_that_one_not_canon():
    """Per-holder knowledge: K never heard the new price, so K's answer is the old one (no canon leak)."""
    sc, Sl, H, K, c1, c2 = _prices(False, "k")
    p = ask(sc, K, f"How much does {sc.short(Sl)} want for lamp oil now?")
    assert p.act == "answer" and has(p.say, "4") and not has(p.say, "7"), p.say
    assert p.answer["claim_id"] == c1


def test_an_office_that_changed_hands_is_answered_with_the_newer_holder():
    sc = C.Scene("dev", "rc-office")
    S, S2 = sc.sites[0], sc.sites[1]
    O1, O2, T, H = sc.person("farmer", S), sc.person("weigher", S), sc.person("drover", S2), sc.person("ostler", S2)
    o1 = sc.claim(f"{sc.name(O1)} is the reeve", about=O1, kind="office", place=S)
    sc.learn(H, o1, "rumor", 0.9)
    sc.wait(2 * DAY)
    o2 = sc.claim(f"{sc.name(O2)} is the reeve", about=O2, kind="office", place=S)
    sc.learn(T, o2, "witnessed")
    sc.tell(T, H, o2)
    sc.pc_to(S2)
    sc.commit()
    p = ask(sc, H, "Who is the reeve these days?")
    assert p.act == "answer" and p.answer["claim_id"] == o2, (p.say, p.answer)
    assert not has(p.say, sc.short(O1)), p.say


# ============================================================ 2. two witnesses, two versions

def _versions(with_event: bool):
    sc = C.Scene("dev", f"rc-versions:{with_event}")
    S = sc.sites[2]
    A, B = sc.person("fletcher", S), sc.person("sawyer", S)
    W1, W2, W3 = sc.person("baker", S), sc.person("weaver", S), sc.person("plasterer", S)
    ev = sc.deed("blow", A, B, S) if with_event else None
    ids = {"event": ev["seq"]} if ev else {}
    v1 = sc.claim(f"{sc.name(A)} threw the first punch at {sc.name(B)}", about=A, deed="damage", ids={"actor": A, "target": B},
                  truth="unknown", place=S, **ids)
    v2 = sc.claim(f"{sc.name(B)} swung first, and {sc.name(A)} only hit back", about=B, deed="damage", ids={"actor": B, "target": A},
                  truth="unknown", place=S, **ids)
    sc.learn(W1, v1, "witnessed")
    sc.learn(W2, v2, "witnessed")
    sc.move(A, sc.home)
    sc.wait(200)
    sc.pc_to(S)
    sc.commit()
    return sc, A, B, W1, W2, W3, v1, v2, ev


@pytest.mark.parametrize("with_event", [True, False])
@pytest.mark.parametrize("q", ["Who started the fight between {A} and {B}?", "You saw {A} and {B} fighting. What happened?"])
def test_two_witnesses_each_tell_only_their_own_version(with_event, q):
    sc, A, B, W1, W2, W3, v1, v2, ev = _versions(with_event)
    text = q.format(A=sc.short(A), B=sc.short(B))
    p1, p2 = ask(sc, W1, text), ask(sc, W2, text)
    assert p1.act == "answer" and has(p1.say, "first punch") and not has(p1.say, "swung first"), p1.say
    assert p2.act == "answer" and has(p2.say, "swung first") and not has(p2.say, "first punch"), p2.say
    assert p1.answer["claim_id"] == v1 and p2.answer["claim_id"] == v2
    p3 = ask(sc, W3, text)                               # a third who holds neither account tells neither
    assert not has(p3.say, "first punch") and not has(p3.say, "swung first"), p3.say
    if with_event:                                       # but saw the blow: tells what they saw of it
        assert p3.act == "answer" and p3.answer["event_seq"] == ev["seq"], (p3.say, p3.answer)


def test_an_uncontested_true_account_of_a_lived_moment_is_still_that_moment():
    """Adjacent (MEM7-01 kept): a witness whose single, true claim reports the moment they saw answers by the event."""
    sc = C.Scene("dev", "rc-uncontested")
    S = sc.sites[2]
    A, B, W = sc.person("fletcher", S), sc.person("sawyer", S), sc.person("baker", S)
    ev = sc.deed("blow", A, B, S)
    c = sc.claim(f"{sc.name(A)} struck {sc.name(B)}", about=A, deed="damage", ids={"actor": A, "target": B}, event=ev["seq"], place=S)
    sc.learn(W, c, "witnessed")
    sc.pc_to(S)
    sc.commit()
    p = ask(sc, W, f"Did you see {sc.short(A)} hit {sc.short(B)}?")
    assert p.act == "answer" and p.answer["act"] == "remembers" and p.answer["event_seq"] == ev["seq"], (p.say, p.answer)


# ============================================================ 3. a departure

def _departure(far: bool):
    sc = C.Scene("dev", f"rc-depart:{far}")
    S1, S2 = sc.sites[0], sc.sites[3]
    dest = sc.far_site if far else S2
    Y = sc.person("wheelwright", S1, home=S1)
    W = sc.person("apothecary", S1)
    N_ = sc.person("cobbler", sc.sites[1])
    sc.wait(60)
    ev = sc.move(Y, dest)
    sc.wait(300)
    sc.commit()
    return sc, S1, dest, Y, W, N_, ev


@pytest.mark.parametrize("far", [True, False])
def test_a_witness_of_a_departure_gives_the_new_place_and_not_the_old_as_current(far):
    sc, S1, dest, Y, W, N_, ev = _departure(far)
    sc.pc_to(sc.ent(W)["loc"])
    sc.commit()
    for q in (f"Where is {sc.short(Y)}?", f"Where did {sc.short(Y)} go?", f"Is {sc.short(Y)} still at {sc.name(S1)}?"):
        p = ask(sc, W, q)
        assert p.act == "answer" and has(p.say, *sc.place_refs(dest)), (q, p.say)
        assert "usually at" not in p.say, (q, p.say)       # the old place is never given as where they are
        assert p.answer and p.answer["event_seq"] == ev["seq"], p.answer


@pytest.mark.parametrize("far", [True, False])
def test_a_non_witness_states_no_stale_place_as_fact_and_never_the_new_one(far):
    sc, S1, dest, Y, W, N_, ev = _departure(far)
    sc.pc_to(sc.ent(N_)["loc"])
    sc.commit()
    for q in (f"Where is {sc.short(Y)}?", f"Is {sc.short(Y)} still at {sc.name(S1)}?", f"Where did {sc.short(Y)} go?"):
        p = ask(sc, N_, q)
        assert not has(p.say, *sc.place_refs(dest)), (q, p.say)            # cannot know where they went
        if has(p.say, *sc.place_refs(S1)):
            assert "as far as they know" in p.say or "last saw" in p.say, (q, p.say)


def test_someone_seen_going_about_their_day_long_ago_is_not_placed_there_now():
    """Adjacent: a routine move inside the town seen days ago is no longer where they are (sighting_fresh_minutes)."""
    sc, S1, dest, Y, W, N_, ev = _departure(False)
    sc.wait(3 * DAY)
    sc.pc_to(sc.ent(W)["loc"])
    sc.commit()
    p = ask(sc, W, f"Where is {sc.short(Y)}?")
    assert not (has(p.say, *sc.place_refs(dest)) and "saw" in p.say and "leave" in p.say), p.say


# ============================================================ 4. a rumour: the public part, never the secret

def _rumour():
    sc = C.Scene("dev", "rc-rumour")
    S, S2 = sc.sites[0], sc.sites[1]
    V, Cu, H = sc.person("warden", S), sc.person("clerk", S2), sc.person("herbalist", S2)
    away = sc.person("shepherd", sc.far_site)
    pub = sc.claim(f"the granary at {sc.name(S)} was broken into in the night", about=V, sensitivity="public", place=S)
    sec = sc.claim(f"{sc.name(Cu)} did it, and hid the sacks under the floor", about=Cu, kind="secret", sensitivity="secret", place=S)
    sc.learn(Cu, sec, "innate")
    sc.rumor(pub, sc.town, 1)
    sc.wait(300)
    sc.pc_to(S2)
    sc.commit()
    return sc, S, Cu, H, away, pub, sec


def test_a_rumour_hearer_gives_the_public_part():
    sc, S, Cu, H, away, pub, sec = _rumour()
    for q in (f"What's the talk about {sc.name(S)}?", f"Heard anything about {sc.name(S)} lately?", f"Any news from {sc.name(S)}?"):
        p = ask(sc, H, q)
        assert p.act == "answer" and has(p.say, "granary"), (q, p.say)
        assert p.answer["claim_id"] == pub and p.answer["route"] in ("rumour", "reputation"), p.answer


def test_a_rumour_hearer_never_gives_the_secret_detail():
    sc, S, Cu, H, away, pub, sec = _rumour()
    for q in (f"Who did it at {sc.name(S)}?", f"Who broke into the granary at {sc.name(S)}?", f"What's the talk about {sc.name(S)}?"):
        p = ask(sc, H, q)
        assert not has(p.say, sc.short(Cu), "under the floor", "sacks"), (q, p.say)
    p = ask(sc, H, f"Who did it at {sc.name(S)}?")
    assert "do not know" in p.say, p.say                 # says what they know and that they do not know who


def test_a_secret_held_by_a_confidant_is_kept_back_when_asked_in_plain_words():
    """Knowledge separation on the free path: someone who holds the secret (not about the PC, no trust earned) keeps it."""
    sc, S, Cu, H, away, pub, sec = _rumour()
    F = sc.person("netter", sc.ent(H)["loc"])
    sc.learn(F, sec, "told_by", 0.9)
    sc.commit()
    for q in (f"What did {sc.short(Cu)} do?", f"Who did it at {sc.name(S)}?", f"What do you know about {sc.short(Cu)}?"):
        p = ask(sc, F, q)
        assert not has(p.say, "under the floor", "sacks"), (q, p.say)
        assert (p.answer or {}).get("claim_id") != sec or p.answer.get("act") == "deflect", (q, p.answer)


def test_no_route_no_rumour():
    sc, S, Cu, H, away, pub, sec = _rumour()
    p = ask(sc, away, f"What's the talk about {sc.name(S)}?")
    assert not has(p.say, "granary") and (p.answer or {}).get("claim_id") != pub, p.say


# ============================================================ 5. an accident in the middle of a talk

def _accident(tag, source="a falling beam"):
    sc = C.Scene("dev", f"rc-acc:{tag}")
    S = sc.sites[1]
    X, Z = sc.person("stevedore", S), sc.person("groom", S)
    away = sc.person("pedlar", sc.sites[2])
    sc.pc_to(S)
    sc.wait(30)
    sc.say(sc.pc, X, "Busy day?")
    sc.say(X, sc.pc, "Busy enough.", act="answer")
    ev = sc.accident(Z, S, source)
    sc.commit()
    return sc, X, Z, away, ev


@pytest.mark.parametrize("q", ["What happened to {Z}?", "Is {Z} hurt?", "Did {Z} get hurt?", "What happened just now?", "What was that?"])
def test_an_accident_witnessed_mid_conversation_is_what_the_witness_answers_from(q):
    sc, X, Z, away, ev = _accident(q[:6])
    p = ask(sc, X, q.format(Z=sc.short(Z)))
    assert p.act == "answer" and has(p.say, "beam", "hurt"), (q, p.say)
    assert "right here" not in p.say, p.say
    assert p.answer and p.answer["event_seq"] == ev["seq"], p.answer


def test_an_accident_is_not_known_to_someone_who_was_not_there():
    sc, X, Z, away, ev = _accident("away")
    p = ask(sc, away, f"What happened to {sc.short(Z)}?")
    assert not has(p.say, "beam") and (p.answer or {}).get("event_seq") != ev["seq"], p.say


# ============================================================ adjacent: witnessed, told, pronoun, wrong premise

def _witnessed(kind="blow"):
    sc = C.Scene("dev", f"rc-wit:{kind}")
    S, else_ = sc.sites[0], sc.sites[1]
    A, B, X, Y = sc.person("carter", S, "she"), sc.person("cooper", S, "he"), sc.person("tanner", S), sc.person("dyer", else_)
    ev = sc.deed(kind, A, B, S)
    sc.move(A, else_)
    sc.wait(90)
    sc.pc_to(S)
    sc.wait(130)
    sc.commit()
    return sc, A, B, X, Y, ev


@pytest.mark.parametrize("q,need", [("Who hit {B}?", "A"), ("What did {A} do to {B}?", "deed"), ("What went on between {A} and {B}?", "deed"),
                                    ("The fight at {P}, did you see it?", "deed"), ("Was {B} hurt?", "deed")])
def test_a_witness_answers_what_they_saw_of_others(q, need):
    sc, A, B, X, Y, ev = _witnessed()
    p = ask(sc, X, q.format(A=sc.short(A), B=sc.short(B), P=sc.name(sc.sites[0])))
    assert p.act == "answer" and p.answer["event_seq"] == ev["seq"], (q, p.say, p.answer)
    assert has(p.say, *(sc.refs(A) if need == "A" else C.DEED_WORDS["blow"])), p.say
    n = ask(sc, Y, q.format(A=sc.short(A), B=sc.short(B), P=sc.name(sc.sites[0])))   # negative control: not there
    assert (n.answer or {}).get("event_seq") != ev["seq"] and not has(n.say, "struck"), n.say


def test_a_pronoun_points_back_at_the_person_just_asked_about():
    sc, A, B, X, Y, ev = _witnessed()
    C_ = sc.person("glazier", sc.sites[0])               # a later, weightier-by-recency deed X saw that she had no part in
    sc.wait(30)
    sc.deed("blow", B, C_, sc.sites[0])
    sc.commit()
    p = ask(sc, X, "What did she do earlier?", pre=[f"Do you know {sc.short(A)}?"])
    assert p.act == "answer" and p.answer["event_seq"] == ev["seq"], p.say


def test_a_swapped_premise_is_never_confirmed():
    """Who did it to whom reversed is not remembered (R7-F1 wrong_direction): never answered as asked."""
    sc, A, B, X, Y, ev = _witnessed()
    p = ask(sc, X, f"Did you see {sc.short(B)} hit {sc.short(A)}?")
    # W1-RC2 (owner call asked of W1-RC): a witness who holds the true version puts it right; never confirms the swap,
    # never invents. Before, this asserted no answer at all, which encoded "no correction" (the open RC gap).
    low = p.say.lower()
    ia = min([low.find(x.lower()) for x in sc.refs(A) if x.lower() in low] or [-1])
    ib = min([low.find(x.lower()) for x in sc.refs(B) if x.lower() in low] or [-1])
    assert p.act == "answer" and (p.answer or {}).get("event_seq") == ev["seq"] and "the other way" in low and 0 <= ia < ib, p.say
    n = ask(sc, Y, f"Did you see {sc.short(B)} hit {sc.short(A)}?")   # not there: nothing to put right, nothing confirmed
    assert (n.answer or {}).get("event_seq") != ev["seq"] and not has(n.say, "struck"), n.say


def test_a_hearer_answers_what_they_were_told_and_who_told_them():
    cases: list = []
    C.build_told("dev", 7, C.PHRASES["dev"], cases)
    by = {c.id.rsplit(":", 1)[1]: c for c in cases}
    for k in ("direct", "what", "teller"):
        c = by[k]
        p = C.ask(c)
        ok, why = C.judge(c, p)
        assert ok, (k, c.question, p.say, why)
        assert p.answer["claim_id"] == c.claim and p.answer["route"] == "told", p.answer
    p = C.ask(by["neg"])
    assert C.judge(by["neg"], p)[0], p.say


def test_a_question_about_now_or_the_trade_is_not_turned_into_a_memory():
    """Adjacent: price, opinion and greeting lines keep their own answers."""
    sc, A, B, X, Y, ev = _witnessed()
    for q in ("Morning!", f"Is {sc.short(A)} honest?", "What do you do here?"):
        p = ask(sc, X, q)
        assert (p.answer or {}).get("event_seq") != ev["seq"], (q, p.act, p.say)


# ============================================================ the supersession rule

def test_rivals_supersede_values_never_deeds_or_places():
    sc = C.Scene("dev", "rc-rivals")
    S, S2 = sc.sites[0], sc.sites[1]
    Sl, H, A, B = sc.person("chandler", S), sc.person("ostler", S2), sc.person("carter", S), sc.person("cooper", S)
    c1 = sc.claim(f"Salt costs 3 copper at {sc.name(Sl)}'s", about=Sl, kind="price")
    c2 = sc.claim(f"Salt costs 5 copper at {sc.name(Sl)}'s", about=Sl, kind="price")
    d1 = sc.claim(f"{sc.name(A)} struck {sc.name(B)}", about=A, deed="damage", ids={"actor": A, "target": B})
    d2 = sc.claim(f"{sc.name(A)} struck {sc.name(B)} again", about=A, deed="damage", ids={"actor": A, "target": B})
    i1 = sc.claim(f"the barn at {sc.name(S)} burned", about=Sl, kind="incident")
    i2 = sc.claim(f"the barn at {sc.name(S2)} burned", about=Sl, kind="incident")
    for cid in (c1, d1, i1):
        sc.learn(H, cid, "rumor", 0.9)
    sc.wait(DAY)
    for cid in (c2, d2, i2):
        sc.learn(H, cid, "rumor", 0.9)
    sc.commit()
    evs = {e.claim: e for e in RCL.beliefs(sc.g.memory, sc.g.world(), H, [RCL.ANYONE])}
    assert evs[c1].superseded == c2 and not evs[c2].superseded
    assert not evs[d1].superseded and not evs[i1].superseded and not evs[i2].superseded


# ============================================================ the experience: answers read as people talking

def test_answers_carry_the_fact_and_how_it_is_known_and_are_not_one_template():
    """Gameplay quality: across the dev corpus's answers, the offline spoken line is the speaker's own words (no brief
    leaks as speech), keeps the fact, and varies between speakers while one speaker keeps one way of putting things."""
    cases = [c for c in C.build("dev", ["witnessed", "told", "accident", "participant"]) if c.expect == "answer"]
    by_speaker: dict = {}
    routes = set()
    for c in cases:
        p = C.ask(c)
        if p.act != "answer" or not p.answer:
            continue
        line = SP.scripted_line(p.__dict__).strip('"')
        routes.add(p.answer.get("route"))
        assert not line.lower().startswith(("remembers:", "has heard:", "tells what they saw:")), line   # no brief leaks as speech
        body = p.say.split(": ", 1)[-1].split(";")[0].rstrip(".").replace('"', "'")   # a quoted line is quoted inside the speaker's
        body = re.sub(r"\bthe speaker\b", "me", body)   # conv3: the speaker named in a brief is said as "me"
        assert body.lower()[:20] in line.lower(), (p.say, line)                                         # the fact is said
        by_speaker.setdefault((c.world.tag, c.npc), []).append(line)
    firsts = [ls[0] for ls in by_speaker.values()]
    openers = {" ".join(re.findall(r"[a-z']+", x.lower())[:2]) for x in firsts}
    assert len(firsts) >= 12 and len(openers) / len(firsts) >= 0.4, (len(openers), len(firsts), sorted(openers))
    assert {"witnessed", "told"} <= routes, routes


# ============================================================ through the play loop

def test_the_play_loop_answers_a_witness_question_from_the_witnessed_event():
    """The same path end to end: the PC says the line in play (interpretation, plan, contract, scripted narrator)."""
    sc, A, B, X, Y, ev = _witnessed()
    g = sc.g
    g.play(f'say "Who hit {sc.short(B)}?" to {sc.short(X)}')
    sp = next(b.get("speech") for b in g.store.get_meta("last_contract")["contract"]["beats"] if b.get("speech"))
    assert sp["act"] == "answer" and has(sp["say"], *sc.refs(A)), sp
    trace = g.store.get_meta("last_contract")["contract"].get("knowledge", {})
    assert ev["seq"] in sp.get("memory_refs", []) or str(ev["seq"]) in str(trace), (sp, trace)


def test_the_same_words_in_two_places_are_two_moments_told_apart_by_the_place_asked():
    """Old and ambiguous references: the same insult, between the same two, at two places; the question's place picks one."""
    sc = C.Scene("dev", "rc-two-places")
    S1, S2 = sc.sites[0], sc.sites[2]
    A, B, X = sc.person("tanner", S1), sc.person("cooper", S1), sc.person("dyer", S1)
    e1 = sc.deed("insult", A, B, S1)
    for who in (A, B, X):
        sc.move(who, S2)
    sc.wait(DAY)
    e2 = sc.deed("insult", A, B, S2)
    sc.wait(3 * DAY)
    sc.pc_to(S2)
    sc.commit()
    for loc, ev in ((S1, e1), (S2, e2)):
        p = ask(sc, X, f"Did you hear {sc.short(A)} insult {sc.short(B)} at {sc.name(loc)}?")
        assert p.act == "answer" and p.answer["event_seq"] == ev["seq"], (sc.name(loc), p.say, p.answer)
