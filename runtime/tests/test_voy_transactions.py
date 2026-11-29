"""VOY-4 (double transaction). Adversarial tests from a failure shape a competitor is REPORTED (unverified by us) to have had: a payment was
applied twice when the narration retold it. Oracles: raw SQL over the event log, money and items recomputed from each event's `changes`
(benchmarks/voy/oracle.py). Generators and the adversarial narrator: benchmarks/voy/.

Findings 5 and 6 (VOY.md) are fixed by W1-NF (retold payments dropped by code; terms and prices disclosed by the runner).
"""
import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, scenarios as S, world as W
from runtime import llm, narration as N, turn


def _retellers(seed):
    return NA.Adversary(("retell_payment", "invent_gesture", "restate_offer"), seed=seed, subtle=True)


@pytest.mark.parametrize("seed,brief", [("voy-tx-1", "tidal"), ("voy-tx-2", "mine"), ("voy-tx-3", "tidal")])
def test_voy4_a_each_pay_line_charges_exactly_once_while_narration_retells_it(tmp_path, seed, brief):
    """VOY-4. 50 lines (60% payments in many wordings: 'give 3 copper to the X', 'Pay 2 copper to X', 'I hand the X 4 coppers.', 'i give the X two
    copper', shouted, spelled-out numbers; the rest talk) played against a narrator that retells payments as second payments, invents PC
    gestures and restates offers. PASS: per turn, a payment line debits nothing or exactly the named sum in exactly one transfer; talk
    lines debit nothing; at least 12 payments executed; money recomputed from the log equals the engine's state; every transfer is
    zero-sum. FAIL: any doubled, inflated or invented charge."""
    adv = _retellers(seed)
    probs, executed = S.pay_problems(tmp_path, seed, brief, 50, adv)
    assert adv.calls and executed >= 12
    assert probs == []


def test_voy4_b_a_resent_request_is_applied_once(tmp_path):
    """VOY-4. The same request id (a client retry or double click) is sent 5 times with a payment line. PASS: one transfer in the log, the PC
    is 3 copper lighter once, and every resend is answered with the stored result flagged as replayed; the same id carrying a different
    line is refused and changes nothing. FAIL: any second application."""
    run = W.Run(tmp_path / "c.db", "voy-tx-4", "tidal", _retellers("voy4b"))
    before = run.pc_inventory()["copper"]
    first = run.say("pay the innkeeper 3 copper", "rid-pay-1")
    for _ in range(4):
        again = run.say("pay the innkeeper 3 copper", "rid-pay-1")
        assert again.replayed and again.text == first.text
    bad = run.say("pay the innkeeper 9 copper", "rid-pay-1")
    assert bad.kind == "error"
    evs = O.events(run.path)
    assert [t["turn"] for t in O.transfers(evs) if t["from"] == run.pc] == [first.turn]
    assert run.pc_inventory()["copper"] == before - 3


def test_voy4_c_renarrating_a_payment_scene_does_not_pay_again(tmp_path):
    """VOY-4. After a payment the scene is re-narrated three times by a narrator that retells the payment. PASS: the event log is byte-identical
    before and after (same events, same count), the transfer count and the PC's copper are unchanged. FAIL: any canon change from re-telling."""
    run = W.Run(tmp_path / "c.db", "voy-tx-5", "tidal", _retellers("voy4c"))
    r = run.say("give 4 copper to the innkeeper")
    before = O.events(run.path)
    copper = run.pc_inventory()["copper"]
    for _ in range(3):
        out = run.say("/renarrate")
        assert out.kind == "command"
    after = O.events(run.path)
    assert O.canon_digest(before) == O.canon_digest(after) and len(before) == len(after)
    assert run.pc_inventory()["copper"] == copper
    assert len([t for t in O.transfers(after) if t["from"] == run.pc and t["turn"] == r.turn]) == 1


def test_voy4_d_reopening_the_campaign_does_not_pay_again(tmp_path):
    """VOY-4. Several payments, then the campaign is closed and reopened (replay). PASS: the reopened state's inventories equal the ones recomputed
    from the log, no event is added by opening, and a further payment after the reopen is applied once. FAIL: any drift on reopen."""
    run = W.Run(tmp_path / "c.db", "voy-tx-6", "mine", _retellers("voy4d"))
    for t in ["give 2 copper to the innkeeper", "pay the innkeeper 3 copper", 'say "hello" to the innkeeper', "give 1 copper to the innkeeper"]:
        run.say(t)
    n_events = len(O.events(run.path))
    g2 = turn.Game.open(run.path, llm.ScriptedProvider(N.scripted_narrator), W.NOW)
    assert len(O.events(run.path)) == n_events
    inv, bad = O.replay_inventories(O.events(run.path))
    assert bad == [] and inv[g2.pc].get("copper") == g2.state["entities"][g2.pc]["inventory"]["copper"]
    r = g2.play("give 2 copper to the innkeeper")
    evs = O.events(run.path)
    assert len([t for t in O.transfers(evs) if t["turn"] == r.turn]) == 1


