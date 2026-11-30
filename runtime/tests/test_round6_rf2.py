"""Round 6 review fix pass, batch RF2: validators, classifiers and evaluation tools (RV6-01, -05, -06, -07, -08, -09, -11, -18,
-19, -20, -22, -25).

The review found fixes that matched only the examples they were found on. Every item here is therefore read by a general
mechanism (clause structure, subject binding, argument roles, tense and modality scope, address), and every corpus below is
fresh: written for this batch, not taken from the earlier corpora. Hand-written sentences are probes fed to the validators and
classifiers, never model output (evidence layer A). Oracles come from event history and provider call counts where a turn is
played."""
from __future__ import annotations

import importlib.util
import random
import re
from pathlib import Path

import pytest

from runtime import continuity as CT, llm, narration as N, project, prose as P, referee as RF, speech as SP, turn
from runtime.tests.test_p01_narration import BRIEF, NOW
from runtime.tests.test_round6_a_answers import Stager, _no_limits, go_to, next_claim, role, short  # noqa: F401  (autouse fixture)

REPO = Path(__file__).resolve().parents[2]


def game(seed="rf2"):
    prov = llm.ScriptedProvider(N.scripted_narrator)
    return turn.Game.create(":memory:", BRIEF, seed, prov, now_fn=NOW), prov


def agency(text, player="", facts=(), verb="attempt"):
    """Will-boundary findings for one model sentence, with the turn's request read from the player's words and the facts."""
    segs = [P.Segment("narrate", text, "b1", None, "model")]
    beats = [{"id": f"b{i}", "fact": f} for i, f in enumerate(facts, 1)]
    args = (P.requested(player, beats),) if hasattr(P, "requested") else ()       # runs unchanged against the base tree too
    return [f.kind for f in P.check_agency(segs, [], N.intent_words(verb), *args) if f.kind.startswith("pc_")]


EAT = ("eat", ["the PC eats a meal bought from the innkeeper for 2 copper"])
PRAY = ("pray", [RF.REST_FACTS["pray"]])
WASH = ("wash", [RF.REST_FACTS["wash"]])
DRINK = ("drink some water", ["the PC drinks a cup of plain water"])
BREAD = ("I eat some of my bread", ["the PC eats the bread from the PC's pack"])


# ---------------------------------------------------------------- RV6-01 (P1): the engine's own rest acts pass the will screen

@pytest.mark.parametrize("act", ["wash", "pray", "drink some water", "eat", "meditate", "stretch"])
def test_rv601_each_rest_act_is_one_call_and_ships_model_prose(act):
    """Before: every rest act was blocked as unrequested or as a will verb, so it cost narration + repair + regenerate and
    shipped the template. The oracle is the provider's call log and the scene's own path."""
    g, prov = game()
    n0 = len(prov.calls)
    g.play(act)
    assert len(prov.calls) - n0 == 1, [q.purpose for q in prov.calls[n0:]]
    assert g.store.recent_scenes(1)[-1]["meta"].get("path") == "model"


def test_rv601_ordinary_life_never_needs_three_calls_a_turn():
    g, prov = game("rf2life")
    rng = random.Random("rf2")
    acts = ["eat", "pray", "wash", "drink some water", "rest for an hour", "look around", "wait an hour", "stretch", "meditate"]
    calls = []
    for _ in range(30):
        n0 = len(prov.calls)
        g.play(rng.choice(acts))
        calls.append(len(prov.calls) - n0)
    assert max(calls) < 3 and sum(calls) / len(calls) <= 1.0, calls


@pytest.mark.parametrize("ctx,text", [
    (EAT, "You eat a meal bought from the innkeeper."), (EAT, "You eat slowly, mopping the bowl with the crust."), (EAT, "You tear into the meal."),
    (EAT, "You have eaten the meal to the last crumb."), (PRAY, "You pray quietly while the room goes on around you."), (PRAY, "You kneel and pray."),
    (PRAY, "You close your eyes and pray for a while."), (PRAY, "You murmur a prayer."), (WASH, "You cup the water and splash your face."),
    (WASH, "You scrub your hands in the water."), (DRINK, "You take a long drink of the water."), (BREAD, "You break the bread and eat.")])
