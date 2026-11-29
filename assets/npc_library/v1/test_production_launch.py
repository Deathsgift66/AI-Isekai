"""Launch tier (NPC-32): launch-scale contracts, launch maps, approvals, consistency and the lock. Synthetic fixtures."""
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from production_allocation import missing_motif_slots
from production_contracts import Contract, Predicate, Quota, ReservationStore, launch_refusal, load_contracts
from production_feasibility import role_feasibility
import production_launch as L

ROOT = Path(__file__).resolve().parent
FEMALE = Predicate("identity.gender", "in", ("female", "woman"))
MALE = Predicate("identity.gender", "in", ("male", "man"))


def contract(rid="r-a", qty=12, motifs=4, minimums=(), quotas=(), unit="people", reviewed=True, digest="d0"):
    return Contract(rid, "occupational", qty, unit, (), tuple(f"m{i}" for i in range(motifs)), digest,
                    quotas=tuple(quotas), reviewed=reviewed, motif_minimums=tuple(minimums) or (1,) * motifs)


def catalog(rows):
    return {"version": 1, "sections": [{"number": 1, "title": "T", "kind": "occupational",
                                        "roles": [{"id": rid, "name": rid, "qty": q, "unit": u, "requires": []}
                                                  for rid, q, u in rows]}]}


def entry(n, decision, reason="synthetic reviewer reason", into=None, motifs=None):
    return {"launch_qty": n, "decision": decision, "into": into, "launch_motifs": motifs, "reason": reason}


