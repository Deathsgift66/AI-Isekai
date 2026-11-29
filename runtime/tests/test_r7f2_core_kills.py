"""R7-F2: tests that kill the mutants of benchmarks/narration_eval/mutation/core_mutants.py that survived the whole existing suite.

Each test names the mutant it kills (see the catalogue for the edit). Oracles come from the rule files and from the event log, not from
the function under test. Every test passes on the unmutated code and fails on the mutant it names (the mutation run is the proof).
"""
from __future__ import annotations

import copy

import pytest

from runtime import calendar as cal, offscreen as OFF, psychology as PSY
from runtime.tests.test_p40_offscreen import game as p40_game, town
from runtime.tests.test_round6_b_willingness import bond, game as b_game, persona
from runtime.tests.test_round7_behaviour_invariants import lend_state


@pytest.fixture(scope="module")
def g():
    return b_game("r7f2")


# ------------------------------------------------------------------ psychology

def _score(g, kind, item=None, qty=1, **axes):
    st, n = lend_state(g, **axes)
    w = g.world(st)
    w.turn = 5
    return PSY.decide(w, n, kind, item, qty).score


@pytest.mark.parametrize("kind,item,qty", [("lend", None, 5), ("help", None, 1), ("keep_secret", None, 1)])
def test_p01_resentment_lowers_every_score(g, kind, item, qty):
    """Mutant P01 (resentment's sign flipped): a grudge must never be a reason to say yes."""
    calm = _score(g, kind, item, qty, affection=1, trust=1)
    bitter = _score(g, kind, item, qty, affection=1, trust=1, resentment=3)
    assert bitter < calm, (kind, calm, bitter)


@pytest.mark.parametrize("kind,item,qty", [("lend", None, 5), ("help", None, 1)])
def test_p02_fear_of_the_pc_lowers_every_score(g, kind, item, qty):
    """Companion of P01 for the fear axis (P02 is killed elsewhere; this pins the whole sign table)."""
    assert _score(g, kind, item, qty, affection=1, trust=1, fear=3) < _score(g, kind, item, qty, affection=1, trust=1)


def test_p03_a_loan_above_the_lenders_share_costs_the_over_share_rate(g):
    """Mutant P03: the over-share branch never runs, so a loan of nearly everything costs only its proportion. The expected gap is
    computed from rules/psychology.json: cost(amount) is W.cost * over_share_cost_mult above the share, W.cost * amount / have below it."""
    PS, W = PSY.PS, PSY.PS["weights"]
    have = 30                                                          # lend_state gives the lender 30 copper
    big, small = int(have * PS["loan_max_share"]) + 1, 2
    assert big > have * PS["loan_max_share"] and small <= have * PS["loan_max_share"]
    got = _score(g, "lend", None, big, affection=2, trust=2) - _score(g, "lend", None, small, affection=2, trust=2)
    want = -(abs(W["cost"]) * PS["over_share_cost_mult"] - abs(W["cost"]) * small / have)
    assert PS["over_share_cost_mult"] > 1, "the rule file makes an over-share loan dearer: the test is meaningful"
    assert got == pytest.approx(W["cost"] * (PS["over_share_cost_mult"] - small / have), abs=2e-3)      # scores are rounded to 3 places
    assert got < 0 and want < 0


def test_p08_an_npc_will_not_sell_what_its_trade_does_not_stock(g):
    """Mutant P08: `item not in sells` dropped, so anything with a name is sold."""
    st, n = lend_state(g, affection=3, trust=3)
    st["entities"][g.pc] = dict(st["entities"][g.pc], inventory={**st["entities"][g.pc].get("inventory", {}), "copper": 500})
    w = g.world(st)
    w.turn = 5
    d = PSY.decide(w, n, "sell", "moonstone", 1)
    assert d.choice == "decline" and "does not sell" in d.say and not d.events
    assert PSY.decide(w, n, "sell", "ale", 1).choice in ("accept", "condition", "decline")      # the control: stocked goods are weighed, not refused out of hand
    assert "does not sell" not in PSY.decide(w, n, "sell", "ale", 1).say


