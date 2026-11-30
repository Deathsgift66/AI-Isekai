"""Regression checks for the fail-closed NPC production foundation.

Run: python -m unittest discover -s assets/npc_library/v1 -p 'test_production_foundation.py'
"""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("npc_library", Path(__file__).with_name("npc_library.py"))
npc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(npc)


class ProductionFoundation(unittest.TestCase):
    def test_contract_reconciliation(self):
        self.assertEqual(len(npc.roles()), 1991)
        self.assertEqual(npc.contract_findings(), [])

    def test_normalized_names(self):
        self.assertEqual(npc.normalized_name("  Ａda  Vale "), npc.normalized_name("ada vale"))

    def test_duplicate_id_in_open_unit_is_not_hidden(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, unit in (("a", "open"), ("b", "closed")):
                (root / (name + ".json")).write_text(json.dumps({"id": "same", "unit": unit}))
            with patch.object(npc, "CHAR_DIR", root), patch.object(npc, "LEGACY_CHAR_DIR", root / "legacy"), patch.object(npc, "open_units", return_value={"open"}):
                with self.assertRaisesRegex(ValueError, "duplicate character ID"):
                    npc.load_characters()

    def test_unknown_maturity_fails_closed(self):
        c = {"identity": {"species": "pack:unknown", "age": 500, "life_stage": "adult"},
             "appearance": {"apparent_age": 30}}
        self.assertTrue(npc.is_minor(c, {}))

    def test_pair_tags_alone_never_count(self):
        rid = next(k for k, v in npc.roles().items() if v["unit"] == "pairs")
        chars = {str(i): {"status": "complete", "identity": {"roles": [rid]}} for i in range(2)}
        row = next(r for s in npc.coverage(chars)["sections"] for r in s["roles"] if r["id"] == rid)
        self.assertEqual(row["filled"], 0)

    def test_export_blocked_before_file_creation(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "disabled"):
                npc.export(Path(tmp))
            self.assertFalse((Path(tmp) / "image_jobs.jsonl").exists())

    def test_planner_blocked_before_reservations(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(npc, "UNIT_DIR", Path(tmp)):
                with self.assertRaisesRegex(ValueError, "disabled"):
                    npc.plan(1, 8, None)
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_close_unknown_returns_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.object(npc, "UNIT_DIR", Path(tmp)), patch.object(npc, "validate", return_value=([], [])), patch.object(npc, "load_characters", return_value={}):
                self.assertEqual(npc.main(["close", "--unit", "u00001"]), 1)

    def test_close_partial_returns_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            u = root / "u00001.json"
            u.write_text(json.dumps({"slots": ["a", "a"], "status": "open"}))
            chars = {"x": {"unit": "u00001", "status": "complete", "identity": {"roles": ["a"]}}}
            with patch.object(npc, "UNIT_DIR", root), patch.object(npc, "validate", return_value=([], [])), patch.object(npc, "load_characters", return_value=chars):
                self.assertEqual(npc.main(["close", "--unit", "u00001"]), 1)
                self.assertEqual(json.loads(u.read_text())["status"], "open")


if __name__ == "__main__":
    unittest.main()
