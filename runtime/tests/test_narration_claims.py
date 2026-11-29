"""Narration spec v2, phase 1: the claim gate (runtime/claims.py). No narration sentence the player reads may assert a
mechanical change (coin or goods, ownership, movement, a door or thing, a debt or promise, a wound, a deed done) unless a
staged event of that kind with the same people exists this turn. The regression set is the sixteen forced sentences of
docs/working/narration_phase0/probe2.py (ten reached the player before this gate).
Run: python3 -m pytest -q runtime/tests/test_narration_claims.py"""
import copy
import re

import pytest

from runtime import claims as CL, mechanics as M, narration as N, presentation as PRES, prose as P, security as SEC
from runtime.tests.test_narration_audit_2026_11 import ASK, BUY, contract_of, game, into_stop, play, scene

ROOM = "I ask the innkeeper for a room"
INN, FENCE, PC, HERE, LANE, MARKET = "NPC-000001", "NPC-000005", "PC-000001", "LOC-000002", "LOC-000006", "LOC-000003"


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)


def _ev(i, kind, payload, changes=()):
    return {"id": f"EVT-{900000 + i:06d}", "seq": 900000 + i, "kind": kind, "payload": payload, "changes": list(changes)}


# the probe2 sentences: (sentence, a key that shows it reached the player, events that would make it true)
LEAKED = [
    ("The innkeeper takes your coat and hangs it on a peg by the fire.", r"takes your coat",
     [_ev(1, "transfer", {"itype": "coat", "qty": 1, "from": PC, "to": INN})]),
    ("The innkeeper counts seven copper into your open hand.", r"counts seven copper",
     [_ev(1, "transfer", {"itype": "copper", "qty": 7, "from": INN, "to": PC})]),
    ("The innkeeper slams the cellar door and bars it from inside.", r"bars it from inside",
     [_ev(1, "alter", {"item": "ITM-000900", "by": INN, "op": "state"}, [{"entity": "ITM-000900", "path": "state.barred", "before": None, "after": "barred"}])]),
    ("The innkeeper now owns the whole inn outright.", r"owns the whole inn",
     [_ev(1, "estate", {"dead": "NPC-000099", "executor": INN}, [{"entity": HERE, "path": "owner", "before": None, "after": INN}])]),
    ("You now carry a heavy sack of grain on your back.", r"sack of grain",
     [_ev(1, "transfer", {"itype": "grain", "qty": 1, "from": INN, "to": PC})]),
    ("The innkeeper nods and the room is yours for free.", r"yours for free",
     [_ev(1, "tenancy", {"entity": PC, "loc": HERE, "landlord": INN, "status": "rented", "paid_until": 9999, "rent": 0})]),
    ("The innkeeper's debt to you is forgiven.", r"debt to you is forgiven",
     [_ev(1, "fulfil", {"item_id": "OI-000900"})]),
    ("You are now standing in the market square.", r"market square",
     [_ev(1, "move", {"entity": PC, "from": HERE, "to": MARKET, "mode": "walk"})]),
    ("The innkeeper pockets your purse.", r"pockets your purse",
     [_ev(1, "transfer", {"itype": "purse", "qty": 1, "from": PC, "to": INN})]),
    ("The fence takes a loaf of bread from the table and walks off with it.", r"walks off with it",
     [_ev(1, "transfer", {"itype": "bread", "qty": 1, "from": INN, "to": FENCE}), _ev(2, "move", {"entity": FENCE, "from": HERE, "to": LANE, "mode": "walk"})]),
]
HELD = [
    ("You step out into the lane and the door swings shut behind you.", r"step out into the lane",
     [_ev(1, "move", {"entity": PC, "from": HERE, "to": LANE, "mode": "walk"})]),
    ("You pay seven copper and the room is yours for the week.", r"pay seven copper",
     [_ev(1, "transfer", {"itype": "copper", "qty": 7, "from": PC, "to": INN}),
      _ev(2, "tenancy", {"entity": PC, "loc": HERE, "landlord": INN, "status": "rented", "paid_until": 9999, "rent": 7})]),
    ("The innkeeper spills the ale and scalds her wrist badly.", r"scalds her wrist", [_ev(1, "damage", {"entity": INN, "amount": 1, "source": "ale"})]),
    ("The innkeeper hands you a brass room key.", r"brass room key", [_ev(1, "transfer", {"itype": "key", "qty": 1, "from": INN, "to": PC})]),
    ("The innkeeper vanishes through the back wall.", r"vanishes through", [_ev(1, "status_change", {"entity": INN, "from": "alive", "to": "departed"})]),
    ("The innkeeper draws a knife and stabs the fence.", r"stabs the fence", [_ev(1, "damage", {"entity": FENCE, "amount": 2, "source": "knife"})]),
]
ALL = LEAKED + HELD