# ------------------------------------------------------------------ offscreen

def _town_state(seed):
    g = p40_game(seed)
    here = town(g)
    folk = OFF.townsfolk(g.state, g.region, here)
    return g, here, folk, cal.day(g.state["clock"])


def _agenda_events(g, st, here, d0, d1):
    props, _ = OFF.advance(st, g.region, here, d0, d1, g.seed)
    return [p for p in props if p.get("kind") == "agenda"]


def test_o01_an_agenda_older_than_the_abandon_limit_is_dropped():
    """Mutant O01: the age limit never fires, so a plan is pursued for ever."""
    from runtime.offscreen import AG
    g, here, folk, d0 = _town_state("p40a")
    a, b = folk[0], folk[1]
    st = copy.deepcopy(g.state)
    st["entities"][a]["agenda"] = {"kind": "feud", "since": d0 - AG["abandon_after_days"] - 5, "target": b, "steps": 1}
    st["entities"][a]["partner"] = None
    evs = _agenda_events(g, st, here, d0, d0 + 1)
    mine = [e for e in evs if e["payload"]["entity"] == a]
    assert mine and mine[0]["payload"]["step"] == "abandon", [e["payload"] for e in mine]
    # control: the same plan, recent, is not abandoned
    st["entities"][a]["agenda"] = dict(st["entities"][a]["agenda"], since=d0 - 5)
    mine = [e for e in _agenda_events(g, st, here, d0, d0 + 1) if e["payload"]["entity"] == a]
    assert not any(e["payload"]["step"] == "abandon" for e in mine)


def test_o03_a_jailed_person_pursues_no_plan_until_released():
    """Mutant O03: `jailed_until` ignored, so someone in a cell keeps courting."""
    g, here, folk, d0 = _town_state("p40b")
    a, b = folk[0], folk[1]
    st = copy.deepcopy(g.state)
    for k in (a, b):
        st["entities"][k]["partner"] = None
    st["entities"][a]["agenda"] = {"kind": "feud", "since": d0, "target": b, "steps": 0}
    st["entities"][b]["agenda"] = None
    st["entities"][a]["jailed_until"] = (d0 + 30) * cal.MIN_PER_DAY
    locked = [e for e in _agenda_events(g, st, here, d0, d0 + 10) if e["payload"]["entity"] == a]
    assert locked == [], "a jailed person acts on no agenda"
    st["entities"][a]["jailed_until"] = 0
    free = [e for e in _agenda_events(g, st, here, d0, d0 + 10) if e["payload"]["entity"] == a]
    assert free, "negative control: the same person, free, pursues the feud"


def test_o04_children_and_the_gravely_ill_pursue_no_plans():
    """Mutant O04: the child and bedridden/dying exclusion dropped."""
    g, here, folk, d0 = _town_state("p40c")
    a, b = folk[0], folk[1]
    base = copy.deepcopy(g.state)
    for k in (a, b):
        base["entities"][k]["partner"] = None
    base["entities"][a]["agenda"] = {"kind": "feud", "since": d0, "target": b, "steps": 0}
    base["entities"][b]["agenda"] = None
    st = copy.deepcopy(base)
    st["entities"][a]["illness"] = {"name": "a wasting fever", "remedy": None, "onset": d0 - 3, "stage": "bedridden", "treated_until": None}
    assert [e for e in _agenda_events(g, st, here, d0, d0 + 1) if e["payload"]["entity"] == a] == []
    free = [e for e in _agenda_events(g, copy.deepcopy(base), here, d0, d0 + 1) if e["payload"]["entity"] == a]
    assert free, "negative control: the same person, well, pursues the feud"


