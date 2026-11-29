"""W7-R2 ECO-04: the long-campaign money check must be non-vacuous, must see NPC-side minting and duplicated goods or items,
and must fail on injected violations. Positive controls: real play and real off-screen years pass and the check examines
something. Negative controls: every injected violation is flagged. The check is benchmarks/longcamp_money.py, called by
benchmarks/longcamp.py (a script, so its scoring could not be imported by a test)."""
import copy
import json
import pathlib
import random
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "benchmarks"))
import longcamp_money as LM  # noqa: E402

from runtime import calendar as cal, llm, narration as N, offscreen as OFF, turn  # noqa: E402
from runtime.tests.test_p01_narration import BRIEF, NOW  # noqa: E402
from runtime.tests.test_p40_offscreen import game as offgame, town  # noqa: E402

RULES = LM.load_rules()
MIX = ["look around", "talk to the {npc}", '"What news?"', "wait an hour", "go to the market", "go to the inn", "buy bread", "buy bread",
       "give 1 copper to the {npc}", "I search the place carefully", "wait until morning", "wait 3 days", "ask the {npc} about the town",
       '"Could you lend me 5 copper?"', "yes", "yes", '"Is there any work going?"', '"I would like to rent a room for the week."',
       "I put my keepsake away in my room", "I take my keepsake from my room", "repay the {npc}", "buy 3 herbs", "give 3 herbs to the {npc}",
       "I eat bread", "I try to steal bread from the {npc}"]


OPENING = ["go to the market", "buy bread", "buy 3 herbs", "give 1 copper to the stallholder", "talk to the stallholder",
           '"Could you lend me 5 copper?"', "yes", "give 5 copper to the stallholder", "go to the inn", "talk to the innkeeper",
           '"I would like to rent a room for the week."', "yes", "I put my keepsake away in my room", "I take my keepsake from my room"]


