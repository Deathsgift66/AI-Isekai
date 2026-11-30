"""Contract compiler repairs (NPC-18..NPC-21): row-level demographics, fixed gender, people-unit links,
conditional records, PG and age floors, kinds, evidence tokens and joint feasibility."""
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from production_contracts import (Contract, Predicate, Quota, EVIDENCE_SUPPORT, adult, evidence_errors,  # noqa: E402
                                  individual_errors, load_contracts, people_relationship_errors, quota_subsumes,
                                  review_packet, _implied, APPARENT_ADULT_FLOOR)
from production_demographics import extract, fixed_gender_from_name, balanced_minimum, age_column  # noqa: E402
from production_entities import load_packs, maturity_rules  # noqa: E402
from production_feasibility import min_people, role_feasibility, infeasible_roles  # noqa: E402
from production_allocation import batch_allocation  # noqa: E402

FEMALE = ["female", "woman"]
MALE = ["male", "man"]
CONTRACTS = load_contracts(ROOT, apply_reviews=False)
SPECIES = maturity_rules(json.loads((ROOT.parents[2] / "rules" / "species.json").read_text())["species"], ROOT)


def row(rid, qty, std, unit="people", species=None):
    return {"id": rid, "qty": qty, "unit": unit, "specific_standard": std, "species_guidance": species,
            "requires": [], "motifs": ["a"], "apparent_age_guidance": None}


def quota_view(q):
    return (q["minimum"], tuple(sorted((p["field"], p["op"], tuple(p["value"]) if isinstance(p["value"], list) else p["value"])
                                       for p in q["predicates"])), q["evidence"])


class RowLevelExtraction(unittest.TestCase):
    def test_combined_demographic_is_one_joint_quota(self):
        e = extract(14, row("s99-x", 5, "Target 4/5 beautiful or graceful adult women apparent 20–30, modest clothing."))
        self.assertEqual(len(e["quotas"]), 1)
        self.assertEqual(quota_view(e["quotas"][0]), (4, (("appearance.apparent_age", "between", (20, 30)),
                                                          ("identity.gender", "in", tuple(FEMALE))),
                                                      "reviewed_graceful_or_attractive_presentation"))

    def test_counts_and_nested_including(self):
        e = extract(27, row("s99-x", 24, "Target 16/24 men and eight women, including four attractive adults apparent 22–35; actual routes."))
        views = sorted(quota_view(q) for q in e["quotas"])
        self.assertIn((16, (("identity.gender", "in", tuple(MALE)),), ""), views)
        self.assertIn((8, (("identity.gender", "in", tuple(FEMALE)),), ""), views)
        self.assertIn((4, (("appearance.apparent_age", "between", (22, 35)), ("identity.gender", "in", tuple(FEMALE))),
                       "reviewed_attractive_presentation"), views)

    def test_boys_and_girls_and_women_and_men(self):
        e = extract(35, row("s99-x", 8, "Four boys and four girls; actual dynasty links."))
        self.assertEqual(sorted(q["minimum"] for q in e["quotas"]), [4, 4])
        e = extract(34, row("s99-x", 8, "Four women and four men; actual willingness."))
        self.assertEqual({tuple(q["predicates"][0]["value"]) for q in e["quotas"]}, {tuple(FEMALE), tuple(MALE)})

    def test_soft_words_stay_notes(self):
        e = extract(11, row("s99-x", 24, "Preferred at least 8/24 polished approachable adult women aged 22–35, not mandatory beauty."))
        self.assertEqual(e["quotas"], [])
        self.assertTrue(any("soft" in n for n in e["notes"]))
        e = extract(1, row("s99-guild-healer", 24, "Target at least 16 compassionate adult women; triage."),
                    context="Healer cohort is a design target, not a hard rejection condition.")
        self.assertEqual(e["quotas"], [])

    def test_balanced_mixed_majority(self):
        self.assertEqual([balanced_minimum(n) for n in (3, 6, 8, 11, 16, 24, 48)], [1, 3, 4, 5, 7, 10, 20])
        e = extract(34, row("s99-x", 24, "Balanced genders; varied mobility."))
        self.assertEqual(sorted((q["id"], q["minimum"]) for q in e["quotas"]), [("balanced_men", 10), ("balanced_women", 10)])
        e = extract(20, row("s99-x", 24, "Mixed gender, real drink stock."))
        self.assertEqual(sorted(q["minimum"] for q in e["quotas"]), [1, 1])
        e = extract(37, row("s99-x", 16, "Two variants per motif. Wood elf majority; patrols."))
        self.assertEqual([(q["minimum"], q["predicates"][0]["value"]) for q in e["quotas"]], [(9, ["wood_elf"])])

    def test_fixed_gender_from_text_and_presentation_tokens(self):
        e = extract(41, row("s99-x", 16, "Two per motif; adult women, twelve attractive apparent 20–35; actual status."))
        self.assertIn({"field": "identity.gender", "op": "in", "value": FEMALE}, e["mandatory"])
        e = extract(14, row("s99-x", 4, "Senior male religious office with actual appointment."))
        self.assertIn({"field": "identity.gender", "op": "in", "value": MALE}, e["mandatory"])
        e = extract(20, row("s99-x", 8, "Target 6/8 sturdy or muscular men."))
        self.assertEqual(e["quotas"][0]["evidence"], "reviewed_sturdy_or_muscular")
        e = extract(19, row("s99-x", 16, "at least eight physically capable or weathered adults."))
        self.assertEqual(e["quotas"][0]["evidence"], "reviewed_physically_capable_or_weathered")

    def test_compiled_contracts_carry_row_rules(self):
        nun = CONTRACTS["s14-nun"]
        self.assertIn(Predicate("identity.gender", "in", ("female", "woman")), nun.mandatory)
        nested = [q for q in nun.quotas if any(p.field == "appearance.apparent_age" for p in q.predicates)]
        self.assertEqual([(q.minimum, q.evidence) for q in nested], [(4, "reviewed_graceful")])
        town = CONTRACTS["s34-ordinary-town-resident"]
        self.assertEqual(sorted(q.minimum for q in town.quotas), [20, 20])
        self.assertTrue(any(q.minimum == 5 and q.evidence == "reviewed_compassionate" for q in CONTRACTS["s04-white-mage"].quotas))
        self.assertFalse(any(q.evidence == "reviewed_compassionate" for q in CONTRACTS["s01-guild-healer"].quotas))


