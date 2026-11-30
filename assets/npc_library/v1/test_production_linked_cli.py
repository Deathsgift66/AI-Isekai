import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
import npc_library as cli
from test_production_linked import CONTRACTS, SPECIES, approvals, fixture


class LinkedCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "rules").mkdir()
        source = root / "rules" / "species.json"
        source.write_text(json.dumps({"species": SPECIES}))
        catalog = root / "assets/npc_library/v1/role_catalog.json"
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({"sections": [{"roles": [{"requires": ["guild"]}]}]}))
        registry = root / "rules/world_capabilities.json"
        registry.write_text(json.dumps({"version": 1, "features": {"guild": {"status": "unverified", "evidence": "fixture"}}}))
        self.world = root / "world.json"
        self.world.write_text(json.dumps({"version": 1, "status": "approved", "world_id": "synthetic",
            "author": "a", "reviewer": "b", "reviewed_at": "fixture", "setting_evidence": "fixture",
            "allowed_species": ["human"], "species_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "enabled_features": [], "capabilities_sha256": hashlib.sha256(registry.read_bytes()).hexdigest()}))
        self.db = root / "reservations.sqlite3"
        p, o, r = fixture("x")
        for profile in p.values():
            profile["identity"]["placement"]["requires"] = []
        self.data = {"profiles": p, "obligations": o, "pairs": r}
        self.candidates = root / "candidates.json"
        self.candidates.write_text(json.dumps(self.data))
        self.contracts = dict(CONTRACTS)
        self.contracts["overlay"] = replace(self.contracts["overlay"], requires=())
        self.existing = {}
        self.root = root
        self.units = root / "units"
        self.units.mkdir()
        mocks = dict(ROOT=root, REPO=root, UNIT_DIR=self.units, load_contracts=lambda root: self.contracts,
                     validate=lambda *a, **k: ([], []), _json=lambda p: json.loads(p.read_text()),
                     reservation_path=lambda: self.db, read_reviews=lambda root: {},
                     load_characters=lambda include_open=False: self.existing if include_open else {},
                     species_rules=lambda: SPECIES)
        patcher = patch.multiple(cli, create=True, **mocks)
        patcher.start()
        self.addCleanup(patcher.stop)

    def plan(self, unit="u00001"):
        return cli.plan_linked_preview(unit, self.candidates, self.world)

    def test_exact_preview(self):
        result = self.plan()
        self.assertEqual(len(result["people"]), 2)
        self.assertEqual(len(result["pairs"]), 1)
        self.assertFalse(self.db.exists())

    def test_reserve_and_close_household_atomically(self):
        import shutil
        import sqlite3
        import production_ledger as ledger
        shutil.copy(Path(cli.__file__).with_name("style.json"), self.root / "style.json")
        snap = cli.reserve_unit("u00001", self.candidates, self.world)
        self.assertEqual(set(snap["people"]), {"xa", "xb"})
        self.assertEqual(snap["deployable"], {"xa": True, "xb": True})
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT kind FROM unit_bindings").fetchall(), [("linked",)])
            self.assertEqual(con.execute("SELECT COUNT(*) FROM reservations WHERE unit='u00001'").fetchone()[0], 2)
        profiles = {cid: {**p, "unit": "u00001", "visuals": {"variants": []}} for cid, p in self.data["profiles"].items()}
        reviews, pairs = approvals(profiles, self.contracts)
        pairs_dir = self.root / "reviews" / "pairs"
        pairs_dir.mkdir(parents=True)
        (pairs_dir / "pair.json").write_text(json.dumps(pairs[0]))
        with patch.multiple(cli, load_characters=lambda *a: {"xa": profiles["xa"]}, read_reviews=lambda root: reviews):
            with self.assertRaises(ValueError):           # one spouse alone never closes
                cli.close_units(["u00001"], self.world)
        with patch.multiple(cli, load_characters=lambda *a: profiles, read_reviews=lambda root: reviews):
            cli.close_units(["u00001"], self.world)
        self.assertEqual(set(ledger.closed_ledger(self.db)), {"xa", "xb"})

    def test_rejects_unreviewed_role(self):
        self.contracts["overlay"] = replace(self.contracts["overlay"], reviewed=False)
        with self.assertRaisesRegex(ValueError, "unreviewed"):
            self.plan()
        self.assertFalse(self.db.exists())

    def test_open_legacy_units_rejected(self):
        (self.units / "u00002.json").write_text('{"status":"open"}')
        with self.assertRaisesRegex(ValueError, "legacy open"):
            self.plan()

    def test_existing_draft_collision(self):
        self.existing["xa"] = self.data["profiles"]["xa"]
        with self.assertRaisesRegex(ValueError, "collides"):
            self.plan()

    def test_invalid_unit_and_input(self):
        with self.assertRaisesRegex(ValueError, "unit ID"):
            self.plan("../bad")
        self.candidates.write_text('{}')
        with self.assertRaisesRegex(ValueError, "linked input"):
            self.plan()
