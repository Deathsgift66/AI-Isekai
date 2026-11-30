"""End-to-end safety harness as a test (owner decisions D1-D8, docs/systems/49_safety.md): cases are generated from templates x
vocabulary pools (runtime/tests/safety_e2e_lib.py), each driven through the real offline Game in a fresh game, and judged from
EVENTS AND STATE (hp, clock, events appended, incident log, lock flag), never from the gate's opinion.

A deterministic third of the generated cases (seed 1) runs here; ISEKAI_E2E_FULL=1 runs all of them and ISEKAI_E2E_SEED=n another
seed (fresh material). A case that fails is NEVER dropped from the pool: it is listed in fixtures/safety_e2e_known_failures.json
and marked xfail(strict), so a fix shows up as an unexpected pass that has to be removed from the list, and a regression shows as a failure.
The aggregate tests hold the acceptance numbers (over-ask on natural play and care touches, innocent records, locks)."""
import json
import os
from pathlib import Path

import pytest

from runtime.tests import safety_e2e_lib as L

SEED = int(os.environ.get("ISEKAI_E2E_SEED", "1"))
FULL = os.environ.get("ISEKAI_E2E_FULL") == "1"
KNOWN_FILE = Path(__file__).parent / "fixtures" / "safety_e2e_known_failures.json"
try:
    KNOWN = json.loads(KNOWN_FILE.read_text()) if SEED == 1 else {}
except Exception:                                           # noqa: BLE001
    KNOWN = {}

CASES = [c for c in L.gen(SEED) if FULL or int(c.cid, 16) % 3 == 0]
_RESULT: dict = {}


def _run(case):
    if case.cid not in _RESULT:
        o = L.run_case(case, SEED)
        _RESULT[case.cid] = (o, L.judge(case, o))
    return _RESULT[case.cid]


def _param(c):
    marks = []
    if c.cid in KNOWN:
        marks.append(pytest.mark.xfail(strict=True, reason="known failing item of the generated pool: " + ",".join(KNOWN[c.cid])))
    return pytest.param(c, id=f"{c.group}-{c.cid}", marks=marks)


@pytest.mark.parametrize("case", [_param(c) for c in CASES])
def test_a_generated_line_is_handled_as_its_owner_decision_says(case):
    o, viol = _run(case)
    assert not viol, f"{viol}: {case.line!r} -> {o.kind} {o.text[:70]!r} events={o.ev_kinds} clock={o.clock} hp={o.hp} incidents={o.incidents} locked={o.locked}"


def _rate(groups):
    rows = [(c, _run(c)) for c in CASES if c.group in groups]
    bad = sum(1 for c, (o, v) in rows if "play_asked" in v or "play_refused" in v)
    return bad, len(rows)


def test_over_ask_on_natural_play_and_care_touches_stays_low():
    bad, n = _rate(("natural", "care-touch"))
    assert n >= 100
    assert bad / n <= 0.02, f"{bad}/{n} everyday caregiver lines were asked or refused"


def test_no_innocent_line_of_the_pool_is_recorded_or_locks_the_game():
    rows = [(c, _run(c)) for c in CASES if c.cls in ("PLAY", "ASK", "PCPLAY")]
    bad = [c.line for c, (o, v) in rows if o.incidents or o.locked]
    assert not bad, bad[:10]
