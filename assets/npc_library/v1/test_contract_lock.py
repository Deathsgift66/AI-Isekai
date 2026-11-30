"""Contract versions are locked (NPC-22, NPC-32): all 1,991 roles approved at expansion and launch scale, current and
matching contracts/lock.json (expansion digest and approval hash, launch digest, status and approval hash)."""
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from production_contracts import load_contracts  # noqa: E402
import production_launch as launch  # noqa: E402


class ContractLock(unittest.TestCase):
    def test_lock_matches_current_approved_contracts(self):
        lock = json.loads((ROOT / "contracts" / "lock.json").read_text())
        contracts = load_contracts(ROOT)
        self.assertEqual(set(lock["roles"]), set(contracts))
        for rid, c in contracts.items():
            rec = ROOT / "contracts" / "executable" / f"{rid}.json"
            self.assertTrue(rec.exists(), rid)
            self.assertTrue(all(r.get("status") == "approved" for r in json.loads(rec.read_text())["roles"]), rid)
            self.assertEqual(lock["roles"][rid]["source_digest"], c.source_digest, rid)
            self.assertEqual(lock["roles"][rid]["approval_sha256"], hashlib.sha256(rec.read_bytes()).hexdigest(), rid)
        self.assertEqual(launch.lock_findings(ROOT, contracts, launch.load_approvals(ROOT), lock), [])

    def test_launch_contracts_are_approved_or_need_none(self):
        contracts = load_contracts(ROOT)
        pending = {rid: c.launch_status for rid, c in contracts.items()
                   if c.launch_status not in ("identical", "approved", "deferred")}
        self.assertEqual(pending, {}, f"{len(pending)} launch contracts await approve-launch-contract")


if __name__ == "__main__":
    unittest.main()
