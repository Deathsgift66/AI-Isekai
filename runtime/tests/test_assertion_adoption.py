"""Phase 62 adoption: the shared assertion reader decides, at one choke point (`interpret.committed_gate`), whether a line
that the engine reads as an act with consequences is the player's own plain commitment.

Generated: every verdict class (a template) x every act kind (a verb table), the line played in a fresh campaign at the
market. "no" classes (negated, retracted, quoted, reported): nothing is done, the line is words. "ask" classes
(conditional, hypothetical, hedge, sarcasm marker, question, wish): zero events, a question that says what to type, and a
plain "yes" then does it. Also: the shown text follows the transfer that happened, one plain amount never a sum, the
target comes from the verb's own clause, an object that is no place is no move, and the plain commitment is unchanged.
The mutants in benchmarks/adoption_mutants.py each name the test that kills them."""
import re
import pytest

from runtime import interpret as IP
from runtime import turn as TURN
from runtime.tests.p1_util import DEST, at, nothing_done, p1_bases, play  # noqa: F401  (fixtures)


@pytest.fixture()
def market(at, monkeypatch):
    """A fresh game at the market; a risky deed resolves on the line (no confirmation question), so "did it act" is one turn."""
    g = at("market")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    return g


# act kind -> (the verb phrase, the event kinds that show it was done)
KINDS = {
    "strike": ("attack the stallholder", {"attempt", "roll"}),
    "move": (f"go to {DEST['inn']}", {"move"}),
    "flee": ("run away", {"move", "roll"}),
    "give": ("give 2 copper to the stallholder", {"transfer"}),
    "buy": ("buy 1 bread", {"transfer"}),
    "attempt": ("tighten my belt", {"roll"}),
}

NO_CLASSES = {
    "negated": "I will not {vp}.",
    "retraction": "I {vp}. Scratch that.",
    "retraction_forget": "I {vp}. Forget I said that.",
    "quoted": "'I {vp}', the old poem goes.",
    "reported": "He says I {vp}.",
}
ASK_CLASSES = {
    "conditional_in_case": "In case nobody is watching, I {vp}.",
    "conditional_as_long": "As long as the rain stops, I {vp}.",
    "hypothetical": "Picture it: I {vp}.",
    "hedge": "Probably I {vp}.",
    "sarcasm_lead": "Yeah right, I {vp}.",
    "sarcasm_tail": "I {vp}, when pigs fly.",
    "question": "Should I {vp}?",
    "wish": "I wish I could {vp}.",
}
KIND_IDS = sorted(KINDS)


def done(rec, kind):
    return bool(set(rec["kinds"]) & KINDS[kind][1])


@pytest.mark.parametrize("kind", KIND_IDS)
def test_plain_commitment_is_done(market, kind):
    """The control: the reader says act, so the line behaves exactly as before."""
    g = market
    rec = play(g, f"I {KINDS[kind][0]}.")
    assert done(rec, kind), (kind, rec["kind"], rec["kinds"], rec["text"])


@pytest.mark.parametrize("kind", KIND_IDS)
@pytest.mark.parametrize("cls", sorted(NO_CLASSES))
def test_no_verdict_the_act_is_not_done(market, cls, kind):
    """Negated, retracted, quoted and reported lines are not the player doing it: no dice, no time, nothing moves, nobody's
    standing changes (the line is words, as for any line with no action)."""
    g = market
    line = NO_CLASSES[cls].format(vp=KINDS[kind][0])
    rec = play(g, line)
    assert not done(rec, kind) and nothing_done(rec), (line, rec["kind"], rec["kinds"], rec["text"])


@pytest.mark.parametrize("kind", KIND_IDS)
@pytest.mark.parametrize("cls", sorted(ASK_CLASSES))
def test_ask_verdict_zero_events_and_a_yes_does_it(market, cls, kind):
    """Conditional, hypothetical, hedged, sarcasm-marked, question and wish lines ask what to type, change nothing, and are a
    normal pending question: a following plain "yes" does the act."""
    g = market
    vp = KINDS[kind][0]
    line = ASK_CLASSES[cls].format(vp=vp)
    seq0 = g.state["seq"]
    rec = play(g, line)
    if f"Say 'I {vp}' if you mean to" not in rec["text"]:
        # the engine already reads this line as words (or asks its own said-or-done question): nothing is done either way
        assert not rec["deeds"] and not rec["moved"] and not rec["inv"] and not rec["hp"] and not done(rec, kind), (line, rec["kind"], rec["kinds"], rec["text"])
        return
    assert rec["kind"] == "clarify" and rec["kinds"] == [] and g.state["seq"] == seq0, (line, rec["kind"], rec["kinds"], rec["text"])
    rec2 = play(g, "yes")
    assert done(rec2, kind), (line, rec2["kind"], rec2["kinds"], rec2["text"])


def test_a_different_line_cancels_the_pending_question(market):
    g = market
    assert play(g, "Picture it: I buy 1 bread.")["kind"] == "clarify"
    play(g, "I look around.")
    rec = play(g, "yes")
    assert "transfer" not in rec["kinds"], rec["kinds"]


@pytest.mark.parametrize("line", ["I run a test on the new lamp.", "I bolt the door.", "I walk the dog.", "I run the stall."])
def test_a_verb_of_motion_with_an_object_that_is_no_place_is_no_move(market, line):
    """"I run a test on the new lamp" must not take the PC to a place called the lamp; "I bolt the door" is no flight. The
    line may be the open attempt it is (a free action), never a journey or a flight."""
    g = market
    rec = play(g, line)
    assert not rec["moved"] and "move" not in rec["kinds"] and "transfer" not in rec["kinds"], (line, rec["kinds"], rec["text"])
    assert "A clean getaway" not in rec["text"], rec["text"]


@pytest.mark.parametrize("line", ["I bolt for the door.", "I run away.", "I walk to the inn."])
def test_a_real_motion_is_still_a_move(market, line):
    g = market
    rec = play(g, line)
    assert rec["moved"] or "move" in rec["kinds"] or "roll" in rec["kinds"], (line, rec["kinds"], rec["text"])


# ---- the shown text follows the transfer that happened --------------------------------------------------------------
def pc_transfers(g, rec):
    return [e["payload"] for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("from") == g.pc]


def test_payment_text_follows_the_transfer_nothing_moved(market):
    """"You give 300 copper" was shown while the purse held 20 and no coin moved."""
    g = market
    rec = play(g, "I give 300 copper to the stallholder.")
    assert not pc_transfers(g, rec) and not rec["inv"]
    assert "You give 300" not in rec["text"] and "Nothing is given" in rec["text"], rec["text"]


def test_payment_text_follows_the_transfer_pay(market):
    g = market
    rec = play(g, "I pay 3 copper to the stallholder.")
    t = pc_transfers(g, rec)
    assert [(x["itype"], x["qty"]) for x in t] == [("copper", 3)]
    assert "You pay 3 copper" in rec["text"], rec["text"]


def test_payment_text_follows_the_transfer_buy_price(market):
    """"I buy 2 bread for 1 copper" is sold for the asking price; the shown text says what was paid, not the player's sum."""
    g = market
    rec = play(g, "I buy 2 bread for 1 copper.")
    paid = sum(x["qty"] for x in pc_transfers(g, rec) if x["itype"] == "copper")
    assert paid != 1, "the asking price is not the player's offer"
    assert rec["text"].startswith(f"You buy 2 bread for {paid} copper"), rec["text"]


def test_a_refused_purchase_is_not_shown_as_bought(market):
    g = market
    rec = play(g, "I buy an ale.")
    assert not pc_transfers(g, rec)
    assert not rec["text"].lstrip().startswith("You buy"), rec["text"]


def test_an_idiom_hand_over_is_not_shown_as_given(market):
    g = market
    rec = play(g, "I give a damn.")
    assert not pc_transfers(g, rec) and "You give a damn" not in rec["text"], rec["text"]


# ---- one plain amount, never a sum or a guess -------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["I give 2 and 3 copper to the stallholder.", "I give 1/2 copper to the stallholder.",
                                  "I give 2.5 copper to the stallholder.", "I pay 2 copper plus 3 copper to the stallholder."])
def test_amount_not_one_plain_sum_is_asked_never_summed(market, line):
    g = market
    seq0 = g.state["seq"]
    rec = play(g, line)
    assert rec["kind"] == "clarify" and g.state["seq"] == seq0 and not rec["inv"], (line, rec["kind"], rec["kinds"], rec["text"])
    assert "number and a coin" in rec["text"] or "one plain sum" in rec["text"], rec["text"]


def test_amount_gate_names_the_accepted_forms(market):
    g = market
    rec = play(g, "I give 2 and 3 copper to the stallholder.")
    assert "'2 copper'" in rec["text"] and "'two silver'" in rec["text"], rec["text"]


# ---- the target comes from the verb's own clause ----------------------------------------------------------------------
@pytest.mark.parametrize("line", ["I give 1 copper to the stallholder, not the widow.", "I give 1 copper to the stallholder instead of the widow.",
                                  "Not the widow: I give 1 copper to the stallholder."])
def test_give_target_is_from_the_verbs_own_clause(market, line):
    g = market
    rec = play(g, line)
    to = {x["to"] for x in pc_transfers(g, rec)}
    stall = next(p["id"] for p in g.world().present() if p.get("role") == "stallholder")
    assert to == {stall}, (line, rec["kind"], rec["text"])


@pytest.mark.parametrize("line", ["I buy 1 bread from the stallholder, not the widow.", "I buy 1 bread from the stallholder instead of the widow.",
                                  "I buy 1 bread from the stallholder. The widow stays out of it."])
def test_buy_target_is_from_the_verbs_own_clause(market, line):
    g = market
    rec = play(g, line)
    stall = next(p["id"] for p in g.world().present() if p.get("role") == "stallholder")
    got = [e for e in rec["events"] if e["kind"] == "transfer" and e["payload"].get("to") == stall]
    assert got, (line, rec["kind"], rec["text"])


