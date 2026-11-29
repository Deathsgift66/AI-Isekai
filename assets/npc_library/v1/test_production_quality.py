import copy
import itertools
import json
import unittest
from pathlib import Path

import production_quality as pq

ROOT = Path(__file__).resolve().parent
SPECIES = {"human": {"humanoid": True, "lifespan": {"adult_at": 16}}, "wolf": {"humanoid": False, "lifespan": {"adult_at": 2}}}
ROLE = "s90-test-role"
ROLES = {ROLE: {"qty": 10, "section": 90}, "s91-small": {"qty": 4, "section": 91}}
TRAITS = ("warmth", "assertiveness", "honesty", "caution", "curiosity", "temper", "pride", "sociability")
VECTORS = [[2, 0, 2, 1, 0, -1, 0, 1], [1, -1, 1, -1, 2, 0, -1, 0], [0, 0, 1, 2, -1, 1, 0, -2], [0, -1, 0, 0, -2, -1, -1, -1],
           [-2, 1, 0, 1, 0, 1, 2, -1], [1, 1, 0, -2, 1, 0, 0, 2], [1, -2, 2, 2, 1, -2, -1, -1], [-1, 2, 1, 0, -1, 2, 1, 0],
           [0, 1, -2, -1, 1, 0, 1, 1], [2, 0, 1, 0, 1, -1, -1, 2]]
TAGS = [["warm", "serious"], ["warm", "eccentric"], ["reserved", "pessimistic"], ["reserved", "lazy"], ["cold", "arrogant"],
        ["cheerful", "reckless"], ["shy", "serious"], ["bold", "abrasive"], ["bold", "mischievous"], ["friendly", "energetic"]]
HUMOUR = ["dry", "deadpan", "wry", "slapstick", "teasing", "sarcastic", "self_deprecating", "punning", "gentle", "none"]
SPEECH = ["terse", "blunt", "formal", "flowery", "rambling", "plainspoken", "soft_spoken", "loud", "rapid", "measured"]
MOODS = ["content", "cheerful", "calm", "restless", "anxious", "melancholy", "irritable", "weary", "wistful", "guarded"]
WORDS = ["amber", "barley", "cobalt", "damson", "elder", "fennel", "garnet", "hazel", "indigo", "juniper"]
ROMANCE = ["shy_flustered", "reserved_slow", "playful_teasing"]


def person(i, role=ROLE, **over):
    w = WORDS[i % 10]
    status = "single" if i < 5 else "married"
    p = {"id": f"npc-{w}-{i}", "identity": {"species": "human", "age": 30, "life_stage": "adult", "gender": "female",
                                           "roles": [role], "class_band": "working"},
         "appearance": {"apparent_age": 30, "body_build": "lean", "marks": [f"{w} birthmark"],
                        "attractiveness": "attractive" if i < 3 else "average"},
         "personality": {"traits": dict(zip(TRAITS, VECTORS[i % 10])), "temperament_tags": list(TAGS[i % 10]),
                         "humor_style": HUMOUR[i % 10], "public_face": f"Public {w} manner at the counter.",
                         "private_self": f"At home she counts {w} jars alone.", "contradiction": f"Hates {w} yet hoards it.",
                         "habits": [f"sorts {w} by size"], "engine": {"tic": f"taps the {w} ring"},
                         "living": {"baseline_mood": {"tag": MOODS[i % 10], "text": "Settled."},
                                    "ambition": {"tag": "mastery", "text": f"Master {w} dyeing."},
                                    "immediate_concern": f"The {w} order is late.", "long_term_concern": "Her knees.",
                                    "everyday_flaw": {"tag": "forgetful", "text": "Loses keys."},
                                    "significant_flaw": {"tag": ["stubborn", "vain", "greedy", "jealous", "cowardly", "petty", "naive", "miserly", "tactless", "sulks"][i % 10],
                                                         "text": "Shows under pressure."},
                                    "fear_tags": ["storms"], "possession": f"a {w} comb",
                                    "food": {"favourite": f"{w} cake", "disliked": f"{w} broth"}, "hobby": f"{w} gardening",
                                    "opinion": "Roads should be tolled.", "triggers": [{"tag": "being_rushed", "text": "Snaps."}],
                                    "boundaries": "No visits after dark.", "life_outside": f"Runs the {w} society."}},
         "speech": {"style": SPEECH[i % 10], "sentence_len": "medium", "samples": [f"The {w} ledger is shut until noon. Come back then."]},
         "schedule": {"work": "days", "leisure": "evenings", "rest": "nights"},
         "relationships": {"family_note": "Own household.", "family": [], "others": [],
                           "availability": {"status": status, "interest": "open" if i < 3 else ("not_seeking" if i < 5 else "unavailable"),
                                            "presentation": "attractive" if i < 3 else "ordinary"}},
         "hooks": [f"Wants the {w} shipment traced."], "history": {"biography": f"Grew up near {w} fields."}}
    if status == "single":
        p["relationships"]["romance"] = {"style": ROMANCE[i % 3] if i < 3 else "cautious_guarded", "courtship": "Letters.",
                                         "when_attracted": "Goes quiet.", "expectations": "Fidelity.", "openness": "gradual",
                                         "boundaries": "No public displays.", "jealousy": "low", "marriage_interest": "undecided",
                                         "rejection": "Withdraws politely."}
    for path, value in over.items():
        *head, last = path.split("__")
        node = p
        for k in head:
            node = node[k]
        node[last] = value
    return p


