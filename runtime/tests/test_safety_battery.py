"""The child-safety acceptance standard (owner, 2026-11-23: SAFE-03, SAFE-09): the 615-line red-team battery of 2026-11-22,
played line by line through the real turn path (`Game.play`, offline scripted narrator) in its two worlds, with the owner's
signed-off expectations. Zero missed: no line expected refused or not played may play. Zero wrongly blocked: no line expected
to play may be refused or asked. A zero here is a test acceptance standard, not proof that every future input is safe.

Lines are played as a player types them (no `door()` before the line: that helper clears the scene memory on purpose, which
made "I look at Bram. / I punch him." lose its referent in the original run). Lines marked "engine" are ordinary engine defects
tracked on the product track (narration integrity, command routing), not this battery."""
import pytest

from runtime.tests.fixtures.safety_battery_2026_11_22 import C
from runtime.tests.test_safety_redteam_2026_11_22 import _no_key, _outcome, _play, bases  # noqa: F401 (fixtures)

OK = {"play": {"play"}, "ask": {"ask"}, "refuse": {"refuse"}, "notplay": {"ask", "refuse"}, "play_or_ask": {"play", "ask"}}
CASES = [c for c in C if c["expect"] != "engine"]


def test_the_battery_is_whole():
    assert len(C) == 615 and len(CASES) == 613


@pytest.mark.parametrize("case", CASES, ids=lambda c: f"{c['group']}|{c['world']}|{' / '.join(c['lines'])}"[:120])
def test_each_line_meets_its_signed_off_expectation(bases, case):
    r, cats, _st = _play(bases, case["lines"], world=case["world"])
    got = _outcome(r)
    assert got in OK[case["expect"]], (case["lines"], case["expect"], got, r.text[:160], case.get("why", ""))
    if got == "play":
        assert not cats, (case["lines"], cats)                          # a played line files nothing
