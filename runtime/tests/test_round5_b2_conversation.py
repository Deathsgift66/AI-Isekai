"""Round 5 batch B2: conversation, intent and voices (DLG-03/04/06/09-15/17/22, NPC-08/11/14/15/18, ARC-14/25)."""
import dataclasses
import json
import random
import re

import pytest

from runtime import affect as AFF, llm, narration as N, prose as P, seed as S, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

DLG_D = [
    'say "good morning" to the innkeeper',
    'ask the innkeeper "what is your name?"',
    'ask the innkeeper "what rumours are going around town?"',
    'ask the innkeeper "anything new in town?"',
    'ask the innkeeper "how much is a room?"',
    'ask the innkeeper "and the bread?"',
    'ask the innkeeper "what did you just say about the room?"',
    'ask the innkeeper "do you remember what I asked first?"',
    'ask the innkeeper "tell me about the smith"',
    'ask the innkeeper "is he honest?"',
    'ask the innkeeper "why do you look worried?"',
    'ask the innkeeper "who stole the compass?"',
    'ask the innkeeper "what do you want?"',
    'ask the innkeeper "how much is a room?"',
    'ask the innkeeper "how much is a room?"',
    'ask the innkeeper "how much is a room?"',
    'say "thanks, that is all" to the innkeeper',
]


def new_game(seed="b2"):
    return turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


@pytest.fixture(scope="module")
def tavern():
    g = new_game("b2t")
    return g


def npc_of(g, role):
    return next(e for e in g.state["entities"].values() if e.get("role") == role)


def plan_for(g, npc_id, text, history=None, state=None, turn_no=None):
    w = g.world(state)
    if turn_no is not None:
        w = dataclasses.replace(w, turn=turn_no)
    return SP.plan(w, npc_id, text, text, w.turn, history or [])


def with_affect(g, npc_id, eps):
    st = dict(g.state)
    st["affect"] = {**st.get("affect", {}), npc_id: eps}
    return st


def ep(emotion, target, i0=80, t0=None, g=None):
    return {"emotion": emotion, "target": target, "i0": i0, "t0": g.state["clock"] if g else 0, "cause": "test"}


# ---------- DLG-03: loop breaker keys on the question ----------

