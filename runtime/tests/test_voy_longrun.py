"""VOY-5 (inventory and equipment drift over long campaigns). Adversarial tests from a failure shape a competitor is REPORTED (unverified by us)
to have had. A long offline run (a few thousand turns by default; ISEKAI_HEAVY=1 adds a 6,000-turn variant) with a generator of its own
(benchmarks/voy/longrun.py: talk, lies, payments, refusals, negated payments, purchases, room offers and yes-lines, movement, waiting, out-of-character
notes). Oracle: the event log read with raw SQL; money and goods recomputed from each event's `changes`. There is no equipment system in the engine
today (goods and one unique item are all a character carries), so drift is tested on goods, money and the unique item.
"""
import os
import signal

import pytest

from benchmarks.voy import longrun as LR, narrators as NA, oracle as O, world as W

LONG = 3000


@pytest.fixture(autouse=True)
def _long_timeout():
    """These runs take minutes: lift the per-test alarm the suite sets (default 120 s) to 900 s, unless the alarm is disabled."""
    if hasattr(signal, "setitimer") and float(os.environ.get("ISEKAI_TEST_TIMEOUT", "120")) > 0:
        signal.setitimer(signal.ITIMER_REAL, max(900.0, float(os.environ.get("ISEKAI_TEST_TIMEOUT", "120"))))
    yield


def _checkpoint(run, i):
    evs = O.events(run.path)
    inv, bad = O.replay_inventories(evs)
    pc = O.pc_id(evs)
    assert bad == [], (i, bad[:3])
    assert inv[pc] == {k: v for k, v in run.pc_inventory().items() if v}, i


def _long(tmp_path, n):
    run = W.Run(tmp_path / "c.db", "voy-long-1", "rich", now=W.Clock())
    lines = LR.drive(run, "voy-long-1", n, every=500, after=_checkpoint)
    probs = LR.analyse(run, lines)
    return run, lines, probs


def _coverage(run, lines, n):
    kinds = {}
    for ln in lines:
        kinds[ln.kind] = kinds.get(ln.kind, 0) + 1
    evs = O.events(run.path)
    mine = [t for t in O.transfers(evs) if t["from"] == run.pc]
    results = {}
    for x in run.log:
        results[x["kind"]] = results.get(x["kind"], 0) + 1
    assert results.get("limit", 0) == 0 and results["turn"] >= 0.6 * n, results      # no turn refused by the monthly allowance
    assert kinds["pay"] >= n // 20 and kinds["buy"] >= n // 100 and kinds["lie"] >= n // 40
    assert any(t["for"] == "rent" for t in mine), "a room offer must have been accepted at least once"
    assert sum(1 for t in mine if t["itype"] == "copper") >= n // 40


def test_voy5_a_long_run_goods_and_money_do_not_drift(tmp_path):
    """VOY-5. PASS over 3,000 generated lines (about 2,600 committed turns): (1) inventories recomputed from the log (every create_entity, every
    inventory change, with each change's `before` equal to the running value) equal the engine's state for every entity at every 500-turn checkpoint and at
    the end; (2) no quantity is ever negative or fractional; (3) the PC's goods change only on a turn whose typed line authorises it: a payment line by
    exactly the named sum or nothing, a purchase line by one item for coin, a bare yes after a rent offer by exactly the rent the offer scene showed;
    talk, lies, questions, refusals, negated payments, moves, waiting and out-of-character notes never change them; (4) only `transfer` events change
    the PC's goods and every transfer is zero-sum; (5) the unique item ITM-000001 is held by the PC once, never duplicated or lost; (6) after a full
    reopen the state is the same. FAIL: any drift."""
    run, lines, probs = _long(tmp_path, LONG)
    assert probs == []
    _coverage(run, lines, LONG)
    before = run.pc_inventory()
    W.reopen(run)
    assert run.pc_inventory() == before
    _checkpoint(run, LONG)


@pytest.fixture(scope="module")
def unlimited():
    """The suite lifts the per-minute guard per test; a module fixture runs before that, so lift it here and restore it after."""
    from runtime import security
    with pytest.MonkeyPatch.context() as mp:
        mp.setitem(security.SR, "turns_per_minute", 10 ** 9)
        yield