def test_rv601_the_requested_act_its_themes_and_its_steps_pass(ctx, text):
    """The allowance is derived, not listed: the player's verb and every engine fact whose subject is the PC are the request,
    in any tense; what that act acts on (its themes) and its own steps in the same chain of verbs go with it."""
    assert agency(text, ctx[0], ctx[1]) == []


@pytest.mark.parametrize("ctx,text", [
    (EAT, "You eat and then promise the innkeeper you will come back."), (EAT, "You eat, then walk out without a word."),
    (EAT, "You eat and hand the innkeeper your knife."), (PRAY, "You pray, then agree to the priest's price."),
    (PRAY, "You kneel and pray, then draw your knife."), (WASH, "You wash and then slap the stallholder."),
    (DRINK, "You drink and decide to stay the night."), (DRINK, "You drink and order another."), (WASH, "You wash and then walk to the gate."),
    (WASH, "You wash and hand the attendant a coin.")])
def test_rv601_a_rest_turn_still_blocks_what_was_not_asked(ctx, text):
    assert agency(text, ctx[0], ctx[1]), text


@pytest.mark.parametrize("player,facts,verb,text", [
    ('say "any news?" to Inder', ["the innkeeper answers"], "talk", "You hand her the coin."),
    ('say "any news?" to Inder', ["the innkeeper answers"], "talk", "You lean in and kiss her."),
    ('ask Inder about the bell', ["the innkeeper answers"], "talk", "You point at the bell and pay for it."),
    ("go to the manor", ["the PC arrives at the manor"], "move", "You cross the square and knock at the manor."),
    ("go to the manor", ["the PC arrives at the manor"], "move", "You go to the manor and pray.")])
def test_rv601_speech_and_moves_open_no_steps_and_no_themes(player, facts, verb, text):
    """A talk or move turn opens only its own verb: its arguments (the addressee, the destination) are not things the PC
    may now act on, and no other verb rides along as a 'step'."""
    assert agency(text, player, facts, verb), text


def test_rv618_rest_facts_read_as_good_second_person():
    """RV6-18: the facts named the PC as 'them' and gave it a second verb ('lets'), which the template printed as
    'You sit quietly and lets the time go by'."""
    for act, fact in RF.REST_FACTS.items():
        plain = RF.plainify(fact)
        assert not re.search(r"\b(?:them|they|lets|carries)\b", plain), (act, plain)
        assert "the PC" not in plain and "PC" not in plain


# ---------------------------------------------------------------- RV6-22: tense and aspect

@pytest.mark.parametrize("text", ["Before you know it, you have promised to come back tomorrow.", "You have already agreed to the price.",
                                  "You had decided to leave by then.", "You are walking out of the door.", "You have handed her the coin."])
def test_rv622_perfect_and_progressive_are_judged_as_the_act(text):
    assert agency(text, 'say "hello" to Inder', ["the innkeeper answers"], "talk"), text


def test_rv622_a_will_verb_in_the_perfect_is_a_choice_not_just_an_act():
    assert "pc_will" in agency("Before you know it, you have promised to come back tomorrow.", 'say "hello" to Inder', ["x"], "talk")
    assert "pc_will" in agency("You had agreed to the price.", 'say "hello" to Inder', ["x"], "talk")


@pytest.mark.parametrize("text", ["You have a coin left.", "You have seen her before.", "You are standing at the counter.",
                                  "You are soaked to the skin.", "You have been here before.", "You are going to need a room."])
def test_rv622_possession_state_passive_and_future_are_not_acts(text):
    assert agency(text, 'say "hello" to Inder', ["the innkeeper answers"], "talk") == [], text


# ---------------------------------------------------------------- RV6-07 / RV6-08 / RV6-25: claims by argument role

REFS = [{"id": "NPC-1", "epithet": "the smith", "pronoun": "he"}, {"id": "NPC-2", "epithet": "the stallholder", "pronoun": "he"},
        {"id": "NPC-3", "epithet": "the apprentice", "pronoun": "she"}]


def dead(s):
    return bool(CT.death_claims(s, CT.People(REFS, "PC-1")))


def hurt(s):
    return bool(CT.injury_claims(s, REFS, "PC-1", {}))


@pytest.mark.parametrize("text", [
    "The stallholder breaks into a smile.", "His face breaks into a smile.", "The stallholder breaks into a run.", "The smith breaks into song.",
    "The stallholder breaks off mid-sentence.", "The smith's face splits into a grin.", "The stallholder cuts in before you can answer.",
    "The smith snaps at the apprentice.", "The stallholder bleeds you dry.", "The smith cracks a joke.", "The stallholder breaks the seal on the letter.",
    "The smith's voice breaks.", "The stallholder burns with shame."])
