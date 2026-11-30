"""NPC-27 checks (calendar names, fact-backed hooks), the repetition and side-name warnings, the culture-match word
fix, the animal use-name sanity check and the reserved relationship-status binding. Each check has a positive and a
negative case."""
import copy
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import npc_library as npc
import production_names as names
import production_npc27 as n27
import production_quality as quality
from production_contracts import ReservationStore, availability_mismatches
from production_planning import verify_unit_rows


def profile(**over):
    p = {"id": "npc-tessa-vane", "identity": {"full_name": "Tessa Vane", "preferred_name": "Tessa", "aliases": []},
         "history": {"biography": "Tessa came to Corrow at twenty and has kept the ferry inn since.",
                     "facts": [{"text": "Keeps the ferry inn at Corrow and brews her own small beer.", "sensitivity": "public"},
                               {"text": "Owes the Gildmoor brewers four silver for barley.", "sensitivity": "local"}]},
         "hooks": ["The Gildmoor brewers want their four silver back."],
         "schedule": {"work": "the taproom from noon to midnight"}}
    for k, v in over.items():
        p[k] = v
    return p


class Calendar(unittest.TestCase):
    def test_canonical_names_pass(self):
        p = profile(schedule={"work": "the taproom every Moonday and Freyday; closed on Restday; market on Market"})
        self.assertEqual(n27.calendar_findings(p), ([], []))

    def test_real_weekdays_fail_any_case_and_plural(self):
        for text in ("closed on Thursday", "every tuesday evening", "on Sundays she rests", "SATURDAY market"):
            errors, _ = n27.calendar_findings(profile(schedule={"work": text}))
            self.assertEqual(len(errors), 1, text)
            self.assertIn("real-world weekday", errors[0])
            self.assertIn("schedule.work", errors[0])

    def test_real_weekday_in_dialogue_and_hook_fails(self):
        p = profile(speech={"samples": ["Come back Monday."]}, hooks=["Friday the brewers come."])
        errors, _ = n27.calendar_findings(p)
        self.assertEqual(sorted(e.split(" in ")[1].split(";")[0] for e in errors), ["hooks[0]", "speech.samples[0]"])

    def test_ordinal_days_fail(self):
        for text in ("on Firstday", "every fifth-day", "Seventhday rest", "a 3rd-day fair"):
            errors, _ = n27.calendar_findings(profile(schedule={"work": text}))
            self.assertTrue(any("invented day name" in e for e in errors), text)
        self.assertEqual(n27.calendar_findings(profile(schedule={"work": "her first day at the inn"})), ([], []))

    def test_noncanonical_day_word_warns_only(self):
        errors, warnings = n27.calendar_findings(profile(schedule={"work": "Marketday and Fairday"}))
        self.assertEqual(errors, [])
        self.assertEqual(len(warnings), 2)
        for ordinary in ("Today she sleeps", "a Midday meal", "her Birthday"):
            self.assertEqual(n27.calendar_findings(profile(schedule={"work": ordinary})), ([], []), ordinary)

    def test_underscore_keys_ignored(self):
        self.assertEqual(n27.calendar_findings(profile(_note="Monday")), ([], []))

    def test_weekday_standins_fail(self):
        """Round 4 reviewer findings: Marisel, Vlasna, Tansy, Lannet (rest day), Nib and Kibbet (rest-day), Seventh
        (every seventh day), Ozka (the last day of each week), Cadel and Lleira (chapel day)."""
        cases = {"the canal towpath on a rest day": "Restday", "Rest day in her own dress": "Restday",
                 "no business on rest days": "Restday", "a bright rest-day afternoon": "Restday",
                 "the Rest-day wash": "Restday", "a lowercase restday": "Restday",
                 "launders the linen every seventh day": "Restday", "free on the last day of each week": "Restday",
                 "the first day of the week": "Moonday", "walking out on chapel days": "canonical weekday",
                 "never on a chapel day": "canonical weekday", "keeps the Sabbath": "Restday",
                 "the temple's rest day": "Restday"}
        for text, day in cases.items():
            errors, warnings = n27.calendar_findings(profile(schedule={"work": text}))
            self.assertTrue(any("weekday stand-in" in e and day in e for e in errors), (text, errors))
            self.assertEqual(warnings, [], text)

    def test_weekday_standin_negatives(self):
        for text in ("a day of rest after the harvest", "the first day of the month", "Restday dinner at Ivy's",
                     "Restdays at the bathhouse", "every seven days", "the seventh day of the voyage",
                     "chapel on Restday", "her first day at the inn", "a week of rest after the fever"):
            self.assertEqual(n27.calendar_findings(profile(schedule={"work": text})), ([], []), text)