class FixedGenderKin(unittest.TestCase):
    def test_kin_and_titles(self):
        for rid, g in (("s33-grandmother", FEMALE), ("s33-grandfather", MALE), ("s33-aunt", FEMALE), ("s33-uncle", MALE),
                       ("s33-adult-daughter", FEMALE), ("s33-adult-son", MALE), ("s99-new-great-aunt", FEMALE),
                       ("s99-ducal-granddaughter-x", None)):
            self.assertEqual(list(fixed_gender_from_name(rid, "")) if fixed_gender_from_name(rid, "") else None, g, rid)

    def test_paired_titles_and_counted_other_gender_stay_open(self):
        for rid, std in (("s08-royal-widow-widower", ""), ("s01-adventurers-guild-master-mistress", ""),
                         ("s40-corrupt-high-priest-priestess", ""), ("s14-novice-monk-nun", ""),
                         ("s33-companion-lady-in-waiting", "Six women and two men in broad companion role")):
            self.assertIsNone(fixed_gender_from_name(rid, std), rid)

    def test_compiled_kin_roles_are_fixed(self):
        for rid, g in (("s33-grandmother", FEMALE), ("s33-grandfather", MALE), ("s42-elderly-grandmother-knight", FEMALE)):
            self.assertIn(Predicate("identity.gender", "in", tuple(g)), CONTRACTS[rid].mandatory, rid)


def person(pid, roles, links, age=30):
    return {"id": pid, "identity": {"roles": roles, "species": "human", "age": age, "life_stage": "adult",
                                    "placement": {"requires": []}},
            "appearance": {"apparent_age": age}, "relationships": {"family": links, "others": []}}