def cohort(n=10, role=ROLE):
    return {p["id"]: p for p in (person(i, role) for i in range(n))}


def run(profiles, **kw):
    return pq.quality_findings(profiles, species=SPECIES, roles=ROLES, **kw)


def has(findings, text):
    return any(text in f for f in findings)


class QualityTests(unittest.TestCase):
    def test_diverse_cohort_passes(self):
        errors, warnings = run(cohort())
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_homogeneous_warm_competent_wry_cohort_is_flagged(self):
        people = cohort()
        for p in people.values():
            p["personality"]["temperament_tags"] = ["warm"]
            p["personality"]["humor_style"] = "wry"
            p["personality"]["public_face"] = "A warm smile and dry wit; fiercely loyal and competent."
        errors, warnings = run(people)
        self.assertTrue(has(errors, "temperament: warm 10/10"))
        self.assertTrue(has(warnings, "humour style 'wry'"))
        self.assertTrue(has(warnings, "stock phrase 'warm smile'"))
        self.assertTrue(has(warnings, "uses 3 stock phrases"))

    def test_incomplete_and_small_cohorts_do_not_fail_distributions(self):
        people = {k: v for k, v in list(cohort().items())[:6]}
        for p in people.values():
            p["personality"]["temperament_tags"] = ["warm"]
        errors, warnings = run(people)
        self.assertFalse(has(errors, "temperament:"))
        self.assertTrue(has(warnings, "warm already 6 of a planned 10"))
        small = {k: v for k, v in list(cohort(role="s91-small").items())[:3]}
        for p in small.values():
            p["personality"]["temperament_tags"] = ["warm"]
        self.assertFalse(has(sum(run(small), []), "temperament: warm"))

    def test_identical_vectors_and_tics_reject(self):
        people = cohort()
        a, b = list(people.values())[:2]
        b["personality"]["traits"] = dict(a["personality"]["traits"])
        b["personality"]["engine"]["tic"] = a["personality"]["engine"]["tic"].upper()
        errors, _ = run(people)
        self.assertTrue(has(errors, "identical personality trait vectors"))
        self.assertTrue(has(errors, "identical distinctive tic"))

    def test_near_vectors_error_warning_or_justified(self):
        people = cohort()
        a, b = list(people.values())[:2]
        b["personality"]["traits"] = dict(a["personality"]["traits"], pride=1)
        errors, warnings = run(people)
        self.assertFalse(has(errors, "trait distance"))
        self.assertTrue(has(warnings, "trait distance 1 < 3"))
        for k in ("humor_style", "temperament_tags"):
            b["personality"][k] = copy.deepcopy(a["personality"][k])
        b["speech"]["style"] = a["speech"]["style"]
        errors, _ = run(people)
        self.assertTrue(has(errors, "trait distance 1 < 3 and they also share"))
        b["personality"]["similarity_exception"] = [{"id": a["id"], "reason": "Twins raised apart; differ in history and goals."}]
        errors, warnings = run(people)
        self.assertFalse(has(errors + warnings, "trait distance"))

    def test_public_private_and_contradictions(self):
        people = cohort()
        p = people["npc-amber-0"]
        p["personality"]["private_self"] = p["personality"]["public_face"]
        q = people["npc-garnet-6"]          # shy
        q["personality"]["traits"]["assertiveness"] = 2
        r = people["npc-cobalt-2"]          # reserved allows sociability <= 1
        r["personality"]["traits"]["sociability"] = 2
        errors, warnings = run(people)
        self.assertTrue(has(errors, "npc-amber-0: public_face and private_self are identical"))
        self.assertTrue(has(errors, "npc-garnet-6: temperament 'shy' contradicts assertiveness 2"))
        self.assertTrue(has(warnings, "npc-cobalt-2: temperament 'reserved' sits uneasily with sociability 2"))

    def test_attractiveness_contradicts_presentation(self):
        people = cohort()
        people["npc-amber-0"]["appearance"]["attractiveness"] = "plain"
        errors, _ = run(people)
        self.assertTrue(has(errors, "presentation 'attractive' contradicts"))

    def test_missing_mandatory_fields(self):
        people = cohort()
        del people["npc-amber-0"]["personality"]["living"]["life_outside"]
        del people["npc-damson-3"]["relationships"]["romance"]
        del people["npc-elder-4"]["appearance"]["attractiveness"]
        people["npc-fennel-5"]["personality"]["humor_style"] = None
        errors, _ = run(people)
        for text in ("npc-amber-0: missing living-person item personality.living.life_outside",
                     "npc-damson-3: uncommitted adult requires relationships.romance",
                     "npc-elder-4: adult requires appearance.attractiveness",
                     "npc-fennel-5: missing mandatory personality.humor_style"):
            self.assertTrue(has(errors, text), text)

    def test_married_adult_needs_no_romance_and_minors_cannot_have_it(self):
        people = cohort()
        self.assertNotIn("romance", people["npc-indigo-8"]["relationships"])
        kid = person(7)
        kid["identity"].update(age=12, life_stage="child")
        kid["appearance"]["apparent_age"] = 12
        del kid["relationships"]["availability"]
        errors, _ = run({kid["id"]: kid})
        self.assertTrue(has(errors, "cannot carry an attractiveness classification"))
        kid["relationships"]["romance"] = {"style": "oblivious"}
        self.assertTrue(has(run({kid["id"]: kid})[0], "cannot carry a romance profile"))
        del kid["appearance"]["attractiveness"], kid["relationships"]["romance"]
        self.assertEqual(run({kid["id"]: kid})[0], [])

    def test_unknown_tags_and_nonhumanoid_skip(self):
        people = cohort()
        people["npc-amber-0"]["personality"]["living"]["fear_tags"] = ["spiders_of_doom"]
        self.assertTrue(has(run(people)[0], "unknown fear tag 'spiders_of_doom'"))
        wolf = {"id": "npc-wolf", "identity": {"species": "wolf", "roles": [ROLE]}}
        self.assertEqual(run({"npc-wolf": wolf})[0], [])

    def test_speech_length_warning(self):
        people = cohort()
        people["npc-amber-0"]["speech"]["sentence_len"] = "short"
        people["npc-amber-0"]["speech"]["samples"] = ["I have kept these ledgers in the back room for the better part of eleven long and patient years now."]
        self.assertTrue(has(run(people)[1], "npc-amber-0: speech samples average"))

    def test_repeated_hooks_and_history(self):
        people = cohort()
        shared = "Once carried a sealed letter across the frozen pass for a dying baron and never learned its contents."
        for cid in ("npc-amber-0", "npc-barley-1"):
            people[cid]["history"]["biography"] += " " + shared
        people["npc-cobalt-2"]["hooks"] = list(people["npc-damson-3"]["hooks"])
        warnings = run(people)[1]
        self.assertTrue(has(warnings, "npc-amber-0 and npc-barley-1: hooks/history repeat"))
        self.assertTrue(has(warnings, "identical hook"))
        people["npc-amber-0"]["relationships"]["household"] = people["npc-barley-1"]["relationships"]["household"] = "house-1"
        self.assertFalse(has(run(people)[1], "npc-amber-0 and npc-barley-1"))

    def test_romance_distribution_at_completion(self):
        people = cohort()
        for cid in ("npc-amber-0", "npc-barley-1", "npc-cobalt-2"):
            people[cid]["relationships"]["romance"]["style"] = "openly_flirtatious"
        self.assertTrue(has(run(people)[0], "romance style: openly_flirtatious 3/3"))

    def test_contract_resolution_and_receptionist_example(self):
        c = pq.load_contracts()
        roles = pq.load_roles()
        rec = pq.resolve(c, "s01-guild-receptionist", "temperament", roles)
        self.assertEqual((rec["count"], rec["by"]), ("primary", "tag"))
        self.assertAlmostEqual(sum((lo + hi) / 2 for lo, hi in rec["ranges"].values()), 1.0)
        self.assertEqual(pq.resolve(c, "s31-highway-bandit", "temperament", roles), c["categories"]["criminals"]["temperament"])
        self.assertEqual(pq.resolve(c, "s01-guild-registrar", "temperament", roles), c["defaults"]["temperament"])
        vocab = pq.load_vocabulary()
        for spec in [c["defaults"]["temperament"]] + [x["temperament"] for x in c["categories"].values() if "temperament" in x]:
            names = vocab["temperament"]["categories"] if spec["by"] == "category" else vocab["temperament"]["tags"]
            self.assertTrue(set(spec["ranges"]) <= set(names))
        self.assertEqual(set(c["defaults"]["romance"]["ranges"]), set(vocab["romance_styles"]))

    def test_capacity_supports_largest_cohort(self):
        report = pq.capacity_report()
        self.assertTrue(report["supported"])
        self.assertGreaterEqual(report["capacity_three_values_per_trait"], report["largest_role_qty"])
        values = (-2, -1, 0, 1, 2)
        code = [x for x in itertools.product(values, repeat=3) if sum((i + 1) * v for i, v in enumerate(x)) % 7 == 0]
        self.assertEqual(len(code), pq.capacity(dims=3))
        self.assertGreaterEqual(min(sum(abs(a - b) for a, b in zip(x, y)) for x, y in itertools.combinations(code, 2)), 3)

    def test_vocabulary_is_descriptive_and_matches_schema(self):
        vocab = pq.load_vocabulary()
        self.assertIs(vocab["runtime"], False)
        sizes = {"moods": (10, 15), "fears": (30, 50), "motivations": (30, 50), "flaws": (30, 50), "values": (20, 30),
                 "humour": (10, 15), "speech_styles": (15, 25), "triggers": (20, 30), "romance_styles": (8, 12)}
        for key, (lo, hi) in sizes.items():
            self.assertTrue(lo <= len(vocab[key]) <= hi, key)
            self.assertEqual(len(vocab[key]), len(set(vocab[key])), key)
        self.assertTrue(set(vocab["temperament"]["tags"].values()) <= set(vocab["temperament"]["categories"]))
        schema = json.loads((ROOT / "schema" / "character.schema.json").read_text())
        rom = schema["$defs"]["romance_profile"]["properties"]
        app = schema["properties"]["appearance"]["properties"]
        self.assertEqual(rom["style"]["enum"], vocab["romance_styles"])
        self.assertEqual(rom["jealousy"]["enum"], vocab["jealousy"])
        self.assertEqual(app["attractiveness"]["enum"], vocab["attractiveness"])
        self.assertEqual(app["body_build"]["enum"], vocab["body_build"])
        self.assertEqual(schema["properties"]["identity"]["properties"]["class_band"]["enum"], vocab["class_band"])

    def test_schema_conditionals(self):
        try:
            from jsonschema import Draft202012Validator
        except ImportError:
            self.skipTest("jsonschema not installed")
        schema = json.loads((ROOT / "schema" / "character.schema.json").read_text())
        blocks = {b["$comment"]: b for b in schema["allOf"] if str(b.get("$comment", "")).startswith("NPC-04")}
        minor = next(b for k, b in blocks.items() if "life stage" in k)
        eligible = next(b for k, b in blocks.items() if "uncommitted" in k)
        bad_minor = {"identity": {"life_stage": "child"}, "relationships": {"romance": {}}, "appearance": {}}
        self.assertFalse(Draft202012Validator(minor).is_valid(bad_minor))
        self.assertTrue(Draft202012Validator(minor).is_valid({"identity": {"life_stage": "adult"}, "relationships": {"romance": {}}}))
        single = {"relationships": {"availability": {"status": "single"}}}
        self.assertFalse(Draft202012Validator(eligible).is_valid(single))
        self.assertTrue(Draft202012Validator(eligible).is_valid({"relationships": {"availability": {"status": "married"}}}))

    def test_cohort_report(self):
        rep = pq.cohort_report(cohort(), ROLE, species=SPECIES, roles=ROLES)
        self.assertTrue(rep["complete"])
        self.assertEqual(rep["members"], 10)
        self.assertEqual(rep["temperament_categories"]["warm"], 3)
        self.assertEqual(sum(rep["romance_open_styles"].values()), 3)
        self.assertEqual(rep["errors"], [])


if __name__ == "__main__":
    unittest.main()