@pytest.fixture(scope="module")
def stream():
    """A real play stream of an economic mix (loans, rent, stash, buying, handing over), and its final state."""
    out = []
    for seed in range(3):
        rng = random.Random(seed)
        g = turn.Game.create(":memory:", BRIEF, f"w7lc{seed}", llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
        roles = sorted({e.get("role") for e in g.state["entities"].values() if e.get("type") == "npc" and e.get("role")})
        for t in OPENING:                                                          # every stream really trades, lends, rents and stores
            g.play(t)
        for _ in range(200):
            g.play(rng.choice(MIX).replace("{npc}", rng.choice(roles)))
        out.append((g, list(g.store.events())))
    return out


# ---------------------------------------------------------------- positive controls

def test_real_play_passes_and_the_check_examined_a_lot(stream):
    for g, evs in stream:
        res = LM.check(evs, RULES, g.state)
        assert res["bad"] == [], res["bad"][:5]
        assert res["examined"] >= 20 and res["transfers"] >= 5, res            # not vacuous: buying, giving and trading were looked at
    pc_gains = sum(1 for g, evs in stream for e in evs if e["kind"] == "transfer" and e["payload"].get("to") == g.pc and e["payload"].get("itype") == "copper")
    assert pc_gains >= 1                                                         # the PC's own copper gains (a loan) were in what it examined


def test_real_offscreen_years_pass_without_false_alarms():
    g = offgame("w7lc-off")
    st, d = g.state, cal.day(g.state["clock"])
    evs = []
    for _ in range(25):                                                          # 25 simulated years of trade, deaths, successions, newcomers
        props, _news = OFF.advance(st, g.region, town(g), d, d + 365, g.seed)
        g._triples = []
        st, e2 = g.apply_offscreen(st, [], props, 99)
        evs += e2
        d += 365
    kinds = {e["kind"] for e in evs}
    res = LM.check(evs, RULES, st)
    assert res["bad"] == [] and res["examined"] > 20 and "economy" in kinds
    assert LM.check(evs[:0], RULES, st)["examined"] == 0                          # an empty window is visibly vacuous


# ---------------------------------------------------------------- negative controls: each injected violation is flagged

def _inject(evs, g, mutate):
    out = copy.deepcopy(evs)
    state = copy.deepcopy(g.state)
    mutate(out, state)
    return LM.check(out, RULES, state)["bad"]


def _first(evs, kinds):
    return next(e for e in evs if e["kind"] in kinds)


def test_pc_copper_from_nowhere_is_caught(stream):
    g, evs = stream[0]

    def m(out, st):
        _first(out, ("utterance", "time_pass", "move")).setdefault("changes", []).append(
            {"entity": g.pc, "path": "inventory.copper", "op": "inc", "before": 0, "after": 50})
    assert any(b.startswith("money@") and ":copper:" in b for b in _inject(evs, g, m))


def test_one_sided_transfer_is_caught(stream):
    g, evs = stream[0]

    def m(out, st):
        t = next(e for e in out if e["kind"] == "transfer" and any(c["path"] == "inventory.copper" for c in e["changes"]))
        c = next(c for c in t["changes"] if c["path"] == "inventory.copper" and (c["after"] or 0) > (c["before"] or 0))
        c["after"] += 7                                                           # the receiver gets 7 more than the giver gave
    assert any(":unbalanced:copper" in b for b in _inject(evs, g, m))


def test_npc_side_minting_is_caught_on_a_synthetic_trader_day():
    """The same defect at the unit level, independent of what a short play stream happened to contain."""
    def econ(seq, t, before, after):
        return {"seq": seq, "turn": seq, "t_start": t, "kind": "economy", "payload": {"entity": "NPC-000002", "reason": "a day of trade"},
                "participants": [], "changes": [{"entity": "NPC-000002", "path": "inventory.copper", "op": "set", "before": before, "after": after}]}
    ok = LM.check([econ(1, 10 * 1440, 11, 40), econ(2, 11 * 1440, 40, 90)], RULES)
    assert ok["bad"] == [] and ok["examined"] == 2
    day = LM.day_gain_caps(RULES)[0]
    bad = LM.check([econ(1, 10 * 1440, 11, 40), econ(2, 11 * 1440, 40, 40 + day + 1)], RULES)
    assert [b for b in bad["bad"] if LM.tag(b) == "economy_coin"]
    x10 = LM.check([econ(1, 10 * 1440, 11, 40), econ(2, 11 * 1440, 40, 400)], RULES)
    assert [b for b in x10["bad"] if LM.tag(b) == "economy_coin"]
    long_span = LM.check([econ(1, 10 * 1440, 11, 40), econ(2, 110 * 1440, 40, 40 + 99 * day)], RULES)   # a 100-day catch-up may earn 100 days
    assert long_span["bad"] == []


def test_duplicated_goods_are_caught(stream):
    g, evs = stream[0]

    def m(out, st):
        _first(out, ("utterance", "time_pass", "move")).setdefault("changes", []).append(
            {"entity": g.pc, "path": "inventory.bread", "op": "inc", "before": 0, "after": 99})
    assert any(":bread:" in b for b in _inject(evs, g, m))


def test_a_duplicated_unique_item_is_caught_by_cardinality(stream):
    g, evs = stream[0]
    kid = next(k for k in g.state["entities"][g.pc]["inventory"] if k.startswith("ITM-"))
    npc = next(k for k, e in g.state["entities"].items() if e.get("type") == "npc")

    def m(out, st):
        st["entities"][npc].setdefault("inventory", {})[kid] = 1                  # now two holders
    bad = _inject(evs, g, m)
    assert any(b.startswith("unique_two_holders") for b in bad)

    def m2(out, st):
        st["entities"][g.pc]["inventory"][kid] = 2                                # held twice by one person
    assert any(b.startswith("unique_count") for b in _inject(evs, g, m2))


def test_negative_holdings_discover_and_consume_abuses_are_caught(stream):
    g, evs = stream[0]
    here = g.state["entities"][g.pc]["loc"]

    def disc(out, st):
        base = max(e["seq"] for e in out)
        for i in range(2):                                                         # two finds in one place on one day: over the budget
            out.append({"seq": base + 1 + i, "turn": 900, "t_start": 5000, "kind": "discover", "participants": [],
                        "payload": {"entity": g.pc, "itype": "copper", "qty": 1, "at": here},
                        "changes": [{"entity": g.pc, "path": "inventory.copper", "op": "inc", "before": 0, "after": 1}]})
    assert any(":discover:" in b for b in _inject(evs, g, disc))

    def cons(out, st):                                                             # a "consume" that also creates something
        out.append({"seq": max(e["seq"] for e in out) + 1, "turn": 900, "t_start": 5000, "kind": "consume", "participants": [],
                    "payload": {"entity": g.pc, "itype": "bread", "qty": 1},
                    "changes": [{"entity": g.pc, "path": "inventory.bread", "op": "inc", "before": 2, "after": 1},
                                {"entity": g.pc, "path": "inventory.herb", "op": "inc", "before": 0, "after": 3}]})
    assert any(":consume:" in b for b in _inject(evs, g, cons))

    def negative(out, st):
        out.append({"seq": max(e["seq"] for e in out) + 1, "turn": 900, "t_start": 5000, "kind": "transfer", "participants": [],
                    "payload": {}, "changes": [{"entity": g.pc, "path": "inventory.copper", "op": "inc", "before": 1, "after": -3},
                                               {"entity": "NPC-000002", "path": "inventory.copper", "op": "inc", "before": 0, "after": -3}]})
    assert any(":negative:" in b for b in _inject(evs, g, negative))


def test_the_check_does_not_hide_behind_the_pc_a_non_pc_unbalanced_event_is_caught(stream):
    g, evs = stream[0]

    def m(out, st):
        out.append({"seq": max(e["seq"] for e in out) + 1, "turn": 900, "t_start": 5000, "kind": "agenda", "participants": [],
                    "payload": {"entity": "NPC-000002"},
                    "changes": [{"entity": "NPC-000002", "path": "inventory.rope", "op": "inc", "before": 1, "after": 31}]})
    assert any(":unbalanced:rope" in b for b in _inject(evs, g, m))


# ---------------------------------------------------------------- the gate itself

def test_longcamp_gates_money_and_counts_it_as_checks():
    src = (ROOT / "benchmarks" / "longcamp.py").read_text()
    assert '"money"' in src.split("GATED = ", 1)[1].split("\n", 1)[0]
    assert '"money": 5' in src                                                     # MIN_CHECKS: a money category with fewer checks is vacuous
    assert "LM.check(" in src and "money_ok" not in src                             # the old PC-copper-only block is gone
    for name in ("examined_inventory_events", "examined_transfers", "no_event_mints_destroys_or_duplicates",
                 "economy_events_within_rule_bounds", "unique_items_have_one_holder"):
        assert name in src


def test_longcamp_script_runs_end_to_end_with_the_new_money_category(tmp_path):
    """A tiny scratch campaign (never a pinned one): the money category has its five checks, passes and reports what it saw."""
    rep = tmp_path / "rep.jsonl"
    r = subprocess.run(["nice", "-n", "19", sys.executable, str(ROOT / "benchmarks" / "longcamp.py"), str(tmp_path / "t.db"), "120", "300", str(rep)],
                       cwd=ROOT, capture_output=True, text=True, timeout=240, env={**__import__("os").environ, "LC_PROBE_EVERY": "60"})
    assert r.returncode == 0, r.stderr[-800:]
    rows = [json.loads(line) for line in rep.read_text().splitlines()]
    assert rows and all(row["scorer"] == 3 for row in rows)
    last = rows[-1]
    assert last["categories"]["money"] == {"pass": 5, "n": 5}
    assert last["money_seen"]["examined"] > 0 and last["money_seen"]["transfers"] > 0
    assert not [f for f in last["gate_failed"] if f.startswith("money")]
