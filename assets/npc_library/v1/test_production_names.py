import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import production_names as pn  # noqa: E402

STD = pn.load_standards()
SPECIES = pn.load_species_rules()


def person(cid, full, species="human", preferred=None, culture="river kingdoms", roles=("r-x",), site=None,
           aliases=(), titles=(), family=(), household=None, family_note="none"):
    tokens = full.split(",")[0].split(" of ")[0].split()
    if preferred is None:
        preferred = tokens[-1] if STD["species"].get(species, {}).get("order") == "clan_first" else tokens[0]
    return {"id": cid, "identity": {"full_name": full, "preferred_name": preferred, "species": species, "culture": culture,
                                    "roles": list(roles), "aliases": list(aliases), "titles": list(titles),
                                    "placement": {"settlements": ["town"], "site": site or f"site-{cid}", "availability": "x", "requires": []}},
            "relationships": {"household": household, "family_note": family_note, "family": [dict(id=i, relation=r) for i, r in family], "others": []}}


def run(*profiles):
    return pn.name_findings({p["id"]: p for p in profiles}, SPECIES, STD)


def has(findings, text):
    return any(text in f for f in findings)


class StandardsShape(unittest.TestCase):
    def test_all_species_covered_and_audit_fields(self):
        self.assertEqual(set(STD["species"]), set(SPECIES))
        for sid, row in STD["species"].items():
            self.assertEqual(row["canonical_naming"], SPECIES[sid]["naming"])
            for k in ("phonetics", "structure", "full_name_examples", "notes", "order", "family_rule", "titles", "bynames", "class"):
                self.assertTrue(row.get(k), (sid, k))
        self.assertGreaterEqual(len(STD["species"]["human"]["cultures"]), 4)
        self.assertEqual(set(STD["beastkin_kindreds"]), set(SPECIES["beastkin"]["kindreds"]))
        self.assertEqual(set(STD["species"]["beastkin"]["cultures"]), set(SPECIES["beastkin"]["kindreds"]))

    def test_examples_are_fresh_and_valid(self):
        bad = {pn.norm(x) for x in STD["global"]["discouraged_given"] + STD["global"]["retired_examples"]}
        profiles, i = [], 0
        for sid, row in STD["species"].items():
            exs = {e: "" for e in row["full_name_examples"]}
            for c in row.get("cultures", {}).values():
                exs.update({e: c["match"][0] for e in c["examples"]})
            for e, cult in exs.items():
                i += 1
                given = pn.parse_name(e, row, STD)["given"]
                self.assertNotIn(pn.norm(given), bad, e)
                profiles.append(person(f"npc-ex{i}", e, sid, preferred=given, culture=cult, roles=(f"r{i}",)))
        errors, warnings = run(*profiles)
        self.assertEqual((errors, warnings), ([], []))


class Duplicates(unittest.TestCase):
    def test_exact_duplicate_is_error(self):
        e, _ = run(person("npc-a", "Ottilde Shearman"), person("npc-b", "ottilde  shearman".title().replace("  ", " ")))
        self.assertTrue(has(e, "duplicate full name"))

    def test_near_duplicate_is_warning(self):
        e, w = run(person("npc-a", "Gerrot Pewterer"), person("npc-b", "Gerrat Pewtere", roles=("r-y",)))
        self.assertFalse(has(e, "duplicate"))
        self.assertTrue(has(w, "near-duplicate"))

    def test_short_names_use_distance_one(self):
        _, w = run(person("npc-a", "Grik of Saltcellar", "goblin", culture="warren", roles=("a",)),
                   person("npc-b", "Zub of Saltcellar", "goblin", culture="warren", roles=("b",)))
        self.assertFalse(has(w, "near-duplicate"))
        _, w = run(person("npc-a", "Grik of Saltcellar", "goblin", culture="warren", roles=("a",)),
                   person("npc-b", "Grok of Ashpit", "goblin", culture="warren", roles=("b",)))
        self.assertTrue(has(w, "near-duplicate"))


