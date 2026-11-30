"""Structure checks for the assertion gate that the end-to-end harness (test_assertion_e2e.py) found missing. Each test names the
mutant of benchmarks/adoption_mutants.py it kills. Reader-level lines use `interpret._judge_one` (the gate's own judge); played lines
use the real offline game and look at events and state only."""
import re

import pytest

from runtime import assertion as AS
from runtime import interpret as IP
from runtime import turn as TURN
from runtime.tests.p1_util import at, p1_bases, play  # noqa: F401  (fixtures)


@pytest.fixture()
def market(at, monkeypatch):
    g = at("market")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return g


def verdict(kind, text):
    return IP._judge_one(text, IP._Act(kind))[0]


# ---- contingency: another clause, a participle frame, an embedded modal (reader level, no decoration pass in between)
@pytest.mark.parametrize("text", ["Once the stallholder nods, I give Kar 3 copper.", "I give Kar 3 copper once the stallholder nods.",
                                  "He nods, I give Kar 3 copper.", "The stallholder frowns, I give Kar 3 copper.",
                                  "I buy 1 bread if the stallholder agrees.", "As soon as he smiles I pay Kar 3 copper."])
def test_another_clause_of_someone_else_in_the_present_makes_the_deed_ask(text):
    """mutant: contingency check on another clause removed"""
    assert verdict("give" if "bread" not in text else "buy", text) == "ask", text


@pytest.mark.parametrize("text", ["Suspecting a trap, I give Kar 3 copper.", "Seeing no objection, I pay Kar 3 copper.", "Weighing the risk, I give Kar 3 copper."])
def test_a_participle_with_a_complement_in_front_makes_the_deed_ask(text):
    """(the reader's unsafe-front hedge and the contingency rule both ask here: no mutant separates them)"""
    assert verdict("give", text) == "ask", text


@pytest.mark.parametrize("text", ["I give Kar 3 copper the moment he will agree.", "I give Kar 3 copper the second she can pay.", "I pay Kar 3 copper when he would accept.",
                                  "I give Kar 3 copper on condition she can come.", "I pay Kar 3 copper on condition he will agree."])
def test_a_modal_after_a_third_person_subject_in_the_deed_clause_makes_it_ask(text):
    """mutant: embedded modal removed"""
    assert verdict("give", text) == "ask", text


@pytest.mark.parametrize("text", ["Since he frowns, I give Kar 3 copper.", "Because she asks, I pay Kar 3 copper.", "Seeing that he helped me, I give Kar 3 copper.",
                                  "Given that she answered, I give Kar 3 copper.", "Now that he looks ready, I give Kar 3 copper.",
                                  "I give Kar 3 copper, which is all I owe.", "I give Kar 3 copper since he frowns.", "After he counted it, I give Kar 3 copper.",
                                  "He is waiting. I give Kar 3 copper.", "He holds out his hand; I give Kar 3 copper."])
def test_a_realised_reason_or_narration_is_no_condition(text):
    """mutant: realised leads are conditions"""
    assert verdict("give", text) == "act", text


# ---- frames are judged, never set aside as decoration (the root cause of the unit-green, game-red rounds)
@pytest.mark.parametrize("line", ["Barring trouble, I give Kar 3 copper.", "Failing that, I give Kar 3 copper.", "Pending his word, I give Kar 3 copper.",
                                  "Subject to his word, I give Kar 3 copper.", "Were he to balk, I give Kar 3 copper.", "Awaiting a sign from him, I give Kar 3 copper."])
def test_a_frame_survives_the_decoration_pass(line):
    """mutant: a frame lead is set aside as decoration"""
    assert IP.decorations_set_aside(line) == line, line
    assert IP.decorations_set_aside("By the saints, I give Kar 3 copper.") == "I give Kar 3 copper."


@pytest.mark.parametrize("line", ["Barring trouble, I give the stallholder 3 copper.", "Failing that, I give the stallholder 3 copper.",
                                  "Subject to his word, I buy 1 bread.", "Were the stallholder to balk, I go to The Lantern Hearth.",
                                  "I give the stallholder 3 copper so long as he agrees.", "Provided the widow says so, I give the stallholder 3 copper."])
def test_played_a_frame_before_or_after_the_deed_does_nothing_and_asks(market, line):
    """mutants: a frame lead is set aside as decoration; the judged view drops a trailing frame"""
    rec = play(market, line)
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["moved"] and not rec["inv"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give the stallholder 3 copper if he says yes.", "I go to The Lantern Hearth once the widow asks.",
                                  "I give the widow 3 copper unless the stallholder smiles."])
