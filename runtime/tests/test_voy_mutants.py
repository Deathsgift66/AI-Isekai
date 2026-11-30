"""Mutation evidence for the VOY family. Each test patches one defect into the engine (the failure shape the family guards against) and runs the SAME scenario
function the protection test uses (benchmarks/voy/scenarios.py); the scenario must report problems. If a protection test could not fail, it would show here.

The defects are hand-made mutants of the integrated engine (monkeypatched for one test, never written to the source). None of them is a claim about a competitor.
"""
import copy
import re

import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, scenarios as S, world as W
from runtime import interpret as IP, project, turn


def test_mutant_1_rewriting_the_players_words_is_caught(tmp_path, monkeypatch):
    """VOY-1 mutant: the engine appends words to the PC's logged utterance. The words scenario must report a disagreement."""
    orig = turn.Game.record_speech

    def mutant(self, staged, events, out, segs, t):
        staged, events = orig(self, staged, events, out, segs, t)
        for e in events:
            if e["kind"] == "utterance" and e["payload"]["speaker"] == self.pc:
                e["payload"]["text"] += " and I will pay double"
        return staged, events
    monkeypatch.setattr(turn.Game, "record_speech", mutant)
    probs, n = S.pc_words_problems(tmp_path, "voy-mut-1", "tidal", 12)
    # Owner decision 2026-11-15 (option 1), recorded in docs/systems/63_outcome_boundary.md "Rulings changed": under the
    # final-outcome boundary the rewritten turn is refused whole and nothing is logged (n == 0; detail in
    # test_txn_words_rewrite.py). Either catch passes; a mutant that commits unnoticed still fails.
    assert (n >= 8 and probs) or n == 0


def test_mutant_2_reading_any_yes_as_acceptance_is_caught(tmp_path, monkeypatch):
    """VOY-3 mutant: a line is an acceptance if it contains the word yes anywhere. The 'yes with more in it' scenario must see a binding."""
    seed = W.find_offer_seed("voy-mut-2")
    monkeypatch.setattr(IP, "bare_acceptance", lambda text: re.search(r"\byes\b", text, re.I) is not None)
    probs, facts = S.yes_problems(tmp_path, seed, "Yes, but not today.")
    assert facts["offer_stood"] and probs


def test_mutant_3_offers_that_never_lapse_are_caught(tmp_path, monkeypatch):
    """VOY-3 mutant: an offer from any of the last five scenes still stands. The stale-offer scenario must see a binding."""
    seed = W.find_offer_seed("voy-mut-3")
    orig = turn.Game.world

    def mutant(self, state=None):
        w = orig(self, state)
        offers = []
        for sc in self.store.recent_scenes(5):
            offers += [b["speech"]["offer"] for b in sc["meta"].get("contract", {}).get("beats", []) if ((b.get("speech") or {}).get("offer") or {}).get("id")]
        w.offers = offers
        return w
    monkeypatch.setattr(turn.Game, "world", mutant)
    probs, facts = S.yes_problems(tmp_path, seed, "Yes.", between=("look around", 'say "good evening" to the innkeeper'))
    assert facts["offer_stood"] and probs


def test_mutant_4_a_payment_applied_twice_is_caught(tmp_path, monkeypatch):
    """VOY-4 / VOY-5 mutant: after narration, every transfer from the PC is applied a second time (as if the retelling were a second payment). The pay scenario and
    the long-run analysis must both report it."""
    orig = turn.Game.record_speech

    def mutant(self, staged, events, out, segs, t):
        staged, events = orig(self, staged, events, out, segs, t)
        for e in [x for x in events if x["kind"] == "transfer" and x["payload"].get("from") == self.pc and x["payload"].get("itype") == "copper"]:
            seq = staged["seq"] + 1
            e2 = copy.deepcopy(e)
            e2["id"], e2["seq"] = f"EVT-{seq:06d}", seq
            e2["changes"] = [dict(c, before=(cur := staged["entities"][c["entity"]]["inventory"].get(c["path"].split(".", 1)[1], 0)),
                                  after=cur + (c["after"] - c["before"])) for c in e2["changes"]]
            staged = project.apply(staged, e2)
            events.append(e2)
        return staged, events
    monkeypatch.setattr(turn.Game, "record_speech", mutant)
    (tmp_path / "p").mkdir()
    probs, executed = S.pay_problems(tmp_path / "p", "voy-mut-4", "tidal", 30)
    assert executed >= 5 and probs


def test_mutant_5_misreading_a_refusal_as_a_payment_is_caught(tmp_path, monkeypatch):
    """VOY-2 mutant: the engine drops negations before reading the line ('I do not give 7 copper' becomes 'I give 7 copper'). The refusal scenario must see a charge."""
    seed = W.find_offer_seed("voy-mut-5")
    orig = turn.Game.play
    neg = re.compile(r"\b(?:do not|don't|am not going to|i'm not going to|won't|refuse to|would never)\s+", re.I)

    def mutant(self, text, request_id=None, on_echo=None):
        return orig(self, neg.sub("", text), request_id, on_echo)
    monkeypatch.setattr(turn.Game, "play", mutant)
    probs, standing = S.refusal_problems(tmp_path, seed, 10)
    assert standing >= 3 and probs


def test_mutant_6_a_pc_detail_from_narration_would_be_caught():
    """VOY-1 / VOY-6 control: the checks the policy and agency tests use flag an `author` event on the PC and an inventory key the rules do not know (the oracles can see them)."""
    evs = [{"kind": "create_entity", "payload": {"entity": {"id": "PC-000001", "type": "pc", "name": "X", "inventory": {"copper": 3}}}, "_turn": 0, "changes": []},
           {"kind": "author", "payload": {"entity": "PC-000001", "section": "details", "patch": "mana: 12"}, "_turn": 1, "changes": []},
           {"kind": "economy", "payload": {}, "_turn": 1, "changes": [{"entity": "PC-000001", "path": "inventory.mana", "op": "set", "before": None, "after": 12}]}]
    assert [e for e in evs if e["kind"] == "author" and e["payload"].get("entity") == "PC-000001"]
    assert "mana" in O.inventory_keys(evs)


def test_mutant_7_a_recall_that_reads_the_tier_would_be_caught():
    """VOY-7 control: the scan the tier test uses reports a recall module that names the tier or imports the cost module."""
    from runtime.tests.test_voy_policy import tier_references
    assert tier_references("from . import cost\n") and tier_references("def f(c):\n    return c.get('x') if tier(c) else 0\n") and not tier_references("def f(x):\n    return x\n")