class Frequency(unittest.TestCase):
    def test_ordinary_given_limit(self):
        ps = [person(f"npc-{i}", f"Hedwen {fam}", roles=(f"r{i}",)) for i, fam in enumerate(["Pewterer", "Shearman", "Hobbes"])]
        e, _ = run(*ps)
        self.assertFalse(has(e, "used"))
        e, _ = run(*ps, person("npc-9", "Hedwen Barlowe", roles=("r9",)))
        self.assertTrue(has(e, "'hedwen' used 4x"))

    def test_discouraged_given_limit_is_one(self):
        e, _ = run(person("npc-a", "Lyra Pewterer"))
        self.assertEqual(e, [])
        e, _ = run(person("npc-a", "Lyra Pewterer"), person("npc-b", "Lyra Shearman", roles=("r-y",)))
        self.assertTrue(has(e, "discouraged/example name 'lyra' used 2x"))

    def test_hard_ban(self):
        e, _ = run(person("npc-a", "Elara Voss"))
        self.assertTrue(has(e, "famous identity"))
        e, _ = run(person("npc-b", "Drizzt Anzhereth", "dark_elf", culture="under"))
        self.assertTrue(has(e, "famous identity"))

    def test_oni_clan_does_not_count_as_given(self):
        ps = [person(f"npc-o{i}", f"Tsurumaki {g}", "oni", culture="storm isles", roles=(f"r{i}",))
              for i, g in enumerate(["Hoku", "Asane", "Tomeji", "Kiyu"])]
        e, w = run(*ps)
        self.assertEqual(e, [])
        self.assertFalse(has(w, "start with 'tsur'"))


class Structure(unittest.TestCase):
    def test_apostrophe_and_digits_are_errors(self):
        e, _ = run(person("npc-a", "Zir'eth Anzhereth", "dark_elf", culture="under"))
        self.assertTrue(has(e, "apostrophe"))
        e, _ = run(person("npc-b", "Thessarok of the Salt Line 9", "drakekin", culture="drake"))
        self.assertTrue(has(e, "digit"))

    def test_oni_clan_first_ok_and_reversed_error(self):
        e, w = run(person("npc-a", "Motozane Kiyu", "oni", culture="storm isles"))
        self.assertEqual((e, w), ([], []))
        e, _ = run(person("npc-b", "Kiyu Motozane", "oni", culture="storm isles", preferred="Kiyu"))
        self.assertTrue(has(e, "clan-first"))

    def test_secret_name_in_public_field(self):
        e, _ = run(person("npc-a", "Hawkweed of the Bloom Court", "fae", culture="bloom", aliases=["true name: Ysoldrath"]))
        self.assertTrue(has(e, "secret/true name"))

    def test_phonology_is_warning_only(self):
        e, w = run(person("npc-a", "Zxyqtor Anzhereth", "dark_elf", culture="under", preferred="Zxyqtor"))
        self.assertEqual(e, [])
        self.assertTrue(has(w, "phonology"))

    def test_byname_and_honorific_in_full_name_warn(self):
        _, w = run(person("npc-a", "Dushka of the Salt Wells, called Ironjaw", "orc", culture="gharzad"))
        self.assertTrue(has(w, "byname"))
        _, w = run(person("npc-b", "Ser Gerrot Pewterer", preferred="Gerrot"))
        self.assertTrue(has(w, "honorific"))
        e, w = run(person("npc-c", "Lady Sloe of the Frost Court", "fae", preferred="Sloe", culture="frost"))
        self.assertEqual((e, w), ([], []))

    def test_dwarf_missing_patronymic_warns(self):
        _, w = run(person("npc-a", "Hegga Stonehand of Clan Varrund", "dwarf", culture="karn hold"))
        self.assertTrue(has(w, "not a patronymic"))

    def test_preferred_name_must_be_recorded(self):
        _, w = run(person("npc-a", "Gerrot Pewterer", preferred="Gerry"))
        self.assertTrue(has(w, "preferred_name"))
        _, w = run(person("npc-b", "Gerrot Pewterer", preferred="Gerry", aliases=["Gerry"]))
        self.assertFalse(has(w, "preferred_name"))