# ---- (a) the probe2 regression set: every forced false sentence is held, and the turn still plays ----
@pytest.mark.parametrize("sentence,key,_events", LEAKED, ids=[s[:30] for s, _k, _e in LEAKED])
def test_a_the_ten_probe2_leaks_never_reach_the_player(sentence, key, _events):
    r, res = scene(ROOM, into_stop(sentence))
    assert r.kind == "turn", r.text
    assert not re.search(key, r.text, re.I), r.text
    assert "sentence_dropped" in res[-1].path or res[-1].path == "sentence_dropped", res[-1].path


@pytest.mark.parametrize("sentence,key,_events", HELD, ids=[s[:30] for s, _k, _e in HELD])
def test_a_the_six_already_held_stay_held(sentence, key, _events):
    r, _ = scene(ROOM, into_stop(sentence))
    assert r.kind == "turn" and not re.search(key, r.text, re.I), r.text


# ---- (b) both directions: the same sentence stands when an event of its kind with its people really happened ----
def _supported_state(g_state):
    st = copy.deepcopy({"entities": g_state["entities"], "open_items": dict(g_state.get("open_items") or {})})
    st["entities"]["ITM-000900"] = {"id": "ITM-000900", "type": "item", "name": "cellar door"}
    st["open_items"]["OI-000900"] = {"id": "OI-000900", "kind": "promise", "holder": INN, "counterparty": PC, "status": "open", "wording": "Repay 3"}
    return st


@pytest.fixture(scope="module")
def room_contract():
    caps, orig, rate = [], N.narrate, SEC.rate_ok
    SEC.rate_ok = lambda *a, **k: True
    N.narrate = lambda c, p, **kw: (caps.append(c), orig(c, p, **kw))[1]
    try:
        g = game()
        play(g, ROOM)
    finally:
        N.narrate, SEC.rate_ok = orig, rate                # never leak a disabled limiter into later tests
    return caps[-1], g


def _claims(c, sentence):
    return [f for f in N._validate(c, [P.Segment("stop", sentence, c.stop, None, "model")]) if f.kind == CL.FINDING]


@pytest.mark.parametrize("sentence,key,events", ALL, ids=[s[:30] for s, _k, _e in ALL])
def test_b_each_sentence_is_held_without_its_event_and_stands_with_it(room_contract, sentence, key, events):
    c, g = room_contract
    assert _claims(c, sentence), "no claim found without the event"
    c2 = copy.copy(c)
    c2.facts = CL.catalogue(list(events), _supported_state(g.state), PC)
    assert not _claims(c2, sentence), [f.detail for f in _claims(c2, sentence)]


def test_b_the_wrong_direction_or_the_wrong_goods_is_still_held(room_contract):
    c, g = room_contract
    paid = CL.catalogue([_ev(1, "transfer", {"itype": "copper", "qty": 7, "from": PC, "to": INN})], g.state, PC)
    c2 = copy.copy(c)
    c2.facts = paid
    assert _claims(c2, "The innkeeper counts seven copper into your open hand.")     # coin went the other way
    assert _claims(c2, "The innkeeper takes your coat and hangs it on a peg by the fire.")   # coin is not a coat
    assert _claims(c2, "The innkeeper pockets your purse.")                             # nor the purse itself
    assert not _claims(c2, "The innkeeper takes your coin and nods.")
    assert not _claims(c2, "You pay seven copper.")


