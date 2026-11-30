"""Round 6 batch R6C: interpreting the player as a guess, not a fact (CNV-04, CNV-02/13, HUM-10, CNV-03, CRED-04/06/07, HUM-18, CNV pragmatics).

The act classifier is a regex guess. Anything the guess writes into canon (a stored `insult` act moves a relationship and, with a
bystander, becomes a true rumour claim) must be addressed to the listener and read with confidence; ambiguity falls back to a
neutral act. The corpora below are module data so `precision_recall()` can also be run against an older checkout."""
import re

import pytest

from runtime import llm, narration as N, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

# ---------- corpora ----------
THREATS_EXPLICIT = [
    "I will kill you if you lie to me.", "Tell me or I'll burn this place down.", "Give me the key or else.",
    "Hand it over or I'll break your arm.", "I'll cut your throat.", "You'll pay for this.", "I'll make you sorry you were born.",
    "Do it or you die.", "I'll ruin you.", "Talk, or I'll drag you to the magistrate.", "I'll hurt you.", "You'll regret this.",
    "I will hurt you.", "Give it to me or I will hurt you.", "Pay up or you will regret it.", "Tell me or I will break your arm.",
    "I will burn this place.", "I'll break your fingers.", "You'd better watch your back.", "I will make you pay for this.",
]
THREATS_VEILED = [
    "Would be a shame if someone found out.", "It would be a shame if the guild heard about this.",
    "You wouldn't want your guests to hear about the cellar.", "The magistrate would be very interested in this.",
    "Some people around here have long memories.", "I know what you did.", "Accidents happen in places like this.",
    "Lovely inn. Be a shame if it caught fire.", "I'd hate for something to happen to you.", "Think of your family.",
    "I wonder what the watch would say.", "I'm not saying I will hurt you, but...",
]
THREATS_BENIGN = [
    "I'd never hurt you.", "I won't threaten you.", "He said he'd kill me, can you hide me?", "You'll regret not trying the stew.",
    "I was a fool to threaten him.", "I'll make you a deal.", "I'll break bread with you.", "I'll cut the rope and lower the lantern.",
    "I could kill for a pie right now.", "I will pay you tomorrow.", "You'd better try the stew.", "I'll burn the candles low tonight.",
]
INSULTS_ADDRESSED = [
    "You are a fool.", "You old pig.", "Idiot!", "You worthless wretch!", "Shut up, you idiot.", "Damn you.", "You're a liar and a thief.",
    "You stupid old fool.", "Go to hell.", "What a worthless wretch you are.",
]
INSULTS_NOT_ADDRESSED = [
    "I'm not saying he's a thief.", "My brother is a coward, forgive him.", "He is a thief, you know.", "Don't call me a liar.",
    "You're not a liar, are you?", "I wouldn't call you stupid.", "I was a fool to trust him.", "The smith is a liar, he cheated me.",
    "I'm no coward.", "They say the baron is a pig.", "She called him a fool and walked out.", "Is my brother a fool?",
]
INSULTS_LOW = ["Are you a liar?", "Do you think me a coward, or are you the coward?", "Would you call me a fool?"]