class Hooks(unittest.TestCase):
    def test_backed_hook_passes(self):
        self.assertEqual(n27.hook_findings(profile()), ([], []))

    def test_named_entity_backs(self):
        p = profile(hooks=["A Gildmoor cart is coming."])
        self.assertEqual(n27.hook_findings(p)[0], [])

    def test_unbacked_hook_fails(self):
        errors, _ = n27.hook_findings(profile(hooks=["Dragons nest beneath the tower."]))
        self.assertTrue(any("not backed" in e for e in errors), errors)

    def test_one_shared_word_is_not_enough(self):
        errors, _ = n27.hook_findings(profile(hooks=["The small boat leaks."]))
        self.assertTrue(any("not backed" in e for e in errors), errors)

    def test_biography_alone_never_backs(self):
        p = profile(hooks=["She came to Corrow at twenty."])
        p["history"]["facts"] = [{"text": "Brews her own small beer.", "sensitivity": "public"}]
        errors, _ = n27.hook_findings(p)
        self.assertTrue(any("not backed" in e for e in errors), errors)
        hard, _ = npc.profile_depth_findings(_depth(p), False)
        self.assertTrue(any("backing fact" in h for h in hard), hard)

    def test_own_name_does_not_back(self):
        errors, _ = n27.hook_findings(profile(hooks=["Tessa hates eels."]))
        self.assertTrue(any("not backed" in e for e in errors), errors)

    def test_undocumented_specifics_fail(self):
        cases = {"The Gildmoor brewers want twelve silver back.": "'twelve'",
                 "The Gildmoor brewers want it back within three weeks.": "'three'",
                 "She has not told the Gildmoor brewers about the barley.": "concealment",
                 "She suspects the Gildmoor brewers water the barley.": "suspicion",
                 "She promised the Gildmoor brewers their barley money.": "promise",
                 "The Gildmoor barley debt expires at midwinter.": "deadline"}
        for hook, what in cases.items():
            errors, _ = n27.hook_findings(profile(hooks=[hook]))
            self.assertTrue(any("no history.facts entry records" in e and what in e for e in errors), (hook, errors))

    def test_documented_specifics_pass(self):
        p = profile(hooks=["She has not told the Gildmoor brewers that she suspects their barley, and promised to pay in two weeks."])
        p["history"]["facts"].append({"text": "Has not told the Gildmoor brewers she suspects their barley is damp; "
                                              "promised to pay them in two weeks.", "sensitivity": "private"})
        self.assertEqual(n27.hook_findings(p)[0], [])

    def test_undocumented_past_event_warns(self):
        p = profile(hooks=["The Gildmoor brewers once cheated Harl Doune over barley."])
        errors, warnings = n27.hook_findings(p)
        self.assertEqual(errors, [])
        self.assertTrue(any("past event" in w and "'harl'" in w for w in warnings), warnings)
        p["history"]["biography"] += " Harl Doune taught her to brew."
        self.assertEqual(n27.hook_findings(p), ([], []))

    def test_word_quantities_and_time_expressions_fail(self):
        """Round 4 reviewer findings: hook details the facts never state (Durgash, Ozka, Bethyra, Lleira, Della,
        Thaelorin, Lannet, Ruzha, Ingulf, Tansy, Gwennol, Quibble, Ilvarae)."""
        cases = {"Half the children at Gildmoor learned to read from her.": "fraction ('Half')",
                 "The Gildmoor brewers will renew the lease next year.": "relative time ('next year')",
                 "The Gildmoor dam has halved the stream.": "fraction ('halved')",
                 "The Gildmoor barley will not last past midwinter.": "anchored time ('past midwinter')",
                 "The Gildmoor brewers want an answer by midsummer.": "anchored time ('by midsummer')",
                 "The Gildmoor brewers come back in a fortnight.": "counted time ('fortnight')",
                 "She has already written the Gildmoor brewers' names in her book.": "completed act ('already written')",
                 "She sells the only honey the Gildmoor brewers will buy.": "exclusivity claim ('the only')",
                 "Nobody but her can read the Gildmoor brewers' tallies.": "exclusivity claim ('Nobody but')",
                 "Her back will not take another winter of Gildmoor barley.": "counted time ('another winter')",
                 "The Gildmoor brewers trust her for her years hauling barley.": "duration ('years hauling')",
                 "The Gildmoor brewers come back tomorrow.": "relative time ('tomorrow')",
                 "The Gildmoor brewers visit every winter.": "recurrence ('every winter')",
                 "Her ten winters at Gildmoor are a third gone.": "counted time ('ten winters')",
                 "Gildmoor's lease is a third gone.": "fraction ('a third')",
                 "The Gildmoor brewers want a dozen casks.": "'dozen'",
                 "The Gildmoor brewers want eleven casks.": "'eleven'"}
        for hook, what in cases.items():
            errors, _ = n27.hook_findings(profile(hooks=[hook]))
            self.assertTrue(any("no history.facts entry records" in e and what in e for e in errors), (hook, errors))

    def test_equivalent_expression_in_a_fact_passes(self):
        cases = [("Half the children at Gildmoor learned to read from her.", "Taught half the children of Gildmoor to read."),
                 ("The Gildmoor dam has halved the stream.", "The Gildmoor dam took half the stream last spring."),
                 ("The Gildmoor brewers will renew the lease next year.", "The Gildmoor lease is renewed next year."),
                 ("The Gildmoor barley will not last past midwinter.", "The Gildmoor barley will not last after midwinter."),
                 ("The Gildmoor brewers want an answer by midsummer.", "Gildmoor asked for an answer before midsummer."),
                 ("The Gildmoor brewers come back in a fortnight.", "The Gildmoor brewers said they would be back in two weeks."),
                 ("Her ten winters at Gildmoor count for something.", "Brewed at Gildmoor for ten years."),
                 ("She has already written the Gildmoor brewers' names in her book.", "Has already written the brewers' names."),
                 ("Nobody but her can read the Gildmoor brewers' tallies.", "Nobody but her reads the Gildmoor tallies."),
                 ("Her back will not take another winter of Gildmoor barley.", "Says she cannot haul Gildmoor barley another winter."),
                 ("The Gildmoor brewers trust her for her years hauling barley.", "Spent nine years hauling barley for Gildmoor."),
                 ("The Gildmoor brewers visit every winter.", "The Gildmoor brewers come every winter for the barley.")]
        for hook, fact in cases:
            p = profile(hooks=[hook])
            p["history"]["facts"].append({"text": fact, "sensitivity": "local"})
            self.assertEqual(n27.hook_findings(p)[0], [], (hook, fact))

    def test_quantity_negatives(self):
        for hook in ("The Gildmoor brewers may ask her a third time.", "A half-elf from Gildmoor wants the barley.",
                     "The Gildmoor brewers live in the docks quarter.", "Her only son hauls Gildmoor barley."):
            errors, _ = n27.hook_findings(profile(hooks=[hook]))
            self.assertFalse(any("no history.facts entry records" in e for e in errors), (hook, errors))

    def test_future_development_with_new_name_is_fine(self):
        p = profile(hooks=["The Gildmoor brewers will send Harl Doune to collect the barley money."])
        self.assertEqual(n27.hook_findings(p), ([], []))