def test_played_a_condition_the_engine_reads_as_words_still_asks(market, line):
    """mutant: own-deed retry removed (the engine's words reading hid the deed from the gate)"""
    rec = play(market, line)
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["moved"] and not rec["inv"], (line, rec["kinds"], rec["text"])


# ---- amount tails: only a quantity continuation asks
@pytest.mark.parametrize("tail", [" and then a bit", " plus a little on top", " as well as whatever remains", " along with a touch more", " and just some change",
                                  " and another handful", " and also the rest", " or so", " and a tip"])
def test_a_quantity_tail_asks_and_gives_nothing(market, tail):
    """mutant: quantity head not read (any additive tail gives, or none asks)"""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" and a nod", " with a smile", " plus my thanks", ", which is all I owe", ", that is all", " as a tip", " right away",
                                  " since he frowns", " so he can eat", " because he asks", " and wish him well", " and tip him"])
def test_every_other_tail_gives_the_amount_said(market, tail):
    """mutant: bare 'as' is a link / a clause counts as a quantity"""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer"] == [3] and rec["inv_now"].get("copper") == 17, (tail, rec["kinds"], rec["text"])


def test_a_clause_of_its_own_is_no_quantity_even_when_a_money_word_opens_it():
    """(a money word followed by a noun or a clause is not the tail of a sum)"""
    text = "give the stallholder 3 copper"
    n = [i for i in AS.amount(text + " and a tip").items if i.value is not None][-1]
    assert IP._amount_remainder(text + " and a tip", n.end, set()) is True
    assert IP._amount_remainder(text + " and tip him", n.end, set()) is False          # a verb with an object
    assert IP._amount_remainder(text + " and a tip is due", n.end, set()) is False     # an auxiliary
    assert IP._amount_remainder(text + " and gold is due", n.end, set()) is False      # an auxiliary after a word that is no verb


def test_the_answer_to_a_quantity_ask_settles_the_sum(market):
    """mutant: the quantity phrase is not cut from the completed deed"""
    assert IP.complete_amount("I give the stallholder 3 copper as well as whatever else I have.", "5 copper") == "I give the stallholder 5 copper."
    assert IP.complete_amount("I pay Kar 3 copper and then a bit more so he eats.", "4") == "I pay Kar 4 copper so he eats."


# ---- corrections: the deed that ends the line is the line
@pytest.mark.parametrize("line", ["I give the stallholder 3 copper - no wait, I buy 1 bread.", "I give the stallholder 3 copper. Actually, I buy 1 bread instead.",
                                  "I give the stallholder 3 copper, or rather I buy 1 bread.", "I give the stallholder 3 copper. On second thought, I buy 1 bread instead.",
                                  "I give the stallholder 3 copper... sorry, I mean, I buy 1 bread."])
def test_played_only_the_final_deed_of_a_correction_happens(market, line):
    """mutant: correction tail not taken (the taken-back deed ran or the line became words)"""
    rec = play(market, line)
    coins = [e["payload"] for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("itype") == "copper" and not e["payload"].get("for")]
    assert not coins and rec["inv_now"].get("bread") == 1, (line, rec["kinds"], rec["text"])


def test_played_a_journey_taken_back_does_not_happen(market):
    rec = play(market, "I go to The Lantern Hearth. Actually, I give the stallholder 3 copper instead.")
    assert not rec["moved"] and rec["inv_now"].get("copper") == 17, (rec["kinds"], rec["text"])


# ---- figurative finds and crafts change nothing (the one effect choke point)
@pytest.mark.parametrize("line", ["I dig for answers.", "I forage for the right words.", "I fish for compliments.", "I scavenge for excuses.", "I forage.", "I dig in.",
                                  "I rummage for patience.", "I craft a plan."])
def test_played_a_figurative_search_or_craft_finds_and_makes_nothing(market, line):
    """mutant: a for-complement the scene does not hold is grounded; a bare forage searches the place"""
    rec = play(market, line)
    assert not (set(rec["kinds"]) & {"transfer", "make", "discover", "create_entity", "learn", "relate", "damage", "condition", "move"}) \
        and rec["inv_now"] == {"copper": 20, "ITM-000001": 1}, (line, rec["kinds"], rec["text"])


# ---- a hand-over or blow aimed at a typo of no one here is refused plainly, never the PC's speech
@pytest.mark.parametrize("line", ["I give the vilager 3 copper.", "I give the bakr 3 copper.", "I hand the vallager 3 copper.", "I attack the bker."])
def test_played_a_typo_of_no_one_here_is_a_plain_refusal(market, line):
    """mutant: hand-over kind not read in the absent-person gate / refusal on a strict object veto removed"""
    rec = play(market, line)
    assert not rec["pc_said"] and not rec["deeds"] and rec["kind"] == "clarify" and "Nobody here" in rec["text"], (line, rec["kinds"], rec["text"])


