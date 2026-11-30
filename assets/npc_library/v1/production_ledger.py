"""World binding, unit closure and staged completion in the reservation ledger (roster/reservations.sqlite3).

The ledger, not the character file, says what counts: a profile counts toward coverage only once its unit
is closed here, bound to the library's world_id, with the contract revision it was reserved against still
current (NPC-01, NPC-02). Stages are recorded per identity; the character schema is unchanged.
"""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

STAGES = ("profile_complete", "household_relationships_complete", "mechanical_validation_passed",
          "character_review_passed", "image_prompts_complete", "primary_portrait_approved",
          "derivatives_approved", "production_ready")
AUTHORING_STAGES = STAGES[:4]          # authoring finishes here, without images
VISUAL_STAGES = STAGES[4:7]


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def init(store):
    db = store.db
    db.execute("""CREATE TABLE IF NOT EXISTS unit_bindings (
        unit TEXT PRIMARY KEY, world_id TEXT NOT NULL, policy_sha256 TEXT NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('batch','linked')), reserved_at TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS unit_closures (
        unit TEXT PRIMARY KEY, closed_at TEXT NOT NULL, closed_by TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS stage_records (
        identity TEXT NOT NULL, stage TEXT NOT NULL, recorded_at TEXT NOT NULL,
        PRIMARY KEY(identity, stage))""")
    db.execute('CREATE TABLE IF NOT EXISTS linked_units (unit TEXT PRIMARY KEY, payload TEXT NOT NULL)')


def check_bindings(store, world_id, policy_hash):
    """Every reserved unit must be world-bound; open units must be bound to this exact policy."""
    init(store)
    units = {u for (u,) in store.db.execute("SELECT DISTINCT unit FROM reservations")}
    bound = {u: (w, h) for u, w, h in store.db.execute("SELECT unit, world_id, policy_sha256 FROM unit_bindings")}
    if units - set(bound):
        raise ValueError("existing reservations lack verified world binding; reconcile: " + ", ".join(sorted(units - set(bound))))
    open_units = {u for (u,) in store.db.execute("SELECT DISTINCT unit FROM reservations WHERE status='open'")}
    for u in sorted(open_units):
        if bound[u] != (world_id, policy_hash):
            raise ValueError("open unit bound to another world or a stale world policy: " + u)


def bind(store, unit, world_id, policy_hash, kind):
    init(store)
    store.db.execute("INSERT INTO unit_bindings VALUES (?,?,?,?,?)", (unit, world_id, policy_hash, kind, now()))


def unit_rows(store, unit):
    """The batch reservation rows of one open unit, in the shape verify_unit_rows reads."""
    store.db.execute("CREATE TABLE IF NOT EXISTS reservation_availability (identity TEXT PRIMARY KEY, status TEXT NOT NULL)")
    rows = store.db.execute("""SELECT r.identity, r.full_name, r.preferred_name, r.role, r.status,
                               d.contract_hash, d.quota_ids, d.required_evidence, m.motif_index, a.status
                               FROM reservations r LEFT JOIN reservation_details d ON r.identity=d.identity
                               LEFT JOIN reservation_motifs m ON r.identity=m.identity
                               LEFT JOIN reservation_availability a ON r.identity=a.identity
                               WHERE r.unit=? ORDER BY r.identity""", (unit,))
    return [{"identity": i, "full_name": n, "preferred_name": p, "role": r, "status": s,
             "contract_hash": h, "quota_ids": json.loads(q) if q else [],
             "required_evidence": json.loads(e) if e else [], "motif_index": m, "availability_status": av}
            for i, n, p, r, s, h, q, e, m, av in rows]


def binding(store, unit):
    init(store)
    row = store.db.execute("SELECT world_id, policy_sha256, kind FROM unit_bindings WHERE unit=?", (unit,)).fetchone()
    if not row:
        raise ValueError("unit is not reserved with a world binding: " + unit)
    return {"world_id": row[0], "policy_sha256": row[1], "kind": row[2]}


def mark_closed(store, unit, closed_by, stages):
    """Inside the closing transaction: record the closure and each identity's reached stages."""
    stamp = now()
    store.db.execute("INSERT INTO unit_closures VALUES (?,?,?)", (unit, stamp, closed_by))
    for identity, reached in sorted(stages.items()):
        for stage in reached:
            if stage not in STAGES:
                raise ValueError("unknown stage: " + stage)
            store.db.execute("INSERT OR REPLACE INTO stage_records VALUES (?,?,?)", (identity, stage, stamp))


