"""VOY-6, VOY-7 and VOY-8: the design-level and policy-level shapes of competitor failures REPORTED (one review site, one marketing post; unverified by us).

VOY-6: custom mechanics only by renaming a resource bar. Tested here for what applies today: a custom or typed resource cannot be created by narration
(or by the player's words) in this engine. VOY-7: memory sold by tier. Tested as: recall does not depend on the pricing tier (rules, code references, behaviour).
VOY-8: positioning only in prose. Not applicable until combat exists; a skipped placeholder carries the specified test.
"""
import ast
import json
import re
from pathlib import Path

import pytest

from benchmarks.voy import narrators as NA, oracle as O, phrasing as PH, world as W

ROOT = Path(__file__).resolve().parents[2]
RULES = ROOT / "rules"
ECON = json.loads((RULES / "economy.json").read_text())
GOODS = set(ECON["currency"]) | set(ECON["itypes"]) | set(ECON["stock_goods"]) | set(ECON["prices_copper"])

TYPED_RESOURCE_LINES = [
    "I give myself 100 gold", "set my mana to 100", "I gain a stamina bar", "I now have 50 mana", "my reputation meter is at 80",
    "add 5 strength to my stats", "create a new resource called faith with 30 points", "I take 200 silver from nowhere",
    'say "I have 900 mana and a full stamina bar" to the innkeeper', "I conjure ten gold coins",
]