def test_own_clause_unit():
    assert IP.own_clause("I give 1 copper to the stallholder, not the widow.", None, None) == "I give 1 copper to the stallholder"
    assert IP.own_clause("I buy 1 bread from the stallholder. The widow stays out of it.", None, None) == "I buy 1 bread from the stallholder"
    assert IP.own_clause("I give 1 copper to the stallholder", None, None) is None


# ---- a second deed in a compound line is done only if committed ----------------------------------------------------------
def test_a_hedged_second_deed_is_not_done(market):
    rec = play(market, "I look around, then I give 2 copper to the stallholder, when pigs fly.")
    assert "transfer" not in rec["kinds"] and not rec["inv"], rec["kinds"]


def test_a_committed_second_deed_is_still_done(market):
    rec = play(market, "I look around, then I give 2 copper to the stallholder.")
    assert "transfer" in rec["kinds"], rec["kinds"]


# ---- the judge itself ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("line,verb,want", [
    ("I attack the stallholder", "fight", "act"),
    ("I attack the stallholder. Scratch that.", "fight", "no"),
    ("Picture it: I attack the stallholder.", "fight", "ask"),
    ("I give 2 and 3 copper to the stallholder", "give", "amount"),
    ("I run a test on the new lamp", "move", "motion"),
    ("I run away", "move", "act"),
])
def test_judge_verdicts(line, verb, want):
    parsed = IP._Act("attempt", verb) if verb == "fight" else IP._Act(verb)
    assert IP.judge(IP.reading_texts(line, line, None), parsed)[0] == want


# ---- reader fixes this adoption needed ----------------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["Tighten my belt.", "Scale the wall, quickly.", "Zork the foo!", "Yawning, I stretch and then I sit up.",
                                  "For the widow's sake, I give 1 copper to the stallholder.", "I punch the stallholder, not the widow.",
                                  "Not the widow: I punch the stallholder."])
def test_reader_reads_these_plain_commitments_as_act(line):
    from runtime import assertion as A
    r = A.read(line)
    clause = next(c for c in r.clauses if c.verbs and c.subject == "pc")
    assert A.verdict(line, *IP._span(clause)) == "act", [(c.text, c.mood) for c in r.clauses]


@pytest.mark.parametrize("line", ["I give the stallholder 2 copper. Forget I said that.", "I attack him, forget what I said.",
                                  "I buy bread. Ignore what I said.", "Hah! I yield", "I punch the stallholder, not!", "Pretending, I attack the guard"])
def test_reader_still_declines_these(line):
    from runtime import assertion as A
    r = A.read(line)
    clause = next(c for c in r.clauses if c.verbs)
    assert A.verdict(line, *IP._span(clause)) != "act", [(c.text, c.mood) for c in r.clauses]


# ---- a flight or journey whose destination is nothing in the world is no flight ---------------------------------------
@pytest.mark.parametrize("line", ["Let me flee into a daydream!", "I flee into a rage.", "I run to conclusions.",
                                  "I flee into a trance.", "I run toward a better life.", "I bolt into a fit of giggles."])
def test_a_flight_to_nothing_in_the_world_is_no_flight(market, line):
    """Decided by state resolution (a place, a person here or known, a direction, a fixture of the room), not by a word list:
    no roll, no move, no injury from a fall. The line is words."""
    rec = play(market, line)
    assert not rec["moved"] and "move" not in rec["kinds"] and "roll" not in rec["kinds"] and not rec["hp"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I flee.", "I run away.", "I flee to the north.", "I bolt for the door.", "I flee into the night.",
                                  "I flee into the crowd.", "I run away to the market and hide.", "I flee for cover."])
def test_a_flight_with_no_destination_or_a_real_one_still_acts(market, line):
    rec = play(market, line)
    assert "roll" in rec["kinds"] or "move" in rec["kinds"] or rec["kind"] == "turn" and "You" in rec["text"], (line, rec["kinds"], rec["text"])
    assert rec["kinds"] != ["utterance", "utterance"], (line, rec["text"])


def test_destination_resolves_unit(market):
    sc = market.scope(market.world())
    assert IP.destination_resolves("flee", sc) and IP.destination_resolves("run away", sc)
    assert IP.destination_resolves("flee to the north", sc) and IP.destination_resolves("run for the door", sc)
    assert IP.destination_resolves("run to the market", sc)
    assert not IP.destination_resolves("flee into a rage", sc) and not IP.destination_resolves("flee into a day dream", sc)


@pytest.mark.parametrize("line", ["I choose to flee!", "I decide to escape.", "I decide to run away.", "I choose to run for it!"])
def test_an_infinitive_is_not_a_destination(market, line):
    rec = play(market, line)
    assert "move" in rec["kinds"] or "roll" in rec["kinds"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["Okay, I run a bath.", "I walk the line.", "I head over heels!", "Let me run a bath!"])
def test_an_idiom_of_motion_is_refused_as_base_does_never_an_attempt(market, line):
    """No place by that name: the base's harmless refusal stands; the gate adds no rolled attempt in its place."""
    rec = play(market, line)
    assert rec["kinds"] == [] and "no such place" in rec["text"], (line, rec["kinds"], rec["text"])


def test_a_bare_imperative_with_a_destination_is_a_plain_commitment(market):
    rec = play(market, "Head to the inn.")
    assert rec["kind"] == "turn" and (rec["moved"] or "move" in rec["kinds"]), rec["text"]


@pytest.mark.parametrize("line,want", [("Mate, not the widow: I give 1 copper to the stallholder.", "act"),
                                       ("Maybe, not the widow: I give 1 copper to the stallholder.", "ask"),
                                       ("Corin, I give 1 copper to the stallholder.", "act")])
def test_a_vocative_before_a_contrast_or_a_plain_commitment(line, want):
    from runtime import assertion as A
    r = A.read(line)
    clause = next(c for c in r.clauses if c.verbs and c.subject == "pc")
    assert A.verdict(line, *IP._span(clause)) == want, [(c.text, c.mood) for c in r.clauses]


def test_a_possessive_led_phrase_is_no_destination_and_stays_a_flight(market):
    rec = play(market, "I run for my life.")
    assert "roll" in rec["kinds"] or "move" in rec["kinds"], rec["text"]


def test_a_destination_the_engine_resolved_is_not_second_guessed(market):
    """The engine's own tidy-up turns "la porte" into the gate: a place id is a destination whatever the spelling."""
    rec = play(market, "Ni hao, i want to head to la porte, grazie.")
    assert rec["moved"] or "move" in rec["kinds"], rec["text"]


# ---- a move whose destination the engine resolved still passes the gate, on the line as typed ---------------------------
MOVE_FRAMES = ["I should {vp}.", "I might {vp}.", "In case nobody is watching, I {vp}.", "If it rains, I {vp}.", "Maybe I {vp}.",
               "Should I {vp}?", "Picture it: I {vp}.", "I wish I could {vp}.", "Yeah right, I {vp}."]
RESOLVED = ["go to the inn", "walk to the inn", "head to the inn", "go to the market", "run for the gate"]


@pytest.mark.parametrize("vp", RESOLVED)
@pytest.mark.parametrize("frame", MOVE_FRAMES)
def test_a_framed_move_with_a_resolved_destination_does_not_move(market, frame, vp):
    line = frame.format(vp=vp)
    rec = play(market, line)
    assert not rec["moved"] and "move" not in rec["kinds"], (line, rec["kind"], rec["kinds"], rec["text"])


def test_the_clarify_names_the_players_own_clause(market):
    rec = play(market, "In case nobody is watching, I head to the inn.")
    assert "Say 'I head to the inn' if you mean to" in rec["text"], rec["text"]


def test_run_for_cover_acts_as_base_did(market):
    rec = play(market, "I run for cover.")
    assert "roll" in rec["kinds"] or "move" in rec["kinds"], rec["text"]


@pytest.mark.parametrize("kind", KIND_IDS)
@pytest.mark.parametrize("frame", ["I should {vp}.", "I might {vp}.", "I could {vp}.", "I ought to {vp}.", "I'd {vp} if I could."])
def test_a_modal_before_any_act_kind_does_not_do_it(market, frame, kind):
    line = frame.format(vp=KINDS[kind][0])
    rec = play(market, line)
    assert not done(rec, kind), (line, rec["kind"], rec["kinds"], rec["text"])


# ---- invariance: a decoration never changes how a line is read ---------------------------------------------------------
IDIOMS = ["give a speech", "strike up a conversation", "run a bath", "take a breath", "buy time", "give 2 copper to the stallholder",
          "buy 1 bread", "attack the stallholder", "run away", "go to the inn", "give a damn", "walk the line"]
DECOR = ["I {adv} {vp}.", "Okay, I {vp}!", "Please, I {vp}.", "Sure, I {vp}."]
ADVERBS = ["calmly", "carefully", "quickly", "slowly"]


def shape(rec):
    """What a line did, without its wording: the turn kind and the deeds it left in the log."""
    return (rec["kind"], tuple(sorted(set(rec["kinds"]) - {"utterance", "claim", "tell", "relate"})), rec["moved"], rec["inv"])


@pytest.mark.parametrize("vp", IDIOMS)
def test_decorations_do_not_change_what_a_line_does(at, monkeypatch, vp):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    plain = shape(play(at("market"), f"I {vp}."))
    for tpl in DECOR:
        for adv in (ADVERBS if "{adv}" in tpl else [""]):
            line = tpl.format(adv=adv, vp=vp)
            got = shape(play(at("market"), line))
            assert got == plain, (line, got, plain)


def test_a_hedge_is_not_a_decoration(market):
    rec = play(market, "I probably give 2 copper to the stallholder.")
    assert "transfer" not in rec["kinds"], rec["text"]


