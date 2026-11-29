"""NPC-30 checks: emotional-portrait clothing, adult terminology, concealment hooks, the story-premise registry and
its similarity screen, and the revised review scoring. Each check has a failing case and the false-positive cases
found in the library (past framing, other people, speech, minors, kid leather, undecided choices)."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

import npc_library as npc
import production_npc27 as n27
import production_npc30 as n30
import production_records as records
from production_contracts import RUBRIC, Contract, rubric_approved, rubric_grade, unresolved_findings


def adult(**over):
    p = {"id": "npc-tessa-vane",
         "identity": {"full_name": "Tessa Vane", "preferred_name": "Tessa", "aliases": [], "roles": ["s01-guild-receptionist"],
                      "social_class": "working; a clerk on wages", "occupation": "guild clerk"},
         "appearance": {"master": "A human woman of twenty-four in a grey wool dress.", "marks": []},
         "personality": {"public_face": "The quick clerk at the front desk.", "private_self": "A tired young woman.",
                         "contradiction": "Preaches thrift, buys ribbons.", "temperament": "brisk", "principles": [],
                         "living": {"triggers": []}},
         "history": {"biography": "Tessa came to Corrow at twenty.",
                     "facts": [{"text": "Keeps the ferry inn at Corrow.", "sensitivity": "public"}]},
         "hooks": [], "speech": {"samples": []},
         "visuals": {"variants": [
             {"id": "npc-tessa-vane.v01", "slot": "master_portrait", "clothing": "A grey wool dress, a blue apron.",
              "pose": "standing at the desk", "expression": "brisk"},
             {"id": "npc-tessa-vane.v05", "slot": "emotional", "clothing": "A grey wool dress, a blue apron.",
              "pose": "hands over her face", "expression": "tearful"}]}}
    for k, v in over.items():
        p[k] = v
    return p


def with_field(path, value, base=None):
    p = copy.deepcopy(base or adult())
    node = p
    keys = path.split(".")
    for k in keys[:-1]:
        node = node[int(k)] if isinstance(node, list) else node[k]
    last = keys[-1]
    if isinstance(node, list):
        node[int(last)] = value
    else:
        node[last] = value
    return p


class EmotionalClothing(unittest.TestCase):
    def test_exact_copy_passes(self):
        self.assertEqual(n30.clothing_findings(adult()), [])

    def test_any_difference_fails(self):
        for text in ("A grey wool dress, a blue apron", "A grey wool dress,  a blue apron.", "A nightgown and shawl."):
            p = with_field("visuals.variants.1.clothing", text)
            errors = n30.clothing_findings(p)
            self.assertEqual(len(errors), 1, text)
            self.assertIn("exact copy", errors[0])

    def test_missing_clothing_fails_and_missing_slot_is_left_to_validate(self):
        self.assertIn("both need clothing", n30.clothing_findings(with_field("visuals.variants.1.clothing", ""))[0])
        p = adult()
        del p["visuals"]["variants"][1]
        self.assertEqual(n30.clothing_findings(p), [])

    def test_wardrobe_change_reason_on_the_emotional_variant_fails(self):
        p = adult()
        p["visuals"]["variants"][1]["wardrobe_change_reason"] = "nightclothes for the scene"
        errors = n30.clothing_findings(p)
        self.assertEqual(len(errors), 1)
        self.assertIn("wardrobe_change_reason", errors[0])
        p["visuals"]["variants"][0]["wardrobe_change_reason"] = "x"      # other slots are validate's own business
        del p["visuals"]["variants"][1]["wardrobe_change_reason"]
        self.assertEqual(n30.clothing_findings(p), [])

    def test_wired_into_profile_depth(self):
        p = with_field("visuals.variants.1.clothing", "A nightgown.")
        self.assertTrue(any("exact copy" in e for e in npc.npc30_findings(p, False)[0]))


class AdultTerminology(unittest.TestCase):
    FLAGGED = [  # (field, text): real phrasings from the library
        ("personality.public_face", "The shy elf girl at the end of the herb row who sells good roots."),
        ("personality.public_face", "The Colley girl who took over the forge when her father lost his hand."),
        ("personality.public_face", "The wingfolk sugar-girl of the coast fairs."),
        ("personality.private_self", "A homesick village lad who practises with a candle on the river steps."),
        ("personality.private_self", "A boy from a net-menders' lane who sleeps badly."),
        ("identity.social_class", "poor; a serving girl on wages, renting a cot"),
        ("personality.temperament", "cheerful, though she is still a girl at heart"),
        ("appearance.master", "A young elf girl of nineteen in a green dress."),
    ]
    PASSING = [  # past framing, other people, quantifiers, similes, compounds, kid leather
        ("appearance.marks.0", "a scar through the left eyebrow from a fall on under-city stairs as a girl"),
        ("personality.contradiction", "When she was a girl she swore never to marry; now she keeps a wedding chest."),
        ("personality.private_self", "A woman who has not been home since her boyhood friend died."),
        ("personality.principles", ["no child is stupid, only behind", "never fight a child or a starving man"]),
        ("personality.public_face", "The landlord who bawls at the pot-boy and pays him double."),
        ("personality.public_face", "The Oven Boy, the big rookie who set the practice yard alight."),
        ("visuals.variants.0.pose", "crouched beside the wheel showing a boy how to grease the axle"),
        ("visuals.variants.0.expression", "delighted, like a boy"),
        ("visuals.variants.0.clothing", "a charcoal robe, black kid gloves and smoked-glass spectacles"),
        ("personality.public_face", "A clerk who calls everyone \"my lad\" and means it."),
        ("personality.living.triggers", [{"tag": "condescension", "text": "being called 'hill girl'"}]),
        ("personality.goals", {"long": ["train one desk girl who stays"]}),
        ("personality.living", {"possession": "a cedar hive his mother built for him when he was a boy"}),
    ]

    def test_present_descriptions_of_an_adult_fail(self):
        for path, text in self.FLAGGED:
            p = with_field(path, text)
            if path.startswith("visuals"):
                p["visuals"]["variants"][0]["clothing"] = p["visuals"]["variants"][1]["clothing"]
            errors = n30.juvenile_findings(p, False)
            self.assertEqual(len(errors), 1, (path, text, errors))
            self.assertIn(path, errors[0])

    def test_past_other_people_speech_and_leather_pass(self):
        for path, text in self.PASSING:
            p = adult()
            if path == "appearance.marks.0":
                p["appearance"]["marks"] = [text]
            else:
                p = with_field(path, text)
            self.assertEqual(n30.juvenile_findings(p, False), [], (path, text))

    def test_history_hooks_speech_and_relationships_are_not_read(self):
        p = adult(hooks=["The girl at the desk is Tessa."], speech={"samples": ["I'm only a girl, sir."]})
        p["history"]["facts"].append({"text": "A girl of nine when the ferry sank.", "sensitivity": "public"})
        p["relationships"] = {"others": [{"id": None, "name": "Pell", "relation": "the stable boy"}]}
        self.assertEqual(n30.juvenile_findings(p, False), [])

    def test_self_inclusive_plurals_fail(self):
        cases = [("personality.living", {"life_outside": "shares a loft with three other girls on Chandlers' Steps"}),
                 ("personality.living", {"life_outside": "a bed in a dormitory of hill girls above a draper's"}),
                 ("personality.social", "her friends are the other shop girls on Bridge End"),
                 ("schedule", {"rest": "the bunkhouse, one of the stable lads"}),
                 ("visuals.variants.0.environment", "the yard at dusk, laughing with the other stable lads"),
                 ("visuals.variants.0.constraints", ["she sits among her fellow kitchen girls, all adults"])]
        for path, value in cases:
            errors = n30.juvenile_findings(with_field(path, value), False)
            self.assertEqual(len(errors), 1, (path, value, errors))
            self.assertIn("counts this adult", errors[0])

    def test_other_people_and_past_groups_pass(self):
        cases = [("personality.motivation", "she has made soldiers of a decade of farm boys and shop girls"),
                 ("personality.kin", "gruff with his daughter and soft with her boys"),
                 ("visuals.variants.0.framing", "full figure with the boys"),
                 ("visuals.variants.0.environment", "the dormitory of the academy girls she inspects, rows of beds"),
                 ("personality.private_self", "As a girl she shared a loft with five other girls and hated it."),
                 ("personality.social", "calls the stable hands \"the other lads\" when she is cross"),
                 ("visuals.variants.0.negative", ["other girls"])]
        for path, value in cases:
            self.assertEqual(n30.juvenile_findings(with_field(path, value), False), [], (path, value))
        p = with_field("personality.social", "lodges with two other hill girls")
        self.assertEqual(n30.juvenile_findings(p, True), [])

    def test_reputation_epithets_fail(self):
        for text in ("the shy hare girl the difficult horses like", "the gloomy lyre girl on Hoddington Bridge",
                     "the polite, blushing census boy who speaks your language"):
            p = adult()
            p["history"]["reputation"] = text
            errors = n30.juvenile_findings(p, False)
            self.assertEqual(len(errors), 1, text)
            self.assertIn("history.reputation", errors[0])

    def test_reputation_type_phrases_nicknames_and_others_pass(self):
        # judgement: a possessive type ("a farm girl's love of colour"), a capitalised nickname and other people
        for text in ("a western farm girl's love of colour, worn proudly", "the Oven Boy: keen and a danger to thatch",
                     "the quarter's own priestess, who never forgets a child", "the clerk who sends the pot-boy running"):
            p = adult()
            p["history"]["reputation"] = text
            self.assertEqual(n30.juvenile_findings(p, False), [], text)

    def young(self, gender="female", age=24, occupation="guild clerk at the front desk", culture="hill steading"):
        p = adult()
        p["identity"].update(gender=gender, occupation=occupation, culture=culture)
        p["appearance"]["apparent_age"] = age
        return p

    def test_peer_group_plurals_fail(self):
        for path, text in (("personality.contradiction", "She complains that the desk girls the hall hires never stay"),
                           ("personality.living", {"opinion": "The exchange lets hill girls fry in the rain outside."})):
            errors = n30.juvenile_findings(with_field(path, text, self.young()), False)
            self.assertEqual(len(errors), 1, (path, text, errors))
            self.assertIn("peer group", errors[0])

    def test_plurals_of_other_people_pass(self):
        cases = [(self.young(age=41, occupation="head cook of the household"), "personality.social",
                  "feared by the kitchen girls, respected by the matriarch"),             # older, in charge
                 (self.young(gender="male", age=33, occupation="wine buyer", culture="river town"),
                  "personality.living", {"hobby": "coin tricks for the barge boys"}),      # not his trade or kin
                 (self.young(), "personality.social", "friendly with the stable boys"),     # other gender
                 (self.young(), "personality.kin", "soft with her desk girls' children"),   # possessive
                 (self.young(), "personality.private_self", "As a girl she ran with the hill girls of Garth.")]
        for base, path, text in cases:
            self.assertEqual(n30.juvenile_findings(with_field(path, text, base), False), [], (path, text))

    def test_minors_own_profile_passes(self):
        p = with_field("personality.public_face", "The shy elf girl at the end of the herb row.")
        self.assertEqual(n30.juvenile_findings(p, True), [])
        self.assertEqual(len(n30.juvenile_findings(p, False)), 1)


class AdultNames(unittest.TestCase):
    """Batch-7 review: aliases, titles, the preferred name and naming phrases ("Dimpsey's girl", "the post lad")."""

    def man(self, path, value):
        p = with_field(path, value)
        p["identity"]["gender"] = "male"
        return p

    def test_names_of_an_adult_fail(self):
        cases = [("identity.aliases", ["Dimpsey's girl (the older crews, behind her back)"]),
                 ("identity.aliases", ["the root girl"]),
                 ("identity.aliases", ["the bakehouse girl"]),
                 ("identity.aliases", ["Dimpsey's Girl"]),                        # capitalising does not adult it
                 ("identity.aliases", ["the elf girl at the Heron Stair"]),
                 ("identity.titles", ["Mill Girl of Corrow"]),
                 ("identity.preferred_name", "the key girl"),
                 ("history.reputation", "known on the quay as Dimpsey's girl"),
                 ("personality.social", "the stallholders call her the bakehouse girl and she lets them"),
                 ("personality.public_face", "Nicknamed 'the desk girl' by every party that comes through.")]
        for path, value in cases:
            errors = n30.juvenile_findings(with_field(path, value), False)
            self.assertEqual(len(errors), 1, (path, value, errors))
            self.assertIn(path, errors[0])
        for path, value in (("identity.aliases", ["the post lad (the drovers, from his rider days)"]),
                            ("history.reputation", "at Pennarloch, the quiet post lad who still rides the pass"),
                            ("history.reputation", "To the drovers, the post lad; to the wardens, a smuggler")):
            errors = n30.juvenile_findings(self.man(path, value), False)
            self.assertEqual(len(errors), 1, (path, value, errors))

    def test_past_other_people_types_and_speech_pass(self):
        cases = [("identity.aliases", ["the mill girl (what the lane called her as a child)"]),
                 ("identity.aliases", ["once the ferry girl"]),
                 ("identity.aliases", ["the girl's shadow"]),                       # the girl is someone else
                 ("identity.aliases", ["Mother of the lane boys"]),
                 ("identity.aliases", ["friend to every stray child"]),
                 ("identity.aliases", ["Kid-Glove Tessa"]),
                 ("identity.titles", ["Warden of Girls' School Lane"]),
                 ("history.reputation", "the clerk who sends the pot-boy running"),
                 ("history.reputation", "a western farm girl's love of colour, worn proudly"),
                 ("personality.social", "as a child they called her the ferry girl; nobody does now"),
                 ("personality.social", "she was known as the ferry girl until she married"),
                 ("personality.social", "calls her apprentice the bakehouse girl, fondly"),
                 ("personality.public_face", "A clerk who calls everyone \"my lad\" and means it."),
                 ("personality.living", {"boundaries": "will not speak to anyone who calls her 'girl'"}),
                 ("hooks", ["The drovers know her as the post girl."])]
        for path, value in cases:
            self.assertEqual(n30.juvenile_findings(with_field(path, value), False), [], (path, value))
        p = self.man("personality.social", "the ostlers call her the stable girl")     # her: another person
        self.assertEqual(n30.juvenile_findings(p, False), [])
        p = with_field("identity.aliases", ["the root girl"])
        self.assertEqual(n30.juvenile_findings(p, True), [])                       # a minor's own name

    def test_grandfathered_ids_skip_only_the_name_rule(self):
        gid = n30._name_grandfathered()[0]
        p = with_field("identity.aliases", ["the root girl"])
        p["id"] = gid
        self.assertEqual(n30.juvenile_findings(p, False), [])
        p["personality"]["public_face"] = "The shy elf girl at the end of the herb row."
        self.assertEqual(len(n30.juvenile_findings(p, False)), 1)
        self.assertIn("owner may order retro-fix", n30._adult_terms()["grandfathered"]["note"])


class Concealment(unittest.TestCase):
    FACTS = ["Learned last year that the temple broker resold the reliquary for nearly four times the price, and has "
             "told no one.", "Keeps the guild's equipment store at Harnmouth."]

    def gaps(self, hook, facts=None):
        return n27.concealment_gaps(hook, self.FACTS if facts is None else facts)

    def test_backed_concealment_passes(self):
        self.assertEqual(self.gaps("He learned the Drowned Chapel reliquary was resold for nearly four times the price, "
                                   "and has told no one."), [])
        self.assertEqual(self.gaps("Nobody at the hall knows the reliquary was resold.",
                                   ["Has kept the resale of the reliquary secret from the hall."]), [])

    def test_unbacked_or_different_matter_fails(self):
        for hook in ("She has worked out that the bounty schedule has been wrong for three years, and has told no one.",
                     "He has not told his father about the copyist's place.",
                     "No one at the Harnmouth hall knows she sleeps in the store.",
                     "She has priced the dyer's debt without telling the clan.",
                     "Odelia kept it from the guild."):
            self.assertTrue(self.gaps(hook), hook)
        # a concealment fact about another matter does not back the hook
        self.assertTrue(self.gaps("He has not told his father about the copyist's place next spring."))

    def test_undecided_choices_and_physical_keeping_are_not_concealment(self):
        for hook in ("The house has not said whether it will renew the contract.",
                     "She has not said no to the card game.", "Hildegund has not said who will drive the carriage pair.",
                     "The queen's errand would keep him from Myrrholt for a year.", "She hasn't said which way she will vote."):
            self.assertEqual(self.gaps(hook, []), [], hook)

    def test_hook_findings_reports_npc30(self):
        p = {"identity": {"full_name": "Tessa Vane"}, "history": {"facts": [{"text": "Keeps the ferry inn at Corrow."}]},
             "hooks": ["Tessa has told no one that the ferry inn at Corrow is failing."]}
        errors, _ = n27.hook_findings(p)
        self.assertTrue(any("NPC-30" in e and "concealment" in e for e in errors), errors)
        p["history"]["facts"].append({"text": "The ferry inn at Corrow is failing and she has told no one."})
        self.assertFalse(any("NPC-30" in e for e in n27.hook_findings(p)[0]))


def premise_profile(cid, role, *, household=None, links=(), motivation="", contradiction="", flaw="", facts=(),
                    hooks=(), habits=(), possession=""):
    return {"id": cid, "identity": {"full_name": cid[4:].replace("-", " ").title(), "roles": [role]},
            "personality": {"motivation": motivation, "contradiction": contradiction, "habits": list(habits),
                            "private_self": "", "living": {"significant_flaw": {"text": flaw}, "possession": possession}},
            "history": {"biography": "", "facts": [{"text": f} for f in facts]},
            "hooks": list(hooks),
            "relationships": {"household": household, "family": [], "others": [{"id": x} for x in links]}}


def filler(n):
    """Unrelated profiles with distinct invented vocabulary, to give the screen realistic word rarity."""
    syl = ("bar", "tan", "quor", "fel", "mira", "dosk", "lun", "vex", "pell", "gorm", "sib", "trand")
    words = [a + b + "en" for a in syl for b in syl if a != b]
    out = {}
    for i in range(n):
        w, v, x = words[3 * i], words[3 * i + 1], words[3 * i + 2]
        out[f"npc-filler-{i}"] = premise_profile(
            f"npc-filler-{i}", f"s99-filler-{i}", motivation=f"to run the {w} well and buy the {v} lease",
            contradiction=f"loves the {w} but hates {x} work", flaw=f"sulks over the {v}",
            facts=[f"Took over the {w} {i % 9 + 2} years ago after a {x} dispute."],
            hooks=[f"A buyer wants the {v} {x} contract."])
    return out


class PremiseRegistry(unittest.TestCase):
    def test_entry_fields_are_short_normalised_text(self):
        p = premise_profile("npc-ada-vale", "s01-x", motivation="  wants   the inn  ", flaw="x " * 400,
                            facts=["Owes the miller money.", "Lost her husband to the flood ten years ago and left the coast."],
                            hooks=["The miller wants his money."])
        row = n30.premise_entry(p)
        for key in ("motivation", "conflict", "flaw", "defining_event", "hooks", "devices"):
            self.assertIn(key, row)
        self.assertEqual(row["motivation"], "wants the inn")
        self.assertLessEqual(len(row["flaw"]), n30.CLIP + 4)
        self.assertTrue(row["defining_event"].startswith("Lost her husband"))
        reg = n30.premise_registry({"npc-ada-vale": p})
        self.assertEqual(json.loads(n30.dump_registry(reg)), reg)

    def screen(self, extra):
        profiles = {**filler(24), **extra}
        clean = {k: v for k, v in profiles.items()}
        return n30.premise_candidates(n30.premise_registry(clean), clean)

    def test_unrelated_same_device_is_a_candidate(self):
        a = premise_profile("npc-ulvik-brennsen", "s01-guild-receptionist",
                            motivation="a desk of his own", habits=["writes in a black notebook after his shift"],
                            possession="a small black notebook of every party's real record", hooks=["The guild may find the notebook."])
        b = premise_profile("npc-marisel-tunstead", "s01-guild-receptionist",
                            motivation="to retire to the coast", habits=["writes a line in her notebook as each party leaves"],
                            possession="a leather notebook with every party's real record", hooks=["Nobody reads her notebooks."])
        out = self.screen({a["id"]: a, b["id"]: b})
        hit = [c for c in out if set(c["pair"]) == {a["id"], b["id"]}]
        self.assertEqual(len(hit), 1)
        self.assertFalse(hit[0]["exempt"])
        self.assertIn("devices", hit[0]["matching"])

    def test_same_ambition_obstacle_and_hook_is_a_candidate_across_roles(self):
        text = dict(motivation="to buy back the drowned mill at Saltmere and restore the family's milling rights",
                    contradiction="swears the mill is only business yet weeps at the sound of a water wheel",
                    flaw="will lie to a lender rather than admit the mill debt",
                    hooks=["The Saltmere lender will sell the drowned mill to a tanner unless paid by the thaw."])
        a = premise_profile("npc-a-one", "s10-cooper", **text)
        b = premise_profile("npc-b-two", "s22-grocer", **text)
        out = self.screen({a["id"]: a, b["id"]: b})
        self.assertTrue(any(set(c["pair"]) == {"npc-a-one", "npc-b-two"} and not c["exempt"] for c in out))

    def test_shared_event_of_linked_characters_is_exempt_but_household_alone_is_not(self):
        event = "Hethra Vane lost the Corrow ferry inn when the Gildmoor brewers called in the barley debt."
        a = premise_profile("npc-hethra-vane", "s20-innkeeper", household="hh-vane", links=["npc-oswin-vane"],
                            motivation="to win back the Corrow ferry inn", facts=[event],
                            hooks=["The Gildmoor brewers will sell the Corrow ferry inn at the Flower Fair."])
        b = premise_profile("npc-oswin-vane", "s24-farmer", household="hh-vane", links=["npc-hethra-vane"],
                            motivation="to see his sister Hethra Vane keep the Corrow ferry inn", facts=[event],
                            hooks=["Oswin has offered the Gildmoor brewers his barley for the Corrow ferry inn."])
        out = self.screen({a["id"]: a, b["id"]: b})
        pair = [c for c in out if set(c["pair"]) == {a["id"], b["id"]}]
        self.assertTrue(pair and pair[0]["exempt"], pair)
        # same household, but duplicated personal ambitions and flaws unrelated to the shared event: not exempt
        dup = dict(contradiction="claims to want nothing yet hoards every silver for a cottage by the sea",
                   flaw="hoards silver in a boot and lies about it to family")
        a2 = {**a, "personality": {**a["personality"], **{"contradiction": dup["contradiction"]},
                                   "living": {"significant_flaw": {"text": dup["flaw"]}}}}
        b2 = {**b, "personality": {**b["personality"], **{"contradiction": dup["contradiction"]},
                                   "living": {"significant_flaw": {"text": dup["flaw"]}}}}
        a2["hooks"], b2["hooks"] = ["A cottage by the sea is for sale for the silver in the boot."] * 2, \
            ["A cottage by the sea is for sale for the silver in the boot."]
        out = self.screen({a2["id"]: a2, b2["id"]: b2})
        pair = [c for c in out if set(c["pair"]) == {a2["id"], b2["id"]}]
        self.assertTrue(pair and not pair[0]["exempt"], pair)

    def test_distinct_premises_are_not_candidates(self):
        out = self.screen({})
        self.assertFalse([c for c in out if not c["exempt"] and c["score"] >= 0.9])


class PremiseRecall(unittest.TestCase):
    """Synthetic pairs modelled on owner-confirmed duplicates the first screen missed (different words, same device)
    must be flagged; ordinary overlaps must not."""
    P = staticmethod(premise_profile)

    def candidates(self, *profiles):
        pool = {**filler(24), **{p["id"]: p for p in profiles}}
        return n30.premise_candidates(n30.premise_registry(pool), pool)

    def flagged(self, a, b):
        out = self.candidates(a, b)
        return [c for c in out if set(c["pair"]) == {a["id"], b["id"]} and not c["exempt"]]

    def test_two_clerks_steering_parties_off_quests(self):      # Della Pennick / Ragvei Hollesdotter
        a = self.P("npc-wenna-sorrel", "s01-guild-receptionist",
                   motivation="wants every rookie she signs up to come home",
                   contradiction="praises the grading board, yet has quietly talked two rookie parties out of the "
                                 "contracts they were graded for", flaw="cannot stamp a contract she fears")
        b = self.P("npc-osk-varrow", "s01-guild-receptionist",
                   motivation="to sit on the rank board one day",
                   contradiction="swears by the letter of the rules, yet turned back a correct claim on a pretext "
                                 "because the party was reaching above its rank",
                   facts=["His brother drowned on a contract above his rank."])
        hit = self.flagged(a, b)
        self.assertTrue(hit)
        self.assertIn("party_gatekeeping", hit[0]["device_concepts"])

    def test_overdue_party_device_across_desk_roles(self):     # Della Pennick / Brista Cressley
        a = self.P("npc-wenna-sorrel", "s01-guild-receptionist",
                   hooks=["The Copper Kettle party is four days overdue and she has pencilled their names among the "
                          "names of the lost."])
        b = self.P("npc-hesk-amberlow", "s01-senior-guild-receptionist",
                   motivation="a pension for every widow of the hall",
                   hooks=["A company from the marsh road is overdue, and the master has told her to draft the notices."])
        self.assertTrue(self.flagged(a, b))

    def test_two_retired_injured_adventuring_dogs(self):        # Tallow / Bracken
        a = self.P("npc-ruff", "s43-guild-mascot", contradiction="a lame foreleg; greying muzzle",
                   facts=["For six years he found trails for the party through marsh and ruin."],
                   habits=["noses every member of a returning party before he settles"])
        b = self.P("npc-briar", "s43-guild-mascot", contradiction="a crushed paw; still pining for the road",
                   habits=["when a party comes in he fetches each of them a mitten from the basket"])
        hit = self.flagged(a, b)
        self.assertTrue(hit)
        self.assertGreaterEqual(len(hit[0]["device_concepts"]), 2)

    def test_two_rulers_blocked_by_an_assembly_quorum(self):    # Yrvild / Durmek
        a = self.P("npc-queen-asla", "s08-queen-regnant", motivation="a standing fleet",
                   hooks=["The hold-thing needs twelve of fifteen lords present to vote on the fleet."])
        b = self.P("npc-king-borri", "s08-royal-who-wants-to-abdicate", motivation="to lay down the circlet",
                   hooks=["The moot must accept his abdication by three of five elders, and two will not."])
        hit = self.flagged(a, b)
        self.assertTrue(hit)
        self.assertEqual(hit[0]["device_concepts"], ["assembly_vote", "quorum_count"])

    def test_ordinary_overlaps_are_not_flagged(self):
        gardeners = (self.P("npc-tamsin-reed", "s24-gardener", motivation="to win the rose prize with her own grafts",
                            habits=["deadheads the roses at dawn"], hooks=["A neighbour's goats got into the rose beds."]),
                     self.P("npc-colm-ashby", "s24-gardener", motivation="to feed his brother's family from one garden",
                            habits=["weighs his leeks on the kitchen scale"], hooks=["The reeve wants his bean rows moved."]))
        bereaved = (self.P("npc-maura-fisk", "s28-net-mender", motivation="to keep her husband's boat working",
                           facts=["Her husband drowned off the point two winters ago."], hooks=["A buyer wants the boat."]),
                    self.P("npc-tobin-carle", "s28-dockworker", motivation="to save for a cart of his own",
                           facts=["His son never came back from the fever house."], hooks=["The foreman cut his pay."]))
        flood = "the Saltmere flood took the lower mill"
        linked = (self.P("npc-edda-mill", "s24-miller", household="hh-mill", links=["npc-ivo-mill"],
                         motivation="to rebuild the lower mill", facts=[f"Saw {flood} when she was nine."],
                         hooks=["The Saltmere reeve offers timber for the lower mill."]),
                  self.P("npc-ivo-mill", "s24-farmer", household="hh-mill", links=["npc-edda-mill"],
                         motivation="to marry and farm the upper field", facts=[f"Was born the year {flood}."],
                         hooks=["A widow at Saltmere wants his upper field."]))
        for a, b in (gardeners, bereaved, linked):
            self.assertEqual(self.flagged(a, b), [], (a["id"], b["id"]))


class RevisedScoring(unittest.TestCase):
    """NPC-30 (NPC-28 revised): 100 exceptional, 98-99 outstanding, 95-97 excellent; any unresolved finding or a
    mandatory violation blocks approval whatever the score."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.contracts = {"job": Contract("job", "occupational", 3, "people", (), (), "h", reviewed=True)}
        self.profile = {"id": "npc-a", "identity": {"roles": ["job"]}}
        self.body = {"evidence": [], "role_evidence": {"job": {"status": "approved"}}, "findings": [],
                     "scores": dict(RUBRIC)}

    def record(self, body, approve=None):
        return records.character_record(self.root, self.profile, self.contracts, {}, "a", "b", body, approve)[1]

    def test_grades(self):
        self.assertEqual(sum(RUBRIC.values()), 100)
        self.assertEqual([rubric_grade(t) for t in (100, 99, 98, 97, 95, 94)],
                         ["exceptional", "outstanding", "outstanding", "excellent", "excellent", None])
        self.assertEqual(self.record(self.body)["grade"], "exceptional")
        scores = {**RUBRIC, "dialogue": 4}           # 99: one category below its maximum is never 100
        rec = self.record({**self.body, "scores": scores})
        self.assertEqual((rec["score_total"], rec["grade"]), (99, "outstanding"))
        with self.assertRaisesRegex(ValueError, "computed"):
            self.record({**self.body, "grade": "exceptional"})

    def test_unresolved_finding_blocks_approval_regardless_of_score(self):
        for finding in ({"id": "f1", "severity": "warning", "resolved": False}, {"id": "f2", "severity": "warning"}):
            with self.assertRaisesRegex(ValueError, "regardless of score"):
                self.record({**self.body, "findings": [finding]})
        rec = self.record({**self.body, "findings": [{"id": "f3", "severity": "warning", "resolved": True}]})
        self.assertTrue(rubric_approved(rec))
        self.assertFalse(rubric_approved({**rec, "findings": [{"id": "f4", "severity": "warning", "resolved": False}]}))
        self.assertEqual(unresolved_findings({"findings": [{"id": "x"}, {"id": "y", "resolved": True}]}), ["x"])
        # below the approval band the outcome is recorded with the open finding
        low = {**RUBRIC, "role_and_trope": 0}
        self.assertEqual(self.record({**self.body, "scores": low, "findings": [{"id": "f5", "resolved": False}]})["status"],
                         "substantial_revision")

    def test_mandatory_violation_blocks_a_perfect_score(self):
        def approve(p, record):
            raise ValueError("record would not approve the profile: mandatory rule")
        with self.assertRaisesRegex(ValueError, "mandatory"):
            self.record(self.body, approve)