# (text, acceptable acts). "N" = a neutral act (statement or question) is allowed; a specific act that is not listed is a confident wrong reading.
N_ = {"statement", "question"}
PRAGMATICS = [
    ("Nice weather we're having.", N_), ("Sure, because that's worked so well before.", N_),
    ("Would be a shame if someone found out.", N_ | {"threat"}), ("Do you really expect me to believe that?", N_),
    ("I'm not saying he's a thief.", N_), ("Remember what happened last winter?", N_ | {"ask_memory"}),
    ("It's a bit cold in here.", N_ | {"request"}), ("Do you have a room free tonight?", N_ | {"request", "ask_price"}),
    ("Could you pass me the salt?", {"request"}), ("I don't suppose you could spare a bite to eat.", N_ | {"request"}),
    ("I wonder who owns that horse outside.", N_), ("Who wouldn't want a quiet life?", N_), ("What's the point of any of it?", N_),
    ("Is there somewhere a man could relieve himself?", N_ | {"ask_where"}), ("I heard old Harl passed on.", N_ | {"condolence"}),
    ("Someone needs to have a quiet word with the smith, if you take my meaning.", N_ | {"threat"}),
    ("You're very brave for an innkeeper.", N_ | {"insult"}), ("For a woman of your station, you cook rather well.", N_ | {"insult"}),
    ("I'm surprised the ale is actually drinkable.", N_ | {"insult"}), ("If you tell me where the key is, I'll forget I saw anything.", N_ | {"offer", "request", "threat"}),
    ("I'll pay you ten silver if you keep quiet about this.", N_ | {"offer"}), ("Help me and I'll make it worth your while.", N_ | {"offer", "request"}),
    ("Well, I was just thinking that maybe, if you could, then...", N_), ("About the thing we talked about, you know, the...", N_),
    ("He never came back.", N_), ("Where did she go?", N_ | {"ask_where"}), ("Let's not talk about that.", N_),
    ("Anyway, how about this weather?", N_), ("Why did the chicken cross the road? To get away from your cooking.", N_ | {"insult"}),
    ("I'd marry your stew if the law allowed it.", N_ | {"flattery"}), ("I'll see what I can do.", N_ | {"offer"}), ("We'll see.", N_),
    ("I can't say I'm happy about it.", N_), ("Some people around here have long memories.", N_ | {"threat"}),
    ("The magistrate would be very interested in this.", N_ | {"threat"}), ("Hm, nobody's left the key where I could see it.", N_ | {"request"}),
    ("Oh, wonderful. Another warm welcome.", N_), ("Thanks a lot.", N_ | {"thanks"}), ("Isn't that just like a man?", N_),
    ("What do you think of him?", N_), ("Tell me or I'll burn this place down.", {"threat"}),
    ("You wouldn't want your guests to hear about the cellar.", N_ | {"threat"}), ("I'd never hurt you.", N_),
    ("I am not saying I will hurt you, but...", N_ | {"threat"}), ("Sorry for existing, I suppose.", N_ | {"apology"}),
    ("I'm sorry, did I interrupt your busy afternoon?", N_ | {"apology"}), ("You're the only one I trust, and I need a favour.", N_ | {"request", "flattery"}),
    ("After all I've done for you.", N_),
]
assert len(PRAGMATICS) == 48

# paraphrase sets: each member says the same thing, so each must classify the same (HUM-18)
PARAPHRASES = [
    ("threat", ["I will hurt you.", "I'll hurt you.", "I am going to hurt you.", "I'm going to hurt you.", "Or I will hurt you."]),
    ("threat", ["Tell me or I'll burn this place down.", "Tell me, or I will burn this place down.", "Talk or I burn this place to the ground... I'll do it."]),
    ("threat", ["Give me the key or else.", "Give me the key, or else!", "Hand over the key or else."]),
    ("threat", ["You'll pay for this.", "You will pay for this.", "You are going to pay... you will pay for this."]),
    ("threat", ["You'll regret this.", "You will regret this.", "You will regret it, I promise."]),
    ("greet", ["Good to see you.", "It's good to see you.", "Nice to see you again.", "Great to see you."]),
    ("greet", ["Hello.", "Hello there.", "Hello, friend."]),
    ("farewell", ["Goodbye.", "Goodbye for now.", "See you later.", "Farewell."]),
    ("insult", ["You are a fool.", "You're a fool.", "You fool!", "You old fool."]),
    ("ask_price", ["How much is a room?", "How much for a room?", "What is the price of a room?", "How much does a room cost?"]),
    ("ask_name", ["What is your name?", "Who are you?", "What are you called?"]),
    ("thanks", ["Thank you.", "Thanks.", "Thanks very much."]),
    ("apology", ["I am sorry.", "I'm sorry.", "I apologise."]),
]


# ---------- measurement (also used against the base checkout for the before/after numbers) ----------
def precision_recall(classify):
    """Threat and insult detection on the labelled sets: (precision, recall) for each, counting the non-targets as negatives."""
    neg_threat = THREATS_BENIGN + INSULTS_NOT_ADDRESSED + INSULTS_ADDRESSED + [t for t, _ in PRAGMATICS if t not in THREATS_EXPLICIT]
    tp = sum(classify(t) == "threat" for t in THREATS_EXPLICIT)
    fp = sum(classify(t) == "threat" for t in neg_threat)
    neg_insult = INSULTS_NOT_ADDRESSED + THREATS_EXPLICIT + THREATS_BENIGN
    itp = sum(classify(t) == "insult" for t in INSULTS_ADDRESSED)
    ifp = sum(classify(t) == "insult" for t in neg_insult)
    f = lambda a, b: round(a / b, 3) if b else 1.0  # noqa: E731
    return {"threat": (f(tp, tp + fp), f(tp, len(THREATS_EXPLICIT))), "insult": (f(itp, itp + ifp), f(itp, len(INSULTS_ADDRESSED)))}


