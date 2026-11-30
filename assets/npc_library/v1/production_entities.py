"""Entity classes, age classes and library pack definitions (NPC-12, NPC-13). Pure stdlib, no library imports.

An absent identity.entity_class means humanoid; an absent identity.age_class means mortal. Peoples outside
rules/species.json ('pack:<name>') and nonhuman kinds ('kind:<name>') are defined in packs.json, library-only and
never deployable; an id missing there fails closed.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENTITY_CLASSES = ("humanoid", "nonhuman_intelligent", "animal", "familiar", "intelligent_monster", "creature", "spirit",
                  "divine", "construct", "shapeshifter")
PERSON_CLASSES = frozenset({"humanoid", "nonhuman_intelligent", "intelligent_monster", "shapeshifter", "divine"})
# Policy (2026-11-25): personality and anti-sameness checks apply to every intelligent class, spirits included;
INTELLIGENT_CLASSES = PERSON_CLASSES | {"spirit"}
BEAST_CLASSES = frozenset({"animal", "familiar", "creature"})
NO_ROMANCE_CLASSES = BEAST_CLASSES | {"construct"}
CANONICAL_CLASSES = frozenset({"humanoid", "nonhuman_intelligent", "intelligent_monster", "shapeshifter"})
AGE_CLASSES = ("mortal", "long_lived", "ageless", "undying")
HUMANOID_FORMS = frozenset({None, "humanoid"})
PG_ONLY_FORMS = frozenset({"beast", "monstrous", "object", "elemental", "incorporeal", "amorphous"})
LONG_LIVED_YEARS = 150


def entity_class(profile):
    return (profile.get("identity") or {}).get("entity_class") or "humanoid"


def age_floor(profile):
    """Years below which a being is never adult. 18 for every class that can take a humanoid or person-like form;
    animals, familiars and creatures mature by their kind (they are PG-only and never carry romance)."""
    return 0 if entity_class(profile) in BEAST_CLASSES else 18


def pg_only(profile):
    """Animal-like, object-like or otherwise nonhumanoid designs are PG only (category standards 38, 39, 42, 43)."""
    form = (profile.get("appearance") or {}).get("physical_form")
    return entity_class(profile) in NO_ROMANCE_CLASSES or form in PG_ONLY_FORMS


def load_packs(root=ROOT):
    data = json.loads((Path(root) / "packs.json").read_text(encoding="utf-8"))
    if data.get("version") != 1 or data.get("deployable") is not False:
        raise ValueError("packs.json must be version 1 and deployable false")
    for group in ("packs", "kinds"):
        for name, row in data[group].items():
            life = row.get("lifespan") or {}
            if (not set(row.get("entity_classes", ())) or not set(row["entity_classes"]) <= set(ENTITY_CLASSES)
                    or type(life.get("adult_at")) is not int or not isinstance(row.get("anatomy"), str)
                    or not (life.get("years") is None or type(life["years"]) is int)):
                raise ValueError(f"invalid {group} definition: {name}")
    return data


def maturity_rules(species, root=ROOT):
    """Canonical species plus library packs and kinds, keyed by the value written in identity.species."""
    out = dict(species)
    data = load_packs(root)
    for name, row in data["packs"].items():
        out["pack:" + name] = {**row, "requires": ["species:" + name], "deployable": False, "library_only": True}
    for name, row in data["kinds"].items():
        out["kind:" + name] = {**row, "requires": list(row.get("requires", ())), "deployable": False, "library_only": True}
    return out


def entity_findings(profile, rules):
    """Hard errors for species/pack/kind mapping, entity class, age class and class-specific rating limits."""
    idn, app = profile["identity"], profile.get("appearance") or {}
    cls, sid = entity_class(profile), idn["species"]
    tags = set(idn.get("placement", {}).get("requires", ()))
    row = rules.get(sid)
    out = []
    if row is None:
        if sid.startswith(("pack:", "kind:")):
            return [f"species {sid} has no definition in packs.json (unknown packs and kinds fail closed)"]
        return [f"species '{sid}' is not in rules/species.json (use an id, 'pack:<name>' or 'kind:<name>' from packs.json)"]
    if set(row.get("requires", ())) - tags:
        out.append(f"species {sid} needs {sorted(set(row['requires']) - tags)} in placement.requires")
    allowed = set(row.get("entity_classes") or CANONICAL_CLASSES)
    if cls not in allowed:
        out.append(f"entity class {cls} is not allowed for {sid} (allowed: {', '.join(sorted(allowed))})")
    if "ageless" in tags:
        out.append("'ageless' is not a placement tag: use identity.age_class with identity.age_basis")
    ac = idn.get("age_class") or "mortal"
    years = (row.get("lifespan") or {}).get("years")
    if years is None and ac not in ("ageless", "undying"):
        out.append(f"{sid} has no natural lifespan: identity.age_class must be ageless or undying")
    if ac in ("mortal", "long_lived") and years is not None and idn["age"] > years * 1.25:
        out.append(f"age {idn['age']} exceeds a {sid} lifespan of {years}; only a being whose nature has no lifespan "
                   "takes age_class ageless or undying (AUTHORING.md ageless rule)")
    if ac == "long_lived" and years is not None and years < LONG_LIVED_YEARS:
        out.append(f"age_class long_lived needs a people living {LONG_LIVED_YEARS}+ years; {sid} lives {years}")
    if ac == "ageless" and not (cls in {"spirit", "divine", "construct"} or years is None):
        out.append("age_class ageless is for spirits, divine beings, constructs or a kind without natural lifespan")
    if ac == "undying" and not (sid == "vampire" or "undead" in tags or cls in {"spirit", "divine"}):
        out.append("age_class undying needs a vampire, the undead prerequisite, or a spirit or divine being")
    ratings = [profile.get("rating")] + [v.get("rating") for v in (profile.get("visuals") or {}).get("variants", [])]
    if pg_only(profile) and any(r != "PG" for r in ratings):
        out.append(f"{cls} ({app.get('physical_form') or 'humanoid'} form) is PG only: the character and every variant")
    if cls == "shapeshifter":
        names = [f.get("name", "").casefold() for f in profile.get("forms", [])]
        if len(set(names)) != len(names):
            out.append("shapeshifter forms need distinct names")
        if any(f.get("look") == app.get("look") and f.get("physical_form") == app.get("physical_form", "humanoid")
               for f in profile.get("forms", [])):
            out.append("each alternative form needs its own look (it repeats the primary form)")
    return out