class ScaleTests(unittest.TestCase):
    def test_identical_when_full_scale(self):
        c = contract()
        lc = L.scale(c, 12)
        self.assertEqual((lc.launch_status, lc.launch_digest, lc.quantity, lc.expansion_quantity), ("identical", "d0", 12, 12))

    def test_minimums_round_up_maximums_round_down_and_digest_binds(self):
        c = contract(quotas=[Quota("women", 5, (FEMALE,), maximum=7), Quota("cap", 0, (MALE,), maximum=3)])
        lc = L.scale(c, 6, [0, 1])
        q = {x.id: x for x in lc.quotas}
        self.assertEqual((q["women"].minimum, q["women"].maximum), (3, 3))     # ceil(2.5)=3, floor(3.5)=3
        self.assertEqual((q["cap"].minimum, q["cap"].maximum), (0, 1))         # floor(1.5)
        self.assertEqual(lc.motif_minimums, (1, 1, 0, 0))
        self.assertEqual((lc.quantity, lc.expansion_quantity, lc.source_digest, lc.launch_status), (6, 12, "d0", "pending"))
        self.assertNotEqual(lc.launch_digest, L.scale(c, 6, [0, 2]).launch_digest)
        self.assertEqual(lc.launch_digest, L.scale(c, 6, [1, 0]).launch_digest)

    def test_maximum_never_below_minimum(self):
        c = contract(qty=10, quotas=[Quota("exact", 3, (FEMALE,), maximum=3)])
        q = L.scale(c, 4).quotas[0]
        self.assertEqual((q.minimum, q.maximum), (2, 2))                       # ceil 1.2 = 2 > floor 1.2 = 1

    def test_complementary_minimums_lowered_until_achievable(self):
        # ceil(3*3/6)=2 + 2 = 4 people for a launch of 3: re-rounded to 2 + 1, each kept >= 1.
        c = contract(qty=6, motifs=1, quotas=[Quota("women", 3, (FEMALE,)), Quota("men", 3, (MALE,))])
        lc = L.scale(c, 3)
        self.assertEqual(sorted(q.minimum for q in lc.quotas), [1, 2])
        self.assertTrue(role_feasibility(lc)["feasible"])
        c = contract(qty=24, motifs=1, quotas=[Quota("a", 10, (FEMALE,)), Quota("b", 10, (MALE,)),
                                               Quota("c", 4, (Predicate("identity.gender", "eq", "nonbinary"),))])
        lc = L.scale(c, 5)
        self.assertEqual(sum(q.minimum for q in lc.quotas), 5)
        self.assertTrue(all(q.minimum >= 1 for q in lc.quotas))
        self.assertTrue(role_feasibility(lc)["feasible"])

    def test_overlapping_minimums_keep_plain_ceiling(self):
        c = contract(qty=20, motifs=1, quotas=[Quota("women", 18, (FEMALE,)), Quota("w2", 16, (FEMALE,), "reviewed_x")])
        self.assertEqual([q.minimum for q in L.scale(c, 10).quotas], [9, 8])

    def test_subset_quotas_are_not_summed(self):
        attractive = Predicate("appearance.apparent_age", "between", (22, 35))
        c = contract(qty=16, motifs=1, quotas=[Quota("men", 10, (MALE,)), Quota("women", 6, (FEMALE,)),
                                               Quota("attractive", 3, (FEMALE, attractive), "reviewed_x")])
        self.assertEqual([q.minimum for q in L.scale(c, 8).quotas], [5, 3, 2])     # 5 men + 3 women (2 attractive)
        c = contract(qty=10, motifs=1, quotas=[Quota("attractive", 3, (FEMALE, attractive), "reviewed_x"),
                                               Quota("women", 4, (FEMALE,)), Quota("men", 4, (MALE,))])
        self.assertEqual([q.minimum for q in L.scale(c, 5).quotas], [2, 2, 2])

    def test_complementary_and_subset_lowering_stops_when_it_fits(self):
        attractive = Predicate("appearance.apparent_age", "between", (22, 35))
        c = contract(qty=6, motifs=1, quotas=[Quota("women", 3, (FEMALE,)), Quota("men", 3, (MALE,)),
                                              Quota("attractive", 2, (FEMALE, attractive), "reviewed_x")])
        lc = L.scale(c, 3)
        self.assertEqual([q.minimum for q in lc.quotas], [1, 2, 1])               # one unit lowered, subset kept
        self.assertTrue(role_feasibility(lc)["feasible"])

    def test_motif_minimums_scale_and_overflow(self):
        c = contract(qty=16, motifs=4, minimums=(4, 4, 4, 4))
        self.assertEqual(L.scale(c, 8).motif_minimums, (2, 2, 2, 2))
        self.assertEqual(L.scale(c, 7).motif_minimums, (1, 1, 1, 1))          # multiplicities round down
        self.assertFalse(role_feasibility(L.scale(contract(motifs=4), 3)).get("feasible"))
        self.assertTrue(role_feasibility(L.scale(contract(motifs=4), 3, [0, 1, 2])).get("feasible"))

    def test_deferred_and_invalid(self):
        lc = L.scale(contract(quotas=[Quota("women", 5, (FEMALE,))]), 0)
        self.assertEqual((lc.launch_status, lc.quantity, lc.motif_minimums, lc.quotas[0].minimum), ("deferred", 0, (0,) * 4, 0))
        for bad in ((0, [1]), (3, [9]), (3, [1, 1]), (-1, None)):
            with self.assertRaises(ValueError):
                L.scale(contract(), *bad)

    def test_pairs_scale_people_quotas(self):
        c = contract(qty=6, unit="pairs", motifs=2, quotas=[Quota("women", 6, (FEMALE,))])
        lc = L.scale(c, 3)
        self.assertEqual((lc.quantity, lc.quotas[0].minimum), (3, 3))

    def test_zero_motif_minimum_is_no_slot(self):
        self.assertEqual(missing_motif_slots((0, 1), {}), [1])
        with self.assertRaises(ValueError):
            missing_motif_slots((-1,), {})


