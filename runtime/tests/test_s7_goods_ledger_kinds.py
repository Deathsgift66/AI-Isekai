"""Corrective stage, 2026-11-21 (owner directive: event-kind registry reconciliation). The projector names the kinds that may
change an inventory (project.INVENTORY_KINDS); the long-campaign money ledger (benchmarks/longcamp_money.py) kept its own list
of the kinds that may create goods, and two kinds added later were in the first and not the second: `make` (a thing someone
made enters their pack) and `alter` take/put (a thing moves between the place and a pack). Lawful play was flagged as minting
("unbalanced"), so a real mint by either kind could not be told from noise. The ledger now has one rule for every kind the
projector allows, and a test holds the two lists together."""
import copy
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import longcamp_money as LM  # noqa: E402

from runtime import project, referee as RF  # noqa: E402
from runtime.tests import test_things_m1 as TM  # noqa: E402

RULES = LM.load_rules()
LINES = ["I carve a little bird from a stick", "I break a leg off the table.", "I wedge the table leg beneath the door.",
         "I pull the table leg out from under the door."]


@pytest.fixture(scope="module")
def played():
    mp = pytest.MonkeyPatch()
    mp.setattr(RF, "roll", lambda seed, turn_, index=0: list(TM.SUCCESS))
    try:
        g = TM.new_game()
        for line in LINES:
            assert g.play(line).kind == "turn", line
        yield list(g.store.events(1)), g.state
    finally:
        mp.undo()


def bad(events, state=None):
    return LM.check(events, RULES, state)["bad"]


def test_every_kind_the_projector_lets_change_an_inventory_has_one_ledger_rule():
    assert set(LM.LEDGER) == project.INVENTORY_KINDS | {"create_entity"}


def test_lawful_making_taking_and_setting_down_balance(played):
    events, state = played
    kinds = [(e["kind"], e["payload"].get("op")) for e in events if e["kind"] in ("make", "alter")]
    assert ("make", None) in kinds and ("alter", "take") in kinds and ("alter", "put") in kinds   # control: each rule is reached
    assert bad(events, state) == []


def _one(events, kind, op=None):
    return copy.deepcopy(next(e for e in events if e["kind"] == kind and e["payload"].get("op") == op))


@pytest.mark.parametrize("name", ["make two", "make for someone else", "make a different item", "make coin",
                                  "take with no move", "take twice over", "put that keeps it", "alter on a state op"])
def test_a_mint_by_make_or_alter_is_flagged(played, name):
    events, _ = played
    e = _one(events, "make") if name.startswith("make") else _one(events, "alter", "put" if name.startswith("put") else "take")
    held = next(c for c in e["changes"] if c["path"].startswith("inventory."))
    if name == "make two":
        held["after"] = 2
    elif name == "make for someone else":
        held["entity"] = "NPC-000002"
    elif name == "make a different item":
        held["path"] = "inventory.ITM-999999"
    elif name == "make coin":
        e["changes"].append({"entity": held["entity"], "path": "inventory.copper", "op": "set", "before": 0, "after": 50})
    elif name == "take with no move":
        e["changes"] = [held]
    elif name == "take twice over":
        held["after"] = 2
    elif name == "put that keeps it":
        held["after"] = 1
        held["before"] = 0
    elif name == "alter on a state op":
        e["payload"]["op"] = "state"
    assert bad([e]), name
