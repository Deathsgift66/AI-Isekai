import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from production_world import CATALOG, REGISTRY, load_capability_registry, load_world_policy, validate_world_profiles


class WorldRegistryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.source = self.root / 'rules/species.json'
        self.source.parent.mkdir()
        self.source.write_text(json.dumps({'species': {'human': {}, 'elf': {}}}))
        self.catalog = self.root / CATALOG
        self.catalog.parent.mkdir(parents=True)
        self.catalog.write_text(json.dumps({'sections': [{'roles': [{'requires': ['guild', 'species:slime']}]}]}))
        self.registry = self.root / REGISTRY
        self.entries = {'guild': {'status': 'unverified', 'evidence': 'fixture'},
                        'species:slime': {'status': 'unsupported_species', 'evidence': 'fixture'}}
        self.write_registry()
        self.manifest = self.root / 'world.json'
        self.policy = {'version': 1, 'status': 'approved', 'world_id': 'fixture',
                       'author': 'a', 'reviewer': 'b', 'reviewed_at': 'fixture', 'setting_evidence': 'fixture',
                       'allowed_species': ['human'], 'enabled_features': [],
                       'species_sha256': hashlib.sha256(self.source.read_bytes()).hexdigest(),
                       'capabilities_sha256': hashlib.sha256(self.registry.read_bytes()).hexdigest()}
        self.write_manifest()

    def write_registry(self):
        self.registry.write_text(json.dumps({'version': 1, 'features': self.entries}))

    def write_manifest(self):
        self.manifest.write_text(json.dumps(self.policy))

    def profile(self):
        return {'id': 'a', 'identity': {'species': 'human', 'roles': ['job'], 'placement': {'requires': []}}}

    def test_registry_and_setting(self):
        self.assertEqual(set(load_capability_registry(self.root)[0]), {'guild', 'species:slime'})
        species, features = load_world_policy(self.root, self.manifest)
        self.assertEqual(set(species), {'human'})
        self.assertEqual(features, frozenset())
        validate_world_profiles([self.profile()], {'job': SimpleNamespace(requires=())}, species, features)

    def test_unlisted_catalogue_tag(self):
        self.entries.pop('guild')
        self.write_registry()
        with self.assertRaisesRegex(ValueError, 'vocabulary'):
            load_capability_registry(self.root)

    def test_fabricated_grant(self):
        self.entries['guild']['status'] = 'enabled'
        self.write_registry()
        with self.assertRaisesRegex(ValueError, 'unsupported capability'):
            load_capability_registry(self.root)

    def test_stale_registry(self):
        self.entries['guild']['evidence'] = 'changed'
        self.write_registry()
        with self.assertRaisesRegex(ValueError, 'stale capability'):
            load_world_policy(self.root, self.manifest)

    def test_unsupported_feature(self):
        self.policy['enabled_features'] = ['guild']
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, 'runtime capability registry'):
            load_world_policy(self.root, self.manifest)

    def test_contract_requires_even_without_placement_tag(self):
        species, features = load_world_policy(self.root, self.manifest)
        with self.assertRaisesRegex(ValueError, 'unsupported world feature'):
            validate_world_profiles([self.profile()], {'job': SimpleNamespace(requires=('guild',))}, species, features)

    def test_extra_placement_tag(self):
        p = self.profile()
        p['identity']['placement']['requires'] = ['unknown']
        species, features = load_world_policy(self.root, self.manifest)
        with self.assertRaisesRegex(ValueError, 'unsupported world feature'):
            validate_world_profiles([p], {'job': SimpleNamespace(requires=())}, species, features)

    def test_species_and_role(self):
        p = self.profile()
        species, features = load_world_policy(self.root, self.manifest)
        p['identity']['species'] = 'elf'
        with self.assertRaisesRegex(ValueError, 'unsupported world species'):
            validate_world_profiles([p], {'job': SimpleNamespace(requires=())}, species, features)
        p['identity']['species'] = 'human'
        with self.assertRaisesRegex(ValueError, 'unknown world role'):
            validate_world_profiles([p], {}, species, features)


if __name__ == '__main__':
    unittest.main()
