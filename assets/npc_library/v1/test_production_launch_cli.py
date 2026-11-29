"""Launch tier CLI paths (NPC-32): apply-launch-scope rollback, approve-launch-contract refusals, the launch gate in
batch and linked planning, and the coverage v3 launch/expansion split. Synthetic library in a temporary root."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import npc_library as cli
import production_launch as L
from production_contracts import Contract

MARK = "Launch target: 1 role slots (old).\n"


def contract(rid, qty, motifs):
    return Contract(rid, "occupational", qty, "people", (), tuple(f"m{i}" for i in range(motifs)), "d-" + rid,
                    reviewed=True, motif_minimums=(1,) * motifs)


EXP = {"r-id": contract("r-id", 4, 2), "r-def": contract("r-def", 4, 2), "r-ok": contract("r-ok", 8, 4),
       "r-inf": contract("r-inf", 8, 4)}
MAP = {"r-id": {"launch_qty": 4, "decision": "keep", "into": None, "launch_motifs": None, "reason": "kept whole"},
       "r-def": {"launch_qty": 0, "decision": "defer", "into": None, "launch_motifs": None, "reason": "post-launch"},
       "r-ok": {"launch_qty": 4, "decision": "reduce", "into": None, "launch_motifs": None, "reason": "half"},
       "r-inf": {"launch_qty": 4, "decision": "reduce", "into": None, "launch_motifs": None, "reason": "half"}}


class LaunchCliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.root = self.repo / "assets" / "npc_library" / "v1"
        self.root.mkdir(parents=True)
        (self.repo / "docs" / "systems").mkdir(parents=True)
        for name in cli.LAUNCH_DOCS:
            (self.repo / name).write_text("# doc\n" + MARK, encoding="utf-8")
        cat = {"version": 1, "sections": [{"number": 1, "title": "T", "kind": "occupational", "roles": [
            {"id": rid, "name": rid, "qty": c.quantity, "unit": "people", "requires": []} for rid, c in EXP.items()]}]}
        (self.root / "role_catalog.json").write_text(json.dumps(cat), encoding="utf-8")
        self.map = self.repo / "map.json"
        self.map.write_text(json.dumps(MAP), encoding="utf-8")
        self.bind = True
        self.holders = ({}, {}, {}, {}, {})
        self.manifest_error = None
        for target, value in (("ROOT", self.root), ("REPO", self.repo), ("UNIT_DIR", self.repo / "units"),
                              ("load_contracts", self.contracts), ("launch_holders", lambda *a: self.holders),
                              ("manifest", self.fake_manifest)):
            p = patch.object(cli, target, value)
            p.start()
            self.addCleanup(p.stop)
        (self.repo / "units").mkdir()

    def contracts(self, root, scope="launch"):
        exp = dict(EXP)
        if scope == "expansion":
            return exp
        cat = json.loads((Path(root) / "role_catalog.json").read_text(encoding="utf-8"))
        out, _ = L.apply_launch(exp, cat, L.load_approvals(root) if self.bind else {})
        if "r-inf" in out and out["r-inf"].launch_status != "identical":     # a contract that cannot be met
            from dataclasses import replace
            out["r-inf"] = replace(out["r-inf"], motif_minimums=(2, 2, 2, 2))
        return out

    def fake_manifest(self):
        if self.manifest_error:
            raise ValueError(self.manifest_error)
        return {}, {}

    def snapshot(self):
        return {p: p.read_bytes() for p in self.repo.rglob("*") if p.is_file()}

    def test_apply_rolls_back_every_file_on_failure(self):
        before = self.snapshot()
        self.manifest_error = "manifest blocked by validation: synthetic"
        with self.assertRaisesRegex(ValueError, "synthetic"):
            cli.apply_launch_scope(self.map)
        self.assertEqual(self.snapshot(), before)
        bad = dict(MAP, **{"r-ok": {**MAP["r-ok"], "launch_qty": 9}})
        self.map.write_text(json.dumps(bad), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "launch map refused"):
            cli.apply_launch_scope(self.map)
        self.assertEqual({p: d for p, d in self.snapshot().items() if p != self.map}, {p: d for p, d in before.items() if p != self.map})

    def test_apply_writes_catalogue_docs_and_archive(self):
        self.manifest_error = None
        out = cli.apply_launch_scope(self.map)
        self.assertEqual(out["launch_total"], 12)
        self.assertEqual(out["launch_status"], {"deferred": 1, "identical": 1, "pending": 2})
        cat = json.loads((self.root / "role_catalog.json").read_text(encoding="utf-8"))
        self.assertEqual(cat["launch"]["total"], 12)
        for name in cli.LAUNCH_DOCS:
            self.assertIn("Launch target: 12 role slots", (self.repo / name).read_text(encoding="utf-8"))
        self.assertTrue((self.root / L.ARCHIVE).exists())

    def test_approve_launch_refusals_and_binding(self):
        cli.apply_launch_scope(self.map)
        ev = "scaled quotas and kept motifs checked against the source"
        for rid, needle in (("r-id", "nothing to approve"), ("r-def", "deferred"), ("r-inf", "infeasible"),
                            ("r-x", "unknown role")):
            with self.assertRaisesRegex(ValueError, needle):
                cli.approve_launch_contracts({rid: ev}, "author", "reviewer")
        with self.assertRaisesRegex(ValueError, "reviewer must differ"):
            cli.approve_launch_contracts({"r-ok": ev}, "same", "same")
        with self.assertRaisesRegex(ValueError, "sentence"):
            cli.approve_launch_contracts({"r-ok": "ok"}, "author", "reviewer")
        self.holders = ({"r-ok": 3}, {}, {}, {}, {"r-ok": {"a": {0}, "b": {0}, "c": {0}}})
        with self.assertRaisesRegex(ValueError, "cannot be filled"):
            cli.approve_launch_contracts({"r-ok": ev}, "author", "reviewer")
        self.holders = ({}, {}, {}, {}, {})
        self.bind = False                                         # the record is written but does not bind
        with self.assertRaisesRegex(ValueError, "did not bind"):
            cli.approve_launch_contracts({"r-ok": ev}, "author", "reviewer")
        self.assertFalse((self.root / L.APPROVALS).exists())     # rolled back
        self.bind = True
        self.assertEqual(cli.approve_launch_contracts({"r-ok": ev}, "author", "reviewer"), ["r-ok"])
        self.assertEqual(self.contracts(self.root)["r-ok"].launch_status, "approved")

    def test_launch_gate_in_batch_and_linked_planning(self):
        cli.apply_launch_scope(self.map)
        cand = self.repo / "candidates.json"
        cand.write_text("[]", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "deferred at launch"):
            cli.plan_reviewed_batch({"r-def": 1}, "u00001", cand, world_path=self.repo / "world.json")
        with self.assertRaisesRegex(ValueError, "awaits independent re-approval"):
            cli.plan_reviewed_batch({"r-ok": 1}, "u00001", cand, world_path=self.repo / "world.json")
        linked = self.repo / "linked.json"
        linked.write_text(json.dumps({"profiles": {"npc-a": {"id": "npc-a", "identity": {"roles": ["r-def"]}}},
                                      "obligations": {}, "pairs": []}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "deferred at launch"):
            cli.plan_linked_preview("u00001", linked, self.repo / "world.json")
        with self.assertRaisesRegex(ValueError, "already met"):
            cli._launch_gate(self.contracts(self.root), {"r-id"},
                             {f"npc-{i}": {"identity": {"roles": ["r-id"]}} for i in range(4)})


class HolderCountTests(unittest.TestCase):
    def test_open_linked_units_count_secondary_roles_and_pairs(self):
        import sqlite3
        import production_ledger as ledger
        from production_contracts import ReservationStore
        with tempfile.TemporaryDirectory() as tmp:
            root, db = Path(tmp), Path(tmp) / "r.sqlite3"
            (root / "reviews" / "pairs").mkdir(parents=True)
            store = ReservationStore(db)
            ledger.init(store)
            for cid, unit, status in (("npc-a", "u1", "open"), ("npc-b", "u1", "open"), ("npc-c", "u0", "done")):
                store.db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?)", (cid, cid, "r-ok", cid, unit, None, status))
            store.db.execute("CREATE TABLE IF NOT EXISTS linked_units (unit TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            people = {"npc-a": {"roles": ["r-ok", "r-id"], "rows": {"r-ok": {}, "r-id": {}}},
                      "npc-b": {"roles": ["r-ok"], "rows": {"r-ok": {}}}}
            store.db.execute("INSERT INTO linked_units VALUES (?,?)",
                             ("u1", json.dumps({"people": people, "pairs": [{"role": "r-pair", "members": ["npc-a", "npc-b"]}]})))
            store.db.execute("INSERT INTO linked_units VALUES (?,?)",
                             ("u0", json.dumps({"people": {"npc-c": {"roles": ["r-ok", "r-def"], "rows": {"r-ok": {}, "r-def": {}}}},
                                                "pairs": []})))
            store.close()
            with patch.object(cli, "ROOT", root), patch.object(cli, "reservation_path", lambda: db), \
                    patch.object(cli, "load_characters", lambda *a: {}), patch.object(cli, "read_reviews", lambda r: {}), \
                    patch.object(cli, "maturity_rules", lambda: {}):
                _, _, _, reserved, _ = cli.launch_holders(dict(EXP))
        self.assertEqual(reserved, {"r-ok": 2, "r-id": 1, "r-pair": 1})


class CoverageSplitTests(unittest.TestCase):
    def test_coverage_v3_reports_launch_and_expansion(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cli, "reservation_path", lambda: Path(tmp) / "none.sqlite3"):
            cov = cli.coverage({})
        scope = L.role_scope(cli.catalog())
        self.assertEqual(cov["version"], 3)
        self.assertEqual(cov["slots"], sum(r["launch_qty"] for r in scope.values()))
        self.assertEqual(cov["expansion"]["slots"], sum(r["qty"] for r in scope.values()))
        self.assertEqual((cov["filled"], cov["expansion"]["filled"], cov["percent"]), (0, 0, 0.0))
        rows = {r["id"]: r for s in cov["sections"] for r in s["roles"]}
        for rid, r in scope.items():
            self.assertEqual((rows[rid]["launch_qty"], rows[rid]["expansion_qty"], rows[rid]["launch_decision"]),
                             (r["launch_qty"], r["qty"], r["decision"]))
            self.assertEqual(rows[rid]["missing"], r["launch_qty"])
        for s in cov["sections"]:
            self.assertEqual(s["launch_qty"], sum(r["launch_qty"] for r in s["roles"]))
            self.assertEqual(s["expansion_qty"], sum(r["expansion_qty"] for r in s["roles"]))


if __name__ == "__main__":
    unittest.main()
