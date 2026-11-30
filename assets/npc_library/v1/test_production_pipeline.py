"""Regressions for the 2026-11-25 pipeline repairs (NPC-01, 02, 09, 10, 13, 16). Synthetic; never writes the library."""
import copy
import hashlib
import json
import shutil
import sys
import tempfile
import types
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import npc_library as npc
import production_ledger as ledger
import production_records as records
from production_allocation import batch_allocation, joint_allocation
from production_contracts import Contract, ReservationStore, STALE, digest, load_contracts
from production_planning import plan_candidates
from production_world import deployable, library_features
from production_contracts import RUBRIC

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
SPECIES = {"human": {"lifespan": {"adult_at": 18}}}


def person(cid, motif=None):
    p = {"id": cid, "status": "complete",
         "identity": {"roles": ["bandit"], "species": "human", "age": 30, "life_stage": "adult",
                      "full_name": cid + " Vale", "preferred_name": cid, "placement": {"requires": []}},
         "appearance": {"apparent_age": 30}}
    if motif is not None:
        p["_planned_motif_indices"] = [motif]
    return p


class LargeCohortPlanning(unittest.TestCase):
    """Defect 4: a 96-person role with 12 motifs x 8 must plan eight at a time."""
    contract = Contract("bandit", "occupational", 96, "people", (), tuple(f"m{i}" for i in range(12)), "rev",
                        reviewed=True, motif_minimums=(8,) * 12)

    def test_highway_bandit_batch_plans(self):
        with self.assertRaises(ValueError):          # the exact allocator still needs the whole gap covered
            joint_allocation((8,) * 12, {}, {}, {str(i): {i % 12} for i in range(8)}, {}, 96)
        rows = plan_candidates(self.contract, {}, {}, [], [person(f"p{i}", i % 12) for i in range(8)], SPECIES, 8)
        self.assertEqual(len(rows), 8)
        self.assertEqual(sorted(r["motif_index"] for r in rows), list(range(8)))

    def test_capacity_lower_bound_still_enforced(self):
        # Four people without a motif would leave 92 slots for 92 gaps: allowed only if each covers a slot.
        with self.assertRaisesRegex(ValueError, "remaining capacity"):
            batch_allocation((8,) * 12, {}, {}, {str(i): set() for i in range(4)}, {}, 96, 4)
        rows = batch_allocation((1, 1), {}, {}, {"a": set(), "b": {0}}, {}, 3, 2)
        self.assertEqual({r[0] for r in rows}, {"a", "b"})

    def test_quota_only_partial_batch(self):
        c = replace(self.contract, quantity=10, motifs=(), motif_minimums=(),
                    quotas=())
        rows = plan_candidates(c, {}, {}, [], [person("a"), person("b")], SPECIES, 2)
        self.assertEqual(len(rows), 2)


