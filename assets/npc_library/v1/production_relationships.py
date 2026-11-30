"""Canonical authoring checks for fictional species relationships, not runtime law."""
import re

from production_entities import age_floor

ELVES = frozenset({"high_elf", "wood_elf", "dark_elf"})
ROMANTIC = frozenset({"spouse", "partner", "former_spouse"})
RARE_ROLE = "s42-mixed-species-married-couple"
CONTEXT_FIELDS = ("history", "community", "consequences", "lifespan_plan")
HIGH_ELF_CONSEQUENCES = frozenset({
    "ostracism", "estrangement", "disinheritance", "loss_of_status",
    "institutional_exclusion", "exile"
})
ROMANTIC_ALIASES = frozenset({
    "husband", "wife", "married", "married_to", "fiance", "fiancée",
    "fiancee", "boyfriend", "girlfriend", "lover", "romantic_partner",
    "ex_spouse", "ex-spouse", "ex-husband", "ex-wife", "ex_partner",
    "betrothed", "significant_other"
})


def classification(a, b, species):
    """Symmetric cultural classification; use both canonical historical attitudes."""
    if a not in species or b not in species:
        return "unsupported"
    if a == b:
        return "traditional"
    if "dwarf" in (a, b) and ELVES.intersection((a, b)):
        return "excluded"
    if "high_elf" in (a, b):
        return "exceptional"
    attitudes = [species[x].get("relations", {}).get(y, {}).get("attitude", 0)
                 for x, y in ((a, b), (b, a))]
    if min(attitudes) <= -2:
        return "exceptional"
    if "dwarf" in (a, b) or ELVES.intersection((a, b)) or min(attitudes) < 0:
        return "controversial"
    return "uncommon"


def _adult(p, species):
    i = p["identity"]
    maturity = species.get(i["species"], {}).get("lifespan", {}).get("adult_at")
    return (type(maturity) is int and i["age"] >= max(age_floor(p), maturity)
            and p["appearance"]["apparent_age"] >= 18
            and i["life_stage"] not in {"child", "adolescent"})


def romantic_links(p):
    rel = p.get("relationships", {})
    return [link for link in rel.get("family", []) + rel.get("others", [])
            if isinstance(link.get("relation"), str)
            and link["relation"].strip().casefold().replace(" ", "_") in ROMANTIC | ROMANTIC_ALIASES]


def _context_valid(link):
    ctx = link.get("cultural_context")
    return isinstance(ctx, dict) and all(
        isinstance(ctx.get(k), str) and len(ctx[k].strip()) >= 20
        and not re.search(r"\b(todo|tbd|placeholder|lorem ipsum)\b", ctx[k], re.I)
        for k in CONTEXT_FIELDS)


def pair_errors(a, b, species):
    """Validate all marriage/partner links between two known profiles."""
    links = [(p, q, l) for p, q in ((a, b), (b, a))
             for l in romantic_links(p) if l.get("id") == q["id"]]
    if not links:
        return []
    prefix = f"{a['id']} / {b['id']}: "
    errors = []
    if a["id"] == b["id"]:
        return [prefix + "self relationship"]
    if not all(_adult(p, species) for p in (a, b)):
        errors.append(prefix + "romantic relationship requires canonical adults")
    kind = classification(a["identity"]["species"], b["identity"]["species"], species)
    if kind in {"unsupported", "excluded"}:
        errors.append(prefix + "species marriage/partnership excluded from authored library")
    if kind == "exceptional" and not all(
            RARE_ROLE in p["identity"].get("roles", []) for p in (a, b)):
        errors.append(prefix + "exceptional interspecies relationship requires explicit rare couple role")
    for p, q, link in links:
        relation = link["relation"]
        if relation not in ROMANTIC or not any(
                other.get("id") == p["id"] and other.get("relation") == relation
                for other in romantic_links(q)):
            errors.append(prefix + "nonreciprocal romantic relationship")
        if kind not in {"traditional", "excluded", "unsupported"} and not _context_valid(link):
            errors.append(prefix + "interspecies relationship needs cultural_context on both links")
        if kind == "exceptional" and p["identity"]["species"] == "high_elf":
            ctx = link.get("cultural_context") or {}
            codes = ctx.get("consequence_codes", []) if isinstance(ctx, dict) else []
            if not isinstance(codes, list) or not codes or any(not isinstance(code, str) or code not in HIGH_ELF_CONSEQUENCES for code in codes):
                errors.append(prefix + "high elf interspecies marriage requires explicit social exclusion consequence")
    return list(dict.fromkeys(errors))


def relationship_errors(profiles, species):
    """Require every authored romantic relationship to resolve within the unit/population."""
    errors = []
    seen = set()
    for cid, p in profiles.items():
        for link in romantic_links(p):
            target = link.get("id")
            if target not in profiles or target == cid:
                errors.append(f"{cid}: unresolved or self romantic relationship: {target}")
                continue
            key = frozenset((cid, target))
            if key not in seen:
                seen.add(key)
                errors.extend(pair_errors(p, profiles[target], species))
    return errors


def require_relationships(profiles, species):
    errors = relationship_errors(profiles, species)
    if errors:
        raise ValueError("; ".join(errors))