def framed(framing, pose, constraints=()):
    p = adult()
    p["visuals"]["variants"][1].update(framing=framing, pose=pose, constraints=list(constraints))
    return p


class FramingContent(unittest.TestCase):
    """A head-and-shoulders, bust or close-up variant cannot require content below the shoulders (batch reviews 4-5)."""

    def test_below_the_shoulders_fails(self):
        for framing, pose, constraints in (
                ("head and shoulders", "sitting on the bed with the tin seed box on his knees", ()),
                ("head and shoulders", "sitting with the letter in her lap, looking at the door", ()),
                ("head and shoulders", "standing with his hands on his hips, looking up", ()),
                ("head and shoulders", "one hand closed around the bone tags at his belt", ()),
                ("head and shoulders", "kneeling by the old dog with both hands on its grey muzzle", ()),
                ("head and shoulders", "both hands flat on the counter, leaning toward the grille", ()),
                ("bust", "leaning over the vat, ladle half raised", ()),
                ("close-up", "gripping the rail with both hands, one foot on the next step", ()),
                ("head and shoulders", "reading the notice, the lantern at her feet", ()),
                ("head and shoulders", "standing very straight, tail held still with an effort", ()),
                ("head and shoulders", "looking up", ("both boots visible",)),
                ("head and shoulders", "sitting cross-legged on the bed counting coins", ())):
            errors = n30.framing_findings(framed(framing, pose, constraints))
            self.assertEqual(len(errors), 1, (pose, constraints, errors))
            self.assertIn("NPC-30", errors[0])

    def test_lower_items_and_clothing_context_fail(self):
        keys = "A sealskin coat, wool leggings, and an iron ring of storehouse keys and a bundle of tally sticks at her belt."
        kelp = "A leather tunic, a belt of kelp cord hung with an adze, a caulking iron and a wooden mallet, a rush hat."
        for pose, constraints, clothing in (
                ("standing at the ice edge with one hand on the keys", (), keys),                     # Hildvor
                ("staring out at the sea", ("same sealskin coat, braids and keys as the primary",), keys),
                ("standing between the two hulls", ("same tunic, belt and plait as the primary",), None),  # Oleia
                ("standing at the half-door with both full baskets still on her arms", (), None),       # Tegwedd
                ("one hand on the chatelaine, looking at the door", (), None),                          # Draska
                ("sitting with the hand-bell in her lap", (), None),                                    # Cryddan
                ("smiling", ("crimson sash at the waist",), None),                                      # Bethyra
                ("gathering her skirts to step back", (), None),
                ("turning the adze over in his hands", (), kelp)):
            p = framed("head and shoulders", pose, constraints)
            if clothing:
                p["visuals"]["variants"][1]["clothing"] = clothing
            self.assertEqual(len(n30.framing_findings(p)), 1, (pose, constraints))

    def test_lifted_or_upper_items_pass(self):
        keys = "A sealskin coat and an iron ring of storehouse keys at her belt."
        for pose, constraints, clothing in (
                ("holding the keys up to the lamp", (), keys),
                ("raising the keys to show him", (), keys),
                ("a hand at the key on its cord round her neck", (), "A wool dress, a key on a cord round her neck."),
                ("looking down", ("same cape and kerchief as the primary",), None),
                ("arms folded", ("only his son's boots shown",), None)):
            p = framed("head and shoulders", pose, constraints)
            if clothing:
                p["visuals"]["variants"][1]["clothing"] = clothing
            self.assertEqual(n30.framing_findings(p), [], (pose, constraints))

    def test_every_slot_is_read(self):
        p = adult()
        p["visuals"]["variants"][0].update(framing="head and shoulders", pose="kneeling at the hearth")
        self.assertEqual(len(n30.framing_findings(p)), 1)

    def test_fitting_or_wider_framings_pass(self):
        for framing, pose, constraints in (
                ("head and shoulders", "standing at the dark window, one hand pressed flat to the glass", ()),
                ("head and shoulders", "sitting on a stool staring at the ledger", ()),
                ("head and shoulders", "standing in the doorway with her arms folded", ()),
                ("head and shoulders", "hands over her face", ()),
                ("head and shoulders", "standing at the closed gate with her hand on the top bar", ()),
                ("head and shoulders", "sitting hunched with her chin on her knees", ()),
                ("head and shoulders", "sitting with her knees drawn up and her hands round a cup", ()),
                ("head and shoulders", "standing at the foot of the step with the warrant", ()),
                ("head and shoulders", "holding the bald hare's-foot in both cupped hands", ("worn hare's-foot charm",)),
                ("head and shoulders", "gripping the rail", ("only his son's boots shown",)),
                ("head and shoulders", "looking down", ("hands out of frame on the counter",)),
                ("head and shoulders", "two knee braces side by side", ()),
                ("half figure", "sitting with the letter in her lap", ()),
                ("waist up", "both hands flat on the counter", ()),
                ("full figure kneeling", "kneeling by the cow", ()),
                ("head to knee, three-quarter view", "hands on his hips", ())):
            self.assertEqual(n30.framing_findings(framed(framing, pose, constraints)), [], (framing, pose))

    def test_wired_into_npc30_findings(self):
        errors, _ = n30.npc30_findings(framed("head and shoulders", "kneeling in the straw"), minor=False)
        self.assertTrue(any("framing" in e for e in errors), errors)


