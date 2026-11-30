"""Pure, deterministic allocation algorithms; no production I/O."""
from collections import defaultdict
from functools import lru_cache


def missing_motif_slots(minimums, candidates):
    """One distinct representative per slot; return repeated missing motif indices."""
    if any(type(n) is not int or n < 0 for n in minimums):
        raise ValueError("motif minimums must be integers >= 0 (0: motif not kept at launch, NPC-32)")
    slots = [(i, j) for i, n in enumerate(minimums) for j in range(n)]
    by_motif = {i: [key for key in sorted(candidates) if i in candidates[key]]
                for i in range(len(minimums))}
    assigned = {}

    def augment(slot, seen):
        for key in by_motif[slot[0]]:
            if key in seen:
                continue
            seen.add(key)
            if key not in assigned or augment(assigned[key], seen):
                assigned[key] = slot
                return True
        return False

    missing = []
    for slot in sorted(slots, key=lambda s: (len(by_motif[s[0]]), s)):
        if not augment(slot, set()):
            missing.append(slot[0])
    return sorted(missing)


def overlapping_quota_allocation(deficits, candidates, capacity, *, max_states=100000):
    """Find a smallest feasible set of distinct candidates covering all deficits.

    Candidates map unique identity IDs to quota IDs whose deterministic predicates
    they meet. Semantic evidence must still be verified at closure. Raises on
    infeasibility or search-budget exhaustion; never returns an incomplete solution.
    """
    if type(capacity) is not int or capacity < 0 or any(type(n) is not int or n < 0 for n in deficits.values()):
        raise ValueError("invalid quota capacity or deficit")
    keys = tuple(sorted(k for k, n in deficits.items() if n))
    if not keys:
        return []
    demand = tuple(deficits[k] for k in keys)
    groups = defaultdict(list)
    for cid, eligible in sorted(candidates.items()):
        mask = tuple(i for i, k in enumerate(keys) if k in eligible)
        if mask:
            groups[mask].append(cid)
    masks = tuple(sorted(groups, key=lambda m: (-len(m), m)))
    counts = tuple(len(groups[m]) for m in masks)
    visits = 0

    @lru_cache(None)
    def search(need, left, slots):
        nonlocal visits
        visits += 1
        if visits > max_states:
            raise ValueError("quota search budget exhausted; review candidate pool")
        if not any(need):
            return ()
        if slots < max(need):
            return None
        options = [(sum(left[j] for j, m in enumerate(masks) if i in m), i)
                   for i, n in enumerate(need) if n]
        if any(count < need[i] for count, i in options):
            return None
        _, target = min(options, key=lambda item: (item[0] - need[item[1]], -need[item[1]], item[1]))
        choices = [j for j, m in enumerate(masks) if left[j] and target in m]
        choices.sort(key=lambda j: (-sum(bool(need[i]) for i in masks[j]), j))
        for j in choices:
            updated = tuple(max(0, n - (i in masks[j])) for i, n in enumerate(need))
            remaining = list(left)
            remaining[j] -= 1
            tail = search(updated, tuple(remaining), slots - 1)
            if tail is not None:
                return (j,) + tail
        return None

    solution = None
    for slots in range(max(demand), min(capacity, sum(demand), sum(counts)) + 1):
        solution = search(demand, counts, slots)
        if solution is not None:
            break
    if solution is None:
        raise ValueError("quota obligations cannot be satisfied by eligible candidates within capacity")
    used = [0] * len(masks)
    remaining = dict(deficits)
    result = []
    for j in solution:
        cid = groups[masks[j]][used[j]]
        used[j] += 1
        quota_ids = [keys[i] for i in masks[j] if remaining[keys[i]] > 0]
        for key in quota_ids:
            remaining[key] -= 1
        result.append((cid, quota_ids))
    return result


