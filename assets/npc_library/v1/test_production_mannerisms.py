"""Mannerism uniqueness (contracts/mannerism_families.json, production_mannerisms)."""
import copy
import unittest

import npc_library as npc
import production_mannerisms as m

STD = dict(m.load_standard(), grandfathered={"note": "x", "items": {}})


def prof(tic=None, habits=(), gestures=()):
    return {"personality": {"engine": {"tic": tic} if tic else {}, "habits": list(habits)},
            "speech": {"gestures": list(gestures)}}


def run(ps, std=STD):
    return m.mannerism_findings(ps, std)


def named(lines, cid):
    return [x for x in lines if x.startswith(cid + ":")]


class MustFlag(unittest.TestCase):
    def test_tap_and_listen_family_over_cap(self):
        ps = {"npc-a": prof(habits=["taps every pot with a knuckle and listens before she praises it"]),
              "npc-b": prof(gestures=["taps the cask with a knuckle and listens"]),
              "npc-c": prof(habits=["raps a blade with a steel rod and hears it out"])}
        _, w = run(ps)
        for cid in ps:
            self.assertTrue(any("taps a thing and listens" in x for x in named(w, cid)), cid)

    def test_animals_by_name_out_of_ten_flour(self):
        for texts, label in ((["greets every dog on his beat by name", "talks to the hens by name",
                               "knows every carter's horse by name"], "animals by name"),
                             (["scores everything out of ten", "judges whatever is in front of her aloud, out of ten",
                               "rates the light in every room aloud"], "out of ten"),
                             (["dusts flour off her hands before answering", "taps the flour off his hands",
                               "brushes flour from her sleeves"], "flour")):
            ps = {f"npc-{i}": prof(habits=[t]) for i, t in enumerate(texts)}
            _, w = run(ps)
            self.assertEqual(len([x for x in w if label in x]), 3, label)

    def test_verb_object_key_over_cap(self):
        ps = {"npc-a": prof(habits=["pushes her spectacles up her nose when she has decided"]),
              "npc-b": prof(gestures=["pushes his spectacles up with one knuckle when nervous"]),
              "npc-c": prof(habits=["pushes the spectacles back to read a sum"])}
        _, w = run(ps)
        self.assertEqual(len([x for x in w if "'push:spectacl'" in x]), 3)

    def test_near_exact_copy_is_an_error_for_both(self):
        ps = {"npc-a": prof(gestures=["slaps her knee when she laughs"]),
              "npc-b": prof(gestures=["slaps his own knee when he laughs"])}
        e, _ = run(ps)
        self.assertEqual(len(e), 2)
        self.assertIn("near-exact copy", e[0])

    def test_grandfathered_profiles_count_toward_the_cap(self):
        std = copy.deepcopy(STD)
        std["grandfathered"]["items"] = {"family:out-of-ten": ["npc-a", "npc-b"], "copy": ["npc-a"]}
        ps = {"npc-a": prof(habits=["scores everything out of ten"]),
              "npc-b": prof(tic="marks the weather out of ten"),
              "npc-c": prof(habits=["gives each loaf a mark out of ten"])}
        e, w = run(ps, std)
        self.assertEqual([x.split(":")[0] for x in w if "out of ten" in x], ["npc-c"])
        ps["npc-d"] = prof(habits=["scores everything out of ten"])           # copies npc-a: npc-a grandfathered
        e, _ = run(ps, std)
        self.assertEqual([x.split(":")[0] for x in e], ["npc-d"])


class MustNotFlag(unittest.TestCase):
    def test_plain_body_language_is_not_keyed_or_copied(self):
        ps = {f"npc-{i}": prof(gestures=["folds his hands", "tilts her head", "clasps his hands behind his back",
                                         "nods once"]) for i in range(5)}
        e, w = run(ps)
        self.assertEqual((e, w), ([], []))

    def test_one_profile_restating_its_own_mannerism_counts_once(self):
        ps = {"npc-a": prof(tic="dusts flour off her hands before answering",
                            habits=["dusts the flour off her hands before she answers anyone"],
                            gestures=["dusts flour off her hands"]),
              "npc-b": prof(habits=["taps the flour off his hands"])}
        self.assertEqual(run(ps), ([], []))

    def test_two_users_are_within_the_cap(self):
        ps = {"npc-a": prof(habits=["greets every dog on his beat by name"]),
              "npc-b": prof(habits=["talks to the hens by name in the orchard"])}
        self.assertEqual(run(ps)[1], [])

    def test_context_separates_concepts(self):
        ps = {"npc-a": prof(habits=["asks after children by name, with their naming day"]),       # people, not animals
              "npc-b": prof(habits=["taps the ledger twice before he signs"]),                     # taps, no listening
              "npc-c": prof(habits=["listens at doors with a cup"]),                               # listens, no tap
              "npc-d": prof(habits=["names every ewe in the fold by name"]),
              "npc-e": prof(habits=["greets each aurochs by name every morning"])}
        _, w = run(ps)
        self.assertEqual(w, [])

    def test_shared_verb_is_not_a_copy(self):
        ps = {"npc-a": prof(gestures=["taps the cask with a knuckle and listens"]),
              "npc-b": prof(gestures=["taps a pot with a knuckle and tilts her head to listen"])}
        self.assertEqual(run(ps)[0], [])


class Library(unittest.TestCase):
    def test_standard_is_documented_and_grandfathered(self):
        std = m.load_standard()
        self.assertIn("owner may order retro-fix", std["grandfathered"]["note"])
        self.assertTrue({"tap-and-listen", "animal-by-name", "out-of-ten", "flour-dusting"}
                        <= {f["id"] for f in std["families"]})
        for item in std["grandfathered"]["items"]:
            self.assertRegex(item, r"^(?:family:[a-z-]+|key:\S+:\S+|copy)$")

    def test_wired_into_validate(self):
        import inspect
        self.assertIn("mannerism_findings(valid)", inspect.getsource(npc.validate))


if __name__ == "__main__":
    unittest.main()