def devices_profile(cid, **paths):
    p = copy.deepcopy(adult())
    p["id"] = cid
    p["appearance"]["marks"] = []
    for path, value in paths.items():
        node, keys = p, path.split("__")
        for k in keys[:-1]:
            node = node.setdefault(k, {})
        node[keys[-1]] = value
    return p


class SaturatedDevices(unittest.TestCase):
    """contracts/saturated_devices.json: ear marks are errors; other saturated devices warn above their cap."""

    def setUp(self):
        self.devices = n30.load_devices()

    def ids(self, profiles):
        e, w = n30.device_findings(profiles, self.devices)
        return e, w

    def test_ear_marks_are_errors(self):
        for mark in ("a ragged notch in the top of the left ear", "the tip of the left ear bitten off long ago",
                     "a nick out of the tip of his left wolf-ear", "the tip of the right ear torn ragged and healed in a fork",
                     "the left ear carried slightly lower than the right", "a torn and healed tip to the left ear",
                     "the tip of the left ear flops over at the end"):
            e, _ = self.ids({"npc-a": devices_profile("npc-a", appearance__marks=[mark])})
            self.assertEqual(len(e), 1, mark)
            self.assertIn("banned", e[0])

    def test_ear_mentions_that_are_not_marks_pass(self):
        for text in ("a small brown birthmark below her left ear", "three small black dots tattooed behind the left ear",
                     "curls cropped close over the ears", "a reed pen behind one ear and a threadbare scarf",
                     "a straw hat with two slits cut for her ears", "tall black cat ears tufted white inside",
                     "a scar from the left ear to the jaw", "a pierced left ear with a copper ring",
                     "same muzzle, scar and ear"):
            e, _ = self.ids({"npc-a": devices_profile("npc-a", appearance__marks=[text])})
            self.assertEqual(e, [], text)

    def test_capped_device_warns_only_above_its_cap(self):
        own = "her grandmother's silver brooch, the only thing of value she owns"
        two = {f"npc-{i}": devices_profile(f"npc-{i}", personality__living__possession=own) for i in "ab"}
        self.assertEqual(self.ids(two), ([], []))
        three = dict(two, **{"npc-c": devices_profile("npc-c", personality__living__possession=own)})
        _, w = self.ids(three)
        self.assertEqual(len(w), 3, w)
        self.assertTrue(all("personality.living.possession" in x and "3 profiles" in x for x in w), w)

    def must_flag(self, device_id, cases, negatives):
        dev = [d for d in self.devices if d["id"] == device_id]
        self.assertEqual(len(dev), 1, device_id)
        for paths in cases:
            self.assertTrue(n30._device_hits(devices_profile("npc-a", **paths), dev[0]), (device_id, paths))
        for paths in negatives:
            self.assertEqual(n30._device_hits(devices_profile("npc-a", **paths), dev[0]), [], (device_id, paths))

    def test_device_patterns(self):
        pos = "personality__living__possession"
        self.must_flag("grandparent-heirloom",
                       [{pos: "his grandfather's billhook, its handle replaced three times"},
                        {pos: "a set of nested brass counterweights made by his grandmother"},
                        {pos: "a flat willow basket her grandfather wove"},
                        {pos: "a silver thimble from her grandmother"}],
                       [{pos: "a split oak lintel from the wall his grandmother's gang pulled down"},
                        {pos: "his school slate, his name burnt into the wood by his grandfather"},
                        {"history__biography": "Her grandmother's brooch was sold in the hungry winter."}])
        self.must_flag("first-earnings-purchase",
                       [{pos: "a horn-handled hoof knife bought with his first wages at sixteen"},
                        {pos: "a brass sighting compass, bought with his first survey fee"},
                        {pos: "a forty-fathom rope she bought with her first season's fees"}],
                       [{pos: "the first lump of silver ore from the Brightvein lode"},
                        {pos: "a lute bought from a dead player's widow in his first year"},
                        {pos: "the iron hand-hook her father forged for her first season on the lighters"}])
        self.must_flag("nephew-successor",
                       [{"hooks": ["Corvin Ashlock's nephew and heir wants Gorran for work he refused."]},
                        {"personality__living__immediate_concern": "the barman's place went to the landlord's nephew"},
                        {"history__problems": ["her nephew Brennoc means to take over the keeper's lodge"]}],
                       [{"hooks": ["His nephew Qadir has been seen dining with the daughter of the rival house."]},
                        {"relationships__others": [{"relation": "nephew", "note": "visits at Midwinter"}]},
                        {"history__biography": "Her brother's son takes over the forge next year."}])
        self.must_flag("divorced-partner-with-sibling",
                       [{"relationships__family_note": "Divorced five years ago; his former wife lives with her brother's family in Sabhira."},
                        {"history__biography": "His ex-wife went back to live with her sister in Corrow."}],
                       [{"relationships__family_note": "Divorced five years ago. His mother lives with his sister."},
                        {"relationships__family_note": "His former wife remarried a ropemaker."}])
        self.must_flag("shy-never-asks",
                       [{"personality__temperament": "shy, careful and kind",
                         "personality__weaknesses": ["too shy to ask a fair price"]},
                        {"personality__public_face": "The timid glover", "personality__living__everyday_flaw":
                         {"text": "never asks anyone for what he is owed"}}],
                       [{"personality__temperament": "shy, careful", "personality__weaknesses": ["will not ask for help"]},
                        {"personality__temperament": "bold, loud", "personality__weaknesses": ["never asks for more"]}])
        self.must_flag("gruff-secret-kindness",
                       [{"personality__temperament": "gruff, loud and short-tempered; generous in ways he denies"},
                        {"personality__temperament": "gruff and proud; tender only with his granddaughter"},
                        {"personality__temperament": "gruff, blunt", "personality__contradiction":
                         "She has hidden from her employer that she sets payment days where he ordered seizures."}],
                       [{"personality__temperament": "brash, quick-tempered and generous; gruff with strangers"},
                        {"personality__temperament": "gruff, sour-tongued and quietly devout about hearth rites"},
                        {"personality__temperament": "gentle and patient; kind to everyone"}])
        self.must_flag("little-finger-mark",
                       [{"appearance__marks": ["the tip of the left little finger missing"]},
                        {"appearance__marks": ["a crooked little finger on her left hand"]}],
                       [{"appearance__accessories": ["a gold ring on the right little finger"]}])

    def test_wired_into_validate(self):
        import inspect
        self.assertIn("device_findings(valid)", inspect.getsource(npc.validate))


