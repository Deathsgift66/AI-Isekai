"""Approval ledger and deterministic quota planning for reviewed contracts."""
from collections import Counter
from pathlib import Path
import json
from production_contracts import (adult, individual_errors, review_current, digest, normalize, evidence_errors,
                                  people_relationship_errors)
from production_relationships import require_relationships
from production_romance import review_availability
from production_allocation import missing_motif_slots, overlapping_quota_allocation, joint_allocation, batch_allocation


def read_reviews(root):
    """One independent review per identity; malformed and duplicate records fail closed."""
    out = {}
    for path in sorted((Path(root) / "reviews" / "characters").glob("*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        cid = row["character_id"]
        if cid != path.stem or cid in out:
            raise ValueError("invalid or duplicate review identity: " + cid)
        out[cid] = row
    return out


def role_evidence_current(review, contract):
    """Explicit reviewer findings, never infer occupational competence from prose."""
    if not contract.source_standard:  # synthetic contracts only
        return True
    entry = review.get("role_evidence", {}).get(contract.id, {})
    return (entry.get("status") == "approved"
            and isinstance(entry.get("occupational_or_overlay_evidence"), str)
            and bool(entry["occupational_or_overlay_evidence"].strip())
            and isinstance(entry.get("source_standard_evidence"), str)
            and bool(entry["source_standard_evidence"].strip())
            and isinstance(entry.get("motif_indices"), list)
            and all(type(i) is int and 0 <= i < len(contract.motifs) for i in entry["motif_indices"]))


def approved_profiles(profiles, reviews, contracts, species=None):
    out = {}
    for cid, p in profiles.items():
        try:
            r = reviews.get(cid, {})
            roles = p["identity"]["roles"]
            if (p["id"] == cid and r.get("character_id") == cid
                    and all(contracts[rid].reviewed and role_evidence_current(r, contracts[rid]) for rid in roles)
                    and not individual_errors(p, contracts, species)
                    and review_current(p, r, contracts)
                    and review_availability(p, r, species)
                    and r.get("author") and r["author"] != r["reviewer"]
                    and isinstance(r.get("findings"), list)
                    and isinstance(r.get("evidence"), list)
                    and not evidence_errors(p, r)):
                out[cid] = p
        except (KeyError, TypeError, ValueError):
            continue
    return out


def quota_state(contract, approved, reviews, reserved, species):
    """Calculate remaining capacity and outstanding quota obligations."""
    if not contract.reviewed or contract.unit != "people":
        raise ValueError("contract not eligible for individual planning")
    if any(r.get("contract_hash", contract.source_digest) != contract.source_digest for r in reserved):
        raise ValueError("stale reservation contract revision")
    if set(approved) & {r["identity"] for r in reserved}:
        raise ValueError("identity simultaneously approved and reserved")
    people = [p for p in approved.values() if contract.id in p["identity"]["roles"]]
    remaining = contract.quantity - len(people) - len(reserved)
    if remaining < 0:
        raise ValueError("role capacity already exceeded")
    deficits = {}
    for quota in contract.quotas:
        met = sum((contract.age_policy != "adult" or adult(p, species)) and quota.matches(p, reviews[p["id"]], species) for p in people)
        pending = sum(quota.id in r.get("quota_ids", ()) for r in reserved)
        if quota.maximum is not None and met > quota.maximum:
            raise ValueError("quota maximum exceeded: %s has %d, cap %d" % (quota.id, met, quota.maximum))
        deficits[quota.id] = max(0, quota.minimum - met - pending)
    return remaining, deficits


def quota_plan(contract, approved, reviews, reserved, species):
    """Conservative preview without candidate data; actual planning uses overlap search."""
    remaining, deficits = quota_state(contract, approved, reviews, reserved, species)
    obligations = [qid for qid, n in deficits.items() for _ in range(n)]
    from production_feasibility import min_people
    joint = min_people(contract.quotas, deficits, contract.mandatory)
    if joint is None or joint > remaining:
        raise ValueError("quota obligations exceed remaining capacity jointly; review overlap or reservations")
    if len(obligations) > remaining:
        raise ValueError("quota obligations exceed remaining capacity; review overlap or reservations")
    return [{"role": contract.id, "quota_ids": [q]} for q in obligations] + [
        {"role": contract.id, "quota_ids": []} for _ in range(remaining - len(obligations))]


def plan_candidates(contract, approved, reviews, reserved, candidates, species, size):
    """Find feasible quota overlap before reserving the first batch.

    The pool must contain candidates sufficient to satisfy outstanding quotas.
    Names must be unique; ambiguous duplicate candidates must be corrected.
    """
    if type(size) is not int or size < 1:
        raise ValueError("size must be positive")
    remaining, deficits = quota_state(contract, approved, reviews, reserved, species)
    used = set(approved) | {r["identity"] for r in reserved}
    full_names = {normalize(p["identity"]["full_name"]) for p in approved.values()}
    full_names.update(normalize(r["full_name"]) for r in reserved if r.get("full_name"))
    preferred_names = {normalize(p["identity"]["preferred_name"]) for p in approved.values() if p["identity"]["roles"][0] == contract.id}
    preferred_names.update(normalize(r["preferred_name"]) for r in reserved if r.get("preferred_name") and r.get("role") == contract.id)
    eligible = {}
    pool_names, pool_preferred = set(), set()
    quotas = {q.id: q for q in contract.quotas}
    for p in sorted(candidates, key=lambda p: p["id"]):
        if p["id"] in used or p["identity"]["roles"] != [contract.id]:
            continue
        name = normalize(p["identity"]["full_name"])
        preferred = normalize(p["identity"]["preferred_name"])
        if not name or not preferred or name in full_names or preferred in preferred_names:
            continue
        if p["identity"].get("species") not in species:
            continue
        if individual_errors(p, {contract.id: contract}, species):
            continue
        if p["id"] in eligible or name in pool_names or preferred in pool_preferred:
            raise ValueError("duplicate candidate identity or normalized name")
        pool_names.add(name)
        pool_preferred.add(preferred)
        eligible[p["id"]] = p
    candidate_quotas = {
        cid: {q.id for q in contract.quotas if q.eligible(p, species)}
        for cid, p in eligible.items()
    }
    minimums = contract.motif_minimums or (1,) * len(contract.motifs)
    if minimums:
        existing = {cid: set(reviews[cid].get("role_evidence", {}).get(contract.id, {}).get("motif_indices", ()))
                    for cid, p in approved.items() if contract.id in p["identity"]["roles"]}
        for row in reserved:
            idx = row.get("motif_index")
            if idx is not None and (type(idx) is not int or not 0 <= idx < len(minimums)):
                raise ValueError("invalid reserved motif")
            existing[row["identity"]] = {idx} if idx is not None else set()
        candidate_motifs = {}
        for cid, p in eligible.items():
            indices = p.get("_planned_motif_indices", [])
            if not isinstance(indices, list) or any(type(i) is not int or not 0 <= i < len(minimums) for i in indices):
                raise ValueError("invalid planned motif indices: " + cid)
            candidate_motifs[cid] = set(indices)
    else:
        existing, candidate_motifs = {}, {}
    try:
        if minimums:
            allocation = joint_allocation(minimums, existing, deficits, candidate_motifs, candidate_quotas, remaining)
        else:
            allocation = [(cid, q, None) for cid, q in overlapping_quota_allocation(deficits, candidate_quotas, remaining)]
    except ValueError:
        # The pool cannot close every gap now (or the exact search ran out of budget): reserve a
        # batch as long as the capacity left afterwards still holds every remaining gap.
        from production_feasibility import min_people
        allocation = batch_allocation(minimums, existing, deficits, candidate_motifs, candidate_quotas,
                                      remaining, min(size, remaining),
                                      joint_need=lambda need: min_people(contract.quotas, need, contract.mandatory))
    chosen = {cid for cid, _, _ in allocation}
    allocation += [(cid, [], None) for cid in sorted(eligible) if cid not in chosen]
    target = min(size, remaining)
    if len(allocation) < target:
        raise ValueError("insufficient eligible candidates for requested batch")
    result = []
    for cid, quota_ids, motif_index in allocation[:target]:
        p = eligible[cid]
        result.append({"identity": cid, "role": contract.id,
                       "full_name": p["identity"]["full_name"],
                       "preferred_name": p["identity"]["preferred_name"],
                       "quota_ids": quota_ids,
                       "motif_index": motif_index,
                       "contract_hash": contract.source_digest,
                       "required_evidence": sorted({t for q in quota_ids for t in quotas[q].tokens})})
        status = (p.get("relationships") or {}).get("availability", {}) if isinstance(p.get("relationships"), dict) else {}
        status = status.get("status") if isinstance(status, dict) else None
        if isinstance(status, str):
            result[-1]["availability_status"] = status
    return result


def transactional_plan(store, unit, contract, approved, reviews, candidates, species, size, *, max_profiles=None, refresh=None):
    """Read existing reservations, allocate quotas, and persist all rows in one transaction.

    This is a single-role pilot path. Cross-role and pair planning remain blocked.
    """
    store.db.execute("BEGIN IMMEDIATE")
    try:
        if store.db.execute("SELECT 1 FROM reservations WHERE unit=?", (unit,)).fetchone():
            raise ValueError("unit already reserved")
        if refresh is not None:
            approved, reviews, candidates = refresh()
        require_relationships(approved, species)
        reserved = store.pending(contract.id)
        rows = plan_candidates(contract, approved, reviews, reserved, available_against_store(store, candidates), species, size)
        require_relationships({p['id']: p for p in candidates if p['id'] in {r['identity'] for r in rows}}, species)
        if max_profiles is not None and store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] + len(rows) > max_profiles:
            raise ValueError("pilot authorization capacity exhausted")
        if rows:
            counts = Counter(r for p in approved.values() for r in p["identity"]["roles"])
            store.reserve(unit, rows, {contract.id: contract}, counts, _inside_transaction=True)
        store.db.execute("COMMIT")
        return rows
    except BaseException:
        store.db.execute("ROLLBACK")
        raise


def verify_unit_rows(rows, profiles, reviews, contracts, species):
    """Validate actual profiles against the exact reservation, not just role counts."""
    require_relationships(profiles, species)
    approved = approved_profiles(profiles, reviews, contracts, species)
    if not rows or set(profiles) != {r["identity"] for r in rows} or set(approved) != set(profiles):
        raise ValueError("unit identities must exactly match approved reservations")
    for p in profiles.values():
        errors = people_relationship_errors(p, profiles, contracts, species)
        if errors:
            raise ValueError("; ".join(errors))
    for row in rows:
        p = approved[row["identity"]]
        i = p["identity"]
        c = contracts[row["role"]]
        if (c.source_digest != row["contract_hash"] or i["roles"] != [c.id]
                or normalize(i["full_name"]) != normalize(row["full_name"])
                or normalize(i["preferred_name"]) != normalize(row["preferred_name"])):
            raise ValueError("reservation identity or contract changed: " + p["id"])
        quotas = {q.id: q for q in c.quotas}
        for qid in row["quota_ids"]:
            if qid not in quotas or not quotas[qid].matches(p, reviews[p["id"]], species):
                raise ValueError("reserved quota not satisfied: " + p["id"])
        idx = row.get("motif_index")
        if idx is not None and idx not in reviews[p["id"]].get("role_evidence", {}).get(c.id, {}).get("motif_indices", ()):
            raise ValueError("reserved motif not verified: " + p["id"])
        if not set(row["required_evidence"]) <= set(reviews[p["id"]]["evidence"]):
            raise ValueError("missing reserved semantic evidence: " + p["id"])
        if row.get("availability_status") is not None and \
                (p.get("relationships", {}).get("availability") or {}).get("status") != row["availability_status"]:
            raise ValueError("reserved availability status changed: " + p["id"])
    return approved


def motif_deficits(contract, approved, reviews, pair_records=()):
    """Maximum distinct-representative matching for the reviewed motif inventory.

    For pair roles the unit is a verified pair; callers must supply only validated
    pair records. Conservative distinct representatives are required by this gate.
    """
    if contract.unit == "pairs":
        candidates = {}
        for row in pair_records:
            key = tuple(sorted(row["members"]))
            candidates.setdefault(key, set()).update(
                i for i in row.get("motif_indices", ()) if type(i) is int and 0 <= i < len(contract.motifs))
    else:
        candidates = {cid: set(reviews[cid].get("role_evidence", {}).get(contract.id, {}).get("motif_indices", ()))
                      for cid, p in approved.items() if contract.id in p["identity"]["roles"]}
    minimums = contract.motif_minimums or (1,) * len(contract.motifs)
    return missing_motif_slots(minimums, candidates)


def available_against_store(store, candidates):
    """Exclude identities and names already reserved anywhere in the library."""
    taken = list(store.db.execute("SELECT identity,full_name,role,preferred_name FROM reservations"))
    ids = {r[0] for r in taken}
    names = {r[1] for r in taken}
    preferred = {(r[2], r[3]) for r in taken}
    return [p for p in candidates if p["id"] not in ids
            and normalize(p["identity"]["full_name"]) not in names
            and (p["identity"]["roles"][0], normalize(p["identity"]["preferred_name"])) not in preferred]


def transactional_plan_batch(store, unit, requests, contracts, approved, reviews,
                             candidates, species, *, max_profiles=None, refresh=None, before_commit=None):
    """Reserve several primary occupations atomically; no overlays or pairs yet.

    Every requested role must have a disjoint candidate pool. Cross-role names
    cannot collide. Each role retains its full-cohort quota and motif checks.
    """
    if not requests or any(type(n) is not int or n < 1 for n in requests.values()):
        raise ValueError("invalid batch role counts")
    store.db.execute("BEGIN IMMEDIATE")
    try:
        if store.db.execute("SELECT 1 FROM reservations WHERE unit=?", (unit,)).fetchone():
            raise ValueError("unit already reserved")
        if refresh is not None:
            approved, reviews, candidates = refresh()
        require_relationships(approved, species)
        candidates = available_against_store(store, candidates)
        pools = {rid: [] for rid in requests}
        ids, names = set(), set()
        for p in candidates:
            roles = p["identity"]["roles"]
            if len(roles) != 1 or roles[0] not in pools:
                continue
            name = normalize(p["identity"]["full_name"])
            if p["id"] in ids or name in names:
                raise ValueError("candidate pools must have distinct identities and names")
            ids.add(p["id"])
            names.add(name)
            pools[roles[0]].append(p)
        rows = []
        for rid, count in sorted(requests.items()):
            c = contracts[rid]
            if not c.reviewed or c.kind != "occupational" or c.unit != "people":
                raise ValueError("role not approved for individual planning: " + rid)
            selected = plan_candidates(c, approved, reviews, store.pending(rid), pools[rid], species, count)
            if len(selected) != count:
                raise ValueError("batch role capacity exhausted: " + rid)
            rows.extend(selected)
        require_relationships({p['id']: p for p in candidates if p['id'] in {r['identity'] for r in rows}}, species)
        if max_profiles is not None and store.db.execute("SELECT COUNT(*) FROM reservations").fetchone()[0] + len(rows) > max_profiles:
            raise ValueError("batch capacity exhausted")
        counts = Counter(r for p in approved.values() for r in p["identity"]["roles"])
        store.reserve(unit, rows, contracts, counts, _inside_transaction=True)
        if before_commit is not None:
            before_commit(store)
        store.db.execute("COMMIT")
        return rows
    except BaseException:
        store.db.execute("ROLLBACK")
        raise