class PeopleUnitRelationships(unittest.TestCase):
    def test_compiled(self):
        types, same_role, adult_cp = CONTRACTS["s05-adventurer-couple"].people_relationship
        self.assertIn(("spouse", "spouse"), types)
        self.assertTrue(same_role and adult_cp)
        self.assertTrue(CONTRACTS["s31-criminal-family-member"].people_relationship)
        self.assertEqual(CONTRACTS["s05-adventuring-siblings"].people_relationship[0], (("sibling", "sibling"),))

    def test_reciprocal_link_required(self):
        role = "s05-adventurer-couple"
        a = person("a", ["s03-archer", role], [{"id": "b", "relation": "spouse"}])
        b = person("b", ["s03-archer", role], [{"id": "a", "relation": "spouse"}])
        profiles = {"a": a, "b": b}
        self.assertEqual(people_relationship_errors(a, profiles, CONTRACTS, SPECIES), [])
        b["relationships"]["family"] = []
        self.assertTrue(people_relationship_errors(a, profiles, CONTRACTS, SPECIES))
        b["relationships"]["family"] = [{"id": "a", "relation": "spouse"}]
        b["identity"]["roles"] = ["s03-archer"]           # counterpart must hold the same role
        self.assertTrue(people_relationship_errors(a, profiles, CONTRACTS, SPECIES))


class ConditionalRecords(unittest.TestCase):
    def test_contract_record_takes_branch_motif_minimums(self):
        from production_records import contract_record
        from production_contracts import REVIEW_DIMENSIONS
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("contracts", "MASTER_GENERATION_STANDARDS.md", "RELATIONSHIP_STANDARDS.md"):
                src = ROOT / name
                (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(tmp) / name)
            for path in (Path(tmp) / "contracts" / "executable").glob("*.json"):
                path.unlink()
            body = {"source_rule_evidence": {k: "test" for k in REVIEW_DIMENSIONS}, "findings": [],
                    "conditional_mode": "double_if_feasible", "conditional_evidence": "feasible: 24 slots, 12 motifs"}
            _, rec = contract_record(tmp, "s11-town-council-member", "compiler", "reviewer", body)
            self.assertEqual(set(rec["motif_minimums"]), {2})
            c = load_contracts(tmp)["s11-town-council-member"]
            self.assertTrue(c.reviewed)
            self.assertEqual(set(c.motif_minimums), {2})
            body["conditional_mode"] = "mixed_service"
            with self.assertRaises(ValueError):
                contract_record(tmp, "s11-town-council-member", "compiler", "reviewer", body)


class RatingsAgeFloorAndKinds(unittest.TestCase):
    def test_section_43_not_blanket_pg_but_nonhumanoids_are(self):
        # NPC-26: adult humanoid companions follow the standard adult rules; nonhumanoid forms stay PG-only.
        s43 = [c for rid, c in CONTRACTS.items() if rid.startswith("s43-")]
        self.assertTrue(s43)
        self.assertTrue(any(Predicate("rating", "eq", "PG") not in c.mandatory for c in s43))
        from production_entities import pg_only
        self.assertTrue(pg_only({"identity": {"entity_class": "animal"}, "appearance": {}}))

    def test_adult_floor_everywhere_without_overriding_brackets(self):
        for c in CONTRACTS.values():
            if c.age_policy == "adult":
                self.assertTrue(_implied(APPARENT_ADULT_FLOOR, c.mandatory), c.id)
        self.assertIn(APPARENT_ADULT_FLOOR, CONTRACTS["s01-guild-receptionist"].mandatory)
        princess = CONTRACTS["s08-beloved-aristocratic-princess-adventurer"]
        self.assertIn(Predicate("appearance.apparent_age", "between", (22, 28)), princess.mandatory)
        self.assertIn(Predicate("appearance.apparent_age", "between", (60, 85)), CONTRACTS["s34-elderly-town-resident"].mandatory)
        for rid in ("s35-village-child", "s08-younger-prince"):
            self.assertNotIn(APPARENT_ADULT_FLOOR, CONTRACTS[rid].mandatory)

    def test_nervous_adventurer_has_no_time_magic(self):
        self.assertEqual(CONTRACTS["s05-nervous-first-time-adventurer"].requires, ())
        catalog = json.loads((ROOT / "role_catalog.json").read_text())
        entry = [r for s in catalog["sections"] for r in s["roles"] if r["id"] == "s05-nervous-first-time-adventurer"][0]
        self.assertEqual(entry["requires"], [])

    def test_kinds_defined_and_adulthood_uses_them(self):
        kinds = load_packs(ROOT)["kinds"]
        for name in ("skeleton", "lich", "revenant", "ghost", "vampire_spawn", "demon", "demon_lord", "succubus",
                     "incubus", "dungeon_core", "living_dungeon", "reincarnated_monster", "dragon", "griffin", "pegasus"):
            self.assertIn(name, kinds)
        referenced = {v for c in CONTRACTS.values() for p in c.mandatory if p.field == "identity.species"
                      for v in (p.value if isinstance(p.value, tuple) else (p.value,))}
        self.assertEqual({v for v in referenced if v.startswith(("kind:", "pack:"))} - set(SPECIES), set())
        succ = {"id": "s", "identity": {"species": "kind:succubus", "age": 300, "life_stage": "adult", "entity_class": "nonhuman_intelligent",
                                        "roles": ["s39-succubus-incubus-adult-npc"], "placement": {"requires": ["demon_realm"]}},
                "appearance": {"apparent_age": 19}, "rating": "PG"}
        self.assertFalse(adult(succ, SPECIES))
        self.assertTrue(any("adult-only" in e for e in individual_errors(succ, CONTRACTS, SPECIES)))
        succ["appearance"]["apparent_age"] = 24
        self.assertTrue(adult(succ, SPECIES))


