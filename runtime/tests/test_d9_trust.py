"""Owner decision D9 (trust): fulfilled promises build reliability-based trust and other legitimate actions (a rescue, real
help, sustained kindness over time, keeping a secret) build trust too; broken promises have consequences.

Earned trust is derived read-side from the event log and index (event classes, index.memory_class and who acted), not
from the 3 reasons per axis the state keeps (R7-B). The R7-B anti-exploit invariants stay: cheap deeds in a day earn
nothing beyond the cap, there is no reroll, and coercion never builds trust. Layer A (mechanical, canon-shaped
fixtures); nothing here observed model prose.
"""
import copy
import json
from pathlib import Path

import pytest

from runtime import index, project, relationships as REL, speech as SP, willing as WILL
from runtime.tests.test_round6_b_willingness import bond, ev, game, persona
from runtime.tests.test_round7_behaviour_invariants import apply_bonds, deed, wait

WR = SP.SR["willing"]
E = WR["earned"]
DAY = 1440


@pytest.fixture(scope="module")
def g():
    return game("d9trust")


class Log:
    """A state plus the index built over the events applied to it: the pure state the planner reads and the index
    `w.deed_rows` reads in play (turn.Game.world)."""

    def __init__(self, g, traits=None, **axes):
        st, self.n = persona(g, "innkeeper", traits=traits)
        self.g = g
        self.st = bond(st, self.n, g.pc, **axes)
        self.db = index.open_db()
        index.rebuild(self.db, self.st, [])
        self.n_hp = 3
        self.st["entities"][self.n]["hp"] = 3
        self.st["entities"][self.n]["hp_max"] = 30

    def add(self, kind, payload, parts, dt=0, changes=()):
        before = self.st
        seq = before["seq"] + 1
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": 900 + seq, "t_start": before["clock"] + dt, "t_end": before["clock"] + dt,
             "kind": kind, "participants": [{"id": i, "role": r} for i, r in parts], "changes": list(changes), "visibility": "local",
             "rules_version": "0" * 12, "recorded_at": "2026-01-01T00:00:00Z", "payload": payload, "summary": kind,
             "location_id": before["entities"][self.n].get("loc"), "semantics": project.SEMANTICS}
        self.st = project.apply(before, e)
        index.update(self.db, before, self.st, e)
        return e

    def day(self, n=1):
        self.st = wait(self.st, n * DAY)

    def heal(self):
        """The PC treats the NPC: a heal the PC acted on (an errand's remedy), applied and indexed."""
        hp = self.st["entities"][self.n]["hp"]
        e = self.add("heal", {"entity": self.n, "amount": 1, "source": "the remedy"}, [(self.n, "target"), (self.g.pc, "actor")], dt=1,
                     changes=[{"entity": self.n, "path": "hp", "op": "inc", "before": hp, "after": hp + 1}])
        self.st = apply_bonds(self.st, [e], self.g.pc)

    def say(self, act):
        e = self.add("utterance", {"speaker": self.g.pc, "listener": self.n, "act": act, "text": "x"},
                     [(self.g.pc, "actor"), (self.n, "target")], dt=1)
        self.st = apply_bonds(self.st, [e], self.g.pc)

    def rows(self):
        return WILL.deed_rows(self.db, self.n, self.g.pc)

    def deeds(self):
        return WILL.deeds(self.st, self.n, self.g.pc, self.rows())

    def trust(self):
        return WILL.confide_trust(self.st, self.n, self.g.pc, self.rows())


# ---------- rescue ----------

def test_d9_a_rescue_on_two_days_is_earned_trust_beyond_the_clock_cap(g):
    lg = Log(g, affection=1, count=3)
    for _ in range(2):
        lg.heal()
        lg.day()
    assert REL.axes(lg.st, lg.n, g.pc)["trust"] == 2                 # the rescue builds trust (a relate)
    assert lg.deeds()["rescue"] == 2
    assert lg.trust() == 2                                           # and it counts for a secret, past clock_trust_cap
    assert WILL.confide_trust(lg.st, lg.n, g.pc) <= WR["clock_trust_cap"]   # without the log it is held to the cap (the R7-B read)