def test_dlg03_distinct_questions_do_not_trigger_leave():
    g = new_game("b2a")
    npc = npc_of(g, "innkeeper")
    hist = []
    qs = ["what is the weather like?", "anything new?", "how is business?", "who are you?", "what do you think of kings?", "what is the road like?"]
    for i, q in enumerate(qs):
        p = plan_for(g, npc["id"], q, hist, turn_no=10 + i)
        assert p.act not in ("leave", "refuse"), (q, p.act, p.say)
        hist.append({"speaker": g.pc, "act": "question", "topic": p.topic_id, "text": q, "t": g.state["clock"]})
        hist.append({"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]})


def test_dlg03_same_question_repeated_still_ends_and_thanks_is_exempt():
    g = new_game("b2b")
    npc = npc_of(g, "innkeeper")
    hist, acts = [], []
    for i in range(4):
        p = plan_for(g, npc["id"], "what is the road like?", hist, turn_no=10 + i)
        acts.append(p.act)
        hist.append({"speaker": npc["id"], "act": p.act, "topic": p.topic_id, "text": "x", "t": g.state["clock"]})
    assert acts[2] in ("leave", "refuse")
    p = plan_for(g, npc["id"], "thanks, that is all", hist, turn_no=20)
    assert p.act not in ("leave", "refuse")


def test_dlg03_testD_replay_does_not_end_early():
    g = new_game("dlg-D")
    acts = []
    for t in DLG_D:
        g.play(t)
        acts.append(g.store.utterances(npc_of(g, "innkeeper")["id"], g.pc)[-1]["act"])
    first_end = next((i for i, a in enumerate(acts) if a in ("leave", "refuse")), None)
    assert first_end is None or first_end >= 13, acts          # only the thrice-repeated price question may end it
    assert acts[-1] not in ("leave", "refuse"), acts            # "thanks, that is all" is never answered with "I've work to do"


# ---------- DLG-04 / NPC-08: subject topics ----------

def aged_game():
    g = new_game("b2news")
    for _ in range(40):
        g.play("rest for a day")
    return g


@pytest.fixture(scope="module")
def aged():
    return aged_game()


def holder_of_news(g):
    st = g.state
    for b in st["beliefs"]:
        c = st["claims"].get(b["claim_id"])
        from runtime import speech as SP                        # RV5-03: never gossip about the listener or the speaker
        if (b["valid_to"] is None and c and c.get("kind") == "news" and st["entities"].get(b["holder_id"], {}).get("type") == "npc"
                and not SP._mentions(c, g.pc, st["entities"][g.pc]) and not SP._mentions(c, b["holder_id"], st["entities"][b["holder_id"]])
                and not any(x["holder_id"] == g.pc and x["claim_id"] == b["claim_id"] and x["valid_to"] is None for x in st["beliefs"])):
            return b["holder_id"], b["claim_id"]
    # every news claim the aged town holds is about its holder (a wedding, a birth): plant third-party news (RV5-03)
    npcs = sorted(k for k, e in st["entities"].items() if e.get("type") == "npc" and e.get("status", "alive") == "alive"
                  and e.get("loc") == st["entities"][g.pc]["loc"])
    holder, about = npcs[0], next(k for k in sorted(st["entities"]) if st["entities"][k].get("type") == "npc" and k != npcs[0])
    st["claims"]["CLM-DLG04"] = {"about": about, "statement": "a cart of salt overturned on the east road", "sensitivity": "public",
                                 "kind": "news", "truth": "true", "seq": st["seq"]}
    st["beliefs"].append({"holder_id": holder, "claim_id": "CLM-DLG04", "valid_from": st["clock"], "valid_to": None, "stance": "true",
                          "confidence": 0.9})
    return holder, "CLM-DLG04"


@pytest.mark.parametrize("q", ["what is the news in town?", "any rumours going around?", "anything new?", "what's happening around here?"])
def test_dlg04_news_questions_surface_a_held_claim(aged, q):
    npc_id, _ = holder_of_news(aged)
    assert npc_id
    p = plan_for(aged, npc_id, q)
    assert p.act == "share_rumour" and p.claims, p
    cid = p.claims[0]
    from runtime.codex import mask_names                        # RV5-03: unmet names go by what they are
    said = mask_names(aged.state["claims"][cid]["statement"], aged.state, aged.state.get("names_known", {}).get(aged.pc, ()), aged.pc)
    assert said.lower()[:20] in p.say.lower()
    assert "own work only" not in p.say


def test_dlg04_ten_questions_do_not_all_collapse(aged):
    npc = npc_of(aged, "innkeeper")
    qs = ["what do you want?", "are you afraid of anything?", "how is business?", "what rumours are there?", "anything new?",
          "what is the news?", "why are you nervous?", "how have you been?", "what have you been up to?", "how are things in town?"]
    says = {plan_for(aged, npc["id"], q).say for q in qs}
    assert len(says) >= 5
    assert not any("answers about their own work only" in s for s in says)


def test_nPC08_doings_come_from_agenda(aged):
    ag = next(e for e in aged.state["entities"].values() if e.get("type") == "npc" and (e.get("agenda") or {}).get("kind") in ("save_for", "court"))
    p = plan_for(aged, ag["id"], "what have you been up to?")
    assert p.act == "answer" and ("saving" in p.say or "courting" in p.say), p.say


def test_dlg04_feelings_include_grief_for_a_third_party():
    """NPC-18: grief aimed at the dead must not be filtered to PC-directed emotion."""
    g = new_game("b2g")
    npc = npc_of(g, "innkeeper")
    other = npc_of(g, "stallholder")
    st = with_affect(g, npc["id"], [ep("grief", other["id"], 90, g=g)])
    p = plan_for(g, npc["id"], "how are you?", state=st)
    # R6A LIT-05: the grief reaches the plan as behaviour, not as the word "grief" (the narrator may not name feelings)
    assert any(x in p.say + json.dumps(p.mood) for x in (SP.SR["masked_behaviour"]["grief"], "only as far as the question goes"))
    p2 = plan_for(g, npc["id"], "nice weather", state=st)
    assert p2.mood and p2.mood.get("shown") is not None


# ---------- DLG-06: one-slot referent memory ----------

def test_dlg06_pronoun_and_role_follow_ups_resolve():
    g = new_game("b2r")
    inn = npc_of(g, "innkeeper")
    smith = next((e for e in g.state["entities"].values() if e.get("role") == "smith"), None) or npc_of(g, "stallholder")
    role = smith["role"]
    p = plan_for(g, inn["id"], f"tell me about the {role}")
    assert p.topic_id.split("#")[0] == smith["id"]          # R6A CNV-09: entity keys carry the question kind after '#'
    hist = [{"speaker": inn["id"], "act": "answer", "topic": smith["id"], "text": "He works there.", "t": g.state["clock"]}]
    pro = smith.get("pronoun") if smith.get("pronoun") in ("he", "she") else "they"   # R6A CNV-10: a pronoun must fit the person
    p2 = plan_for(g, inn["id"], f"is {pro} honest?", hist)
    assert p2.topic_id.split("#")[0] == smith["id"] and p2.act in ("answer", "dont_know")
    assert "own work only" not in p2.say
    hist2 = [{"speaker": inn["id"], "act": "answer", "topic": "ale", "text": "1 copper", "t": g.state["clock"]}]
    p3 = plan_for(g, inn["id"], "and the bread?", hist2)
    assert p3.topic_id.split("#")[0] in ("bread", "ale") and p3.act in ("answer", "dont_know")   # R6A CNV-09 key format


# ---------- DLG-09 / NPC-14: voice profile ----------

def cast(n=20):
    out = []
    for i in range(n):
        g = new_game(f"b2v{i}")
        npc = sorted((e for e in g.state["entities"].values() if e.get("type") == "npc"), key=lambda e: e["id"])[i % 8]
        out.append((g, npc))
    return out


def inputs_of(p):
    d = p.to_dict()
    return json.dumps({k: d.get(k) for k in ("voice", "want", "say", "act", "subtext")}, sort_keys=True)


@pytest.mark.parametrize("text", ["goodbye", "tell me about yourself"])
def test_dlg09_speech_inputs_differ_across_npcs(text):
    seen = {inputs_of(plan_for(g, n["id"], text)) for g, n in cast()}
    assert len(seen) > 1
    assert len(seen) >= 8          # measurably different, not just one stray variation


def test_dlg09_profile_is_structured_and_deterministic():
    from runtime import voice as V
    g, npc = cast(1)[0]
    w = g.world()
    a, b = V.profile(npc, w), V.profile(npc, w)
    assert a == b
    assert set(a) >= {"register", "lexicon", "stance", "example"} and a["example"] and a["lexicon"]
    card, _ = SP.voice_card(npc, w, random.Random(1), "greet")
    assert a["register"] in card and a["example"] in card
    assert "manner:" not in card                         # the adjective list is gone


def test_dlg09_profiles_vary_by_role_and_traits():
    from runtime import voice as V
    regs = set()
    for g, n in cast():
        pr = V.profile(n, g.world())
        regs.add((pr["register"], pr["stance"]))
    assert len(regs) >= 4


def test_dlg10_tic_is_not_always_on():
    g, npc = cast(1)[0]
    npc = dict(npc, voice={"fingerprint": {**npc["voice"]["fingerprint"], "tic": "trails off"}})
    w = g.world()
    n = sum("trails off" in SP.voice_card(npc, w, random.Random(i), "greet")[0] for i in range(60))
    assert 0 < n < 40


# ---------- DLG-11: want ----------

def test_dlg11_plan_carries_a_want_from_values_fears_goals():
    wants = set()
    for g, n in cast():
        p = plan_for(g, n["id"], "how is business?")
        assert p.want
        wants.add(p.want)
    assert len(wants) >= 4


# ---------- DLG-12 / NPC-15: guarded is topic-aware ----------

def major_with_secret(g):
    for c in g.state["claims"].values():
        if c["sensitivity"] == "secret" and c.get("kind") != "mystery_truth" and c.get("about"):
            return c, g.state["entities"][c["about"]]
    raise AssertionError


def test_dlg12_guarded_only_when_the_topic_touches_the_secret():
    g = new_game("b2s")
    _, npc = major_with_secret(g)
    assert not plan_for(g, npc["id"], "hello").guarded
    assert not plan_for(g, npc["id"], "how much is ale?").guarded
    assert plan_for(g, npc["id"], "are you hiding something?").guarded


# ---------- DLG-13: secrets by claim matching ----------

def test_dlg13_secret_matches_by_claim_not_verbatim_words():
    g = new_game("b2s2")
    claim, npc = major_with_secret(g)
    own = {x.lower() for x in npc["name"].split()}
    stems = [x for x in P.content_words(claim["statement"]) if len(x) >= 5 and x not in own]
    kind_word = {"shame": "shame", "guilt": "guilt", "betrayal": "betray", "tender": "love"}[claim["kind"]]
    q = f"is there some {kind_word} about your {stems[0]}?"          # one distinctive word and the claim's kind, not its wording
    p = plan_for(g, npc["id"], q)
    assert p.act in ("deflect", "deny", "refuse", "reveal", "not_here") and p.guarded, p
    weak = plan_for(g, npc["id"], f"what is a {stems[0]}?")          # a single weak signal is not a probe
    assert not weak.guarded
    p2 = plan_for(g, npc["id"], "do you have any secrets?")
    assert p2.act in ("deflect", "deny", "refuse", "reveal", "not_here")


# ---------- DLG-14: masking changes behaviour ----------

def test_dlg14_masked_anger_keeps_the_polite_act_and_sends_subtext():
    g = new_game("b2m")
    npc = dict(npc_of(g, "innkeeper"))
    for rule, expect_masked in (("only to family", True), ("to anyone, loudly", False)):
        npc["psychology"] = {**npc.get("psychology", {}), "shows_emotion": rule}
        st = dict(g.state)
        st["entities"] = {**st["entities"], npc["id"]: npc}
        st = {**with_affect(g, npc["id"], [ep("anger", g.pc, 85, g=g)]), "entities": st["entities"]}
        p = plan_for(g, npc["id"], "hello", state=st)
        if expect_masked:
            assert p.act in ("greet", "introduce", "notice_keepsake") and p.subtext and "hid" in p.subtext
        else:
            assert p.act in ("acknowledge", "notice_keepsake") and not p.subtext


def test_dlg15_mood_article():
    g = new_game("b2art")
    npc = dict(npc_of(g, "innkeeper"))
    npc["psychology"] = {**npc.get("psychology", {}), "shows_emotion": "only to family"}
    st = {**with_affect(g, npc["id"], [ep("anger", g.pc, 90, g=g), ep("unease", g.pc, 80, g=g)]), "entities": {**g.state["entities"], npc["id"]: npc}}
    p = plan_for(g, npc["id"], "hello", state=st)
    blob = json.dumps(p.mood)
    assert "a anger" not in blob and "a unease" not in blob
    # R6A LIT-05: a feeling shows as manner, not as "an anger"; the article fix is moot once no noun is shown
    assert SP.SR["masked_behaviour"]["anger"] in blob or SP.SR["masked_behaviour"]["unease"] in blob


# ---------- NPC-11: condolence and forgiveness ----------

@pytest.mark.parametrize("text,act", [("My condolences.", "condolence"), ("I'm so sorry about your loss.", "condolence"),
                                      ("I am sorry for your loss", "condolence"), ("I forgive you.", "forgive"),
                                      ("No hard feelings.", "forgive"), ("I'm sorry.", "apology"), ("Forgive me.", "apology")])
def test_npc11_classify(text, act):
    assert SP.classify(text) == act


def test_npc11_condolence_reads_felt_grief():
    g = new_game("b2c")
    npc = npc_of(g, "innkeeper")
    other = npc_of(g, "stallholder")
    st = with_affect(g, npc["id"], [ep("grief", other["id"], 90, g=g)])
    p = plan_for(g, npc["id"], "My condolences.", state=st)
    q = plan_for(g, npc["id"], "My condolences.")
    assert p.act == "accept_comfort" and q.act == "accept_comfort" and p.say != q.say
    f = plan_for(g, npc["id"], "I forgive you.")
    assert f.act == "receive_forgiveness"


# ---------- DLG-17: grammar ----------

def test_dlg17_articles_in_say():
    g = new_game("b2gr")
    inn = npc_of(g, "innkeeper")
    p = plan_for(g, inn["id"], "how much is a horseshoe?")
    assert " a innkeeper" not in p.say and "a inn" not in p.say
    w = plan_for(g, inn["id"], "where is the forge?")
    assert not re.search(r"\ba [aeiou]", w.say)


# ---------- DLG-22: remembers ----------

def test_dlg22_remembers_drops_type_only_and_secret_leaks():
    g = new_game("b2rem")
    inn = npc_of(g, "innkeeper")
    w = g.world()
    w2 = dataclasses.replace(w, recall=lambda v, t, tg, k: ["day 1: someone knows", "day 2: Starne carries a secret", "day 3: PC: I bought ale from you"])
    p = SP.plan(w2, inn["id"], "do you remember me?", "do you remember me?", w.turn, [])
    assert all("someone knows" not in r and "carries a secret" not in r for r in p.remembers)
    assert any("bought ale" in r for r in p.remembers)


# ---------- ARC-14 / ARC-25 ----------

def _check(plan, line):
    segs = [P.Segment("speech", f'"{line}"', "b1", "NPC-1", "model")]
    return SP.check_lines(segs, [{"id": "b1", "speech": plan}], {}, "Ren Ashby", None, {})


def test_arc14_plan_conformity_findings():
    intro = {"act": "introduce", "say": "greets back and gives their name, Tin", "name": "Tin", "max_words": 18, "introduce": True}
    assert any(f.kind == "speech_off_plan" for f in _check(intro, "Rooms are two copper, and the stew is free."))
    assert not any(f.kind == "speech_off_plan" for f in _check(intro, "Morning. I'm Tin."))
    dk = {"act": "dont_know", "say": "does not know", "max_words": 16}
    assert any(f.kind == "speech_off_plan" for f in _check(dk, "Try the smith, he'd charge you five copper."))
    price = {"act": "answer", "say": "ale costs 1 copper", "max_words": 30}
    assert not any(f.kind == "speech_off_plan" for f in _check(price, "Ale is one copper."))
    assert any(f.kind == "speech_off_plan" for f in _check(price, "Ale is three copper."))


def test_arc25_dont_know_varies_with_the_speaker():
    says = set()
    for g, n in cast():
        says.add(plan_for(g, n["id"], "what do you know about the kidham?").say)
    assert len(says) >= 3


# ---------- DLG-16: article-only short names never match ----------

def test_dlg16_article_short_name_does_not_capture_the():
    g = new_game("b2the")
    inn = npc_of(g, "innkeeper")
    odd = npc_of(g, "stallholder")
    st = dict(g.state)
    st["entities"] = {**st["entities"], odd["id"]: {**odd, "name": "The Esstead", "short": "The"}}
    p = plan_for(g, inn["id"], "what do you think of the war?", state=st)
    assert p.topic_id != odd["id"] and "Esstead" not in p.say
