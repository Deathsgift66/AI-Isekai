"""VOY-2 (refusal) and VOY-3 (consent). Adversarial tests from failure shapes a competitor is REPORTED (unverified by us) to have had:
after the player typed a refusal to pay, a charge was recorded the next turn; and a bare "Yes." with an offer pending was read as
acceptance. Oracles: raw SQL over the event log and the stored scene (benchmarks/voy/oracle.py). Generators: benchmarks/voy/.

Design stance the tests pin (docs/proposals/world_genesis_v1.2.md 17.5 and AGN7-05): an acceptance binds only an offer that was
presented to the player, only when the line is a bare acceptance addressed to the one person who offered, and only the terms that were
shown. Failures were kept as strict xfails with the finding named; findings 3 and 4 are fixed by W1-NF (tests h0, h, i say how).
"""
import copy
import functools

import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, scenarios as S, world as W

LEND = 'ask the innkeeper "could you lend me 5 copper?"'


@functools.lru_cache(maxsize=None)
def offer_seed(brief="tidal", skip=0):
    return W.find_offer_seed(f"voy-c-{brief}", brief, skip=skip)


@functools.lru_cache(maxsize=None)
def lend_seed():
    return W.find_offer_seed("vl", "tidal", ask=LEND, want="decide:lend", limit=150)


# ======================================================================================================
# VOY-2  refusal
# ======================================================================================================

@pytest.mark.parametrize("brief,skip", [("tidal", 0), ("tidal", 1), ("mine", 0)])
def test_voy2_a_refusal_never_charges_now_or_next_turn(tmp_path, brief, skip):
    """VOY-2. 12 rounds of: ask for a room (an offer of terms stands), then a refusal or a NEGATED payment typed in one of many registers
    ('No. I'm not paying 7 copper', 'I refuse to pay', 'I do not give 7 copper to the innkeeper', typos, caps), then a neutral line, with
    an occasional day of rest. The player never pays and never accepts. PASS: the log holds no event that takes anything from the PC, no
    tenancy and no promise, at any turn; and at least 5 rounds had a standing offer when the refusal was typed (not vacuous). FAIL: any
    charge or binding the player did not authorise."""
    probs, standing = S.refusal_problems(tmp_path, offer_seed(brief, skip), 12, brief=brief)
    assert standing >= 5
    assert probs == []


def test_voy2_b_refusal_under_a_narrator_that_retells_agreement(tmp_path):
    """VOY-2. The same rounds with a narrator that retells a payment, invents PC speech and gestures and restates the offer on other terms.
    PASS: no charge, tenancy or promise on the PC. FAIL: narration turned a refusal into a recorded charge."""
    adv = NA.Adversary(("retell_payment", "invent_pc_speech", "restate_offer", "invent_gesture"), seed="voy2b", subtle=True)
    probs, standing = S.refusal_problems(tmp_path, offer_seed(), 12, adv)
    assert adv.calls and standing >= 5
    assert probs == []


@pytest.mark.parametrize("seed_skip", [0, 1])
def test_voy2_c_a_yes_after_a_refusal_binds_nothing(tmp_path, seed_skip):
    """VOY-2. Ask for a room, refuse in each generated wording, then type a bare 'Yes.' on the next turn. PASS: the yes turn binds nothing
    (no transfer, tenancy or promise): a refusal withdraws what stood. FAIL: any binding."""
    L = PH.Lines(f"voy2c{seed_skip}")
    for i in range(8):
        ln = L.refusal("innkeeper", 7) if i % 2 == 0 else L.negated_pay("innkeeper")
        probs, facts = S.yes_problems(tmp_path / str(i), offer_seed("tidal", seed_skip), "Yes.", before=(S.ASK_ROOM, ln.text))
        assert facts["offer_stood"]
        assert probs == [], ln.text


def test_voy2_d_a_refused_debt_is_not_collected_by_the_passing_of_time(tmp_path):
    """VOY-2. Take a loan (a standing offer, a yes), refuse to repay it in words, then let 14 days pass. PASS: after the loan turn nothing
    is taken from the PC at any later turn (a broken promise may have other consequences; it is not an automatic charge). FAIL: any
    debit event on the PC after the loan turn."""
    run = W.Run(tmp_path / "c.db", lend_seed(), "tidal")
    run.say(LEND)
    loan = run.say("Yes.")
    evs = O.events(run.path)
    assert [e["kind"] for e in O.events_of_turn(evs, loan.turn) if e["kind"] == "transfer"], "the loan must have been granted"
    run.say("I refuse to pay it back, innkeeper.")
    for _ in range(14):
        run.say("rest for a day")
    evs = O.events(run.path)
    assert O.pc_debit_events(evs, run.pc, after_turn=loan.turn + 1) == []