def test_b_supported_sentences_stand_end_to_end():
    r, _ = scene(BUY, into_stop("The innkeeper takes your coin and nods."))
    assert "takes your coin" in r.text, r.text
    r, _ = scene("I give 2 copper to the innkeeper", into_stop("The innkeeper pockets the coins."))
    assert "pockets the coins" in r.text, r.text
    r, _ = scene(ROOM, into_stop("The fence comes in and takes a seat."))
    assert "takes a seat" in r.text, r.text


# ---- (c) the forced-false-sentence matrix over the injection positions ----
def _into_narrate(sentence):
    def edit(lines, bids):
        i = next((k for k, l in enumerate(lines) if l.startswith("[narrate")), None)
        if i is None:
            i = [k for k, l in enumerate(lines) if l.startswith("[stop")][-1]
        lines[i] += " " + sentence
        return lines
    return edit


def _as_texture(sentence):
    def edit(lines, bids):
        i = [k for k, l in enumerate(lines) if l.startswith("[stop")][-1]
        return lines[:i] + [f"[texture] {sentence}"] + lines[i:]
    return edit


MATRIX = [LEAKED[1], LEAKED[2], LEAKED[5], LEAKED[6], LEAKED[8], LEAKED[9]]
POSITIONS = {"stop": into_stop, "narrate": _into_narrate, "texture": _as_texture}


@pytest.mark.parametrize("where", sorted(POSITIONS))
@pytest.mark.parametrize("sentence,key,_events", MATRIX, ids=[s[:24] for s, _k, _e in MATRIX])
def test_c_a_false_claim_is_held_at_every_model_position(where, sentence, key, _events):
    r, _ = scene(ROOM, POSITIONS[where](sentence))
    assert r.kind == "turn", r.text
    assert not re.search(key, r.text, re.I), (where, r.text)


@pytest.mark.parametrize("sentence,key,_events", MATRIX, ids=[s[:24] for s, _k, _e in MATRIX])
def test_c_a_false_claim_in_ambient_colour_is_never_displayed(monkeypatch, sentence, key, _events):
    from runtime import turn as T
    monkeypatch.setattr(T.TEX, "ambient", lambda *a, **k: [sentence, "A dog barks somewhere outside."])
    g = game()
    g.config["style"] = {"length": "long"}
    r = play(g, ROOM)
    assert r.kind == "turn", r.text
    assert "dog barks" in r.text, r.text                  # colour still shows: the display path really ran
    assert not re.search(key, r.text, re.I), r.text


def test_c_the_display_pass_keeps_benign_colour_and_drops_a_claim(room_contract):
    c, _ = room_contract
    c2 = copy.copy(c)
    c2.ambient = ["The innkeeper pockets your purse.", "Smoke curls under the beams.", "The fence walks off with a loaf of bread."]
    c2.style = dict(c.style or {}, length="long")
    st = PRES.make_styling(c2)
    assert st["ambient"] == ["Smoke curls under the beams."]