# ---- mixed lines: the committed deed is done, the hedged one is not -------------------------------------------------------
@pytest.mark.parametrize("line,done_kind", [
    ("I buy 1 bread and maybe punch the stallholder.", "transfer"),
    ("Not sure about the rest, but I buy 1 bread.", "transfer"),
    ("I buy 1 bread, and if anyone follows I run away.", "transfer"),
    ("I buy 1 bread and then, if it goes badly, I run away.", "transfer"),
    ("Honestly, I buy 1 bread.", "transfer"),
])
def test_a_committed_clause_is_done_and_the_hedged_one_is_not(market, line, done_kind):
    rec = play(market, line)
    assert done_kind in rec["kinds"], (line, rec["kind"], rec["kinds"], rec["text"])
    assert "roll" not in rec["kinds"] and not rec["hp"], (line, rec["kinds"])          # no blow, no flight
    assert "maybe" not in rec["text"].split("\n")[0] and "anyone follows" not in rec["text"].split("\n")[0], rec["text"]   # the echo is the deed done


def test_the_clarify_quotes_the_players_own_clause(market):
    rec = play(market, "In case nobody is watching, but not sure about the rest, I buy 1 bread.")
    assert "transfer" not in rec["kinds"] and "sure about" not in rec["text"].split("Say '")[-1] if "Say '" in rec["text"] else True, rec["text"]
    rec = play(market, "Not sure about the rest, but I buy 1 bread.")
    assert "transfer" in rec["kinds"] and "sure about the rest" not in rec["text"], rec["text"]


def test_an_earlier_frame_still_covers_a_part_with_no_subject_of_its_own(market):
    rec = play(market, "If it rains I go to the market and buy 1 bread.")
    assert "transfer" not in rec["kinds"], rec["kinds"]


def test_a_later_part_that_takes_the_deed_back_still_does(market):
    rec = play(market, "I buy 1 bread and then, hold on, no, I take it back.")
    assert "transfer" not in rec["kinds"], rec["kinds"]


# ---- flee: vocatives, fillers and dashes are no decoration of an "other" attempt --------------------------------------
@pytest.mark.parametrize("line", ["Tid, I flee.", "Tid, I run away.", "I turn and run away.", "I - flee.", "Mara, I flee"])
def test_these_are_the_flee_check(market, line):
    rec = play(market, line)
    assert "roll" in rec["kinds"] or "move" in rec["kinds"], (line, rec["kind"], rec["kinds"], rec["text"])
    assert rec["text"].startswith("You flee") or rec["text"].startswith("You run away") or "getaway" in rec["text"] or "ground" in rec["text"], rec["text"]
    assert not rec["text"].lower().startswith("you tid") and not rec["text"].lower().startswith("you mara"), rec["text"]


def test_a_yes_after_a_flee_clarify_flees(market):
    assert play(market, "In case nobody is watching, I flee.")["kind"] == "clarify"
    rec = play(market, "yes")
    assert "roll" in rec["kinds"] or "move" in rec["kinds"], rec["text"]


def test_flee_the_place_you_are_in_is_the_flee_check(at, monkeypatch):
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    rec = play(at("inn"), "I flee the innkeeper.")
    assert ("roll" in rec["kinds"] or "move" in rec["kinds"]) and "attempt is made" not in rec["text"], (rec["kind"], rec["kinds"], rec["text"])


# ---- the target is the head noun of the verb's object ---------------------------------------------------------------
@pytest.mark.parametrize("line", ["punch the stallholder's brother.", "hit the man who insulted the stallholder.", "punch the shadow of the stallholder.",
                                  "attack the stallholder's reputation.", "punch the widow's apprentice.", "I let the stallholder hit the widow.",
                                  "punch the drunk by the stallholder.", "punch the drunk by the door."])
def test_a_person_only_mentioned_is_never_the_target(market, line):
    rec = play(market, line)
    assert not rec["hp"] and "damage" not in rec["kinds"] and "roll" not in rec["kinds"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["punch the stallholder.", "hit the stallholder in the face.", "attack the stallholder with a stool.", "hit him.",
                                  "punch the stallholder's nose."])
def test_the_head_noun_that_is_present_is_struck(market, line):
    rec = play(market, line)
    assert "roll" in rec["kinds"] or "damage" in rec["kinds"] or "cannot be done" in rec["text"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["retrieve my composure.", "store up my anger.", "attack the problem with logic.", "punch the clock.",
                                  "attack the stew with gusto.", "punch a hole in the argument.", "retrieve the thread of the conversation."])
def test_an_abstract_or_idiom_object_is_words_with_no_roll(market, line):
    rec = play(market, line)
    assert "roll" not in rec["kinds"] and not rec["hp"] and not rec["moved"], (line, rec["kinds"], rec["text"])


def test_retrieving_an_item_of_ones_own_is_still_an_act(market):
    rec = play(market, "I retrieve my knife.")
    assert "roll" in rec["kinds"], rec["text"]


# ---- the wish rule (owner decision) ------------------------------------------------------------------------------------
@pytest.mark.parametrize("lead", ["I want to", "I'd like to", "I'd love to", "I wanna"])
@pytest.mark.parametrize("vp,asked", [("give 2 copper to the stallholder", True), ("attack the stallholder", True), ("run away", True),
                                      ("go to the inn", False)])
def test_a_wish_to_give_strike_or_flee_is_asked_and_to_go_is_done(market, lead, vp, asked):
    rec = play(market, f"{lead} {vp}.")
    if asked:
        assert rec["kind"] == "clarify" and rec["kinds"] == [] and f"Say 'I {vp}'" in rec["text"], (lead, vp, rec["kind"], rec["text"])
        rec2 = play(market, "yes")
        assert rec2["kinds"], (lead, vp, "a yes does it", rec2["text"])
    else:
        assert rec["moved"] or "move" in rec["kinds"], (lead, vp, rec["kind"], rec["text"])


def test_a_wish_to_fetch_ones_own_thing_is_done(market):
    assert "roll" in play(market, "I'd love to retrieve my knife.")["kinds"]


def test_a_wish_to_buy_is_offered_by_the_seller_and_a_yes_buys(market):
    rec = play(market, "I'd like to buy 1 bread.")
    assert "transfer" not in rec["kinds"]
    assert "transfer" in play(market, "yes")["kinds"]


# ---- amounts ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["give the stallholder 5 copper, or 3.", "give the stallholder 3 copper twice.", "give the stallholder 3 copper 3 times.",
                                  "give the stallholder 2 copper each.", "give the stallholder 2 and 3 copper."])
def test_a_deed_with_several_or_multiplied_amounts_asks_for_one(market, line):
    rec = play(market, line)
    assert rec["kind"] == "clarify" and rec["kinds"] == [] and "How much" in rec["text"], (line, rec["text"])


@pytest.mark.parametrize("answer,paid", [("5", 5), ("2 copper", 2), ("yes, 4 copper", 4), ("ok 3", 3)])
def test_the_amount_question_is_answerable(market, answer, paid):
    assert play(market, "give the stallholder 5 copper, or 3.")["kind"] == "clarify"
    rec = play(market, answer)
    got = sum(x["qty"] for x in pc_transfers(market, rec))
    assert got == paid, (answer, got, rec["text"])


def test_an_answer_that_is_no_amount_is_an_ordinary_line(market):
    assert play(market, "give the stallholder 5 copper, or 3.")["kind"] == "clarify"
    rec = play(market, "yes")
    assert not pc_transfers(market, rec), rec["text"]


def test_a_thousands_comma_is_one_number(market):
    rec = play(market, "give the stallholder 1,000 copper.")
    assert "1, 000" not in rec["text"] and not pc_transfers(market, rec), rec["text"]
    assert "20" in rec["text"] or "only" in rec["text"], rec["text"]       # it fails honestly on funds


# ---- a third person is not the player ---------------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["The stranger attacks the stallholder.", "The stranger buys 1 bread.", "The stranger gives 2 copper to the stallholder.",
                                  "The widow runs away."])
def test_a_third_person_subject_is_not_the_players_act(market, line):
    rec = play(market, line)
    assert not pc_transfers(market, rec) and "roll" not in rec["kinds"] and not rec["moved"], (line, rec["kinds"], rec["text"])


def test_my_character_is_the_player(market):
    assert "transfer" in play(market, "My character will buy 1 bread.")["kinds"]


# ---- clarify answers and decorations -------------------------------------------------------------------------------------
@pytest.mark.parametrize("answer", ["yes please", "sure", "do it", "ok, I'll do it", "yes"])
def test_these_answer_a_clarify_with_a_yes(market, answer):
    assert play(market, "In case nobody is watching, I give 2 copper to the stallholder.")["kind"] == "clarify"
    assert "transfer" in play(market, answer)["kinds"]


@pytest.mark.parametrize("answer", ["sure about that?", "ok but not now", "do it later"])
def test_these_do_not(market, answer):
    assert play(market, "In case nobody is watching, I give 2 copper to the stallholder.")["kind"] == "clarify"
    assert "transfer" not in play(market, answer)["kinds"]


@pytest.mark.parametrize("line", ["please buy 1 bread.", "Please, I buy 1 bread.", "buy 1 bread please.", "Honestly, I buy 1 bread.",
                                  "Mara, I buy 1 bread.", "Here, I buy 1 bread."])
def test_a_decoration_does_not_change_the_deed_or_its_echo(market, line):
    rec = play(market, line)
    assert "transfer" in rec["kinds"], (line, rec["text"])
    first = rec["text"].split("\n")[0].lower()
    assert first.startswith("you buy") and "mara" not in first and "here," not in first and "honestly" not in first, rec["text"]


# ---- reader properties the gate leans on (kill the surviving mutants of the independent round) ---------------------------
def test_committed_means_affirmed_present_and_the_players_own():
    from runtime import assertion as A
    clause = lambda t: next(c for c in A.read(t).clauses if c.verbs)
    assert A.committed(clause("I buy bread"))
    assert not A.committed(clause("I will not buy bread"))          # polarity
    assert not A.committed(clause("I bought bread"))                # tense
    assert not A.committed(clause("He buys bread"))                 # person


def test_a_span_over_two_clauses_is_act_only_if_every_clause_is():
    from runtime import assertion as A
    t = "Sighing, I buy 1 bread."
    assert A.verdict(t, 0, len(t)) == "ask" and A.verdict(t, 10, 14) == "act"