class RealWorldNames(unittest.TestCase):
    """NPC-29: coin names from rules/economy.json, feast names from rules/place.json; real-world ones are errors."""

    def test_real_coins_fail(self):
        # Round 4 reviewer findings: Lissa, Sverrik, Linnet, Tikkel, Kresna, Drovan, Dragomek, Skorri, Kibbet, Lleira.
        for text in ("credit up to a shilling", "four silver pennies a week", "two crowns short of the fee",
                     "stock worth about forty silver crowns", "three shillings and sixpence", "a penny in the shilling",
                     "paid him a silver mark", "a forged florin", "a penny adventure book", "a farthing's worth",
                     "ten ducats", "a half-crown", "a crown a week", "twelve marks of silver", "two guineas",
                     "ten gold sovereigns", "pledged for two pennies"):
            errors, _ = n27.realworld_findings(profile(schedule={"work": text}))
            self.assertTrue(any("real-world coin" in e and "NPC-29" in e for e in errors), (text, errors))

    def test_ordinary_words_and_canonical_coins_pass(self):
        for text in ("the crown of his head", "a royal crown", "braid wound into a crown", "the human crown offered",
                     "a flower crown of daisies", "a mark on her cheek", "the clan anvil mark", "a kiln mark",
                     "a pound of flour", "pound the dough", "a sovereign ruler", "half a day", "oat groats",
                     "a penny-whistle", "four silver", "ten copper and a gold", "eight silver more"):
            self.assertEqual(n27.realworld_findings(profile(schedule={"work": text})), ([], []), text)

    def test_real_feasts_fail(self):
        # Round 4 reviewer findings: Michaelmas (Barnet, Brannick), Lady Day (Lissa).
        for text in ("the Michaelmas sitting", "her course starts at Lady Day", "home by Christmas", "Easter eggs",
                     "the Candlemas fair", "Lammas bread", "Whitsun ale", "Martinmas beef", "on Halloween",
                     "All Hallows' Eve", "Midsummer Day"):
            errors, _ = n27.realworld_findings(profile(schedule={"work": text}))
            self.assertTrue(any("real-world feast" in e for e in errors), (text, errors))

    def test_registered_feasts_and_midsummer_pass(self):
        for text in ("Midsummer", "the Midsummer fair", "Thaw Day", "the Harvest Home", "Long Light", "the Lamp Vigil",
                     "the Midwinter Feast", "the Saint's Day", "the Founders' Fair", "Restday dinner", "Market day"):
            self.assertEqual(n27.realworld_findings(profile(schedule={"work": text})), ([], []), text)

    def test_unregistered_feast_name_warns(self):
        errors, warnings = n27.realworld_findings(profile(schedule={"work": "the Queen's Day parade"}))
        self.assertEqual(errors, [])
        self.assertTrue(any("not in rules/place.json" in w for w in warnings), warnings)

    def test_wired_into_npc27_findings(self):
        errors, _ = n27.npc27_findings(profile(schedule={"work": "two shillings at Michaelmas"}))
        self.assertEqual(sum("NPC-29" in e for e in errors), 2, errors)