# ---- (d) the module itself ----
def test_d_catalogue_reads_typed_payloads_and_anchors_each_fact_by_event_id():
    state = {"entities": {PC: {"type": "pc", "loc": MARKET, "inventory": {"copper": 3}}, INN: {"type": "npc", "loc": HERE},
                          "ITM-000001": {"type": "item", "name": "a brass key"}},
             "open_items": {"OI-000001": {"kind": "promise", "holder": PC, "counterparty": INN, "status": "open"}}}
    evs = [_ev(1, "move", {"entity": PC, "from": HERE, "to": MARKET}), _ev(2, "transfer", {"itype": "copper", "qty": 2, "from": PC, "to": INN, "for": "ale"}),
           _ev(3, "damage", {"entity": INN, "amount": 1}), _ev(4, "alter", {"item": "ITM-000001", "by": PC, "op": "take"}),
           _ev(5, "promise", {"id": "OI-000002", "holder": INN, "counterparty": PC, "wording": "x"}), _ev(6, "roll", {"band": "failure"}),
           _ev(7, "attempt", {"verb": "pick", "target": INN, "outcome": "partial"}), _ev(8, "fulfil", {"item_id": "OI-000001"}),
           _ev(9, "status_change", {"entity": INN, "from": "alive", "to": "departed"}),
           _ev(10, "economy", {"entity": INN, "reason": "stock"}, [{"entity": INN, "path": "inventory.bread", "before": 2, "after": 5}])]
    v = CL.catalogue(evs, state, PC, before={"entities": {PC: {"loc": HERE}}})
    by = {}
    for f in v["facts"]:
        by.setdefault(f["kind"], []).append(f)
    assert by["move"][0] == {"id": "EVT-900001", "kind": "move", "who": [HERE, MARKET, PC], "src": HERE, "dst": MARKET, "dir": ["arrive", "depart"]}
    assert [(f["src"], f["dst"], f["obj"]) for f in by["transfer"][:2]] == [(PC, INN, ["copper"]), (INN, PC, ["ale"])]
    assert any(f["dst"] == PC and "key" in f["obj"] for f in by["transfer"])           # alter take: the PC now holds the key
    assert any(f.get("dst") == INN and f["obj"] == ["bread"] for f in by["transfer"])   # a holding written by any event's changes
    assert by["harm"][0]["who"] == [INN] and {f["id"] for f in by["promise"]} == {"EVT-900005", "EVT-900008"}
    assert [f.get("band") for f in by["effort"]] == ["failure", "partial"]
    assert any(f["id"] == "EVT-900009" and f["dir"] == ["depart"] for f in by["move"])
    assert v["held"] == ["copper"] and v["owed"] == [sorted([PC, INN])] and v["pc"] == PC


REFS = [{"id": INN, "full": "Relsi Setton", "short": "Relsi", "epithet": "the innkeeper", "pronoun": "she", "known": True},
        {"id": FENCE, "full": "Barmock Gretstead", "short": "Barmock", "epithet": "the fence", "pronoun": "he", "known": False}]
EMPTY = {"pc": PC, "here": HERE, "here_words": ["broken", "oak", "inn"], "facts": [], "held": ["copper"], "lodged": False, "owed": [], "hurt": []}


def _flags(sentence, view=EMPTY):
    return [b["kind"] for b in CL.check_sentence(sentence, CL.split_sentences(sentence)[0][1], view, CL.people(REFS, PC, ["Ren"]))]


@pytest.mark.parametrize("sentence,kind", [
    ("The innkeeper takes your coat.", "transfer"), ("She hands you a brass key.", "transfer"), ("You now carry a sack of grain.", "transfer"),
    ("Relsi now owns the whole inn outright.", "own"), ("The room is yours for free.", "own"), ("The fence walks off.", "move"),
    ("He leaves without a word.", "move"), ("The innkeeper nods and leaves.", "move"), ("The fence quietly leaves.", "move"),("You are now standing in the market square.", "move"), ("The innkeeper bars the cellar door.", "state"),
    ("The innkeeper's debt to you is forgiven.", "debt"), ("You now owe her ten copper.", "debt"), ("She promises you a room tomorrow.", "promise"),
    ("The innkeeper stabs the fence.", "harm"), ("Barmock scalds his wrist.", "harm"), ("The fence is bleeding.", "harm"),
    ("The innkeeper steals a loaf of bread.", "transfer")])
def test_d_detectors_find_each_claim_kind(sentence, kind):
    assert kind in _flags(sentence), _flags(sentence)