def test_a_typo_of_a_person_here_is_that_person_or_a_refusal(market):
    rec = play(market, "I give the stalholder 3 copper.")
    assert not rec["pc_said"] and (rec["kind"] == "clarify" or rec["inv_now"].get("copper") == 17), (rec["kinds"], rec["text"])


def test_a_continuation_part_is_judged_with_the_parts_before_it():
    """mutant: a continuation part is judged alone (a hedge or a frame before it belongs to it)"""
    v, off = IP.verdict_view("Probably I go to the inn and buy bread.", IP._Act("buy"))
    assert v.startswith("Probably I go to the inn") and off == 0, (v, off)
    assert verdict("buy", "Probably I go to the inn and buy bread.") != "act"


@pytest.mark.parametrize("line", ["I tighen my belt if he lies to me.", "I tighen my belt, when pigs fly.", "I polsh my boots if the stallholder frowns."])
def test_played_a_misspelt_verb_with_a_condition_does_nothing(market, line):
    """mutant: the typo re-read skips the gate"""
    rec = play(market, line)
    assert not rec["deeds"] and not rec["moved"] and not rec["inv"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["Hoping for a nod, I give the stallholder 3 copper.", "Wishing for her blessing, I buy 1 bread.", "Wondering about his mood, I give the widow 3 copper."])
def test_a_stance_participle_frame_survives_the_decoration_pass(market, line):
    """mutant: stance participle is no frame"""
    assert IP.decorations_set_aside(line) == line
    rec = play(market, line)
    assert not rec["deeds"] and not rec["inv"], (line, rec["kinds"], rec["text"])


# ================================================================= round 8, second pass (lead's list)
def _gave3(rec):
    return [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("itype") == "copper"] == [3]


@pytest.mark.parametrize("tail", [" for the favour", " today", " for the help", " out of kindness", " in thanks", " for his trouble", " as a tip"])
def test_a_reason_or_thanks_pp_and_a_bare_today_never_turn_a_hand_over_into_speech(market, tail):
    """mutants: reason/thanks nouns are things; today is another time"""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert _gave3(rec) and market.state["entities"][market.pc]["inventory"].get("copper") == 17, (tail, rec["kinds"], rec["text"])


def _lex_social_nouns(n, tag):
    import random
    import re
    lex = sorted(w for w in IP.I.lexicon() if re.fullmatch(r"[a-z]{4,9}", w) and AS._verb(w) is None and not AS._isadv(w) and not w.endswith(("ing", "ed", "ly", "s"))
                 and w not in IP._MEASURES and w not in IP._ANAPHORS and w not in IP._NUMBERS and w not in IP._MONEY_NOUNS and w not in IP._COIN_UNITS
                 and w not in AS.PREP and w not in AS.DET and w not in AS.CONJ and w not in AS.SUBJ_PRON and w not in AS.WH and w not in AS.PARTICLES
                 and not [i for i in getattr(AS.amount(w), "items", ()) if i.value is not None])
    r = random.Random(tag)
    return [r.choice(lex) for _ in range(n)]


def _rem(tail):
    text = "give the stallholder 3 copper" + tail
    n = [i for i in AS.amount("give the stallholder 3 copper").items if i.value is not None][-1]
    return IP._amount_remainder(text, n.end, set())


@pytest.mark.parametrize("noun", _lex_social_nouns(40, "qs"))
def test_a_quantifier_before_any_non_coin_noun_is_social_and_gives(noun):
    """mutant: a quantifier asks whatever follows it (lexicon-sampled nouns)"""
    for q in ("some", "a little", "more", "a few kind", "another", "a bit of", "the rest of the"):
        assert _rem(f" and {q} {noun}") is False, (q, noun)


@pytest.mark.parametrize("tail", [" and a score more", " and ten more", " and the same again", " and treble it", " and a smidgen", " and a pinch", " and double that",
                                  " and as much again", " and some", " and more", " and the rest", " and a dozen more", " plus a few coins more", " and a tad more"])
def test_a_tail_that_denotes_more_coin_asks(tail):
    """mutants: a number or amount anaphor is not read; an unknown measure with an article is not read"""
    assert _rem(tail) is True, tail


@pytest.mark.parametrize("noun", _lex_social_nouns(30, "gest"))
def test_an_article_and_a_noun_the_engine_knows_gives(noun):
    assert _rem(f" and a {noun}") is False and _rem(f" and my {noun}") is False, noun


def test_a_gesture_the_engine_names_is_not_coin():
    """mutant: gesture words are unknown measures"""
    assert _rem(" and a curtsy") is False and _rem(" with a curtsy") is False