def joint_allocation(minimums, existing, deficits, candidate_motifs, candidate_quotas,
                     capacity, *, max_states=100000):
    """Exact minimum new identities for both motif matching and overlapping quotas.

    Existing identities cost no new slots. Reserved identities expose only their
    committed motif. Each new identity can cover at most one motif and many quotas.
    Search exhaustion is not evidence of infeasibility and blocks planning.
    """
    if capacity < 0 or any(n < 0 for n in deficits.values()):
        raise ValueError("invalid joint capacity or deficit")
    ids = tuple(sorted(set(candidate_motifs) | set(candidate_quotas)))
    if set(ids) & set(existing):
        raise ValueError("candidate already exists")
    keys = tuple(sorted(deficits))
    initial = tuple(deficits[k] for k in keys)
    visits = 0

    @lru_cache(None)
    def missing(selected):
        pool = dict(existing)
        pool.update((cid, candidate_motifs.get(cid, ())) for cid in selected)
        return len(missing_motif_slots(minimums, pool))

    @lru_cache(None)
    def search(selected, need, left):
        nonlocal visits
        visits += 1
        if visits > max_states:
            raise ValueError("joint allocation search budget exhausted")
        gap = missing(selected)
        if not gap and not any(need):
            return selected
        if left < max((gap, *need)):
            return None
        available = [cid for cid in ids if cid not in selected]
        choices = []
        for i, n in enumerate(need):
            if n:
                opts = [cid for cid in available if keys[i] in candidate_quotas.get(cid, ())]
                if len(opts) < n:
                    return None
                choices.append(opts)
        if gap:
            opts = [cid for cid in available if missing(tuple(sorted((*selected, cid)))) < gap]
            if not opts:
                return None
            choices.append(opts)
        for cid in min(choices, key=len):
            updated = tuple(max(0, n - (k in candidate_quotas.get(cid, ()))) for k, n in zip(keys, need))
            result = search(tuple(sorted((*selected, cid))), updated, left - 1)
            if result is not None:
                return result
        return None

    selected = None
    lower = max((missing(()), *initial))
    for limit in range(lower, min(capacity, len(ids)) + 1):
        selected = search((), initial, limit)
        if selected is not None:
            break
    if selected is None:
        raise ValueError("joint motif and quota obligations infeasible within capacity")
    return _rows(minimums, existing, deficits, candidate_motifs, candidate_quotas, selected, complete=True)


def _rows(minimums, existing, deficits, candidate_motifs, candidate_quotas, selected, *, complete):
    """Recover a maximum motif matching; prioritize existing identities to minimize new
    motif commitments, but allow augmenting paths to rearrange approved matches."""
    pool = dict(existing)
    pool.update((cid, candidate_motifs.get(cid, ())) for cid in selected)
    assigned = {}
    def augment(slot, seen):
        for cid in sorted(pool, key=lambda c: (c not in existing, c)):
            if slot[0] not in pool[cid] or cid in seen:
                continue
            seen.add(cid)
            if cid not in assigned or augment(assigned[cid], seen):
                assigned[cid] = slot
                return True
        return False
    for i, n in enumerate(minimums):
        for j in range(n):
            if not augment((i, j), set()) and complete:
                raise AssertionError("joint allocation lost a motif")
    keys = tuple(sorted(deficits))
    remaining = dict(deficits)
    result = []
    for cid in selected:
        quota_ids = [k for k in keys if remaining[k] and k in candidate_quotas.get(cid, ())]
        for k in quota_ids:
            remaining[k] -= 1
        result.append((cid, quota_ids, assigned[cid][0] if cid in assigned else None))
    return result


def batch_allocation(minimums, existing, deficits, candidate_motifs, candidate_quotas, capacity, batch, *, joint_need=None):
    """Choose up to `batch` new identities that make the most progress on motif and quota gaps.

    Unlike joint_allocation the pool need not close every gap in one batch (a 96-person
    role is written eight at a time). It only requires that the capacity left after this
    batch can still hold every remaining gap: remaining capacity >= remaining gaps.
    Greedy and deterministic; raises rather than return a batch that strands a gap.
    """
    if type(capacity) is not int or type(batch) is not int or capacity < 0 or batch < 0 or any(n < 0 for n in deficits.values()):
        raise ValueError("invalid batch capacity or deficit")
    ids = tuple(sorted(set(candidate_motifs) | set(candidate_quotas)))
    if set(ids) & set(existing):
        raise ValueError("candidate already exists")

    def gap(selected):
        pool = dict(existing)
        pool.update((cid, candidate_motifs.get(cid, ())) for cid in selected)
        return len(missing_motif_slots(minimums, pool))

    selected, need = [], dict(deficits)
    for _ in range(min(batch, capacity, len(ids))):
        def score(cid):
            left = sum(max(0, n - (k in candidate_quotas.get(cid, ()))) for k, n in need.items())
            return gap((*selected, cid)) + left, cid
        best = min((cid for cid in ids if cid not in selected), key=score)
        selected.append(best)
        need = {k: max(0, n - (k in candidate_quotas.get(best, ()))) for k, n in need.items()}
    # Remaining quota gaps are counted jointly (disjoint quotas such as women and men cannot share a person);
    # `joint_need` returns the fewest people that close them, None when they cannot be closed at all.
    quota_gap = max(need.values(), default=0) if joint_need is None else joint_need(need)
    if quota_gap is None or capacity - len(selected) < max(gap(tuple(selected)), quota_gap):
        raise ValueError("remaining capacity cannot hold the remaining motif and quota gaps")
    return _rows(minimums, existing, deficits, candidate_motifs, candidate_quotas, selected, complete=False)