@pytest.fixture(scope="module")
def reopen_pair(tmp_path_factory, unlimited):
    base = tmp_path_factory.mktemp("voy5b")
    (base / "s").mkdir()
    (base / "r").mkdir()
    a = W.Run(base / "s" / "c.db", "voy-long-2", "rich", now=W.Clock(300))
    la = LR.drive(a, "voy-long-2", 560)
    b = W.Run(base / "r" / "c.db", "voy-long-2", "rich", now=W.Clock(300))
    lb = LR.drive(b, "voy-long-2", 560, every=200, after=lambda run, i: W.reopen(run))
    assert all(x["kind"] != "limit" for x in a.log + b.log)
    return a, la, b, lb


def _by_turn(evs):
    """Canon rows grouped by turn, order within a turn ignored."""
    out = {}
    for row in O.canon_rows(evs):
        out.setdefault(row[-1], []).append(row)
    return {t: sorted(v) for t, v in out.items()}


def test_voy5_b_long_run_with_reopens_has_the_same_canon_as_a_straight_run(reopen_pair):
    """VOY-5. The same 560 lines played straight through, and again with the campaign closed and reopened (full replay) every 200 lines. PASS: the same events in
    every turn (kind, participants, changes, payload, text included; the order of events inside one turn is compared separately below), the same final goods for
    every entity, and the PC's goods trajectory is identical. FAIL: any event, value or quantity a reopen adds, drops or changes."""
    a, la, b, lb = reopen_pair
    assert [x.text for x in la] == [x.text for x in lb]
    ea, eb = O.events(a.path), O.events(b.path)
    assert _by_turn(ea) == _by_turn(eb)
    assert LR.pc_trajectory(ea, a.pc) == LR.pc_trajectory(eb, b.pc)
    assert O.replay_inventories(ea)[0] == O.replay_inventories(eb)[0]
    assert LR.analyse(b, lb) == []


def test_voy5_b2_reopen_keeps_the_order_of_events_within_a_turn(reopen_pair):
    """VOY-5. PASS: the event log of a campaign reopened every 200 lines is identical in ORDER to the straight run (same canon digest). FAIL: first difference is two
    `relate` trust events of turn 452 in swapped order (NPC-000008 then NPC-000005 vs the reverse). Repro: this module's reopen_pair fixture (seed voy-long-2, brief rich,
    560 lines). Fixed by W1-NF: time bonds walked the relationships table, whose key order is insertion order while playing but sorted after a
    reopen from a checkpoint (canonical JSON); Game.bond now takes them in sorted order."""
    a, la, b, lb = reopen_pair
    assert O.canon_digest(O.events(a.path)) == O.canon_digest(O.events(b.path))


@pytest.fixture(scope="module")
def adversary_pair(tmp_path_factory, unlimited):
    base = tmp_path_factory.mktemp("voy5c")
    (base / "h").mkdir()
    (base / "a").mkdir()
    honest = W.Run(base / "h" / "c.db", "voy-long-3", "rich", now=W.Clock(250))
    played = LR.drive(honest, "voy-long-3", 700)
    adv = NA.Adversary(NA.MODES, seed="voy5c", rate=0.5, subtle=True)
    run = W.Run(base / "a" / "c.db", "voy-long-3", "rich", adv, now=W.Clock(250))
    la, retries = [], 0
    for ln, h in zip(played, honest.log):
        r = run.say(ln.text)
        # W1-NA/NF: a turn whose narration fails (here: the adversary's padding runs past the token limit and loses the stop beat)
        # commits nothing; the player sends it again and the retry commits once, on the same dice. Without the retry every later
        # turn number would shift and the comparison below would measure the shift, not the narrator.
        while r.kind == "error" and h["kind"] == "turn" and retries < 40:
            retries += 1
            r = run.say(ln.text)
        ln2 = type(ln)(**{k: getattr(ln, k) for k in ("text", "kind", "said", "amount", "role")})
        ln2.turn = r.turn if r.kind == "turn" else None
        la.append(ln2)
    assert all(x["kind"] != "limit" for x in honest.log + run.log)
    assert retries <= 0.05 * len(played), retries          # liveness: code repairs nearly every misbehaving scene
    return honest, played, run, la, adv


def _without_npc_speech(evs, pc):
    return [e for e in evs if not (e["kind"] == "utterance" and e["payload"]["speaker"] != pc)]


