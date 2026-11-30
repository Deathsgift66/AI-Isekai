"""Synthetic CLI tests with isolated repository dependencies and real SQLite."""
import json
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import npc_library as cli
from production_contracts import Contract, ReservationStore
from production_contracts import RUBRIC as _RUBRIC
RUBRIC_PASS = {"scores": dict(_RUBRIC), "score_total": sum(_RUBRIC.values())}


class BatchCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = self.root / "roster" / "reservations.sqlite3"
        self.contracts = {r: Contract(r, "occupational", 1, "people", (), (), r, reviewed=True)
                          for r in ("baker", "guard")}
        self.candidates = self.root / "candidates.json"
        self.candidates.write_text(json.dumps([
            {"id": r, "identity": {"roles": [r], "species": "human", "full_name": r + " Vale",
                                   "preferred_name": r, "placement": {"requires": []}}}
            for r in self.contracts]))
        self.world = self.root / "world.json"
        (self.root / "rules").mkdir()
        species = self.root / "rules/species.json"
        species.write_text(json.dumps({"species": {"human": {"lifespan": {"adult_at": 18}}}}))
        catalog = self.root / "assets/npc_library/v1/role_catalog.json"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({"sections": [{"roles": [{"requires": []}]}]}))
        registry = self.root / "rules/world_capabilities.json"
        registry.write_text(json.dumps({"version": 1, "features": {}}))
        self.world.write_text(json.dumps({"version": 1, "status": "approved", "world_id": "fixture",
            "author": "author", "reviewer": "reviewer", "reviewed_at": "fixture", "setting_evidence": "fixture",
            "allowed_species": ["human"], "enabled_features": [],
            "species_sha256": hashlib.sha256(species.read_bytes()).hexdigest(),
            "capabilities_sha256": hashlib.sha256(registry.read_bytes()).hexdigest()}))
        funcs = dict(ROOT=self.root, REPO=self.root, UNIT_DIR=self.root / "roster" / "units",
                     load_contracts=lambda root: self.contracts, validate=lambda *a, **k: ([], []),
                     _json=lambda p: json.loads(p.read_text()), reservation_path=lambda: self.db,
                     read_reviews=lambda root: {}, load_characters=lambda *args: {},
                     species_rules=lambda: {"human": {"lifespan": {"adult_at": 18}}})
        patcher = patch.multiple(cli, **funcs)
        patcher.start()
        self.addCleanup(patcher.stop)

    def auth(self, cap=80):
        path = self.root / "reviews" / "pilot_authorization.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"status": "approved", "owner": "fixture",
                                    "contracts": {r: r for r in self.contracts}, "max_profiles": cap}))

    def plan(self, reserve=False, unit="u00001"):
        return cli.plan_reviewed_batch({"baker": 1, "guard": 1}, unit, self.candidates, reserve, self.world)

    def test_preview_no_files(self):
        self.assertEqual(len(self.plan()), 2)
        self.assertFalse(self.db.exists())

    def test_reserve_writes_world_bound_rows_then_close_counts(self):
        import sqlite3
        import shutil
        import production_ledger as ledger
        from production_contracts import digest
        shutil.copy(Path(cli.__file__).with_name("style.json"), self.root / "style.json")
        rows = self.plan(True)
        self.assertEqual({r["identity"] for r in rows}, {"baker", "guard"})
        self.assertTrue(all(r["deployable"] for r in rows))
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT world_id, kind FROM unit_bindings WHERE unit='u00001'").fetchone(),
                             ("fixture", "batch"))
            self.assertEqual(con.execute("SELECT COUNT(*) FROM reservations WHERE status='open'").fetchone()[0], 2)
        # A changed world policy cannot reserve against units bound to the old one.
        policy = json.loads(self.world.read_text())
        self.world.write_text(json.dumps({**policy, "setting_evidence": "revised"}))
        with self.assertRaisesRegex(ValueError, "stale world policy"):
            self.plan(True, "u00002")
        with self.assertRaisesRegex(ValueError, "stale world policy"):
            cli.close_units(["u00001"], self.world)
        self.world.write_text(json.dumps(policy))
        profiles = {}
        for r in ("baker", "guard"):
            profiles[r] = {"id": r, "unit": "u00001", "status": "complete", "visuals": {"variants": []},
                           "identity": {"roles": [r], "species": "human", "age": 30, "life_stage": "adult",
                                        "full_name": r + " Vale", "preferred_name": r, "placement": {"requires": []}},
                           "appearance": {"apparent_age": 30}}
        reviews = {cid: {"character_id": cid, "status": "approved", **RUBRIC_PASS, "author": "a", "reviewer": "b", "timestamp": "t",
                         "content_hash": digest(p), "contracts": {cid: cid}, "findings": [], "evidence": []}
                   for cid, p in profiles.items()}
        with patch.multiple(cli, load_characters=lambda *a: profiles, validate=lambda *a, **k: ([], []),
                            read_reviews=lambda root: {}):
            with self.assertRaisesRegex(ValueError, "approved reservations"):
                cli.close_units(["u00001"], self.world)       # no independent reviews yet
        with patch.multiple(cli, load_characters=lambda *a: profiles, validate=lambda *a, **k: ([], []),
                            read_reviews=lambda root: reviews):
            cli.close_units(["u00001"], self.world)
        led = ledger.closed_ledger(self.db)
        self.assertEqual(set(led), {"baker", "guard"})
        self.assertIn("character_review_passed", led["baker"]["stages"])
        self.assertNotIn("primary_portrait_approved", led["baker"]["stages"])
        self.assertEqual(set(ledger.counted(profiles, led, self.contracts, "fixture")), {"baker", "guard"})

    def test_unrelated_draft_does_not_block(self):
        draft = {"id": "npc-draft", "unit": "", "identity": {"roles": ["other"], "species": "pack:x"}}
        with patch.multiple(cli, load_characters=lambda *a: {"npc-draft": draft},
                            validate=lambda *a, **k: (["npc-draft: schema /x: bad"], [])):
            self.assertEqual(len(self.plan()), 2)

    def test_missing_world_policy_rejected(self):
        with self.assertRaisesRegex(ValueError, "reviewed world policy"):
            cli.plan_reviewed_batch({"baker": 1}, "u00001", self.candidates)
        self.assertFalse(self.db.exists())

    def test_unsupported_placement_feature_rejected(self):
        rows = json.loads(self.candidates.read_text())
        rows[0]["identity"]["placement"]["requires"] = ["guild"]
        self.candidates.write_text(json.dumps(rows))
        with self.assertRaisesRegex(ValueError, "unsupported world feature"):
            self.plan()
        self.assertFalse(self.db.exists())

    def test_unbound_reservations_rejected(self):
        self.db.parent.mkdir(parents=True)
        store = ReservationStore(self.db)
        try:
            store.reserve("u00002", [{"identity": "old", "role": "baker", "full_name": "Old Vale",
                "preferred_name": "Old"}], self.contracts, {})
        finally:
            store.close()
        before = self.db.read_bytes()
        with self.assertRaisesRegex(ValueError, "lack verified world binding"):
            self.plan()
        self.assertEqual(self.db.read_bytes(), before)

    def test_single_role_uses_same_world_validation(self):
        self.assertEqual(len(cli.plan_reviewed("baker", "u00001", self.candidates, 1, False, self.world)), 1)
        with self.assertRaisesRegex(ValueError, "reviewed world policy"):
            cli.plan_reviewed("baker", "u00001", self.candidates, 1)


if __name__ == "__main__":
    unittest.main()