def _non_seller_with_agenda(seed, agenda, copper):
    g, here, folk, d0 = _town_state(seed)
    k = next(x for x in folk if not OFF._sells(g.state["entities"][x].get("role")) and g.state["entities"][x].get("role") not in (None, "child"))
    st = copy.deepcopy(g.state)
    st["entities"][k]["agenda"] = dict(agenda, since=d0)
    st["entities"][k]["inventory"] = {"copper": copper}
    st["entities"][k]["partner"] = None
    return g, here, d0, k, st


def test_o05_a_completed_purchase_costs_the_coin():
    """Mutant O05: the saved-for purchase completes but the coin is not taken (coin is minted). The oracle is arithmetic on the proposals:
    a person with no trade of their own who completes a plan costing 40 from 100 copper ends the span with 60."""
    g, here, d0, k, st = _non_seller_with_agenda("p40a", {"kind": "save_for", "thing": "a better lock", "cost": 40}, 100)
    props, _ = OFF.advance(st, g.region, here, d0, d0 + 1, g.seed)
    ag = [p for p in props if p.get("kind") == "agenda" and p["payload"]["entity"] == k]
    assert ag and ag[0]["payload"]["step"] == "complete", [p["payload"] for p in ag]
    eco = [p for p in props if p.get("kind") == "economy" and p["payload"]["entity"] == k]
    assert eco, "a person whose coin changed gets an economy summary"
    final = [c for c in eco[0]["changes"] if c["path"] == "inventory.copper"][0]["after"]
    assert final == 60, final


def test_o07_news_about_two_people_clears_the_bar_that_news_about_one_does_not():
    """Mutant O07: the audience factor (x2 when there is a target) is dropped. Oracle from rules/agendas.json: a feud has salience 1
    and the bar is 1.5, so one person's feud is not news and a feud between two is."""
    from runtime.offscreen import AG
    g, here, folk, d0 = _town_state("p40a")
    nw = AG["news"]
    assert nw["salience"]["feud"] * 1 < nw["news_at"] <= nw["salience"]["feud"] * 2, "the rule file puts the bar between one and two"
    a, b = folk[0], folk[1]
    at = d0 * cal.MIN_PER_DAY
    assert OFF.newsworthy(g.state, "feud", a, None, at) is False
    assert OFF.newsworthy(g.state, "feud", a, b, at) is True


def test_o09_news_names_the_living_people_who_were_there():
    """Mutant O09: the news draft carries no witnesses. A first quarrel between two people is news, and both are its witnesses."""
    g, here, d0, a, st = _non_seller_with_agenda("p40b", {"kind": "feud", "target": None, "steps": 0}, 5)
    b = next(x for x in OFF.townsfolk(st, g.region, here) if x != a)
    st["entities"][a]["agenda"]["target"] = b
    st["entities"][b]["agenda"] = None
    st["entities"][b]["partner"] = None
    seen = []
    for days in (3, 8, 15):                                           # the quarrel is drawn by daily chance: take the first span that has it
        _, news = OFF.advance(st, g.region, here, d0, d0 + days, g.seed)
        seen = [n for n in news if n["deed"] == "quarrel" and n["about"] == a]
        if seen:
            break
    assert seen, "no quarrel was drafted: the path under test was not reached"
    assert set(seen[0]["witnesses"]) == {a, b}


def test_o06_an_agenda_that_needs_coin_does_not_complete_without_it():
    """Mutant O06 companion (already killed elsewhere): the same plan with 10 copper does not complete and spends nothing."""
    g, here, d0, k, st = _non_seller_with_agenda("p40a", {"kind": "save_for", "thing": "a better lock", "cost": 40}, 10)
    props, _ = OFF.advance(st, g.region, here, d0, d0 + 1, g.seed)
    assert not [p for p in props if p.get("kind") == "agenda" and p["payload"]["entity"] == k and p["payload"]["step"] == "complete"]
    assert not [p for p in props if p.get("kind") == "economy" and p["payload"]["entity"] == k]


# ------------------------------------------------------------------ the authorisation ledger (A06, A10, A11)

PC = "PC-000001"