def test_d9_rescues_within_one_day_earn_one_deed_and_one_trust_step(g):
    lg = Log(g, affection=1, count=3)
    for _ in range(5):
        lg.heal()
    assert REL.axes(lg.st, lg.n, g.pc)["trust"] == 1                  # the daily cap on a positive axis
    assert lg.deeds()["rescue"] == 1 and lg.deeds()["earned"] == 1
    assert lg.trust() <= WR["clock_trust_cap"]


def test_d9_a_heal_the_pc_did_not_do_is_not_a_rescue(g):
    lg = Log(g, affection=1, count=3)
    hp = lg.st["entities"][lg.n]["hp"]
    lg.add("heal", {"entity": lg.n, "amount": 1, "source": "healing"}, [(lg.n, "target")], dt=1,
           changes=[{"entity": lg.n, "path": "hp", "op": "inc", "before": hp, "after": hp + 1}])
    assert lg.rows() == [] and lg.deeds()["earned"] == 0


# ---------- sustained kindness ----------

def test_d9_kindness_must_be_sustained_over_days(g):
    lg = Log(g, affection=1, count=3)
    for _ in range(E["kindness"]["days"] - 1):
        lg.say("thanks")
        lg.day()
    assert lg.deeds()["kindness"] == 0
    lg.say("thanks")
    assert lg.deeds()["kindness"] == 1 and lg.deeds()["earned"] == 1


def test_d9_a_hundred_thanks_in_one_day_earn_nothing(g):
    lg = Log(g, affection=1, count=3)
    for _ in range(40):
        lg.say("thanks")
    assert lg.deeds()["kindness"] == 0 and lg.deeds()["earned"] == 0
    assert lg.trust() <= WR["clock_trust_cap"]


def test_d9_flattery_is_not_kindness(g):
    lg = Log(g, affection=1, count=3)
    for _ in range(E["kindness"]["days"] + 2):
        lg.say("flattery")
        lg.day()
    assert lg.deeds()["kindness"] == 0


# ---------- help (a loan the PC makes) ----------

def test_d9_a_loan_the_pc_makes_builds_trust_but_a_wash_does_not(g):
    st, n = persona(g, "innkeeper")
    loan = {"id": "EVT-000900", "seq": 900, "kind": "transfer", "visibility": "local",
            "payload": {"from": g.pc, "to": n, "itype": "copper", "qty": 5, "for": "loan"}, "participants": [{"id": g.pc, "role": "actor"}]}
    assert [(a, b, ax, d) for a, b, ax, d, _ in REL.bond_triggers(st, [loan], g.pc)] == [(n, g.pc, "trust", 1)]
    back = {"id": "EVT-000901", "seq": 901, "kind": "transfer", "visibility": "local",
            "payload": {"from": n, "to": g.pc, "itype": "copper", "qty": 5, "for": "debt"}, "participants": [{"id": n, "role": "actor"}]}
    assert REL.bond_triggers(st, [loan, back], g.pc) == []           # handed straight back: nothing was risked


def test_d9_deeds_on_one_day_count_once_across_kinds(g):
    rows = [(1, 5 * DAY + 10, "heal", "actor"), (2, 5 * DAY + 20, "transfer:loan", "actor")]
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=3)
    assert WILL.deeds(st, n, g.pc, rows)["earned"] == 1
    rows.append((3, 6 * DAY + 10, "transfer:loan", "actor"))
    assert WILL.deeds(st, n, g.pc, rows)["earned"] == 2


# ---------- keeping a secret ----------

