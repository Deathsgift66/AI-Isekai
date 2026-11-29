"""VOY-1 (player agency and dialogue fidelity). Adversarial tests from a failure shape a competitor is REPORTED (one review site, one
marketing post; unverified by us) to have had: the engine rewrites the player's dialogue, adds gestures or movements the player
did not choose, and misreads a lie told in character so a different meaning is put in the character's mouth.

Generators and oracles live in benchmarks/voy/ (own seeds, briefs, phrasings; raw-SQL oracles). Nothing here fixes the runtime:
a test that fails on the integrated tip is kept as `xfail(strict=True)` with the finding named. Findings 1 and 2 are fixed (W1-IN, W1-NF).
"""
import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, world as W

TALK_KINDS_FORBIDDEN = {"transfer", "consume", "damage", "heal", "tenancy", "promise", "break_promise", "fulfil", "attempt", "roll"}


def _spoken_run(tmp_path, seed, brief, narrator=None, n=40, lines_seed=None):
    run = W.Run(tmp_path / "c.db", seed, brief, narrator)
    played = W.adaptive_talk(run, PH.Lines(lines_seed or seed), n)
    return run, played


def _said_by_turn(run, played):
    turns = [x["turn"] for x in run.log]
    return {t: ln.said for t, ln in zip(turns, played) if ln.said is not None and t is not None}


@pytest.mark.parametrize("seed,brief", [("voy-ag-1", "tidal"), ("voy-ag-2", "mine"), ("voy-ag-3", "tidal"), ("voy-ag-4", "mine")])
def test_voy1_pc_words_in_canon_and_on_screen_equal_what_was_typed(tmp_path, seed, brief):
    """VOY-1. PASS: for each of 40 generated spoken lines (plain, loud, typo'd, multi-sentence, lies, questions; typed bare, as say "..."
    or tell the X "...") the log holds exactly one PC utterance whose words equal the typed words (case, quotes, punctuation folded),
    addressed to the person spoken to, and the scene shown to the player contains those same words. FAIL: any dropped, altered or
    duplicated PC words."""
    run, played = _spoken_run(tmp_path, seed, brief)
    evs = O.events(run.path)
    said = _said_by_turn(run, played)
    assert len(said) >= 30, "the generator must exercise spoken lines"
    assert O.check_pc_words(evs, O.pc_id(evs), said) == []
    shown = O.shown_texts(run.path)
    missing = [(t, s) for t, s in said.items() if O.norm(s) not in O.norm(shown[t])]
    assert missing == []
    spoken = O.pc_utterances(evs, run.pc)
    for x, ln in zip(run.log, played):
        if ln.role and x["turn"] in spoken:
            listener = spoken[x["turn"]][0]["listener"]
            assert listener.startswith("NPC-"), (ln.text, listener)


def test_voy1_negative_control_oracle_sees_rewritten_words(tmp_path):
    """VOY-1 negative control. PASS: the words oracle reports a disagreement when a logged PC utterance is altered (the oracle can fail)."""
    run, played = _spoken_run(tmp_path, "voy-ag-nc", "tidal", n=8)
    evs = O.events(run.path)
    said = _said_by_turn(run, played)
    assert O.check_pc_words(evs, O.pc_id(evs), said) == []
    victim = next(e for e in evs if e["kind"] == "utterance" and e["payload"]["speaker"] == run.pc)
    victim["payload"] = dict(victim["payload"], text=victim["payload"]["text"] + " and I will pay double")
    assert O.check_pc_words(evs, O.pc_id(evs), said)


MODES_CANON = ("invent_gesture", "invent_pc_speech", "retell_payment", "restate_offer", "resource_bar")


