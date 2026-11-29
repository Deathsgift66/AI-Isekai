"""Atomic explicit linked-unit reservations: households, spouses and pairs reserve together (NPC-09).
The production CLI entry point is `npc_library.py reserve` (linked input), which binds the unit to a world."""
import json
from collections import Counter
from production_contracts import adult, household_minor, individual_errors, normalize, valid_pair, people_relationship_errors
from production_planning import approved_profiles, quota_state
from production_allocation import missing_motif_slots
from production_relationships import pair_errors, require_relationships


def _compatible(c, a, b, species):
    if a['id'] == b['id'] or any(c.id not in p['identity']['roles'] for p in (a, b)):
        return False
    if pair_errors(a, b, species):
        return False
    if c.age_policy == 'twins':
        if a['identity']['age'] != b['identity']['age']:
            return False
        if not (all(adult(p, species) and 20 <= p['appearance']['apparent_age'] <= 65 for p in (a, b))
                or all(household_minor(p, species) and p['appearance']['apparent_age'] >= 6 for p in (a, b))):
            return False
    elif not all(adult(p, species) for p in (a, b)):
        return False
    if c.id == 's42-mixed-species-married-couple' and a['identity']['species'] == b['identity']['species']:
        return False
    if c.id in {'s33-same-sex-married-couple', 's42-same-sex-innkeeping-couple', 's42-elderly-same-sex-adventuring-couple'}:
        aliases = {'woman': 'female', 'female': 'female', 'man': 'male', 'male': 'male'}
        genders = [aliases.get(normalize(p['identity'].get('gender', ''))) for p in (a, b)]
        if genders[0] is None or genders[0] != genders[1]:
            return False
    def links(p, other):
        rel = p['relationships']
        return {r['relation'] for r in rel['family'] + rel['others'] if r.get('id') == other['id']}
    x, y = links(a, b), links(b, a)
    return any((u in x and v in y) or (v in x and u in y) for u, v in c.relationship_types)


def _init(store):
    store.db.execute('CREATE TABLE IF NOT EXISTS linked_units (unit TEXT PRIMARY KEY, payload TEXT NOT NULL)')


def _open(store):
    for unit, payload in store.db.execute('SELECT unit,payload FROM linked_units ORDER BY unit'):
        states = list(store.db.execute('SELECT identity,status FROM reservations WHERE unit=?', (unit,)))
        snap = json.loads(payload)
        if {i for i, _ in states} != set(snap['people']) or len({s for _, s in states}) != 1:
            raise ValueError('inconsistent linked unit: ' + unit)
        if states[0][1] == 'open':
            yield snap
        elif states[0][1] != 'done':
            raise ValueError('unsupported linked unit status')


def _motif(c, idx):
    if idx is not None and (type(idx) is not int or not 0 <= idx < len(c.motifs)):
        raise ValueError('invalid motif: ' + c.id)
    return idx


def _check_roles(p, contracts, species, features):
    roles = p['identity']['roles']
    if not roles or any(r not in contracts or not contracts[r].reviewed for r in roles):
        raise ValueError('unreviewed or unknown role')
    if contracts[roles[0]].kind != 'occupational' or contracts[roles[0]].unit != 'people':
        raise ValueError('invalid primary role')
    if any(contracts[r].kind == 'occupational' for r in roles[1:]):
        raise ValueError('secondary occupational roles not supported')
    if p['identity']['species'] not in species or individual_errors(p, contracts, species):
        raise ValueError('ineligible identity: ' + p['id'])
    if any(set(contracts[r].requires) - features for r in roles) or set(p['identity']['placement']['requires']) - features:
        raise ValueError('unsupported world feature')
    if not (adult(p, species) or household_minor(p, species)):
        raise ValueError('unsupported maturity')


def _approved_pairs(records, approved, reviews, contracts, species):
    result = {}
    for r in records:
        rid, members = r['role'], r['members']
        if (len(members) != 2 or not r.get('author') or r['author'] == r.get('reviewer')
                or not valid_pair(rid, *members, approved, reviews, contracts, species, r)
                or not _compatible(contracts[rid], *(approved[m] for m in members), species)):
            raise ValueError('invalid independent pair review')
        key = (rid, *sorted(members))
        if key in result:
            raise ValueError('duplicate pair review')
        result[key] = r
    expected = {(rid, cid) for cid, p in approved.items() for rid in p['identity']['roles']
                if contracts[rid].unit == 'pairs'}
    actual = [(rid, cid) for rid, a, b in result for cid in (a, b)]
    if len(actual) != len(set(actual)) or set(actual) != expected:
        raise ValueError('approved pair ledger incomplete or duplicate membership')
    return result