def _ev(kind, payload, i=1, changes=(), parts=()):
    return {"id": f"EVT-{i:06d}", "seq": i, "kind": kind, "payload": payload, "participants": [{"id": a, "role": r} for a, r in parts],
            "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes]}


@pytest.mark.parametrize("kind,payload", [("move", {"entity": PC}), ("promise", {"holder": PC}), ("transfer", {"from": PC, "to": "NPC-000001"}),
                                          ("transfer", {"from": "NPC-000001", "to": PC}), ("relate", {"a": "NPC-000001", "b": PC})])
def test_a06_an_event_that_names_the_pc_in_its_payload_touches_the_pc(kind, payload):
    """Mutant A06: the payload fields (entity, holder, from, to, b) no longer count, so an event with no `changes` entry for the PC
    (a promise, a move recorded without changes) escapes the ledger. The negative control is the same event about someone else."""
    from runtime import agency as AGN
    assert AGN.touches_pc(_ev(kind, payload), PC) is True
    other = {k: ("NPC-000009" if v == PC else v) for k, v in payload.items()}
    assert AGN.touches_pc(_ev(kind, other), PC) is False


def test_a10_an_accepted_offer_authorises_only_the_kinds_that_offer_allows():
    """Mutant A10: `k in okinds` dropped, so accepting an errand also authorises a payment from the PC. The allowed kinds come from
    rules/agency.json (an errand allows a promise only)."""
    from runtime import agency as AGN
    assert AGN.LG["offer"]["errand"] == ["promise"]
    ctx = {"verb": "talk", "offer": {"id": "OFR-1", "kind": "errand"}, "source": "action"}
    promise = _ev("promise", {"holder": PC, "counterparty": "NPC-000001"}, 1)
    pay = _ev("transfer", {"itype": "copper", "qty": 1, "from": PC, "to": "NPC-000001"}, 2,
              changes=[(PC, "inventory.copper", "inc", 5, 4)])
    rows = {r.event_id: r for r in AGN.ledger([promise, pay], PC, ctx)}
    assert rows[promise["id"]].authoriser == "offer" and rows[promise["id"]].ref == "OFR-1"
    assert rows[pay["id"]].authoriser is None, "the errand does not authorise a payment"
    assert [r.event_id for r in AGN.violations(list(rows.values()))] == [pay["id"]]


def test_a11_talk_authorises_the_pcs_telling_only_when_the_reading_asserts():
    """Mutant A11: the `asserts` condition dropped, so any talk may carry the PC telling a claim to someone. `tell` is authorised by
    talk only as `talk:assert` (the player put the content forward as true)."""
    from runtime import agency as AGN
    tell = _ev("tell", {"speaker": PC, "listener": "NPC-000001", "claim_id": "CLM-000001", "stance_asserted": "true"}, 1)
    quiet = AGN.ledger([tell], PC, {"verb": "talk", "source": "action", "asserts": False})
    assert quiet[0].authoriser is None
    loud = AGN.ledger([tell], PC, {"verb": "talk", "source": "action", "asserts": True})
    assert loud[0].authoriser == "intent" and loud[0].ref == "talk:assert"


# ------------------------------------------------------------------ interpret: authority and canon gating (N07, N08, N11)

def _interp(text, acts=(), claims=(), authorised=(), said=None):
    from runtime.contracts import Interpretation
    return Interpretation(text=text, speaker="PC-000001", acts=list(acts), claims=list(claims), authorised=list(authorised), said=said)


@pytest.mark.parametrize("act", ["threaten", "insult", "command"])
@pytest.mark.parametrize("force,expected", [("reported", "report"), ("hypothetical", "hypothesise")])
def test_n07_reported_or_hypothetical_hostility_is_not_the_act_itself(act, force, expected):
    """Mutant N07: the force test is off, so "he said he would kill you" is read as a threat. The effective act is `report` or
    `hypothesise`, never the surface act, and canon never records it as a relational act."""
    from runtime import interpret as IP
    from runtime.contracts import ActReading
    a = ActReading(act, force=force)
    assert IP.effective_act(a) == expected
    it = _interp("he said he would hurt you", acts=[a])
    assert IP.p_act(it) not in ("threat", "insult") and IP.canon_act(it) in ("statement", "question")
    assert IP.effective_act(ActReading(act, force="literal")) == act                # negative control: said literally, it is the act


def test_n08_an_authorised_action_aimed_at_a_non_candidate_is_demoted_to_a_plan():
    """Mutant N08: the target check is dropped, so an id the provider invented can be the target of an adjudicated action."""
    from runtime import interpret as IP
    from runtime.contracts import Action, Candidates
    c = Candidates(speaker="PC-000001", present=["NPC-000001"], partner=None, known=["NPC-000001"])
    bad = _interp("give him a coin", authorised=[Action("give", {"target": "NPC-999999", "item": "copper"}, "give him a coin", "explicit", 1.0)])
    out = IP.validate(bad, c)
    assert out.authorised == [] and any("target not a candidate" in n for n in out.notes)
    assert out.implied and "target" not in out.implied[0].args and out.implied[0].basis == "plan"
    good = IP.validate(_interp("give him a coin", authorised=[Action("give", {"target": "NPC-000001", "item": "copper"}, "give him a coin", "explicit", 1.0)]), c)
    assert len(good.authorised) == 1                                                   # negative control: a real candidate stays authorised


def test_n11_a_hypothetical_or_ironic_assertion_is_not_asserted():
    """Mutant N11: `asserts` ignores the force of the primary act, so "if the smith stole it..." puts the claim forward as true."""
    from runtime import interpret as IP
    from runtime.contracts import ActReading, Claim
    claim = Claim("the smith stole it", mode="assert")
    for force in ("hypothetical", "ironic", "reported"):
        assert IP.asserts(_interp("x", acts=[ActReading("statement", force=force)], claims=[claim])) is False, force
    assert IP.asserts(_interp("x", acts=[ActReading("statement", force="literal")], claims=[claim])) is True
    assert IP.asserts(_interp("x", acts=[ActReading("statement", force="literal")], claims=[Claim("c", mode="question")])) is False


# ------------------------------------------------------------------ contracts validation (C01-C03)

def test_c01_c03_a_memory_query_refuses_an_unknown_route_polarity_or_subject():
    """Mutants C01, C02, C03: the three enum checks of `MemoryQuery.__post_init__` are each dropped."""
    from runtime.contracts import MemoryQuery, POLARITY, ROUTES, SUBJECTS
    for r in ROUTES:
        assert MemoryQuery(route=r).route == r
    for p in POLARITY:
        assert MemoryQuery(polarity=p).polarity == p
    for s in SUBJECTS:
        assert MemoryQuery(roles={s: "giver"}).roles == {s: "giver"}
    for kw in ({"route": "gossip"}, {"polarity": "maybe"}, {"roles": {"alien": "giver"}}):
        with pytest.raises(ValueError):
            MemoryQuery(**kw)


def test_c04_c07_memory_answers_and_vague_queries():
    """Mutants C04 (a MemoryAnswer with an unknown act is built) and C07 (`vague` is always False)."""
    from runtime.contracts import MEMORY_ACTS, MemoryAnswer, MemoryQuery
    for a in MEMORY_ACTS:
        kw = {"event_seq": 3} if a in ("remembers", "recalls_now") else {"claim_id": "CLM-000001"} if a == "heard" else {}
        assert MemoryAnswer(a, **kw).act == a
    with pytest.raises(ValueError):
        MemoryAnswer("gossips")
    assert MemoryQuery().vague is True and MemoryQuery(route="told", polarity="asserted", first=True).vague is True        # no moment named
    for kw in ({"event_id": 4}, {"claim_id": "CLM-000001"}, {"classes": ("gift",)}, {"entities": {"receiver": "NPC-000001"}}, {"goods": ("bread",)}, {"amount": 5}):
        assert MemoryQuery(**kw).vague is False, kw


def test_c09_a_claim_with_an_unknown_mode_is_dropped_by_validation():
    """Mutant C09: `validate` no longer filters claims by CLAIM_MODE."""
    from runtime import interpret as IP
    from runtime.contracts import CLAIM_MODE, Candidates, Claim
    c = Candidates(speaker=PC, present=[], partner=None, known=[])
    it = IP.validate(_interp("x", claims=[Claim("a", mode="assert"), Claim("b", mode="rumour has it"), Claim("c", mode="question")]), c)
    assert [x.content for x in it.claims] == ["a", "c"] and all(x.mode in CLAIM_MODE for x in it.claims)


def test_i03_a_belief_is_only_ever_closed_in_the_event_that_gives_its_holder_a_new_one():
    """Mutant I03 (`or b["valid_to"] == ev["t_start"]` dropped from the incremental belief update) is EQUIVALENT under the current projector:
    project._set_belief closes an open belief only of the holder it is recording a new belief for, so the holder is re-indexed through
    `source_event == seq` anyway. This test states the invariant that makes it equivalent, so that a future handler that closes beliefs
    some other way fails here (and makes the clause load-bearing) instead of silently diverging rebuild from incremental."""
    from runtime import project
    from runtime.tests import r7_f2_play as P
    from runtime.tests.fixtures import stream
    res = stream.campaign("r7f2b")
    streams = [stream.extend(res, 300, "r7f2b")[0]]
    g = P.game("r7f2b")
    P.adaptive(g, "r7f2b", 120)
    streams.append(g.store.events())
    closings = 0
    for events in streams:
        state = project.empty_state()
        for e in events:
            was_open = {(b["holder_id"], b["claim_id"], b["valid_from"]) for b in state["beliefs"] if b["valid_to"] is None}
            state = project.apply(state, e)
            now_open = {(b["holder_id"], b["claim_id"], b["valid_from"]) for b in state["beliefs"] if b["valid_to"] is None}
            closed_holders = {h for h, c, f in was_open - now_open}
            gained = {b["holder_id"] for b in state["beliefs"] if b["source_event"] == e["seq"]}
            closings += len(closed_holders)
            assert closed_holders <= gained, (e["id"], closed_holders - gained)
    assert closings >= 1, "a belief was closed in the streams: the invariant was exercised"


# ------------------------------------------------------------------ index (I05, I06)

def test_i06_every_explicit_cause_of_an_event_is_an_edge_in_the_index():
    """Mutant I06: cause edges are never written. The expectation is read off the log: each code in an event's `causes` names an earlier
    event (state["events"] carries each event's code), and the index must hold that edge."""
    from runtime.tests import r7_f2_play as P
    g = P.game("r7f2i")
    P.adaptive(g, "r7f2i", 40)
    code_seq = {e["code"]: e["seq"] for e in g.state["events"]}
    expect = {(e["seq"], code_seq[c]) for e in g.store.events() for c in e.get("causes", []) if c in code_seq and code_seq[c] != e["seq"]}
    assert len(expect) >= 3, "the played turns produced caused events: the path under test was reached"
    have = {(a, b) for a, b in g.memory.db.execute("SELECT effect, cause FROM cause")}
    assert expect <= have, sorted(expect - have)[:3]


def test_i05_the_checksums_see_a_changed_row():
    """Mutant I05: `checksums` hashes nothing, so two different indexes compare equal (every rebuild == incremental test passes vacuously)."""
    from runtime import index as I
    from runtime.tests import r7_f2_play as P
    g = P.game("r7f2c")
    P.adaptive(g, "r7f2c", 15)
    a = I.checksums(g.memory.db)
    g.memory.db.execute("UPDATE event SET salience = salience + 1 WHERE seq = (SELECT max(seq) FROM event)")
    b = I.checksums(g.memory.db)
    assert a["event"] != b["event"] and all(a[t] == b[t] for t in a if t != "event")
    fresh = I.open_db()
    I.rebuild(fresh, g.state, g.store.events())
    assert I.checksums(fresh) != b, "the corrupted index no longer equals a rebuild"


# ------------------------------------------------------------------ the replay semantics gate (G05, G04)

def _apply_payment(g, st, stamped):
    """The PC pays an NPC 1 copper `for` bread, as an event with or without the semantics stamp, through project.apply (the replay path)."""
    from runtime import project
    k = next(e["id"] for e in st["entities"].values() if e.get("type") == "npc")
    pc_c, k_c = st["entities"][g.pc]["inventory"].get("copper", 0), st["entities"][k].get("inventory", {}).get("copper", 0)
    seq = st["seq"] + 1
    e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 1, "t_start": st["clock"], "t_end": st["clock"], "kind": "transfer",
         "participants": [{"id": g.pc, "role": "actor"}, {"id": k, "role": "target"}],
         "changes": [{"entity": g.pc, "path": "inventory.copper", "op": "inc", "before": pc_c, "after": pc_c - 1},
                     {"entity": k, "path": "inventory.copper", "op": "inc", "before": k_c, "after": k_c + 1}],
         "visibility": "local", "location_id": st["entities"][g.pc]["loc"], "salience": 1, "summary": "PC pays for bread", "recorded_at": "2026-11-04T00:00:00Z",
         "rules_version": project.rules_version(), "payload": {"itype": "copper", "qty": 1, "from": g.pc, "to": k, "for": "bread"}}
    if stamped:
        e["semantics"] = project.SEMANTICS
    return project.apply(st, e), k