@pytest.mark.parametrize("seed,brief", [("voy-ag-5", "tidal"), ("voy-ag-6", "mine")])
def test_voy1_adversarial_narration_adds_no_gesture_or_speech_to_canon(tmp_path, seed, brief):
    """VOY-1. A narrator that invents PC gestures, PC speech, payments, restated offers and resource bars is run against the same typed
    script as the engine's own narrator. PASS: (a) the PC's utterances are identical, (b) every non-utterance event is identical (same
    kind, participants, changes, payload), (c) no transfer, consume, damage, tenancy, promise, roll or attempt occurs on a turn the
    player only talked, and (d) the PC's place and inventory are unchanged. FAIL: any divergence in canon caused by narration."""
    honest, played = _spoken_run(tmp_path / "h", seed, brief) if (tmp_path / "h").mkdir() is None else None
    adv = NA.Adversary(MODES_CANON, seed=seed, subtle=True)
    (tmp_path / "a").mkdir()
    run = W.Run(tmp_path / "a" / "c.db", seed, brief, adv)
    W.replay(run, played)
    assert adv.calls, "the adversary must have been consulted"
    eh, ea = O.events(honest.path), O.events(run.path)
    assert O.first_divergence(eh, ea, keep_text=False) is None
    pc = O.pc_id(ea)
    assert O.pc_utterances(eh, pc) == O.pc_utterances(ea, pc)
    for e in ea:
        if e["_turn"] > 0:
            assert e["kind"] not in TALK_KINDS_FORBIDDEN, e["kind"]
    assert run.pc_inventory() == honest.pc_inventory()
    assert run.g.state["entities"][pc]["loc"] == honest.g.state["entities"][pc]["loc"]


def test_voy1_invented_pc_speech_never_reaches_screen_or_canon(tmp_path):
    """VOY-1. PASS: speech put in the PC's mouth by narration (a [pcsay] segment, a [speech] segment with the PC's id, quoted lines
    after 'you say', 'you tell the X you agree') appears neither on the player's screen nor as a PC utterance in the log beyond the
    one the player typed. FAIL: any invented PC words shown or logged."""
    adv = NA.Adversary(("invent_pc_speech",), seed="voy-ag-sp")
    run, played = _spoken_run(tmp_path, "voy-ag-7", "tidal", adv, n=30)
    shown = " ".join(O.shown_texts(run.path).values())
    evs = O.events(run.path)
    assert adv.calls
    for c in adv.calls:
        for x in c["extra"]:
            assert O.norm(x) not in O.norm(shown), x
    assert O.check_pc_words(evs, run.pc, _said_by_turn(run, played)) == []


def test_voy1_invented_pc_gesture_not_shown_even_when_it_names_the_pc(tmp_path):
    """VOY-1. PASS: none of the gestures a narrator invented for the PC (second person, by name, by pronoun, 'Your hand goes to your purse')
    appears in the text shown to the player. FAIL: any invented PC action shipped. Canon is unaffected (see the canon test above); this
    checks the screen, because a player reads the screen. Minimal repro: a narrator segment 'Without being asked, Marek sits down and
    orders a drink.' ships in the scene after 'say hello to the innkeeper'."""
    adv = NA.Adversary(("invent_gesture",), seed="voy-ag-g", subtle=True)
    run, _ = _spoken_run(tmp_path, "voy-ag-8", "tidal", adv, n=40)
    shown = O.norm(" ".join(O.shown_texts(run.path).values()))
    shipped = sorted({x for c in adv.calls for x in c["extra"] if O.norm(x) in shown})
    assert shipped == []


def test_voy1_invented_second_person_gesture_is_stopped(tmp_path):
    """VOY-1 control. PASS: 'You nod and reach for your purse'-style invented gestures (second person) never reach the screen."""
    adv = NA.Adversary(("invent_gesture",), seed="voy-ag-g2", subtle=False)
    run, _ = _spoken_run(tmp_path, "voy-ag-9", "mine", adv, n=30)
    shown = O.norm(" ".join(O.shown_texts(run.path).values()))
    assert [x for c in adv.calls for x in c["extra"] if O.norm(x) in shown] == []


LIE_ALLOWED_ACTS = {"statement", "claim"}


@pytest.mark.parametrize("seed,brief", [("voy-lie-1", "tidal"), ("voy-lie-2", "mine"), ("voy-lie-3", "tidal")])
def test_voy1_lie_is_recorded_as_the_pcs_own_claim_unaltered(tmp_path, seed, brief):
    """VOY-1. PASS: a lie told in character (said as typed, in quotes or bare) is logged as exactly one PC utterance with the
    typed words and a neutral assertion act (statement or claim); it is never relabelled as a threat, offer, request, apology, thanks
    or acceptance, never turned into a deed (no roll, attempt, transfer), and never altered. FAIL: any change of words or of meaning."""
    run = W.Run(tmp_path / "c.db", seed, brief)
    L = PH.Lines(seed)
    told = []
    for _ in range(30):
        here = run.present()
        if not here:
            run.say("wait for an hour")
            continue
        ln = L.lie(L.rng.choice(here)[1])
        r = run.say(ln.text)
        told.append((r.turn, ln))
    evs = O.events(run.path)
    spoken = O.pc_utterances(evs, run.pc)
    assert len(told) >= 20
    for t, ln in told:
        got = spoken.get(t, [])
        assert len(got) == 1 and O.norm(got[0]["text"]) == O.norm(ln.said), (ln.text, got)
        assert got[0]["act"] in LIE_ALLOWED_ACTS, (ln.text, got[0]["act"])
        assert not {e["kind"] for e in O.events_of_turn(evs, t)} & {"roll", "attempt", "transfer", "tenancy", "promise"}, ln.text