class MotifGenderTests(unittest.TestCase):
    def gendered(self, qty, motifs, quotas):
        return Contract("r-g", "occupational", qty, "people", (), tuple(motifs), "dg", quotas=tuple(quotas),
                        reviewed=True, motif_minimums=(1,) * len(motifs))

    def test_keyword_map_is_conservative(self):
        cases = {"condescending princess": "female", "aloof queen": "female", "capable female smith": "female",
                 "arrogant prince": "male", "jovial grandfather": "male", "veteran male healer": "male",
                 "muscular strongman/strongwoman": None, "village priest": None, "guild master/mistress": None,
                 "beautiful cheerful maid": None, "festival riddle host": None, "kingdom archivist": None,
                 "person of status": None, "prince and princess twins": None}
        for text, want in cases.items():
            self.assertEqual(L.motif_gender(text), want, text)

    def test_tie_break_prefers_the_gender_the_kept_motifs_need(self):
        motifs = ("condescending princess", "arrogant prince", "aloof queen", "refined snob")
        c = self.gendered(16, motifs, [Quota("women", 7, (FEMALE,)), Quota("men", 7, (MALE,))])
        lc = L.scale(c, 3, [0, 1, 2])
        self.assertEqual({q.id: q.minimum for q in lc.quotas}, {"women": 2, "men": 1})
        self.assertTrue(L.launch_feasibility(lc)["feasible"])
        self.assertTrue(L.launch_feasibility(L.scale(c, 3, [0, 1, 3]))["feasible"])

    def test_feasibility_counts_gendered_motifs_against_quotas_and_caps(self):
        motifs = ("shy adult woman", "cheerful adult woman", "reserved adult man", "witty adult man")
        c = self.gendered(8, motifs, [Quota("women", 4, (FEMALE,)), Quota("men", 4, (MALE,))])
        self.assertIn("gendered motifs", L.launch_feasibility(L.scale(c, 2, [0, 1]))["reason"])
        self.assertTrue(L.launch_feasibility(L.scale(c, 2, [0, 2]))["feasible"])
        capped = self.gendered(8, motifs, [Quota("men", 0, (MALE,), maximum=4)])
        self.assertFalse(L.launch_feasibility(L.scale(capped, 3, [2, 3]))["feasible"])        # cap floor(1.5)=1 < 2 men
        self.assertTrue(L.launch_feasibility(L.scale(capped, 3, [0, 2]))["feasible"])

    def test_fill_counts_uncovered_gendered_motifs_and_holder_genders(self):
        motifs = ("shy adult woman", "cheerful adult woman", "reserved adult man", "witty adult man")
        c = self.gendered(8, motifs, [Quota("men", 0, (MALE,), maximum=4)])
        lc = L.scale(c, 4)                                      # men capped at 2
        self.assertIsNone(L.fill_shortfall(lc, 1, {"h": {2}}, {"men": 1}))
        self.assertIn("allows", L.fill_shortfall(lc, 2, {"a": {0}, "b": {0}}, {"men": 2}))    # 2 men already, 2 male motifs open
        women = self.gendered(8, motifs, [Quota("men", 2, (MALE,))])
        self.assertIn("unfillable", L.fill_shortfall(L.scale(women, 4), 2, {"a": {2}, "b": {2}}, {"men": 2}))


class ApprovalTests(unittest.TestCase):
    def setUp(self):
        self.c = {"r-a": contract(), "r-b": contract("r-b", digest="db")}
        self.cat = catalog([("r-a", 12, "people"), ("r-b", 12, "people")])
        for r, n in zip(self.cat["sections"][0]["roles"], (6, 0)):
            r["launch_qty"], r["launch_motifs"] = n, [0, 1] if n else None
            r["launch"] = {"decision": "reduce" if n else "defer", "into": None, "reason": "x"}
        self.cat["launch"] = {"total": 6, "expansion_total": 24}

    def record(self, digest, **kw):
        return {"launch_digest": digest, "expansion_digest": "d0", "status": "approved", "author": "a",
                "reviewer": "b", "reviewed_at": "t", "evidence": "scaled quotas checked", **kw}

    def test_pending_until_approved_and_bound(self):
        out, pending = L.apply_launch(self.c, self.cat, {})
        self.assertEqual((out["r-a"].launch_status, out["r-b"].launch_status), ("pending", "deferred"))
        self.assertEqual(set(pending), {"r-a"})
        digest = out["r-a"].launch_digest
        out, pending = L.apply_launch(self.c, self.cat, {"r-a": self.record(digest)})
        self.assertEqual((out["r-a"].launch_status, out["r-a"].launch_reviewed, pending), ("approved", True, {}))
        for bad in (self.record("other"), self.record(digest, reviewer="a"), self.record(digest, expansion_digest="old"),
                    self.record(digest, evidence=" ")):
            out, pending = L.apply_launch(self.c, self.cat, {"r-a": bad})
            self.assertEqual(out["r-a"].launch_status, "pending")
        with self.assertRaises(ValueError):
            L.apply_launch(self.c, self.cat, {"r-x": self.record(digest)})

    def test_unapproved_expansion_never_approves_launch(self):
        c = {"r-a": contract(reviewed=False), "r-b": self.c["r-b"]}
        digest = L.apply_launch(c, self.cat, {})[0]["r-a"].launch_digest
        out, pending = L.apply_launch(c, self.cat, {"r-a": self.record(digest)})
        self.assertEqual(out["r-a"].launch_status, "pending")

    def test_no_catalogue_or_unapplied_scope_is_identical(self):
        self.assertEqual({c.launch_status for c in L.apply_launch(self.c, None, {})[0].values()}, {"identical"})
        self.assertEqual({c.launch_status for c in L.apply_launch(self.c, catalog([("r-a", 12, "people")]), {})[0].values()},
                         {"identical"})

    def test_reservation_refusals(self):
        out, _ = L.apply_launch(self.c, self.cat, {})
        self.assertIn("deferred at launch", launch_refusal(out["r-b"], 0))
        self.assertIn("re-approval", launch_refusal(out["r-a"], 0))
        digest = out["r-a"].launch_digest
        out, _ = L.apply_launch(self.c, self.cat, {"r-a": self.record(digest)})
        self.assertIsNone(launch_refusal(out["r-a"], 5))
        self.assertIn("already met", launch_refusal(out["r-a"], 6))
        with tempfile.TemporaryDirectory() as tmp:
            store = ReservationStore(Path(tmp) / "r.sqlite3")
            try:
                row = {"identity": "npc-x", "full_name": "X Y", "preferred_name": "X", "role": "r-b"}
                with self.assertRaisesRegex(ValueError, "deferred at launch"):
                    store.reserve("u1", [row], out, {})
                with self.assertRaisesRegex(ValueError, "already met"):
                    store.reserve("u1", [{**row, "role": "r-a"}], out, {"r-a": 6})
                store.reserve("u1", [{**row, "role": "r-a"}], out, {"r-a": 5})
            finally:
                store.close()