def _confided(g, lg, claim="CLM-D9001", age_days=5, spread=False):
    st = lg.st
    t0 = st["clock"] - age_days * DAY
    st["claims"] = {**st["claims"], claim: {"id": claim, "statement": "a thing kept quiet", "truth": "true", "sensitivity": "secret",
                                            "about": lg.n, "kind": "fact", "derived_from": None}}
    bs = [{"holder_id": g.pc, "claim_id": claim, "stance": "true", "slant": "neutral", "confidence": 0.8, "source_kind": f"told_by:{lg.n}",
           "source_event": 0, "valid_from": t0, "valid_to": None, "code": "ATM-D9"}]
    if spread:
        bs.append({"holder_id": "NPC-OTHER", "claim_id": claim, "stance": "true", "slant": "neutral", "confidence": 0.5,
                   "source_kind": f"told_by:{g.pc}", "source_event": 1, "valid_from": t0 + DAY, "valid_to": None, "code": "ATM-D9b"})
    st["beliefs"] = list(st["beliefs"]) + bs


def test_d9_a_secret_kept_for_days_is_a_deed_and_earns_trust_once(g):
    lg = Log(g, affection=1, count=3)
    _confided(g, lg)
    assert lg.deeds()["secret"] == 1
    props = REL.time_bonds(lg.st, g.pc)
    assert [(a, ax, d) for a, _b, ax, d, _c in props if ax == "trust"] == [(lg.n, "trust", 1)]
    code = lg.st["events"][0]["code"]
    lg.st["relationships"][f"{lg.n}|{g.pc}"]["reasons"] = {"trust": [[1, 99, code]]}   # the relate that cited the telling is applied
    assert REL.time_bonds(lg.st, g.pc) == []                         # granted once


def test_d9_a_secret_not_yet_held_long_enough_is_not_a_deed(g):
    lg = Log(g, affection=1, count=3)
    _confided(g, lg, age_days=0)
    assert lg.deeds()["secret"] == 0 and REL.time_bonds(lg.st, g.pc) == []


def test_d9_a_secret_passed_on_is_no_deed_and_costs(g):
    lg = Log(g, affection=1, count=3)
    _confided(g, lg, spread=True)
    d = lg.deeds()
    assert d["secret"] == 0 and d["spread"] == 1 and d["earned"] == 0
    assert REL.time_bonds(lg.st, g.pc) == []


# ---------- coercion and unreliability ----------

def test_d9_coercion_never_builds_trust(g):
    lg = Log(g, affection=1, count=3)
    lg.heal()
    lg.day()
    assert lg.deeds()["earned"] == 1
    lg.say("threat")
    d = lg.deeds()
    assert d["threat_days"] == 1 and d["earned"] == 0
    lg2 = Log(g, affection=1, count=3)
    lg2.say("threat")
    for _ in range(3):
        lg2.heal()
        lg2.day()
    assert lg2.deeds()["earned"] == 2                                # three rescues after a threat: it costs one deed, not all


def test_d9_a_broken_promise_takes_back_earned_trust(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=2)
    for k in range(2):
        st = deed(g, st, n, k + 1, hold_minutes=3 * DAY)
        st = wait(st, DAY)
    assert WILL.earned_deeds(st, n, g.pc) == 2
    st, _ = ev(st, "promise", {"id": "OI-000099", "holder": g.pc, "counterparty": n, "wording": "Bring 1 ale to X."},
               [(g.pc, "actor"), (n, "target")], dt=1)
    st, _ = ev(st, "break_promise", {"item_id": "OI-000099", "note": "the deadline passed"}, [(g.pc, "actor"), (n, "target")], dt=1)
    assert WILL.deeds(st, n, g.pc)["broken"] == 1 and WILL.earned_deeds(st, n, g.pc) == 1


def _promise_to(st, g, n, i, outcome):
    st, _ = ev(st, "promise", {"id": f"OI-0001{i:02d}", "holder": g.pc, "counterparty": n, "wording": "Repay 5 copper to X."},
               [(g.pc, "actor"), (n, "target")], dt=1)
    st, e = ev(st, outcome, {"item_id": f"OI-0001{i:02d}"}, [(g.pc, "actor"), (n, "target")], dt=1)
    return st, e