class AcceptedRepetitions(unittest.TestCase):
    """A current independent review may accept a library repetition warning for its profile; errors never."""

    def three(self):
        return {f"npc-{i}": lib_profile(f"npc-{i}", hobby="fishing the weir") for i in range(3)}

    def test_accepted_profile_not_counted(self):
        ps = self.three()
        self.assertTrue(any("hobby 'fishing'" in w and "hobby:fishing" in w for w in quality.repetition_findings(ps)))
        self.assertEqual([w for w in quality.repetition_findings(ps, accepted={"npc-0": {"hobby:fishing"}})
                          if "fishing" in w], [])
        self.assertTrue(quality.repetition_findings(ps, accepted={"npc-0": {"hobby:weaving"}}))

    def test_side_name_acceptance(self):
        ps = {c: SideNames.person(None, c, "Wenna Hale") for c in ("a", "b", "c")}
        std = SideNames.STD
        self.assertTrue(any("'wenna'" in x for x in names.side_name_findings(ps, std)))
        self.assertFalse(any("'wenna'" in x for x in names.side_name_findings(ps, std, accepted={"c": {"side name:wenna"}})))

    def test_only_current_reviews_accept(self):
        ps = self.three()
        row = {"warning": "hobby:fishing", "reason": "Distinct motives: she fishes to be alone."}
        current = {"npc-0": {"content_hash": npc.digest(ps["npc-0"]), "accepted_repetitions": [row]}}
        self.assertEqual(npc.accepted_repetitions(ps, current), ({"npc-0": {"hobby:fishing"}}, []))
        stale = {"npc-0": {"content_hash": "0" * 64, "accepted_repetitions": [row]}}
        self.assertEqual(npc.accepted_repetitions(ps, stale), ({}, []))

    def test_malformed_or_error_acceptance_rejected(self):
        ps = self.three()
        for rows in ([{"warning": "hobby:fishing"}], [{"warning": "hook is not backed", "reason": "it is fine really"}],
                     [{"warning": "hobby:fishing", "reason": "ok"}], "hobby:fishing"):
            acc, errors = npc.accepted_repetitions(ps, {"npc-0": {"content_hash": npc.digest(ps["npc-0"]),
                                                                  "accepted_repetitions": rows}})
            self.assertEqual(acc, {}, rows)
            self.assertTrue(errors, rows)