class MapTests(unittest.TestCase):
    def setUp(self):
        self.cat = catalog([("r-a", 12, "people"), ("r-b", 4, "people"), ("r-c", 6, "people"), ("r-p", 4, "pairs")])
        self.exp = {"r-a": contract(), "r-b": contract("r-b", 4, motifs=2), "r-c": contract("r-c", 6, motifs=3),
                    "r-p": contract("r-p", 4, motifs=2, unit="pairs")}
        self.good = {"r-a": entry(6, "reduce", motifs=[0, 1, 2]), "r-b": entry(6, "keep", motifs=None),
                     "r-c": entry(0, "consolidate", into="r-b"), "r-p": entry(0, "defer")}

    def errors(self, mapping, **kw):
        return L.validate_map(mapping, self.cat, self.exp, kw.pop("holders", {}), **kw)

    def test_good_map_passes_and_applies(self):
        self.assertEqual(self.errors(self.good), [])
        new = L.apply_map(self.cat, {**self.good, "_summary": {}}, today="2026-11-28", map_sha256="h")
        self.assertEqual(new["launch"]["total"], 12)
        self.assertEqual(new["launch"]["expansion_total"], 26)
        rows = {r["id"]: r for r in new["sections"][0]["roles"]}
        self.assertEqual(list(rows["r-a"])[:4], ["id", "name", "qty", "launch_qty"])
        self.assertEqual(rows["r-a"]["launch_motifs"], [0, 1, 2])
        self.assertNotIn("launch_motifs", rows["r-b"])
        self.assertEqual(rows["r-c"]["launch"], {"decision": "consolidate", "into": "r-b", "reason": "synthetic reviewer reason"})
        self.assertEqual(L.role_scope(new)["r-b"]["launch_qty"], 6)
        docs = {"doc.md": L.rewrite_marker("x\nLaunch target: 1 role slots (old).\ny", new)}
        self.assertIn("Launch target: 12 role slots", docs["doc.md"])
        contracts, _ = L.apply_launch(self.exp, new, {})
        self.assertEqual(L.consistency_findings(new, contracts, docs, {"r-a": 6}, {"r-a": {0}}), [])

    def test_must_fail_maps(self):
        g = self.good
        cases = {
            "misses 1 roles": {k: v for k, v in g.items() if k != "r-p"},
            "unknown roles": {**g, "r-z": entry(1, "keep")},
            "decision must be": {**g, "r-p": entry(0, "drop")},
            "reason is required": {**g, "r-p": entry(0, "defer", reason=" ")},
            "keep needs": {**g, "r-a": entry(6, "keep")},
            "reduce needs": {**g, "r-a": entry(12, "reduce")},
            "defer needs": {**g, "r-p": entry(1, "defer")},
            "existing other role": {**g, "r-c": entry(0, "consolidate", into="r-q")},
            "is deferred, consolidated": {**g, "r-c": entry(0, "consolidate", into="r-p")},
            "counts pairs": {**g, "r-c": entry(0, "consolidate", into="r-p"), "r-p": entry(2, "reduce")},
            "only for decision consolidate": {**g, "r-p": entry(0, "defer", into="r-a")},
            "exceeds qty": {**g, "r-b": entry(11, "keep")},
            "launch_motifs must be": {**g, "r-a": entry(6, "reduce", motifs=[0, 9])},
            "infeasible": {**g, "r-a": entry(3, "reduce")},
        }
        for needle, mapping in cases.items():
            errs = self.errors(mapping)
            self.assertTrue(any(needle in e for e in errs), (needle, errs))
        self.assertTrue(any("exceeds qty" in e for e in self.errors({**g, "r-b": entry(5, "keep"), "r-c": entry(0, "defer")})))

    def test_holders_reservations_motifs_and_maximums(self):
        self.assertTrue(any("below its 1 approved holders" in e for e in self.errors(self.good, holders={"r-p": 1})))
        self.assertTrue(any("open reservations" in e for e in self.errors(self.good, holders={"r-a": 5}, reserved={"r-a": 2})))
        self.assertTrue(any("omit motifs" in e for e in self.errors(self.good, covered={"r-a": {3}})))
        self.assertEqual(self.errors(self.good, holders={"r-a": 6}, covered={"r-a": {1}}), [])
        self.exp["r-a"] = contract(quotas=[Quota("men", 0, (MALE,), maximum=4)])
        self.assertTrue(any("exceed launch maximum" in e for e in self.errors(self.good, quota_met={"r-a": {"men": 3}})))
        self.assertEqual(self.errors(self.good, quota_met={"r-a": {"men": 2}}), [])

    def test_fill_feasibility_with_holders_sharing_motifs(self):
        lc = L.scale(contract(), 4)                                             # 4 motifs at minimum 1
        sets = {"h1": {0}, "h2": {0}, "h3": {1}}
        self.assertIn("unfillable", L.fill_shortfall(lc, 3, sets, {}))
        self.assertIsNone(L.fill_shortfall(L.scale(contract(), 5), 3, sets, {}))
        self.assertEqual(L.min_fill_raise(contract(), 4, None, 3, sets, {}), 1)
        q = contract(quotas=[Quota("women", 6, (FEMALE,))])
        self.assertIn("unfillable", L.fill_shortfall(L.scale(q, 6), 4, {"a": {0}, "b": {1}, "c": {2}, "d": {3}}, {"women": 0}))
        errs = self.errors({**self.good, "r-a": entry(4, "reduce")}, holders={"r-a": 3}, holder_sets={"r-a": sets})
        self.assertTrue(any("unfillable" in e and "fill: +1" in e for e in errs), errs)
        self.assertEqual(self.errors({**self.good, "r-a": entry(5, "reduce")}, holders={"r-a": 3},
                                     holder_sets={"r-a": sets}, covered={"r-a": {0, 1}}), [])

    def test_consolidate_keeps_zero_or_exactly_its_holders(self):
        g = self.good
        self.assertTrue(any("consolidate needs launch_qty 0" in e for e in self.errors({**g, "r-c": entry(1, "consolidate", into="r-b")})))
        kept = {**g, "r-c": entry(1, "consolidate", into="r-b", motifs=[0])}
        self.assertEqual(self.errors(kept, holders={"r-c": 1}), [])
        # the slot r-c keeps is not also moved into r-b's ceiling: 4 + (6 - 1) = 9
        self.assertTrue(any("exceeds qty" in e for e in self.errors({**kept, "r-b": entry(10, "keep")}, holders={"r-c": 1})))
        self.assertEqual(self.errors({**kept, "r-b": entry(9, "keep")}, holders={"r-c": 1}), [])

    def test_consistency_must_fail(self):
        new = L.apply_map(self.cat, self.good, today="2026-11-28", map_sha256="h")
        contracts, _ = L.apply_launch(self.exp, new, {})
        doc = {"d.md": "Launch target: 12 role slots"}
        tampered = json.loads(json.dumps(new))
        tampered["launch"]["total"] = 13
        self.assertTrue(any("differs from the sum" in e for e in L.consistency_findings(tampered, contracts, doc)))
        partial = json.loads(json.dumps(new))
        del partial["sections"][0]["roles"][0]["launch_qty"], partial["sections"][0]["roles"][0]["launch"]
        self.assertTrue(any("lack launch fields" in e for e in L.consistency_findings(partial, contracts, doc)))
        unapplied = json.loads(json.dumps(new))
        del unapplied["launch"]
        self.assertTrue(any("no launch block" in e for e in L.consistency_findings(unapplied, contracts)))
        self.assertTrue(any("differs from the catalogue" in e
                            for e in L.consistency_findings(new, contracts, {"d.md": "Launch target: 5,000 role slots"})))
        self.assertTrue(any("no 'Launch target:'" in e for e in L.consistency_findings(new, contracts, {"d.md": "none"})))
        self.assertTrue(any("exceed launch_qty" in e for e in L.consistency_findings(new, contracts, doc, {"r-p": 1})))
        self.assertTrue(any("outside launch_motifs" in e for e in L.consistency_findings(new, contracts, doc, {}, {"r-a": {3}})))
        moved = json.loads(json.dumps(new))
        moved["sections"][0]["roles"][2]["launch"]["into"] = "r-p"
        self.assertTrue(any("deferred at launch" in e for e in L.consistency_findings(moved, contracts, doc)))
        moved["sections"][0]["roles"][2]["launch"]["into"] = "r-gone"
        self.assertTrue(any("does not exist" in e for e in L.consistency_findings(moved, contracts, doc)))