class EvidenceTokens(unittest.TestCase):
    NEW = ("reviewed_sturdy_or_muscular", "reviewed_physically_capable_or_weathered", "reviewed_welcoming_or_capable",
           "reviewed_warm_or_dependable", "reviewed_graceful_or_attractive_presentation", "reviewed_stylish_presentation")

    def test_tokens_defined_and_documented(self):
        doc = (ROOT / "REVIEW_RECORDS.md").read_text()
        used = {t for c in CONTRACTS.values() for q in c.quotas for t in q.tokens}
        for token in set(self.NEW) | used | {"reviewed_compassionate", "reviewed_graceful"}:
            self.assertIn(token, EVIDENCE_SUPPORT, token)
            self.assertIn("`" + token + "`", doc, token)

    def test_supporting_fields_checked(self):
        p = {"appearance": {"body_build": "slender", "apparent_age": 30, "attractiveness": "plain", "posture": "slouched"},
             "personality": {"traits": {"warmth": -1, "honesty": 0, "caution": 0, "sociability": 0}}}
        review = {"evidence": list(self.NEW)}
        self.assertEqual(len(evidence_errors(p, review)), 6)
        p["appearance"].update(body_build="muscular", attractiveness="attractive", posture="poised and upright")
        p["personality"]["traits"]["warmth"] = 2
        p["wardrobe"] = {"everyday": "a tailored silk coat"}
        self.assertEqual(evidence_errors(p, review), [])
        q = Quota("q", 1, (), "reviewed_sturdy_or_muscular")
        p["appearance"]["body_build"] = "slight"
        self.assertFalse(q.matches(p, review))