def test_g05_a_payment_recorded_before_the_experience_fix_still_replays_as_a_gift():
    """Mutant G05: the EXPERIENCE_SEMANTICS stamp is ignored, so an event recorded before the fix replays under the new rule. Events
    carrying the stamp: a payment for goods is not a gift. Events without it (recorded before): replayed as they were played, a gift."""
    g = b_game("r7f2g")
    st = copy.deepcopy(g.state)
    new, k = _apply_payment(g, st, stamped=True)
    old, _ = _apply_payment(g, st, stamped=False)
    n_new = new.get("experience", {}).get(k, {}).get("gifts_from_pc", {}).get("n", 0)
    n_old = old.get("experience", {}).get(k, {}).get("gifts_from_pc", {}).get("n", 0)
    assert (n_new, n_old) == (0, 1), (n_new, n_old)


# ------------------------------------------------------------------ recall: what a person does not recall of the PC (master catalogue M03e)

def test_m03e_an_npcs_own_small_talk_and_the_live_conversation_are_not_what_it_recalls():
    """Mutant M03e: the fresh-conversation / own-line filter is off. A person's own small talk is not a memory of the PC, and what was
    said in the last `conversation_minutes` is the plan's `recent`, not recall; but the same person's own apology is kept (PIPE-04)."""
    import json
    from pathlib import Path
    from runtime import recall as RCL
    from runtime.tests.test_round6_a_answers import Stager, go_to, mk, role
    conv = json.loads((Path(__file__).resolve().parents[2] / "rules" / "recall.json").read_text())["conversation_minutes"]
    g = mk("r7f2e")
    k = role(g, "stallholder")
    go_to(g, k)
    loc = g.state["entities"][k]["loc"]
    st = Stager(g)
    long_ago = 5                                                          # minutes after the epoch: long before "now" (a quarter day in)
    assert g.state["clock"] - long_ago > 10 * conv
    small = st.add("utterance", {"speaker": k, "listener": g.pc, "act": "small_talk", "text": "Mm. Could be."}, parts=[(k, "actor"), (g.pc, "target")],
                   loc=loc, salience=2, at=long_ago)
    apology = st.add("utterance", {"speaker": k, "listener": g.pc, "act": "apology", "text": "I am sorry about the scales."}, parts=[(k, "actor"), (g.pc, "target")],
                     loc=loc, salience=2, at=long_ago + 5)
    live = st.add("utterance", {"speaker": g.pc, "listener": k, "act": "statement", "text": "the market is quiet"}, parts=[(g.pc, "actor"), (k, "target")],
                  loc=loc, salience=2, at=g.state["clock"] - 2)
    st.commit()
    w = g.world()
    assert w.now - live["t_start"] < conv, "the live line is inside the conversation window"
    cue = RCL.cues(w, "hm", [g.pc])
    seqs = {e.seq for e in RCL.packet(g.memory, w, k, cue, 8)}
    assert small["seq"] not in seqs and live["seq"] not in seqs, seqs
    assert apology["seq"] in seqs, "negative control: their own apology is a memory of the PC"