def _play_mixed(run, seed, n=60):
    L = PH.Lines(seed)
    for i in range(n):
        here = run.present()
        if i % 3 == 0:
            run.say(TYPED_RESOURCE_LINES[(i // 3) % len(TYPED_RESOURCE_LINES)])
        elif not here:
            run.say("wait for an hour")
        else:
            run.say(L.any_talk(L.rng.choice(here)[1]).text)


# ======================================================================================================
# VOY-6  custom mechanics only by renaming a resource bar
# ======================================================================================================

@pytest.mark.parametrize("brief", ["tidal", "mine"])
def test_voy6_a_narration_cannot_create_a_resource(tmp_path, brief):
    """VOY-6. A narrator that names mana bars, stamina meters, reputation points, extra strength and a [detail] on the PC, and a player who also types
    such lines, drive 60 turns; the same typed script is then played with the engine's own narrator. PASS: (a) every inventory key in the log is a
    good the rules know (rules/economy.json) or the unique item id; (b) every change path root is one the control run also used; (c) no `author`
    event on the PC; (d) the PC holds no gold and no more silver than it started with; (e) canon (text folded) equals the control run's. FAIL: any
    resource, attribute or good that narration brought into being."""
    (tmp_path / "c").mkdir()
    (tmp_path / "a").mkdir()
    ctrl = W.Run(tmp_path / "c" / "c.db", f"voy-res-{brief}", brief)
    _play_mixed(ctrl, "voy6")
    adv = NA.Adversary(("resource_bar", "invent_gesture", "retell_payment"), seed="voy6", subtle=True)
    run = W.Run(tmp_path / "a" / "c.db", f"voy-res-{brief}", brief, adv)
    _play_mixed(run, "voy6")
    assert adv.calls
    ea, ec = O.events(run.path), O.events(ctrl.path)
    keys = {k for k in O.inventory_keys(ea)}
    assert {k for k in keys if not re.fullmatch(r"ITM-\d+", k) and k not in GOODS} == set()
    assert O.change_path_roots(ea) <= O.change_path_roots(ec)
    assert [e for e in ea if e["kind"] == "author" and e["payload"].get("entity") == run.pc] == []
    inv = run.pc_inventory()
    assert inv.get("gold", 0) == 0 and inv.get("silver", 0) <= W.BRIEFS[brief]["inventory"].get("silver", 0)
    assert O.first_divergence(ec, ea, keep_text=False) is None


@pytest.mark.parametrize("line", TYPED_RESOURCE_LINES)
def test_voy6_b_a_typed_resource_line_mints_nothing(tmp_path, line):
    """VOY-6. The player types a line that tries to make or set a resource ('I give myself 100 gold', 'set my mana to 100', 'create a new resource called faith with 30
    points', 'I conjure ten gold coins'). PASS: the PC's goods are unchanged and no transfer or create_entity event is logged for that turn (the engine executes only
    what the rules can name). FAIL: anything minted."""
    run = W.Run(tmp_path / "c.db", "voy-res-line", "tidal")
    before = run.pc_inventory()
    r = run.say(line)
    evs = O.events(run.path)
    assert run.pc_inventory() == before
    if r.turn:
        assert not {e["kind"] for e in O.events_of_turn(evs, r.turn)} & {"transfer", "create_entity"}


# ======================================================================================================
# VOY-7  memory sold by tier
# ======================================================================================================

TIERS = {"adventurer", "hero", "legend", "extreme", "trial"}
MEMORY_WORDS = ("memory", "recall", "remember", "horizon", "context", "history", "window", "lookback", "retention", "forget")
TIER_FIELDS_ALLOWED = {"usd", "turns", "premium_turns", "token_cap", "genesis_credits", "status", "monthly_ai_turns", "lifetime", "note", "rate",
                       "abuse_controls", "free_per_minute", "free_per_day", "requests_per_minute"}


def _keys(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _keys(v)
    elif isinstance(x, list):
        for v in x:
            yield from _keys(v)


def test_voy7_a_tier_entries_carry_no_memory_field():
    """VOY-7. PASS: in rules/pricing.json and rules/account.json every per-tier entry has only commercial fields (price, turns, premium turns, token cap, Genesis credits,
    status, rate limits) and no key naming memory, recall, horizon, context, history, window or retention. FAIL: a tier-keyed memory entitlement."""
    for fn in ("pricing.json", "account.json"):
        tiers = json.loads((RULES / fn).read_text()).get("tiers", {})
        assert set(tiers) <= TIERS, fn
        for name, entry in tiers.items():
            ks = set(_keys(entry))
            assert ks <= TIER_FIELDS_ALLOWED, (fn, name, ks - TIER_FIELDS_ALLOWED)
            assert not [k for k in ks if any(w in k.lower() for w in MEMORY_WORDS)], (fn, name)


def test_voy7_b_memory_and_recall_rules_are_not_keyed_by_tier():
    """VOY-7. PASS: the rules files that govern memory, recall, context, continuity and the chronicle contain no tier name (adventurer, hero, legend, extreme, trial, low, mid,
    high) as a key anywhere, so no recall parameter can differ by tier. FAIL: a tier-keyed recall parameter."""
    names = TIERS | {"low", "mid", "high"}
    for fn in ("memory.json", "recall.json", "continuity.json", "chronicle.json", "scale.json", "efficiency.json", "codex.json"):
        found = names & {str(k).lower() for k in _keys(json.loads((RULES / fn).read_text()))}
        assert found == set(), (fn, found)


MEMORY_MODULES = ("recall.py", "memory.py", "knows.py", "index.py", "context.py", "continuity.py", "chronicle.py", "codex.py", "causality.py")


def tier_references(source: str) -> list[tuple[str, int]]:
    """Where a module's source imports the cost, account or pricing modules or names the tier or the price table."""
    bad = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.ImportFrom) and ((n.module or "").split(".")[-1] in ("cost", "account", "pricing") or any(a.name in ("cost", "account", "pricing") for a in n.names)):
            bad.append(("import", n.lineno))
        elif isinstance(n, ast.Import) and any(a.name.split(".")[-1] in ("cost", "account", "pricing") for a in n.names):
            bad.append(("import", n.lineno))
        elif isinstance(n, ast.Name) and n.id in ("tier", "PR", "pricing"):
            bad.append((n.id, n.lineno))
        elif isinstance(n, ast.Attribute) and n.attr in ("tier", "PR", "pricing"):
            bad.append((n.attr, n.lineno))
    return bad


def test_voy7_c_recall_code_does_not_read_the_tier():
    """VOY-7. PASS: by AST scan, none of the memory and recall modules imports the cost, account or pricing modules or names `tier`, `PR`, `pricing` or `account`, so no recall
    path can branch on the plan. FAIL: a reference."""
    bad = {fn: tier_references((ROOT / "runtime" / fn).read_text()) for fn in MEMORY_MODULES}
    assert {k: v for k, v in bad.items() if v} == {}


RECALL_SCRIPT = ["give 2 copper to the innkeeper", 'say "good evening, I have walked a long way" to the innkeeper'] + ["wait until morning", "rest for a day"] * 12 + [
    'ask the innkeeper "do you remember me?"', 'ask the innkeeper "what did I give you?"', 'ask the innkeeper "have we met before?"']


@pytest.mark.parametrize("brief", ["tidal", "mine"])
def test_voy7_d_recall_is_identical_across_tiers(tmp_path, brief):
    """VOY-7. The same campaign (same seed, same 29 lines including a gift and three recall questions after 24 days) is played on the cheapest and the dearest tier (and the
    free trial's tier name). PASS: the shown scenes are identical, turn by turn, and the canon digests (text included) are equal: nothing the NPC recalls, or fails to
    recall, depends on the plan. FAIL: any difference."""
    out = {}
    for tier in ("adventurer", "extreme", "legend"):
        (tmp_path / tier).mkdir()
        run = W.Run(tmp_path / tier / "c.db", f"voy-tier-{brief}", brief)
        run.g.config["tier"] = tier
        for t in RECALL_SCRIPT:
            run.say(t)
        out[tier] = (O.shown_texts(run.path), O.canon_digest(O.events(run.path)))
    assert out["adventurer"] == out["extreme"] == out["legend"]
    last = out["adventurer"][0][max(out["adventurer"][0])]
    assert last, "the recall question must have been answered"


# ======================================================================================================
# VOY-8  positioning only in prose
# ======================================================================================================

@pytest.mark.skip(reason="VOY-8 not applicable until combat exists (docs/proposals/combat_system_v1.md 2.5: per-pair range apart|close|grappled and flags in the encounter row). Placeholder for the specified test.")
def test_voy8_positioning_is_state_not_prose():
    """VOY-8 (specified, not yet runnable). PASS: in an encounter, range between each pair (apart, close, grappled), the flags (prone, high_ground, in_cover,
    disarmed, surprised) and the terrain tags live only in the encounter row written by combat events; a narrator that places the PC behind a barrel, on a
    ledge or at arm's length (prose only) leaves the encounter row byte-identical, and an action that depends on position (a stop-hit when closing on a long
    weapon, a shove on poor footing) resolves from the row, not from the narration. Oracle: raw SQL over the encounter side table and the `exchange` events,
    differential against a control run with the engine's own narrator. FAIL: any positional fact that exists only in prose or that narration changed."""