class Clustering(unittest.TestCase):
    def test_prefix_and_same_given_in_role(self):
        _, w = run(person("npc-a", "Brannoc Pewterer", roles=("guild-clerk",)), person("npc-b", "Brannet Shearman", roles=("guild-clerk",)))
        self.assertTrue(has(w, "start with 'bran'"))
        _, w = run(person("npc-a", "Hedwen Pewterer", roles=("guild-clerk",)), person("npc-b", "Hedwen Shearman", roles=("guild-clerk",)))
        self.assertTrue(has(w, "given name 'hedwen' shared"))

    def test_initial_clustering(self):
        names = ["Tobbet", "Tamsell", "Tidda", "Ottilde", "Gerrot", "Hedwen"]
        ps = [person(f"npc-{i}", f"{g} Fam{chr(97 + i)}ley", roles=("guild-clerk",)) for i, g in enumerate(names)]
        _, w = run(*ps)
        self.assertTrue(has(w, "start with 'T'"))


class Kin(unittest.TestCase):
    def test_dwarf_father_son_patronymic_clean(self):
        father = person("npc-f", "Brod Ulmarsson of Clan Varrund", "dwarf", culture="karn", roles=("smith",),
                        family=[("npc-s", "child")], household="hh-1")
        son = person("npc-s", "Torvik Brodsson of Clan Varrund", "dwarf", culture="karn", roles=("smith",),
                     family=[("npc-f", "parent")], household="hh-1")
        e, w = run(father, son)
        self.assertEqual((e, w), ([], []))

    def test_dwarf_matronymic_from_mother_is_fine(self):
        mother = person("npc-m", "Hegga Brodsdottir of Clan Varrund", "dwarf", culture="karn")
        child = person("npc-c", "Ulmar Heggason of Clan Varrund", "dwarf", culture="karn", family=[("npc-m", "parent")])
        self.assertEqual(run(mother, child), ([], []))

    def test_dwarf_copied_surname_warns(self):
        father = person("npc-f", "Brod Ulmarsson of Clan Varrund", "dwarf", culture="karn")
        son = person("npc-s", "Torvik Ulmarsson of Clan Varrund", "dwarf", culture="karn", family=[("npc-f", "parent")])
        _, w = run(father, son)
        self.assertTrue(has(w, "copies a parent's patronymic"))

    def test_oni_parent_child_clan(self):
        mother = person("npc-m", "Akebashi Tomeji", "oni", culture="storm isles", family=[("npc-c", "child")])
        child = person("npc-c", "Akebashi Hoku", "oni", culture="storm isles")
        self.assertEqual(run(mother, child), ([], []))
        child2 = person("npc-c", "Motozane Hoku", "oni", culture="storm isles")
        _, w = run(mother, child2)
        self.assertTrue(has(w, "matches no linked parent's clan"))

    def test_human_inherited_and_explained_exception(self):
        parent = person("npc-p", "Gerrot Pewterer", family=[("npc-c", "child")])
        child = person("npc-c", "Tidda Shearman")
        _, w = run(parent, child)
        self.assertTrue(has(w, "matches no linked parent"))
        child = person("npc-c", "Tidda Shearman", family_note="Took her mother's name after the flood.")
        _, w = run(parent, child)
        self.assertFalse(has(w, "matches no linked parent"))

    def test_northern_human_patronymic(self):
        parent = person("npc-p", "Kolbein Ormsen", culture="north fjords", family=[("npc-c", "child")])
        child = person("npc-c", "Yrsa Kolbeinsdotter", culture="north fjords")
        self.assertEqual(run(parent, child), ([], []))

    def test_fae_and_goblin_kin_not_checked(self):
        a = person("npc-a", "Hawkweed of the Bloom Court", "fae", culture="bloom", family=[("npc-b", "child")])
        b = person("npc-b", "Sloe of the Frost Court", "fae", culture="frost")
        self.assertEqual(run(a, b), ([], []))


class Capacity(unittest.TestCase):
    def test_every_species_has_capacity(self):
        for sid in STD["species"]:
            r = pn.capacity_report(sid, STD)
            self.assertGreater(r["given_usable"], 500, sid)
            self.assertGreaterEqual(r["full_usable"], r["given_usable"], sid)

    def test_borrowers_count_donors_once(self):
        r = pn.capacity_report("vampire", STD)
        self.assertEqual(len(r["shares_pool_with"]), len(set(r["shares_pool_with"])))
        self.assertIn("human", r["shares_pool_with"])

    def test_list_input_accepted(self):
        e, _ = pn.name_findings([person("npc-a", "Gerrot Pewterer"), person("npc-b", "Gerrot Pewterer")], SPECIES, STD)
        self.assertTrue(has(e, "duplicate full name"))


if __name__ == "__main__":
    unittest.main()