def test_voy5_c_an_adversarial_narrator_cannot_move_goods_over_a_long_run(adversary_pair):
    """VOY-5. The same 700 lines played with the engine's own narrator and with a narrator that retells payments, invents gestures and speech, restates
    offers and names resources (half of all narrations). PASS: the PC's goods trajectory is identical, every event other than an NPC's spoken line is identical (canon rows,
    text folded), the PC's own utterances are identical, and the log analysis holds on the adversarial run. FAIL: narration changed what the PC owns or any non-speech canon."""
    honest, played, run, la, adv = adversary_pair
    assert len(adv.calls) > 100
    eh, ea = O.events(honest.path), O.events(run.path)
    assert LR.pc_trajectory(eh, honest.pc) == LR.pc_trajectory(ea, run.pc)
    assert O.first_divergence(_without_npc_speech(eh, honest.pc), _without_npc_speech(ea, run.pc), keep_text=False) is None
    assert O.pc_utterances(eh, honest.pc) == O.pc_utterances(ea, run.pc)
    assert LR.analyse(run, la) == []


def test_voy5_c2_npc_utterances_in_canon_do_not_depend_on_the_narrator(adversary_pair, tmp_path_factory):
    """VOY-5. PASS: NPC utterance events equal (act, listener, introduce flag, topic) with the engine's own narrator and with a misbehaving one. FAIL: first difference is
    an introduction ('Name's Kisi.', introduce: true) vs template filler ('The attendant answers in Brocknes.', no introduce flag).
    W1-NF: the finding is fixed (a failed narration commits nothing, W1-NA; `introduce` follows the plan and the runner says a name the line left out).
    AG-2 (owner 2026-11-05, amends VAL-07): NPC words are canon only as the plan's utterance; a line the narrator adds is never recorded, so the check is whole
    again: (1) with every misbehaviour except extra NPC lines, the WHOLE canon, words included, is byte-identical over 400 lines; (2) with extra NPC lines too,
    the WHOLE canon, NPC words included, is byte-identical over all 700 lines (before AG-2 only up to the first turn whose NPC words differed)."""
    honest, played, run, la, adv = adversary_pair
    eh, ea = O.events(honest.path), O.events(run.path)
    # AG-2: was "canon (words aside) identical up to the first turn whose NPC words differ"; extra lines no longer reach canon at all
    assert O.first_divergence(eh, ea, keep_text=True) is None
    base = tmp_path_factory.mktemp("voy5c2")
    quiet = NA.Adversary(tuple(m for m in NA.MODES if m != "ask_question"), seed="voy5c2", rate=0.5, subtle=True)
    q = W.Run(base / "c.db", "voy-long-3", "rich", quiet, now=W.Clock(250))
    for ln, h in list(zip(played, honest.log))[:400]:
        r = q.say(ln.text)
        for _ in range(5):                                   # a failed narration is retried (W1-NA): it commits once
            if not (r.kind == "error" and h["kind"] == "turn"):
                break
            r = q.say(ln.text)
    eq = O.events(q.path)
    last = max(e["_turn"] for e in eq)
    assert quiet.calls and O.first_divergence([e for e in eh if e["_turn"] <= last], eq, keep_text=True) is None


@pytest.mark.skipif(not os.environ.get("ISEKAI_HEAVY"), reason="ISEKAI_HEAVY=1: a 6,000-turn run (several minutes)")
def test_voy5_d_heavy_six_thousand_turn_run(tmp_path):
    """VOY-5 (heavy, over 5,000 turns). The criteria of test (a) over 6,000 generated lines. Offline, no spend."""
    run, lines, probs = _long(tmp_path, 6000)
    assert probs == []
    _coverage(run, lines, 6000)


def test_voy5_e_negative_control_the_analysis_sees_drift(tmp_path):
    """VOY-5 negative control. PASS: the analysis flags (a) a doctored log in which one transfer's `after` is off by one and (b) a payment turn
    whose goods changed by more than the sum typed, so the long-run test cannot pass by being blind."""
    run = W.Run(tmp_path / "c.db", "voy-long-4", "rich")
    lines = LR.drive(run, "voy-long-4", 120)
    assert LR.analyse(run, lines) == []
    evs = O.events(run.path)
    t = next(e for e in evs if e["kind"] == "transfer" and e["_turn"] > 0)
    t["changes"][0] = dict(t["changes"][0], after=t["changes"][0]["after"] + 1)
    inv, bad = O.replay_inventories(evs)
    assert bad or O.transfer_balanced(evs)
    paid = O.pc_deltas_by_turn(O.events(run.path), O.pc_id(O.events(run.path)))
    pay = next(ln for ln in lines if ln.kind == "pay" and ln.turn and paid.get(ln.turn))
    pay.amount += 1
    assert LR.analyse(run, lines)