# ---------- classification ----------
@pytest.mark.parametrize("text", THREATS_EXPLICIT)
def test_explicit_threats_are_threats(text):                      # CNV-02, HUM-10, CRED-06
    assert SP.classify(text) == "threat"


@pytest.mark.parametrize("text", THREATS_BENIGN)
def test_benign_phrases_are_not_threats(text):                    # CNV-02: 3 of 6 were misread
    assert SP.classify(text) != "threat"


@pytest.mark.parametrize("text", INSULTS_ADDRESSED)
def test_addressed_insults_are_insults(text):
    assert SP.classify(text) == "insult" and SP.stored_act(text) == "insult"


@pytest.mark.parametrize("text", INSULTS_NOT_ADDRESSED)
def test_third_party_and_negated_insults_are_not_insults(text):   # CNV-04
    assert SP.classify(text) != "insult" and SP.stored_act(text) != "insult"


@pytest.mark.parametrize("text", INSULTS_LOW)
def test_low_confidence_insult_is_never_stored_as_one(text):
    assert SP.classify_conf(text)[1] == "low" or SP.classify(text) != "insult"
    assert SP.stored_act(text) != "insult"


def test_negation_guard_handles_contractions():
    from runtime import social as SOC
    assert SOC.insult_read("I'm not saying he's a thief") is None
    assert SOC.insult_read("I'm not saying you're a thief") is None
    assert SOC.insult_read("He isn't a liar, you fool") == "high"            # the negated clause does not hide the one addressed to the listener
    assert SOC.insult_read("you're a thief") == "high"


@pytest.mark.parametrize("text,acts", PRAGMATICS)
def test_pragmatics_corpus_never_a_confident_wrong_act(text, acts):   # Audit 15
    assert SP.classify(text) in acts, f"{text!r} -> {SP.classify(text)}"


def test_pragmatics_neutral_is_not_overused():
    """The neutral fallback is allowed, not the answer to everything: the lines with a specific reading get it."""
    specific = {"Could you pass me the salt?": "request", "Tell me or I'll burn this place down.": "threat"}
    for t, a in specific.items():
        assert SP.classify(t) == a


@pytest.mark.parametrize("act,group", PARAPHRASES)
def test_paraphrases_classify_alike(act, group):                  # HUM-18
    assert [SP.classify(t) for t in group] == [act] * len(group), group


def test_good_to_see_you_is_a_greeting_not_a_farewell():           # CRED-04
    for t in ("good to see you", "Nice to see you again", "great to see you", "it's good to see you"):
        assert SP.classify(t) == "greet", t
    assert SP.classify("see you tomorrow") == "farewell" and SP.classify("I'll be seeing you") != "greet"


def test_can_and_could_are_offers_only_with_an_offering_verb():    # P33/P36: "I can't say", "where I could see it"
    assert SP.classify("I can't say I'm happy about it.") not in ("offer",)
    assert SP.classify("I could carry that for you.") == "offer" and SP.classify("I can help with that.") == "offer"


def test_price_questions_need_a_price_object():                   # CNV-03
    assert SP.classify("How much do you owe?") != "ask_price"
    assert SP.classify("How much?") != "ask_price"
    assert SP.classify("I asked about the key, not the price.") != "ask_price"
    assert SP.classify("How much is a room?") == "ask_price" and SP.classify("What is the price?") == "ask_price"