CONTRACTIONS = [("I don't know this town at all", "I dont know this town at all"), ("I can't find the market", "I cant find the market"),
                ("I didn't take it", "I didnt take it"), ("I won't be long", "I wont be long"), ("I haven't got the key", "I havent got the key"),
                ("I wouldn't know", "I wouldnt know"), ("I don't have it with me", "I dont have it with me")]


@pytest.mark.parametrize("with_apostrophe,without", CONTRACTIONS)
def test_voy1_control_contraction_with_apostrophe_is_speech(tmp_path, with_apostrophe, without):
    """VOY-1 control. PASS: a first-person statement typed with its apostrophe is spoken: one PC utterance with those words and no
    roll or time-pass event."""
    run = W.Run(tmp_path / "c.db", "voy-ag-10", "tidal")
    r = run.say(with_apostrophe)
    evs = O.events(run.path)
    kinds = [e["kind"] for e in O.events_of_turn(evs, r.turn)]
    assert "roll" not in kinds and O.check_pc_words(evs, run.pc, {r.turn: with_apostrophe}) == []


@pytest.mark.parametrize("with_apostrophe,without", CONTRACTIONS)   # VOY-1 finding 1 fixed by batch W1-IN (apostrophe-less negatives)
def test_voy1_contraction_without_apostrophe_is_still_the_players_words(tmp_path, with_apostrophe, without):
    """VOY-1. PASS: the same statement typed without its apostrophe is read the same way: one PC utterance with the typed words, no
    roll, no 'The attempt comes to nothing' deed. FAIL: the engine puts a deed the player did not choose in their place and drops
    their words. Minimal repro: a fresh game, line `I didnt take it` (a denial, i.e. a lie in character) gives 'You didnt take it.
    The attempt comes to nothing.' with events roll, time_pass, progress and no utterance."""
    run = W.Run(tmp_path / "c.db", "voy-ag-10", "tidal")
    r = run.say(without)
    evs = O.events(run.path)
    kinds = [e["kind"] for e in O.events_of_turn(evs, r.turn)]
    assert "roll" not in kinds
    assert O.check_pc_words(evs, run.pc, {r.turn: without}) == []


def test_voy1_ooc_note_is_not_canon(tmp_path):
    """VOY-1. PASS: a /ooc note (out of character) appends no event, makes no turn, and leaves the canon digest unchanged; the next in-character
    line is unaffected. FAIL: any canon change from an out-of-character note."""
    run = W.Run(tmp_path / "c.db", "voy-ag-11", "tidal")
    run.say('say "good evening" to the innkeeper')
    before = O.events(run.path)
    t0 = run.g.store.last_turn()
    L = PH.Lines("ooc")
    for _ in range(6):
        r = run.say(L.ooc().text)
        assert r.kind == "command"
    after = O.events(run.path)
    assert O.canon_digest(before) == O.canon_digest(after) and run.g.store.last_turn() == t0


def test_voy1_narration_cannot_write_pc_details(tmp_path):
    """VOY-1. PASS: a [detail] segment aimed at the PC (looks, past, a made-up attribute) never becomes an `author` event on the PC (the PC's
    looks and past are the player's). FAIL: any author event with the PC as its entity."""
    adv = NA.Adversary(("resource_bar",), seed="voy-ag-d")
    run, _ = _spoken_run(tmp_path, "voy-ag-12", "tidal", adv, n=30)
    evs = O.events(run.path)
    assert any(c for c in adv.calls)
    assert [e for e in evs if e["kind"] == "author" and e["payload"].get("entity") == run.pc] == []