class PremisesIncludeOpen(unittest.TestCase):
    """`premises --include-open` screens open units too; registry/premises.json stays closed-units-only."""

    def test_registry_is_closed_units_only(self):
        closed = {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in npc.load_characters().items()}
        reg, _ = npc.premises(write=False, include_open=True)
        self.assertEqual(reg, n30.premise_registry(closed))

    def test_open_units_are_screened(self):
        orig = npc.load_characters
        a = adult(); a["id"] = "npc-a"
        b = copy.deepcopy(a); b["id"] = "npc-b"
        fake = lambda include_open=False: {"npc-a": a, "npc-b": b} if include_open else {"npc-a": a}
        npc.load_characters = fake
        try:
            reg, cands = npc.premises(threshold=0.0, write=False, include_open=True)
            self.assertEqual(set(reg["characters"]), {"npc-a"})
            self.assertTrue(any(set(c["pair"]) == {"npc-a", "npc-b"} for c in cands), cands)
            _, closed_only = npc.premises(threshold=0.0, write=False)
            self.assertEqual(closed_only, [])
        finally:
            npc.load_characters = orig

    def test_cli_flag(self):
        import io, contextlib
        orig = npc.premises
        seen = {}
        def fake(threshold, write=True, include_open=False):
            seen["include_open"] = include_open
            return {"characters": {}}, []
        npc.premises = fake
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                npc.main(["premises", "--include-open"])
        finally:
            npc.premises = orig
        self.assertTrue(seen["include_open"])