def record_stages(store, stages):
    init(store)
    stamp = now()
    store.db.execute("BEGIN IMMEDIATE")
    try:
        for identity, reached in sorted(stages.items()):
            store.db.execute("DELETE FROM stage_records WHERE identity=?", (identity,))
            for stage in reached:
                store.db.execute("INSERT INTO stage_records VALUES (?,?,?)", (identity, stage, stamp))
        store.db.execute("COMMIT")
    except BaseException:
        store.db.execute("ROLLBACK")
        raise


def closed_ledger(path):
    """identity -> {unit, world_id, contracts: {role: hash}, stages} for identities in closed units. Read-only."""
    path = Path(path)
    if not path.exists():
        return {}
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        tables = {t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not {"reservations", "unit_bindings", "unit_closures"} <= tables:
            return {}
        out = {}
        for identity, unit, role, world, h in con.execute(
                """SELECT r.identity, r.unit, r.role, b.world_id, d.contract_hash FROM reservations r
                   JOIN unit_bindings b ON r.unit=b.unit JOIN unit_closures c ON r.unit=c.unit
                   LEFT JOIN reservation_details d ON r.identity=d.identity WHERE r.status='done'"""):
            out[identity] = {"unit": unit, "world_id": world, "contracts": {role: h}, "stages": set()}
        if "linked_units" in tables:
            for unit, payload in con.execute("SELECT unit, payload FROM linked_units"):
                for cid, item in json.loads(payload)["people"].items():
                    if cid in out and out[cid]["unit"] == unit:
                        out[cid]["contracts"] = dict(item["contracts"])
        if "stage_records" in tables:
            for identity, stage in con.execute("SELECT identity, stage FROM stage_records"):
                if identity in out:
                    out[identity]["stages"].add(stage)
        return out


def counted(profiles, ledger, contracts, world_id):
    """Profiles that may count: in a closed unit bound to this world, every role's reserved contract
    revision still current. An authored or approved file outside a closed unit never counts."""
    if not world_id:
        return {}
    out = {}
    for cid, p in profiles.items():
        entry = ledger.get(cid)
        try:
            roles = p["identity"]["roles"]
        except (KeyError, TypeError):
            continue
        if (entry and entry["world_id"] == world_id
                and all(rid in contracts and entry["contracts"].get(rid, contracts[rid].source_digest) == contracts[rid].source_digest
                        for rid in roles)
                and roles[0] in entry["contracts"]):
            out[cid] = p
    return out


def reached_stages(checks):
    """Stages are sequential: a stage is reached only when it and every earlier stage pass."""
    out = []
    for stage in STAGES:
        if not checks.get(stage):
            break
        out.append(stage)
    return out


RENAME_TABLES = ("reservation_details", "reservation_motifs", "reservation_availability", "stage_records")


def _rename_payload(value, old, new, old_name, new_name, new_preferred):
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            key = new if k == old else k
            if k == "full_name" and isinstance(v, str) and " ".join(v.casefold().split()) == old_name:
                out[key] = new_name
            elif k == "preferred_name" and isinstance(v, str) and value.get("full_name") is not None \
                    and " ".join(str(value["full_name"]).casefold().split()) == old_name:
                out[key] = new_preferred
            else:
                out[key] = _rename_payload(v, old, new, old_name, new_name, new_preferred)
        return out
    if isinstance(value, list):
        return [_rename_payload(v, old, new, old_name, new_name, new_preferred) for v in value]
    return new if value == old else value


def rename_identity(store, unit, old, new, full_name, preferred_name, renamed_by, normalize):
    """Rename one reserved identity of an OPEN unit in a single transaction: the reservation row, its details,
    motif, availability and stage rows, and any linked-unit payload. Records an audit row in reservation_renames.
    Library and naming checks are the caller's; this refuses only on ledger state."""
    init(store)
    store.db.execute("""CREATE TABLE IF NOT EXISTS reservation_renames (
        unit TEXT NOT NULL, old_identity TEXT NOT NULL, new_identity TEXT NOT NULL,
        old_full_name TEXT NOT NULL, new_full_name TEXT NOT NULL,
        renamed_by TEXT NOT NULL, renamed_at TEXT NOT NULL)""")
    name, preferred = normalize(full_name), normalize(preferred_name)
    if not new or not name or not preferred or new == old:
        raise ValueError("new identity, name and preferred name must be non-empty and differ from the old identity")
    store.db.execute("BEGIN IMMEDIATE")
    try:
        row = store.db.execute("SELECT unit, status, role, full_name, preferred_name FROM reservations WHERE identity=?",
                               (old,)).fetchone()
        if not row or row[0] != unit:
            raise ValueError(f"{old} is not reserved in unit {unit}")
        if row[1] != "open" or store.db.execute("SELECT 1 FROM unit_closures WHERE unit=?", (unit,)).fetchone():
            raise ValueError("unit is closed: " + unit)
        role, old_name = row[2], row[3]
        if store.db.execute("SELECT 1 FROM reservations WHERE identity=?", (new,)).fetchone():
            raise ValueError("new identity already reserved: " + new)
        if store.db.execute("SELECT 1 FROM reservations WHERE full_name=? AND identity<>?", (name, old)).fetchone():
            raise ValueError("name already reserved: " + name)
        if store.db.execute("SELECT 1 FROM reservations WHERE role=? AND preferred_name=? AND identity<>?",
                            (role, preferred, old)).fetchone():
            raise ValueError(f"preferred name already reserved for {role}: {preferred}")
        for t in RENAME_TABLES:
            if store.db.execute(f"SELECT 1 FROM {t} WHERE identity=?", (new,)).fetchone():
                raise ValueError(f"new identity already has {t} rows: {new}")
        store.db.execute("UPDATE reservations SET identity=?, full_name=?, preferred_name=? WHERE identity=?",
                         (new, name, preferred, old))
        for t in RENAME_TABLES:
            store.db.execute(f"UPDATE {t} SET identity=? WHERE identity=?", (new, old))
        for lunit, payload in list(store.db.execute("SELECT unit, payload FROM linked_units WHERE unit=?", (unit,))):
            snap = _rename_payload(json.loads(payload), old, new, old_name, name, preferred)
            store.db.execute("UPDATE linked_units SET payload=? WHERE unit=?", (json.dumps(snap, sort_keys=True), lunit))
        store.db.execute("INSERT INTO reservation_renames VALUES (?,?,?,?,?,?,?)",
                         (unit, old, new, old_name, name, renamed_by, now()))
        store.db.execute("COMMIT")
    except BaseException:
        store.db.execute("ROLLBACK")
        raise


def change_motif(store, unit, identity, new_index, motif_count, minimum, approved_holders, reason, changed_by):
    """Move one reserved identity of an OPEN unit to another motif of its role in a single transaction, with an
    audit row in reservation_motif_changes. Refuses an out-of-range or unchanged index, a closed unit, and a motif
    already covered: `approved_holders` (independently approved profiles whose review verifies the motif, counted by
    the caller; closed reservations are counted there) plus other open reservations of the role holding it reach
    `minimum`. Returns the old index."""
    init(store)
    store.db.execute("""CREATE TABLE IF NOT EXISTS reservation_motif_changes (
        unit TEXT NOT NULL, identity TEXT NOT NULL, old_motif_index INTEGER, new_motif_index INTEGER NOT NULL,
        reason TEXT NOT NULL, changed_by TEXT NOT NULL, changed_at TEXT NOT NULL)""")
    if type(new_index) is not int or not 0 <= new_index < motif_count:
        raise ValueError(f"motif index {new_index} is not one of the role's {motif_count} motifs")
    if not reason or len(reason.split()) < 3:
        raise ValueError("a reason (the ruling, in a sentence) is required")
    store.db.execute("BEGIN IMMEDIATE")
    try:
        row = store.db.execute("SELECT unit, status, role FROM reservations WHERE identity=?", (identity,)).fetchone()
        if not row or row[0] != unit:
            raise ValueError(f"{identity} is not reserved in unit {unit}")
        if row[1] != "open" or store.db.execute("SELECT 1 FROM unit_closures WHERE unit=?", (unit,)).fetchone():
            raise ValueError("unit is closed: " + unit)
        old = store.db.execute("SELECT motif_index FROM reservation_motifs WHERE identity=?", (identity,)).fetchone()
        old = old[0] if old else None
        if old == new_index:
            raise ValueError(f"{identity} is already reserved on motif {new_index}")
        reserved = store.db.execute("""SELECT COUNT(*) FROM reservations r JOIN reservation_motifs m USING(identity)
                                       WHERE r.role=? AND m.motif_index=? AND r.identity<>? AND r.status='open'""",
                                    (row[2], new_index, identity)).fetchone()[0]
        if reserved + approved_holders >= minimum:
            raise ValueError(f"motif {new_index} of {row[2]} is already covered ({approved_holders} approved, "
                             f"{reserved} reserved; minimum {minimum})")
        if old is None:
            store.db.execute("INSERT INTO reservation_motifs VALUES (?,?)", (identity, new_index))
        else:
            store.db.execute("UPDATE reservation_motifs SET motif_index=? WHERE identity=?", (new_index, identity))
        store.db.execute("INSERT INTO reservation_motif_changes VALUES (?,?,?,?,?,?,?)",
                         (unit, identity, old, new_index, reason, changed_by, now()))
        store.db.execute("COMMIT")
    except BaseException:
        store.db.execute("ROLLBACK")
        raise
    return old