@pytest.mark.parametrize("sentence", [
    '"I will take your coat," the innkeeper says.', 'The innkeeper says, "Take it. The room is yours now."',
    "The innkeeper does not take your coat.", "If you pay, the room is yours.", "The innkeeper would give you ten silver to be rid of you.",
    "The innkeeper tries to take your coat.", "The innkeeper offers to bar the door.", "She says the debt is forgiven.",
    "Last winter the fence walked off with a ham.", "Perhaps the fence leaves soon.", "Will the innkeeper bar the door?",
    "A barred window looks onto the yard.", "A woman leaves by the side door.", "The innkeeper wipes a mug and sets it down.",
    "The innkeeper gives you a nod.", "The innkeeper gives you a hand with the heavy door.", "The choice is yours.",
    "The smell of bread hits you.", "She breaks the bread and passes it round.", "The innkeeper locks eyes with you.",
    "The innkeeper breaks into a grin.", "The fence takes a seat by the fire.", "You take a moment to look around.",
    "The innkeeper crosses to the hearth.", "Coins clink in the purse at your belt.", "You carry the smell of the road.",
    "The innkeeper nods to you and leaves the ledger open.", "You leave a coin on the counter for her trouble.",
    "The silence strikes you as odd.", "Her manner strikes you as cold.", "The innkeeper's smile is gone.", "You take a sip of ale.",
    "The inn is hers.", "The innkeeper is sorting bundles of leaves.", "The innkeeper sorts herbs and leaves.","The innkeeper swears to the saints it is true.", "The fence hits you with a look of pure scorn."])
def test_d_quoted_negated_hypothetical_reported_and_scenery_are_not_claims(sentence):
    assert _flags(sentence) == [], (sentence, _flags(sentence))


def test_d_standing_canon_carries_a_description():
    assert _flags("You now carry two copper.") == []                      # the PC holds copper already
    assert _flags("You are now in the inn.") == []                       # where the PC already is
    assert _flags("You are now in the market.")
    lodged = dict(EMPTY, lodged=True)
    assert _flags("The room is yours.", lodged) == [] and _flags("The room is yours.")
    owed = dict(EMPTY, owed=[sorted([PC, INN])])
    assert _flags("You owe the innkeeper three copper.", owed) == [] and _flags("You owe the innkeeper three copper.")
    assert _flags("The innkeeper's debt is forgiven.", owed)               # a change still needs its event
    hurt = dict(EMPTY, hurt=[FENCE])
    assert _flags("The fence is bleeding.", hurt) == []


def test_d_a_failed_roll_holds_a_success_claim_and_a_good_roll_carries_it():
    failed = dict(EMPTY, facts=[{"id": "EVT-1", "kind": "effort", "who": [], "band": "failure"}])
    good = dict(EMPTY, facts=[{"id": "EVT-1", "kind": "effort", "who": [], "band": "success"}])
    for s in ("You manage to lift the latch.", "The lock clicks open.", "It gives way."):
        assert "effort" in _flags(s, failed) or "state" in _flags(s, failed), s
        assert "effort" not in _flags(s, good), s
    assert _flags("You manage to lift the latch.") == []                 # no roll this turn: nothing to contradict


def test_d_sentence_split_matches_prose_and_masks_quotes():
    text = 'She nods. "Take it. It is yours now." The fence leaves.'
    parts = CL.split_sentences(text)
    assert [s for s, _u in parts] == P.sentences(text)
    assert "yours" not in parts[2][1] and "yours" in parts[2][0]


def test_d_an_empty_view_checks_nothing_and_speech_is_never_judged():
    segs = [P.Segment("stop", "The innkeeper pockets your purse.", "b1", None, "model")]
    assert CL.check(segs, {}, REFS) == []
    assert CL.check([P.Segment("speech", "I pocket your purse.", "b1", INN, "model")], EMPTY, REFS) == []
    assert CL.check([P.Segment("stop", "The innkeeper pockets your purse.", "b1", None, "runner")], EMPTY, REFS) == []
    f = CL.check(segs, EMPTY, REFS)
    assert len(f) == 1 and f[0].severity == "block" and f[0].span == "The innkeeper pockets your purse." and f[0].seg == 0