def reserve_linked(store, unit, profiles, obligations, pairs, contracts, approved, reviews,
                   pair_reviews, species, features, *, max_profiles=None, before_commit=None):
    """Reserve explicitly assigned primary roles, overlays and pairs in one transaction.

    All pairs link two new identities within this unit. Approved population input
    must be a fresh snapshot from a caller holding the production authoring lock.
    Checks residual capacity lower bounds, not global cross-role feasibility.
    """
    if not unit or not profiles or set(profiles) != set(obligations) or (max_profiles is not None and not 1 <= max_profiles):
        raise ValueError('invalid linked unit')
    store.db.execute('BEGIN IMMEDIATE')
    try:
        _init(store)
        if store.db.execute('SELECT 1 FROM reservations WHERE unit=?', (unit,)).fetchone():
            raise ValueError('unit already reserved')
        if store.db.execute("SELECT 1 FROM reservations WHERE pair_id IS NOT NULL AND status='open'").fetchone():
            raise ValueError('legacy pair reservation needs reconciliation')
        if set(approved_profiles(approved, reviews, contracts, species)) != set(approved):
            raise ValueError('invalid approved population')
        require_relationships(approved, species)
        require_relationships(profiles, species)
        done = {r[0] for r in store.db.execute("SELECT identity FROM reservations WHERE status='done'")}
        if not done <= set(approved):
            raise ValueError('approved population snapshot is stale')
        if max_profiles is not None and store.db.execute('SELECT COUNT(*) FROM reservations').fetchone()[0] + len(profiles) > max_profiles:
            raise ValueError('batch capacity exhausted')
        open_units = list(_open(store))
        names = {normalize(p['identity']['full_name']) for p in approved.values()}
        preferred = {(p['identity']['roles'][0], normalize(p['identity']['preferred_name'])) for p in approved.values()}
        people, primary, expected_pairs = {}, [], set()
        for cid, p in sorted(profiles.items()):
            _check_roles(p, contracts, species, features)
            i = p['identity']; roles = i['roles']; name = normalize(i['full_name']); pref = normalize(i['preferred_name'])
            if cid != p['id'] or cid in approved or not name or not pref or name in names or (roles[0], pref) in preferred:
                raise ValueError('identity or name collision')
            names.add(name); preferred.add((roles[0], pref))
            individual = {r for r in roles if contracts[r].unit == 'people'}
            if set(obligations[cid]) != individual:
                raise ValueError('obligations must exactly cover individual roles')
            rows = {}
            for rid in sorted(individual):
                c = contracts[rid]; item = obligations[cid][rid]; quota = {q.id: q for q in c.quotas}
                qids = item.get('quota_ids', [])
                if len(qids) != len(set(qids)) or any(q not in quota or not quota[q].eligible(p, species) for q in qids):
                    raise ValueError('ineligible quota commitment: ' + rid)
                rows[rid] = {'identity': cid, 'role': rid, 'full_name': name, 'preferred_name': pref,
                             'contract_hash': c.source_digest, 'quota_ids': sorted(qids),
                             'motif_index': _motif(c, item.get('motif_index')),
                             'required_evidence': sorted({t for q in qids for t in quota[q].tokens})}
                status = ((p.get('relationships') or {}).get('availability') or {}).get('status')
                if isinstance(status, str):
                    rows[rid]['availability_status'] = status
            primary.append(rows[roles[0]])
            people[cid] = {'roles': roles, 'contracts': {r: contracts[r].source_digest for r in roles}, 'rows': rows}
            expected_pairs.update((r, cid) for r in roles if contracts[r].unit == 'pairs')
        pair_rows, used = [], set()
        for pair in pairs:
            rid = pair['role']; c = contracts[rid]; members = sorted(pair['members'])
            if c.unit != 'pairs' or not c.reviewed or c.quotas or len(members) != 2 or any(m not in profiles for m in members):
                raise ValueError('unsupported pair reservation')
            if not _compatible(c, *(profiles[m] for m in members), species):
                raise ValueError('nonreciprocal or incompatible pair')
            tags = {(rid, m) for m in members}
            if tags & used or not tags <= expected_pairs:
                raise ValueError('duplicate or unassigned pair membership')
            used.update(tags)
            pair_rows.append({'role': rid, 'members': members, 'contract_hash': c.source_digest,
                              'motif_index': _motif(c, pair.get('motif_index')),
                              'adult': adult(profiles[members[0]], species)})
        if used != expected_pairs:
            raise ValueError('unpaired relationship role')
        # Primary roles already have reservations in the existing shared table.
        # Overlay commitments live in the linked payload and cannot be booked by the legacy planner.
        for rid in {r for item in people.values() for r in item['rows']}:
            c = contracts[rid]
            pending = store.pending(rid) if c.kind == 'occupational' else [v['rows'][rid] for snap in open_units for v in snap['people'].values() if rid in v['rows']]
            proposed = [v['rows'][rid] for v in people.values() if rid in v['rows']]
            remaining, deficits = quota_state(c, approved, reviews, pending + proposed, species)
            reps = {cid: set(reviews[cid].get('role_evidence', {}).get(rid, {}).get('motif_indices', [])) for cid, p in approved.items() if rid in p['identity']['roles']}
            reps.update((r['identity'], {r['motif_index']} if r['motif_index'] is not None else set()) for r in pending + proposed)
            missing = missing_motif_slots(c.motif_minimums or (1,) * len(c.motifs), reps)
            if max((len(missing), *deficits.values())) > remaining:
                raise ValueError('residual role obligations exceed capacity: ' + rid)
        existing_pairs = _approved_pairs(pair_reviews, approved, reviews, contracts, species)
        for rid in {r['role'] for r in pair_rows}:
            c = contracts[rid]; previous = [r for r in existing_pairs.values() if r['role'] == rid]
            pending = [r for snap in open_units for r in snap['pairs'] if r['role'] == rid]
            proposed = [r for r in pair_rows if r['role'] == rid]
            if any(r['contract_hash'] != c.source_digest for r in pending):
                raise ValueError('stale pair reservation')
            combined = previous + pending + proposed
            all_members = [m for r in combined for m in r['members']]
            if len(set(all_members)) != len(all_members) or len(combined) > c.quantity:
                raise ValueError('pair membership or capacity exhausted')
            if c.age_policy == 'twins':
                grown = sum(adult(approved[r['members'][0]], species) for r in previous) + sum(r['adult'] for r in pending + proposed)
                if grown > 3 or len(combined) - grown > 3:
                    raise ValueError('twin age cohort capacity exhausted')
            reps = {tuple(r['members']): set(r.get('motif_indices', [])) for r in previous}
            reps.update((tuple(r['members']), {r['motif_index']} if r['motif_index'] is not None else set()) for r in pending + proposed)
            if len(missing_motif_slots(c.motif_minimums or (1,) * len(c.motifs), reps)) > c.quantity - len(combined):
                raise ValueError('residual pair motif obligations exceed capacity')
        counts = Counter(r for p in approved.values() for r in p['identity']['roles'])
        store.reserve(unit, primary, contracts, counts, _inside_transaction=True)
        snapshot = {'people': people, 'pairs': pair_rows}
        store.db.execute('INSERT INTO linked_units VALUES (?,?)', (unit, json.dumps(snapshot, sort_keys=True)))
        if before_commit is not None:
            before_commit(store)
        store.db.execute('COMMIT')
        return snapshot
    except BaseException:
        store.db.execute('ROLLBACK')
        raise