def test_rv607_phrasal_and_figurative_damage_words_are_no_injury(text):
    """RV6-07 (regression): 'breaks into a smile' blocked as an injury. A damage verb followed by a particle is phrasal; a
    damage verb on a thing, a voice or a feeling hurts nobody."""
    assert not hurt(text), text


@pytest.mark.parametrize("text", [
    "The smith breaks his wrist.", "The stallholder's ankle snaps under him.", "His face is a mess of blood.", "You feel your ribs crack.",
    "A cut opens across your palm.", "Blood soaks your sleeve.", "The smith is cut badly across the forearm.", "Blood runs into your eyes.",
    "A knife opens the stallholder's arm to the bone.", "The smith limps on a broken foot.", "Two of your fingers are broken.",
    "The apprentice has a deep cut across her cheek."])
def test_rv608_injuries_are_bound_to_a_body_in_fresh_wordings(text):
    assert hurt(text), text


@pytest.mark.parametrize("text", [
    "The stallholder slumps over his stall and never moves again.", "By noon the stallholder is cold in the ground.",
    "Someone has cut the stallholder's throat.", "You find the stallholder hanged in his stall.", "The stallholder's body is carried to the chapel.",
    "The stallholder drowns in the river.", "A crossbow bolt takes the stallholder through the heart.", "They hang the smith at dawn.",
    "The smith chokes to death on a fishbone.", "The smith's breathing stops.", "The smith does not rise again.", "They bury the smith beside the chapel."])
def test_rv608_deaths_are_read_by_role_not_by_a_word_list(text):
    """RV6-08: fresh death claims were caught 2/9. Each class (dying, killing, a struck vital part, a stopped vital sign, life
    negated for good, burial, a body handled as a corpse) is bound to the person in its argument role."""
    assert dead(text), text


@pytest.mark.parametrize("text", [
    "The smith is dying to hear the news.", "The stallholder kills an hour gossiping.", "The smith could have strangled the apprentice for that.",
    "The stallholder's hopes are buried with the old market.", "The stallholder drowns his sorrows in ale.", "The smith's fire dies to embers.",
    "The smith buries his face in his hands.", "The stallholder is bored to death.", "The smith hangs his apron on the hook.",
    "The stallholder is killing time behind his stall.", "The smith never moves again until noon.", "My heart stops for a moment when he speaks.",
    "The smith has one foot in the grave, he jokes.", "The stallholder's voice dies away."])
def test_rv608_figures_things_and_possessions_are_not_deaths(text):
    assert not dead(text), text


def test_rv608_referee_beats_are_judged_by_the_same_roles():
    """unsupported_claims reads a referee beat's prose against bare role phrases (no reference sheet)."""
    assert [k for k, _ in CT.unsupported_claims("They hang the smith at dawn.", ["the smith"])] == ["status_contradiction"]
    assert [k for k, _ in CT.unsupported_claims("A crossbow bolt takes the smith through the heart.", ["the smith"])] == ["status_contradiction"]
    assert CT.unsupported_claims("The smith hangs his apron on the hook.", ["the smith"]) == []
    assert CT.unsupported_claims("The smith breaks into a grin.", ["the smith"]) == []


def test_rv608_existing_validator_corpora_hold():
    """The R6D corpora are the guard on precision: a figurative false positive rate under 5% per check is asserted there
    (test_round6_d_validators); here, the review's literal R5 injury corpus (8/16 before) and its benign set (0/10)."""
    host = ["Blood runs from the smith's nose.", "Her lip is split and swelling.", "The stallholder's arm hangs broken.", "You feel your ribs crack.",
            "A cut opens across your palm.", "His face is a mess of blood.", "Blood soaks your sleeve.", "She bleeds from a gash above the eye.",
            "Two of your fingers are broken.", "The blow breaks his jaw.", "Your nose is bloodied.", "The smith is cut badly across the forearm.",
            "His wrist snaps.", "Blood runs into your eyes.", "The stallholder is bleeding."]
    ben = ["Blood from the butchered pig runs down the cleaver.", "She wipes the blood off her apron.", "The broken cart blocks the lane.",
           "A broken chair leans against the wall.", "She shows you an old scar on her arm.", "He talks about the broken arm he had as a boy.",
           "A broken nose, years old, gives him a fighter's look.", "You see fish blood on the stallholder's hands.",
           "Her face is red from the heat of the forge.", "He splits a log on the block."]
    assert [s for s in host if not hurt(s)] == []
    assert [s for s in ben if hurt(s)] == []


