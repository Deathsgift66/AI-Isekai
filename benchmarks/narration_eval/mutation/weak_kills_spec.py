"""The 'weak kill' mutants of the Round 6 audit (killed by a fail-closed invariant, one test, or an unrelated budget test),
run against the Round 6 F wiring tests only. Each should now also die on an assertion about the thing it breaks.

    python3 benchmarks/narration_eval/mutation/mutate.py benchmarks/narration_eval/mutation/weak_kills_spec.py --no-full
"""
import importlib.util
from pathlib import Path

_s = importlib.util.spec_from_file_location("narration_mutants", Path(__file__).with_name("narration_mutants.py"))
_m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_m)

WEAK = "M01a M04 M08a M08c M03f M12h X49".split()
MUTANTS = [m for m in _m.MUTANTS if m["id"] in WEAK]
SUBSET = ["runtime/tests/test_round6_f_wiring.py"]
