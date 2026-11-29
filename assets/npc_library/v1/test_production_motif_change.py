"""change-reservation-motif: move a reserved identity of an open unit to another motif, transactional and audited."""
import sqlite3
from contextlib import closing
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import npc_library as cli
import production_ledger as ledger
from production_contracts import ReservationStore

MOTIFS = ("satirist", "female jester", "comic performer", "halfling storyteller")
REASON = "reviewer ruling: he is human and fits the satirist motif as written"


class ChangeMotifTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "reservations.sqlite3"
        store = ReservationStore(self.db)
        ledger.init(store)
        for cid, unit, status, motif in (("npc-jest", "u1", "open", 3), ("npc-other", "u1", "open", 2),
                                         ("npc-done", "u0", "done", 1)):
            store.db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?)",
                             (cid, cid[4:], "r-jester", cid[4:], unit, None, status))
            store.db.execute("INSERT INTO reservation_motifs VALUES (?,?)", (cid, motif))
        store.db.execute("INSERT INTO unit_closures VALUES ('u0','t','x')")
        store.close()
        self.reviews = {"npc-done": {"status": "approved", "role_evidence": {"r-jester": {"motif_indices": [1]}}}}
        contract = SimpleNamespace(motifs=MOTIFS, motif_minimums=())
        for target, value in (("reservation_path", lambda: self.db),
                              ("load_contracts", lambda root: {"r-jester": contract}),
                              ("read_reviews", lambda root: self.reviews)):
            p = patch.object(cli, target, value)
            p.start()
            self.addCleanup(p.stop)

    def q(self, sql, *args):
        with closing(sqlite3.connect(self.db)) as con:
            return con.execute(sql, args).fetchall()

    def run_cli(self, *args):
        return cli.main(["change-reservation-motif", "--unit", "u1", "--id", "npc-jest", *args,
                         "--reason", REASON, "--by", "tester"])

    def test_moves_to_an_uncovered_motif_with_audit(self):
        self.assertEqual(self.run_cli("--motif", "0"), 0)
        self.assertEqual(self.q("SELECT motif_index FROM reservation_motifs WHERE identity='npc-jest'"), [(0,)])
        self.assertEqual(self.q("SELECT unit, identity, old_motif_index, new_motif_index, reason, changed_by "
                                "FROM reservation_motif_changes"), [("u1", "npc-jest", 3, 0, REASON, "tester")])

    def test_refuses_covered_motif_and_leaves_ledger_unchanged(self):
        for motif in ("1", "2"):                    # 1: an approved review verifies it; 2: another open reservation
            self.assertEqual(self.run_cli("--motif", motif), 1)
        self.assertEqual(self.q("SELECT motif_index FROM reservation_motifs WHERE identity='npc-jest'"), [(3,)])
        self.assertEqual(self.q("SELECT COUNT(*) FROM reservation_motif_changes"), [(0,)])

    def test_refuses_bad_index_same_index_closed_unit_wrong_unit_and_no_reason(self):
        self.assertEqual(self.run_cli("--motif", "4"), 1)
        self.assertEqual(self.run_cli("--motif", "3"), 1)
        self.assertEqual(cli.main(["change-reservation-motif", "--unit", "u0", "--id", "npc-done", "--motif", "0",
                                   "--reason", REASON]), 1)
        self.assertEqual(cli.main(["change-reservation-motif", "--unit", "u0", "--id", "npc-jest", "--motif", "0",
                                   "--reason", REASON]), 1)
        self.assertEqual(cli.main(["change-reservation-motif", "--unit", "u1", "--id", "npc-jest", "--motif", "0",
                                   "--reason", "ok"]), 1)
        self.assertEqual(self.q("SELECT motif_index FROM reservation_motifs ORDER BY identity"), [(1,), (3,), (2,)])

    def test_multiplicity_minimum_allows_a_second_holder(self):
        cli.load_contracts = lambda root: {"r-jester": SimpleNamespace(motifs=MOTIFS, motif_minimums=(1, 2, 1, 1))}
        self.assertEqual(self.run_cli("--motif", "1"), 0)


if __name__ == "__main__":
    unittest.main()