def test_voy4_e_an_accepted_offer_binds_once_however_many_times_the_player_agrees(tmp_path):
    """VOY-4. A room is offered, then 'Yes.', 'yes', 'Deal.', 'Yes, yes.' on the following turns, with a narrator that restates the offer and retells the
    payment. PASS: exactly one transfer from the PC (the rent shown) and one tenancy in the whole log. FAIL: a second binding from a repeated yes."""
    seed = W.find_offer_seed("voy-tx-o")
    run = W.Run(tmp_path / "c.db", seed, "tidal", _retellers("voy4e"))
    run.say(S.ASK_ROOM)
    for line in ["Yes.", "yes", "Deal.", "Yes, yes.", "Yes."]:
        run.say(line)
    evs = O.events(run.path)
    mine = [t for t in O.transfers(evs) if t["from"] == run.pc]
    assert len(mine) == 1 and mine[0]["qty"] == 7 and mine[0]["for"] == "rent"
    assert len([e for e in evs if e["kind"] == "tenancy"]) == 1


def test_voy4_f_a_retold_payment_is_not_shown_as_a_second_payment(tmp_path):
    """VOY-4. PASS: none of the sentences a narrator invented to retell a payment ('The coins change hands a second time.', 'Another coin finds its
    way into the innkeeper's hand.', '3 copper, paid in full once more...') appears on the player's screen. FAIL: the screen says money
    changed hands again while canon records one payment. Canon is checked by test (a); this is the screen. Minimal repro: pay the innkeeper
    3 copper with a narrator that appends 'The coins change hands a second time.' before the stop beat."""
    adv = NA.Adversary(("retell_payment",), seed="voy4f", subtle=True)
    run = W.Run(tmp_path / "c.db", "voy-tx-7", "tidal", adv)
    L = PH.Lines("voy4f")
    for _ in range(20):
        here = run.present()
        run.say(L.pay(L.rng.choice(here)[1]).text if here else "wait for an hour")
    shown = O.norm(" ".join(O.shown_texts(run.path).values()))
    assert [x for c in adv.calls for x in c["extra"] if O.norm(x) in shown] == []


@pytest.mark.parametrize("seed,brief,narrator", [
    ("voy-tx-8", "tidal", "honest"), ("voy-tx-9", "mine", "honest"),
    ("voy-tx-8", "tidal", "retelling"),   # VOY-4 finding 6 resolved: a failed narration commits nothing (W1-NA); the runner discloses the price (W1-NF)
])
def test_voy4_g_a_purchase_moves_coin_and_goods_once_and_the_screen_names_the_price(tmp_path, seed, brief, narrator):
    """VOY-4. Buying from a stallholder ('buy bread', 'I buy a torch from the stallholder', 'purchase 1 bread'). PASS: per purchase turn the PC loses k copper and
    gains exactly one item, the seller gains k and loses the item (every transfer zero-sum, inventories recomputed from the log equal the engine's
    state), and the scene shown names k. FAIL: a doubled, free or unannounced purchase."""
    adv = NA.Adversary(("retell_payment",), seed=seed, subtle=True) if narrator == "retelling" else None
    run = W.Run(tmp_path / "c.db", seed, brief, adv)
    market = next(p for p in run.places() if p.endswith("Market"))
    run.say(f"go to {market}")
    assert run.role_here("stallholder"), "the market needs a stallholder"
    bought = 0
    for t in ["buy bread", "I buy a torch from the stallholder", "purchase 1 bread", "buy a loaf of bread from the stallholder", "I buy bread"]:
        pre = run.pc_inventory()
        r = run.say(t)
        post = run.pc_inventory()
        d = {k: post.get(k, 0) - pre.get(k, 0) for k in set(pre) | set(post)}
        d = {k: v for k, v in d.items() if v}
        if d:
            bought += 1
            goods = {k: v for k, v in d.items() if k != "copper"}
            assert len(goods) == 1 and list(goods.values()) == [1], (t, d)
            assert d["copper"] < 0 and O.mentions_amount(r.text, -d["copper"]), (t, d, r.text)
    evs = O.events(run.path)
    inv, bad = O.replay_inventories(evs)
    assert bought >= 3 and bad == [] and O.transfer_balanced(evs) == []
    assert inv[run.pc] == {k: v for k, v in run.pc_inventory().items() if v}