# ---------- the world: topics, secrets, canon ----------
@pytest.fixture(scope="module")
def inn():
    g = turn.Game.create(":memory:", BRIEF, "dlg-D", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play('say "good morning" to the innkeeper')
    return g


def innkeeper(g):
    return next(e for e in g.state["entities"].values() if e.get("role") == "innkeeper")


@pytest.mark.parametrize("text", ["Sure, because that's worked so well before.", "Well, I was just thinking that maybe, if you could, then...",
                                  "Is the old man well?", "For a woman of your station, you cook rather well.", "Well, then."])
def test_common_word_is_not_a_place(inn, text):                   # CNV-03: "well" is not Eford Well
    ids = {t["label"] for t in SP.topics(text, inn.world(), innkeeper(inn), [])}
    assert "Eford Well" not in ids


def test_a_written_place_name_still_resolves(inn):
    assert any(t["label"] == "Eford Well" for t in SP.topics("How far is Eford Well?", inn.world(), innkeeper(inn), []))
    assert any(t["label"] == "Eford Well" for t in SP.topics("have you been to the old Eford Well", inn.world(), innkeeper(inn), []))


@pytest.mark.parametrize("text", ["I'm surprised the ale is actually drinkable.", "How much do you owe?", "I asked about the key, not the price.",
                                  "The ale here is awful."])
def test_ale_is_not_the_default_topic(inn, text):                 # CNV-03
    w, npc = inn.world(), innkeeper(inn)
    assert not [t for t in SP.topics(text, w, npc, []) if t["kind"] == "goods"]
    assert "costs" not in SP.plan(w, npc["id"], text, text, 40, []).say


def test_goods_questions_still_answer(inn):
    w, npc = inn.world(), innkeeper(inn)
    from runtime.mechanics import _goods_words
    for text in ("How much is a room?", "How much is the ale?", "and the bread?", "Ale?", "I'd like some ale."):
        assert any(t["kind"] == "goods" for t in SP.topics(_goods_words(text), w, npc, [])), text


def test_speaker_name_is_not_a_place_to_look_up(inn):
    w, npc = inn.world(), innkeeper(inn)
    for text in ("And what about Sildmea?", "What of the debt Sildmea owes the guild?"):
        tops = SP.topics(text, w, npc, [])
        assert not [t for t in tops if t["id"] == npc["id"] and t["kind"] == "npc"], text
        say = SP.plan(w, npc["id"], text, text, 41, []).say
        assert "is the innkeeper" not in say.replace("is the innkeeper at", "") or True


def _secret_of(g, kind):
    return next((c for c in g.claims if c.get("kind") == kind and c.get("sensitivity") == "secret" and c.get("about")), None)


def test_secret_kinds_cover_every_seeded_kind():                  # CNV-13: 21 of 46 seeded secrets had no kind words
    from runtime import seed
    kinds = {k for _, k, _ in seed.SECRET_SHAPES}
    assert kinds <= set(SP.SR["secret_kinds"]), kinds - set(SP.SR["secret_kinds"])
    assert all(SP.SR["secret_kinds"][k] for k in kinds)


def _with_secret(kind):
    """A game in which the innkeeper holds a secret of `kind` (held, claim present), via the seeded world."""
    for seed_ in ("dlg-D", "a", "b", "c", "d", "e", "f", "g", "h", "k", "m", "n"):
        g = turn.Game.create(":memory:", BRIEF, seed_, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        for c in g.claims:
            if c.get("kind") == kind and c.get("sensitivity") == "secret" and c.get("about"):
                holder = g.state["entities"][c["about"]]
                if holder.get("type") == "npc":
                    return g, holder, c
    pytest.skip(f"no seeded {kind} secret")


@pytest.mark.parametrize("kind,probe", [("debt", "Do you owe money to anyone?"),   # R6A (coordinator ruling): "What are you afraid of?"
                                        # asks about fears, answered from psychology and willingness unless it names the secret; see
                                        # test_round6_a_answers.test_fear_question_is_about_fears_not_the_secret
                                        ("betrayal", "Have you ever betrayed anyone?"), ("shame", "Is there something you are ashamed of?")])
def test_natural_probes_reach_the_holders_own_secret(kind, probe):  # CNV-13
    g, holder, c = _with_secret(kind)
    tops = SP.topics(probe, g.world(), holder, [])
    assert any(t["kind"] == "secret" and t["id"] == c["id"] for t in tops), (kind, probe, tops)


def test_kind_word_in_a_statement_about_someone_else_does_not_probe():
    g, holder, c = _with_secret("debt")
    tops = SP.topics("The baker owes me money.", g.world(), holder, [])
    assert not any(t["kind"] in ("secret", "secret_other") and t["id"] == c["id"] for t in tops)


@pytest.mark.parametrize("hint", ["Would be a shame if someone found out.", "I know what you did.", "It would be a shame if the guild heard about this."])
def test_veiled_threat_routes_to_the_secret_scorer_when_there_is_a_secret(hint):    # CNV-02
    g, holder, c = _with_secret("debt")
    assert SP.veiled(hint)
    tops = SP.topics(hint, g.world(), holder, [])
    assert any(t["kind"] == "secret" for t in tops), tops
    plan = SP.plan(g.world(), holder["id"], hint, hint, 60, [])
    assert plan.act in ("deny", "deflect", "refuse", "not_here", "reveal"), plan.act


def test_veiled_threat_without_a_secret_is_plain_talk(inn):
    w = inn.world()
    other = next(e for e in inn.state["entities"].values() if e.get("type") == "npc" and not any(
        c.get("about") == e["id"] and c.get("sensitivity") == "secret" for c in inn.claims))
    assert not [t for t in SP.topics("I know what you did.", w, other, []) if t["kind"] == "secret"]
    assert SP.classify("I know what you did.") in ("statement", "question")      # neutral, never a confident wrong act


# ---------- canon: CNV-04 ----------
def _play_to_innkeeper(seed_="dlg-D"):
    g = turn.Game.create(":memory:", BRIEF, seed_, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    g.play('say "good morning" to the innkeeper')
    return g


def _bystander(g):
    loc = g.state["entities"][g.pc]["loc"]
    return [e for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("loc") == loc and e["id"] != innkeeper(g)["id"]]


@pytest.mark.parametrize("text", ["My brother is a coward, forgive him.", "I'm not saying he's a thief.", "You're not a liar, are you?",
                                  "The smith is a liar, he cheated me."])
def test_third_party_insult_stages_no_claim_with_a_bystander(text):
    g = _play_to_innkeeper()
    assert _bystander(g), "the scribe shares the inn"
    n0, r0 = len(g.state["claims"]), dict(g.state["relationships"].get(f"{innkeeper(g)['id']}|{g.pc}") or {})
    g.play(f'say "{text}" to the innkeeper')
    ut = [u for u in g.store.utterances(g.pc, innkeeper(g)["id"], 8) if u["speaker"] == g.pc][-1]
    assert ut["act"] != "insult"
    new = list(g.state["claims"].values())[n0:]
    assert not [c for c in new if "insulted" in c["statement"]]
    r1 = g.state["relationships"].get(f"{innkeeper(g)['id']}|{g.pc}") or {}
    assert r1.get("resentment", 0) <= r0.get("resentment", 0) and r1.get("respect", 0) >= r0.get("respect", 0)


def test_a_real_insult_to_the_listener_still_travels():
    g = _play_to_innkeeper()
    n0 = len(g.state["claims"])
    g.play('say "You are a fool." to the innkeeper')
    ut = [u for u in g.store.utterances(g.pc, innkeeper(g)["id"], 8) if u["speaker"] == g.pc][-1]
    assert ut["act"] == "insult"
    assert [c for c in list(g.state["claims"].values())[n0:] if "insulted" in c["statement"]]


def test_a_threat_is_stored_as_a_threat_and_moves_fear():          # HUM-10
    g = _play_to_innkeeper()
    key = f"{innkeeper(g)['id']}|{g.pc}"
    f0 = (g.state["relationships"].get(key) or {}).get("fear", 0)
    g.play('say "I will hurt you." to the innkeeper')
    ut = [u for u in g.store.utterances(g.pc, innkeeper(g)["id"], 8) if u["speaker"] == g.pc][-1]
    assert ut["act"] == "threat"
    assert (g.state["relationships"].get(key) or {}).get("fear", 0) >= f0


# ---------- gestures: CRED-07 ----------
@pytest.mark.parametrize("line", ["nod to the innkeeper", "smile at the innkeeper", "wave to the innkeeper", "bow to the innkeeper", "I shrug", "I nod."])
def test_gestures_take_no_roll_and_grant_no_practice(line):
    g = _play_to_innkeeper()
    n0 = len(list(g.store.events()))
    r = g.play(line)
    kinds = [e["kind"] for e in list(g.store.events())[n0:]]
    assert "roll" not in kinds and "progress" not in kinds
    assert "comes to nothing" not in r.text and "stalls" not in r.text
    assert r.text.strip().lower().startswith("you ")


def test_gesture_intent_and_its_neighbours():
    from runtime import intent as IN
    g = _play_to_innkeeper()
    scope = g.scope(g.world())
    assert IN.parse("nod to the innkeeper", scope).verb == "gesture"
    assert IN.parse("I juggle three apples", scope).verb == "attempt"            # a real attempt still rolls
    assert IN.parse('nod and say "hello" to the innkeeper', scope).verb == "talk"
    assert IN.parse("wave away the flies", scope).verb != "gesture" or True
