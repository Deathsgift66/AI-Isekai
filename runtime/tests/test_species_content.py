"""Phase 46 content: the playable peoples in rules/species.json are complete, bounded and consistent with each other."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SP = json.loads((ROOT / "rules" / "species.json").read_text())
S = SP["species"]


CORE = {"human", "high_elf", "wood_elf", "dark_elf", "dwarf", "halfling", "gnome", "orc", "goblin", "half_elf", "half_orc", "beastkin",
        "drakekin", "demonkin", "giantkin", "lizardfolk", "wingfolk", "merfolk", "vampire", "werewolf", "starborn", "fae", "oni"}


def test_every_species_is_humanoid_and_the_major_peoples_are_present():
    assert CORE <= set(S) and all(v["humanoid"] is True and v["id"] == k for k, v in S.items())
    assert SP["creation"]["default"] == "human"


def test_every_species_is_fully_described():
    for k, v in S.items():
        for f in ("name", "plural", "adjective", "summary", "body", "lifespan", "homelands", "society", "values", "faith",
                  "history", "naming", "traits", "stereotypes", "reception", "isekai", "backgrounds", "relations"):
            assert v.get(f), (k, f)
        assert len(v["history"]) >= 3 and len(v["backgrounds"]) == 3, k
        assert v["stereotypes"]["about_them"] and v["stereotypes"]["they_hold"], k
        assert v["lifespan"]["adult_at"] < v["lifespan"]["old_at"] < v["lifespan"]["years"], k
        assert len({b["id"] for b in v["backgrounds"]}) == 3 and all(b["text"] and b["lean"] for b in v["backgrounds"]), k


def test_traits_are_bounded_and_name_real_skills():
    skills = set(json.loads((ROOT / "rules" / "progression.json").read_text())["skill_names"])
    clamp = json.loads((ROOT / "rules" / "mechanics.json").read_text())["mod_total_clamp"]
    elements = set(json.loads((ROOT / "rules" / "disciplines.json").read_text())["elements"])
    for k, v in S.items():
        t = v["traits"]
        mods = t["skill_mods"]
        assert set(mods) <= skills and all(m in (-1, 1) for m in mods.values()), k
        up = sum(m for m in mods.values() if m > 0) + t.get("free_skill_bonus", 0) + t.get("kindred_skill_bonus", 0)
        down = -sum(m for m in mods.values() if m < 0)
        assert 1 <= up <= 2 and up <= clamp, (k, up)                  # nobody starts ahead by more than two steps
        assert down == (0 if k == "human" else 1), (k, down)          # humans: one free step and no penalty; others: two up, one down
        assert (up, down) == ((1, 0) if k == "human" else (2, 1)), (k, up, down)
        assert up - down == 1, k                                      # every species nets the same
        assert t["affinity"] is None or t["affinity"] in elements, k
        assert len(t["features"]) == 3 and len(t["burdens"]) >= 1, k
        ids = [x["id"] for x in t["features"] + t["burdens"]]
        assert len(ids) == len(set(ids)) and all(x["effect"] for x in t["features"] + t["burdens"]), k
        for b in v["backgrounds"]:
            assert set(b["lean"]) <= skills, (k, b["id"])


def test_relations_cover_every_other_species_with_a_reason():
    for k, v in S.items():
        assert set(v["relations"]) == set(S) - {k}, k
        assert all(r["attitude"] in (-2, -1, 0, 1, 2) and r["why"] for r in v["relations"].values()), k


def test_the_named_enmities_are_mutual_and_rest_on_recorded_history():
    for a, b in (("wood_elf", "dark_elf"), ("dwarf", "high_elf"), ("vampire", "starborn")):
        assert S[a]["relations"][b]["attitude"] == -2 and S[b]["relations"][a]["attitude"] == -2
    by = {h["id"]: h for h in SP["history"]}
    assert set(by["leaf_and_ash"]["between"]) == {"wood_elf", "dark_elf"} and set(by["deep_roads"]["between"]) == {"dwarf", "high_elf"}
    for h in SP["history"]:
        assert set(h["between"]) <= set(S) and h["what"] and h["years_ago"] > 0
    involved = {s for h in SP["history"] for s in h["between"]}
    assert involved == set(S)                                         # every people has a place in the shared history


def test_beastkin_kindreds_name_real_skills():
    skills = set(SP["skills"])
    assert {k["skill"] for k in S["beastkin"]["kindreds"].values()} <= skills and len(S["beastkin"]["kindreds"]) >= 4


def test_every_people_has_a_home_a_headcount_and_the_tropes_it_meets():
    total = 0
    for k, v in S.items():
        h, p = v["habitat"], v["population"]
        assert all(h.get(f) for f in ("terrain", "dwellings", "settlement", "found_in_human_towns")) and "hidden_by" in h, k
        assert p["rarity"] in ("common", "uncommon", "rare", "very_rare") and p["group"] and p["limits"], k
        assert 3 <= len(v["tropes"]) <= 6, k
        total += p["per_thousand_in_a_human_town"]
    assert abs(total - 1000) < 1e-6                                  # a typical human-lands town, per thousand
    assert S["human"]["population"]["per_thousand_in_a_human_town"] >= 800


def test_the_dangerous_peoples_are_few_and_hidden():
    for k in ("vampire", "werewolf", "fae"):
        p = S[k]["population"]
        assert p["rarity"] == "very_rare" and p["per_thousand_in_a_human_town"] < 1 and S[k]["habitat"]["hidden_by"], k
    order = {"common": 0, "uncommon": 1, "rare": 2, "very_rare": 3}
    for k, v in S.items():                                           # rarity agrees with the headcount
        n, r = v["population"]["per_thousand_in_a_human_town"], order[v["population"]["rarity"]]
        assert (n >= 20) == (r == 0) and (n < 1) == (r == 3), (k, n, v["population"]["rarity"])


def test_classic_homes_are_where_players_expect_them():
    want = {"wood_elf": ("tree-house", "illusion"), "dark_elf": ("below the surface", "fungus"), "dwarf": ("mountain",),
            "halfling": ("burrow",), "goblin": ("warren",), "fae": ("hill",), "merfolk": ("reef", "shoal"), "wingfolk": ("eyrie",),
            "lizardfolk": ("stilt",), "vampire": ("coven",), "werewolf": ("pack",)}
    for k, words in want.items():
        text = json.dumps([S[k]["habitat"], S[k]["population"], S[k]["homelands"], S[k]["society"]]).lower()
        assert any(w in text for w in words), (k, words)