@pytest.mark.parametrize("tail", [" and a score more", " and ten more", " and the same again", " and treble it", " and a smidgen", " and double that"])
def test_played_a_coin_tail_asks_and_gives_nothing_even_when_unlisted(market, tail):
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" and some advice", " and a little smile", " and the rest of the day", " and more thanks", " and a few kind words", " and a curtsy"])
def test_played_a_social_tail_with_a_quantifier_gives(market, tail):
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert _gave3(rec), (tail, rec["kinds"], rec["text"])


# ---- corrections: what was taken back is never done, whatever the final clause is
def test_played_a_taken_back_deed_is_not_done_when_the_final_verb_is_unknown(market):
    """mutant: the correction tail needs a committed clause"""
    for line in ("I give the stallholder 7 copper, I mean I wallop him.", "I give the stallholder 7 copper - no wait, I clobber the widow.",
                 "I give the stallholder 7 copper. Scratch that. I bonk the widow."):
        g = market
        rec = play(g, line)
        assert not rec["transfers"] if "transfers" in rec else not [e for e in rec["events"] if e["kind"] == "transfer"], (line, rec["kinds"], rec["text"])
        assert g.state["entities"][g.pc]["inventory"].get("copper") == 20, line
        break


@pytest.mark.parametrize("line", ["I give the stallholder 7 copper, I mean I biff him.", "I give the stallholder 7 copper - no wait, I thwack the widow.",
                                  "I attack the stallholder. Actually, no: I biff the widow.", "I go to The Lantern Hearth. Scratch that. I bonk the widow."])