class AcceptedRepetitionRecord(unittest.TestCase):
    def test_review_record_rejects_malformed_acceptance(self):
        import production_records as records
        c = type("C", (), {"reviewed": True, "source_digest": "h"})()
        prof = {"id": "npc-a", "identity": {"roles": ["job"]}}
        body = {"evidence": [], "role_evidence": {}, "scores": {}, "accepted_repetitions": [{"warning": "hook is fine"}]}
        with self.assertRaisesRegex(ValueError, "accepted_repetitions"):
            records.character_record(tempfile.gettempdir(), prof, {"job": c}, {}, "author-a", "reviewer-b", body, None)


def _depth(p):
    """A profile shaped for npc.profile_depth_findings (only the fields it reads)."""
    q = copy.deepcopy(p)
    q["id"] = "npc-tessa-vane"
    q["identity"].update(tier="named", roles=[])
    q["appearance"] = {"master": " ".join(["word"] * 100)}
    q["personality"] = {"values": ["family"], "engine": {"values": ["family"]}}
    q["relationships"] = {"family": [], "others": []}
    q.setdefault("speech", {"samples": []})
    return q


def lib_profile(cid, **living):
    return {"id": cid, "identity": {"full_name": cid, "species": "human"},
            "personality": {"living": {"food": {"favourite": living.get("fav", cid + " cake"),
                                                "disliked": living.get("dis", cid + " broth")},
                                       "hobby": living.get("hobby", cid + " collecting")}},
            "history": {"biography": living.get("bio", ""), "facts": []}}


class Repetition(unittest.TestCase):
    def test_keys(self):
        self.assertEqual(quality.repetition_key("fried sprats in a paper twist, eaten walking"), "fried sprats")
        self.assertEqual(quality.hobby_key("fishing the mill pond below the north wall"), "fishing")
        self.assertEqual(quality.hobby_key("keeping bees behind the chapel"), "keeping bees")

    def test_food_hobby_and_device_repetition_warns_above_limit(self):
        three = {f"npc-{i}": lib_profile(f"npc-{i}", fav="oatcakes with honey", dis="boiled tripe",
                                         hobby="fishing the weir", bio="She lives with her sister by the mill.")
                 for i in range(3)}
        w = quality.repetition_findings(three)
        for key in ("liked food 'oatcakes'", "disliked food 'boiled tripe'", "hobby 'fishing'", "plot device 'lives with her sister'"):
            self.assertTrue(any(key in x for x in w), (key, w))

    def test_at_limit_is_silent(self):
        two = {f"npc-{i}": lib_profile(f"npc-{i}", fav="oatcakes", hobby="fishing", bio="He never mentions it again.")
               for i in range(2)}
        self.assertEqual(quality.repetition_findings(two), [])
        distinct = {f"npc-{i}": lib_profile(f"npc-{i}") for i in range(5)}
        self.assertEqual(quality.repetition_findings(distinct), [])