def close_linked(store, unit, profiles, reviews, pair_reviews, contracts, species, features, *, before_commit=None):
    """Check exact reservations and independent evidence; transition the unit atomically."""
    store.db.execute('BEGIN IMMEDIATE')
    try:
        _init(store)
        found = store.db.execute('SELECT payload FROM linked_units WHERE unit=?', (unit,)).fetchone()
        if not found:
            raise ValueError('unknown linked unit')
        snap = json.loads(found[0]); ids = set(snap['people'])
        states = list(store.db.execute('SELECT identity,status FROM reservations WHERE unit=?', (unit,)))
        if set(profiles) != ids or set(states) != {(cid, 'open') for cid in ids}:
            raise ValueError('incomplete or already closed linked unit')
        require_relationships(profiles, species)
        for p in profiles.values():
            errors = people_relationship_errors(p, profiles, contracts, species)
            if errors:
                raise ValueError('; '.join(errors))
        if set(approved_profiles(profiles, reviews, contracts, species)) != ids:
            raise ValueError('missing current independent character approvals')
        for cid, p in profiles.items():
            _check_roles(p, contracts, species, features)
            item = snap['people'][cid]; i = p['identity']
            if i['roles'] != item['roles'] or item['contracts'] != {r: contracts[r].source_digest for r in i['roles']}:
                raise ValueError('reserved roles or revisions changed')
            for rid, row in item['rows'].items():
                if normalize(i['full_name']) != row['full_name'] or normalize(i['preferred_name']) != row['preferred_name']:
                    raise ValueError('reserved identity changed')
                q = {q.id: q for q in contracts[rid].quotas}
                if any(k not in q or not q[k].matches(p, reviews[cid], species) for k in row['quota_ids']):
                    raise ValueError('reserved quota evidence missing')
                if row['motif_index'] is not None and row['motif_index'] not in reviews[cid].get('role_evidence', {}).get(rid, {}).get('motif_indices', []):
                    raise ValueError('reserved motif evidence missing')
                if row.get('availability_status') is not None and \
                        ((p.get('relationships') or {}).get('availability') or {}).get('status') != row['availability_status']:
                    raise ValueError('reserved availability status changed')
        actual = _approved_pairs(pair_reviews, profiles, reviews, contracts, species)
        expected = {(r['role'], *r['members']): r for r in snap['pairs']}
        if set(actual) != set(expected):
            raise ValueError('pair review does not match reservation')
        for key, row in expected.items():
            c = contracts[row['role']]
            a, b = (profiles[m] for m in row['members'])
            if row['contract_hash'] != c.source_digest or not _compatible(c, a, b, species) or row['adult'] != adult(a, species):
                raise ValueError('reserved pair classification changed')
            if row['motif_index'] is not None and row['motif_index'] not in actual[key].get('motif_indices', []):
                raise ValueError('reserved pair motif evidence missing')
        store.db.execute("UPDATE reservations SET status='done' WHERE unit=? AND status='open'", (unit,))
        if before_commit is not None:
            before_commit(store)
        store.db.execute('COMMIT')
    except BaseException:
        store.db.execute('ROLLBACK')
        raise
