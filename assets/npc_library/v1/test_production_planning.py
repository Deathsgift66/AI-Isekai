"""Synthetic integration regressions for quota planning and approval."""
import unittest
from dataclasses import replace
from pathlib import Path
import tempfile
from itertools import product
from functools import lru_cache
from random import Random
from production_contracts import Contract, Predicate, Quota, digest, ReservationStore
from production_planning import approved_profiles, quota_plan, plan_candidates, transactional_plan, verify_unit_rows, motif_deficits, role_evidence_current
from production_contracts import RUBRIC as _RUBRIC
RUBRIC_PASS = {"scores": dict(_RUBRIC), "score_total": sum(_RUBRIC.values())}


class PlanningIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.contract = Contract("job", "occupational", 3, "people", (), (), "rev",
            quotas=(Quota("q", 2, (Predicate("appearance.apparent_age", "between", (20, 28)),), "presentation"),),
            reviewed=True)
        self.contracts = {"job": self.contract}
        self.species = {"human": {"lifespan": {"adult_at": 18}}}

    def profile(self, cid, age=25):
        return {"id": cid, "status": "complete",
                "identity": {"roles": ["job"], "species": "human", "age": age,
                             "life_stage": "adult", "full_name": cid + " Vale",
                             "preferred_name": cid, "placement": {"requires": []}},
                "appearance": {"apparent_age": age}}

    def review(self, profile):
        return {"character_id": profile["id"], "status": "approved", **RUBRIC_PASS, "reviewer": "reviewer",
                "author": "author", "timestamp": "2026-11-24",
                "content_hash": digest(profile), "contracts": {"job": "rev"},
                "findings": [], "evidence": ["presentation"]}

    def test_current_independent_review_only(self):
        p = self.profile("a")
        r = self.review(p)
        self.assertEqual(approved_profiles({"a": p}, {"a": r}, self.contracts), {"a": p})
        self.assertEqual(approved_profiles({"a": p}, {"a": {**r, "author": "reviewer"}}, self.contracts), {})
        self.assertEqual(approved_profiles({"a": p}, {"a": r}, {"job": replace(self.contract, source_digest="new")}), {})
        p["appearance"]["apparent_age"] = 26
        self.assertEqual(approved_profiles({"a": p}, {"a": r}, self.contracts), {})

    def test_quota_before_discretionary(self):
        p = self.profile("a")
        reviews = {"a": self.review(p)}
        reserved = [{"identity": "b", "quota_ids": ["q"]}]
        self.assertEqual(quota_plan(self.contract, {"a": p}, reviews, reserved, self.species),
                         [{"role": "job", "quota_ids": []}])
        plan = quota_plan(self.contract, {}, {}, [], self.species)
        self.assertEqual([row["quota_ids"] for row in plan], [["q"], ["q"], []])

    def test_infeasible_quota_fails(self):
        with self.assertRaises(ValueError):
            quota_plan(self.contract, {}, {}, [{"identity": "a"}, {"identity": "b"}], self.species)

    def test_candidates_deterministic_and_age_filtered(self):
        candidates = [self.profile("z"), self.profile("b"), self.profile("a", 40)]
        rows = plan_candidates(self.contract, {}, {}, [], candidates, self.species, 2)
        self.assertEqual([row["identity"] for row in rows], ["b", "z"])
        self.assertEqual(rows, plan_candidates(self.contract, {}, {}, [], list(reversed(candidates)), self.species, 2))
        self.assertEqual(rows[0]["required_evidence"], ["presentation"])

    def test_atomic_quota_persistence_and_pilot_cap(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ReservationStore(Path(tmp) / "pilot.sqlite")
            try:
                rows = transactional_plan(store, "u1", self.contract, {}, {},
                                          [self.profile("a"), self.profile("b")], self.species, 1, max_profiles=2)
                self.assertEqual(rows[0]["quota_ids"], ["q"])
                self.assertEqual(store.pending("job")[0]["quota_ids"], ["q"])
                rows = transactional_plan(store, "u2", self.contract, {}, {},
                                          [self.profile("a"), self.profile("b")], self.species, 1, max_profiles=2)
                self.assertEqual(rows[0]["identity"], "b")
                with self.assertRaisesRegex(ValueError, "capacity"):
                    transactional_plan(store, "u3", self.contract, {}, {},
                                       [self.profile("c")], self.species, 1, max_profiles=2)
                self.assertEqual(len(store.pending("job")), 2)
            finally:
                store.close()

    def test_close_requires_exact_reserved_identity_and_evidence(self):
        p = self.profile("a")
        rows = plan_candidates(self.contract, {}, {}, [], [p, self.profile("b")], self.species, 1)
        review = self.review(p)
        self.assertEqual(verify_unit_rows(rows, {"a": p}, {"a": review}, self.contracts, self.species), {"a": p})
        with self.assertRaises(ValueError):
            verify_unit_rows(rows, {"a": p}, {"a": {**review, "evidence": []}}, self.contracts, self.species)
        with self.assertRaises(ValueError):
            verify_unit_rows(rows, {}, {}, self.contracts, self.species)

    def test_distinct_motifs_require_distinct_representatives(self):
        c = replace(self.contract, motifs=("a", "b", "c"), source_standard="reviewed source")
        profiles = {k: self.profile(k) for k in ("a", "b", "c")}
        def review(indices):
            return {"role_evidence": {"job": {"status": "approved",
                    "occupational_or_overlay_evidence": "actual occupational practice",
                    "source_standard_evidence": "verified against source",
                    "motif_indices": indices}}}
        reviews = {"a": review([0, 1, 2]), "b": review([]), "c": review([])}
        self.assertEqual(len(motif_deficits(c, profiles, reviews)), 2)
        self.assertTrue(role_evidence_current(reviews["a"], c))
        self.assertFalse(role_evidence_current(review([99]), c))
        reviews["b"] = review([0])
        reviews["c"] = review([1])
        self.assertEqual(motif_deficits(c, profiles, reviews), [])

    def test_motif_matching_against_exhaustive_oracle(self):
        def check(edges, count):
            @lru_cache(None)
            def best(i, used):
                if i == len(edges):
                    return 0
                return max([best(i + 1, used)] + [
                    1 + best(i + 1, used | (1 << j))
                    for j in edges[i] if not used & (1 << j)])
            c = replace(self.contract, motifs=tuple(str(i) for i in range(count)))
            profiles = {str(i): self.profile(str(i)) for i in range(len(edges))}
            reviews = {str(i): {"role_evidence": {"job": {"motif_indices": list(e)}}}
                       for i, e in enumerate(edges)}
            missing = count - best(0, 0)
            self.assertEqual(len(motif_deficits(c, profiles, reviews)), missing)
            pairs = [{"members": [f"a{i}", f"b{i}"], "motif_indices": list(e)}
                     for i, e in enumerate(edges)]
            self.assertEqual(len(motif_deficits(replace(c, unit="pairs"), {}, {}, pairs + pairs)), missing)

        for bits in product(range(2), repeat=9):
            check([{j for j in range(3) if bits[i * 3 + j]} for i in range(3)], 3)
        rng = Random(20261124)
        for _ in range(2000):
            n, m = rng.randrange(0, 9), rng.randrange(0, 9)
            check([{j for j in range(m) if rng.random() < .4} for _ in range(n)], m)

    def test_nested_quotas_share_same_reserved_identity(self):
        c = replace(self.contract, quantity=2, quotas=(
            Quota("women", 2, (Predicate("identity.gender", "eq", "female"),)),
            Quota("young", 2, (Predicate("appearance.apparent_age", "between", (20, 28)),), "presentation", True),
        ))
        candidates = [self.profile("a"), self.profile("b")]
        for p in candidates:
            p["identity"]["gender"] = "female"
        rows = plan_candidates(c, {}, {}, [], candidates, self.species, 2)
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(set(r["quota_ids"]) == {"women", "young"} for r in rows))
        self.assertTrue(all(r["required_evidence"] == ["presentation"] for r in rows))
        candidates[1]["identity"]["age"] = 12
        with self.assertRaises(ValueError):
            plan_candidates(c, {}, {}, [], candidates, self.species, 2)

    def test_repeated_motifs_require_distinct_representatives(self):
        c = replace(self.contract, motifs=("a", "b"), motif_minimums=(2, 1))
        profiles = {k: self.profile(k) for k in ("a", "b")}
        reviews = {k: {"role_evidence": {"job": {"motif_indices": [0, 1]}}} for k in profiles}
        self.assertEqual(len(motif_deficits(c, profiles, reviews)), 1)
        profiles["c"] = self.profile("c")
        reviews["c"] = {"role_evidence": {"job": {"motif_indices": [0]}}}
        self.assertEqual(motif_deficits(c, profiles, reviews), [])

    def test_joint_motif_reservation_and_closure(self):
        c = replace(self.contract, quantity=2, motifs=("a", "b"), motif_minimums=(1, 1),
                    source_standard="synthetic source", quotas=(
                        Quota("q", 1, (Predicate("identity.gender", "eq", "female"),), "presentation"),))
        a, b, z = [self.profile(k) for k in ("a", "b", "z")]
        a["identity"]["gender"] = "male"
        b["identity"]["gender"] = "male"
        z["identity"]["gender"] = "female"
        for p, indices in [(a, [0]), (b, [1]), (z, [0])]:
            p["_planned_motif_indices"] = indices
        with tempfile.TemporaryDirectory() as tmp:
            store = ReservationStore(Path(tmp) / "joint.sqlite")
            try:
                first = transactional_plan(store, "u1", c, {}, {}, [a, b, z], self.species, 1)
                second = transactional_plan(store, "u2", c, {}, {}, [a, b, z], self.species, 1)
                rows = first + second
                self.assertEqual({r["identity"] for r in rows}, {"b", "z"})
                self.assertEqual({r["motif_index"] for r in store.pending("job")}, {0, 1})
                profiles = {"b": b, "z": z}
                reviews = {k: self.review(p) for k, p in profiles.items()}
                for k, review in reviews.items():
                    review["role_evidence"] = {"job": {"status": "approved",
                        "occupational_or_overlay_evidence": "verified synthetic occupation",
                        "source_standard_evidence": "verified synthetic source",
                        "motif_indices": profiles[k]["_planned_motif_indices"]}}
                self.assertEqual(verify_unit_rows(rows, profiles, reviews, {"job": c}, self.species), profiles)
                reviews["z"]["role_evidence"]["job"]["motif_indices"] = [1]
                with self.assertRaisesRegex(ValueError, "reserved motif"):
                    verify_unit_rows(rows, profiles, reviews, {"job": c}, self.species)
            finally:
                store.close()

    def test_unreviewed_role_cannot_plan(self):
        with self.assertRaises(ValueError):
            quota_plan(replace(self.contract, reviewed=False), {}, {}, [], self.species)


if __name__ == "__main__":
    unittest.main()
