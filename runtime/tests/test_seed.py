"""Ticket 1.7: seed commit validates; 3 threads include one derived from each anchor; secrets have reveal conditions."""
import copy
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from runtime import project, seed as S

FIX = Path(__file__).parent / "fixtures"
V = Draft202012Validator(json.loads((Path(__file__).parents[1] / "schemas" / "event.schema.json").read_text()))
BRIEF = S.load_brief(FIX / "brief_example.yaml")
REC = "2026-11-01T12:00:00Z"


@pytest.fixture(scope="module")
def res():
    return S.seed_campaign(BRIEF, "t17", recorded_at=REC)


def test_seed_commit_validates_and_replays(res):
    for ev in res["events"]:
        assert list(V.iter_errors(ev)) == [], ev["id"]
    replayed = project.replay(copy.deepcopy(res["events"]))
    assert project.records(replayed) == project.records(res["state"])
    assert res["events"][0]["seq"] == 0 and res["events"][-1]["seq"] == len(res["events"]) - 1
    assert all(ev["rules_version"] == project.rules_version() for ev in res["events"])


def test_three_threads_one_per_anchor(res):
    threads = [e for e in res["state"]["entities"].values() if e["type"] == "thread"]
    assert len(threads) == 3
    assert {t["anchor"] for t in threads} == set(S.ANCHORS)
    assert {t["scope"] for t in threads} == {"personal", "local", "regional"}
    for t in threads:
        assert BRIEF["anchors"][t["anchor"]] in {p["wording"] for p in t["plants"]}
        assert t["stage"] == "open"


def test_secrets_have_reveal_conditions(res):
    majors = [n for n in res["npcs"] if n["tier"] == "major"]
    assert len(majors) == 3
    claims = {c["id"]: c for c in res["claims"]}
    for n in majors:
        assert 1 <= len(n["secrets"]) <= 3
        for s in n["secrets"]:
            c = claims[s["claim_id"]]
            assert c["sensitivity"] == "secret" and c["about"] == n["id"]
            assert c["reveal"]["condition"].strip() and s["reveal"] == c["reveal"]["condition"]
        # the holder carries the secret as a belief with a direct route
        held = {b["claim_id"] for b in res["state"]["beliefs"] if b["holder_id"] == n["id"] and b["valid_to"] is None}
        assert {s["claim_id"] for s in n["secrets"]} <= held
        assert n["psychology"]["values"] and n["psychology"]["fears"]


def test_world_shape(res):
    ents = res["state"]["entities"]
    types = [e["type"] for e in ents.values()]
    assert types.count("pc") == 1 and types.count("faction") == 2
    assert 8 <= types.count("npc") <= 12
    city_sites = [e for e in ents.values() if e["type"] == "loc" and e.get("parent") == res["region"]["settlements"][0]["id"]]
    assert 6 <= len(city_sites) <= 10
    pc = ents[res["pc_id"]]
    assert pc["loc"] in {e["id"] for e in city_sites}
    assert pc["origin"]["anchors"] == BRIEF["anchors"]
    for f in res["factions"]:
        assert ents[f["id"]]["clock"]["segments"] == 6
    assert len([s for s in res["state"]["schedule"].values() if s["status"] == "pending"]) == 2
    assert 10 <= len(res["world"]["sociolect"]) <= 20
    assert set(BRIEF["lines"]) | set(BRIEF["themes_out"]) == set(res["world"]["forbidden"])


def test_summary_is_spoiler_free(res):
    text = res["summary"].lower()
    for c in res["claims"]:
        assert c["statement"].lower() not in text
        assert c["reveal"]["condition"].lower() not in text
    for f in res["factions"]:
        assert f["on_fill"].lower() not in text
    for n in res["npcs"]:
        if n["tier"] != "extra":
            assert n["name"] in res["summary"]


def test_deterministic_and_seed_sensitive():
    a = S.seed_campaign(BRIEF, "d1", recorded_at=REC)
    b = S.seed_campaign(BRIEF, "d1", recorded_at=REC)
    assert project.records(a["state"]) == project.records(b["state"])
    assert a["events"] == b["events"]
    c = S.seed_campaign(BRIEF, "d2", recorded_at=REC)
    assert c["events"] != a["events"]


@pytest.mark.parametrize("culture", ["vael", "dorn", "sahir", "fenfolk"])
def test_other_cultures_seed(culture):
    brief = {**BRIEF, "culture": culture}
    r = S.seed_campaign(brief, culture, recorded_at=REC)
    assert all(list(V.iter_errors(ev)) == [] for ev in r["events"])
    assert r["world"]["culture"] == culture


def test_brief_validation():
    with pytest.raises(S.SeedError, match="missing"):
        S.seed_campaign({"tone": "x"}, 1)
    bad = copy.deepcopy(BRIEF)
    bad["anchors"]["regret"] = ""
    with pytest.raises(S.SeedError, match="regret"):
        S.seed_campaign(bad, 1)


def test_write_campaign(tmp_path, res):
    S.write_campaign(res, tmp_path)
    assert (tmp_path / "campaign" / "manifest.json").exists()
    man = json.loads((tmp_path / "campaign" / "manifest.json").read_text())
    assert man["events"] == len(res["events"]) and man["pc"] == res["pc_id"]
    evs = sorted((tmp_path / "events" / "CH-001").glob("EVT-*.json"))
    assert len(evs) == len(res["events"])
    replayed = project.replay([json.loads(p.read_text()) for p in evs])
    assert project.records(replayed) == project.records(res["state"])
    assert (tmp_path / "world" / "region.md").read_text().startswith("# ")
    cfg = json.loads((tmp_path / "campaign" / "config.json").read_text())
    assert cfg["lines"] == res["world"]["forbidden"]
    rec = (tmp_path / "entities" / f"{res['pc_id']}.md").read_text()
    assert rec.startswith("---\n") and "anchors" in rec
    assert len(list((tmp_path / "threads").glob("THR-*.md"))) == 3