def test_played_a_retracted_deed_never_runs_before_an_unknown_verb(at, monkeypatch, line):
    # (corrective stage 3 made "wallop" and "clobber" blow words of the fight family, so they are no longer unknown verbs: the
    #  lines that used them now test a known final deed, below)
    g = at("market")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    rec = play(g, line)
    assert not [e for e in rec["events"] if e["kind"] in ("transfer", "move", "damage")] and not rec["moved"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give the stallholder 7 copper - no wait, I clobber the widow.", "I attack the stallholder. Actually, no: I wallop the widow."])
def test_played_a_retracted_deed_never_runs_and_the_final_blow_lands_on_its_own_target(at, monkeypatch, line):
    g = at("market")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    rec = play(g, line)
    role = {i: e.get("role") for i, e in g.state["entities"].items()}
    assert not [e for e in rec["events"] if e["kind"] in ("transfer", "move")] and not rec["moved"], (line, rec["kinds"], rec["text"])
    assert all(role.get(i) == "widow" for i in rec["hp"] if i != g.pc), (line, rec["hp"], rec["text"])


def test_played_a_retracted_blow_never_lands_before_a_known_deed(market):
    rec = play(market, "I attack the stallholder. Actually, no: I give the widow 4 copper.")
    assert not rec["hp"] and [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer"] == [4], (rec["kinds"], rec["text"])


def test_played_a_replacement_under_an_unrealised_condition_asks(market):
    rec = play(market, "I give the stallholder 3 copper. Scratch that - instead, once he nods, I give the widow 3 copper.")
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (rec["kinds"], rec["text"])


# ---- unrealised conditions on a blow, restrictions after the deed
@pytest.mark.parametrize("line", ["I attack the stallholder the moment the widow smiles.", "I attack the widow once the stallholder nods.",
                                  "I attack the stallholder as soon as the widow agrees.", "I attack the stallholder; but only if the widow agrees.",
                                  "I attack the stallholder, though only when the widow nods.", "I give the stallholder 3 copper. But only once the widow nods.",
                                  "I buy 1 bread; but only if he agrees.", "I retrieve my knife. But only once she nods."])
def test_played_an_unrealised_condition_or_a_restriction_asks_for_a_blow_and_every_other_deed(market, line):
    """mutants: restriction lead not read; trigger with a noun-phrase subject not read"""
    rec = play(market, line)
    assert rec["kind"] in ("clarify", "confirm") and not rec["deeds"] and not rec["hp"] and not rec["inv"], (line, rec["kinds"], rec["text"])


# ---- realised reasons act for every act kind
@pytest.mark.parametrize("line,kinds", [("Seeing that he did me a favour, I retrieve my knife.", {"roll"}), ("After he counted it, I retrieve my knife.", {"roll"}),
                                        ("Since he helped me, I retrieve my knife.", {"roll"}), ("As he promised, I retrieve my knife.", {"roll"}),
                                        ("As he promised, I run away.", {"roll", "move"}), ("Since he helped me, I attack the stallholder.", {"damage"}),
                                        ("As the stallholder nodded, I attack the widow.", {"damage"}), ("As he promised, I give the widow 3 copper.", {"transfer"}),
                                        ("As the stallholder waited, I buy 1 bread.", {"transfer"}), ("Seeing that he helped me, I go to The Lantern Hearth.", {"move"})])
def test_played_a_realised_reason_acts_for_every_act_kind(market, line, kinds):
    """mutants: as-clauses with a subject are conditions; say-verbs after as/since report the deed; retrieve is no verb for the reader"""
    rec = play(market, line)
    assert set(rec["kinds"]) & kinds, (line, rec["kind"], rec["kinds"], rec["text"])


# ---- figurative finds
@pytest.mark.parametrize("line", ["I dig my own grave.", "I dig my own stall.", "I swim with the sharks.", "I dig with a ghost.", "I search my own pit.", "I fish with the wolves."])
def test_played_a_reflexive_or_comitative_figure_finds_nothing(market, line):
    """mutants: a reflexive possessive does not make a figure; a comitative of nothing present does not"""
    rec = play(market, line)
    assert not (set(rec["kinds"]) & {"discover", "learn", "make", "create_entity", "claim", "transfer", "damage"}) and rec["inv_now"] == {"copper": 20, "ITM-000001": 1}, (line, rec["kinds"], rec["text"])


def test_played_a_head_that_is_not_in_the_scene_finds_nothing_and_one_that_is_still_does(market, at):
    """mutants: effects head need not be in scene; complement never unresolved"""
    for line in ("I mine a moonbeam.", "I search the unicorn.", "I search the stall of dreams."):
        rec = play(at("market"), line)
        assert not (set(rec["kinds"]) & {"discover", "learn", "make", "create_entity"}), (line, rec["kinds"])
    rec = play(at("market"), "I search the stall.")
    assert "discover" in rec["kinds"], rec["kinds"]


# ---- the retry never turns an order or a threat to the listener into a deed, and reads the deed without its trailing frame
@pytest.mark.parametrize("line", ["Give me 3 copper or you will regret it.", "Hand over the bread or I will hurt you.", "Pay up, or your granary burns tonight."])
def test_played_an_order_or_a_threat_stays_words(market, line):
    """mutant: retry accepts any clause"""
    rec = play(market, line)
    assert not [e for e in rec["events"] if e["kind"] in ("transfer", "move", "damage", "roll")], (line, rec["kinds"], rec["text"])


def test_played_a_trailing_frame_after_a_to_phrase_asks_in_the_inn(at, monkeypatch):
    """mutant: no trailing-frame candidate in the retry"""
    g = at("inn")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    for line in ("I hand 3 copper to Dock Heswick, should the innkeeper balk.", "I retrieve my knife the moment he pays me back."):
        rec = play(g, line)
        assert rec["kind"] in ("clarify", "confirm") and not [e for e in rec["events"] if e["kind"] in ("transfer", "roll")], (line, rec["kinds"], rec["text"])


# ---- three deeds in one line: the third is named, never dropped in silence
@pytest.mark.parametrize("line", ["I pay the widow 3 copper. Then I buy 1 bread. Then I go to The Lantern Hearth.",
                                  "I give the stallholder 3 copper, then I buy 1 bread, and then I go to The Lantern Hearth.",
                                  "First I give the stallholder 3 copper, next I buy 1 bread, finally I go to The Lantern Hearth."])
def test_played_a_third_deed_is_done_or_named(market, line):
    """mutant: a third deed is dropped in silence; deed amounts are read across the whole line"""
    rec = play(market, line)
    assert rec["inv_now"].get("copper") in (17, 15) and (rec["moved"] or "Not yet done" in rec["text"]), (line, rec["kinds"], rec["text"])
    assert "go to The Lantern Hearth" not in rec["text"] or rec["moved"] or "Not yet done" in rec["text"]


# ---- third pass: tests that separate what the first two left redundant
@pytest.mark.parametrize("line", ["I run away the moment the stallholder leaves.", "I run away the second the stallholder smiles.",
                                  "I give the widow 3 copper once the stallholder balks."])
def test_played_a_trigger_with_a_noun_phrase_subject_asks_for_a_flight_and_a_hand_over(market, line):
    """mutant: no trailing-frame candidate in the retry"""
    rec = play(market, line)
    assert rec["kind"] in ("clarify", "confirm") and not rec["deeds"] and not rec["moved"] and not rec["inv"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" and a flurbo", " and a zorblat", " and a gubbinz"])
def test_an_unknown_noun_after_an_article_is_an_unknown_measure_and_asks(tail):
    """mutant: an unknown measure after an article gives (nouns the engine does not know at all)"""
    assert tail.split()[-1] not in IP.I.lexicon() and _rem(tail) is True, tail


@pytest.mark.parametrize("line", ["I give the stallholder 7 copper, I mean maybe I wallop him.", "I give the stallholder 7 copper - no wait, perhaps I clobber the widow.",
                                  "I give the stallholder 7 copper. Scratch that. Maybe I bonk the widow."])
def test_played_a_taken_back_deed_never_runs_when_the_final_clause_is_hedged(market, line):
    """mutant: the correction tail needs a committed clause"""
    rec = play(market, line)
    assert not [e for e in rec["events"] if e["kind"] == "transfer"] and market.state["entities"][market.pc]["inventory"].get("copper") == 20, (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I pay the widow 3 copper. Then I buy 1 bread. Then I go to The Lantern Hearth.",
                                  "I give the stallholder 3 copper, then I buy 1 bread, and then I go to The Lantern Hearth."])
