"""Production CLI preview adapter; no production reservations are written."""
import sqlite3
from contextlib import closing
from pathlib import Path
from production_contracts import ReservationStore
from production_linked import reserve_linked
from production_world import load_world_policy, validate_world_profiles


def preview_linked(db, repo, world_manifest, unit, profiles, obligations, pairs,
                   contracts, approved, reviews, pair_reviews):
    """Run the actual linked reservation transaction against a disposable snapshot."""
    species, features = load_world_policy(repo, world_manifest)
    validate_world_profiles(profiles.values(), contracts, species, features)
    validate_world_profiles(approved.values(), contracts, species, features)
    db = Path(db)
    store = ReservationStore(':memory:')
    try:
        if db.exists():
            with closing(sqlite3.connect(db.resolve().as_uri() + '?mode=ro', uri=True)) as source:
                source.backup(store.db)
        if store.db.execute('SELECT 1 FROM reservations LIMIT 1').fetchone():
            raise ValueError('existing reservations lack verified world binding; reconcile before preview')
        return reserve_linked(store, unit, profiles, obligations, pairs, contracts,
                              approved, reviews, pair_reviews, species, features)
    finally:
        store.close()
