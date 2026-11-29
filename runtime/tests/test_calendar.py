import pytest

from runtime import calendar as cal

D = 1440
# Expected strings worked out by hand from rules/calendar.json (12 x 30-day months, 7-day week, epoch 412).
GOLDEN = [
    (0, "Moonday, 1 Thaw 412, deep night (00:00)"),
    (480, "Moonday, 1 Thaw 412, morning (08:00)"),
    (299, "Moonday, 1 Thaw 412, deep night (04:59)"),
    (300, "Moonday, 1 Thaw 412, dawn (05:00)"),
    (1439, "Moonday, 1 Thaw 412, night (23:59)"),
    (29 * D + 720, "Tyrday, 30 Thaw 412, midday (12:00)"),
    (30 * D, "Midweek, 1 Seedfall 412, deep night (00:00)"),
    (359 * D + 1260, "Midweek, 30 Thinlight 412, night (21:00)"),
    (360 * D, "Thornday, 1 Thaw 413, deep night (00:00)"),
    (6 * D + 1019, "Restday, 7 Thaw 412, afternoon (16:59)"),
    (6 * D + 1020, "Restday, 7 Thaw 412, evening (17:00)"),
    (7 * D + 839, "Moonday, 8 Thaw 412, midday (13:59)"),
    (7 * D + 840, "Moonday, 8 Thaw 412, afternoon (14:00)"),
    (100 * D + 419, "Midweek, 11 Bloom 412, dawn (06:59)"),
    (212 * D + 545, "Midweek, 3 Reaping 412, morning (09:05)"),
    (720 * D, "Restday, 1 Thaw 414, deep night (00:00)"),
    (1000 * D + 1300, "Restday, 11 Deepwinter 414, night (21:40)"),
    (45 * D + 300, "Thornday, 16 Seedfall 412, dawn (05:00)"),
    (333 * D + 1259, "Freyday, 4 Thinlight 412, evening (20:59)"),
    (180 * D + 720, "Market, 1 Harvest 412, midday (12:00)"),
]


@pytest.mark.parametrize("t,expect", GOLDEN)
def test_fmt_golden(t, expect):
    assert cal.fmt(t) == expect


def test_stub():
    assert cal.fmt_stub(212 * D + 545) == "d212"


def test_negative_t_rejected():
    with pytest.raises(ValueError):
        cal.fmt(-1)


def test_seasons():
    assert [cal.season(d) for d in (0, 89, 90, 180, 270, 359)] == ["spring", "spring", "summer", "autumn", "winter", "winter"]


def test_weather_pure_and_persistent():
    for d in range(0, 720):
        assert cal.weather("abc", d) == cal.weather("abc", d)
    # within a spell (same season) the sky holds
    for d in range(0, 87, 3):
        assert len({cal.weather("abc", d + i)["state"] for i in range(3)}) == 1
    # states come from the season table; temperature stays near the norm
    for d in range(0, 720, 7):
        w = cal.weather(9, d)
        table = cal.CAL["weather"]["seasons"][w["season"]]
        assert w["state"] in {s for s, _ in table["states"]}
        assert abs(w["temp_c"] - table["temp_c"]) <= 3


def test_weather_depends_on_seed():
    a = [cal.weather("a", d)["state"] for d in range(0, 360, 3)]
    b = [cal.weather("b", d)["state"] for d in range(0, 360, 3)]
    assert a != b