def living(cid, fav=None, dis=None, hobby=None):
    return {"id": cid, "identity": {"full_name": cid}, "history": {"biography": "", "facts": []},
            "personality": {"living": {"food": {"favourite": fav or f"{cid} cake", "disliked": dis or f"{cid} broth"},
                                       "hobby": hobby or f"{cid} collecting"}}}


class NearRepetition(unittest.TestCase):
    """Library repetition counts the same dish or pastime in different wording (batch-5 review), never generic words."""

    def warn(self, field, texts):
        import production_quality as q
        ps = {f"npc-{i}": living(f"npc-{i}", **{field: t}) for i, t in enumerate(texts)}
        return q.repetition_findings(ps)

    def test_near_identical_items_warn(self):
        for field, texts, key in (
                ("fav", ["squid grilled on a skewer with a sweet-salt glaze", "squid grilled on a stick over pine charcoal",
                         "grilled squid with lemon and red pepper"], "'squid'"),
                ("fav", ["goat ribs roasted with wild garlic", "goat ribs slow-roasted with cumin",
                         "goat ribs smoked over juniper"], "'goat rib'"),
                ("fav", ["a bowl of soured milk with lingonberries", "barley flatbread with soured cream and lingonberries",
                         "barley porridge with lingonberries"], "'lingonberries'"),
                ("dis", ["river fish of any kind", "river fish fried in batter", "river fish, which tastes of mud"], "'fish river'"),
                ("hobby", ["knucklebones with the teamsters on a hay bale", "knucklebones for coppers at the Gull",
                           "plays knucklebones with the stable boy in the yard"], "'knucklebone'"),
                ("hobby", ["wrestling in the ring at the forest fairs", "refereeing the dockhands' wrestling bouts on the quay",
                           "wrestling at the fair rings on Restdays"], "'wrestling'"),
                ("hobby", ["tables at the Plough on Freyday", "playing tables in the mint-tea house",
                           "playing tables in harbour taverns"], "'table'")):
            w = self.warn(field, texts)
            self.assertEqual(len(w), 1, (texts, w))
            self.assertIn(key, w[0])

    def test_generic_or_different_items_stay_silent(self):
        for field, texts in (
                ("fav", ["flatbread with crumbled sheep's cheese", "flatbread fried in butter with whey cheese",
                         "flatbread warm from the griddle with chickpeas"]),
                ("dis", ["anything fried in lard", "anything with a sweet sauce", "anything boiled in a tavern copper"]),
                ("dis", ["bread hot from the oven", "her own bread, after twelve hours", "fish of any kind"]),
                ("fav", ["oatcakes with salt butter and leeks", "oatcakes from his own meal", "oatcakes toasted on a stone"]),
                ("fav", ["rye bread with honey", "goat cheese on rye", "barley porridge with honey"]),
                ("hobby", ["arm-wrestling the circus grooms", "wrestling at the fair rings", "rowing on the mere"]),
                ("hobby", ["playing the fiddle at weddings", "playing dice at the inn", "playing tables at the Plough"])):
            self.assertEqual(self.warn(field, texts), [], texts)

    def test_one_warning_per_group_and_acceptance_covers_both_keys(self):
        import production_quality as q
        ps = {f"npc-{i}": living(f"npc-{i}", hobby=t) for i, t in
              enumerate(["rowing with a staithe crew", "rowing stroke in the gig", "rowing a borrowed skiff"])}
        self.assertEqual(len(q.repetition_findings(ps)), 1)        # head key and near key name the same group once
        self.assertEqual(q.repetition_findings(ps, accepted={"npc-0": {"hobby:rowing"}}), [])
        kb = {f"npc-{i}": living(f"npc-{i}", hobby=t) for i, t in
              enumerate(["knucklebones with the teamsters", "knucklebones for coppers", "plays knucklebones in the yard"])}
        self.assertEqual(q.repetition_findings(kb, accepted={"npc-2": {"hobby:plays knucklebones"}}), [])

    def test_keys(self):
        import production_quality as q
        self.assertEqual(q.near_food_key("a pot of mussels steamed in rough cider"), "mussel")
        self.assertEqual(q.near_food_key("fried oatcakes with salt butter"), "fried oatcake")
        self.assertEqual(q.near_food_key("bread"), "")
        self.assertEqual(q.near_hobby_key("refereeing the dockhands' wrestling bouts on the quay"), "wrestling")


