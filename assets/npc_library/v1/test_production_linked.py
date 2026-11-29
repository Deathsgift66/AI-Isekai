import concurrent.futures
import multiprocessing
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from production_contracts import Contract, Predicate, Quota, ReservationStore, digest
from production_linked import reserve_linked, close_linked
from production_contracts import RUBRIC as _RUBRIC
RUBRIC_PASS = {"scores": dict(_RUBRIC), "score_total": sum(_RUBRIC.values())}

SPECIES = {'human': {'lifespan': {'adult_at': 18}}}
CONTRACTS = {
    'job': Contract('job', 'occupational', 40, 'people', (), ('job',), 'j', reviewed=True, age_policy='adult'),
    'overlay': Contract('overlay', 'archetype', 4, 'people', ('guild',), ('overlay',), 'o',
                        quotas=(Quota('experienced', 2, (Predicate('identity.age', 'gte', 25),), 'experience'),), reviewed=True),
    'pair': Contract('pair', 'relationship', 2, 'pairs', (), ('pair',), 'p', reviewed=True,
                     relationship_types=(('spouse', 'spouse'),), age_policy='adult'),
}


def fixture(prefix):
    ids = [prefix + 'a', prefix + 'b']
    profiles = {cid: {'id': cid, 'status': 'complete', 'rating': 'PG', 'identity': {'roles': ['job', 'overlay', 'pair'],
                 'full_name': cid + ' Vale', 'preferred_name': cid, 'species': 'human', 'age': 30,
                 'life_stage': 'adult', 'placement': {'requires': ['guild']}}, 'appearance': {'apparent_age': 30},
                 'relationships': {'family': [{'id': other, 'relation': 'spouse'}], 'others': []}}
                for cid, other in (ids, ids[::-1])}
    obligations = {cid: {'job': {'motif_index': 0}, 'overlay': {'motif_index': 0, 'quota_ids': ['experienced']}} for cid in ids}
    pairs = [{'role': 'pair', 'members': ids, 'motif_index': 0}]
    return profiles, obligations, pairs


def approvals(profiles, contracts=CONTRACTS):
    reviews = {cid: {'character_id': cid, 'status': 'approved', **RUBRIC_PASS, 'author': 'author', 'reviewer': 'reviewer',
                     'timestamp': 'synthetic', 'content_hash': digest(p), 'contracts': {r: contracts[r].source_digest for r in p['identity']['roles']},
                     'findings': [], 'evidence': ['experience'], 'role_evidence': {r: {'motif_indices': [0]} for r in p['identity']['roles']}}
               for cid, p in profiles.items()}
    pair_reviews = [{'role': 'pair', 'members': sorted(profiles), 'status': 'approved', 'author': 'author', 'reviewer': 'reviewer',
                     'timestamp': 'synthetic', 'contract_hash': contracts['pair'].source_digest, 'relationship_evidence': 'reciprocal spouse',
                     'content_hashes': {cid: digest(p) for cid, p in profiles.items()}, 'motif_indices': [0]}]
    return reviews, pair_reviews


def process_author(path, n, barrier, results):
    store = ReservationStore(path)
    try:
        p, o, r = fixture(str(n))
        barrier.wait(timeout=20)
        try:
            reserve_linked(store, str(n), p, o, r, CONTRACTS, {}, {}, [], SPECIES, {'guild'})
            results.put('reserved')
        except ValueError:
            results.put('rejected')
    finally:
        store.close()


class LinkedTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'test.sqlite'
        self.store = ReservationStore(self.path)
        self.addCleanup(self.store.close)

    def reserve(self, prefix='x', contracts=CONTRACTS, features=frozenset({'guild'}), **kw):
        p, o, r = fixture(prefix)
        return reserve_linked(self.store, prefix, p, o, r, contracts, {}, {}, [], SPECIES, features, **kw)

    def count(self):
        return self.store.db.execute('SELECT COUNT(*) FROM reservations').fetchone()[0]

    def test_exact_atomic_closure(self):
        snap = self.reserve()
        p, _, _ = fixture('x'); reviews, pairs = approvals(p)
        self.assertEqual(set(snap['people']), set(p))
        self.assertEqual(len(snap['pairs']), 1)
        self.assertEqual(self.count(), 2)
        close_linked(self.store, 'x', p, reviews, pairs, CONTRACTS, SPECIES, {'guild'})
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM reservations WHERE status='done'").fetchone()[0], 2)
        with self.assertRaisesRegex(ValueError, 'stale'):
            self.reserve('y')

    def test_closed_pair_cannot_disappear_from_capacity(self):
        self.reserve(); p, _, _ = fixture('x'); reviews, pairs = approvals(p)
        close_linked(self.store, 'x', p, reviews, pairs, CONTRACTS, SPECIES, {'guild'})
        next_p, o, r = fixture('y')
        with self.assertRaisesRegex(ValueError, 'pair ledger'):
            reserve_linked(self.store, 'y', next_p, o, r, CONTRACTS, p, reviews, [], SPECIES, {'guild'})
        self.assertEqual(self.count(), 2)
        reserve_linked(self.store, 'y', next_p, o, r, CONTRACTS, p, reviews, pairs, SPECIES, {'guild'})
        self.assertEqual(self.count(), 4)

    def test_nonreciprocal_pair_rolls_back(self):
        p, o, r = fixture('x'); p['xa']['relationships']['family'] = []
        with self.assertRaisesRegex(ValueError, 'nonreciprocal'):
            reserve_linked(self.store, 'x', p, o, r, CONTRACTS, {}, {}, [], SPECIES, {'guild'})
        self.assertEqual(self.count(), 0)

    def test_missing_pair_or_feature_rejected(self):
        p, o, _ = fixture('x')
        with self.assertRaisesRegex(ValueError, 'unpaired'):
            reserve_linked(self.store, 'x', p, o, [], CONTRACTS, {}, {}, [], SPECIES, {'guild'})
        with self.assertRaisesRegex(ValueError, 'feature'):
            self.reserve(features=set())
        self.assertEqual(self.count(), 0)

    def test_capacity_and_motif_lower_bound(self):
        self.reserve('x'); self.reserve('y')
        with self.assertRaises(ValueError): self.reserve('z')
        self.assertEqual(self.count(), 4)
        c = {**CONTRACTS, 'job': replace(CONTRACTS['job'], quantity=2, motifs=('one','two'))}
        p, o, r = fixture('q')
        with self.assertRaises(ValueError):
            reserve_linked(self.store, 'q', p, o, r, c, {}, {}, [], SPECIES, {'guild'})
        self.assertEqual(self.count(), 4)

    def test_review_and_motif_rollback(self):
        self.reserve(); p, _, _ = fixture('x'); reviews, pairs = approvals(p)
        pairs[0]['author'] = 'reviewer'
        with self.assertRaisesRegex(ValueError, 'independent pair'):
            close_linked(self.store, 'x', p, reviews, pairs, CONTRACTS, SPECIES, {'guild'})
        reviews, pairs = approvals(p); reviews['xa']['evidence'] = []
        with self.assertRaisesRegex(ValueError, 'quota'):
            close_linked(self.store, 'x', p, reviews, pairs, CONTRACTS, SPECIES, {'guild'})
        reviews, pairs = approvals(p); pairs[0]['motif_indices'] = []
        with self.assertRaisesRegex(ValueError, 'pair motif'):
            close_linked(self.store, 'x', p, reviews, pairs, CONTRACTS, SPECIES, {'guild'})
        self.assertEqual(self.store.db.execute("SELECT COUNT(*) FROM reservations WHERE status='open'").fetchone()[0], 2)

    def test_concurrent_capacity(self):
        barrier = threading.Barrier(16)
        def worker(n):
            store = ReservationStore(self.path)
            try:
                p, o, r = fixture(str(n))
                barrier.wait(timeout=15)
                try:
                    reserve_linked(store, str(n), p, o, r, CONTRACTS, {}, {}, [], SPECIES, {'guild'})
                    return True
                except ValueError:
                    return False
            finally: store.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=16) as pool:
            results = list(pool.map(worker, range(16)))
        self.assertEqual(sum(results), 2)
        self.assertEqual(self.count(), 4)
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM linked_units').fetchone()[0], 2)

    def test_concurrent_independent_processes(self):
        ctx = multiprocessing.get_context('spawn')
        barrier = ctx.Barrier(8)
        results = ctx.Queue()
        workers = [ctx.Process(target=process_author, args=(self.path, n, barrier, results)) for n in range(8)]
        try:
            for worker in workers: worker.start()
            outcomes = [results.get(timeout=30) for _ in workers]
            for worker in workers:
                worker.join(timeout=10)
                self.assertEqual(worker.exitcode, 0)
            self.assertEqual(outcomes.count('reserved'), 2)
            self.assertEqual(outcomes.count('rejected'), 6)
            self.assertEqual(self.count(), 4)
        finally:
            for worker in workers:
                if worker.pid is not None:
                    if worker.is_alive(): worker.terminate()
                    worker.join()
                    worker.close()
            results.close()
            results.join_thread()

    def test_concurrent_identity_collision(self):
        barrier = threading.Barrier(8)
        def worker(n):
            store = ReservationStore(self.path)
            try:
                p, o, r = fixture('shared')
                barrier.wait(timeout=15)
                try:
                    reserve_linked(store, str(n), p, o, r, CONTRACTS, {}, {}, [], SPECIES, {'guild'})
                    return True
                except (ValueError, __import__('sqlite3').IntegrityError):
                    return False
            finally: store.close()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(worker, range(8)))
        self.assertEqual(sum(results), 1)
        self.assertEqual(self.count(), 2)


if __name__ == '__main__': unittest.main()