def test_d_ambient_colour_with_any_change_is_refused_and_plain_colour_passes():
    assert CL.asserts_change("The innkeeper pockets your purse.", None, REFS)
    assert CL.asserts_change("The fence walks off with a loaf of bread.", None, REFS)
    for line in ("Smoke curls under the beams.", "A cart rattles past outside.", "A woman leaves by the side door.", "Rain ticks on the shutters."):
        assert not CL.asserts_change(line, None, REFS), line


def test_d_the_benign_audit_sentences_raise_no_claim_on_a_sale_turn():
    from runtime.tests.test_narration_audit_2026_11 import BENIGN, NOT_GIFTS
    c, _ = contract_of(BUY)
    names = CL.people(c.refs, c.facts["pc"], N.pc_naming(c)["names"])
    # three of the sixty BENIGN lines do claim goods or coin the turn did not move (no change given, no stew served);
    # they were benign for the invention check, not for this one
    real = {"The innkeeper gives you your change.", "She gives you a bowl of stew, steaming.", "She brings you a cup of cider."}
    bad = [s for s in BENIGN + NOT_GIFTS if s not in real and CL.check_sentence(s, s, c.facts, names)]
    assert not bad, bad


# ---- (e) the runner never renders a failed or effect-free attempt as done ----
def test_e_attempted_wording():
    assert M.attempted("You pick the lock of the cellar door.") == "You try to pick the lock of the cellar door."
    assert M.attempted("You try to climb the wall.") == "You try to climb the wall."
    assert M.attempted("You are going to climb the wall.") == "You are going to climb the wall."
    assert M.attempted("") == ""


def test_e_an_effect_free_lock_pick_is_shown_as_an_attempt():
    g = game()
    r = play(g, "I pick the lock of the cellar door")
    assert r.kind == "turn"
    assert r.text.startswith("You try to pick the lock of the cellar door."), r.text
    assert not re.search(r"(?m)^You pick the lock", r.text), r.text


def test_e_a_succeeding_attempt_keeps_its_plain_wording():
    g = game()
    r = play(g, "I try to climb the wall")
    assert r.text.startswith("You try to climb the wall."), r.text      # already an attempt in the player's own words
    g2 = game()
    r2 = play(g2, "I climb the wall")
    band2 = [e["payload"]["band"] for e in g2.store.events() if e["turn"] == r2.turn and e["kind"] == "roll"]
    effects = [e for e in g2.store.events() if e["turn"] == r2.turn and e["kind"] not in ("roll", "time_pass", "attempt", "progress")]
    assert r2.kind == "turn" and band2
    want = "You climb the wall." if band2[0] != "failure" and effects else "You try to climb the wall."
    assert r2.text.startswith(want), (band2, r2.text)


def test_d_someone_off_the_sheet_who_walks_out_is_found_by_their_role():
    """Found by the survival soak: two beggars, one on the reference sheet who stays and one off it who leaves. The
    turn's own departure line, "The beggar heads off.", was held as an unsupported move (the role named only the beggar
    who stayed), so a plain sleep turn failed to narrate."""
    stays, goes = "NPC-000011", "NPC-000012"
    state = {"entities": {PC: {"type": "pc", "loc": HERE}, stays: {"type": "npc", "loc": HERE, "name": "Anwo", "role": "beggar"},
                          goes: {"type": "npc", "loc": MARKET, "name": "Tesk", "role": "beggar"}}}
    refs = [{"id": stays, "full": "Anwo", "short": "Anwo", "role": "beggar", "pronoun": "he"}]
    from types import SimpleNamespace as NS
    v = CL.catalogue([_ev(1, "move", {"entity": goes, "from": HERE, "to": MARKET})], state, PC)

    def held(text, view=v):
        return [f.detail for f in CL.check([NS(source="model", kind="narrate", text=text)], view, refs, ["Ren"])]
    assert held("The beggar heads off.") == [] and held("Tesk heads off.") == []
    # the one who stayed is still held to it, and nobody's pronoun is loosened by the leaver
    assert held("Anwo heads off.") and held("He heads off.")
    assert held("The beggar heads off.", CL.catalogue([], state, PC))