def _bonds_of_break(st, g, n, i):
    st, e = _promise_to(st, g, n, i, "break_promise")
    return st, {(ax, d) for a, b, ax, d, _ in REL.bond_triggers(st, [e], g.pc)}


def test_d9_broken_promise_is_proportionate_to_the_record(g):
    base, n = persona(g, "innkeeper")
    base = bond(base, n, g.pc, affection=1, trust=1)
    _, first = _bonds_of_break(base, g, n, 1)
    assert first == {("trust", -2), ("resentment", 1)}                # the base: a broken word costs trust and leaves a grudge
    st = base
    for i in range(2, 2 + REL.RL["broken_promise"]["cushion_kept"]):  # a record of kept promises softens a first lapse
        st, _ = _promise_to(st, g, n, i, "fulfil")
    _, reliable = _bonds_of_break(st, g, n, 20)
    assert reliable == {("trust", REL.RL["broken_promise"]["cushion_trust"]), ("resentment", 1)}
    st, _ = _promise_to(base, g, n, 30, "break_promise")              # and a repeat costs more
    _, repeat = _bonds_of_break(st, g, n, 31)
    assert repeat == {("trust", REL.RL["broken_promise"]["repeat_trust"]), ("resentment", 1)}
    assert -3 <= min(d for ax, d in repeat if ax == "trust") < min(d for ax, d in first if ax == "trust") < min(d for ax, d in reliable if ax == "trust") < 0


def test_d9_a_promise_that_lapsed_with_a_death_costs_no_relationship_and_is_not_a_broken_word(g):
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=2)
    st, e = _promise_to(st, g, n, 1, "break_promise")
    dead = copy.deepcopy(st)
    dead["entities"] = {**dead["entities"], n: {**dead["entities"][n], "status": "dead"}}
    assert REL.bond_triggers(dead, [e], g.pc) == []                   # nothing is felt by the dead (D1 closes these items)
    assert WILL._broken_promises(dead, n, g.pc) == 0                  # and a dead person's lapsed items do not count against the PC
    assert WILL._broken_promises(st, n, g.pc) == 1                    # while a living one's do


def test_d9_a_broken_promise_changes_talk_and_willingness(g):
    """The consequences that exist reach the planner: trust and a grudge on the axes, and the reputation deed that talk carries."""
    from runtime import consequence as CQ
    assert CQ.CQ["deeds"]["default"] < 0 and CQ.CQ["deeds"]["let_down"] < 0
    st, n = persona(g, "innkeeper")
    st = bond(st, n, g.pc, affection=1, trust=1)
    before = WILL.stance(g.world(st), st["entities"][n]).score
    st, e = _promise_to(st, g, n, 1, "break_promise")
    for a, b, ax, d, _c in REL.bond_triggers(st, [e], g.pc):
        r = st["relationships"][f"{a}|{b}"]
        st["relationships"] = {**st["relationships"], f"{a}|{b}": {**r, ax: r[ax] + d}}
    assert WILL.stance(g.world(st), st["entities"][n]).score < before


# ---------- wiring and docs ----------

def test_d9_the_world_reads_deed_rows_from_the_game_index(g):
    w = g.world(g.state)
    npc = next(i for i, x in g.state["entities"].items() if x.get("type") == "npc")
    assert callable(w.deed_rows) and w.deed_rows(npc) == WILL.deed_rows(g.memory.db, npc, g.pc)


def test_d9_the_patience_exemption_for_selling_is_documented_in_the_rules():
    rules = json.loads((Path(__file__).resolve().parents[2] / "rules" / "speech.json").read_text())
    doc = rules["willing"]["patience"]["_sell_doc"]
    assert "sell" in doc and "not gated by patience" in doc


def test_d9_every_deed_class_is_a_real_memory_class():
    from runtime.index import MR
    known = set(MR["class_salience"]) | {"utterance:condolence", "utterance:forgive"}
    assert set(WILL._deed_classes()) <= known | {"transfer:loan", "transfer:gift"}