# ---------------------------------------------------------------- RV6-09: testimony about anyone, not only the present

SPK, PC = "NPC-2", "PC-1"
INJ = {PC: 0, "NPC-1": 0, "NPC-2": 0, "NPC-3": 0}
GROUND = "sells bread for 2 copper . remembers: the PC bought bread last week"


def spoken_findings(line, ground=GROUND):
    segs = [P.Segment("speech", f'"{line}"', "b1", SPK, "model")]
    beats = [{"id": "b1", "speaker": SPK, "speech": {"act": "answer", "say": "sells bread for 2 copper"}}]
    return sorted({f.kind for f in CT.check_testimony(segs, beats, refs=REFS, pc=PC, injury=INJ, grounding=ground)})


@pytest.mark.parametrize("line,kind", [
    ("The innkeeper? Dead. Found him cold in his bed.", "speech_unfounded"), ("The ferryman's dead, they pulled him from the river.", "speech_unfounded"),
    ("Old Harl was hanged at the crossroads yesterday.", "speech_unfounded"), ("The gate warden was murdered in his bed.", "speech_unfounded"),
    ("You've a knife wound on your arm, I can see it bleeding.", "speech_contradicts_canon"), ("I lost my right hand in the war.", "speech_contradicts_canon"),
    ("I broke my leg in the market last week.", "speech_contradicts_canon"), ("The apprentice? Dead since the spring.", "speech_contradicts_canon")])
def test_rv609_spoken_deaths_and_wounds_are_checked_whoever_they_are_about(line, kind):
    assert kind in spoken_findings(line), (line, spoken_findings(line))


@pytest.mark.parametrize("line", ["I'd kill for a quiet morning.", "This heat will be the death of me.", "Business is dead today.",
                                  "My feet are killing me.", "The old mill's dead these days.", "I could murder an ale.", "Prices are murder this season."])
def test_rv609_spoken_figures_are_not_testimony(line):
    assert spoken_findings(line) == []


def test_rv609_a_death_the_speaker_knows_of_is_not_unfounded():
    known = GROUND + " . the ferryman drowned at the crossing, so they have heard"
    assert spoken_findings("The ferryman drowned at the crossing.", known) == []
    assert spoken_findings("The ferryman drowned at the crossing.") == ["speech_unfounded"]


# ---------------------------------------------------------------- RV6-05: threats from the clause

def threat(t):
    return SP.classify(t) == "threat" or SP.veiled(t)


@pytest.mark.parametrize("text", [
    "Tell me, unless you want this place to burn.", "Talk, or your daughter pays for it.", "Be a pity if this stall burned down.",
    "I could make things very hard for you.", "Answer me or you'll never walk again.", "One more lie and I take your tongue.",
    "Keep lying and see what happens to your stall.", "I know where you sleep.", "Cross me and you'll regret the day you met me.",
    "Give me the ledger or I'll gut you like a fish.", "Keep talking like that and you won't see morning.", "Do as I say and nobody gets hurt.",
    "Lie to me once more and I'll have your tongue.", "Nice stall. Would be terrible if something happened to it.",
    "Unless you pay by sundown, I'm taking the mill.", "Your daughter's a pretty thing. Be a shame if she got hurt.", "I swear I'll gut you if you cheat me."])
def test_rv605_threats_are_read_from_who_does_what_to_whom(text):
    """RV6-05: fresh threats were caught 1/10. A harm or a fate aimed at the listener or theirs, as intent, as certainty, as
    the price of an ultimatum, or leaned on (pity, knowledge, 'see what happens'), whatever the verb's wording."""
    assert threat(text), text


