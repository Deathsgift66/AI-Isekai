"""Builder of fixtures/p1_mixed_play_base.json (test_p1_mixed_play.py): three seeds, the sixty fixed lines, one row per turn.

Why it exists: the fixture had no builder in the repository. Phase 65 (/review) added `runtime/supersede.py` to
`project.REPLAY_CODE`, so `rules_version` changed and with it every event's stamp, and therefore the `state` hash of every row.
This builder was reconstructed from the test's own row recipe (kind, event kinds, a hash of event kinds and payloads, a hash of
the projected state, the shown text) under the test's own conditions (patch_clock, CONFIRM_RISKY_DEFAULT True, the p1 brief).
Before regenerating, ordinary play was compared with the base (f1ac616) with `rules_version` and `presentation_version` masked:
every event, state, scene, response and index row identical (digest 0892c44474c1e310 on both sides); the regeneration changed the
180 `state` hashes and nothing else (docs/systems/65_review.md, "Rulings changed"). The line list is kept as committed.

    python3 -m runtime.tests.fixtures.build_p1_mixed_play
"""
from __future__ import annotations

import hashlib
import itertools
import json
import time
from pathlib import Path

from runtime import llm, narration as N, security as SEC, turn as TURN
from runtime.tests.p1_util import BRIEF
from runtime.tests.test_p01_narration import NOW

OUT = Path(__file__).parent / "p1_mixed_play_base.json"


def _h(x) -> str:
    return hashlib.sha256(json.dumps(x, sort_keys=True, default=str).encode()).hexdigest()[:16]


def build() -> dict:
    old = json.loads(OUT.read_text())
    t, real = itertools.count(), time.time
    saved = (time.time, SEC.SR["turns_per_minute"], TURN.CONFIRM_RISKY_DEFAULT)
    time.time = lambda: real() + 30 * next(t)                       # as p1_util.patch_clock
    SEC.SR["turns_per_minute"], TURN.CONFIRM_RISKY_DEFAULT = 10 ** 9, True
    try:
        out = {"lines": old["lines"], "seeds": {}}
        for seed in sorted(old["seeds"]):
            g = TURN.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)
            rows = []
            for line in old["lines"]:
                seq0 = g.state["seq"]
                r = g.play(line)
                evs = list(g.store.events(seq0 + 1))
                rows.append({"kind": r.kind, "kinds": [e["kind"] for e in evs], "events": _h([[e["kind"], e["payload"]] for e in evs]),
                             "state": _h(g.state), "text": r.text})
            out["seeds"][seed] = rows
        return out
    finally:
        time.time, SEC.SR["turns_per_minute"], TURN.CONFIRM_RISKY_DEFAULT = saved


if __name__ == "__main__":
    OUT.write_text(json.dumps(build(), indent=0))                  # the committed layout: one value per line
    print(f"wrote {OUT}")