class JointFeasibility(unittest.TestCase):
    W = Predicate("identity.gender", "in", ("female", "woman"))
    M = Predicate("identity.gender", "in", ("male", "man"))

    def test_disjoint_quotas_add_and_nested_share(self):
        women, men = Quota("w", 12, (self.W,)), Quota("m", 12, (self.M,))
        nested = Quota("aw", 8, (self.W, Predicate("appearance.apparent_age", "between", (20, 30))), "reviewed_attractive_presentation")
        self.assertEqual(min_people((women, men), {"w": 12, "m": 12}), 24)
        self.assertEqual(min_people((women, men, nested), {"w": 12, "m": 12, "aw": 8}), 24)
        self.assertIsNone(min_people((women,), {"w": 1}, (self.M,)))

    def test_role_feasibility(self):
        c = Contract("x", "occupational", 20, "people", (), ("a",), "t",
                     quotas=(Quota("w", 12, (self.W,)), Quota("m", 12, (self.M,))), motif_minimums=(1,))
        r = role_feasibility(c)
        self.assertFalse(r["feasible"])
        self.assertEqual(r["min_people"], 24)
        self.assertEqual(infeasible_roles(CONTRACTS), {})

    def test_batch_planner_counts_quotas_jointly(self):
        cands = {f"c{i}": {"w"} for i in range(4)}
        need = {"w": 12, "m": 12}
        args = ((1,), {}, need, {k: {0} for k in cands}, cands, 22, 4)
        batch_allocation(*args)          # independent max(need) wrongly passes: 22 - 4 >= 12
        quotas = (Quota("w", 12, (self.W,)), Quota("m", 12, (self.M,)))
        with self.assertRaises(ValueError):
            batch_allocation(*args, joint_need=lambda n: min_people(quotas, n))

    def test_curated_rules_not_already_compiled(self):
        base = load_contracts(ROOT, apply_reviews=False, curated=False)
        data = json.loads((ROOT / "contracts" / "demographic_rules.json").read_text())
        for row_ in data["roles"]:
            c = base[row_["id"]]
            for q in row_["quotas"]:
                quota = Quota(q["id"], q["minimum"], tuple(Predicate(p["field"], p["op"], tuple(p["value"]) if isinstance(p["value"], list) else p["value"])
                                                        for p in q["predicates"]), q.get("evidence", ""), q.get("adult_only", False))
                self.assertFalse(any(quota_subsumes(b, quota, c.mandatory, c.age_policy) for b in c.quotas), (c.id, q["id"]))


class GapClosure(unittest.TestCase):
    def test_age_column_buckets(self):
        self.assertEqual(age_column("40–70"), ("hard", (40, 70)))
        self.assertEqual(age_column("20–55 adults"), ("hard", (20, 55)))
        self.assertEqual(age_column("20–28 dominant"), ("majority", (20, 28)))
        self.assertEqual(age_column("explicit age; default adult 20–35"), ("majority", (20, 35)))
        self.assertEqual(age_column("mature-equivalent")[0], "note")
        self.assertEqual(age_column("4–12 minors")[0], "mixed_or_minor (compiled by age policy)")

    def test_elders_keep_brackets_and_floor_never_replaces_them(self):
        elder = CONTRACTS["s34-elderly-town-resident"]
        self.assertIn(Predicate("appearance.apparent_age", "between", (60, 85)), elder.mandatory)
        rec = CONTRACTS["s01-guild-receptionist"]
        self.assertFalse(any(p.op == "between" and p.field == "appearance.apparent_age" for p in rec.mandatory))
        # "20-28 dominant" needs 25 of 48 inside; the 39-person 20-28 beauty quota already enforces more.
        self.assertTrue(any(q.minimum >= 25 and Predicate("appearance.apparent_age", "between", (20, 28)) in q.predicates
                            for q in rec.quotas))
        princess = CONTRACTS["s08-beloved-aristocratic-princess-adventurer"]
        self.assertIn(Predicate("appearance.apparent_age", "between", (22, 28)), princess.mandatory)

    def test_marital_titles(self):
        status = lambda rid: [p.value for p in CONTRACTS[rid].mandatory if p.field == "relationships.availability.status"]
        self.assertEqual(status("s33-single-mother"), [("single", "divorced", "widowed", "separated")])
        self.assertEqual(status("s34-eligible-adult-bachelor"), [("single", "divorced", "widowed")])
        self.assertEqual(status("s08-queen-consort"), ["married"])
        self.assertEqual(status("s44-secretly-married-noble"), ["married"])
        self.assertEqual(status("s20-innkeepers-spouse-business-partner"), [])

    def test_experience_is_a_joint_token(self):
        q = [q for q in CONTRACTS["s15-midwife"].quotas if "reviewed_experienced_in_role" in q.tokens]
        self.assertEqual([(q[0].minimum, set(q[0].tokens))], [(14, {"reviewed_compassionate", "reviewed_experienced_in_role"})])
        self.assertTrue(any("reviewed_experienced_in_role" in q.tokens for q in CONTRACTS["s33-maid"].quotas))
        p = {"appearance": {"apparent_age": 40}, "personality": {"traits": {"warmth": 2}},
             "history": {"biography": "She has delivered babies in the valley for twenty years.", "facts": []}}
        from production_contracts import evidence_supported
        self.assertTrue(all(evidence_supported(t, p) for t in q[0].tokens))
        p["history"]["biography"] = "Newly trained."
        self.assertFalse(evidence_supported("reviewed_experienced_in_role", p))

    def test_category_rules_and_maximum(self):
        smith = {q.id: q for q in CONTRACTS["s16-general-blacksmith"].quotas}
        self.assertEqual((smith["heavy_forge_men"].minimum, smith["heavy_forge_men"].maximum), (12, 12))
        self.assertEqual(smith["heavy_forge_rugged"].minimum, 12)
        self.assertNotIn("heavy_forge_men", {q.id for q in CONTRACTS["s16-goldsmith"].quotas})
        self.assertTrue(any(q.id == "category_majority_women" and q.minimum == 4 for q in CONTRACTS["s18-clothing-designer"].quotas))
        self.assertTrue(any(q.id == "category_majority_men" for q in CONTRACTS["s18-tanner"].quotas))
        with self.assertRaises(ValueError):
            Quota("x", 5, (), maximum=4)
        capped = Contract("x", "occupational", 6, "people", (), ("a",), "t", motif_minimums=(1,),
                          quotas=(Quota("m", 4, (Predicate("identity.gender", "in", ("male", "man")),), maximum=4),
                                  Quota("am", 5, (Predicate("identity.gender", "in", ("male", "man")),), "reviewed_attractive_presentation")))
        self.assertFalse(role_feasibility(capped)["feasible"])

    def test_section_05_text_matches_npc20(self):
        for path in (ROOT / "trope_standards" / "05-adventurer-social-party-dynamics.md", ROOT / "contracts" / "01-10.json"):
            text = path.read_text()
            self.assertNotIn("retained pending a separate prerequisite audit", text)