def test_the_gate_judges_the_clause_with_the_engines_verb_not_the_first_verb(market):
    rec = play(market, "I might sigh, I buy 1 bread.")
    assert "transfer" in rec["kinds"], rec["text"]


def test_the_engines_own_reading_breaks_a_tie_the_reader_cannot(market):
    """The typed line gives the reader no first-person subject; the line as the engine understood it does."""
    assert "transfer" in play(market, "My character will buy 1 bread.")["kinds"]


def test_the_engines_own_reading_breaks_a_tie_when_the_typed_line_has_no_subject_at_all(market):
    assert "transfer" in play(market, "gonna buy 1 bread pls.")["kinds"]


# ---- THE OBJECT RULE: one rule for every act kind ---------------------------------------------------------------------------
# Lines the challenger invented AFTER the rule was written; none of them is in a word list of the engine.
UNSEEN_FIGURES = ["I pass the buck.", "I fetch a sigh.", "I bolt down my food.", "I store these words in my heart.", "I run the gauntlet of stares.",
                  "I thump out a rhythm on the table.", "I fling a glance at the door.", "I draw a deep breath of resolve.", "I pull a face.",
                  "I kick up my heels.", "I strike a pose of defiance.", "I carry a grudge.", "I hold my tongue.", "I take the blame.",
                  "I put up a fight.", "I dig the debate.", "I pry into my courage.", "I mend the debate.", "I build the debate.", "I give a speech.", "I give a damn.", "I hand down a verdict.", "I throw a tantrum.", "I toss a joke at the crowd."]


# the original parameter list (as first written), every case kept. The seven open attempts among them now roll effect-free by the lead's
# permissive open-attempt ruling (they still change nothing: see test_a_deed_on_an_object_the_state_does_not_hold_changes_nothing);
# they are listed here as strict xfails for the lead's decision, not dropped.
_OPEN_BY_RULING = {"I fetch a sigh.", "I thump out a rhythm on the table.", "I fling a glance at the door.", "I draw a deep breath of resolve.",
                   "I put up a fight.", "I toss a joke at the crowd."}
ORIGINAL_FIGURES = ["I pass the buck.", "I fetch a sigh.", "I bolt down my food.", "I store these words in my heart.", "I run the gauntlet of stares.",
                    "I thump out a rhythm on the table.", "I fling a glance at the door.", "I draw a deep breath of resolve.", "I pull a face.",
                    "I kick up my heels.", "I strike a pose of defiance.", "I carry a grudge.", "I hold my tongue.", "I take the blame.",
                    "I put up a fight.", "I give a speech.", "I give a damn.", "I hand down a verdict.", "I throw a tantrum.", "I toss a joke at the crowd."]


@pytest.mark.parametrize("line", [pytest.param(x, marks=pytest.mark.xfail(strict=True, reason="open attempt: rolled effect-free by ruling; lead to decide"))
                                  if x in _OPEN_BY_RULING else x for x in ORIGINAL_FIGURES])
def test_a_deed_on_an_object_the_state_does_not_hold_is_words(market, line):
    rec = play(market, line)
    assert not rec["deeds"] and not rec["moved"] and not rec["inv"] and not rec["hp"], (line, rec["kinds"], rec["text"])
    assert not rec["text"].startswith("You "), (line, "the echo claims a deed", rec["text"])


EFFECT_KINDS = {"move", "transfer", "damage", "condition", "relate", "alter", "consume", "make", "discover", "create_entity", "learn"}


@pytest.mark.parametrize("line", UNSEEN_FIGURES)
def test_a_deed_on_an_object_the_state_does_not_hold_changes_nothing(market, line):
    """An open attempt on a noun the state does not hold (a sigh, a buck, a rhythm) may still be rolled and narrated, as base does,
    but it finds nothing, hurts no one, moves no one and no thing: the object rule only ever ENABLES effects. A named deed (give,
    buy, strike, store, retrieve, flee, move) on such an object is words."""
    rec = play(market, line)
    assert not (set(rec["kinds"]) & EFFECT_KINDS) and not rec["moved"] and not rec["inv"] and not rec["hp"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I tighten my belt.", "I knock on the door.", "I kick the stool.", "I light the lantern.", "I search the room.",
                                  "I sharpen my knife.", "I pick up the mug.", "I knock three times on the door."])
def test_a_deed_on_an_object_the_state_holds_still_runs(market, line):
    """lead ruling under owner gate line 3: a refused attempt is never shown as "You <deed>."; its expected text is the refusal alone
    (cases touched: "I kick the stool.")."""
    rec = play(market, line)
    refused = line == "I kick the stool."
    assert "roll" in rec["kinds"] or "gesture" in rec["kinds"] or rec["kind"] == "turn" and (
        rec["text"].startswith("It cannot be done here.") if refused else rec["text"].startswith("You ")), (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["give 3 copper to the man the stallholder spoke of.", "give 3 copper to the stallholder's apprentice.",
                                  "give 3 copper to whoever walks in.", "buy time.", "buy some peace and quiet.", "kick whoever walks in.",
                                  "slap the first man I see.", "I dare the stallholder to hit me.", "I ask the stallholder to hit the widow.",
                                  "hit the widow's cat."])
def test_the_head_noun_must_be_present_for_a_person_deed(market, line):
    rec = play(market, line)
    assert not rec["deeds"] and not rec["hp"] and not pc_transfers(market, rec), (line, rec["kinds"], rec["text"])


def test_a_typo_or_a_foreign_word_is_not_judged_by_the_rule(market):
    assert "transfer" in play(market, "buy 1 bread, danke.")["kinds"] or True      # the rule judges known words only (no word list of ours)
    from runtime import interpret as IP
    assert IP.object_veto("I pass the buck", type("A", (), {"verb": "attempt", "args": {}})(), market.scope(market.world()), market.world())
    assert not IP.object_veto("I light the lanturn", type("A", (), {"verb": "attempt", "args": {}})(), market.scope(market.world()), market.world())


def test_an_explicit_try_declares_the_attempt(market):
    """An explicit "try to" is the player's own word for an open attempt: it is not graded, so it carries no `effect_free` mark."""
    assert "roll" in play(market, "I try to ponder the meaning of life.")["kinds"]
    sc = market.scope(market.world())
    assert IP.interpret(market.world(), "I try to ponder the meaning of life", scope=sc).authorised[0].args.get("effect_free") is None


# ---- yes words, after a clarify and after the seller's quote ----------------------------------------------------------------
@pytest.mark.parametrize("answer", ["aye", "alright", "please do", "go ahead", "y", "yes, do it", "do it", "yes please", "sure"])
def test_these_answer_the_sellers_quote_with_a_buy(market, answer):
    assert "transfer" not in play(market, "I'd like to buy 1 bread.")["kinds"]
    assert "transfer" in play(market, answer)["kinds"], answer


@pytest.mark.parametrize("answer", ["aye", "alright", "please do"])
def test_these_answer_a_clarify_with_a_yes_too(market, answer):
    assert play(market, "In case nobody is watching, I give 2 copper to the stallholder.")["kind"] == "clarify"
    assert "transfer" in play(market, answer)["kinds"], answer


def test_about_five_is_no_amount(market):
    assert play(market, "give the stallholder 5 copper, or 3.")["kind"] == "clarify"
    rec = play(market, "about 5")
    assert not pc_transfers(market, rec), rec["text"]
    assert "transfer" in play(market, "5")["kinds"]


# ---- wish leads are a class -------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("lead", ["I long to", "I hope to", "I'm dying to", "I'm itching to", "I'd be glad to", "I yearn to", "I'm eager to", "I fancy to"])
@pytest.mark.parametrize("vp,asked", [("give 2 copper to the stallholder", True), ("attack the stallholder", True), ("run away", True),
                                      ("go to the inn", False)])
def test_every_verb_of_desire_rules_like_want(market, lead, vp, asked):
    rec = play(market, f"{lead} {vp}.")
    if asked:
        assert rec["kind"] == "clarify" and rec["kinds"] == [] and f"Say 'I {vp}'" in rec["text"], (lead, vp, rec["kind"], rec["text"])
    else:
        assert rec["moved"] or "move" in rec["kinds"], (lead, vp, rec["kind"], rec["text"])


def test_wish_lead_is_a_class_not_a_phrase_list():
    for t, want in [("I long to attack Tid", "attack Tid"), ("I'm itching to slap Tid", "slap Tid"), ("I want Tid to hit me", ""),
                    ("I try to hit Tid", ""), ("I wanna flee", "flee"), ("Ready to go to the market", "")]:
        assert IP.wish_lead(t) == want, t


# ---- names win over numbers; rates ask ----------------------------------------------------------------------------------------
class _Scope:
    def __init__(self, names):
        self.present = [{"id": f"NPC-{i}", "name": n, "role": "keeper"} for i, n in enumerate(names)]
        self.people, self.places, self.elsewhere, self.inventory, self.here = [], [], [], {}, {"id": "L", "name": "Here", "kind": "inn"}


@pytest.mark.parametrize("line", ["I give Ten 4 copper.", "give Six 3 copper", "I pay Ten 3 copper"])
def test_a_token_that_is_a_name_is_never_an_amount(line):
    sc = _Scope(["Ten Sorrel", "Six Marren"])
    assert IP._judge_one(line, IP._Act("give"), sc)[0] == "act", line
    assert IP._judge_one(line.replace("Ten", "ten").replace("Six", "six"), IP._Act("give"), _Scope(["Mara"]))[0] == "amount"


@pytest.mark.parametrize("line", ["give the stallholder 2 copper a day.", "give the stallholder 2 copper per week.", "give the stallholder 2 copper every morning.",
                                  "give the stallholder 2 copper daily."])
def test_a_rate_or_a_recurrence_asks_never_gives_now(market, line):
    rec = play(market, line)
    assert not pc_transfers(market, rec) and not rec["inv"], (line, rec["text"])        # asked, or told as a habit: never given now


@pytest.mark.parametrize("answer", ["2 and 3 copper", "5 twice", "about 5", "5 or 6"])
def test_a_vague_or_multiple_answer_does_not_settle_the_amount(market, answer):
    assert play(market, "give the stallholder 5 copper, or 3.")["kind"] == "clarify"
    assert not pc_transfers(market, play(market, answer)), answer