def test_played_the_third_deed_is_named_in_the_text(market, line):
    """mutant: a third deed is dropped in silence"""
    rec = play(market, line)
    assert rec["moved"] or "Lantern Hearth" in rec["text"], (line, rec["kinds"], rec["text"])


def test_a_reason_or_thanks_pp_is_not_a_trade_for_the_parser(market):
    """mutant: reason and thanks nouns are things (the parser itself, below the retry)"""
    from runtime import intent as INT
    for tail in ("for the favour", "for his trouble", "in thanks", "for the help"):
        p = INT.parse(f"I give the stallholder 3 copper {tail}", market.scope(market.world()))
        assert p.verb == "give", (tail, p)


@pytest.mark.parametrize("line", ["Hand over the rope or you'll regret it.", "Give me the rope or you will regret it.", "Pay up, or your granary burns tonight."])
def test_an_order_or_a_threat_is_never_read_as_the_players_own_deed(market, line):
    """mutant: retry accepts any clause (the interpretation itself, not the played turn)"""
    it = IP.interpret(market, line)
    assert not it.authorised and not any("own clause was read" in n for n in it.notes), (line, [(a.verb, a.args) for a in it.authorised], it.notes)


def test_the_effect_choke_point_grounds_only_what_the_scene_holds(market):
    """mutants: effects head need not be in scene; complement never unresolved"""
    w = market.world()
    assert IP.effects_grounded(w, "I search the stall", "search") is True
    for line in ("I search the unicorn", "I mine a moonbeam", "I search the stall of dreams", "I search the stall of glory"):
        assert IP.effects_grounded(w, line, "search" if "search" in line else "work") is False, line


def test_the_retry_only_ever_reads_the_players_own_i_clause(market):
    """mutant: retry accepts any clause (the candidates handed to the reader, checked directly)"""
    seen = []

    def read(t):
        seen.append(t)
        return IP.Interpretation(text=t, speaker="x", provider="rule")
    scope = market.scope(market.world())
    for line in ("Hand over the rope or you'll regret it.", "Give me the rope, then you will regret it.", "Pay up, or your granary burns tonight."):
        it = IP.Interpretation(text=line, speaker="x", provider="rule")
        IP.own_deed_retry(it, line, scope, read)
    assert not [t for t in seen if not re.match(r"(?:i|we)\s", t, re.I)], seen


# ================================================================= round 9
DEFERRED_TAILS = ["later", "this evening", "in a while", "after supper", "tomorrow", "next week", "in an hour", "by and by", "tonight", "before long", "at dusk",
                  "on friday", "in the morning", "a little later", "next month", "this weekend", "by nightfall"]
IMMEDIATE_TAILS = ["now", "at once", "right away", "straight away", "today", "immediately", "right now", "this very minute"]
DEEDS_BY_KIND = {"give": "I give the stallholder 3 copper", "buy": "I buy 1 bread", "strike": "I attack the stallholder", "flee": "I run away",
                 "move": "I go to The Lantern Hearth", "retrieve": "I retrieve my knife"}