class SideNames(unittest.TestCase):
    STD = {"global": {"limits": {}, "discouraged_given": ["Rowan"], "retired_examples": []}}

    def person(self, cid, other, note=""):
        return {"id": cid, "identity": {"full_name": cid.title(), "origin": "Corrow"},
                "relationships": {"others": [{"id": None, "name": other, "relation": "friend"}], "family_note": note},
                "history": {"biography": "", "facts": []}}

    def test_frequency_over_two_profiles_warns(self):
        ps = {c: self.person(c, "Wenna Hale") for c in ("a", "b", "c")}
        w = names.side_name_findings(ps, self.STD)
        self.assertTrue(any("side character name 'wenna' appears in 3" in x for x in w), w)

    def test_two_profiles_silent_and_descriptions_skipped(self):
        ps = {c: self.person(c, "Wenna Hale") for c in ("a", "b")}
        ps["c"] = self.person("c", "the Company inspector")
        ps["d"] = self.person("d", "the Company clerk")
        ps["e"] = self.person("e", "the Company carter")
        self.assertEqual(names.side_name_findings(ps, self.STD), [])

    def test_mentions_in_family_note_count(self):
        ps = {c: self.person(c, "Wenna Hale") for c in ("a", "b")}
        ps["c"] = self.person("c", "Osk Brand", note="Her cousin Wenna writes at midwinter.")
        self.assertTrue(names.side_name_findings(ps, self.STD))

    def test_places_and_library_names_not_counted(self):
        ps = {c: self.person(c, "Corrow Watch") for c in ("a", "b", "c")}
        self.assertEqual([x for x in names.side_name_findings(ps, self.STD) if "corrow" in x], [])

    def test_discouraged_side_name_warns(self):
        w = names.side_name_findings({"a": self.person("a", "Rowan Pike")}, self.STD)
        self.assertTrue(any("discouraged" in x for x in w), w)
        self.assertEqual(names.side_name_findings({"a": self.person("a", "Osk Pike")}, self.STD), [])


class CultureMatch(unittest.TestCase):
    def test_match_term_must_start_a_word(self):
        std = names.load_standards()
        spice = {"identity": {"species": "human", "culture": "spice-road traders", "origin": ""}}
        icy = {"identity": {"species": "human", "culture": "ice-coast whalers", "origin": ""}}
        # nothing in "spice-road traders" starts a culture's match term, so every candidate culture stays in play
        self.assertEqual(len(names.cultures_for(spice, std)), len(names._culture_pool(std, "human")))
        self.assertIn(("human", "north"), [(s, k) for s, k, _ in names.cultures_for(icy, std)])
        dwarf = {"identity": {"species": "dwarf", "culture": "dwarven hold", "origin": ""}}
        self.assertIn(("dwarf", "karn"), [(s, k) for s, k, _ in names.cultures_for(dwarf, std)])


class UseNames(unittest.TestCase):
    def test_sane_use_names_pass(self):
        for name in ("Quibble", "Old Tom", "Bellows"):
            self.assertEqual(names.use_name_issues(name), [], name)

    def test_bad_use_names_warn(self):
        for name in ("Grrrrk", "Q", "Thisnameiswaytoolong", "One Two Three Four", "Brtch"):
            self.assertTrue(names.use_name_issues(name), name)

    def test_kind_profiles_get_the_check(self):
        p = {"id": "npc-x", "identity": {"full_name": "Grrrrk", "preferred_name": "Grrrrk", "species": "kind:raven"}}
        _, w = names.name_findings({"npc-x": p}, {})
        self.assertTrue(any("use-name" in x for x in w), w)


