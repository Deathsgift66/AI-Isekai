"""Launch tier (NPC-32, owner 2026-11-28): the initial commercial launch targets about 5,000 role slots; the full
catalogue (`qty` of each role) is kept as the post-launch expansion target.

Data, in role_catalog.json (written by `npc_library.py apply-launch-scope --map FILE`):
  catalogue "launch": {total, expansion_total, applied, map_sha256, decisions, ...}
  each role: launch_qty (int >= 0), launch {decision: keep|reduce|consolidate|defer, into, reason},
             launch_motifs (optional: indices into the role's motifs kept at launch; absent = every motif)

Launch contracts are compiled from the approved expansion contract (contracts/executable/) by `scale`:
quota minimums are scaled to launch_qty and rounded up (NPC-26), maximums rounded down (never below the minimum).
Where the rounded-up minimums cannot be met together (min_people, so subset quotas are never summed), they are
lowered one unit at a time, smallest remainder first, never below the floor of the exact share (>= 1 where the
source minimum is >= 1), until they fit. Motif multiplicities scale down (floor), each kept motif at least once. Motifs outside launch_motifs get minimum 0, so motif indices (and every reservation and review that
records one) keep their meaning. Mandatory rules, relationship types and age policy are never changed, so
`source_digest` (the binding of character and pair reviews) is unchanged; a launch contract has its own
`launch_digest` and, unless identical to the expansion contract, needs an independent launch approval
(contracts/launch/approvals.json, written by `npc_library.py approve-launch-contract`).
"""
import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, replace
from pathlib import Path

DECISIONS = ("keep", "reduce", "consolidate", "defer")
APPROVALS = Path("contracts") / "launch" / "approvals.json"
ARCHIVE = Path("contracts") / "expansion" / "compiled.json"
LOCK = Path("contracts") / "lock.json"
MAP_KEYS = {"launch_qty", "decision", "into", "launch_motifs", "reason"}
MARKER = re.compile(r"^Launch target: \**([\d,]+)\** role slots.*$", re.M)
DIRECTIVE = ("Owner directive 2026-11-28 (NPC-32): the initial commercial launch targets about 5,000 role slots "
             "(all row kinds count). launch_qty is the launch target; qty stays the deferred expansion target.")


def _sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _people(unit, n):
    return 2 * n if unit == "pairs" else n