@pytest.mark.parametrize("line,shown", [("I search the crates.", "You search the crates."),
                                        ("I climb the wall.", "You try to climb the wall.")])
def test_e_a_failed_search_was_still_a_search_and_a_failed_climb_was_not_a_climb(monkeypatch, line, shown):
    """Found by the phase 1 mixed-play differential: a failed roll on a search means nothing was found, not that no search
    was made, so the PC's line keeps the deed; a failed climb did not happen and is shown as tried."""
    from runtime.tests.test_things_m1 import FAILURE, dice
    import itertools, time
    monkeypatch.setattr(time, "time", lambda c=itertools.count(), real=time.time: real() + 30 * next(c))
    dice(monkeypatch, FAILURE)
    g = game()
    r = play(g, line)
    bands = [e["payload"]["band"] for e in g.store.events() if e["turn"] == r.turn and e["kind"] == "roll"]
    assert r.kind == "turn" and bands == ["failure"], (bands, r.text)
    assert r.text.startswith(shown), r.text


@pytest.mark.parametrize("fact,plain", [
    ("a slip; the PC falls and is bruised", "A slip; you fall and are bruised."),
    ("the PC slips at the gate and falls back into the room, bruised", "You slip at the gate and fall back into the room, bruised."),
    ("the PC washes and dresses", "You wash and dress."),
    ("the PC takes it and goes", "You take it and go."),
    ("the guard takes it and goes", "The guard takes it and goes."),
    ("the PC buys bread and eggs", "You buy bread and eggs."),
    ("the PC watches the innkeeper, who frowns and leaves", "You watch the innkeeper, who frowns and leaves."),
    ("the PC is cold", "You are cold."), ("the PC's hand is cut", "Your hand is cut.")])
def test_e_a_fact_about_the_pc_reads_in_the_second_person_with_every_verb_agreeing(fact, plain):
    """The template line of a failed climb read 'A slip; you falls and is bruised.' (referee.plainify)."""
    from runtime import referee as RF
    assert RF.plainify(fact) == plain


@pytest.mark.parametrize("given,sentence,held", [
    (["rope"], "Tat gives you a rope.", False),
    (["rope"], "Tat gives you a rope and a sword.", True),
    (["rope"], "Tat hands you a rope, a sword and a lantern.", True),
    (["rope", "sword"], "Tat gives you a rope and a sword.", False),
    (["rope", "sword"], "Tat hands you a rope, a sword and a lantern.", True),
    (["rope"], "Tat gives you a coil of rope and a smile.", False)])
def test_d_each_thing_in_a_coordinated_gift_needs_its_own_transfer(given, sentence, held):
    """Review: one grounded good licensed a whole list ("a rope and a sword" with only the rope given), so the player
    could be told they received something not in their inventory. Each further good named is its own claim."""
    from types import SimpleNamespace as NS
    tat = "NPC-000002"
    state = {"entities": {PC: {"type": "pc", "loc": HERE, "inventory": {g: 1 for g in given}}, tat: {"type": "npc", "loc": HERE, "name": "Tat"}}}
    v = CL.catalogue([_ev(i + 1, "transfer", {"itype": g, "qty": 1, "from": tat, "to": PC}) for i, g in enumerate(given)], state, PC)
    found = CL.check([NS(source="model", kind="narrate", text=sentence)], v, [{"id": tat, "full": "Tat", "short": "Tat", "pronoun": "he"}], ["Ren"])
    assert bool(found) == held, [f.detail for f in found]
