import copy
import json
import unittest
from pathlib import Path
from production_relationships import classification, relationship_errors
from production_linked import reserve_linked, close_linked
from production_contracts import ReservationStore
from test_production_linked import fixture, approvals, CONTRACTS

SPECIES = json.loads((Path(__file__).resolve().parents[3] / "rules/species.json").read_text())["species"]
CONTEXT = {
    "history": "They worked together for years before marrying.",
    "community": "Their home is a mixed frontier trading settlement.",
    "consequences": "The traditional relatives refuse to visit their home.",
    "lifespan_plan": "They discussed differences in aging and inheritance.",
    "consequence_codes": ["estrangement"]
}


def couple(a, b):
    profiles, obligations, pairs = fixture("x")
    for p, species in zip(profiles.values(), (a, b)):
        p["identity"]["species"] = species
        p["identity"]["age"] = max(30, SPECIES[species]["lifespan"]["adult_at"])
        p["relationships"]["family"][0]["cultural_context"] = copy.deepcopy(CONTEXT)
    return profiles, obligations, pairs


class CulturalRelationshipTests(unittest.TestCase):
    def test_all_species_symmetric(self):
        for a in SPECIES:
            self.assertEqual(classification(a, a, SPECIES), "traditional")
            for b in SPECIES:
                self.assertEqual(classification(a, b, SPECIES), classification(b, a, SPECIES))

    def test_elf_dwarf_excluded_even_with_exception_role(self):
        for elf in ("high_elf", "wood_elf", "dark_elf"):
            p, _, _ = couple(elf, "dwarf")
            for v in p.values():
                v["identity"]["roles"].append("s42-mixed-species-married-couple")
            self.assertTrue(relationship_errors(p, SPECIES))

    def test_high_elf_exception_needs_role_and_context(self):
        p, _, _ = couple("high_elf", "human")
        self.assertTrue(relationship_errors(p, SPECIES))
        for v in p.values():
            v["identity"]["roles"].append("s42-mixed-species-married-couple")
        self.assertEqual(relationship_errors(p, SPECIES), [])
        context = p["xa"]["relationships"]["family"][0]["cultural_context"]
        del context["consequence_codes"]
        self.assertTrue(relationship_errors(p, SPECIES))
        context["consequence_codes"] = ["estrangement"]
        del context["consequences"]
        self.assertTrue(relationship_errors(p, SPECIES))

    def test_ordinary_cross_species_and_context(self):
        p, _, _ = couple("human", "beastkin")
        self.assertEqual(relationship_errors(p, SPECIES), [])
        del p["xb"]["relationships"]["family"][0]["cultural_context"]
        self.assertTrue(relationship_errors(p, SPECIES))

    def test_hostile_history_uses_both_directions(self):
        self.assertEqual(classification("human", "goblin", SPECIES), "exceptional")
        self.assertEqual(classification("goblin", "human", SPECIES), "exceptional")

    def test_minor_and_missing_reciprocity(self):
        p, _, _ = couple("human", "human")
        p["xa"]["identity"]["age"] = 17
        self.assertTrue(relationship_errors(p, SPECIES))
        p["xa"]["identity"]["age"] = 30
        p["xb"]["relationships"]["family"] = []
        self.assertTrue(relationship_errors(p, SPECIES))
        del p["xb"]
        self.assertTrue(relationship_errors(p, SPECIES))

    def test_alias_cannot_bypass_validation(self):
        p, _, _ = couple("wood_elf", "dwarf")
        for v in p.values():
            v["relationships"]["family"][0]["relation"] = "wife"
        self.assertTrue(relationship_errors(p, SPECIES))

    def test_nonromantic_cooperation_unrestricted(self):
        p, _, _ = couple("wood_elf", "dwarf")
        for v in p.values():
            v["relationships"]["family"][0]["relation"] = "sibling"
        self.assertEqual(relationship_errors(p, SPECIES), [])

    def test_reservation_rejects_and_rolls_back(self):
        p, o, r = couple("wood_elf", "dwarf")
        store = ReservationStore(":memory:")
        self.addCleanup(store.close)
        with self.assertRaisesRegex(ValueError, "excluded"):
            reserve_linked(store, "x", p, o, r, CONTRACTS, {}, {}, [], SPECIES, {"guild"})
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0], 0)

    def test_close_rejects_changed_species(self):
        p, o, r = couple("human", "human")
        store = ReservationStore(":memory:")
        self.addCleanup(store.close)
        reserve_linked(store, "x", p, o, r, CONTRACTS, {}, {}, [], SPECIES, {"guild"})
        p["xa"]["identity"].update(species="high_elf", age=100)
        reviews, pairs = approvals(p)
        with self.assertRaisesRegex(ValueError, "exceptional"):
            close_linked(store, "x", p, reviews, pairs, CONTRACTS, SPECIES, {"guild"})
        self.assertEqual(store.db.execute("SELECT COUNT(*) FROM reservations WHERE status='open'").fetchone()[0], 2)
