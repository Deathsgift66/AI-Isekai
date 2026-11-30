"""Wait-until phrases: "tomorrow" is the next calendar day; a clock time keeps its minutes."""
import pytest

from runtime import intent as I, mechanics as M


def _scope():
    return I.Scope(present=[], places=[], here={"id": "x", "name": "Here"})


def _parse(line):
    return I.parse(line, _scope())


class _W:
    """The little of a World that mechanics._wait reads."""
    def __init__(self, now):
        self.now = now
        self.state = {"entities": {}}
        self.pc = "pc"
        self.seed = "s"

    def template(self, *a, **k):
        return "time passes."

    def ent(self, _):
        return {"loc": "x"}


def _minutes(line, hhmm):
    h, m = map(int, hhmm.split(":"))
    it = _parse(line)
    assert isinstance(it, I.Intent) and it.verb == "wait", it
    from runtime import pacing as PACE
    orig = PACE.due_interrupt
    PACE.due_interrupt = lambda *a, **k: None
    try:
        out = M._wait(_W(10 * 1440 + h * 60 + m), it)
    finally:
        PACE.due_interrupt = orig
    return out.minutes


@pytest.mark.parametrize("line", ["I wait until tomorrow morning.", "I wait until the next day.", "I wait until tomorrow."])
def test_tomorrow_before_dawn_is_the_next_day(line):
    assert _minutes(line, "02:00") == 29 * 60
    assert _minutes(line, "20:00") == 11 * 60
    assert _minutes(line, "07:00") == 24 * 60


def test_plain_morning_unchanged():
    assert _minutes("I wait until morning.", "02:00") == 5 * 60
    assert _minutes("I wait until morning.", "20:00") == 11 * 60


@pytest.mark.parametrize("line,hhmm,want", [
    ("I wait until 21:30.", "20:00", 90), ("I wait until 9:30 pm.", "20:00", 90), ("I wait until 9:30pm.", "20:00", 90),
    ("I wait until 9 pm.", "20:00", 60), ("I wait until 21:30", "21:00", 30)])
def test_clock_times_keep_their_minutes(line, hhmm, want):
    assert _minutes(line, hhmm) == want


def test_ordinary_quantities_unaffected():
    assert _parse("I wait 2 hours.").minutes == 120
    assert _parse("I wait for 30 minutes.").minutes == 30
    assert _parse("I wait two and a half hours.").minutes == 150


@pytest.mark.parametrize("line", ["I wait until tomorrow at 9 pm.", "I wait until tomorrow at 21:00.", "I wait until the next day at 9 pm."])
def test_tomorrow_at_a_clock_time_is_the_next_days(line):
    it = _parse(line)
    assert it.until_part == "clock:21:00" and it.next_day, it
    assert _minutes(line, "20:00") == 25 * 60            # 20:00 -> 21:00 tomorrow, never 21:00 today (review)
    assert _minutes(line, "22:00") == 23 * 60
    assert _minutes(line, "02:00") == 43 * 60            # tomorrow is the next calendar day, as "until tomorrow morning"
    assert _minutes("I wait until 9 pm.", "20:00") == 60     # no "tomorrow": the next 21:00 to come round
