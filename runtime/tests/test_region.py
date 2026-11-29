"""Ticket 1.6: routes form a connected graph; every location has a parent; map renders to Markdown."""
import pytest

from runtime import region as R

SEEDS = ["a", "b", "c", 1, 2, 3, "thornwick", "long seed with spaces"]


@pytest.mark.parametrize("seed", SEEDS)
def test_connected_and_parented(seed):
    reg = R.generate(seed)
    assert R.is_connected(reg)
    ids = {l["id"] for l in R.locations(reg)}
    assert len(ids) == len(R.locations(reg))
    for loc in R.locations(reg):
        assert loc["parent"] is not None
        assert loc["parent"] == reg["id"] or loc["parent"] in ids
    for r in reg["routes"]:
        assert r["a"] in ids and r["b"] in ids and r["a"] != r["b"]
        assert r["km"] > 0 and "foot" in r["hours"] and 0 <= r["danger"] <= 3


@pytest.mark.parametrize("seed", SEEDS)
def test_starting_city_has_6_to_10_sites(seed):
    city = R.starting_city(R.generate(seed))
    kinds = [x["kind"] for x in city["sites"]]
    assert 6 <= len(kinds) <= 10
    assert {"inn", "market", "gate"} <= set(kinds)


def test_deterministic():
    assert R.generate("same") == R.generate("same")
    assert R.generate("same") != R.generate("other")


def test_markdown_render():
    reg = R.generate("md")
    md = R.to_markdown(reg)
    assert md.startswith(f"# {reg['name']}")
    for loc in R.locations(reg):
        assert loc["name"] in md and loc["id"] in md
    assert "## Routes" in md and md.count("\n- ") >= len(reg["routes"])


def test_travel_and_neighbors():
    reg = R.generate("travel")
    s = reg["settlements"]
    assert R.travel_minutes(reg, s[0]["id"], s[0]["id"]) == 0
    for other in s[1:]:
        t = R.travel_minutes(reg, s[0]["id"], other["id"])
        assert t is not None and t > 0
    site = s[0]["sites"][0]
    assert R.settlement_of(reg, site["id"])["id"] == s[0]["id"]
    assert R.neighbors(reg, site["id"]) == R.neighbors(reg, s[0]["id"])
    assert R.parent_of(reg, site["id"]) == s[0]["id"]
    assert R.parent_of(reg, s[0]["id"]) == reg["id"]
    with pytest.raises(KeyError):
        R.parent_of(reg, "LOC-999999")


def test_first_loc_offset():
    reg = R.generate("off", first_loc=40)
    assert R.locations(reg)[0]["id"] == "LOC-000040"
    assert reg["next_loc"] == 40 + len(R.locations(reg))