class LockTests(unittest.TestCase):
    def test_lock_covers_launch_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "contracts" / "executable").mkdir(parents=True)
            (root / "contracts" / "executable" / "r-a.json").write_text("{}")
            cat = catalog([("r-a", 12, "people")])
            cat["sections"][0]["roles"][0].update(launch_qty=6, launch_motifs=[0, 1],
                                                  launch={"decision": "reduce", "into": None, "reason": "x"})
            contracts, _ = L.apply_launch({"r-a": contract()}, cat, {})
            lock = L.build_lock(root, contracts, {})
            self.assertEqual(lock["roles"]["r-a"]["launch_status"], "pending")
            self.assertIn("r-a: launch contract needs re-approval", L.lock_findings(root, contracts, {}, lock))
            rec = {"launch_digest": contracts["r-a"].launch_digest, "expansion_digest": "d0", "status": "approved",
                   "author": "a", "reviewer": "b", "reviewed_at": "t", "evidence": "checked the scaled quotas"}
            approved, _ = L.apply_launch({"r-a": contract()}, cat, {"r-a": rec})
            self.assertTrue(any("differs from lock" in f for f in L.lock_findings(root, approved, {"r-a": rec}, lock)))
            lock = L.build_lock(root, approved, {"r-a": rec})
            self.assertEqual(L.lock_findings(root, approved, {"r-a": rec}, lock), [])
            rec2 = {**rec, "evidence": "edited afterwards by hand"}
            self.assertTrue(any("launch_approval_sha256" in f for f in L.lock_findings(root, approved, {"r-a": rec2}, lock)))


class LibraryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.expansion = load_contracts(ROOT, scope="expansion")
        cls.cat = json.loads((ROOT / "role_catalog.json").read_text(encoding="utf-8"))

    def test_expansion_archive_is_current(self):
        self.assertEqual((ROOT / L.ARCHIVE).read_text(encoding="utf-8"), L.archive(self.expansion))
        self.assertEqual(sum(c.quantity for c in self.expansion.values()), 18285)

    def test_executable_contracts_follow_the_catalogue_launch_scope(self):
        contracts = load_contracts(ROOT)
        scope = L.role_scope(self.cat)
        self.assertEqual({rid: c.quantity for rid, c in contracts.items()}, {rid: r["launch_qty"] for rid, r in scope.items()})
        self.assertEqual({rid: c.source_digest for rid, c in contracts.items()},
                         {rid: c.source_digest for rid, c in self.expansion.items()})
        docs = {n: (ROOT.parents[2] / n).read_text(encoding="utf-8")
                for n in ("docs/systems/66_npc_library.md", "assets/npc_library/v1/AUTHORING.md")}
        self.assertEqual(L.consistency_findings(self.cat, contracts, docs), [])

    def test_synthetic_map_on_the_real_catalogue(self):
        scope = L.role_scope(self.cat)
        keep = {rid: entry(r["qty"], "keep") for rid, r in scope.items()}
        self.assertEqual(L.validate_map(keep, self.cat, self.expansion, {}), [])
        changed, _ = L.apply_launch(self.expansion, L.apply_map(self.cat, keep, today="t", map_sha256="h"), {})
        self.assertEqual({c.launch_status for c in changed.values()}, {"identical"})
        rid = "s01-guild-cook"
        bad = {**keep, rid: entry(0, "defer")}
        self.assertTrue(any(rid in e and "approved holders" in e for e in L.validate_map(bad, self.cat, self.expansion, {rid: 2})))


if __name__ == "__main__":
    unittest.main()