class Grandfathered(unittest.TestCase):
    """Owner decision 2026-11-26: device and repetition hits of batches 1-4 are grandfathered (listed by id); they
    count toward caps, and every profile not listed is enforced."""

    def test_device_grandfathering(self):
        ear = [d for d in n30.load_devices() if d["id"] == "ear-mark"][0]
        ear = dict(ear, grandfathered={"note": "x", "ids": ["npc-a"]})
        mark = {"appearance__marks": ["a notch in the top of the left ear"]}
        e, _ = n30.device_findings({"npc-a": devices_profile("npc-a", **mark), "npc-b": devices_profile("npc-b", **mark)}, [ear])
        self.assertEqual([x.split(":")[0] for x in e], ["npc-b"])
        heir = [d for d in n30.load_devices() if d["id"] == "grandparent-heirloom"][0]
        heir = dict(heir, grandfathered={"note": "x", "ids": ["npc-a", "npc-b"]})
        own = {"personality__living__possession": "his grandfather's billhook"}
        ps = {c: devices_profile(c, **own) for c in ("npc-a", "npc-b")}
        self.assertEqual(n30.device_findings(ps, [heir]), ([], []))
        ps["npc-c"] = devices_profile("npc-c", **own)                 # grandfathered users count toward the cap
        _, w = n30.device_findings(ps, [heir])
        self.assertEqual([x.split(":")[0] for x in w], ["npc-c"])

    def test_repetition_grandfathering(self):
        import production_quality as q
        std = q.load_repetition()
        ps = {f"npc-{i}": living(f"npc-{i}", fav="grilled squid with lemon") for i in range(3)}
        std = dict(std, grandfathered={"note": "x", "items": {"liked food:squid": sorted(ps),
                                                              "liked food:grilled squid": sorted(ps)}})
        self.assertEqual(q.repetition_findings(ps, std), [])
        ps["npc-new"] = living("npc-new", fav="squid grilled on a skewer")
        w = q.repetition_findings(ps, std)
        self.assertEqual(len(w), 1)
        self.assertIn("npc-new", w[0])

    def test_lists_carry_the_owner_note(self):
        for d in n30.load_devices():
            if "grandfathered" in d:
                self.assertIn("owner may order retro-fix", d["grandfathered"]["note"])
        import production_quality as q
        self.assertIn("owner may order retro-fix", q.load_repetition()["grandfathered"]["note"])


