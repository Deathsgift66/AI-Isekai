"""Synthetic regressions; never writes production characters."""
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
import sqlite3
from production_contracts import (
    Contract, Predicate, ReservationStore, load_contracts, individual_errors,
    digest, valid_pair, pair_count, cohort_deficits, resolve_conditional,
)
from production_contracts import RUBRIC as _RUBRIC
RUBRIC_PASS = {"scores": dict(_RUBRIC), "score_total": sum(_RUBRIC.values())}

ROOT = Path(__file__).resolve().parent


class TypedContractsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # These tests assert the source-derived baseline, not the changing approval ledger.
        cls.contracts = load_contracts(ROOT, apply_reviews=False)

    def test_all_contracts(self):
        self.assertEqual(len(self.contracts), 1991)
        self.assertEqual(sum(c.quantity for c in self.contracts.values()), 18285)
        self.assertFalse(any(c.reviewed for c in self.contracts.values()))

    def test_source_bound_multiplicities(self):
        self.assertEqual(sum(any(n > 1 for n in c.motif_minimums) for c in self.contracts.values()), 510)
        self.assertEqual(sum(sum(c.motif_minimums) for c in self.contracts.values()), 17741)
        self.assertTrue(all(len(c.motif_minimums) == len(c.motifs) and sum(c.motif_minimums) <= c.quantity
                            for c in self.contracts.values()))

    def test_conditional_maid_modes(self):
        c = self.contracts["s33-maid"]
        self.assertEqual(c.motif_minimums, (2,) * 8 + (1,) * 4)
        self.assertEqual(sum(c.motif_minimums), 20)
        self.assertFalse(c.reviewed)
        with self.assertRaises(ValueError):
            resolve_conditional(c, "", "")
        with self.assertRaises(ValueError):
            resolve_conditional(c, "mixed_service", "")
        mixed = resolve_conditional(c, "mixed_service", "synthetic compatible setting")
        self.assertEqual({q.id: q.minimum for q in mixed.quotas},
                         {"attractive_young_adult_women": 16, "experienced_women": 2, "service_women": 18, "service_men": 2})
        female = resolve_conditional(c, "female_service", "synthetic role does not allow male variants")
        self.assertEqual(female.motif_minimums, mixed.motif_minimums)
        self.assertNotEqual(female.motifs[-1], mixed.motifs[-1])
        self.assertTrue(any(p.field == "identity.gender" and p.matches({"identity": {"gender": "female"}})
                            for p in female.mandatory))

    def test_conditional_council_multiplicity(self):
        c = self.contracts["s11-town-council-member"]
        double = resolve_conditional(c, "double_if_feasible", "synthetic feasible cohort")
        single = resolve_conditional(c, "single_with_justification", "synthetic constrained cohort")
        self.assertEqual(sum(double.motif_minimums), 24)
        self.assertEqual(sum(single.motif_minimums), 12)
        with self.assertRaises(ValueError):
            resolve_conditional(c, "unknown", "not an allowed branch")

    def test_mixed_household_cohorts(self):
        c = self.contracts["s33-older-sibling"]
        self.assertEqual({q.id: q.minimum for q in c.quotas}, {"household_adults": 5, "household_minors": 3})
        species = {"human": {"lifespan": {"adult_at": 16}}}
        p = {"identity": {"species": "human", "age": 12, "life_stage": "child"},
             "appearance": {"apparent_age": 12}, "rating": "PG"}
        adults, minors = c.quotas
        self.assertFalse(adults.eligible(p, species))
        self.assertTrue(minors.eligible(p, species))
        p["rating"] = "PG-13"
        self.assertFalse(minors.eligible(p, species))
        p["identity"].update(age=30, life_stage="adult")
        p["appearance"]["apparent_age"] = 30
        self.assertTrue(adults.eligible(p, species))
        self.assertFalse(minors.eligible(p, species))

    def test_signature_princess_source_requirements(self):
        c = self.contracts["s08-beloved-aristocratic-princess-adventurer"]
        self.assertEqual(c.quantity, 1)
        p = {"identity": {"species": "human", "gender": "female", "age": 25, "life_stage": "adult"},
             "appearance": {"apparent_age": 25}}
        self.assertTrue(all(rule.matches(p) for rule in c.mandatory))
        p["identity"]["species"] = "wood_elf"
        self.assertFalse(all(rule.matches(p) for rule in c.mandatory))
        # The three signature quotas plus the approved beauty strengthening carried in demographic_rules.json.
        self.assertEqual({q.id for q in c.quotas}, {"signature_original_identity",
            "signature_public_private_contrast", "signature_supported_prestige", "signature_beautiful"})
        self.assertTrue(all(q.minimum == 1 and q.adult_only and q.evidence for q in c.quotas))
        p["identity"].update(species="human", roles=[c.id], placement={"requires": list(c.requires)})
        self.assertEqual(individual_errors(p, self.contracts), [])
        synthetic = Contract("synthetic-primary", "occupational", 1, "people", (), (), "test")
        p["identity"]["roles"] = [synthetic.id, c.id]
        errors = individual_errors(p, {**self.contracts, synthetic.id: synthetic})
        self.assertTrue(any("exclusive primary role" in e for e in errors))

    def test_under_18_effective_minor_policy(self):
        from production_contracts import household_minor, adult
        species = {"human": {"lifespan": {"adult_at": 16}}}
        p = {"identity": {"species": "human", "age": 17, "life_stage": "adolescent"},
             "appearance": {"apparent_age": 17}, "rating": "PG"}
        self.assertTrue(household_minor(p, species))
        self.assertFalse(adult(p, species))
        p["rating"] = "PG-13"
        self.assertFalse(household_minor(p, species))

    def test_receptionist_quota(self):
        self.assertEqual(self.contracts["s01-guild-receptionist"].quotas[0].minimum, 39)
        self.assertEqual(self.contracts["s01-senior-guild-receptionist"].quotas[0].minimum, 20)
        for rid, expected in (("s01-guild-receptionist", 36), ("s01-senior-guild-receptionist", 18)):
            quota = next(q for q in self.contracts[rid].quotas if q.id == "attractive_open_single_receptionist")
            self.assertEqual(quota.minimum, expected)
            self.assertTrue(quota.adult_only)

    def test_all_child_roles_reject_adult_apparent_age(self):
        children = [c for c in self.contracts.values() if c.age_policy == "minor"]
        self.assertEqual(len(children), 56)
        primary = "synthetic-primary"
        contracts = {**self.contracts, primary: Contract(primary, "occupational", 1, "people", (), (), "test")}
        for c in children:
            p = {"identity": {"roles": list(dict.fromkeys([primary, c.id])),
                              "placement": {"requires": list(c.requires)}, "age": 10,
                              "life_stage": "child"},
                 "appearance": {"apparent_age": 25}, "rating": "PG"}
            self.assertTrue(individual_errors(p, contracts), c.id)

    def test_repaired_category_maturity(self):
        for category in (4, 5, 7, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 23, 25, 26, 27, 28, 29, 30, 34, 45):
            with self.subTest(category=category):
                rows = [c for c in self.contracts.values() if c.id.startswith(f"s{category:02d}-")]
                self.assertTrue(rows)
                self.assertTrue(all(c.age_policy == "adult" for c in rows))
        for rid in ("s08-younger-prince", "s09-noble-child", "s22-shopkeepers-younger-child"):
            self.assertEqual(self.contracts[rid].age_policy, "minor")
        self.assertEqual(self.contracts["s06-noble-academy-student"].age_policy, "mixed_age")
        for rid in ("s20-innkeepers-daughter", "s21-bakers-son", "s24-farmers-daughter"):
            c = self.contracts[rid]
            self.assertEqual(c.age_policy, "mixed_family")
            self.assertEqual(sum(q.minimum for q in c.quotas if q.id.startswith("family_")), c.quantity)

    def test_predicates(self):
        p = Predicate("appearance.apparent_age", "between", (20, 28))
        for age in range(100):
            self.assertEqual(p.matches({"appearance": {"apparent_age": age}}), 20 <= age <= 28)
        self.assertFalse(p.matches({}))
        with self.assertRaises(ValueError):
            Predicate("unsupported", "eq", 1)

    def test_each_contract_prerequisites(self):
        primary = "synthetic-primary"
        contracts = {**self.contracts, primary: Contract(primary, "occupational", 1, "people", (), (), "test")}
        for rid, c in self.contracts.items():
            roles = [rid] if c.kind == "occupational" else [primary, rid]
            requires = list(c.requires)
            p = {"identity": {"roles": roles, "placement": {"requires": requires}},
                 "appearance": {"apparent_age": 25}}
            for rule in c.mandatory:
                target = p
                parts = rule.field.split(".")
                for part in parts[:-1]:
                    target = target.setdefault(part, {})
                target[parts[-1]] = rule.value[0] if rule.op in {"in", "between"} else rule.value
            self.assertEqual(individual_errors(p, contracts), [], rid)
            if c.requires:
                p["identity"]["placement"]["requires"] = []
                self.assertTrue(individual_errors(p, contracts), rid)

    def test_named_species_and_gender(self):
        c = self.contracts["s37-dwarven-clan-matriarch"]
        p = {"identity": {"roles": [c.id], "species": "dwarf", "gender": "female",
                           "placement": {"requires": list(c.requires)}, "age": 80, "life_stage": "adult"},
             "appearance": {"apparent_age": 40}}
        contracts = {c.id: replace(c, kind="occupational")}
        self.assertEqual(individual_errors(p, contracts), [])
        p["identity"]["species"] = "human"
        self.assertTrue(individual_errors(p, contracts))
        p["identity"]["species"] = "dwarf"
        p["identity"]["gender"] = "male"
        self.assertTrue(individual_errors(p, contracts))

    def test_reservation_rollback(self):
        c = Contract("job", "occupational", 4, "people", (), (), "hash", reviewed=True)
        contracts = {"job": c}
        with tempfile.TemporaryDirectory() as tmp:
            store = ReservationStore(Path(tmp) / "test.sqlite")
            try:
                def row(i, name):
                    return {"identity": i, "full_name": name, "preferred_name": name, "role": "job"}
                with self.assertRaises(sqlite3.IntegrityError):
                    store.reserve("u1", [row("a", "Ada"), row("b", "Ａda")], contracts, {})
                self.assertEqual(store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)
                store.reserve("u2", [row("a", "Ada")], contracts, {})
                with self.assertRaises(ValueError):
                    store.reserve("u3", [row("b", "Bea")], {"job": replace(c, quantity=1)}, {})
                with self.assertRaises(ValueError):
                    store.reserve("u4", [row("b", "Bea")], {"job": replace(c, reviewed=False)}, {})
            finally:
                store.close()

    def test_pair_evidence(self):
        contracts = {
            "job": Contract("job", "occupational", 2, "people", (), (), "j"),
            "pair": Contract("pair", "relationship", 1, "pairs", (), (), "p", relationship_types=(("spouse", "spouse"),)),
        }
        species = {"human": {"lifespan": {"adult_at": 18}}}
        def profile(own, other):
            return {"id": own, "status": "complete", "identity": {"species": "human", "age": 30,
                    "life_stage": "adult", "roles": ["job", "pair"], "placement": {"requires": []}},
                    "appearance": {"apparent_age": 30},
                    "relationships": {"family": [{"id": other, "relation": "spouse"}], "others": []}}
        profiles = {"a": profile("a", "b"), "b": profile("b", "a")}
        reviews = {k: {"status": "approved", **RUBRIC_PASS, "reviewer": "reviewer", "timestamp": "2026-11-24",
                       "content_hash": digest(p), "contracts": {"job": "j", "pair": "p"}}
                   for k, p in profiles.items()}
        pair = {"role": "pair", "status": "approved", "members": ["a", "b"],
                "reviewer": "reviewer", "timestamp": "2026-11-24", "contract_hash": "p",
                "relationship_evidence": "reciprocal spouse links",
                "content_hashes": {k: digest(p) for k, p in profiles.items()}}
        self.assertTrue(valid_pair("pair", "a", "b", profiles, reviews, contracts, species, pair))
        self.assertEqual(pair_count("pair", [pair, pair], profiles, reviews, contracts, species), 1)
        profiles["a"]["relationships"]["family"] = []
        self.assertFalse(valid_pair("pair", "a", "b", profiles, reviews, contracts, species, pair))

    def test_twin_minor_pair_is_pg_and_same_age(self):
        role = "s33-twin-siblings"
        contracts = {
            "job": Contract("job", "occupational", 2, "people", (), (), "j"),
            role: Contract(role, "relationship", 6, "pairs", (), (), "p",
                           relationship_types=(("sibling", "sibling"),), age_policy="twins"),
        }
        species = {"human": {"lifespan": {"adult_at": 16}}}
        def profile(other):
            return {"status": "complete", "rating": "PG", "identity": {"species": "human", "age": 10,
                    "life_stage": "child", "roles": ["job", role], "placement": {"requires": []}},
                    "appearance": {"apparent_age": 10},
                    "relationships": {"family": [{"id": other, "relation": "sibling"}], "others": []}}
        profiles = {"a": profile("b"), "b": profile("a")}
        def evidence():
            reviews = {k: {"status": "approved", **RUBRIC_PASS, "reviewer": "reviewer", "timestamp": "2026-11-24",
                           "content_hash": digest(p), "contracts": {"job": "j", role: "p"}}
                       for k, p in profiles.items()}
            pair = {"role": role, "status": "approved", "members": ["a", "b"],
                    "reviewer": "reviewer", "timestamp": "2026-11-24", "contract_hash": "p",
                    "relationship_evidence": "same birth and reciprocal sibling links",
                    "content_hashes": {k: digest(p) for k, p in profiles.items()}}
            return reviews, pair
        reviews, pair = evidence()
        self.assertTrue(valid_pair(role, "a", "b", profiles, reviews, contracts, species, pair))
        profiles["b"]["identity"]["age"] = 11
        reviews, pair = evidence()
        self.assertFalse(valid_pair(role, "a", "b", profiles, reviews, contracts, species, pair))

if __name__ == "__main__":
    unittest.main()
