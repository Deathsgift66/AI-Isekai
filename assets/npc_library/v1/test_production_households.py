import copy
import unittest
from production_households import household_errors

HOUSE = {
    "id": "hh-a", "name": "Vale household", "kind": "shared home",
    "members": ["a", "b"], "home": "A rented dwelling near the guild",
    "shared": ["kitchen tools"], "note": "Two adults share the household.",
    "economy": "Both contribute to rent from their wages.",
    "routine": "They eat together after the evening shift.",
    "traditions": "They host a small seasonal meal.",
    "goals": "They save for a workshop.",
    "tensions": "They disagree about household spending.",
    "reputation": "Their neighbors consider them reliable.",
    "history": "They moved into the home three years ago.",
    "external_connections": [{"id": "c", "relation": "neighbor"}]
}
PEOPLE = {"a": {"relationships": {"household": "hh-a"}},
          "b": {"relationships": {"household": "hh-a"}},
          "c": {"relationships": {"household": None}}}


class HouseholdTests(unittest.TestCase):
    def test_complete_record(self):
        self.assertEqual(household_errors({"hh-a": HOUSE}, PEOPLE), [])

    def test_missing_details_and_placeholders(self):
        h = copy.deepcopy(HOUSE)
        del h["economy"]
        h["routine"] = "TODO"
        errors = household_errors({"hh-a": h}, PEOPLE)
        self.assertTrue(any("economy" in e for e in errors))
        self.assertTrue(any("routine" in e for e in errors))

    def test_duplicate_missing_and_external_members(self):
        h = copy.deepcopy(HOUSE)
        h["members"] = ["a", "a", "c", "missing"]
        h["external_connections"][0]["id"] = "missing"
        errors = household_errors({"hh-a": h}, PEOPLE)
        self.assertTrue(any("duplicate member" in e for e in errors))
        self.assertTrue(any("member c" in e for e in errors))
        self.assertTrue(any("member missing" in e for e in errors))
        self.assertTrue(any("external connection" in e for e in errors))
