"""Entity classes, age classes and library packs (NPC-12, NPC-13).

Run: python -m unittest discover -s assets/npc_library/v1 -p 'test_production_entities.py'
"""
import copy
import importlib.util
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

import production_entities as pe
import production_quality as pq

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("npc_library", ROOT / "npc_library.py")
npc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(npc)
SCHEMA = json.loads((ROOT / "schema" / "character.schema.json").read_text(encoding="utf-8"))
VALIDATOR = Draft202012Validator(SCHEMA)
RULES = npc.maturity_rules()
SLOTS = list(npc.VISUAL_SLOTS)


def _resolve(node):
    while "$ref" in node:
        node = SCHEMA["$defs"][node["$ref"].rsplit("/", 1)[1]]
    return node


def _fill(node):
    """Smallest instance of a schema node: every required property, enums take their first value."""
    node = _resolve(node)
    if "anyOf" in node:
        return _fill(node["anyOf"][0])
    if "const" in node:
        return node["const"]
    if "enum" in node:
        return node["enum"][0]
    if node.get("pattern") == "^[a-z][a-z0-9_]*$":
        return "plain_tag"
    t = node.get("type")
    if t == "object":
        return {k: _fill(node["properties"][k]) for k in node.get("required", [])}
    if t == "array":
        return [_fill(node.get("items", {"type": "string"})) for _ in range(node.get("minItems", 0))]
    if t == "integer":
        return max(node.get("minimum", 0), 1)
    if t == "string":
        return "Plain filler text. " * (node.get("minLength", 2) // 18 + 1)
    return None


def humanoid():
    """A schema-complete adult humanoid profile (status complete, eight slots)."""
    full = copy.deepcopy(SCHEMA)
    full["required"] = list(SCHEMA["properties"])
    for k in ("nature", "supernatural", "construct", "forms"):
        full["required"].remove(k)
    p = {k: _fill(SCHEMA["properties"][k]) for k in full["required"]}
    p["identity"] = _fill(SCHEMA["properties"]["identity"]) | {
        "culture": "Riverland", "social_class": "working folk", "species": "human", "age": 30, "life_stage": "adult",
        "pronoun": "she", "languages": ["common"], "roles": ["s01-guild-receptionist"], "tier": "extra"}
    app = _fill(SCHEMA["properties"]["appearance"])
    for k in ("hair", "eyes", "face", "facial_hair", "grooming"):
        app[k] = _fill(SCHEMA["properties"]["appearance"]["properties"][k])
    p["appearance"] = app | {"apparent_age": 30, "height_cm": 170}
    p["wardrobe"] = _fill(SCHEMA["properties"]["wardrobe"])
    p["speech"] = _fill(SCHEMA["properties"]["speech"])
    pers = SCHEMA["properties"]["personality"]
    p["personality"] = {k: _fill(pers["properties"][k]) for k in pers["properties"] if k in pers["required"] or k in
                        ("goals", "motivation", "principles", "strengths", "weaknesses", "humor", "social", "authority",
                         "strangers", "kin", "threatened", "embarrassed", "fortune", "public_face", "private_self",
                         "contradiction", "temperament_tags", "humor_style", "living")}
    p["status"], p["rating"], p["id"] = "complete", "PG", "npc-test-person"
    variant = _fill(SCHEMA["properties"]["visuals"]["properties"]["variants"]["items"])
    p["visuals"] = {"style": "default", "variants": [
        variant | {"id": f"npc-test-person.v{i:02d}", "slot": s, "rating": "PG", "status": "not_generated", "asset": None,
                   "life_basis": "Her profile schedule and facts."} for i, s in enumerate(SLOTS, 1)]}
    return p


def errors(p):
    return [e.message for e in VALIDATOR.iter_errors(p)]


def beast(cls="animal", kind="kind:wolf"):
    p = humanoid()
    for k in ("wardrobe", "speech"):
        p.pop(k)
    for k in ("hair", "eyes", "face", "facial_hair", "grooming"):
        p["appearance"].pop(k)
    keep = ("traits", "values", "fears", "habits", "temperament")
    p["personality"] = {k: v for k, v in p["personality"].items() if k in keep}
    p["identity"].update(entity_class=cls, species=kind, pronoun="it", languages=[], full_name="Greyfang",
                         preferred_name="Greyfang", age=6)
    for k in ("culture", "social_class"):
        p["identity"].pop(k)
    p["appearance"]["physical_form"] = "beast"
    p["nature"] = {"behaviour": "Ranges the yard at night and checks every gate twice.", "temperament": "watchful",
                   "routine": "Sleeps through the morning, eats at dusk, patrols until dawn.", "bond": "Follows the steward everywhere.",
                   "diet": "mutton scraps and bones"}
    return p


class SchemaClasses(unittest.TestCase):
    def test_fixture_humanoid_is_schema_valid(self):
        self.assertEqual(errors(humanoid()), [])

    def test_humanoid_still_requires_full_fields(self):
        for drop in (("wardrobe",), ("speech",), ("appearance", "hair"), ("appearance", "face"), ("identity", "culture"),
                     ("personality", "public_face"), ("personality", "living")):
            p = humanoid()
            node = p
            for k in drop[:-1]:
                node = node[k]
            node.pop(drop[-1])
            self.assertTrue(errors(p), drop)
        p = humanoid()
        p["identity"]["pronoun"] = "it"
        self.assertTrue(errors(p))
        p = humanoid()
        p["identity"]["languages"] = []
        self.assertTrue(errors(p))

    def test_wolf_valid_without_hair_clothes_or_speech(self):
        self.assertEqual(errors(beast()), [])
        p = beast()
        p.pop("nature")
        self.assertTrue(errors(p))
        p = beast()
        p["appearance"].pop("physical_form")
        self.assertTrue(errors(p))
        p = beast()
        p["relationships"]["romance"] = {}
        self.assertTrue(errors(p))

    def test_sentient_sword_construct_valid(self):
        p = beast("construct", "kind:sentient_object")
        p.pop("nature")
        p["appearance"]["physical_form"] = "object"
        p["construct"] = {"material": "star-iron blade, ash grip", "power_source": "a bound oath-spirit in the pommel stone",
                          "origin": "Forged by a hill-temple smith for a warden who died at the ford.", "upkeep": "oil and whetstone"}
        p["identity"].update(age_class="ageless", age_basis="A forged object; its mind has no natural lifespan and does not age.",
                             age=240, full_name="Oathkeeper", preferred_name="Oathkeeper")
        p["identity"]["placement"]["requires"] = ["sentient_objects"]
        self.assertEqual(errors(p), [])
        self.assertEqual(pe.entity_findings(p, RULES), [])
        p.pop("construct")
        self.assertTrue(errors(p))

    def test_shapeshifter_two_forms(self):
        p = humanoid()
        p["identity"].update(entity_class="shapeshifter", species="werewolf")
        self.assertTrue(errors(p))                       # forms required
        wolf_look = dict(p["appearance"]["look"], hair="grey", build="heavy")
        p["forms"] = [{"name": "wolf form", "physical_form": "beast", "look": wolf_look,
                       "description": "A great grey wolf with a torn left ear and the same amber eyes as her human form.",
                       "change": "At will in moonlight, slowly and with pain; she cannot hold it past dawn."}]
        self.assertEqual(errors(p), [])
        self.assertEqual(pe.entity_findings(p, RULES), [])
        p["forms"].append(dict(p["forms"][0]))
        self.assertIn("distinct names", " ".join(pe.entity_findings(p, RULES)))

    def test_ageless_needs_basis(self):
        p = beast("construct", "kind:sentient_object")
        p["identity"]["age_class"] = "ageless"
        self.assertTrue(errors(p))


class EntityRules(unittest.TestCase):
    def test_pack_maturity_and_fail_closed(self):
        p = humanoid()
        p["identity"].update(species="pack:hobgoblin", entity_class="nonhuman_intelligent")
        self.assertIn("species:hobgoblin", " ".join(pe.entity_findings(p, RULES)))
        p["identity"]["placement"]["requires"] = ["species:hobgoblin"]
        self.assertEqual(pe.entity_findings(p, RULES), [])
        self.assertFalse(npc.is_minor(p, RULES))
        p["identity"]["species"] = "pack:unknown"
        self.assertIn("fail closed", " ".join(pe.entity_findings(p, RULES)))
        self.assertTrue(npc.is_minor(p, RULES))

    def test_every_catalogue_species_tag_has_a_pack(self):
        tags = {t[8:] for s in npc.catalog()["sections"] for r in s["roles"] for t in r["requires"] if t.startswith("species:")}
        packs = pe.load_packs()
        self.assertEqual(tags, set(packs["packs"]))
        self.assertFalse(packs["deployable"])
        self.assertTrue(all(RULES["pack:" + t]["deployable"] is False for t in tags))

    def test_ageless_rule(self):
        p = humanoid()
        p["identity"]["age"] = 500
        self.assertIn("exceeds", " ".join(pe.entity_findings(p, RULES)))
        p["identity"].update(age_class="ageless", age_basis="Wants to stay young forever for the plot of the story.")
        self.assertIn("ageless is for", " ".join(pe.entity_findings(p, RULES)))
        p["identity"]["placement"]["requires"] = ["ageless"]
        self.assertIn("not a placement tag", " ".join(pe.entity_findings(p, RULES)))
        v = humanoid()
        v["identity"].update(species="vampire", age=900, age_class="undying", age_basis="Turned in the old war; vampires do not age.")
        self.assertEqual(pe.entity_findings(v, RULES), [])

    def test_minor_of_any_class_is_pg(self):
        pup = beast()
        pup["identity"].update(age=1, life_stage="child")
        self.assertTrue(npc.is_minor(pup, RULES))
        self.assertFalse(npc.is_minor(beast(), RULES))      # a six-year-old wolf is grown
        sword = beast("construct", "kind:sentient_object")
        sword["identity"]["age"] = 5
        self.assertTrue(npc.is_minor(sword, RULES))         # no age floor bypass for constructs
        for p in (pup, sword):
            p["rating"] = "PG-13"
            self.assertIn("PG only", " ".join(pe.entity_findings(p, RULES)))
        child = humanoid()
        child["identity"].update(age=10, life_stage="child")
        child["appearance"]["apparent_age"] = 10
        child["appearance"]["attractiveness"] = "attractive"
        self.assertTrue(errors(child))                     # no attractiveness for a minor
        self.assertTrue(npc.is_minor(child, RULES))

    def test_quality_adapted_for_animals(self):
        species = {"kind:wolf": {"humanoid": False, "lifespan": {"adult_at": 2}}}
        roles = {"s01-guild-receptionist": {"qty": 99, "section": 1}}
        e, _ = pq.quality_findings({"w": beast()}, species=species, roles=roles)
        self.assertEqual(e, [])
        bad = beast()
        bad["nature"]["bond"] = ""
        bad["appearance"]["attractiveness"] = "attractive"
        e, _ = pq.quality_findings({"w": bad}, species=species, roles=roles)
        self.assertTrue(any("nature.bond" in x for x in e) and any("attractiveness" in x for x in e))


class SlotStandard(unittest.TestCase):
    def test_slots_and_statuses(self):
        var = SCHEMA["properties"]["visuals"]["properties"]["variants"]
        self.assertEqual(var["items"]["properties"]["slot"]["enum"], SLOTS)
        self.assertNotIn("queued", var["items"]["properties"]["status"]["enum"])
        self.assertEqual(set(var["items"]["allOf"][0]["if"]["properties"]["slot"]["enum"]), npc.LIFE_SLOTS)
        st = npc.style()
        self.assertTrue(all(s.get("nonhuman_direction") for s in st["slots"]))

    def test_export_carries_portrait_resolution_and_nonhuman_guidance(self):
        st = npc.style()
        p = humanoid()
        job = npc.expand(p, p["visuals"]["variants"][0], st)
        self.assertEqual((job["aspect"], job["resolution"]), ("3:4", [1536, 2048]))
        self.assertIn("Premium Japanese fantasy anime", job["prompt"])
        self.assertIn("top of the head to mid-thigh", job["prompt"])
        default = st["styles"]["default"]
        self.assertEqual((default["aspect"]["portrait"], default["resolution"]["portrait"]), ("3:4", [1536, 2048]))
        self.assertIn("technique only", default["technique_reference"])
        self.assertNotIn("Nonhuman", job["prompt"])
        wolf = beast()
        self.assertIn("Nonhuman", npc.expand(wolf, wolf["visuals"]["variants"][1], st)["prompt"])


if __name__ == "__main__":
    unittest.main()