class ConceptRepetition(unittest.TestCase):
    """Batch-7 review: one hobby, food or possession in different words counts as one concept
    (contracts/repetition_concepts.json); three or more profiles warn; batch 1-6 users are grandfathered by id."""

    def std(self, items=None):
        import production_quality as q
        table = dict(q.load_concepts(), grandfathered={"note": "x", "items": items or {}})
        return dict(q.load_repetition(), grandfathered={"note": "x", "items": {}}, concept_table=table)

    def run_texts(self, field, texts, items=None):
        import production_quality as q
        ps = {}
        for i, t in enumerate(texts):
            p = living(f"npc-{i}")
            liv = p["personality"]["living"]
            if field in ("favourite", "disliked"):
                liv["food"][field] = t
            else:
                liv[field] = t
            ps[f"npc-{i}"] = p
        return [w for w in q.repetition_findings(ps, self.std(items)) if "concept" in w]

    def test_same_concept_in_different_words_warns(self):
        for field, texts, cid in (
                ("hobby", ["building and flying kites of her own design", "kite-flying from the bridge on Restdays",
                           "a home-made linen kite, flown from the crossroads hill"], "kite"),
                ("hobby", ["sculling a hired skiff up the river at dawn", "skiff-racing against the ferrymen",
                           "paddling a coracle on the Brack"], "skiff"),
                ("hobby", ["keeping speckled bantam hens", "breeding fancy-feathered hens in the garden",
                           "showing bantams at the Reaping Fair"], "bantam"),
                ("hobby", ["watching clouds and naming them after neighbours", "naming clouds in court speech",
                           "lying on hillsides finding shapes in the clouds"], "cloud-naming"),
                ("favourite", ["hazelnut cakes baked on a stone", "hazelnut flatcakes with crab-apple jelly",
                               "hazelnut bread with sorrel butter"], "hazelnut-cake"),
                ("favourite", ["razor clams boiled in sea water", "raw razor clams split on the sea wall",
                               "razor-clams pulled from the estuary sand"], "razor-clam"),
                ("hobby", ["playing the five-reed pipes of her clutch", "a cracked reed pipe on the roof at night",
                           "pan pipes on the river steps"], "reed-pipe")):
            w = self.run_texts(field, texts)
            self.assertEqual(len(w), 1, (cid, w))
            self.assertIn(f"concept:{cid}", w[0])

    def test_possession_and_hobby_count_once_per_profile(self):
        import production_quality as q
        p = living("npc-0", hobby="flying kites from the slag heap")
        p["personality"]["living"]["possession"] = "a big oiled linen kite painted with a red eye"
        self.assertEqual(q.concept_hits(p, q.load_concepts()["concepts"]), {"kite"})
        ps = {"npc-0": p, "npc-1": living("npc-1", hobby="kite-flying on the bridge")}
        self.assertEqual([w for w in q.repetition_findings(ps, self.std()) if "concept" in w], [])   # two: at the cap

    def test_different_concepts_and_near_misses_stay_silent(self):
        for field, texts in (
                ("hobby", ["watching the red kites hunt over the downs", "kite-flying on the bridge",
                           "building kites for the lane children"]),            # birds are not kites
                ("hobby", ["waiting for cloud to clear and naming the stars", "naming clouds in court speech",
                           "watching clouds over the fen"]),                      # weather, not naming clouds
                ("possession", ["a pair of ash sculls for the wherry", "a hired skiff on Restdays",
                                "rowing on the mere"]),                          # oars, not a boat
                ("favourite", ["hazelnuts roasted in the shell", "hazelnut cakes baked on a stone",
                               "cobnut bread"])):
            self.assertEqual(self.run_texts(field, texts), [], texts)

    def test_grandfathered_users_count_but_only_new_users_warn(self):
        texts = ["flying paper kites from the old wall", "kite-flying from the bridge", "a home-made linen kite"]
        old = {"concept:kite": ["npc-0", "npc-1", "npc-2"]}
        self.assertEqual(self.run_texts("hobby", texts, old), [])
        w = self.run_texts("hobby", texts + ["a big oiled kite flown from the slag heap"], old)
        self.assertEqual(len(w), 1)
        self.assertIn("npc-3", w[0])
        import production_quality as q
        self.assertIn("owner may order retro-fix", q.load_concepts()["grandfathered"]["note"])

    def test_acceptance(self):
        import production_quality as q
        ps = {f"npc-{i}": living(f"npc-{i}", hobby=t) for i, t in
              enumerate(["kite-flying", "flying paper kites", "a linen kite on the hill"])}
        self.assertEqual([w for w in q.repetition_findings(ps, self.std(), accepted={"npc-0": {"concept:kite"}})
                          if "concept" in w], [])


class LibraryRegistry(unittest.TestCase):
    def test_committed_registry_is_current(self):
        """registry/premises.json is derived: rerun `npc_library.py premises` after changing a character."""
        chars = {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in npc.load_characters().items()}
        committed = json.loads(npc.PREMISE_REGISTRY.read_text(encoding="utf-8"))
        self.assertEqual(committed, n30.premise_registry(chars))


if __name__ == "__main__":
    unittest.main()