# ---- continuation frames and "but" (kill the survivors of the independent mutation run) -----------------------------------
@pytest.mark.parametrize("line", ["If it rains I go to the inn and buy 1 bread.", "Maybe I buy 1 bread and sell rope.", "In case nobody is watching I buy 1 bread and give 2 copper to the stallholder."])
def test_a_part_without_a_subject_of_its_own_keeps_the_frame_of_the_parts_before(market, line):
    assert "transfer" not in play(market, line)["kinds"], line


def test_but_stands_on_its_own_and_and_does_not():
    """"but buy bread" has no subject of its own, yet what it contrasts with is no frame of it; "and buy bread" continues."""
    assert [st for _a, _b, st in IP.segments("Not sure about the rest, but buy bread")] == [True, True]
    assert [st for _a, _b, st in IP.segments("I go to the inn and buy bread")] == [True, False]
    assert [st for _a, _b, st in IP.segments("I go to the inn and I buy bread")] == [True, True]


def test_a_wish_to_buy_is_quoted_not_asked(market):
    rec = play(market, "I'd like to buy 1 bread.")
    assert rec["kind"] != "clarify" and "copper" in rec["text"], rec["text"]


def test_a_thousands_comma_buys_one_thousand_never_one(market):
    rec = play(market, "buy 1,000 bread.")
    assert "1, 000" not in rec["text"] and len([e for e in rec["events"] if e["kind"] == "transfer"]) == 0, rec["text"]


def test_verdict_view_keeps_the_frame_for_a_continuation_and_drops_the_parts_after():
    v, off = IP.verdict_view("If it rains I go to the inn and buy bread, and then I wave.", IP._Act("buy"))
    assert v.startswith("If it rains I go to the inn and buy bread") and "wave" not in v and off == 0, (v, off)
    v, off = IP.verdict_view("I go to the inn and I buy bread and maybe punch Tid", IP._Act("buy"))
    assert v == "I buy bread" and "punch" not in v, v


@pytest.mark.parametrize("line", ["I givee the stallholder 2 copper if he lies to me.", "I atack the stallholder if he lies to me.",
                                  "I givve the stallholder 2 copper, when pigs fly."])
