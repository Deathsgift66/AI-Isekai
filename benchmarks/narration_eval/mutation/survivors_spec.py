"""The 30 mutants that survived the Round 6 audit (MUT), run against the Round 6 F wiring tests only.

    python3 benchmarks/narration_eval/mutation/mutate.py benchmarks/narration_eval/mutation/survivors_spec.py --no-full --jobs 3

Every survivor must be KILLED by runtime/tests/test_round6_f_wiring.py (stage 'subset'); the full suite is not needed to
prove a kill because the new file is the only thing run. `--only` takes a comma-separated subset of ids.
"""
import importlib.util
from pathlib import Path

_s = importlib.util.spec_from_file_location("narration_mutants", Path(__file__).with_name("narration_mutants.py"))
_m = importlib.util.module_from_spec(_s)
_s.loader.exec_module(_m)

SURVIVORS = ("M01c M02b M03c M03g M05e M05f2 M07b M08b M08d M09a M09b M10b M10c M11a M12i M17b M17c M20 "
             "X02 X04 X09 X25 X26 X27 X29 X30 X31 X32 X46 X48").split()
MUTANTS = [m for m in _m.MUTANTS if m["id"] in SURVIVORS]
SUBSET = ["runtime/tests/test_round6_f_wiring.py"]
assert len(MUTANTS) == len(SURVIVORS) == 30