class ReviewMisreads(unittest.TestCase):
    """Independent re-review findings r7/r9: marriage-or-partnership titles, counterpart adulthood, child kin, PG wording."""

    def status(self, rid):
        return [p.value for p in CONTRACTS[rid].mandatory if p.field == "relationships.availability.status"]

    def test_married_or_partnership_title_allows_both(self):
        self.assertEqual(self.status("s33-married-couple-established-partnership"), [("married", "partnered")])
        self.assertEqual(self.status("s44-married-adventuring-couple"), ["married"])

    def test_adult_counterpart_only_when_the_counterpart_is_adult(self):
        types, _, adult_cp = CONTRACTS["s33-stepparent"].people_relationship
        self.assertIn(("child", "parent"), types)
        self.assertFalse(adult_cp)
        for rid in ("s31-criminal-family-member", "s36-frontier-homesteaders-family-member"):
            self.assertFalse(CONTRACTS[rid].people_relationship[2], rid)
        for rid in ("s05-adventurer-couple", "s05-adventuring-parent-and-adult-child", "s44-secretly-married-noble"):
            self.assertTrue(CONTRACTS[rid].people_relationship[2], rid)
        self.assertEqual(CONTRACTS["s44-secretly-married-noble"].people_relationship[0], (("spouse", "spouse"),))

    def test_child_kin(self):
        types, _, adult_cp = CONTRACTS["s35-adopted-child"].people_relationship
        self.assertEqual(set(types), {("parent", "child"), ("guardian", "ward")})
        self.assertTrue(adult_cp)

    def test_pg_nonhumanoid_wording(self):
        self.assertIn(Predicate("rating", "eq", "PG"), CONTRACTS["s42-skeletal-bard-entertainer"].mandatory)
        e = extract(42, row("s99-x", 4, "Two per motif; nonhumanoid PG."))
        self.assertIn({"field": "rating", "op": "eq", "value": "PG"}, e["mandatory"])


if __name__ == "__main__":
    unittest.main()