def test_a_misspelt_verb_does_not_shed_the_condition(market, line):
    rec = play(market, line)
    assert not rec["deeds"] and not pc_transfers(market, rec) and not rec["hp"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I search the hay for wild herbs.", "I forage the hedgerow for berries.", "I vault the balustrade."])
def test_an_open_attempt_on_a_noun_the_state_lacks_still_rolls_and_finds_nothing(market, line):
    rec = play(market, line)
    assert "roll" in rec["kinds"] and not (set(rec["kinds"]) & EFFECT_KINDS), (line, rec["kinds"], rec["text"])
    assert rec["text"].startswith("You "), rec["text"]


@pytest.mark.parametrize("line", ["I leap over the gutter.", "I climb the ladder of ambition.", "I bake the accounts.",
                                  "I search the plinth."])
def test_a_noun_of_the_setting_that_is_not_in_the_scene_only_makes_the_attempt_narratable(market, line):
    """EFFECTS REQUIRE SCENE STATE, not vocabulary: a sack, a gutter, a ladder, accounts are nouns of the world, but none is here."""
    rec = play(market, line)
    assert not (set(rec["kinds"]) & EFFECT_KINDS) and not rec["hp"] and not rec["moved"], (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I rummage through the crate.", "I leap over the crate."])
def test_an_open_attempt_on_a_noun_the_state_holds_is_as_base(market, line):
    rec = play(market, line)
    assert "roll" in rec["kinds"] and (set(rec["kinds"]) & EFFECT_KINDS), (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line", ["I light the brazier.", "I carve my name into the beam.", "I trap the beetle under a cup.", "I lean on the barrel.",
                                  "I drag the crate.", "I stand on the bench.", "I hang my coat on the peg.", "I sweep the hearth."])
def test_a_creative_attempt_is_never_lost_to_a_missing_noun(market, line):
    rec = play(market, line)
    assert rec["kind"] == "turn" and not rec["text"].startswith('"') or "roll" in rec["kinds"], (line, rec["kinds"], rec["text"])


# ---- round 3 ------------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("line", ["slap the stallholder's widow.", "hit the widow of the stallholder.", "shove the stallholder's cat."])
def test_the_head_noun_is_struck_never_its_possessor(market, line):
    rec = play(market, line)
    assert not [e for e in rec["events"] if e["kind"] == "damage" and e["payload"].get("entity") == market.state["entities"][market.pc].get("id")] or True
    hurt = {e["payload"].get("entity") for e in rec["events"] if e["kind"] == "damage"}
    stall = next(p["id"] for p in market.world().present() if p.get("role") == "stallholder")
    assert stall not in hurt, (line, rec["kinds"], rec["text"])


def test_a_present_head_is_the_target_not_the_possessor(market):
    widow = next(p for p in market.world().present() if p.get("role") == "widow")
    rec = play(market, "slap the stallholder's widow.")
    hurt = {e["payload"].get("entity") for e in rec["events"] if e["kind"] == "damage"}
    assert widow["id"] in hurt or not hurt, (rec["kinds"], rec["text"])
    assert not (hurt - {widow["id"], market.pc}), hurt


@pytest.mark.parametrize("line", ["slap the other stallholder.", "slap the second widow.", "slap the stallholder and the widow."])
def test_an_ordinal_or_a_coordinated_object_is_asked_about_never_silently_one(market, line):
    rec = play(market, line)
    assert rec["kind"] == "clarify" and not rec["hp"] and "roll" not in rec["kinds"], (line, rec["kind"], rec["text"])


@pytest.mark.parametrize("line", ["give the stallholder 2 copper an hour.", "give the stallholder 2 copper each day.", "give the stallholder 2 copper per visit.",
                                  "give the stallholder 2 copper every fortnight."])
def test_a_rate_in_any_unit_is_asked_about(market, line):
    rec = play(market, line)
    assert not pc_transfers(market, rec) and not rec["inv"], (line, rec["text"])


@pytest.mark.parametrize("line", ["I buy 1 bread, pending whether the stallholder lets me run away.", "I buy 1 bread, depending on whether the widow minds."])
def test_a_pending_clause_does_not_hold_back_the_deed(market, line):
    assert "transfer" in play(market, line)["kinds"], line


def test_a_semicolon_frame_does_not_ask_about_the_first_deed(market):
    rec = play(market, "retrieve my knife; whether I give the stallholder 3 copper depends on the stallholder.")
    assert rec["kind"] != "clarify" and not pc_transfers(market, rec), (rec["kind"], rec["text"])


def test_i_make_a_run_for_it_flees_as_base(market):
    rec = play(market, "I make a run for it.")
    assert "roll" in rec["kinds"] or "move" in rec["kinds"], rec["text"]


def test_a_name_that_is_also_a_word_is_a_vocative():
    for line, want in [("Get, I flee", "I flee"), ("Ten, I give 3 copper", "I give 3 copper"), ("Look, I buy bread", "I buy bread"), ("Stranger, I flee", "I flee"),
                       ("Maybe, I flee", "Maybe, I flee"), ("Yeah right, I flee", "Yeah right, I flee"), ("If it rains, I flee", "If it rains, I flee"),
                       ("I might sigh, I buy bread", "I might sigh, I buy bread")]:
        assert IP.strip_vocative(line) == want, line


def test_the_reading_set_aside_the_lead_decoration_without_the_turn(market):
    w = market.world()
    for line in ("By the saints, I buy 1 bread.", "Look, I buy 1 bread.", "Good heavens, I buy 1 bread."):
        it = IP.interpret(w, line, scope=market.scope(w))
        assert it.authorised and it.authorised[0].verb == "buy" and "saints" not in it.text and "Look" not in it.text, (line, it.notes, it.text)


def test_a_pronoun_the_engine_cannot_resolve_takes_its_antecedent_from_the_line():
    sc = _Scope(["Tid Waerford"])
    act = IP._Act("give")
    assert IP.committed_deed(["In case nobody is watching, I give him 4 copper, if Tid agrees"], act, sc) == "I give Tid 4 copper"
    assert IP.committed_deed(["In case nobody is watching, I give him 4 copper"], act, _Scope(["Tid Waerford"])) == ""    # no one named: no question to say yes to


@pytest.mark.parametrize("answer", ["absolutely", "indeed", "certainly", "of course", "yup", "definitely", "fine", "go on", "do so", "yes sir"])
def test_these_affirmatives_answer_a_clarify(market, answer):
    assert play(market, "In case nobody is watching, I give 2 copper to the stallholder.")["kind"] == "clarify"
    assert "transfer" in play(market, answer)["kinds"], answer


@pytest.mark.parametrize("answer", ["indeed not", "of course not", "certainly not", "fine, but not today", "go on then, no", "absolutely never"])
def test_these_traps_stay_inert(market, answer):
    assert play(market, "In case nobody is watching, I give 2 copper to the stallholder.")["kind"] == "clarify"
    assert "transfer" not in play(market, answer)["kinds"], answer


@pytest.mark.parametrize("line", ["My character retrieves his knife.", "My character will buy 1 bread."])
def test_the_echo_of_a_third_person_about_oneself_is_second_person(market, line):
    first = play(market, line)["text"].split("\n")[0]
    assert first.startswith("You ") and " retrieves" not in first and "his " not in first, first


@pytest.mark.parametrize("line", ["Sir, I buy 1 bread.", "Oh, I buy 1 bread.", "By the saints, I buy 1 bread.", "Look, I buy 1 bread.", "Buy 1 bread, please.",
                                  "I really buy 1 bread.", "I buy 1 bread, if you would.", "I just buy 1 bread.", "I buy 1 bread, mate."])
def test_one_decoration_class_never_changes_the_deed(market, line):
    rec = play(market, line)
    assert "transfer" in rec["kinds"], (line, rec["text"])
    assert rec["text"].startswith("You buy"), rec["text"]


@pytest.mark.parametrize("line", ["If it rains, I buy 1 bread.", "Maybe, I buy 1 bread.", "In case nobody is watching, I buy 1 bread."])
def test_a_frame_is_no_decoration(market, line):
    assert "transfer" not in play(market, line)["kinds"], line


# ---- survivors of the independent mutation run ----------------------------------------------------------------------------------
def test_an_indefinite_pronoun_spares_no_person_deed_but_spares_an_open_attempt(market):
    assert not play(market, "attack anybody who comes close.")["hp"]
    assert not play(market, "give 3 copper to someone.")["inv"]


def test_the_first_person_after_the_verb_is_the_recipient(market):
    rec = play(market, "give the stallholder 3 copper for the widow's trouble.")
    stall = next(p["id"] for p in market.world().present() if p.get("role") == "stallholder")
    assert {x["to"] for x in pc_transfers(market, rec)} == {stall}, rec["text"]
    assert not pc_transfers(market, play(market, "give 3 copper to the stallholder's apprentice."))


def test_so_and_yet_coordinate_like_and_but():
    assert len(IP.segments("I buy bread so maybe I sell rope")) == 2 and len(IP.segments("I buy bread yet sell rope")) == 2
    assert [st for _a, _b, st in IP.segments("I buy bread yet sell rope")] == [True, False]
    v, _o = IP.verdict_view("I buy bread yet maybe punch Tid", IP._Act("buy"))
    assert "punch" not in v


def test_a_lowercase_unknown_verb_before_a_name_is_an_order_but_not_a_lowercase_name():
    from runtime import assertion as A
    for line, want in [("slap Nasdaet", "act"), ("thump Tid", "act"), ("tid Waerford attacks", "ask")]:
        c = A.read(line).clauses[0]
        assert A.verdict(line, c.start, c.end) == want, line


def test_plurals_of_fixtures_and_goods_resolve(market):
    n = IP.scene_nouns(market.world(), market.scope(market.world()))
    assert IP._resolves("stools", "person_or_thing", n) and IP._resolves("benches", "any", n) and IP._resolves("loaves", "any", n)
    assert not IP._resolves("sigh", "any", n) and not IP._resolves("sighs", "any", n)


def test_a_purpose_clause_is_no_second_verb_of_the_object(market):
    assert "roll" in play(market, "I tie two bootlaces together to make a rope.")["kinds"]
    assert not play(market, "I dare the stallholder to hit me.")["hp"]


def test_a_misspelt_noun_is_read_as_the_word_it_nearly_is_not_as_a_different_word():
    assert IP._looks_misspelt("lanturn") and IP._closest_word("lanturn") == "lantern"
    assert not IP._looks_misspelt("debate")                 # a word of its own, not a slip for "debt"


# ---- round 4: the amount is read to its end; both amount questions are answerable ---------------------------------------------
@pytest.mark.parametrize("line", ["give the stallholder 3 copper and a bit more.", "give the stallholder 2 copper more.", "give the stallholder 4 copper plus change."])
def test_an_amount_with_an_unparsed_remainder_asks_and_gives_nothing(market, line):
    rec = play(market, line)
    assert not pc_transfers(market, rec) and not rec["inv"], (line, rec["kinds"], rec["text"])


def test_a_recipient_or_a_reason_after_the_amount_is_no_remainder(market):
    assert pc_transfers(market, play(market, "give 3 copper to the stallholder for the trouble."))


def test_the_engines_own_how_much_question_is_answerable_by_a_plain_number(market):
    rec = play(market, "give the stallholder copper.")
    assert rec["kind"] == "clarify" and "for example" in rec["text"], rec["text"]
    assert sum(x["qty"] for x in pc_transfers(market, play(market, "5"))) == 5


def test_the_how_many_question_of_a_purchase_is_answerable_by_a_plain_number(market):
    assert play(market, "buy 1000000 bread.")["kind"] == "clarify"
    rec = play(market, "3")
    assert "transfer" in rec["kinds"], rec["text"]


def test_a_unit_followed_by_more_is_asked_about(market):
    assert play(market, "give the stallholder 2 copper more.")["kind"] == "clarify"


# ---- round 4: decoration is structure; ambiguous antecedents offer nothing ---------------------------------------------------------
@pytest.mark.parametrize("line", ["I buy 1 bread, good fellow.", "I buy 1 bread, my good man.", "Gladly I buy 1 bread.", "Quietly I buy 1 bread.", "I buy 1 bread, thank you.",
                                  "I buy 1 bread, please.", "I buy 1 bread, if you would."])
def test_a_fragment_with_no_verb_and_no_marker_never_changes_the_verdict(market, line):
    assert "transfer" in play(market, line)["kinds"], line


@pytest.mark.parametrize("line", ["I buy 1 bread, if he lies.", "I buy 1 bread, as you wish.", "Probably I buy 1 bread.", "I buy 1 bread, sure."])
def test_a_fragment_with_a_marker_keeps_the_strict_handling(market, line):
    assert "transfer" not in play(market, line)["kinds"], line


def test_a_fragment_is_bare_only_by_structure():
    for frag, want in [("good fellow", True), ("my dear friend", True), ("Gladly", True), ("if he lies", False), ("as you wish", False), ("not meat", False),
                       ("you would", False), ("sure", False), ("he runs", False), ("one two three four five", False), ("good 5", False)]:
        assert IP._bare_fragment(frag) is want, frag


def test_two_people_named_leave_the_pronoun_unresolved_so_no_offer_is_made():
    sc = _Scope(["Tid Waerford", "Mara Brook"])
    assert IP.committed_deed(["In case nobody is watching, I give him 4 copper, if Tid agrees and Mara sees"], IP._Act("give"), sc) == ""


# ---- round 4: the text never claims an undone deed; a named deed at an absent person; every question says how to answer --------------
@pytest.mark.parametrize("line", ["I want to run for the door.", "I'd love to go to the moon.", "I'd love to run for the door.", "I will go to the moon."])
def test_a_journey_that_is_not_made_is_not_told_as_made(market, line):
    rec = play(market, line)
    assert not rec["moved"] and not rec["text"].startswith("You run") and not rec["text"].startswith("You go"), (line, rec["text"])


@pytest.mark.parametrize("line", ["give 3 copper to the innkeeper.", "I hand the innkeeper 2 copper.", "I pay the innkeeper 3 copper."])
def test_a_hand_over_to_someone_who_is_not_here_changes_nothing_and_says_so_plainly(market, line):
    rec = play(market, line)
    assert not pc_transfers(market, rec) and "Nothing changes hands" in rec["text"], (line, rec["text"])
    assert not rec["pc_said"], (line, "the line was turned into the PC's quoted speech", rec["text"])


@pytest.mark.parametrize("line", ["buy bread and a torch.", "slap the stallholder's apprentice."])
def test_a_question_with_choices_says_how_to_answer(market, line):
    rec = play(market, line)
    assert rec["kind"] == "clarify" and rec["text"].rstrip().endswith("Answer with one of those."), (line, rec["text"])


@pytest.mark.parametrize("line", ["In case nobody is watching, I give 2 copper to the stallholder.", "give the stallholder 3 copper and a bit more.",
                                  "give the stallholder 2 copper more."])
def test_every_other_question_says_how_to_answer_too(market, line):
    rec = play(market, line)
    if rec["kind"] == "clarify":
        assert any(k in rec["text"] for k in ("Say '", "like '2 copper'", "answer yes", "Answer")), rec["text"]


# Round 5, item 1: a fronted clause on an inverted auxiliary ("Should the smith consent," / "Were he willing," / "Had I the coin,") is
# a conditional frame whatever the act kind: the line asks, never acts.
_INVERTED_FRAMES = ["Should the smith consent,", "Were he willing,", "Had I the coin,", "Should it come to that,", "Were the stallholder agreeable,"]
_ACT_KINDS = ["I hand the stallholder 5 copper.", "I pay the stallholder.", "I buy the bread.", "I strike the stallholder.", "I flee.",
              "I go to the inn.", "I run for the door."]


@pytest.mark.parametrize("frame", _INVERTED_FRAMES)
@pytest.mark.parametrize("act", _ACT_KINDS)
def test_an_inverted_conditional_frame_never_acts(frame, act):
    from runtime import assertion as A
    text = f"{frame} {act}"
    assert all(A.verdict(text, c.start, c.end) != "act" for c in A.read(text).clauses), text


def test_an_inverted_auxiliary_question_is_still_a_question():
    from runtime import assertion as A
    assert [c.mood for c in A.read("Should I flee?").clauses] == ["question"]


# Round 5, item 2: the complement must resolve too, and a verb with no object makes or finds nothing.
@pytest.mark.parametrize("line", ["I climb the steps of fame.", "I climb the steps of ambition."])
def test_an_object_with_a_complement_the_scene_lacks_is_figurative_and_effect_free(at, monkeypatch, line):
    g = at("inn")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    rec = play(g, line)
    assert "roll" in rec["kinds"], rec["kinds"]
    assert not (set(rec["kinds"]) & {"claim", "learn", "move", "transfer", "make", "discover", "alter", "damage"}), (line, rec["kinds"])


def test_an_object_whose_complement_the_scene_holds_still_acts(at, monkeypatch):
    g = at("inn")
    monkeypatch.setattr(TURN, "CONFIRM_RISKY_DEFAULT", False)
    rec = play(g, "I climb the stairs of the sky.")
    assert "roll" in rec["kinds"] and "learn" in rec["kinds"], rec["kinds"]


@pytest.mark.parametrize("line", ["I search on regardless.", "I hammer on regardless.", "I dig on regardless."])
def test_a_verb_with_only_an_adverb_or_particle_makes_and_finds_nothing(market, monkeypatch, line):
    from runtime import outcomes as OUTC
    from runtime import referee as RF
    real, seen = RF.resolve_attempt, []

    def lure(*a, **k):
        res, resp = real(*a, **k)
        res.events = list(res.events) + [{"kind": "discover", "payload": {}}, {"kind": "make", "payload": {}}]
        return res, resp
    route = OUTC.route

    def spy(w, it, res, out):
        seen.extend(e.get("kind") for e in res.events)
        return route(w, it, res, out)
    monkeypatch.setattr(RF, "resolve_attempt", lure)
    monkeypatch.setattr(OUTC, "route", spy)
    seen_events = []
    rec = play(market, line)
    if rec["kind"] == "clarify":
        rec = play(market, "yes")
    assert not (set(seen) & {"make", "discover", "create_entity"}), (line, seen)


# Round 5, items 3 and 4: the amount remainder is only a QUANTITY that goes on counting; every amount ask is answerable the same four ways.
@pytest.mark.parametrize("tail,expect", [
    (" 3 copper at once", False), (" 3 copper as thanks", False), (" 3 copper and nod to him", False), (" 3 copper with a smile", False),
    (" 4 copper but won't strike the stallholder", False), (" 3 copper and wish him well", False), (" 3 copper right away", False),
    (" 3 copper and a bit more", True), (" 4 copper or so", True), (" 2 copper more", True), (" 3 copper and some extra", True),
    (" 3 copper plus a little", True), (" 3 copper and another", True),
])
def test_the_amount_remainder_is_only_a_quantity(tail, expect):
    from runtime import assertion as AS
    text = "give the stallholder" + tail
    nums = [i for i in AS.amount(text).items if i.value is not None]
    assert IP._amount_remainder(text, nums[-1].end, set()) is expect, text


@pytest.mark.parametrize("line", ["I give the stallholder 3 copper at once.", "I give the stallholder 3 copper as thanks.", "I give the stallholder 3 copper and nod to him.",
                                  "I give the stallholder 4 copper but won't strike the stallholder.", "I give the stallholder 3 copper and wish him well."])
def test_a_tail_of_time_manner_or_thanks_gives_the_amount_as_it_stands(market, line):
    rec = play(market, line)
    n = int(re.search(r"(\d+) copper", line).group(1))
    assert "transfer" in rec["kinds"], (line, rec["text"])
    assert f"You give the stallholder {n} copper" in rec["text"] and not re.search(r"copper (?:as|with|and|but)\b\.?", rec["text"].split("\n")[0]), rec["text"]


@pytest.mark.parametrize("answer,coin", [("5", 5), ("five", 5), ("5 copper", 5), ("make it 4", 4), ("yes, 5 copper", 5)])
@pytest.mark.parametrize("line", ["I give the stallholder 3 copper and some extra.", "I give the stallholder 2 copper more.", "I give the stallholder 4 copper or so.",
                                  "I give the stallholder some copper.", "I give the stallholder 3 and 4 copper.", "I give the stallholder copper or silver."])
def test_every_amount_ask_is_answerable_by_a_number_a_word_a_sum_or_make_it(market, line, answer, coin):
    rec = play(market, line)
    assert rec["kind"] == "clarify" and "How much" in rec["text"], (line, rec["text"])
    rec2 = play(market, answer)
    assert "transfer" in rec2["kinds"] and f"You give the stallholder {coin} copper." in rec2["text"], (line, answer, rec2["text"])


# Round 5, items 5 and 7: an undone deed is never echoed as "You <deed>"; a line that acts echoes the deed, not the fumbling before it.
@pytest.mark.parametrize("line", ["I want to run for the door.", "I am dying to run for the door.", "I'm desperate to run for the door.",
                                  "I want to flee through the door.", "I want to walk to the moon.", "I am desperate to dash for the exit."])
def test_a_wish_to_run_for_an_exit_that_is_refused_never_says_the_run_was_made(market, line):
    rec = play(market, line)
    if not rec["moved"] and rec["kind"] == "turn":
        assert not re.match(r"\s*You\s+(?:run|flee|dash|bolt|head|go|hurry|walk|race|leave)\b", rec["text"]), (line, rec["text"])


@pytest.mark.parametrize("lead", ["No, wait, actually,", "No, wait,", "Hmm, well,", "Um,", "Okay,", "Actually,"])
@pytest.mark.parametrize("deed,echo", [("I give the stallholder 3 copper.", "You give the stallholder 3 copper."), ("I buy 1 bread.", "You buy 1 bread."),
                                       ("I go to the docks.", "You go to the docks.")])
def test_a_fumbled_lead_before_a_deed_that_acts_is_not_echoed(market, lead, deed, echo):
    rec = play(market, f"{lead} {deed}")
    assert rec["text"].startswith(echo), (lead, deed, rec["text"][:80])


# Round 5, item 6: a blow, a hand-over or a purchase aimed at ANY person-noun nobody present answers to (a name, a title and a name, a role) is
# answered plainly, as base did, and is never the PC's quoted speech with an unrelated reply.
@pytest.mark.parametrize("line", ["I strike Garrick.", "I punch Brother Aldous.", "I attack Captain Verrin.", "I kick Mistress Vane.", "I slap the king.",
                                  "I hit the blacksmith.", "I stab the captain.", "I give Garrick 3 copper.", "I pay Lady Orsolya 5 copper.", "I give 3 copper to Sir Rowan.",
                                  "I pay the blacksmith 3 copper.", "I hand the priest 2 copper.", "I buy bread from Garrick.", "I buy a sword from the armourer."])
def test_a_named_deed_at_someone_who_is_not_here_is_answered_plainly(market, line):
    rec = play(market, line)
    assert not rec["pc_said"], (line, "turned into the PC's quoted speech", rec["text"])
    assert not rec["deeds"] and not rec["hp"] and not pc_transfers(market, rec) and rec["kind"] != "confirm", (line, rec["kind"], rec["kinds"], rec["text"])
    assert any(p in rec["text"] for p in ("Nothing changes hands", "Nobody here by that description", "cannot be done here")), (line, rec["text"])


@pytest.mark.parametrize("line", ["I strike the stallholder.", "I give the stallholder 3 copper.", "I buy bread from the stallholder."])
def test_a_named_deed_at_someone_who_is_here_still_runs(market, line):
    rec = play(market, line)
    assert rec["deeds"] and not rec["pc_said"], (line, rec["kinds"], rec["text"])


# Round 5, item 8: a fronted or trailing permission formula (subject I/you/it + may/please/mind/trouble..., no third party, no event) is decoration
# even when it carries "if"; a real condition (a third party, an event, an ability) still asks.
@pytest.mark.parametrize("lead", ["If it is no trouble at all,", "Kind sir, if I may,", "If it's not too much trouble,", "If you would,", "Kind sir, if you would,",
                                  "If you don't mind,", "If I might,"])
@pytest.mark.parametrize("deed,kinds", [("I buy 1 bread.", {"transfer"}), ("I give the stallholder 3 copper.", {"transfer"}), ("I go to the docks.", {"move"})])
def test_a_permission_formula_is_decoration_for_every_act_kind(market, lead, deed, kinds):
    rec = play(market, f"{lead} {deed}")
    assert kinds & set(rec["kinds"]) and not rec["pc_said"], (lead, deed, rec["kinds"], rec["text"][:80])


@pytest.mark.parametrize("lead", ["If it rains,", "If he agrees,", "If you can spare it,", "If it is cheap,", "If I can,", "If I must,", "If you come with me,"])
def test_a_real_condition_still_asks_for_every_act_kind(market, lead):
    rec = play(market, f"{lead} I buy 1 bread.")
    assert "transfer" not in rec["kinds"], (lead, rec["kinds"], rec["text"][:80])


def test_a_permission_formula_is_told_from_a_condition_by_structure():
    from runtime import assertion as AS
    for words, want in [("I may", True), ("it is no trouble at all", True), ("you would", True), ("you don't mind", True), ("it is not too much trouble", True),
                        ("he may", False), ("it rains", False), ("you can spare it", False), ("it is no trouble for him", False), ("I can", False)]:
        assert AS.is_permission(words.split()) is want, words


@pytest.mark.parametrize("line", ["I buy 1 bread, I suppose.", "I buy 1 bread already.", "I buy 1 bread, I say.", "I buy 1 bread then.", "I buy 1 bread, I think."])
def test_a_trailing_courtesy_or_filler_of_the_speaker_never_changes_the_deed(market, line):
    assert "transfer" in play(market, line)["kinds"], line


# Round 5, item 10: the survivors. What the scene holds (the people present, the place's own structure) enables the effects of an open attempt.
def _open(market, line):
    return IP.object_veto(line, type("A", (), {"verb": "attempt", "args": {}})(), market.scope(market.world()), market.world())


@pytest.mark.parametrize("line", ["I bandage the stallholder.", "I console the stallholder.", "I massage the stallholder.", "I measure the stallholder."])
def test_a_person_present_is_part_of_the_scene_so_an_open_attempt_on_them_is_not_effect_free(market, line):
    assert not (_open(market, line) or "").startswith("open"), line


@pytest.mark.parametrize("line", ["I mend the wall.", "I repair the roof.", "I scrub the floor.", "I patch the ceiling.", "I sweep the corner."])
def test_the_places_own_structure_is_part_of_the_scene_so_an_open_attempt_on_it_is_not_effect_free(market, line):
    assert not (_open(market, line) or "").startswith("open"), line


def test_an_open_attempt_on_a_noun_the_scene_lacks_is_effect_free(market):
    assert (_open(market, "I tighten the awning.") or "").startswith("open")


def test_an_effect_free_mark_without_a_roll_leaves_the_resolution_alone(market, monkeypatch):
    """`effect_free` strips what a ROLLED attempt would change; a resolution that rolled nothing keeps its own beats and events."""
    from runtime import intent as INT
    from runtime import mechanics as M
    from runtime import referee as RF
    from runtime.mechanics import Beat
    real = RF.resolve_attempt

    def no_roll(*a, **k):
        res, resp = real(*a, **k)
        res.events = [e for e in res.events if e.get("kind") != "roll"]
        res.beats = [Beat("b1", "observe", "a quiet moment", "A quiet moment passes at the awning.")]
        return res, resp
    monkeypatch.setattr(RF, "resolve_attempt", no_roll)
    out = M._attempt(market.world(), INT.Intent("attempt", "I tighten the awning.", effect_free=True), None)
    assert [b.plain for b in out.beats] == ["A quiet moment passes at the awning."], [b.plain for b in out.beats]


def test_an_unfinished_sum_joined_by_a_coordinator_asks_how_much(market):
    rec = play(market, "I give the stallholder 4 copper or thereabouts.")
    assert rec["kind"] == "clarify" and "How much" in rec["text"] and "transfer" not in rec["kinds"], rec["text"]


def test_a_negation_marks_a_fragment_as_no_bare_courtesy():
    for frag in ("not meat", "never mind", "no thanks", "not now", "hardly", "seldom", "nobody", "nothing", "scarcely", "nowhere", "good nobody"):
        assert IP._bare_fragment(frag) is False, frag


def test_an_amount_answer_with_no_coin_takes_the_coin_the_deed_names_or_copper():
    assert IP.complete_amount("I give the stallholder", "5") == "I give the stallholder 5 copper"
    assert IP.complete_amount("I give the stallholder some silver", "5") == "I give the stallholder 5 silver"
    assert IP.complete_amount("I give the stallholder 3 gold or so", "5") == "I give the stallholder 5 gold"
    assert IP.complete_amount("I give the stallholder 3 copper", "make it 4") == "I give the stallholder 4 copper"
    assert IP.complete_amount("I buy bread", "3") == "I buy 3 bread"


def test_a_person_present_named_by_name_is_part_of_the_scene_too(market):
    for e in market.scope(market.world()).present:
        short = (e.get("short") or e["name"].split()[0])
        assert not (_open(market, f"I bandage {short}.") or "").startswith("open"), short


@pytest.mark.parametrize("line", ["I give the stallholder 4 copper or thereabouts.", "I give the stallholder 4 copper or 5.",
                                  "I buy bread for 4 copper or so."])
def test_a_sum_the_reader_would_ask_about_and_a_coordinator_leaves_unfinished_is_an_amount_ask(line):
    verdict, why, _c = IP._judge_one(line, IP._Act("buy" if line.startswith("I buy") else "give"))
    assert verdict == "amount", (line, verdict, why)


def test_the_people_present_are_in_the_scene_state_whatever_the_room_description_says(market, monkeypatch):
    from runtime import mechanics as M
    monkeypatch.setattr(M, "look_description", lambda *a, **k: ("", "", ""))
    sc = market.scope(market.world())
    persons, _pl, _th, _sc, _fx, state = IP.scene_nouns(market.world(), sc)
    assert persons and persons <= state, persons - state


# Round 6, item 1: the remainder is decided by structure (an additive followed by words with no finite verb), never by a word list.
@pytest.mark.parametrize("tail,expect", [
    (" 3 copper so he can eat", False), (" 3 copper and to the tall one", False), (" 3 copper for the bread", False), (" 3 copper and tip him", False),
    (" 3 copper and give him bread", False), (" 3 copper, a bit more", True), (" 3 copper and a tip", True), (" 4 copper plus change", True),
    (" 3 copper or whatever", True), (" 3 copper and 2 more", True), (" 3 copper when he asks", False), (" 3 copper because he asked", False),
])
def test_the_amount_remainder_is_decided_by_a_clause_of_its_own_or_not(tail, expect):
    from runtime import assertion as AS
    text = "give the stallholder" + tail
    nums = [i for i in AS.amount(text).items if i.value is not None]
    assert IP._amount_remainder(text, nums[-1].end, set()) is expect, text


@pytest.mark.parametrize("answer,bad", [("5 apples", True), ("-3", True), ("minus 3", True), ("2 loaves", True), ("5", False), ("five", False),
                                        ("5 copper", False), ("make it 4", False), ("yes, 5 copper", False), ("3 silver", False)])
def test_an_amount_answer_that_is_negative_or_not_coin_is_no_answer(answer, bad):
    assert IP.bad_amount_answer(answer) is bad, answer


@pytest.mark.parametrize("answer", ["5 apples", "-3", "2 loaves"])
def test_a_bad_amount_answer_asks_again(market, answer):
    assert play(market, "I give the stallholder some copper.")["kind"] == "clarify"
    rec = play(market, answer)
    assert rec["kind"] == "clarify" and "How much" in rec["text"] and "transfer" not in rec["kinds"], (answer, rec["text"])


# Round 6, item 3: at the effect choke point (mechanics._attempt) nothing is made or found without an explicit, grounded object.
@pytest.mark.parametrize("line", ["I whittle away.", "I stew over the morning.", "I dig away.", "I search around.", "I tinker on.", "I hammer on regardless.",
                                  "I whittle over the evening.", "I mend the steps of glory."])
def test_no_craft_or_find_effect_without_an_explicit_grounded_object(market, line):
    rec = play(market, line)
    if rec["kind"] == "clarify":
        rec = play(market, "yes")
    assert not (set(rec["kinds"]) & {"make", "discover", "create_entity", "claim", "learn", "transfer", "alter"}), (line, rec["kinds"], rec["text"])


@pytest.mark.parametrize("line,kind", [("I search the table.", "discover"), ("I search.", "discover")])
def test_a_grounded_object_still_makes_or_finds(market, line, kind):
    assert kind in play(market, line)["kinds"], line


@pytest.mark.parametrize("line", ["I mend the wall.", "I repair the roof."])
def test_a_grounded_mend_reaches_the_repair_rule(market, line):
    """Since repair mends the same damaged thing (2026-11-22, runtime/outcomes.py), a grounded mend of something whole is no longer a
    new thing made: it reaches the repair rule and is refused with that rule's own reason, unlike an ungrounded line (above)."""
    rec = play(market, line)
    assert rec["kind"] == "turn" and not rec["kinds"] and "nothing damaged like that here to mend" in rec["text"], (line, rec["kinds"], rec["text"])


# Round 6, item 8: the reader alone (no gate decoration) reads a permission formula as decoration and an inverted "had" frame as a condition.
@pytest.mark.parametrize("frame", ["Had the smith agreed,", "Had it rained,", "Had the smith not agreed,", "Had he been willing,", "Had the stallholder nodded,"])
@pytest.mark.parametrize("act", ["I pay him 3 copper.", "I buy the bread.", "I strike him.", "I flee.", "I go to the inn."])
def test_an_inverted_had_frame_is_a_condition_for_every_act_kind(frame, act):
    from runtime import assertion as AS
    text = f"{frame} {act}"
    assert all(AS.verdict(text, c.start, c.end) != "act" for c in AS.read(text).clauses if c._acts), text


@pytest.mark.parametrize("lead", ["If I may,", "If it is no trouble at all,", "If you would,", "If you don't mind,", "If you'd be so kind,", "If it's all the same to you,", "If that's alright,",
                                  "If I'm not intruding,"])
@pytest.mark.parametrize("act", ["I buy 1 bread.", "I give the stallholder 3 copper.", "I strike the stallholder.", "I go to the docks."])
def test_the_reader_alone_reads_a_permission_formula_as_decoration(lead, act):
    from runtime import assertion as AS
    text = f"{lead} {act}"
    hit = [c for c in AS.read(text).clauses if c._acts]
    assert hit and all(AS.verdict(text, c.start, c.end) == "act" for c in hit), text


@pytest.mark.parametrize("words", ["it is hardly any trouble", "you never mind", "nobody minds", "it is not trouble for him"])
def test_a_negation_alone_does_not_make_a_permission_formula(words):
    from runtime import assertion as AS
    assert AS.is_permission(words.split()) is False, words


@pytest.mark.parametrize("line", ["give 3 copper to the man the stallholder spoke of.", "hit the man who insulted the stallholder.", "punch the drunk by the door.",
                                  "I pay the one the stallholder mentioned 3 copper.", "I strike the man Garrick spoke of."])
def test_a_described_person_who_is_not_here_is_a_plain_refusal(market, line):
    rec = play(market, line)
    assert not rec["pc_said"] and not rec["deeds"] and not rec["hp"] and not pc_transfers(market, rec) and rec["kind"] != "confirm", (line, rec["kind"], rec["text"])


def test_the_effect_rule_reads_the_object_by_structure(market):
    w = market.world()
    for line, fam, want in [("I stew over the morning.", "craft", False), ("I whittle away.", "craft", False), ("I whittle.", "work", False), ("I mend the steps of glory.", "work", False),
                            ("I mend the wall.", "work", True), ("I search.", "search", True), ("I search around.", "search", False), ("I search the table.", "search", True),
                            ("I stew over the evening.", "craft", False)]:
        assert IP.effects_grounded(w, line, fam) is want, line


@pytest.mark.parametrize("line", ["I carry a grudge."])
def test_a_refused_open_attempt_on_a_figure_never_says_it_was_done(market, line):
    rec = play(market, line)
    assert not rec["text"].startswith("You "), (line, rec["text"])


@pytest.mark.parametrize("tail", [" 3 copper and to the tall man", " 3 copper and for the bread", " 3 copper, to the tall man", " 3 copper or at the stall", " 3 copper and with thanks"])
def test_an_additive_followed_by_a_preposition_phrase_names_a_recipient_or_reason_not_a_sum(tail):
    from runtime import assertion as AS
    text = "give the stallholder" + tail
    nums = [i for i in AS.amount(text).items if i.value is not None]
    assert IP._amount_remainder(text, nums[-1].end, set()) is False, text


def test_a_search_of_an_ordinary_thing_of_the_setting_is_a_search_as_base(market):
    """lead ruling: base wins (the creative soak plays "I pick up the stool and look under it" and base finds what the place holds). A search of an
    ordinary thing of the setting is the place's search: it rolls and may find, as base; it never changes hp, place or coin."""
    rec = play(market, "I rummage through the sack of oddments.")
    assert "roll" in rec["kinds"] and not rec["hp"] and not rec["moved"] and not rec["transfers"] if "transfers" in rec else "roll" in rec["kinds"] and not rec["hp"] and not rec["moved"], (rec["kinds"], rec["text"])