class LedgerCounting(unittest.TestCase):
    """Defects 1-2: only closed, world-bound units with current contract revisions count."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "reservations.sqlite3"
        self.contracts = {"job": Contract("job", "occupational", 5, "people", (), (), "rev", reviewed=True)}
        store = ReservationStore(self.db)
        try:
            ledger.init(store)
            store.reserve("u00001", [{"identity": "npc-a", "role": "job", "full_name": "A", "preferred_name": "A"}],
                          self.contracts, {})
            store.reserve("u00002", [{"identity": "npc-b", "role": "job", "full_name": "B", "preferred_name": "B"}],
                          self.contracts, {})
            ledger.bind(store, "u00001", "world", "hash", "batch")
            ledger.bind(store, "u00002", "world", "hash", "batch")
            store.db.execute("UPDATE reservations SET status='done' WHERE unit='u00001'")
            store.db.execute("INSERT INTO unit_closures VALUES ('u00001','t','tester')")
        finally:
            store.close()
        self.profiles = {cid: {"id": cid, "identity": {"roles": ["job"]}} for cid in ("npc-a", "npc-b", "npc-c")}

    def test_only_closed_bound_current(self):
        led = ledger.closed_ledger(self.db)
        self.assertEqual(set(ledger.counted(self.profiles, led, self.contracts, "world")), {"npc-a"})
        self.assertEqual(ledger.counted(self.profiles, led, self.contracts, "other"), {})
        self.assertEqual(ledger.counted(self.profiles, led, self.contracts, None), {})
        stale = {"job": replace(self.contracts["job"], source_digest="new")}
        self.assertEqual(ledger.counted(self.profiles, led, stale, "world"), {})

    def test_unbound_and_stale_bindings_rejected(self):
        store = ReservationStore(self.db)
        try:
            ledger.check_bindings(store, "world", "hash")
            with self.assertRaisesRegex(ValueError, "stale world policy"):
                ledger.check_bindings(store, "world", "changed")
            store.reserve("u00003", [{"identity": "npc-c", "role": "job", "full_name": "C", "preferred_name": "C"}],
                          self.contracts, {})
            with self.assertRaisesRegex(ValueError, "lack verified world binding"):
                ledger.check_bindings(store, "world", "hash")
        finally:
            store.close()

    def test_stages_are_sequential(self):
        self.assertEqual(ledger.reached_stages({"profile_complete": True, "mechanical_validation_passed": True}),
                         ["profile_complete"])
        everything = {s: True for s in ledger.STAGES}
        self.assertEqual(ledger.reached_stages(everything), list(ledger.STAGES))
        self.assertEqual(ledger.STAGES[3], "character_review_passed")


class ContractRecords(unittest.TestCase):
    """Defect 5 and NPC-16: computed hashes, independent review, inherited standards invalidate only what they cover."""
    ROLE = "s31-highway-bandit"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copytree(ROOT / "contracts", self.root / "contracts", ignore=shutil.ignore_patterns("executable"))
        for name in ("MASTER_GENERATION_STANDARDS.md", "RELATIONSHIP_STANDARDS.md"):
            shutil.copy(ROOT / name, self.root / name)
        self.body = {"source_rule_evidence": {k: "checked against source line" for k in records.REVIEW_DIMENSIONS},
                     "findings": [{"id": "f1", "severity": "warning", "resolved": False}]}

    def approve(self, role=None, **kw):
        return records.contract_record(self.root, role or self.ROLE, kw.get("author", "author-a"),
                                       kw.get("reviewer", "reviewer-b"), kw.get("body", self.body))

    def test_approval_binds_and_is_independent(self):
        path, row = self.approve()
        self.assertTrue(load_contracts(self.root)[self.ROLE].reviewed)
        self.assertEqual(set(row["inherited_standards"]), {"category_context", "master_standards"})
        self.assertTrue(row["reviewed_at"])
        for kw, msg in (({"reviewer": "Author-A"}, "differ"),
                        ({"body": {**self.body, "findings": [{"id": "x", "severity": "blocking"}]}}, "blocking"),
                        ({"body": {**self.body, "source_digest": "x"}}, "computed"),
                        ({"body": {"findings": []}}, "every dimension")):
            with self.assertRaisesRegex(ValueError, msg):
                self.approve("s31-bandit-leader", **kw)
        self.assertFalse((self.root / "contracts/executable/s31-bandit-leader.json").exists())

    def test_inherited_change_invalidates_only_affected(self):
        self.approve()
        self.approve("s01-guild-receptionist")
        pkg = self.root / "contracts/31-40.json"
        data = json.loads(pkg.read_text())
        sec = next(s for s in data["sections"] if s["number"] == 31)
        other = next(r for r in sec["roles"] if r["id"] != self.ROLE)
        other["specific_standard"] += " Edited."
        pkg.write_text(json.dumps(data))
        c = load_contracts(self.root)
        self.assertTrue(c[self.ROLE].reviewed and c["s01-guild-receptionist"].reviewed)
        sec["category_context"] += " Edited."
        pkg.write_text(json.dumps(data))
        c = load_contracts(self.root)
        self.assertFalse(c[self.ROLE].reviewed)
        self.assertTrue(c["s01-guild-receptionist"].reviewed)
        self.assertIn(self.ROLE, STALE)
        (self.root / "MASTER_GENERATION_STANDARDS.md").write_text("changed")
        self.assertFalse(load_contracts(self.root)["s01-guild-receptionist"].reviewed)


class CharacterAndWorldRecords(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.contracts = {"job": Contract("job", "occupational", 3, "people", (), (), "approved-row-hash", reviewed=True)}
        self.profile = person("npc-a")
        self.profile["identity"]["roles"] = ["job"]
        self.body = {"evidence": [], "role_evidence": {"job": {"status": "approved"}}, "findings": [],
                     "scores": dict(RUBRIC)}

    def test_character_hashes_computed(self):
        path, rec = records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", self.body, None)
        self.assertEqual(rec["content_hash"], digest(self.profile))
        self.assertEqual(rec["contracts"], {"job": "approved-row-hash"})
        self.assertEqual(json.loads(path.read_text())["character_id"], "npc-a")
        for body, msg in (({**self.body, "content_hash": "x"}, "computed"), ({**self.body, "contracts": {}}, "computed"),
                          ({**self.body, "findings": [{"severity": "blocking", "resolved": False}]}, "blocking")):
            with self.assertRaisesRegex(ValueError, msg):
                records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", body, None)
        with self.assertRaisesRegex(ValueError, "differ"):
            records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "a", self.body, None)
        with self.assertRaisesRegex(ValueError, "not approved"):
            records.character_record(self.root, self.profile, {"job": replace(self.contracts["job"], reviewed=False)},
                                     SPECIES, "a", "b", self.body, None)

    def test_rubric_decides_status(self):
        """NPC-28: the tool totals the rubric; 95+ approves, 90-94 minor corrections, 80-89 substantial revision,
        under 80 regenerate; a body never supplies the status or total, and the sheet must be complete."""
        from production_contracts import rubric_approved
        for drop, status in ((0, "approved"), (5, "approved"), (6, "minor_corrections"), (10, "minor_corrections"),
                             (11, "substantial_revision"), (20, "substantial_revision"), (21, "regenerate")):
            scores = dict(RUBRIC)
            scores["role_and_trope"] -= min(drop, 15)
            scores["personality_depth_and_consistency"] -= max(0, drop - 15)
            _, rec = records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b",
                                              {**self.body, "scores": scores}, None)
            self.assertEqual((rec["score_total"], rec["status"]), (100 - drop, status))
            self.assertEqual(rubric_approved(rec), status == "approved")
        for bad, msg in (({}, "rubric categories"), ({**RUBRIC, "dialogue": 6}, "0-5"), ({**RUBRIC, "extra": 1}, "unknown")):
            with self.assertRaisesRegex(ValueError, msg):
                records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", {**self.body, "scores": bad}, None)
        for key, msg in (("score_total", "computed"), ("status", "rubric")):
            with self.assertRaisesRegex(ValueError, msg):
                records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", {**self.body, key: 100}, None)
        no_scores = {k: v for k, v in self.body.items() if k != "scores"}
        with self.assertRaisesRegex(ValueError, "needs scores"):
            records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", no_scores, None)
        # a record without a rubric (as written before NPC-28) or with a doctored total never approves
        _, rec = records.character_record(self.root, self.profile, self.contracts, SPECIES, "a", "b", self.body, None)
        self.assertTrue(rubric_approved(rec))
        self.assertFalse(rubric_approved({k: v for k, v in rec.items() if k not in ("scores", "score_total")}))
        self.assertFalse(rubric_approved({**rec, "score_total": 99}))

    def test_image_progress_does_not_invalidate_review(self):
        p = {**self.profile, "visuals": {"variants": [{"id": "npc-a.v01", "status": "not_generated", "asset": None}]}}
        q = copy.deepcopy(p)
        q["visuals"]["variants"][0].update(status="approved", asset="key")
        self.assertEqual(digest(p), digest(q))

    def test_world_record_all_species_no_features(self):
        path, rec = records.world_record(REPO, self.root / "world.json", "library", "a", "b", "master library")
        self.assertEqual(len(rec["allowed_species"]), 23)
        self.assertEqual(rec["enabled_features"], [])
        with self.assertRaisesRegex(ValueError, "differ"):
            records.world_record(REPO, self.root / "w2.json", "library", "a", "a", "x")


class WorldGating(unittest.TestCase):
    """NPC-13: gated roles are library content, flagged undeployable; nothing is enabled to pass."""
    def test_deployable_flag(self):
        features = library_features(REPO)
        self.assertIn("species:slime", features)
        contracts = {"gated": Contract("gated", "occupational", 1, "people", ("airships",), (), "r"),
                     "plain": Contract("plain", "occupational", 1, "people", (), (), "r")}
        p = {"identity": {"species": "human", "roles": ["gated"], "placement": {"requires": []}}}
        self.assertFalse(deployable(p, contracts, SPECIES, frozenset()))
        p["identity"]["roles"] = ["plain"]
        self.assertTrue(deployable(p, contracts, SPECIES, frozenset()))


def profile(**over):
    p = {"id": "npc-ada-vale", "status": "complete", "revision": 1,
         "identity": {"full_name": "Ada Vale", "tier": "named", "roles": ["job"]},
         "appearance": {"master": " ".join(["word"] * 100)},
         "speech": {"samples": ["One.", "Two."]},
         "personality": {"public_face": "Brisk and cheerful at the counter.", "private_self": "Lonely at night.",
                         "contradiction": "Preaches thrift, buys ribbons.", "values": ["her family", "honest trade"],
                         "engine": {"values": ["family", "profit", "order"]}},
         "history": {"biography": "She ran the mill after the flood.", "facts": [{"text": "Owes the miller money.", "sensitivity": "local"}]},
         "hooks": ["The miller wants his money back."],
         "relationships": {"family": [], "others": []},
         "visuals": {"variants": []}}
    for k, v in over.items():
        p[k] = v
    return p


class ProfileDepth(unittest.TestCase):
    """Defect 9: weak profiles fail with hard errors; soft findings are warnings."""
    def test_good_profile_passes(self):
        self.assertEqual(npc.profile_depth_findings(profile(), False), ([], []))

    def test_each_hard_failure(self):
        cases = [
            (profile(appearance={"master": "Too short."}), "90-130"),
            (profile(id="npc-wrong"), "npc-ada-vale"),
            (profile(hooks=["Dragons nest beneath Kestrel tower."]), "backing fact"),
            (profile(speech={"samples": ["a"] * 6}, identity={"full_name": "Ada Vale", "tier": "major", "roles": ["job"]}), "3-5"),
        ]
        p = profile()
        p["personality"]["private_self"] = p["personality"]["public_face"]
        cases.append((p, "different things"))
        p = profile()
        p["personality"]["engine"]["values"] = ["faith", "freedom", "safety"]
        cases.append((p, "disagree"))
        for p, msg in cases:
            hard, _ = npc.profile_depth_findings(p, False)
            self.assertTrue(any(msg in h for h in hard), (msg, hard))
        hard, _ = npc.profile_depth_findings(profile(), True)
        self.assertTrue(any("guardian" in h for h in hard))
        guarded = profile(relationships={"family": [{"id": "npc-x", "relation": "parent"}], "others": []})
        self.assertEqual(npc.profile_depth_findings(guarded, True)[0], [])

    def test_first_value_mismatch_is_warning(self):
        p = profile()
        p["personality"]["engine"]["values"] = ["order", "family", "profit"]
        hard, soft = npc.profile_depth_findings(p, False)
        self.assertEqual(hard, [])
        self.assertTrue(soft)
        self.assertEqual(npc.npc_slug("Élise O'Dell"), "npc-elise-odell")


class Visuals(unittest.TestCase):
    """Defect 7: eight owner slots; generated+ images need a visual review record bound to the primary."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        shutil.copy(ROOT / "style.json", self.root / "style.json")
        patcher = patch.object(npc, "ROOT", self.root)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.st = npc.style()
        self.c = profile()
        self.c["visuals"] = {"style": "default", "variants": [
            {"id": f"npc-ada-vale.v{s['n']:02d}", "slot": s["id"], "rating": "PG", "status": "not_generated", "asset": None}
            for s in self.st["slots"]]}

    def test_owner_slots(self):
        self.assertEqual([s["id"] for s in self.st["slots"]],
                         ["master_portrait", "occupation", "daily_life", "personal_hobby", "emotional",
                          "social_environmental", "alternative_appearance", "signature_scene"])
        self.assertEqual([s["requires_primary_reference"] for s in self.st["slots"]], [False] + [True] * 7)

    def test_statuses(self):
        self.assertEqual(npc.visual_findings(self.c, self.st), [])
        v1, v2 = self.c["visuals"]["variants"][:2]
        v2["asset"] = "x"
        self.assertTrue(any("asset must be null" in f for f in npc.visual_findings(self.c, self.st)))
        v2["asset"] = None
        v1["status"] = "queued"
        self.assertTrue(any("must be one of" in f for f in npc.visual_findings(self.c, self.st)))
        for status in ("generated", "approved"):
            v1["status"] = status
            v1["asset"] = npc.r2_key(self.c, v1, self.st)
            self.assertTrue(any("visual review record" in f for f in npc.visual_findings(self.c, self.st)))
        ident = npc.primary_reference_identity(self.c, self.st)
        records.image_record(self.root, self.c, v1["id"], b"primary", "approved", "gen", "rev", self.st, ident, v1["asset"])
        self.assertEqual(npc.visual_findings(self.c, self.st), [])
        v2.update(status="approved", asset=npc.r2_key(self.c, v2, self.st))
        records.image_record(self.root, self.c, v2["id"], b"derived", "approved", "gen", "rev", self.st, ident, v2["asset"])
        self.assertEqual(npc.visual_findings(self.c, self.st), [])
        rec = json.loads((self.root / "reviews/visuals" / (v2["id"] + ".json")).read_text())
        self.assertEqual(rec["primary_image_sha256"], hashlib.sha256(b"primary").hexdigest())
        v1["status"] = "rejected"
        self.assertTrue(npc.visual_findings(self.c, self.st))
        with self.assertRaisesRegex(ValueError, "differ"):
            records.image_record(self.root, self.c, v1["id"], b"p", "approved", "same", "same", self.st, ident, v1["asset"])
        with self.assertRaisesRegex(ValueError, "export"):
            npc.export(None)