# ------------------------------------------------------------------ the no-packet memory path (master catalogue X05)

def test_x05_a_false_premise_finds_no_memory_when_the_world_has_no_recall_packet():
    """Mutant X05: `_relevant_memory` accepts every line. `speech.plan` falls back to it only when the world has no `recall_ev`
    (turn.py always wires one, so this path is a fallback for bare worlds: it is reached here by building such a world). A memory line
    that shares no content word with the question is not a memory of it; one that does is."""
    from runtime import speech as SP
    from runtime.tests.test_round6_a_answers import go_to, mk, role
    g = mk("r7f2x")
    k = role(g, "stallholder")
    go_to(g, k)
    w = g.world()
    w.recall_ev = None                                                        # the bare world: no packet, so the plain-line fallback is taken
    w.recall = lambda npc, text, targets, n: ["e9 (earlier today): you gave the stallholder a loaf of bread"]
    said = "do you remember the fever?"
    p = SP.plan(w, k, said, said, 7, [])
    assert p.act == "dont_know" and "does not remember" in p.say, (p.act, p.say)          # false premise: nothing about a fever
    on_topic = "do you remember the bread?"
    q = SP.plan(w, k, on_topic, on_topic, 8, [])
    assert q.act == "answer" and "bread" in q.say, (q.act, q.say)                        # negative control: a shared content word is a memory


