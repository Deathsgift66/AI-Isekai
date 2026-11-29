import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import npc_library as cli
import production_ledger as ledger
from production_contracts import ReservationStore, normalize


def _profile(cid, unit, name):
    return {"id": cid, "unit": unit, "identity": {"full_name": name, "preferred_name": name.split()[0], "species": "human"}}


class RenameReservationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "reservations.sqlite3"
        store = ReservationStore(self.db)
        ledger.init(store)
        rows = [("npc-old-one", "old one", "r-a", "old", "u1"), ("npc-keep", "keep person", "r-a", "keep", "u1"),
                ("npc-done", "done person", "r-b", "done", "u0")]
        for cid, name, role, pref, unit in rows:
            store.db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?)",
                             (cid, name, role, pref, unit, None, "done" if unit == "u0" else "open"))
            store.db.execute("INSERT INTO reservation_details VALUES (?,?,?,?)", (cid, "h-" + cid, '["q1"]', '["ev"]'))
            store.db.execute("INSERT INTO reservation_motifs VALUES (?,?)", (cid, 2))
            store.db.execute("INSERT INTO reservation_availability VALUES (?,?)", (cid, "single"))
        store.db.execute("INSERT INTO unit_closures VALUES ('u0','t','x')")
        store.db.execute("INSERT INTO linked_units VALUES (?,?)", ("u1", json.dumps(
            {"people": {"npc-old-one": {"rows": {"r-a": {"identity": "npc-old-one", "full_name": "old one",
                                                          "preferred_name": "old"}}}},
             "pairs": [{"role": "p", "members": ["npc-old-one", "npc-keep"]}]})))
        store.close()
        self.chars = {"npc-old-one": _profile("npc-old-one", "u1", "Old One"),
                      "npc-keep": _profile("npc-keep", "u1", "Keep Person"),
                      "npc-done": _profile("npc-done", "u0", "Done Person")}
        for target, value in (("reservation_path", lambda: self.db), ("load_characters", lambda include_open=False: self.chars),
                              ("species_rules", lambda: {})):
            p = patch.object(cli, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch("production_names.name_findings", lambda profiles, sp, **kw: ([], []))
        p.start()
        self.addCleanup(p.stop)

    def q(self, sql, *args):
        with sqlite3.connect(self.db) as con:
            return con.execute(sql, args).fetchall()

    def test_rename_open_unit_preserves_quota_motif_availability(self):
        self.assertEqual(cli.main(["rename-reservation", "--unit", "u1", "--old", "npc-old-one", "--new", "npc-new-one",
                                   "--name", "New One", "--by", "tester"]), 0)
        self.assertEqual(self.q("SELECT * FROM reservations WHERE identity='npc-new-one'"),
                         [("npc-new-one", "new one", "r-a", "new", "u1", None, "open")])
        self.assertEqual(self.q("SELECT quota_ids, required_evidence, contract_hash FROM reservation_details WHERE identity='npc-new-one'"),
                         [('["q1"]', '["ev"]', "h-npc-old-one")])
        self.assertEqual(self.q("SELECT motif_index FROM reservation_motifs WHERE identity='npc-new-one'"), [(2,)])
        self.assertEqual(self.q("SELECT status FROM reservation_availability WHERE identity='npc-new-one'"), [("single",)])
        for t in ("reservations", "reservation_details", "reservation_motifs", "reservation_availability"):
            self.assertEqual(self.q(f"SELECT * FROM {t} WHERE identity='npc-old-one'"), [])
        snap = json.loads(self.q("SELECT payload FROM linked_units WHERE unit='u1'")[0][0])
        self.assertEqual(snap["people"]["npc-new-one"]["rows"]["r-a"],
                         {"identity": "npc-new-one", "full_name": "new one", "preferred_name": "new"})
        self.assertEqual(snap["pairs"][0]["members"], ["npc-new-one", "npc-keep"])
        audit = self.q("SELECT unit, old_identity, new_identity, old_full_name, new_full_name, renamed_by FROM reservation_renames")
        self.assertEqual(audit, [("u1", "npc-old-one", "npc-new-one", "old one", "new one", "tester")])

    def test_profile_already_renamed_by_author_is_accepted(self):
        self.chars["npc-new-one"] = _profile("npc-new-one", "u1", "New One")
        del self.chars["npc-old-one"]
        cli.rename_reservation("u1", "npc-old-one", "npc-new-one", "New One")
        self.assertEqual(len(self.q("SELECT 1 FROM reservations WHERE identity='npc-new-one'")), 1)

    def test_second_ledger_only_rename_checks_the_original_profile(self):
        cli.rename_reservation("u1", "npc-old-one", "npc-mid", "Mid Name")
        cli.rename_reservation("u1", "npc-mid", "npc-last", "Last Name")
        self.assertEqual(self.q("SELECT old_identity, new_identity FROM reservation_renames ORDER BY rowid"),
                         [("npc-old-one", "npc-mid"), ("npc-mid", "npc-last")])

    def test_refuses_closed_unit(self):
        with self.assertRaisesRegex(ValueError, "closed"):
            cli.rename_reservation("u0", "npc-done", "npc-new-done", "New Done")
        self.assertEqual(len(self.q("SELECT 1 FROM reservations WHERE identity='npc-done'")), 1)

    def test_refuses_collisions(self):
        before = self.q("SELECT * FROM reservations ORDER BY identity")
        with self.assertRaisesRegex(ValueError, "already in the library"):
            cli.rename_reservation("u1", "npc-old-one", "npc-keep", "Other Name")
        keep = self.chars.pop("npc-keep")   # ledger-only collisions: reserved, no profile yet
        with self.assertRaisesRegex(ValueError, "new identity already reserved"):
            cli.rename_reservation("u1", "npc-old-one", "npc-keep", "Other Name")
        with self.assertRaisesRegex(ValueError, "name already reserved"):
            cli.rename_reservation("u1", "npc-old-one", "npc-fresh", "Keep Person")
        self.chars["npc-keep"] = keep
        with self.assertRaisesRegex(ValueError, "name already in the library"):
            self.chars["npc-lib"] = _profile("npc-lib", "u9", "Library Name")
            cli.rename_reservation("u1", "npc-old-one", "npc-fresh", "Library Name")
        with self.assertRaisesRegex(ValueError, "already in the library"):
            cli.rename_reservation("u1", "npc-old-one", "npc-lib", "Other Name")
        with patch("production_names.name_findings", lambda profiles, sp, **kw: (["npc-fresh: bad name"], [])):
            with self.assertRaisesRegex(ValueError, "production_names"):
                cli.rename_reservation("u1", "npc-old-one", "npc-fresh", "Fresh Name")
        self.assertEqual(self.q("SELECT * FROM reservations ORDER BY identity"), before)
        self.assertEqual(cli.main(["rename-reservation", "--unit", "u1", "--old", "npc-old-one", "--new", "npc-keep",
                                   "--name", "X Y"]), 1)


if __name__ == "__main__":
    unittest.main()