def _ceil(a, b):
    return -(-a // b)


# Motif gender (NPC-32). The motif data carries no structured gender, so it is read from the motif text with a
# conservative word list: a motif is gendered only when it names exactly one gender (word-boundary match), never for
# ambiguous titles (priest, master, mistress, maid, host, actor, heir, witch, count) or two-gender wording ("strongman/strongwoman").
FEMALE_WORDS = re.compile(r"\b(?:woman|women|female|girl|girls|lady|ladies|princess|queen|empress|duchess|countess|"
                          r"baroness|marchioness|mother|daughter|wife|sister|aunt|niece|grandmother|matriarch|widow|"
                          r"bride|maiden|matron|nun|heiress|sorceress|priestess|waitress|actress|hostess|governess|"
                          r"seamstress|songstress|mermaid|housewife|businesswoman|strongwoman|"
                          r"villainess|abbess|enchantress|huntress|landlady)\b", re.I)
MALE_WORDS = re.compile(r"\b(?:man|men|male|boy|boys|gentleman|lord|prince|king|emperor|duke|baron|marquis|father|"
                        r"son|husband|brother|uncle|nephew|grandfather|patriarch|widower|groom|monk|sorcerer|waiter|"
                        r"merman|businessman|strongman|landlord|abbot)\b", re.I)
FEMALE_P = ("identity.gender", "in", ("female", "woman"))
MALE_P = ("identity.gender", "in", ("male", "man"))


def motif_gender(text):
    """'female', 'male' or None for one motif's text."""
    f, m = bool(FEMALE_WORDS.search(text)), bool(MALE_WORDS.search(text))
    return "female" if f and not m else "male" if m and not f else None


def motif_demand(c, minima, indices=None):
    """Pseudo-quotas for the people the gendered motifs need: `_motif_women`/`_motif_men` with the summed motif
    minimums (or, with `indices`, one per listed missing motif slot). Never part of a contract; checks only."""
    from production_contracts import Predicate, Quota
    if c.unit == "pairs":
        return ()
    count = Counter()
    for i in (indices if indices is not None else (i for i, n in enumerate(minima) for _ in range(n))):
        g = motif_gender(c.motifs[i])
        if g:
            count[g] += 1
    out = []
    for g, qid, pred in (("female", "_motif_women", FEMALE_P), ("male", "_motif_men", MALE_P)):
        if count[g]:
            out.append(Quota(qid, count[g], (Predicate(*pred),)))
    return tuple(out)


def _cap_errors(quotas, demand, mandatory, met=None):
    """Gendered motif demand that a quota maximum (on the same gender, no evidence) cannot hold, given `met`."""
    from production_contracts import predicate_implies
    out = []
    for cap in (q for q in quotas if q.maximum is not None and not q.evidence):
        for d in demand:
            if all(any(predicate_implies(p, x) for p in d.predicates + tuple(mandatory)) for x in cap.predicates):
                room = cap.maximum - (met or {}).get(cap.id, 0)
                if d.minimum > room:
                    out.append(f"motifs need {d.minimum} {d.id[7:]} but {cap.id} allows {max(0, room)} more")
    return out


def launch_feasibility(lc):
    """role_feasibility plus the gendered motif demand counted jointly with the quotas and against gender caps."""
    from production_feasibility import role_feasibility
    f = dict(role_feasibility(lc))
    if f["feasible"] and lc.quantity:
        demand = motif_demand(lc, lc.motif_minimums)
        if demand and not _quotas_fit(lc.quotas, lc.mandatory, _people(lc.unit, lc.quantity), demand):
            f.update(feasible=False, reason="gendered motifs and quotas cannot be met together: " +
                     ", ".join(f"{d.id[7:]} {d.minimum}" for d in demand))
    return f


def _scaled_quotas(c, PL, P, demand=()):
    """Quota minimums rounded up (NPC-26). Where they cannot be met together within the launch cohort, lower one
    unit at a time, never below the floor of the exact share (>= 1 where the source minimum is >= 1), smallest
    remainder first (the quota rounded up the most), preferring a single lowering that makes the set fit, and stop
    as soon as it fits. Overlapping and subset quotas are judged jointly (min_people), never summed."""
    srcs = [q.minimum for q in c.quotas]
    mins = [_ceil(m * PL, P) for m in srcs]
    floors = [max(1 if m >= 1 and PL else 0, m * PL // P) for m in srcs]

    def build(values):
        out = []
        for q, lo in zip(c.quotas, values):
            hi = None if q.maximum is None else max(lo, q.maximum * PL // P)
            out.append(replace(q, minimum=min(lo, PL), maximum=hi))
        return tuple(out)

    quotas = build(mins)
    # The gendered motif demand is part of the fit, so a tie is broken toward the gender the kept motifs need.
    while PL and not _quotas_fit(quotas, c.mandatory, PL, demand):
        order = sorted((i for i in range(len(srcs)) if mins[i] > floors[i]), key=lambda i: ((srcs[i] * PL) % P, i))
        if not order:
            break
        pick = next((i for i in order if _quotas_fit(build([m - (j == i) for j, m in enumerate(mins)]), c.mandatory, PL,
                                                     demand)), order[0])
        mins[pick] -= 1
        quotas = build(mins)
    return quotas


def _quotas_fit(quotas, mandatory, people, demand=()):
    from production_feasibility import min_people
    allq = tuple(quotas) + tuple(demand)
    if _cap_errors(quotas, demand, mandatory):
        return False
    try:
        need = min_people(allq, {q.id: q.minimum for q in allq}, mandatory)
    except ValueError:
        return False
    return need is not None and need <= people


def scale(c, launch_qty, launch_motifs=None):
    """The launch-scale contract of expansion contract `c`. ValueError on invalid input."""
    if type(launch_qty) is not int or launch_qty < 0:
        raise ValueError("launch_qty must be an integer >= 0")
    n = len(c.motifs)
    if launch_motifs is None:
        kept = tuple(range(n)) if launch_qty else ()
    else:
        if (not isinstance(launch_motifs, (list, tuple)) or any(type(i) is not int or not 0 <= i < n for i in launch_motifs)
                or len(set(launch_motifs)) != len(launch_motifs)):
            raise ValueError(f"launch_motifs must be distinct indices 0..{n - 1}")
        kept = tuple(sorted(launch_motifs))
    Q, L = c.quantity, launch_qty
    if L == Q and len(kept) == n:
        return replace(c, expansion_quantity=Q, launch_digest=c.source_digest, launch_status="identical",
                       launch_reviewed=True, launch_motifs=kept)
    if L == 0 and kept:
        raise ValueError("a role deferred at launch (launch_qty 0) keeps no motifs")
    P, PL = _people(c.unit, Q), _people(c.unit, L)
    base = c.motif_minimums or (1,) * n
    # Motif multiplicities scale down (floor), each kept motif at least once: a motif obligation is a count of
    # distinct representatives, not a percentage, and rounding it up would leave no slack for holders who share one.
    minima = [max(1, base[i] * L // Q) if i in kept else 0 for i in range(n)]
    while sum(minima) > L and any(m > 1 for m in minima):
        i = max(range(n), key=lambda j: (minima[j], -j))
        minima[i] -= 1
    minima = tuple(minima)
    quotas = _scaled_quotas(c, PL, P, motif_demand(c, minima) if L else ())   # NPC-26: up, achievable together
    body = {"expansion_digest": c.source_digest, "quantity": L, "launch_motifs": list(kept),
            "quotas": [asdict(q) for q in quotas], "motif_minimums": list(minima)}
    return replace(c, quantity=L, quotas=quotas, motif_minimums=minima, expansion_quantity=Q,
                   launch_digest=_sha(json.dumps(body, sort_keys=True)),
                   launch_status="deferred" if L == 0 else "pending", launch_reviewed=False, launch_motifs=kept)


def fill_shortfall(lc, held, holder_sets=None, quota_met=None):
    """Why launch contract `lc` cannot be filled given its approved holders, or None. `held`: holders in the role's
    unit; `holder_sets`: holder (or pair) -> motif indices it represents (one holder counts toward one motif);
    `quota_met`: quota id -> holders meeting it. New people each add one motif and any number of quotas, so the free
    slots must cover the larger of the motif gap and the jointly counted quota deficits."""
    from production_allocation import missing_motif_slots
    from production_feasibility import min_people
    free = lc.quantity - held
    if free < 0:
        return f"{held} approved holders exceed launch_qty {lc.quantity}"
    missing = missing_motif_slots(lc.motif_minimums or (1,) * len(lc.motifs), dict(holder_sets or {}))
    gap = len(missing)
    demand = motif_demand(lc, lc.motif_minimums, missing)        # new people the uncovered gendered motifs need
    caps = _cap_errors(lc.quotas, demand, lc.mandatory, quota_met)
    if caps:
        return f"unfillable at launch_qty {lc.quantity}: " + "; ".join(caps)
    deficits = {q.id: max(0, q.minimum - (quota_met or {}).get(q.id, 0)) for q in lc.quotas}
    deficits.update({d.id: d.minimum for d in demand})
    try:
        need = min_people(tuple(lc.quotas) + demand, deficits, lc.mandatory)
    except ValueError:
        need = None
    if need is None:
        return "quota deficits cannot be met together"
    people_free = _people(lc.unit, free)
    if gap > free or need > people_free:
        return (f"unfillable at launch_qty {lc.quantity}: {held} approved holders leave {free} free slots, but "
                f"{gap} uncovered motif slots and quota deficits needing {need} people remain")
    return None


def min_fill_raise(c, launch_qty, launch_motifs, held, holder_sets=None, quota_met=None, ceiling=None):
    """Smallest n >= 0 such that scale(c, launch_qty + n, launch_motifs) can be filled; None if none up to ceiling."""
    for n in range(0, (ceiling if ceiling is not None else c.quantity) - launch_qty + 1):
        if fill_shortfall(scale(c, launch_qty + n, launch_motifs), held, holder_sets, quota_met) is None:
            return n
    return None


def role_scope(catalog):
    """rid -> {qty, unit, kind, section, launch_qty, launch_motifs, decision, into, reason}. Before the scope is
    applied every role defaults to launch_qty = qty, all motifs, decision keep."""
    out = {}
    for s in (catalog or {}).get("sections", ()):
        for r in s["roles"]:
            launch = r.get("launch") or {}
            out[r["id"]] = {"qty": r["qty"], "unit": r["unit"], "kind": s["kind"], "section": s["number"],
                            "launch_qty": r.get("launch_qty", r["qty"]), "launch_motifs": r.get("launch_motifs"),
                            "decision": launch.get("decision", "keep"), "into": launch.get("into"),
                            "reason": launch.get("reason", "launch scope not applied")}
    return out


def launch_total(catalog):
    return sum(r["launch_qty"] for r in role_scope(catalog).values())


def applied(catalog):
    return bool(catalog and "launch" in catalog)


def load_approvals(root):
    path = Path(root) / APPROVALS
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("version") != 1 or not isinstance(data.get("roles"), dict):
        raise ValueError("unsupported launch approval file")
    return data["roles"]


def _approval_ok(rec, lc, c):
    return (isinstance(rec, dict) and rec.get("status") == "approved" and rec.get("launch_digest") == lc.launch_digest
            and rec.get("expansion_digest") == c.source_digest and rec.get("author") and rec.get("reviewer")
            and str(rec["author"]).casefold() != str(rec["reviewer"]).casefold() and rec.get("reviewed_at")
            and isinstance(rec.get("evidence"), str) and rec["evidence"].strip())


def apply_launch(contracts, catalog, approvals):
    """Scale every contract to its launch scope and bind launch approvals. Returns (contracts, pending reasons)."""
    unknown = sorted(set(approvals) - set(contracts))
    if unknown:
        raise ValueError("launch approvals for unknown roles: " + ", ".join(unknown[:5]))
    scope = role_scope(catalog) if catalog else {}
    out, pending = {}, {}
    for rid, c in contracts.items():
        row = scope.get(rid)
        try:
            lc = scale(c, row["launch_qty"], row["launch_motifs"]) if row else scale(c, c.quantity)
        except ValueError as exc:
            pending[rid] = "launch contract does not compile: " + str(exc)
            out[rid] = replace(c, expansion_quantity=c.quantity, launch_status="invalid", launch_reviewed=False)
            continue
        if lc.launch_status == "pending":
            rec = approvals.get(rid)
            if not c.reviewed:
                pending[rid] = "expansion contract not approved"
            elif _approval_ok(rec, lc, c):
                lc = replace(lc, launch_status="approved", launch_reviewed=True)
            else:
                pending[rid] = ("launch approval bound to a different launch contract" if rec
                                else "launch contract differs from the approved expansion contract; no launch approval")
        out[rid] = lc
    return out, pending


def holder_floor(unit, people_holders, verified_pairs):
    return verified_pairs if unit == "pairs" else people_holders


def validate_map(mapping, catalog, expansion, holders, covered=None, reserved=None, quota_met=None, holder_sets=None):
    """Errors in a launch map {role: {launch_qty, decision, into, launch_motifs, reason}} against the catalogue,
    the expansion contracts and the approved holders (rid -> count, in the role's unit). `covered`: rid -> motif
    indices approved holders already represent; `reserved`: rid -> open reservations; `quota_met`: rid -> {quota id:
    approved holders meeting it}, checked against launch maximums and, with `holder_sets` (rid -> {holder: motif
    indices}), used to prove the launch contract can still be filled (fill_shortfall)."""
    covered, reserved, quota_met = covered or {}, reserved or {}, quota_met or {}
    holder_sets = holder_sets if holder_sets is not None else None
    errors = []
    if not isinstance(mapping, dict):
        return ["launch map must be a JSON object {role: entry}"]
    mapping = {k: v for k, v in mapping.items() if not k.startswith("_")}
    scope = role_scope(catalog)
    missing, unknown = sorted(set(scope) - set(mapping)), sorted(set(mapping) - set(scope))
    if missing:
        errors.append(f"launch map misses {len(missing)} roles: " + ", ".join(missing[:8]))
    if unknown:
        errors.append(f"launch map has {len(unknown)} unknown roles: " + ", ".join(unknown[:8]))
    good = {}
    for rid in sorted(set(mapping) & set(scope)):
        e = mapping[rid]
        if not isinstance(e, dict) or set(e) - MAP_KEYS or not {"launch_qty", "decision", "reason"} <= set(e):
            errors.append(f"{rid}: entry needs launch_qty, decision, reason (optional into, launch_motifs) and nothing else")
            continue
        if type(e["launch_qty"]) is not int or e["launch_qty"] < 0:
            errors.append(f"{rid}: launch_qty must be an integer >= 0")
            continue
        if e["decision"] not in DECISIONS:
            errors.append(f"{rid}: decision must be one of {', '.join(DECISIONS)}")
            continue
        if not isinstance(e["reason"], str) or not e["reason"].strip():
            errors.append(f"{rid}: reason is required")
            continue
        good[rid] = e
    absorbed = Counter()
    for rid, e in good.items():
        if e["decision"] == "consolidate" and e.get("into") in scope:
            absorbed[e["into"]] += max(0, scope[rid]["qty"] - e["launch_qty"])   # slots it keeps are not moved
    for rid, e in sorted(good.items()):
        row, L, d, into = scope[rid], e["launch_qty"], e["decision"], e.get("into")
        Q = row["qty"]
        if d == "consolidate":
            t = good.get(into)
            if not isinstance(into, str) or into not in scope or into == rid:
                errors.append(f"{rid}: consolidate needs an existing other role in into (got {into!r})")
            elif t is None or t["decision"] in ("defer", "consolidate") or t["launch_qty"] == 0:
                errors.append(f"{rid}: consolidation target {into} is deferred, consolidated or has launch_qty 0")
            elif scope[into]["unit"] != row["unit"]:
                errors.append(f"{rid}: consolidation target {into} counts {scope[into]['unit']}, not {row['unit']}")
        elif into is not None:
            errors.append(f"{rid}: into is only for decision consolidate")
        if d == "consolidate" and L not in (0, holders.get(rid, 0)):
            errors.append(f"{rid}: consolidate needs launch_qty 0 or exactly its {holders.get(rid, 0)} approved holders (got {L})")
        if d == "keep" and L < Q:
            errors.append(f"{rid}: keep needs launch_qty = qty {Q} (got {L}); use reduce")
        if d == "reduce" and not 0 < L < Q:
            errors.append(f"{rid}: reduce needs 0 < launch_qty < qty {Q} (got {L})")
        if d == "defer" and L != 0:
            errors.append(f"{rid}: defer needs launch_qty 0 (got {L}); use reduce to keep holders")
        if L > Q and (d != "keep" or not absorbed[rid] or L > Q + absorbed[rid]):
            errors.append(f"{rid}: launch_qty {L} exceeds qty {Q}; only a consolidation target (decision keep) may, "
                          f"up to qty plus the roles folded into it ({Q + absorbed[rid]})")
        held, res = holders.get(rid, 0), reserved.get(rid, 0)
        if L < held:
            errors.append(f"{rid}: launch_qty {L} is below its {held} approved holders ({row['unit']})")
        elif L < held + res:
            errors.append(f"{rid}: launch_qty {L} is below its {held} approved holders plus {res} open reservations")
        motifs = e.get("launch_motifs")
        need = set(covered.get(rid, ()))
        if motifs is not None and not need <= set(motifs if isinstance(motifs, list) else ()):
            errors.append(f"{rid}: launch_motifs omit motifs approved holders already cover: {sorted(need - set(motifs))}")
        c = expansion.get(rid)
        if c is None:
            errors.append(f"{rid}: no compiled contract")
            continue
        try:
            lc = scale(c, L, motifs)
        except ValueError as exc:
            errors.append(f"{rid}: {exc}")
            continue
        if L:
            f = launch_feasibility(lc)
            if not f["feasible"]:
                errors.append(f"{rid}: launch contract infeasible: {f['reason']}"
                              + ("; set launch_motifs" if motifs is None and "motif" in f["reason"] else ""))
        if L and holder_sets is not None and L >= held:
            why = fill_shortfall(lc, held, holder_sets.get(rid, {}), quota_met.get(rid, {}))
            if why:
                n = min_fill_raise(c, L, motifs, held, holder_sets.get(rid, {}), quota_met.get(rid, {}),
                                   max(L, Q + absorbed[rid]))
                errors.append(f"{rid}: {why}" + (f"; raise launch_qty by {n} (fill: +{n})" if n else ""))
        for q in lc.quotas:
            met = quota_met.get(rid, {}).get(q.id, 0)
            if q.maximum is not None and met > q.maximum:
                errors.append(f"{rid}: approved holders already exceed launch maximum {q.id} ({met} > {q.maximum})")
    return errors


def apply_map(catalog, mapping, *, today, map_sha256):
    """A new catalogue with the launch fields written (pure; validate_map first)."""
    mapping = {k: v for k, v in mapping.items() if not k.startswith("_")}
    out = json.loads(json.dumps(catalog))
    for s in out["sections"]:
        rows = []
        for r in s["roles"]:
            e = mapping[r["id"]]
            new = {}
            for k, v in r.items():
                if k in ("launch_qty", "launch", "launch_motifs"):
                    continue
                new[k] = v
                if k == "qty":
                    new["launch_qty"] = e["launch_qty"]
            new["launch"] = {"decision": e["decision"], "into": e.get("into"), "reason": e["reason"].strip()}
            if e.get("launch_motifs") is not None:
                new["launch_motifs"] = sorted(e["launch_motifs"])
            rows.append(new)
        s["roles"] = rows
    total = sum(e["launch_qty"] for e in mapping.values())
    head = {k: v for k, v in out.items() if k not in ("sections", "launch")}
    head["launch"] = {"_doc": DIRECTIVE, "decision": "NPC-32", "applied": today, "map_sha256": map_sha256,
                      "total": total, "expansion_total": sum(r["qty"] for s in out["sections"] for r in s["roles"]),
                      "decisions": dict(sorted(Counter(e["decision"] for e in mapping.values()).items()))}
    head["sections"] = out["sections"]
    return head


def marker_line(catalog):
    total, exp = launch_total(catalog), sum(r["qty"] for r in role_scope(catalog).values())
    if applied(catalog):
        detail = f"sum of `launch_qty` in `role_catalog.json`, applied {catalog['launch']['applied']}, NPC-32"
    else:
        detail = "launch scope not yet applied: `launch_qty` defaults to `qty`, NPC-32"
    return f"Launch target: {total:,} role slots ({detail}); expansion target {exp:,} role slots (`qty`)."


def rewrite_marker(text, catalog):
    if not MARKER.search(text):
        raise ValueError("document has no 'Launch target:' line")
    return MARKER.sub(lambda m: marker_line(catalog), text, count=1)


def consistency_findings(catalog, contracts, docs=None, holders=None, covered=None):
    """Hard errors: partial or malformed launch fields, a launch total that differs from the sum of launch_qty or
    from the documents, consolidation targets that are missing or deferred, launch contracts that do not compile,
    and (with holders) approved holders above a role's launch target or outside its launch motifs."""
    errors = []
    roles = [r for s in catalog["sections"] for r in s["roles"]]
    have = [("launch_qty" in r) or ("launch" in r) for r in roles]
    if applied(catalog) and not all(have):
        errors.append(f"launch scope applied but {have.count(False)} roles lack launch fields")
    if not applied(catalog) and any(have):
        errors.append(f"{sum(have)} roles carry launch fields but the catalogue has no launch block")
    scope = role_scope(catalog)
    for r in roles:
        if "launch_qty" in r and (type(r["launch_qty"]) is not int or r["launch_qty"] < 0):
            errors.append(f"{r['id']}: invalid launch_qty")
        if "launch" in r and (not isinstance(r["launch"], dict) or r["launch"].get("decision") not in DECISIONS
                              or not str(r["launch"].get("reason", "")).strip()):
            errors.append(f"{r['id']}: invalid launch decision or reason")
    total = sum(r["launch_qty"] for r in scope.values() if type(r["launch_qty"]) is int)
    if applied(catalog):
        head = catalog["launch"]
        if head.get("total") != total:
            errors.append(f"catalogue launch total {head.get('total')} differs from the sum of launch_qty {total}")
        if head.get("expansion_total") != sum(r["qty"] for r in scope.values()):
            errors.append("catalogue expansion total differs from the sum of qty")
    for rid, r in sorted(scope.items()):
        if r["decision"] == "consolidate":
            t = scope.get(r["into"])
            if t is None:
                errors.append(f"{rid}: consolidation target {r['into']!r} does not exist")
            elif t["decision"] in ("defer", "consolidate") or t["launch_qty"] == 0:
                errors.append(f"{rid}: consolidation target {r['into']} is deferred at launch")
        c = contracts.get(rid)
        if c is not None and getattr(c, "launch_status", "") == "invalid":
            errors.append(f"{rid}: launch contract does not compile")
        if holders is not None and holders.get(rid, 0) > r["launch_qty"]:
            errors.append(f"{rid}: {holders[rid]} approved holders exceed launch_qty {r['launch_qty']}")
        if covered and r["launch_motifs"] is not None and not set(covered.get(rid, ())) <= set(r["launch_motifs"]):
            errors.append(f"{rid}: approved holders cover motifs outside launch_motifs")
    for name, text in (docs or {}).items():
        m = MARKER.search(text)
        if not m:
            errors.append(f"{name}: no 'Launch target:' line")
        elif int(m.group(1).replace(",", "")) != total:
            errors.append(f"{name}: launch target {m.group(1)} differs from the catalogue launch total {total:,}")
    return errors


def archive(expansion):
    """The full-scale compiled contracts (the post-launch expansion targets), one role per line."""
    rows = {rid: {"quantity": c.quantity, "unit": c.unit, "source_digest": c.source_digest,
                  "motif_minimums": list(c.motif_minimums),
                  "quotas": [{"id": q.id, "minimum": q.minimum, "maximum": q.maximum} for q in c.quotas]}
            for rid, c in sorted(expansion.items())}
    lines = [json.dumps(rid) + ": " + json.dumps(v, sort_keys=True) for rid, v in rows.items()]
    head = {"version": 1, "_doc": "Generated by npc_library.py manifest / apply-launch-scope. Full-scale (expansion, "
            "catalogue qty) compiled contracts kept for post-launch; the executable contracts are launch scale (NPC-32).",
            "slots": sum(c.quantity for c in expansion.values())}
    return ("{\n" + "".join(f" {json.dumps(k)}: {json.dumps(v)},\n" for k, v in head.items())
            + ' "roles": {\n  ' + ",\n  ".join(lines) + "\n }\n}\n")


def record_sha(rec):
    return _sha(json.dumps(rec, sort_keys=True, ensure_ascii=False)) if rec is not None else None


def build_lock(root, contracts, approvals):
    roles = {}
    for rid, c in sorted(contracts.items()):
        rec = Path(root) / "contracts" / "executable" / f"{rid}.json"
        roles[rid] = {"source_digest": c.source_digest,
                      "approval_sha256": hashlib.sha256(rec.read_bytes()).hexdigest() if rec.exists() else None,
                      "launch_digest": c.launch_digest, "launch_status": c.launch_status,
                      "launch_approval_sha256": record_sha(approvals.get(rid)) if c.launch_status == "approved" else None}
    return {"_doc": "Locked contract versions (NPC-22, NPC-32): every role's expansion source_digest and the sha256 of its "
            "approval record, and its launch contract digest, status and launch approval hash. test_contract_lock fails "
            "if a contract or approval changes without updating this lock deliberately (npc_library.py lock-contracts).",
            "roles": roles}


def lock_findings(root, contracts, approvals, lock):
    """Roles whose current contract or approval differs from the lock, or that are not approved at launch."""
    want = build_lock(root, contracts, approvals)["roles"]
    have = lock.get("roles", {})
    errors = [f"{rid}: not in lock" for rid in sorted(set(want) - set(have))]
    errors += [f"{rid}: locked but unknown" for rid in sorted(set(have) - set(want))]
    for rid in sorted(set(want) & set(have)):
        diff = [k for k in want[rid] if have[rid].get(k) != want[rid][k]]
        if diff:
            errors.append(f"{rid}: differs from lock ({', '.join(diff)})")
    for rid, c in sorted(contracts.items()):
        if not c.reviewed:
            errors.append(f"{rid}: expansion contract not approved")
        elif c.launch_status in ("pending", "invalid"):
            errors.append(f"{rid}: launch contract needs re-approval")
    return errors
