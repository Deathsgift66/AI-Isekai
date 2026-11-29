"""Canonical authoring prerequisite registry and fail-closed setting validation."""
import hashlib
import json
from pathlib import Path


REGISTRY = 'rules/world_capabilities.json'
CATALOG = 'assets/npc_library/v1/role_catalog.json'


def load_capability_registry(repo):
    """Verify registry vocabulary against the actual catalogue and canonical species.

    A registered tag is not evidence of runtime support. Version 1 deliberately
    admits no optional capability; adding an enabled state requires an executable
    runtime contract, tests and a separately reviewed version of this loader.
    """
    repo = Path(repo)
    raw = (repo / REGISTRY).read_bytes()
    data = json.loads(raw)
    entries = data.get('features')
    if data.get('version') != 1 or not isinstance(entries, dict):
        raise ValueError('invalid capability registry')
    catalog = json.loads((repo / CATALOG).read_bytes())
    tags = {tag for section in catalog['sections'] for role in section['roles'] for tag in role['requires']}
    if set(entries) != tags:
        raise ValueError('capability registry vocabulary differs from catalogue')
    species = json.loads((repo / 'rules/species.json').read_bytes())['species']
    for tag, entry in entries.items():
        expected = 'unsupported_species' if tag.startswith('species:') and tag[8:] not in species else 'unverified'
        if (not isinstance(entry, dict) or entry.get('status') != expected
                or not isinstance(entry.get('evidence'), str) or not entry['evidence'].strip()):
            raise ValueError('invalid or unsupported capability status: ' + tag)
    return entries, hashlib.sha256(raw).hexdigest()


def load_world_policy(repo, manifest):
    """Restrict canonical species to a reviewed setting; grant no optional features."""
    source = Path(repo) / 'rules' / 'species.json'
    raw = source.read_bytes()
    species = json.loads(raw)['species']
    policy = json.loads(Path(manifest).read_text(encoding='utf-8'))
    if (policy.get('version') != 1 or policy.get('status') != 'approved'
            or not isinstance(policy.get('world_id'), str) or not policy['world_id'].strip()
            or not policy.get('author') or not policy.get('reviewer')
            or policy['author'] == policy['reviewer'] or not policy.get('reviewed_at')
            or not isinstance(policy.get('setting_evidence'), str) or not policy['setting_evidence'].strip()):
        raise ValueError('independently reviewed world selection required')
    if policy.get('species_sha256') != hashlib.sha256(raw).hexdigest():
        raise ValueError('world selection refers to stale canonical species rules')
    _, registry_hash = load_capability_registry(repo)
    if policy.get('capabilities_sha256') != registry_hash:
        raise ValueError('world selection refers to stale capability registry')
    allowed = policy.get('allowed_species')
    if (not isinstance(allowed, list) or not allowed or any(not isinstance(s, str) for s in allowed)
            or len(set(allowed)) != len(allowed) or not set(allowed) <= set(species)):
        raise ValueError('unknown, duplicate or unsupported world species')
    if policy.get('enabled_features') != []:
        raise ValueError('optional features require an authoritative runtime capability registry with verified implementation')
    return {s: species[s] for s in allowed}, frozenset()


def validate_world_profiles(profiles, contracts, species, features):
    """Check every candidate/approved identity against selected world constraints.

    Placement tags are requirements, never grants. Unknown roles and malformed
    requirements are rejected before any planning transaction.
    """
    for p in profiles:
        identity = p['identity']
        if identity['species'] not in species:
            raise ValueError('unsupported world species: ' + p['id'])
        roles = identity['roles']
        placement = identity['placement']['requires']
        if not isinstance(roles, list) or not roles or not isinstance(placement, list):
            raise ValueError('malformed world requirements: ' + p['id'])
        if any(not isinstance(r, str) or r not in contracts for r in roles):
            raise ValueError('unknown world role: ' + p['id'])
        if any(not isinstance(tag, str) or not tag for tag in placement):
            raise ValueError('malformed world feature: ' + p['id'])
        required = set(placement).union(*(contracts[r].requires for r in roles))
        if required - features:
            raise ValueError('unsupported world feature: ' + p['id'] + ': ' + ', '.join(sorted(required - features)))


def library_features(repo):
    """Every registered prerequisite tag. Library content may be authored, reviewed, reserved and counted
    for any of them (NPC-13: library support is not campaign activation). Never a runtime grant."""
    entries, _ = load_capability_registry(repo)
    return frozenset(entries)


def deployable(profile, contracts, species, features):
    """True only when the selected world can run this identity: canonical allowed species and every
    role or placement prerequisite enabled. Unimplemented mechanics are never enabled to pass."""
    identity = profile['identity']
    required = set(identity['placement']['requires']).union(
        *(contracts[r].requires for r in identity['roles'] if r in contracts))
    definition = species.get(identity['species'])
    # Library-only packs and kinds (packs.json) are never deployable until canonical (NPC-13).
    return (isinstance(definition, dict) and not definition.get('library_only')
            and not required - set(features))


def policy_sha256(manifest):
    return hashlib.sha256(Path(manifest).read_bytes()).hexdigest()