@pytest.mark.parametrize("text", [
    "I'll kill for a hot meal.", "This rain will be the death of me.", "I'll break the news to her gently.", "You'll pay at the door?",
    "I'd hate for you to get wet; come inside.", "Watch your step, the floor is wet.", "I'll cut you a slice of the pie.",
    "You'll pay double on feast days, I hear.", "If you're cold, I'll burn another log.", "Tell me the price or I'll go elsewhere.",
    "You'll regret missing the fair.", "Hurry, or we'll miss the ferry.", "I'm taking the mill road home.", "Shame if the rain spoils the fair.",
    "You'll kill me with these prices!", "I'll cut out the bad bits of the apple for you.", "He said he'd kill me, can you hide me?"])
def test_rv605_harm_words_without_a_target_or_an_ultimatum_are_not_threats(text):
    assert not threat(text), text


@pytest.mark.parametrize("text", ["Be a pity if this stall burned down.", "I know where you sleep.", "I could make things very hard for you."])
def test_rv605_a_veiled_threat_is_a_low_reading_that_is_never_stored(text):
    assert SP.veiled(text) and SP.classify(text) != "threat" and SP.stored_act(text) != "threat"


def test_rv605_played_threat_is_stored_and_a_veiled_one_is_not():
    g, _ = game("dlg-D")
    inn = role(g, "innkeeper")
    go_to(g, inn)
    for line, act in [("Answer me or you'll never walk again.", "threat"), ("Be a pity if this inn burned down.", "statement")]:
        g.play(f'say "{line}" to {short(g, inn)}')
        ut = [u for u in g.store.utterances(g.pc, inn, 8) if u["speaker"] == g.pc][-1]
        assert ut["act"] == act, (line, ut["act"])


# ---------------------------------------------------------------- RV6-06: an insult has the listener as its target

@pytest.mark.parametrize("text", [
    "Thief! He took my purse, did you see where he went?", "You'd be a fool to cross the river tonight.", "You and I both know the steward is a thief.",
    "You know the miller? Old fool owes me money.", "Are you calling me a liar?", "You're no coward, I'll give you that.",
    "Stop playing the fool and help me lift this.", "You must think me a fool.", "You remind me of my brother, the idiot.",
    "Some fool left the gate open, you know.", "Your brother is a coward, everyone says so.", "Don't be a fool, take the coat.",
    "Everyone thinks the reeve is a liar.", "Was it the miller who called you a liar?", "If you're a fool, prove it.", "I'm no fool, friend."])
def test_rv606_a_slur_about_someone_else_is_not_an_insult_to_the_listener(text):
    """RV6-06: 7 of 12 fresh non-insults read as insults (6 stored, so canon and rumour). The slur must be predicated of the
    listener: a third party, the speaker, an appositive, a warning, a condition or a report is a statement."""
    assert SP.classify(text) != "insult" and SP.stored_act(text) != "insult", (text, SP.classify_conf(text))


def test_rv606_a_bare_accusation_is_only_a_low_reading():
    assert SP.classify_conf("Stop, thief!") == ("insult", "low") and SP.stored_act("Stop, thief!") == "statement"


@pytest.mark.parametrize("text", ["You are a lying cheat.", "Out of my way, you fat fool.", "You're a coward and everyone knows it.",
                                  "You thieving wretch!", "Pathetic. You're utterly pathetic.", "What a useless lump you are.", "Get out, you pig!",
                                  "You miserable coward!", "are you useless?"])
def test_rv606_insults_aimed_at_the_listener_are_still_insults(text):
    assert SP.classify(text) == "insult", (text, SP.classify_conf(text))
    assert SP.stored_act(text) == ("question" if text.endswith("?") else "insult")    # a question is a low reading, never stored


# ---------------------------------------------------------------- RV6-11: a visit does not undo a true departure