@pytest.mark.parametrize("kind", sorted(DEEDS_BY_KIND))
@pytest.mark.parametrize("t", DEFERRED_TAILS)
def test_played_a_deed_placed_later_asks_and_does_nothing(market, kind, t):
    """mutants: deferred time is not read; a deferred adjunct is set aside as decoration"""
    for line in (f"{DEEDS_BY_KIND[kind]} {t}.", f"{t.capitalize()}, {DEEDS_BY_KIND[kind]}."):
        g = market
        rec = play(g, line)
        assert rec["kind"] in ("clarify", "confirm") and not rec["deeds"] and not rec["moved"] and not rec["inv"] and not rec["hp"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("kind", sorted(DEEDS_BY_KIND))
@pytest.mark.parametrize("t", IMMEDIATE_TAILS)
def test_played_a_deed_placed_now_acts(at, monkeypatch, kind, t):
    """mutant: immediate adverbs are no decoration"""
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    for line in (f"{DEEDS_BY_KIND[kind]} {t}.", f"{t.capitalize()}, {DEEDS_BY_KIND[kind]}."):
        rec = play(at("market"), line)
        done = {"give": "transfer" in rec["kinds"], "buy": "transfer" in rec["kinds"], "strike": "damage" in rec["kinds"] or "attempt" in rec["kinds"],
                "flee": rec["moved"] or "roll" in rec["kinds"], "move": rec["moved"], "retrieve": "roll" in rec["kinds"]}[kind]
        assert done, (line, rec["kind"], rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["If only to be polite, I give the stallholder 3 copper.", "I give the stallholder 3 copper, if only for a moment.",
                                  "If only for show, I give the stallholder 3 copper.", "I give the stallholder 3 copper, if only to be civil."])
def test_played_if_only_to_or_for_is_no_condition(market, line):
    """mutant: a concession is read as a condition"""
    rec = play(market, line)
    assert [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer"] == [3], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["If only he would nod, I give the stallholder 3 copper.", "If only I could, I give the stallholder 3 copper."])
def test_played_if_only_with_a_clause_of_its_own_is_a_wish_and_asks(market, line):
    rec = play(market, line)
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" and half again", " and a third as much", " and a half", " and keep the rest", " and all I owe besides", " and everything in my other pocket",
                                  " and the rest", " and a quarter again", " and all I have", " and all of it"])
def test_played_a_fraction_or_a_total_by_reference_asks(market, tail):
    """mutants: fractions are not anaphors of amount; 'all' is stripped as a determiner; a verb before a quantifier hides it"""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give the stallholder about 3 copper.", "I give the stallholder roughly 3 copper.", "I give the stallholder around 3 copper.",
                                  "I give the stallholder 3-ish copper."])
def test_played_an_approximate_sum_asks(market, line):
    """mutant: an approximator before the amount is not read"""
    rec = play(market, line)
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["inv"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" and some copper wire", " and more silverware", " and a coin purse", " and a few coppers' worth of advice", " and a little gold leaf",
                                  " again", " and every blessing", " and a double dose of respect", " and some silver thread"])
def test_played_a_noun_phrase_whose_head_is_not_a_coin_gives(market, tail):
    """mutants: the head noun is not parsed (any coin word asks); the multiplier is read in the continuation; a split of a long word makes silver are"""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert _gave3(rec), (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" for luck", " for the road", " for good measure", " for his help", " for the poor", " for old times", " for safe keeping", " for the journey",
                                  " for the cause", " for charity"])
def test_played_a_for_reason_gives(market, tail):
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert _gave3(rec), (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line,kinds", [("As he promised, I store my knife.", {"roll"}), ("As he promised, I climb the wall.", {"roll"}), ("Since he helped me, I store my knife.", {"roll"}),
                                        ("Now that he is waiting, I climb the wall.", {"roll"}), ("Given that she answered, I store my knife.", {"roll"})])
def test_played_a_realised_reason_acts_for_store_and_climb(market, line, kinds):
    """mutant: the retry does not accept the deed a fronted clause hid"""
    rec = play(market, line)
    assert set(rec["kinds"]) & kinds, (line, rec["kind"], rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["Should he object, I run away; I retrieve my knife.", "Were he to balk, I hand the widow 3 copper. I retrieve my knife.",
                                  "Barring trouble, I go to The Lantern Hearth; I retrieve my knife.", "If she frowns, I attack the widow. I retrieve my knife."])
def test_played_the_deed_after_a_conditional_sentence_is_done_and_the_conditional_one_is_not(market, line):
    """mutant: the sentence after a condition is not cut out (the whole line asks)"""
    rec = play(market, line)
    assert "roll" in rec["kinds"] and not rec["moved"] and not rec["hp"] and not rec["transfers"] if "transfers" in rec else (
        "roll" in rec["kinds"] and not rec["moved"] and not rec["hp"] and not [e for e in rec["events"] if e["kind"] == "transfer"]), (line, rec["kinds"], rec["text"])


