"""The NPC template library (assets/npc_library/v1, docs/systems/66_npc_library.md) validates, its generated index is
current, and it stays outside everything replay reads."""
import importlib.util
import json
from pathlib import Path

from runtime import project

ROOT = Path(__file__).resolve().parents[2] / "assets" / "npc_library" / "v1"
_spec = importlib.util.spec_from_file_location("npc_library", ROOT / "npc_library.py")
LIB = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LIB)


def test_library_validates():
    errors, _ = LIB.validate()
    assert errors == []


def test_manifest_and_coverage_are_current():
    man, cov = LIB.manifest(write=False)
    assert json.loads((ROOT / "manifest.json").read_text()) == json.loads(json.dumps(man))
    assert json.loads((ROOT / "coverage.json").read_text()) == json.loads(json.dumps(cov))
    assert man["image_specs"] == sum(e["variants"] for e in man["entries"])


def test_minors_are_pg_and_images_are_reviewed():
    sp, st = LIB.species_rules(), LIB.style()
    for c in LIB.load_characters().values():
        vis = c["visuals"]["variants"]
        assert not LIB.visual_findings(c, st), c["id"]
        assert all(v["status"] != "not_generated" or v["asset"] is None for v in vis), c["id"]
        if LIB.is_minor(c, sp):
            assert c["rating"] == "PG" and all(v["rating"] == "PG" for v in vis), c["id"]


def test_export_expands_every_reference():
    st = LIB.style()
    c = {"id": "npc-test", "revision": 1, "identity": {"full_name": "Test", "gender": "female", "species": "human"},
         "appearance": {"master": "Test portrait", "apparent_age": 30, "height_cm": 170, "species_features": "human", "marks": []},
         "visuals": {"style": "default", "variants": [{"id": "npc-test.v01", "slot": "master_portrait", "canon": "established",
         "clothing": "wool tunic", "environment": "plain wall", "pose": "standing", "expression": "neutral", "framing": "portrait",
         "lighting": "soft", "constraints": ["same face"], "negative": [], "rating": "PG", "status": "not_generated", "asset": None}]}}
    job = LIB.expand(c, c["visuals"]["variants"][0], st)
    assert c["appearance"]["master"] in job["prompt"] and st["styles"]["default"]["prompt"] in job["prompt"]
    assert job["status"] == "not_generated" and job["asset"] is None and "$ref" not in json.dumps(job)
    assert job["storage"] == "cloudflare_r2" and job["r2_key"] == f"prefabs/npcs/{c['id']}/rev{c['revision']}/pg/{job['variant_id']}.webp"
    assert "requires_opt_in" not in job
    for c in LIB.load_characters().values():
        for v in c["visuals"]["variants"]:
            j = LIB.expand(c, v, st)
            assert "requires_opt_in" not in j and v["rating"] in ("PG", "PG-13") and "/r/" not in j["r2_key"]


def test_no_image_files_in_the_library():
    assert not [p for p in ROOT.rglob("*") if p.suffix.lower() in LIB.IMAGE_SUFFIXES]


def test_library_is_outside_replay():
    assert not any("npc_library" in str(p) for p in (*project.REPLAY_RULES, *project.REPLAY_CODE))
    assert not any("npc_library" in p.read_text(encoding="utf-8") for p in (ROOT.parents[2] / "runtime").glob("*.py"))


def test_catalog_ids_are_unique_and_planner_fails_closed(tmp_path, monkeypatch):
    import pytest
    ids = [r["id"] for s in LIB.catalog()["sections"] for r in s["roles"]]
    assert len(ids) == len(set(ids)) == 1991
    monkeypatch.setattr(LIB, "UNIT_DIR", tmp_path)
    with pytest.raises(ValueError, match="disabled"):
        LIB.plan(3, 8, None)
    assert not list(tmp_path.iterdir())


def test_eight_image_standard():
    from jsonschema import Draft202012Validator
    slots = ["master_portrait", "occupation", "daily_life", "personal_hobby", "emotional", "social_environmental",
             "alternative_appearance", "signature_scene"]
    st = LIB.style()
    assert [s["id"] for s in st["slots"]] == slots
    assert [s["n"] for s in st["slots"]] == list(range(1, 9))
    schema = json.loads((ROOT / "schema" / "character.schema.json").read_text())
    Draft202012Validator.check_schema(schema)
    variants = schema["properties"]["visuals"]["properties"]["variants"]
    assert variants["maxItems"] == 8
    assert variants["items"]["properties"]["slot"]["enum"] == slots