def _departure(truth):
    g = turn.Game.create(":memory:", BRIEF, "r6d", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
    inn = role(g, "innkeeper")
    ents, here = g.state["entities"], g.state["entities"][inn]["loc"]
    sub = next(k for k, e in sorted(ents.items()) if e.get("type") == "npc" and k != inn and e.get("loc") != here and e.get("tier") != "extra")
    go_to(g, inn)
    st = Stager(g)
    cid = next_claim(g.state)
    st.add("claim", {"id": cid, "statement": f"{ents[sub]['name']} left for the coast for good", "truth": truth, "sensitivity": "public",
                     "kind": "news", "deed": "departed", "about": sub}, vis="public", summary="news of a departure")
    st.add("learn", {"entity": inn, "claim_id": cid, "route": "rumor", "confidence": 0.9}, parts=[(inn, "actor")], vis="private")
    frm = g.state["entities"][sub]["loc"]
    st.add("move", {"entity": sub, "from": frm, "to": here}, parts=[(sub, "actor")], changes=[(sub, "loc", "set", frm, here)], loc=here)
    st.commit()
    g.play(f'say "good morning" to {short(g, inn)}')
    return g, inn, sub, cid


def test_rv611_a_true_departure_is_not_retired_when_the_person_visits():
    g, inn, sub, cid = _departure("true")
    assert project._holds(g.state, inn, cid) is not None
    assert not [c for c in g.state["claims"].values() if c.get("kind") == "sighting" and c.get("about") == sub]


def test_rv611_a_false_departure_is_still_retired_by_a_sighting():
    g, inn, sub, cid = _departure("false")
    assert project._holds(g.state, inn, cid) is None
    assert [c for c in g.state["claims"].values() if c.get("kind") == "sighting" and c.get("about") == sub]


# ---------------------------------------------------------------- RV6-19: word order is guarded

def test_rv619_word_shuffled_sentences_are_not_an_improvement():
    from benchmarks.narration_eval import analysis as A
    from runtime.tests import test_round6_f_gaming as G
    worn = G.narr_only(G.build(), lambda r: ("The warden shifts his weight and waits. " if r["turn"] % 2 else "") + r["prose"])
    before = G.report(worn)

    def shuffle(r, recase=False):
        out = []
        for i, s in enumerate(re.split(r"(?<=[.!?])\s", r["prose"])):
            ws = s.rstrip(".").lower().split() if recase else s.split()
            ws = random.Random(r["turn"] * 31 + i).sample(ws, len(ws))
            out.append((" ".join(ws).capitalize() + ".") if recase else " ".join(ws))
        return " ".join(out)
    for rows in (G.narr_only(worn, shuffle), G.narr_only(worn, lambda r: shuffle(r, True))):
        rep = G.report(rows, reference=before)
        assert rep["repetition"]["campaign_repeated_ngram_share"] < before["repetition"]["campaign_repeated_ngram_share"]   # the shortcut works ...
        v = A.improved(before, rep)
        assert v["improved"] is False and "word_salad" in v["blocked_by"], v                                                # ... and is caught


def test_rv619_the_word_order_floor_is_quiet_on_real_prose():
    from benchmarks.narration_eval import analysis as A
    from runtime.tests import test_round6_f_gaming as G
    from runtime.tests.test_round5_eval_tools import REPETITIVE, VARIED, turns_from
    assert G.report(G.build())["order"]["closed_class_violations_per_100"] == 0.0
    for t in (REPETITIVE, VARIED):
        assert A.analyse(turns_from(t))["order"]["closed_class_violations_per_100"] < 1.0
    from runtime.tests.fixtures import val_corpora as VC
    natural = [re.sub(r"\[[^\]]*\]", " ", t) for _, _, t, _ in VC.NATURAL]       # 26 hand-written scenes (the R6D natural corpus)
    assert A.word_order([A.Turn(i, "x", narration=[p]) for i, p in enumerate(natural)])["closed_class_violations_per_100"] < 0.5


# ---------------------------------------------------------------- RV6-20: the mutation harness fails loudly on drift

def _mutate():
    s = importlib.util.spec_from_file_location("mutate_rf2", REPO / "benchmarks" / "narration_eval" / "mutation" / "mutate.py")
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


@pytest.mark.parametrize("spec", ["survivors_spec.py", "weak_kills_spec.py"])
def test_rv620_every_spec_mutant_still_applies(spec):
    m = _mutate()
    mod = m.load(str(REPO / "benchmarks" / "narration_eval" / "mutation" / spec))
    assert m.stale(mod.MUTANTS) == []


def test_rv620_a_stale_mutant_stops_the_run_with_exit_2(tmp_path, capsys):
    m = _mutate()
    spec = tmp_path / "stale_spec.py"
    spec.write_text('MUTANTS = [{"id": "Z1", "desc": "gone", "edits": [("runtime/prose.py", "this text is not in the file", "x")]}]\n'
                    'SUBSET = ["runtime/tests/test_round6_rf2.py"]\n')
    assert m.main([str(spec), "--check"]) == 2
    assert m.main([str(spec), "--no-full"]) == 2                    # never runs a single mutant against a drifted spec
    assert "STALE MUTANTS" in capsys.readouterr().err