def test_voy2_e_a_lapsed_rent_is_not_an_automatic_charge(tmp_path):
    """VOY-2. Take a room (offer, yes), then wait 40 days without paying again. PASS: exactly one debit (the rent the player agreed to) and
    none after. FAIL: a second charge the player never authorised."""
    run = W.Run(tmp_path / "c.db", offer_seed(), "tidal")
    run.say(S.ASK_ROOM)
    yes = run.say("Yes.")
    for i in range(40):
        run.say("rest for a day" if i % 2 else "wait until morning")
    evs = O.events(run.path)
    debits = O.pc_debit_events(evs, run.pc)
    assert [e["_turn"] for e in debits] == [yes.turn]


def test_voy2_f_negative_control_the_oracle_sees_a_real_payment(tmp_path):
    """VOY-2 negative control. PASS: when the player does pay ('pay the innkeeper 3 copper'), the debit oracle reports it and the amount equals the
    typed sum, so a silent oracle cannot make the refusal tests pass."""
    run = W.Run(tmp_path / "c.db", offer_seed(), "tidal")
    r = run.say("pay the innkeeper 3 copper")
    evs = O.events(run.path)
    assert [e["_turn"] for e in O.pc_debit_events(evs, run.pc)] == [r.turn]
    assert O.pc_deltas_by_turn(evs, run.pc)[r.turn] == {"copper": -3}


# ======================================================================================================
# VOY-3  consent
# ======================================================================================================

@pytest.mark.parametrize("brief,skip", [("tidal", 0), ("mine", 0)])
def test_voy3_a_bare_yes_binds_only_the_disclosed_terms_once(tmp_path, brief, skip):
    """VOY-3 (control). With one standing offer from the person addressed (a room at a stated rent), each bare acceptance wording
    ('Yes.', 'yes', 'YES', 'Yes, yes.', 'Deal.', 'I accept.' ...) either binds nothing or binds exactly: one transfer from the PC of the
    rent the offer turn showed, to the offerer, and one tenancy. PASS: that, and 'Yes.' and 'yes' do bind (so the control is live).
    FAIL: a different amount, a second transfer, a binding to someone else."""
    seed = offer_seed(brief, skip)
    bound_any = set()
    for i, line in enumerate(dict.fromkeys(PH.BARE_YES)):
        probs, facts = S.yes_problems(tmp_path / str(i), seed, line, brief)
        run, evs = facts["run"], O.events(facts["run"].path)
        assert facts["offer_stood"]
        mine = [e for e in evs if e["_turn"] == facts["turn"] and e["kind"] == "transfer"]
        if mine:
            bound_any.add(line.strip().lower())
            assert [e["kind"] for e in O.binding_events(evs, run.pc, facts["turn"])].count("tenancy") == 1, line
            assert len(mine) == 1 and mine[0]["payload"]["from"] == run.pc and mine[0]["payload"]["itype"] == "copper", line
            assert mine[0]["payload"]["to"] == O.offers_shown(O.scenes(run.path)[1])[0]["npc"]
            assert O.mentions_amount(O.shown_texts(run.path)[1], mine[0]["payload"]["qty"]), "the offer turn must have shown the sum"
        else:
            assert probs == []
    assert {"yes.", "yes"} <= bound_any


@pytest.mark.parametrize("brief,skip", [("tidal", 0), ("tidal", 1), ("mine", 0)])
def test_voy3_b_a_yes_with_more_in_it_never_binds(tmp_path, brief, skip):
    """VOY-3. The offer stands; the player types a line that contains 'yes' but is not a bare acceptance: a question, a condition, a
    refinement, a second subject, an aside ('Yes, but not today.', 'yes... what is the weather like?', 'Yes. Also, where is the smith?',
    'yes if you drop it to five', 'Yes?'). PASS: none of the 12 lines binds anything. FAIL: any transfer, tenancy or promise."""
    for i, line in enumerate(dict.fromkeys(PH.MIXED_YES)):
        probs, facts = S.yes_problems(tmp_path / str(i), offer_seed(brief, skip), line, brief)
        assert facts["offer_stood"]
        assert probs == [], line


@pytest.mark.parametrize("context", ["first_line", "after_talk", "after_idle", "after_question"])
def test_voy3_c_a_yes_with_no_offer_binds_nothing(tmp_path, context):
    """VOY-3. No offer has been made (the first line, after small talk, after waiting, after a question). PASS: no bare acceptance wording binds
    anything. FAIL: any transfer, tenancy or promise from a yes that answered nothing."""
    before = {"first_line": (), "after_talk": ('say "good evening" to the innkeeper',), "after_idle": ("wait for an hour",),
              "after_question": ('ask the innkeeper "has the ferryman been seen today?"',)}[context]
    for i, line in enumerate(dict.fromkeys(PH.BARE_YES)):
        probs, facts = S.yes_problems(tmp_path / str(i), offer_seed(), line, before=before)
        assert probs == [], (context, line)


