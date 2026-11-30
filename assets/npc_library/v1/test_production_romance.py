import unittest
from production_romance import (availability_errors, cohort_findings, availability_report,
                                review_availability, BACHELOR, BACHELORETTE, EVIDENCE,
                                receptionist_minimum)

SPECIES = {"human": {"lifespan": {"adult_at": 18}}, "high_elf": {"lifespan": {"adult_at": 80}}}


def profile(cid="a", role=BACHELOR, gender="male", status="single", interest="open", presentation="attractive"):
    return {"id": cid, "identity": {"species": "human", "age": 25, "life_stage": "adult",
                                  "gender": gender, "roles": [role]},
            "appearance": {"apparent_age": 25},
            "relationships": {"family_note": "Independent household.", "family": [], "others": [],
                              "availability": {"status": status, "interest": interest, "presentation": presentation}}}


class RomanceTests(unittest.TestCase):
    def test_eligible_single_adults(self):
        self.assertEqual(availability_errors(profile(), SPECIES), [])
        self.assertEqual(availability_errors(profile(role=BACHELORETTE, gender="female"), SPECIES), [])

    def test_missing_adult_status_and_minor_rejection(self):
        p = profile()
        del p["relationships"]["availability"]
        self.assertTrue(availability_errors(p, SPECIES))
        p = profile()
        p["identity"].update(species="high_elf", age=40)
        self.assertTrue(availability_errors(p, SPECIES))
        p["identity"].update(species="human", age=17)
        self.assertTrue(availability_errors(p, SPECIES))

    def test_single_cannot_hide_spouse_or_partner(self):
        for relation in ("spouse", "partner", "wife", "fiance"):
            p = profile()
            p["relationships"]["others"] = [{"id": "b", "relation": relation}]
            self.assertTrue(availability_errors(p, SPECIES))

    def test_marriage_and_uninterested_singles_are_valid(self):
        p = profile(role="job", status="married", interest="unavailable")
        p["relationships"]["family"] = [{"id": "b", "relation": "spouse"}]
        self.assertEqual(availability_errors(p, SPECIES), [])
        p["relationships"]["availability"]["interest"] = "open"
        self.assertTrue(availability_errors(p, SPECIES))
        self.assertEqual(availability_errors(profile(role="job", interest="not_seeking"), SPECIES), [])

    def test_bachelor_role_not_already_committed(self):
        self.assertTrue(availability_errors(profile(status="widowed"), SPECIES))
        self.assertTrue(availability_errors(profile(gender="female"), SPECIES))
        self.assertTrue(availability_errors(profile(interest="not_seeking"), SPECIES))

    def test_attractiveness_needs_independent_evidence(self):
        p = profile()
        self.assertFalse(review_availability(p, {}, SPECIES))
        self.assertTrue(review_availability(p, {"evidence": [EVIDENCE]}, SPECIES))

    def test_full_cohort_enforces_both_genders_and_no_pilot_false_failure(self):
        role = "s34-young-adult-resident"
        roles = {role: {"qty": 24}}
        people = {str(i): profile(str(i), role, "male" if i < 12 else "female",
                                  presentation="attractive" if i < 3 or 12 <= i < 15 else "ordinary")
                  for i in range(24)}
        reviews = {cid: {"evidence": [EVIDENCE]} for cid in people}
        self.assertEqual(cohort_findings(people, SPECIES, roles, reviews), [])
        people["12"]["relationships"]["availability"]["interest"] = "not_seeking"
        self.assertTrue(any("female" in e for e in cohort_findings(people, SPECIES, roles, reviews)))
        self.assertEqual(cohort_findings({"0": people["0"]}, SPECIES, roles, reviews), [])

    def test_receptionist_minimum_rounds_up(self):
        self.assertEqual([receptionist_minimum(n) for n in (1, 4, 5, 24, 48, 49)],
                         [1, 3, 4, 18, 36, 37])

    def test_each_receptionist_cohort_enforces_exact_threshold(self):
        for role, size, minimum, age in (
                ("s01-guild-receptionist", 48, 36, 25),
                ("s01-senior-guild-receptionist", 24, 18, 32)):
            with self.subTest(role=role):
                roles = {role: {"qty": size}}
                people = {str(i): profile(str(i), role, "female",
                                          presentation="attractive" if i < minimum else "ordinary")
                          for i in range(size)}
                for p in people.values():
                    p["appearance"]["apparent_age"] = age
                    p["identity"]["age"] = age
                reviews = {cid: {"evidence": [EVIDENCE]} for cid in people}
                self.assertEqual(cohort_findings(people, SPECIES, roles, reviews), [])
                reviews["0"] = {"evidence": []}
                self.assertTrue(cohort_findings(people, SPECIES, roles, reviews))
                reviews["0"] = {"evidence": [EVIDENCE]}
                people["0"]["relationships"]["availability"]["interest"] = "not_seeking"
                self.assertTrue(cohort_findings(people, SPECIES, roles, reviews))
                people["0"]["relationships"]["availability"]["interest"] = "open"
                extra = profile("extra", role, "female", presentation="ordinary")
                extra["appearance"]["apparent_age"] = age
                extra["identity"]["age"] = age
                people["extra"] = extra
                self.assertTrue(cohort_findings(people, SPECIES, roles, reviews))

    def test_report_excludes_minor_and_distinguishes_single_from_available(self):
        people = {"a": profile(), "b": profile("b", "job", interest="not_seeking"),
                  "c": profile("c", "job", "female", "widowed")}
        report = availability_report(people, SPECIES)
        self.assertEqual(report["male"]["single"], 2)
        self.assertEqual(report["male"]["open_uncommitted"], 1)
        self.assertEqual(report["female"]["open_attractive"], 1)
