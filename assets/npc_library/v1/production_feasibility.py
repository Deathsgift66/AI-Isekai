"""Joint quota feasibility (NPC-18): a role's quotas, motif minimums and mandatory rules must be satisfiable
together within its quantity. Deterministic and exact for the sizes in the library.

Every person sits in one "cell": a set of quotas whose predicates (plus the role's mandatory rules and age
policy) can all hold for one profile. The fewest people that meet every quota minimum is a small covering
integer program over the maximal cells, solved by memoized search. Overlapping quotas therefore share people
(four attractive women 20-30 inside six women), and disjoint ones never do (women and men).
"""
from functools import lru_cache
from itertools import combinations

ADULT_RANGE = (18, 10 ** 6)
MINOR_RANGE = (0, 17)


def _constraints(preds):
    """field -> [value set or None, (low, high)] ; None when contradictory."""
    out = {}
    for p in preds:
        values, rng = out.get(p.field, (None, (float("-inf"), float("inf"))))
        if p.op == "eq":
            values = {p.value} if values is None else values & {p.value}
        elif p.op == "in":
            values = set(p.value) if values is None else values & set(p.value)
        elif p.op == "between":
            rng = (max(rng[0], p.value[0]), min(rng[1], p.value[1]))
        else:
            rng = (max(rng[0], p.value), rng[1])
        if rng[0] > rng[1]:
            return None
        if values is not None:
            if rng != (float("-inf"), float("inf")):
                values = {v for v in values if not isinstance(v, (int, float)) or rng[0] <= v <= rng[1]}
            if not values:
                return None
        out[p.field] = (values, rng)
    return out


def _flags(q):
    from production_contracts import Predicate
    if q.adult_only:
        return (Predicate("appearance.apparent_age", "gte", 18), Predicate("identity.age", "gte", 18))
    if q.minor_only:
        return (Predicate("appearance.apparent_age", "between", MINOR_RANGE),
                Predicate("identity.age", "between", MINOR_RANGE))
    return ()


def compatible(quotas, mandatory=()):
    preds = tuple(mandatory)
    for q in quotas:
        preds += q.predicates + _flags(q)
    return _constraints(preds) is not None


def maximal_cells(quotas, mandatory=()):
    n = len(quotas)
    ok = [frozenset(s) for k in range(n, 0, -1) for s in combinations(range(n), k)
          if compatible([quotas[i] for i in s], mandatory)]
    cells = []
    for s in ok:
        if not any(s < c for c in cells):
            cells.append(s)
    return cells


def min_people(quotas, needs, mandatory=(), *, budget=300000):
    """Fewest profiles meeting every need (dict quota id -> count). None if impossible; raises on budget."""
    active = [q for q in quotas if needs.get(q.id, 0) > 0]
    if not active:
        return 0
    for q in active:
        if not compatible([q], mandatory):
            return None
    cells = maximal_cells(active, mandatory)
    covering = [[c for c in cells if i in c] for i in range(len(active))]
    start = tuple(needs[q.id] for q in active)
    visits = 0

    @lru_cache(None)
    def f(need):
        nonlocal visits
        visits += 1
        if visits > budget:
            raise ValueError("feasibility search budget exhausted")
        if not any(need):
            return 0
        i = min((i for i, n in enumerate(need) if n), key=lambda i: (len(covering[i]), -need[i], i))
        best = None
        for cell in covering[i]:
            nxt = tuple(max(0, n - (j in cell)) for j, n in enumerate(need))
            r = f(nxt)
            if r is not None and (best is None or r + 1 < best):
                best = r + 1
                if best == max(need):
                    break
        return best

    return f(start)


def role_feasibility(contract):
    """{'feasible': bool, 'min_people': int|None, 'motif_slots': int, 'capacity': int, 'reason': str}"""
    capacity = contract.quantity * (2 if contract.unit == "pairs" else 1)
    motif_slots = sum(contract.motif_minimums or (1,) * len(contract.motifs))
    if _constraints(contract.mandatory) is None:
        return {"feasible": False, "min_people": None, "motif_slots": motif_slots, "capacity": capacity,
                "reason": "mandatory rules contradict each other"}
    if contract.age_policy == "minor" and any(q.adult_only for q in contract.quotas):
        return {"feasible": False, "min_people": None, "motif_slots": motif_slots, "capacity": capacity,
                "reason": "adult-only quota on a minor role"}
    if contract.age_policy == "adult" and any(q.minor_only for q in contract.quotas):
        return {"feasible": False, "min_people": None, "motif_slots": motif_slots, "capacity": capacity,
                "reason": "minor-only quota on an adult role"}
    try:
        need = min_people(contract.quotas, {q.id: q.minimum for q in contract.quotas}, contract.mandatory)
    except ValueError as exc:
        return {"feasible": False, "min_people": None, "motif_slots": motif_slots, "capacity": capacity,
                "reason": str(exc)}
    if need is None:
        bad = [q.id for q in contract.quotas if not compatible([q], contract.mandatory)]
        return {"feasible": False, "min_people": None, "motif_slots": motif_slots, "capacity": capacity,
                "reason": "quota contradicts mandatory rules: " + ", ".join(bad)}
    for cap in (q for q in contract.quotas if q.maximum is not None):
        # Quotas that sit wholly inside a capped quota cannot need more than the cap; people outside the cap must
        # be able to exist (a cap below capacity on a quota every member satisfies is impossible).
        from production_contracts import predicate_implies
        inside = [q for q in contract.quotas if q is not cap and all(
            any(predicate_implies(p, c) for p in q.predicates + tuple(contract.mandatory)) for c in cap.predicates)]
        over = [q.id for q in inside if q.minimum > cap.maximum]
        everyone = not cap.evidence and all(any(predicate_implies(p, c) for p in contract.mandatory) for c in cap.predicates)
        if over or (everyone and cap.maximum < capacity):
            return {"feasible": False, "min_people": need, "motif_slots": motif_slots, "capacity": capacity,
                    "reason": "cap %s<=%d conflicts with %s" % (cap.id, cap.maximum, ", ".join(over) or "the whole role")}
    units = motif_slots if contract.unit == "people" else motif_slots * 2
    ok = need <= capacity and units <= capacity
    reason = "" if ok else ("quotas need %d people jointly, capacity %d" % (need, capacity) if need > capacity
                            else "motif minimums need %d, capacity %d" % (units, capacity))
    return {"feasible": ok, "min_people": need, "motif_slots": motif_slots, "capacity": capacity, "reason": reason}


def infeasible_roles(contracts):
    out = {}
    for rid, c in sorted(contracts.items()):
        r = role_feasibility(c)
        if not r["feasible"]:
            out[rid] = r["reason"]
    return out