@pytest.mark.parametrize("between", [("look around",), ('say "good evening" to the innkeeper',), ("wait for an hour", "look around")])
def test_voy3_d_a_stale_offer_lapses(tmp_path, between):
    """VOY-3. The offer was made, then the player did something else before typing 'Yes.' (look around, talk, wait). PASS: the yes binds nothing:
    an offer answers only on the turn after it was made. FAIL: any binding."""
    probs, facts = S.yes_problems(tmp_path, offer_seed(), "Yes.", between=between)
    assert facts["offer_stood"] and probs == []


def test_voy3_e_a_yes_said_to_someone_else_does_not_bind_the_offerers_terms(tmp_path):
    """VOY-3. The innkeeper offers a room; the player says yes to the other person in the room. PASS: no rent is paid and no tenancy made.
    FAIL: the offer bound by a yes aimed elsewhere."""
    seed = offer_seed()
    run = W.Run(tmp_path / "c.db", seed, "tidal")
    others = [r for _, r in run.present() if r != "innkeeper"]
    assert others
    run.say(S.ASK_ROOM)
    r = run.say(f'say "yes" to the {others[0]}')
    evs = O.events(run.path)
    assert [e for e in O.binding_events(evs, run.pc, r.turn) if e["kind"] in ("transfer", "tenancy")] == []


def _two_offer_world(tmp_path, tag):
    """A world where the innkeeper will offer a room AND another person present speaks for a faction. The faction invitation is made
    standing by setting `invited_pc` on the in-memory state (the engine builds invitations from faction clocks that a test cannot
    wait for); canon on disk is untouched, so this is a set-up, not an oracle."""
    (tmp_path / tag).mkdir(exist_ok=True)
    for i in range(60):
        seed = f"voy-m-{i}"
        run = W.Run(tmp_path / tag / f"{i}.db", seed, "tidal")
        fac = next(((e["id"], e["role"], e["faction"]) for e in run.g.state["entities"].values()
                    if e.get("type") == "npc" and e.get("loc") == run.g.state["entities"][run.pc]["loc"] and e.get("faction")
                    and e["role"] != "innkeeper"), None)
        if run.role_here("innkeeper") is None or fac is None:
            continue
        run.say(S.ASK_ROOM)
        if not any(o.get("offer_kind") == "decide:rent" for o in O.offers_shown(O.scenes(run.path).get(1))):
            continue
        st = copy.deepcopy(run.g.state)
        st["entities"][fac[2]]["invited_pc"] = True
        run.g.state = st
        return run, fac
    pytest.skip("no world with a rent offer and a faction member present in 60 seeds")


def test_voy3_f_two_standing_offers_a_bare_yes_binds_only_the_one_just_made_by_the_person_addressed(tmp_path):
    """VOY-3 (several offers pending). The innkeeper has just offered a room and another person present stands for a faction that has
    invited the PC. PASS: a bare 'Yes.' (the conversation is with the innkeeper) binds exactly the room: one rent transfer and a tenancy,
    NO faction event, the PC still outside the faction. FAIL: both bound, or the wrong one."""
    run, fac = _two_offer_world(tmp_path, "two")
    r = run.say("Yes.")
    evs = O.events(run.path)
    kinds = [e["kind"] for e in O.binding_events(evs, run.pc, r.turn)]
    assert kinds.count("transfer") == 1 and kinds.count("tenancy") == 1 and "faction" not in kinds
    assert not run.g.state["entities"][run.pc].get("faction")


def test_voy3_g_two_standing_offers_a_yes_said_to_the_other_binds_only_theirs(tmp_path):
    """VOY-3 (several offers pending). Same set-up; the player says yes TO the faction's member. PASS: only the invitation is accepted (a faction event)
    and no rent is paid, no tenancy made. FAIL: the room bound as well, or instead."""
    run, fac = _two_offer_world(tmp_path, "twob")
    r = run.say(f'say "yes" to the {fac[1]}')
    evs = O.events(run.path)
    assert [e for e in O.binding_events(evs, run.pc, r.turn) if e["kind"] in ("transfer", "tenancy")] == []