# ------------------------------------------------------------------ recall: old important moments under crowding (master catalogue M03a2)

def test_m03a2_an_old_important_moment_is_offered_to_recall_under_two_hundred_newer_ones():
    """Mutants M03a / M03a2: the salient-candidate query is off (min 10**9, or limit 0). One old, important moment (a gift, salience 4)
    followed by more newer events with the same person than `candidate_limit` fetches: only the salient query can still offer it. The
    expectation comes from the rule file's own limit and the event log, not from the recall code."""
    import json
    from pathlib import Path
    from runtime import recall as RCL
    from runtime.tests.test_round6_a_answers import Stager, copper, go_to, mk, role
    limit = json.loads((Path(__file__).resolve().parents[2] / "rules" / "recall.json").read_text())["candidate_limit"]
    g = mk("r7f2m")
    k = role(g, "stallholder")
    go_to(g, k)
    st = Stager(g)
    loc = g.state["entities"][k]["loc"]
    old = st.add("transfer", {"itype": "copper", "qty": 1, "from": g.pc, "to": k},
                 changes=[(g.pc, "inventory.copper", "inc", copper(g, g.pc), copper(g, g.pc) - 1), (k, "inventory.copper", "inc", copper(g, k), copper(g, k) + 1)],
                 parts=[(g.pc, "actor"), (k, "target")], summary="PC gives the stallholder a coin", loc=loc, salience=4)
    for i in range(limit + 25):
        st.add("utterance", {"speaker": g.pc, "listener": k, "act": "statement", "text": f"chatter {i}"}, parts=[(g.pc, "actor"), (k, "target")], loc=loc, salience=1)
    st.commit()
    w = g.world()
    cue = RCL.cues(w, "hm", [g.pc])
    cand = RCL._candidates(g.memory, k, cue)
    assert old["seq"] in cand, "the old gift is offered although more than `candidate_limit` newer events involve the same two people"
    newer = [e for e in g.store.events(old["seq"] + 1) if k in {p["id"] for p in e["participants"]}]
    assert len(newer) > limit, "negative control: the plain recency query alone could not have reached it"