class AvailabilityBinding(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "r.sqlite3"
        self.store = ReservationStore(self.db)
        self.addCleanup(self.store.close)
        self.store.db.execute("INSERT INTO reservations VALUES ('npc-a','a','role','a','u1',NULL,'open')")

    def test_bind_and_refuse_conflict_or_unknown(self):
        self.assertEqual(self.store.bind_availability({"npc-a": "single"}), 1)
        self.assertEqual(self.store.bind_availability({"npc-a": "single"}), 0)
        with self.assertRaisesRegex(ValueError, "already bound"):
            self.store.bind_availability({"npc-a": "married"})
        with self.assertRaisesRegex(ValueError, "never reserved"):
            self.store.bind_availability({"npc-b": "single"})
        self.assertEqual(self.store.availability(), {"npc-a": "single"})

    def test_mismatch_detected(self):
        self.store.bind_availability({"npc-a": "single"})
        bound = self.store.availability()
        ok = {"npc-a": {"relationships": {"availability": {"status": "single"}}}}
        bad = {"npc-a": {"relationships": {"availability": {"status": "married"}}}}
        self.assertEqual(availability_mismatches(ok, bound), [])
        self.assertTrue(availability_mismatches(bad, bound))
        self.assertEqual(availability_mismatches(bad, {}), [])          # nothing reserved, nothing bound

    def test_validate_reads_the_ledger(self):
        self.store.bind_availability({"npc-a": "widowed"})
        with patch.object(npc, "reservation_path", lambda: self.db):
            self.assertEqual(npc.reserved_availability(), {"npc-a": "widowed"})
        with patch.object(npc, "reservation_path", lambda: self.db.with_name("absent.sqlite3")):
            self.assertEqual(npc.reserved_availability(), {})

    def test_reserve_records_the_status(self):
        rows = [{"identity": "npc-z", "full_name": "z", "preferred_name": "z", "role": "job", "availability_status": "divorced"}]
        contract = type("C", (), {"kind": "occupational", "unit": "people", "reviewed": True, "quantity": 5,
                                  "source_digest": "h", "motifs": ()})()
        self.store.reserve("u2", rows, {"job": contract}, {})
        self.assertEqual(self.store.availability()["npc-z"], "divorced")
        con = sqlite3.connect(self.db)
        self.assertEqual(con.execute("SELECT status FROM reservation_availability WHERE identity='npc-z'").fetchone(), ("divorced",))
        con.close()

    def test_close_rejects_changed_status(self):
        row = {"identity": "a", "availability_status": "single"}
        profile = {"relationships": {"availability": {"status": "married"}}}
        with patch("production_planning.require_relationships"), \
                patch("production_planning.approved_profiles", lambda *a, **k: {"a": profile}), \
                patch("production_planning.people_relationship_errors", lambda *a, **k: []), \
                patch("production_planning.normalize", lambda s: s):
            contract = type("C", (), {"source_digest": "h", "id": "job", "quotas": ()})()
            p = {"id": "a", "identity": {"roles": ["job"], "full_name": "a", "preferred_name": "a"}, **profile}
            row.update(role="job", contract_hash="h", full_name="a", preferred_name="a", quota_ids=[],
                       motif_index=None, required_evidence=[])
            with patch("production_planning.approved_profiles", lambda *a, **k: {"a": p}):
                with self.assertRaisesRegex(ValueError, "availability status changed"):
                    verify_unit_rows([row], {"a": p}, {"a": {"evidence": []}}, {"job": contract}, {})
                p["relationships"]["availability"]["status"] = "single"
                verify_unit_rows([row], {"a": p}, {"a": {"evidence": []}}, {"job": contract}, {})


if __name__ == "__main__":
    unittest.main()


class MetricUnits(unittest.TestCase):
    """Reviewer finding (batch 1, Drovan): 'kilograms' in in-world prose."""
    def test_metric_units_flagged_and_period_measures_pass(self):
        from production_npc27 import realworld_findings
        e, _ = realworld_findings({"history": {"biography": "He hauled forty kilograms of salt up the bank."}})
        self.assertTrue(any("kilograms" in x for x in e))
        e, _ = realworld_findings({"history": {"biography": "He hauled six stone of salt a league up the bank."}})
        self.assertFalse(any("metric" in x for x in e))