class IntegrationHook(unittest.TestCase):
    """Defect 10: names and quality validators merge when present and are skipped when absent."""
    def test_merge_and_skip(self):
        names = types.ModuleType("production_names")
        names.name_findings = lambda profiles, species: (["name-error"], ["name-warning"])
        quality = types.ModuleType("production_quality")
        quality.quality_findings = lambda profiles, species=None: (["quality-error"], [])
        with patch.dict(sys.modules, {"production_names": names, "production_quality": quality}):
            self.assertEqual(npc.integrated_findings({}, {}, {}), (["name-error", "quality-error"], ["name-warning"]))
        with patch.dict(sys.modules, {"production_names": None, "production_quality": None}):
            self.assertEqual(npc.integrated_findings({}, {}, {}), ([], []))


class Scoping(unittest.TestCase):
    """Defect 4b: an unrelated draft never blocks another unit's planning."""
    def test_scoped_errors(self):
        errors = ["npc-other: schema /x: bad", "npc-mine: hook", "contract source text mismatch: s01-guild-receptionist",
                  "stale category source revision: 31", "library load failed: x"]
        out = npc._scoped(errors, {"npc-mine"}, {"s31-highway-bandit"})
        self.assertEqual(out, ["npc-mine: hook", "stale category source revision: 31", "library load failed: x"])


if __name__ == "__main__":
    unittest.main()