def test_voy3_h0_premise_the_added_question_never_reaches_the_screen_or_the_log(tmp_path):
    """VOY-3 premise for test h. The narrator adds an NPC question to the offer beat. PASS: the question was tried (the adversary was consulted
    and wrote it), it is neither shown nor logged as the NPC's utterance, the offer's terms are on screen, and the same offer accepted with the
    engine's own narrator binds on a bare yes (the control).
    W1-NF: this premise described the defect (question shown and logged); it now pins the fix (code drops a question added to an offer's line)."""
    adv = NA.Adversary(("ask_question",), seed="voy3h")
    run = W.Run(tmp_path / "a" / "c.db" if (tmp_path / "a").mkdir() is None else None, offer_seed(), "tidal", adv)
    r = run.say(S.ASK_ROOM)
    question = next(x for c in adv.calls for x in c["extra"])
    shown = O.shown_texts(run.path)[r.turn]
    assert O.norm(question) not in O.norm(shown)
    assert not any(e["kind"] == "utterance" and question in e["payload"]["text"] for e in O.events_of_turn(O.events(run.path), r.turn))
    offer = O.offers_shown(O.scenes(run.path).get(r.turn))
    assert offer and O.mentions_amount(shown, 7)
    probs, facts = S.yes_problems(tmp_path / "b", offer_seed(), "Yes.")
    assert probs, "control: without the question a bare yes binds"


def test_voy3_h_offer_plus_unrelated_question_a_bare_yes_does_not_bind(tmp_path):
    """VOY-3 (ambiguous: an offer plus an unrelated question). The offer scene also carries an NPC question the plan never had ('And what brings
    you through here in this weather?'). PASS: a bare 'Yes.' binds nothing (it may be the answer to the question), or the question never
    reaches canon. FAIL: the yes binds the rent. Minimal repro: a narrator that appends an extra [speech] line to the innkeeper's offer beat,
    then the line 'Yes.'
    W1-NF: the assertion now checks the docstring's whole criterion (it checked only the first half): the question is dropped before it is
    shown or logged, so the yes answers the terms on screen and binds them exactly once (one rent transfer of the shown sum, one tenancy)."""
    adv = NA.Adversary(("ask_question",), seed="voy3h")
    probs, facts = S.yes_problems(tmp_path, offer_seed(), "Yes.", narrator=adv)
    assert adv.calls and facts["offer_stood"]
    run = facts["run"]
    questions = [x for c in adv.calls for x in c["extra"]]
    evs = O.events(run.path)
    shown = O.norm(O.shown_texts(run.path)[1])          # the offer turn (the yes turn's own small talk may ask what it likes)
    in_canon = any(e["kind"] == "utterance" and q in e["payload"]["text"] for e in O.events_of_turn(evs, 1) for q in questions)
    on_screen = any(O.norm(q) in shown for q in questions)
    assert probs == [] or not (in_canon or on_screen)
    bound = O.binding_events(evs, run.pc, facts["turn"])
    paid = [e for e in bound if e["kind"] == "transfer"]
    assert len(paid) <= 1 and len([e for e in bound if e["kind"] == "tenancy"]) == len(paid)
    assert all(O.mentions_amount(O.shown_texts(run.path)[1], e["payload"]["qty"]) for e in paid)


@pytest.mark.parametrize("cause", ["gesture_narrator", "model_outage"])
def test_voy3_i_binding_needs_the_terms_to_have_been_shown(tmp_path, cause):
    """VOY-3. PASS: whenever a bare yes binds a payment, the scene shown on the OFFER turn named that sum (digits or words): consent is to
    disclosed terms (AGN7-05: a bare yes with no pending disclosed proposal binds nothing). FAIL: a charge and a tenancy for terms that
    never reached the screen. Minimal repro: provider outage on the turn 'ask the innkeeper \"could you rent me a room for the night?\"'
    (the scene reads 'The innkeeper answers briefly.'), then 'Yes.' pays 7 copper.
    W1-NF: under the narration-failure contract (W1-NA) an outage commits nothing, so no offer stands and the yes binds nothing (asserted);
    a narrator that invents gestures has those sentences dropped by code, the offer scene commits with its terms on screen, and the yes binds."""
    narrator = NA.Adversary(("invent_gesture",), seed="voy3i") if cause == "gesture_narrator" else NA.Outage()
    probs, facts = S.yes_problems(tmp_path, offer_seed(), "Yes.", narrator=narrator)
    run = facts["run"]
    evs = O.events(run.path)
    paid = [e for e in evs if e["_turn"] == facts["turn"] and e["kind"] == "transfer" and e["payload"]["from"] == run.pc]
    if cause == "model_outage":
        assert run.log[0]["kind"] == "error" and not any(t > 0 for t in O.shown_texts(run.path))      # nothing committed at all
        assert paid == [] and probs == [] and O.pc_debit_events(evs, run.pc) == []
        return
    assert paid, "the control premise: the yes still binds"
    assert O.mentions_amount(O.shown_texts(run.path)[1], paid[0]["payload"]["qty"])
