"""Initial adult relationship status, romance opportunities and cohort controls."""
from collections import Counter
from production_relationships import romantic_links, _adult
from production_entities import entity_class, NO_ROMANCE_CLASSES

AVAILABLE = frozenset({"single", "divorced", "widowed"})
COMMITTED = frozenset({"courting", "partnered", "engaged", "married", "separated"})
STATUS = AVAILABLE | COMMITTED
INTEREST = frozenset({"open", "not_seeking", "unavailable"})
PRESENTATION = frozenset({"attractive", "ordinary", "unconventional"})
EVIDENCE = "reviewed_romance_candidate"
BACHELOR = "s34-eligible-adult-bachelor"
BACHELORETTE = "s34-eligible-adult-bachelorette"
GENDER = {"male": "male", "man": "male", "female": "female", "woman": "female"}
# Minimum attractive, never-married, open adults in completed primary cohorts.
# Bachelor targets reproduce existing source standards; other targets are initial design defaults.
COHORT_MINIMA = {
    BACHELOR: {"male": (8, 20, 32)},
    BACHELORETTE: {"female": (8, 20, 32)},
    "s34-young-adult-resident": {"male": (3, 20, 28), "female": (3, 20, 28)},

}

# Owner-approved 75% minimum for each receptionist cohort independently.
RECEPTIONIST_AGES = {"s01-guild-receptionist": (20, 28),
                     "s01-senior-guild-receptionist": (28, 36)}


def receptionist_minimum(quantity):
    return (3 * quantity + 3) // 4


def _data(p):
    return p.get("relationships", {}).get("availability")


def _gender(p):
    return GENDER.get(p["identity"].get("gender", "").casefold())


def availability_errors(p, species):
    rel = p.get("relationships", {})
    data = _data(p)
    # Minimal synthetic role/allocator fixtures have no full authored relationship record.
    if "family_note" not in rel and data is None:
        return []
    if entity_class(p) in NO_ROMANCE_CLASSES:
        # Animals, familiars, creatures and constructs carry no romance availability (NPC-12).
        return ["entity class carries no romance availability"] if data is not None or "romance" in rel else []
    if not _adult(p, species):
        return ["minor or immature character cannot have romance availability"] if data is not None else []
    if not isinstance(data, dict):
        return ["adult requires explicit relationship availability"]
    status, interest, presentation = (data.get(k) for k in ("status", "interest", "presentation"))
    if status not in STATUS or interest not in INTEREST or presentation not in PRESENTATION:
        return ["invalid relationship availability values"]
    errors = []
    links = romantic_links(p)
    active = {l["relation"] for l in links if l["relation"] != "former_spouse"}
    if status in AVAILABLE and active:
        errors.append("uncommitted status contradicts current romantic link")
    if status in {"married", "separated"} and "spouse" not in active:
        errors.append("married or separated status requires spouse link")
    if status in {"courting", "partnered", "engaged"} and ("partner" not in active or "spouse" in active):
        errors.append("committed unmarried status requires partner link and no spouse")
    if status in COMMITTED and interest != "unavailable":
        errors.append("committed character cannot be advertised as available")
    roles = set(p["identity"].get("roles", []))
    if roles & {BACHELOR, BACHELORETTE}:
        gender = "male" if BACHELOR in roles else "female"
        if status != "single" or interest != "open" or _gender(p) != gender:
            errors.append("eligible bachelor/bachelorette must be single, open and match role gender")
        if roles >= {BACHELOR, BACHELORETTE}:
            errors.append("incompatible bachelor and bachelorette roles")
    if "s44-secretly-married-noble" in roles and status != "married":
        errors.append("secretly married role requires married status")
    if "s44-widowed-adult-seeking-companionship" in roles and status != "widowed":
        errors.append("widowed role requires widowed status")
    if "s44-adult-who-prioritizes-friendship-over-romance" in roles and interest == "open":
        errors.append("friendship-focused role cannot be presented as seeking romance")
    return errors


def is_open_attractive(p, species, *, single_only=False):
    data = _data(p)
    if not isinstance(data, dict) or not _adult(p, species) or availability_errors(p, species):
        return False
    return (data.get("status") in ({"single"} if single_only else AVAILABLE)
            and data.get("interest") == "open" and data.get("presentation") == "attractive")


def review_availability(p, review, species):
    # Attractive/open is an authoring classification, not a biometric score.
    if species is None or not is_open_attractive(p, species):
        return True
    return EVIDENCE in review.get("evidence", [])


def cohort_findings(profiles, species, roles, reviews):
    """Enforce targeted minima once the independently reviewed cohort is populated.

    Do not fail small pilot batches just because future slots are not yet authored.
    Count each primary role once; overlapping archetypes cannot inflate the result.
    """
    errors = []
    minima_by_role = dict(COHORT_MINIMA)
    for rid, (low, high) in RECEPTIONIST_AGES.items():
        if rid in roles:
            count = sum(p["identity"]["roles"][0] == rid for p in profiles.values())
            minima_by_role[rid] = {"female": (receptionist_minimum(max(count, roles[rid]["qty"])), low, high)}
    for rid, minima in minima_by_role.items():
        if rid not in roles:
            continue
        members = [p for p in profiles.values() if p["identity"]["roles"][0] == rid]
        if len(members) < roles[rid]["qty"]:
            continue
        for gender, (minimum, low, high) in minima.items():
            count = sum(_gender(p) == gender and low <= p["appearance"]["apparent_age"] <= high
                        and is_open_attractive(p, species, single_only=True)
                        and review_availability(p, reviews.get(p["id"], {}), species)
                        for p in members)
            if count < minimum:
                errors.append(f"{rid}: requires {minimum} reviewed attractive open single {gender} adults; has {count}")
    return errors


def availability_report(profiles, species):
    """Report adults by gender and relationship status, without exposing player-specific preference."""
    counts = {}
    for p in profiles.values():
        if not _adult(p, species):
            continue
        gender = _gender(p) or "other"
        row = counts.setdefault(gender, Counter())
        row["adults"] += 1
        data = _data(p)
        if not isinstance(data, dict):
            row["missing"] += 1
            continue
        row[data.get("status", "missing")] += 1
        if data.get("status") in AVAILABLE and data.get("interest") == "open":
            row["open_uncommitted"] += 1
        if is_open_attractive(p, species):
            row["open_attractive"] += 1
    return {k: dict(v) for k, v in sorted(counts.items())}