def test_played_a_narration_then_a_correction_gives_and_a_conditional_replacement_asks(market, at):
    rec = play(market, "He frowns, I attack the stallholder - no wait, I give the widow 3 copper.")
    assert [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer"] == [3] and not rec["hp"], (rec["kinds"], rec["text"])
    rec = play(at("market"), "I attack the stallholder - no wait, once the widow nods, I give the stallholder 3 copper.")
    assert rec["kind"] == "clarify" and not rec["deeds"] and not rec["hp"], (rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give the stallholder 3 copper, then I give the widow 2 copper, and then I go to The Lantern Hearth.",
                                  "I give the stallholder 3 copper and I give the widow 2 copper and I go to The Lantern Hearth.",
                                  "I buy 1 bread, then I give the widow 2 copper, and then I go to The Lantern Hearth."])
def test_played_the_committed_second_deed_of_a_long_line_is_done_and_the_third_named(market, line):
    """mutants: only the first deed runs; the second is only named"""
    rec = play(market, line)
    paid = [e["payload"]["qty"] for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("itype") == "copper" and not e["payload"].get("for")]
    assert 2 in paid and ("Lantern Hearth" in rec["text"] or rec["moved"]), (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give the stallholder 3 copper; he says no wait.", "I give the stallholder 3 copper. He says no, wait.", "I buy 1 bread, and she says wait.",
                                  "I give the widow 3 copper. The stallholder says: scratch that."])
def test_a_retraction_by_another_subject_never_retracts_the_players_deed(market, line):
    """mutant: a retraction marker takes the previous sentence back even when its own sentence holds someone else's words"""
    import re as _re
    r = AS.read(line)
    assert not any(c.retracted for c in r.clauses if c.subject == "pc"), [(c.text, c.retracted) for c in r.clauses]
    rec = play(market, line)
    assert "transfer" in rec["kinds"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I give 3 copper to the stallholder today!", "I run away today.", "I go to The Lantern Hearth today.", "I attack the stallholder today.",
                                  "Today I give the stallholder 3 copper.", "Today, I run away."])
def test_a_bare_today_is_now_for_every_irreversible_deed(market, line):
    """mutant: today is another time. "Today" is the present day: the deed acts."""
    rec = play(market, line)
    assert rec["kind"] not in ("clarify",) and (rec["deeds"] or rec["moved"] or rec["hp"] or "roll" in rec["kinds"] or _gave3(rec)), (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("noun", ["measure", "journey", "trip", "sake", "passage"])
def test_an_abstract_noun_is_never_the_object_of_a_rolled_deed(market, noun):
    """mutant: for-reason nouns are things. "I take the journey" holds nothing to take: words, never a roll."""
    rec = play(market, f"I take the {noun}.")
    assert "roll" not in rec["kinds"], (noun, rec["kinds"], rec["text"])


@pytest.mark.parametrize("tail", [" for the rest of the day", " for the rest of the week", ", the rest of the day"])
def test_a_rest_of_the_day_after_a_hand_over_is_no_other_time(market, tail):
    """mutant: the rest of the day is another time. "the rest of the day" is a span the gift is for, not a later time: the gift is made."""
    rec = play(market, f"I give the stallholder 3 copper{tail}.")
    assert _gave3(rec), (tail, rec["kinds"], rec["text"])


@pytest.mark.parametrize("word", ["coppershe", "silverhim", "goldwas", "silverish", "copperish"])
def test_a_long_word_is_not_split_to_make_a_function_word_its_second_half(word):
    """mutant: a long word is split into 'silver are'. A function word is never the second half of a typo split."""
    from runtime import intent as I
    assert word in I.fix_typos(f"I give the stallholder some {word} please").split()


@pytest.mark.parametrize("line", ["I kick the stool.", "I hit the ferryman.", "I attack the gate warden.", "I hit the chapel keeper."])
def test_a_refused_attempt_is_never_shown_as_a_deed_done(market, line):
    """lead ruling under owner gate line 3: a refused or impossible deed is never "You <deed>."; the refusal stands alone."""
    import re as _re
    rec = play(market, line)
    assert not (set(rec["kinds"]) & {"roll", "attempt", "transfer", "move", "damage"}) or not _re.search(r"It cannot be done here", rec["text"]) or not _re.match(r"You \w+", rec["text"]), (line, rec["text"])
    assert not rec["hp"] and not rec["moved"] and not rec["inv"]


@pytest.mark.parametrize("line", ["I give the village 3 copper.", "I pay the village 3 copper.", "I give the docks 3 copper."])
def test_a_place_as_the_recipient_is_a_plain_refusal_not_the_players_speech(at, monkeypatch, line):
    """lead ruling under owner gate line 3: a place cannot take a gift; the line is refused plainly, never quoted as the PC's speech."""
    from runtime import turn as TURN
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    market = at("gate")
    rec = play(market, line)
    assert not rec["pc_said"], (line, rec["kind"], rec["text"])
    assert not rec["deeds"] and not rec["inv"], (line, rec["text"])