def test_primary_reference_gate():
    import copy
    import hashlib
    import pytest
    st = LIB.style()
    c = {"id": "npc-test", "revision": 1,
         "identity": {"full_name": "Test", "gender": "female", "species": "human"},
         "appearance": {"master": "Test portrait", "apparent_age": 30, "height_cm": 170, "species_features": "human", "marks": []},
         "visuals": {"style": "default", "variants": []}}
    for slot in st["slots"]:
        c["visuals"]["variants"].append({"id": f"npc-test.v{slot['n']:02d}", "slot": slot["id"], "canon": "hypothetical",
           "clothing": "wool tunic", "environment": "plain wall", "pose": "standing", "expression": "neutral", "framing": "portrait",
           "lighting": "soft", "constraints": ["same face"], "negative": [], "rating": "PG", "status": "not_generated", "asset": None})
    primary, *derivatives = c["visuals"]["variants"]
    job, ref = LIB.prepare_referenced_job(c, primary, st)
    assert not job["requires_primary_reference"] and ref is None
    # Synthetic bytes test provenance checks, not image decoding or visual approval.
    data = b"test image bytes"
    record = {**LIB.primary_reference_identity(c, st), "status": "approved", "reviewer": "independent-reviewer", "author": "generator", "reviewed_at": "2026-11-25T00:00:00Z",
              "image_sha256": hashlib.sha256(data).hexdigest()}
    for v in derivatives:
        job, ref = LIB.prepare_referenced_job(c, v, st, approved_record=record, primary_bytes=data)
        assert job["requires_primary_reference"] and ref == data
        assert job["primary_reference"]["variant_id"] == primary["id"]
        for bad_record, bad_bytes in [(None, data), ({**record, "status": "rejected"}, data), ({**record, "author": record["reviewer"]}, data), ({**record, "reviewed_at": None}, data),
                                       ({**record, "npc_id": "npc-other"}, data), ({**record, "revision": 2}, data),
                                       ({**record, "style_sha256": "old"}, data), ({**record, "variant_id": v["id"]}, data),
                                       (record, None), (record, b"wrong bytes")]:
            with pytest.raises(ValueError):
                LIB.prepare_referenced_job(c, v, st, approved_record=bad_record, primary_bytes=bad_bytes)
    changed = copy.deepcopy(c)
    changed["appearance"]["master"] = "changed face"
    with pytest.raises(ValueError):
        LIB.prepare_referenced_job(changed, changed["visuals"]["variants"][1], st, approved_record=record, primary_bytes=data)
    with pytest.raises(ValueError):
        LIB.prepare_referenced_job(c, primary, st, approved_record=record, primary_bytes=data)


def test_canonical_npc_path_and_legacy_discovery(tmp_path, monkeypatch):
    import pytest
    root = tmp_path / "NPC"
    legacy = tmp_path / "characters"
    monkeypatch.setattr(LIB, "CHAR_DIR", root)
    monkeypatch.setattr(LIB, "LEGACY_CHAR_DIR", legacy)
    monkeypatch.setattr(LIB, "open_units", lambda: set())
    role = next(iter(LIB.roles()))
    c = {"id": "npc-example-name", "identity": {"full_name": "Example Name", "roles": [role]}}
    path = LIB.char_path(c)
    assert path.relative_to(root).parts[-2:] == ("Example Name", "npc-example-name.json")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(c))
    assert LIB.load_characters()[c["id"]]["_path"] == path
    legacy.mkdir()
    (legacy / "duplicate.json").write_text(json.dumps(c))
    with pytest.raises(ValueError, match="duplicate character ID"):
        LIB.load_characters()
    c["identity"]["full_name"] = "../escape"
    with pytest.raises(ValueError, match="unsafe"):
        LIB.char_path(c)


def test_visual_style_rejects_reference_policy_drift(tmp_path, monkeypatch):
    import pytest
    st = LIB.style()
    monkeypatch.setattr(LIB, "ROOT", tmp_path)
    st["slots"][1]["requires_primary_reference"] = False
    (tmp_path / "style.json").write_text(json.dumps(st))
    with pytest.raises(ValueError, match="invalid canonical visual standard"):
        LIB.style()


def test_hair_colour_checked_per_field_and_never_in_negatives():
    app = {"master": "She keeps her red hair short.", "look": {"hair": "red", "eyes": None, "build": None, "mark": None}}
    variant = {"clothing": "a coat in black", "pose": "hair tied back", "negative": ["blonde hair", "black hair"]}
    assert LIB._look_contradiction("a coat in black hair tied back", app["look"])     # the old joined-text false positive
    assert LIB.look_finding(app, [variant]) is None
    assert LIB.look_finding(app, [{**variant, "pose": "black hair tied back"}])


def test_coverage_counts_only_closed_world_bound_units(tmp_path, monkeypatch):
    monkeypatch.setattr(LIB, "reservation_path", lambda: tmp_path / "none.sqlite3")
    cov = LIB.coverage({})
    assert cov["filled"] == 0 and cov["visual_filled"] == 0 and "world_id" in cov
    row = cov["sections"][0]["roles"][0]
    assert {"filled", "visual_filled", "deployable"} <= set(row)
    gated = [r for s in cov["sections"] for r in s["roles"] if not r["deployable"]]
    assert gated and all(LIB.roles()[r["id"]]["requires"] for r in gated)
