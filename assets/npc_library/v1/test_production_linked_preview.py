import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from production_contracts import ReservationStore
from production_linked_preview import preview_linked
from production_world import load_world_policy
from test_production_linked import CONTRACTS, SPECIES, fixture


class LinkedPreviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / 'rules').mkdir()
        self.source = self.root / 'rules' / 'species.json'
        self.source.write_text(json.dumps({'species': SPECIES}))
        catalog = self.root / 'assets/npc_library/v1/role_catalog.json'
        catalog.parent.mkdir(parents=True)
        catalog.write_text(json.dumps({'sections': [{'roles': [{'requires': ['guild']}]}]}))
        registry = self.root / 'rules/world_capabilities.json'
        registry.write_text(json.dumps({'version': 1, 'features': {'guild': {'status': 'unverified', 'evidence': 'fixture'}}}))
        self.world = self.root / 'world.json'
        self.policy = {'version': 1, 'status': 'approved', 'world_id': 'synthetic',
                       'author': 'author', 'reviewer': 'reviewer', 'reviewed_at': 'fixture',
                       'setting_evidence': 'synthetic setting', 'allowed_species': ['human'],
                       'species_sha256': hashlib.sha256(self.source.read_bytes()).hexdigest(),
                       'enabled_features': [], 'capabilities_sha256': hashlib.sha256(registry.read_bytes()).hexdigest()}
        self.world.write_text(json.dumps(self.policy))
        self.db = self.root / 'reservations.sqlite3'

    def preview(self, unit='x', gated=False):
        p, o, r = fixture(unit)
        contracts = dict(CONTRACTS)
        if not gated:
            contracts['overlay'] = replace(contracts['overlay'], requires=())
            for profile in p.values():
                profile['identity']['placement']['requires'] = []
        return preview_linked(self.db, self.root, self.world, unit, p, o, r, contracts, {}, {}, [])

    def test_preview_without_database_writes(self):
        result = self.preview()
        self.assertEqual(len(result['people']), 2)
        self.assertEqual(len(result['pairs']), 1)
        self.assertFalse(self.db.exists())

    def test_existing_database_unchanged(self):
        store = ReservationStore(self.db)
        store.close()
        before = self.db.read_bytes()
        self.preview()
        self.assertEqual(self.db.read_bytes(), before)

    def test_feature_gate_blocks(self):
        with self.assertRaisesRegex(ValueError, 'unsupported world feature'):
            self.preview(gated=True)
        self.assertFalse(self.db.exists())

    def test_manual_feature_grant_rejected(self):
        self.policy['enabled_features'] = ['guild']
        self.world.write_text(json.dumps(self.policy))
        with self.assertRaisesRegex(ValueError, 'runtime capability registry'):
            self.preview(gated=True)

    def test_stale_species_and_unknown_species(self):
        self.policy['allowed_species'] = ['pack:invented']
        self.world.write_text(json.dumps(self.policy))
        with self.assertRaisesRegex(ValueError, 'unsupported world species'):
            load_world_policy(self.root, self.world)
        self.policy['allowed_species'] = ['human']
        self.world.write_text(json.dumps(self.policy))
        self.source.write_text(self.source.read_text() + '\n')
        with self.assertRaisesRegex(ValueError, 'stale'):
            load_world_policy(self.root, self.world)

    def test_self_approved_setting_rejected(self):
        self.policy['reviewer'] = 'author'
        self.world.write_text(json.dumps(self.policy))
        with self.assertRaisesRegex(ValueError, 'independently reviewed'):
            self.preview()
