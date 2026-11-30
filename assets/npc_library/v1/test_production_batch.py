"""Synthetic multi-occupation reservations; no production data writes."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from production_contracts import Contract, Quota, Predicate, ReservationStore, digest
from production_planning import transactional_plan_batch, transactional_plan, verify_unit_rows
from production_contracts import RUBRIC as _RUBRIC
RUBRIC_PASS = {"scores": dict(_RUBRIC), "score_total": sum(_RUBRIC.values())}


class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = ReservationStore(Path(self.tmp.name) / "batch.sqlite")
        self.addCleanup(self.store.close)
        self.species = {"human": {"lifespan": {"adult_at": 18}}}
        self.contracts = {r: Contract(r, "occupational", 2, "people", (), ("motif",), r,
                            quotas=(Quota("adult", 1, (Predicate("identity.age", "gte", 18),)),),
                            reviewed=True, age_policy="adult") for r in ("baker", "guard")}

    def profile(self, cid, role, name=None):
        return {"id": cid, "status": "complete", "_planned_motif_indices": [0],
                "identity": {"roles": [role], "species": "human", "age": 30, "life_stage": "adult",
                             "full_name": name or cid + " Vale", "preferred_name": cid,
                             "placement": {"requires": []}}, "appearance": {"apparent_age": 30}}

    def reserve(self, candidates, requests=None, cap=8):
        return transactional_plan_batch(self.store, "u1", requests or {"baker": 1, "guard": 1},
                                        self.contracts, {}, {}, candidates, self.species, max_profiles=cap)

    def test_atomic_batch_and_exact_closure(self):
        profiles = {"a": self.profile("a", "baker"), "b": self.profile("b", "guard")}
        rows = self.reserve(list(profiles.values()))
        self.assertEqual({r["role"] for r in rows}, {"baker", "guard"})
        self.assertEqual({r["motif_index"] for r in rows}, {0})
        reviews = {cid: {"character_id": cid, "status": "approved", **RUBRIC_PASS, "reviewer": "reviewer", "author": "author",
                         "timestamp": "synthetic", "content_hash": digest(p), "contracts": {p["identity"]["roles"][0]: p["identity"]["roles"][0]},
                         "findings": [], "evidence": [], "role_evidence": {p["identity"]["roles"][0]: {"motif_indices": [0]}}}
                   for cid, p in profiles.items()}
        self.assertEqual(verify_unit_rows(rows, profiles, reviews, self.contracts, self.species), profiles)
        self.assertEqual(self.store.db.execute("SELECT COUNT(DISTINCT unit) FROM reservations").fetchone()[0], 1)

    def test_second_role_failure_rolls_back(self):
        with self.assertRaises(ValueError):
            self.reserve([self.profile("a", "baker")])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)

    def test_global_cap_and_name_collision_rollback(self):
        profiles = [self.profile("a", "baker"), self.profile("b", "guard")]
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.reserve(profiles, cap=1)
        with self.assertRaisesRegex(ValueError, "distinct"):
            self.reserve([profiles[0], self.profile("b", "guard", "Ａ Vale")])
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)

    def test_existing_cross_role_reservation_filtered(self):
        a = self.profile("a", "baker", "Shared Name")
        transactional_plan(self.store, "old", self.contracts["baker"], {}, {}, [a], self.species, 1)
        candidates = [self.profile("b", "guard", "Ｓhared Name"), self.profile("c", "guard")]
        rows = transactional_plan(self.store, "new", self.contracts["guard"], {}, {}, candidates, self.species, 1)
        self.assertEqual([r["identity"] for r in rows], ["c"])

    def test_partial_capacity_not_accepted(self):
        with self.assertRaises(ValueError):
            self.reserve([self.profile("a", "baker"), self.profile("b", "baker")], {"baker": 3})
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
