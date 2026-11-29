"""Typed production constraints. Unreviewed prose never authorizes production."""
from dataclasses import dataclass, replace, asdict
from collections import Counter
from pathlib import Path
import hashlib
import json
import sqlite3
import re
import unicodedata

from production_demographics import extract


def normalize(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def digest(profile):
    """Character content hash: sha256 of the profile JSON (sorted keys, compact separators, `_*` keys
    dropped). Image progress (variant status and asset) is tracked by visual review records, not by
    the character review, so it is normalized out: generating an image never invalidates authoring."""
    body = {k: v for k, v in profile.items() if not k.startswith("_")}
    variants = body.get("visuals", {}).get("variants") if isinstance(body.get("visuals"), dict) else None
    if isinstance(variants, list):
        body = {**body, "visuals": {**body["visuals"], "variants": [
            {**v, "status": "not_generated", "asset": None} if isinstance(v, dict) and "status" in v else v
            for v in variants]}}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Predicate:
    field: str
    op: str
    value: object

    def __post_init__(self):
        if self.field not in {"identity.species", "identity.gender", "identity.age",
                              "identity.life_stage", "identity.kindred", "appearance.apparent_age", "rating",
                              "relationships.availability.status", "relationships.availability.interest",
                              "relationships.availability.presentation"}:
            raise ValueError("unsupported predicate field")
        if self.op not in {"eq", "in", "between", "gte"}:
            raise ValueError("unsupported predicate operator")
        if self.op in {"in", "between"}:
            if not isinstance(self.value, (list, tuple)) or not self.value:
                raise ValueError("predicate requires nonempty sequence")
            object.__setattr__(self, "value", tuple(self.value))
        if self.op == "between" and (len(self.value) != 2 or any(type(x) is not int for x in self.value) or self.value[0] > self.value[1]):
            raise ValueError("invalid predicate bounds")
        if self.op == "gte" and type(self.value) is not int:
            raise ValueError("invalid numeric predicate")

    def matches(self, profile):
        try:
            actual = profile
            for key in self.field.split("."):
                actual = actual[key]
            if self.op == "eq":
                return actual == self.value
            if self.op == "in":
                return actual in self.value
            if self.op == "between":
                return self.value[0] <= actual <= self.value[1]
            return actual >= self.value
        except (KeyError, TypeError, IndexError):
            return False


@dataclass(frozen=True)
class Quota:
    id: str
    minimum: int
    predicates: tuple = ()
    evidence: str = ""
    adult_only: bool = False
    minor_only: bool = False
    maximum: object = None      # optional cap from a source range ("70-80% male", "exactly N"); None = no cap

    def __post_init__(self):
        if self.adult_only and self.minor_only:
            raise ValueError("quota cannot require both adult and minor status")
        if self.maximum is not None and (type(self.maximum) is not int or self.maximum < self.minimum):
            raise ValueError("quota maximum must be an int >= minimum")

    @property
    def tokens(self):
        """Evidence tokens the same person must carry together ('a+b' is a joint token set)."""
        return tuple(t for t in self.evidence.split("+") if t)

    def eligible(self, profile, species=None):
        return (not self.adult_only or (species is not None and adult(profile, species))) and (not self.minor_only or (species is not None and household_minor(profile, species))) and all(p.matches(profile) for p in self.predicates)

    def matches(self, profile, review, species=None):
        return self.eligible(profile, species) and (
            all(t in review.get("evidence", ()) and evidence_supported(t, profile) for t in self.tokens))


@dataclass(frozen=True)
class Contract:
    id: str
    kind: str
    quantity: int
    unit: str
    requires: tuple
    motifs: tuple
    source_digest: str
    mandatory: tuple = ()
    quotas: tuple = ()
    reviewed: bool = False
    relationship_types: tuple = ()
    age_policy: str = "any"
    source_standard: str = ""
    source_line: int = 0
    motif_minimums: tuple = ()
    conditional_modes: tuple = ()
    conditional_mode: str = ""
    # People-unit reciprocal link requirement: (((mine, theirs), ...), same_role, adult_counterpart) or ().
    people_relationship: tuple = ()
    notes: tuple = ()            # compiler notes (soft targets, unencodable words); never rules
    # Launch tier (NPC-32). `quantity`, `quotas` and `motif_minimums` are the launch-scale obligations once
    # production_launch.apply_launch has run; `expansion_quantity` is the catalogue qty (0: same as quantity).
    # `source_digest` stays the approved expansion revision: character and pair reviews bind to it, and launch
    # scaling changes only cohort obligations, never an individual rule. `launch_digest` binds a launch approval.
    expansion_quantity: int = 0
    launch_digest: str = ""
    launch_status: str = "identical"   # identical | approved | pending | deferred | invalid
    launch_reviewed: bool = True
    launch_motifs: tuple = ()


# Explicit relationship vocabulary for all source pair classifications.
# These are proposed executable representations; they do not approve a role.
COUPLE = (("spouse", "spouse"), ("partner", "partner"))
MARRIED = (("spouse", "spouse"),)
PAIR_TYPES = {
    "s33-married-couple-established-partnership": COUPLE,
    "s33-same-sex-married-couple": MARRIED,
    "s33-long-term-unmarried-couple": (("partner", "partner"),),
    "s33-elderly-married-couple": MARRIED,
    "s33-recently-married-couple": MARRIED,
    "s33-twin-siblings": (("sibling", "sibling"),),
    "s42-same-sex-innkeeping-couple": COUPLE,
    "s42-elderly-same-sex-adventuring-couple": COUPLE,
    "s42-mixed-species-married-couple": MARRIED,
    "s44-married-adventuring-couple": MARRIED,
    "s44-long-distance-couple": COUPLE,
    "s44-couple-from-rival-noble-houses": COUPLE,
    "s44-couple-from-rival-species-communities": COUPLE,
    "s44-former-enemies-who-became-friends": (("friend", "friend"),),
    "s44-adventurers-with-a-deep-personal-friendship": (("friend", "friend"),),
    "s44-mentor-and-former-student": (("mentor", "former_student"),),
    "s44-business-partners-with-a-long-rivalry": (("business_partner", "business_partner"),),
    "s44-former-party-members-with-unresolved-conflict": (("former_party_member", "former_party_member"),),
}


CONDITIONAL_ROLES = frozenset({"s33-maid", "s11-town-council-member"})
APPARENT_ADULT_FLOOR = Predicate("appearance.apparent_age", "gte", 20)


def _canonical_species(root):
    for base in (Path(root).resolve(), *Path(root).resolve().parents):
        path = base / "rules" / "species.json"
        if path.exists():
            return frozenset(json.loads(path.read_text(encoding="utf-8"))["species"])
    return frozenset()


def _domain(p):
    """(value set or None, (low, high) or None) admitted by one predicate."""
    if p.op == "eq":
        return frozenset([p.value]), None
    if p.op == "in":
        return frozenset(p.value), None
    if p.op == "between":
        return None, tuple(p.value)
    return None, (p.value, float("inf"))


def predicate_implies(p, q):
    """True when every profile satisfying p also satisfies q (same field only)."""
    if p.field != q.field:
        return False
    (ps, pr), (qs, qr) = _domain(p), _domain(q)
    if qs is not None:
        return ps is not None and ps <= qs
    if pr is None:
        return ps is not None and all(isinstance(v, (int, float)) and qr[0] <= v <= qr[1] for v in ps)
    return qr[0] <= pr[0] and pr[1] <= qr[1]


def _implied(q, preds):
    return any(predicate_implies(p, q) for p in preds)


EVIDENCE_ALIASES = {"reviewed_attractive": "reviewed_attractive_presentation"}   # same meaning, older spelling


def quota_subsumes(b, n, mandatory=(), age_policy="any"):
    """Quota b (with the role's mandatory rules) already enforces quota n."""
    return (b.minimum >= n.minimum and all(_implied(p, b.predicates + tuple(mandatory)) for p in n.predicates)
            and {EVIDENCE_ALIASES.get(t, t) for t in n.tokens} <= {EVIDENCE_ALIASES.get(t, t) for t in b.tokens}
            and (n.maximum is None or (b.maximum is not None and b.maximum <= n.maximum))
            and (not n.adult_only or b.adult_only or age_policy == "adult")
            and (not n.minor_only or b.minor_only or age_policy == "minor"))


def _merge_rules(mandatory, quotas, new_mandatory, new_quotas, age_policy, people):
    """Add rules unless an existing rule already enforces them. Never removes or weakens a rule."""
    for raw in new_mandatory:
        p = raw if isinstance(raw, Predicate) else Predicate(**{k: raw[k] for k in ("field", "op", "value")})
        if not _implied(p, mandatory):
            mandatory += (p,)
    for raw in new_quotas:
        q = raw if isinstance(raw, Quota) else Quota(
            raw["id"], raw["minimum"], tuple(Predicate(**{k: p[k] for k in ("field", "op", "value")}) for p in raw["predicates"]),
            raw.get("evidence", ""), raw.get("adult_only", False), raw.get("minor_only", False), raw.get("maximum"))
        if q.adult_only and age_policy == "adult":
            q = replace(q, adult_only=True)
        if any(quota_subsumes(b, q, mandatory, age_policy) for b in quotas):
            continue
        if not q.evidence and all(_implied(p, mandatory) for p in q.predicates) and q.minimum <= people:
            continue                     # every member already satisfies it
        ids = {b.id for b in quotas}
        qid = q.id
        while qid in ids:
            qid += "_x"
        quotas += (replace(q, id=qid),)
    return mandatory, quotas


def load_contracts(root, *, apply_reviews=True, curated=True, scope="launch"):
    """Compile every role contract. `curated=False` omits contracts/demographic_rules.json (used to prune it).

    scope="launch" (the default, the executable contracts) scales each approved contract to its role's launch_qty
    and launch_motifs from role_catalog.json (NPC-32; production_launch). scope="expansion" returns the full-scale
    contracts (catalogue qty), archived in contracts/expansion/compiled.json. apply_reviews=False is always full scale."""
    if scope not in ("launch", "expansion"):
        raise ValueError("unknown contract scope: " + str(scope))
    result = {}
    package = json.loads((Path(root) / "contracts" / "motif_multiplicities.json").read_text(encoding="utf-8"))
    if package.get("version") != 1:
        raise ValueError("unsupported motif multiplicity version")
    multiplicities = {}
    for row in package["roles"]:
        if row["id"] in multiplicities or type(row["minimum"]) is not int or row["minimum"] < 2:
            raise ValueError("invalid or duplicate motif multiplicity: " + row["id"])
        multiplicities[row["id"]] = row
    demographic_path = Path(root) / "contracts" / "demographic_rules.json"
    demographic_package = json.loads(demographic_path.read_text(encoding="utf-8"))
    if demographic_package.get("version") != 1:
        raise ValueError("unsupported demographic rule version")
    demographic_rules, category_rules = {}, {}
    for row in demographic_package["roles"] if curated else ():
        if row["id"] in demographic_rules:
            raise ValueError("duplicate demographic role: " + row["id"])
        demographic_rules[row["id"]] = row
    for row in demographic_package.get("category_rules", []) if curated else ():
        # Category-level targets mapped to roles: one entry per (role, category sentence).
        category_rules.setdefault(row["id"], []).append(row)
    canonical = _canonical_species(root)
    for name in ("01-10", "11-20", "21-30", "31-40", "41-46"):
        package = json.loads((Path(root) / "contracts" / (name + ".json")).read_text())
        for section in package["sections"]:
            for row in section["roles"]:
                rid = row["id"]
                if rid in result:
                    raise ValueError("duplicate contract: " + rid)
                if row["qty"] < 1 or row["unit"] not in {"people", "pairs"}:
                    raise ValueError("invalid quantity/unit: " + rid)
                # Bound to this role's own source row and its category context, not the whole category
                # file, so editing one role's standard invalidates only that role (NPC-16).
                raw = json.dumps({"section": section["number"], "context": section["category_context"],
                                  "role": {k: v for k, v in row.items() if k not in ("source_line", "review_status")}},
                                 sort_keys=True)
                quotas = ()
                mandatory = ()
                age_policy = "any"
                # Explicit category-wide policies, not inferred from role titles.
                number = section["number"]
                if number in (set(range(1, 33)) | {34, 36, 37, 38, 39, 40, 41, 42, 44, 45, 46}) or (number == 33 and row["apparent_age_guidance"].endswith(" adults") and " or " not in row["apparent_age_guidance"]):
                    age_policy = "adult"
                if number in (set(range(13, 33)) | {34, 36, 37, 38, 39, 40, 41, 42, 44, 45, 46}) or (number == 33 and age_policy == "adult"):
                    mandatory = (Predicate("appearance.apparent_age", "gte", 20),)
                guidance = row["apparent_age_guidance"]
                if number in {6, 8, 9} and ("minor or adult" in guidance or "adult or minor" in guidance or "default adult" in guidance):
                    # Default-adult guidance is not an absolute exclusion of minors.
                    age_policy = "mixed_age"
                    mandatory = ()
                if number in {20, 21, 24} and guidance == "Explicit adult 20–35 or minor 8–17":
                    age_policy = "mixed_family"
                    mandatory = ()
                special_minors = {"s38-goblin-child", "s40-villains-younger-child", "s41-reincarnated-child-prodigy"}
                unbounded_minors = {"s08-younger-prince", "s08-younger-princess", "s08-child-prince-princess",
                                    "s09-noble-younger-son", "s09-noble-younger-daughter", "s09-noble-child"}
                if rid in unbounded_minors or rid == "s22-shopkeepers-younger-child":
                    age_policy = "minor"
                    low = 8 if rid == "s22-shopkeepers-younger-child" else 0
                    mandatory = (Predicate("identity.age", "between", (0, 17)),
                                 Predicate("appearance.apparent_age", "between", (low, 17)),
                                 Predicate("identity.life_stage", "in", ("child", "adolescent")),
                                 Predicate("rating", "eq", "PG"))
                if number == 35 or rid in special_minors or (number == 33 and re.fullmatch(r"\d+–\d+ minors", row["apparent_age_guidance"])):
                    age_policy = "minor"
                    match = re.fullmatch(r"(\d+)–(\d+)(?: minors)?", row["apparent_age_guidance"])
                    if not match:
                        raise ValueError("unrecognized explicit child age cohort: " + rid)
                    low, high = map(int, match.groups())
                    if not 0 <= low <= high < 18:
                        raise ValueError("invalid child age cohort: " + rid)
                    mandatory = (Predicate("identity.age", "between", (0, 17)),
                                 Predicate("appearance.apparent_age", "between", (low, high)),
                                 Predicate("identity.life_stage", "in", ("child", "adolescent")),
                                 Predicate("rating", "eq", "PG"))
                    if rid == "s38-goblin-child":
                        mandatory += (Predicate("identity.species", "eq", "goblin"),)
                if row["unit"] == "pairs":
                    age_policy = "twins" if rid == "s33-twin-siblings" else "adult"
                    if rid != "s33-twin-siblings":
                        mandatory = tuple(dict.fromkeys(mandatory + (Predicate("appearance.apparent_age", "gte", 20),)))
                if rid in {"s01-guild-receptionist", "s01-senior-guild-receptionist"}:
                    senior = rid == "s01-senior-guild-receptionist"
                    quotas = (Quota("adult_receptionist_presentation", 20 if senior else 39,
                                    (Predicate("identity.gender", "in", ("female", "woman")),
                                     Predicate("identity.age", "gte", 18),
                                     Predicate("appearance.apparent_age", "between", (28, 36) if senior else (20, 28)),
                                     Predicate("identity.life_stage", "in", ("young_adult", "adult", "middle_aged", "elder"))),
                                    "reviewed_beautiful_presentation"),)
                    from production_romance import receptionist_minimum, EVIDENCE
                    quotas += (Quota("attractive_open_single_receptionist", receptionist_minimum(row["qty"]),
                                     (Predicate("identity.gender", "in", ("female", "woman")),
                                      Predicate("appearance.apparent_age", "between", (28, 36) if senior else (20, 28)),
                                      Predicate("relationships.availability.status", "eq", "single"),
                                      Predicate("relationships.availability.interest", "eq", "open"),
                                      Predicate("relationships.availability.presentation", "eq", "attractive")),
                                     EVIDENCE, adult_only=True),)
                # Section 37 explicitly assigns canonical species to named societies.
                fixed_groups = {
                    "elven": ("wood_elf", "high_elf", "dark_elf"), "dwarven": ("dwarf",),
                    "orc": ("orc",), "beastkin": ("beastkin",), "goblin": ("goblin",),
                    "hobgoblin": ("pack:hobgoblin",), "giantkin": ("giantkin",),
                    "gnome": ("gnome",), "halfling": ("halfling",), "lizardfolk": ("lizardfolk",),
                    "dragonkin": ("drakekin",), "merfolk": ("merfolk",), "fairy": ("fae",),
                    "dryad": ("pack:dryad",), "demonkin": ("demonkin",), "vampire": ("vampire",),
                }
                fixed = fixed_groups.get(rid.split("-")[1]) if number == 37 else None
                if number == 38 and (row["species_guidance"] in {"goblin", "orc"} or
                                     row["species_guidance"].startswith("pack:")):
                    fixed = (row["species_guidance"],)
                if rid == "s28-mermaid-merman-diplomat":
                    fixed = ("merfolk",)
                if fixed:
                    mandatory += (Predicate("identity.species", "in", fixed),)
                female = Predicate("identity.gender", "in", ("female", "woman"))
                male = Predicate("identity.gender", "in", ("male", "man"))
                if rid in {"s37-dwarven-clan-matriarch", "s37-orc-clan-matriarch",
                           "s33-single-mother", "s33-adult-daughter", "s33-younger-daughter",
                           "s33-aunt", "s33-niece", "s41-princess-obsessed-with-adventure"}:
                    mandatory += (female,)
                if rid in {"s33-single-father", "s33-adult-son", "s33-younger-son",
                           "s33-uncle", "s33-nephew"}:
                    mandatory += (male,)
                if rid == "s01-adventurers-guild-master-mistress":
                    quotas += (Quota("former_adventurer", 18, evidence="reviewed_former_adventurer"),)
                if rid == "s02-mages-guild-master":
                    quotas += (Quota("female_leader", 1, (female,)), Quota("male_leader", 1, (male,)))
                if rid == "s15-village-healer":
                    quotas += (Quota("compassionate_adult_women", 5, (female,
                        Predicate("identity.life_stage", "in", ("young_adult", "adult", "middle_aged", "elder"))),
                        "reviewed_compassionate"),)
                    age_policy = "adult"
                if rid == "s34-town-matchmaker":
                    quotas += (Quota("women", 5, (female,)), Quota("men", 1, (male,)))
                if rid in {"s37-dwarven-clan-heir", "s37-demonkin-noble", "s37-vampire-noble"}:
                    quotas += (Quota("women", row["qty"] // 2, (female,)), Quota("men", row["qty"] // 2, (male,)))
                if rid in {"s37-beastkin-village-chief", "s37-beastkin-clan-elder",
                           "s37-beastkin-merchant", "s37-beastkin-artisan", "s37-beastkin-ranger"}:
                    quotas += tuple(Quota("kindred_" + k, 1, (Predicate("identity.kindred", "eq", k),))
                                    for k in ("wolf", "cat", "fox", "hare"))
                if rid == "s08-beloved-aristocratic-princess-adventurer":
                    if row["qty"] != 1 or "Adult human princess, apparent 22–28" not in section["category_context"]:
                        raise ValueError("signature princess source changed")
                    mandatory += (female, Predicate("identity.species", "eq", "human"),
                                  Predicate("appearance.apparent_age", "between", (22, 28)))
                    age_policy = "adult"
                    quotas += tuple(Quota(key, 1, evidence=evidence, adult_only=True) for key, evidence in (
                        ("signature_original_identity", "reviewed_original_signature_identity"),
                        ("signature_public_private_contrast", "reviewed_signature_public_private_contrast"),
                        ("signature_supported_prestige", "reviewed_signature_canonical_rank_and_competence"),
                    ))
                if rid == "s41-princess-obsessed-with-adventure":
                    quotas += (Quota("attractive_adult_women", 16, (female,
                        Predicate("appearance.apparent_age", "between", (20, 35))), "reviewed_attractive_presentation"),)
                # Deterministic extraction from the role's own row (NPC-18..NPC-21), then curated rules.
                extracted = extract(number, row, context=section["category_context"], canonical=canonical,
                                    conditional=rid in CONDITIONAL_ROLES)
                mandatory, quotas = _merge_rules(mandatory, quotas, extracted["mandatory"], extracted["quotas"],
                                                 age_policy, row["qty"] * (2 if row["unit"] == "pairs" else 1))
                people_rel = extracted["people_relationship"]
                people_relationship = ((tuple(tuple(t) for t in people_rel["types"]), people_rel["same_role"],
                                        people_rel["adult_counterpart"]) if people_rel else ())
                notes = tuple(extracted["notes"])
                demographic = demographic_rules.pop(rid, None)
                for crow in category_rules.pop(rid, []):
                    if crow["source_evidence"] not in section["category_context"]:
                        raise ValueError("stale category demographic source: " + rid)
                    mandatory, quotas = _merge_rules(mandatory, quotas, crow.get("mandatory", []), crow.get("quotas", []),
                                                     age_policy, row["qty"] * (2 if row["unit"] == "pairs" else 1))
                if demographic:
                    if demographic["source_evidence"] not in row["specific_standard"]:
                        raise ValueError("stale demographic source: " + rid)
                    mandatory, quotas = _merge_rules(mandatory, quotas, demographic.get("mandatory", []),
                                                     demographic.get("quotas", []), age_policy,
                                                     row["qty"] * (2 if row["unit"] == "pairs" else 1))
                    if len({q.id for q in quotas}) != len(quotas) or any(type(q.minimum) is not int or not 1 <= q.minimum <= row["qty"] * (2 if row["unit"] == "pairs" else 1) for q in quotas):
                        raise ValueError("invalid demographic quota: " + rid)
                if age_policy == "mixed_family":
                    # Source describes these counts as proposed. Preserve the proposal for
                    # review rather than silently approve it.
                    quotas += (
                        Quota("family_adults", row["qty"] // 2, (Predicate("appearance.apparent_age", "between", (20, 35)),), adult_only=True),
                        Quota("family_minors", row["qty"] // 2, (Predicate("appearance.apparent_age", "between", (8, 17)),), minor_only=True),
                    )
                if rid in {"s33-older-sibling", "s33-younger-sibling", "s33-cousin", "s33-niece", "s33-nephew"}:
                    age_policy = "mixed_household"
                    age_match = re.fullmatch(r"(\d+)–(\d+) adults or (\d+)–(\d+) minors", row["apparent_age_guidance"])
                    if not age_match:
                        raise ValueError("invalid mixed household age cohort: " + rid)
                    al, ah, ml, mh = map(int, age_match.groups())
                    adults = {"s33-older-sibling": 5, "s33-younger-sibling": 4, "s33-cousin": 5,
                              "s33-niece": 3, "s33-nephew": 3}[rid]
                    quotas += (
                        Quota("household_adults", adults, (Predicate("appearance.apparent_age", "between", (al, ah)),), adult_only=True),
                        Quota("household_minors", row["qty"] - adults, (Predicate("appearance.apparent_age", "between", (ml, mh)),), minor_only=True),
                    )
                multiplicity = multiplicities.pop(rid, None)
                if multiplicity and multiplicity["evidence"] not in row["specific_standard"]:
                    raise ValueError("stale motif multiplicity source: " + rid)
                motif_minimums = (multiplicity["minimum"] if multiplicity else 1,) * len(row["motifs"])
                conditional_modes = ()
                if rid == "s33-maid":
                    if len(row["motifs"]) != 12 or row["qty"] != 20 or "Cover eight young adult motifs twice" not in row["specific_standard"]:
                        raise ValueError("maid conditional rule source changed")
                    motif_minimums = (2,) * 8 + (1,) * 4
                    conditional_modes = ("mixed_service", "female_service")
                    quotas += (Quota("attractive_young_adult_women", 16, (female,
                               Predicate("appearance.apparent_age", "between", (20, 28))),
                               "reviewed_attractive_presentation", True),
                               # "plus two experienced women" holds in both conditional modes.
                               Quota("experienced_women", 2, (female,), "reviewed_experienced_in_role", True))
                if rid == "s11-town-council-member":
                    conditional_modes = ("double_if_feasible", "single_with_justification")
                if age_policy == "adult" and not _implied(APPARENT_ADULT_FLOOR, mandatory):
                    # NPC-19: every adult-only role in all 46 categories requires apparent age 20+. A floor only:
                    # narrower role brackets stay as they are.
                    mandatory += (APPARENT_ADULT_FLOOR,)
                if sum(motif_minimums) > row["qty"]:
                    raise ValueError("motif obligations exceed role capacity: " + rid)
                relations = PAIR_TYPES.get(rid, ())
                if row["unit"] == "pairs" and not relations:
                    raise ValueError("pair requires an explicit relationship definition: " + rid)
                # Include compiled rules as well as source data in the revision.
                revision = hashlib.sha256(json.dumps({
                    "source": raw, "age_policy": age_policy,
                    "mandatory": [asdict(p) for p in mandatory],
                    "quotas": [asdict(q) for q in quotas], "relationships": relations,
                    "motif_minimums": motif_minimums, "conditional_modes": conditional_modes,
                    **({"people_relationship": people_relationship} if people_relationship else {}),
                }, sort_keys=True).encode()).hexdigest()
                result[rid] = Contract(rid, section["kind"], row["qty"], row["unit"],
                                       tuple(row["requires"]), tuple(row["motifs"]),
                                       revision, mandatory=mandatory, quotas=quotas,
                                       relationship_types=relations, age_policy=age_policy,
                                       source_standard=row["specific_standard"], source_line=row["source_line"],
                                       motif_minimums=motif_minimums, conditional_modes=conditional_modes,
                                       people_relationship=people_relationship, notes=notes)
    if multiplicities:
        raise ValueError("unknown motif multiplicity roles: " + str(sorted(multiplicities)))
    if demographic_rules or category_rules:
        raise ValueError("unknown demographic roles: " + str(sorted(demographic_rules) + sorted(category_rules)))
    if not apply_reviews:
        return result
    # Reviewed overlays are explicit, version-bound and never inferred from prose.
    directory = Path(root) / "contracts" / "executable"
    seen = set()
    STALE.clear()
    inherited = {}
    for path in sorted(directory.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("version") != 1:
            raise ValueError("unsupported executable contract version")
        for row in data["roles"]:
            rid = row["id"]
            if rid in seen or rid not in result:
                raise ValueError("duplicate or unknown executable role: " + rid)
            seen.add(rid)
            c = result[rid]
            if row["source_digest"] != c.source_digest:
                STALE[rid] = "source role row, category context or compiled rules changed"
                continue
            if rid not in inherited:
                inherited.update(inherited_standards(root))
            if row.get("inherited_standards") != inherited[rid]:
                # An inherited standard changed: only the contracts that inherit it fall back to unreviewed.
                STALE[rid] = "inherited standards changed or missing"
                continue
            if not row.get("author") or not row.get("reviewer") or row["author"] == row["reviewer"]:
                raise ValueError("independent contract review required: " + rid)
            if row.get("status") != "approved" or not row.get("reviewed_at"):
                raise ValueError("unapproved executable contract: " + rid)
            evidence = row.get("source_rule_evidence")
            if not isinstance(evidence, dict) or any(not isinstance(evidence.get(k), str) or not evidence[k].strip() for k in REVIEW_DIMENSIONS):
                raise ValueError("missing independently reviewed rule evidence: " + rid)
            c = resolve_conditional(c, row.get("conditional_mode", ""), row.get("conditional_evidence", ""))
            mandatory = tuple(Predicate(**p) for p in row["mandatory"])
            quotas = tuple(Quota(q["id"], q["minimum"], tuple(Predicate(**p) for p in q["predicates"]),
                                 q.get("evidence", ""), q.get("adult_only", False), q.get("minor_only", False),
                                 q.get("maximum")) for q in row["quotas"])
            if len({q.id for q in quotas}) != len(quotas) or any(type(q.minimum) is not int or not 0 <= q.minimum <= c.quantity for q in quotas):
                raise ValueError("invalid quota: " + rid)
            if any(p not in mandatory for p in c.mandatory):
                raise ValueError("cannot remove established mandatory rule: " + rid)
            if any(q not in quotas for q in c.quotas):
                raise ValueError("cannot remove established quota: " + rid)
            relations = tuple(tuple(p) for p in row.get("relationship_types", []))
            if c.unit == "pairs" and (not relations or any(len(p) != 2 or not all(isinstance(x, str) and x for x in p) for p in relations)):
                raise ValueError("pair contract needs explicit reciprocal types: " + rid)
            if c.unit == "pairs" and not set(relations) <= set(c.relationship_types):
                raise ValueError("pair review contradicts explicit relationship definition: " + rid)
            minima = tuple(row.get("motif_minimums", c.motif_minimums))
            if len(minima) != len(c.motifs) or any(type(n) is not int or n < base for n, base in zip(minima, c.motif_minimums)) or sum(minima) > c.quantity:
                raise ValueError("invalid or weakened motif minimums: " + rid)
            # A change to the executable rules also invalidates character approvals.
            revision = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
            result[rid] = replace(c, mandatory=mandatory, quotas=quotas, reviewed=True,
                                  relationship_types=relations, source_digest=revision, motif_minimums=minima)
    if scope == "expansion":
        return {rid: replace(c, expansion_quantity=c.quantity, launch_digest=c.source_digest,
                             launch_motifs=tuple(range(len(c.motifs)))) for rid, c in result.items()}
    LAUNCH_PENDING.clear()
    from production_launch import apply_launch, load_approvals
    path = Path(root) / "role_catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    result, pending = apply_launch(result, catalog, load_approvals(root))
    LAUNCH_PENDING.update(pending)
    return result


STALE = {}          # role -> reason, filled by load_contracts: approvals that no longer bind
LAUNCH_PENDING = {}  # role -> reason, filled by load_contracts: launch contracts awaiting independent re-approval


def launch_refusal(contract, held):
    """Why a role may not be reserved at launch (NPC-32), or None. `held`: approved holders plus open reservations."""
    q = contract.quantity
    expansion = getattr(contract, "expansion_quantity", 0) or q
    if q == 0:
        return (f"{contract.id}: deferred at launch (launch_qty 0; expansion target {expansion} is post-launch); "
                "reservation refused")
    if not getattr(contract, "launch_reviewed", True):
        return (f"{contract.id}: launch contract awaits independent re-approval "
                f"({LAUNCH_PENDING.get(contract.id, 'launch contract differs from its approval')}); reservation refused")
    if held >= q:
        return (f"{contract.id}: launch target already met ({held}/{q}); the remaining expansion target "
                f"{expansion} is post-launch; reservation refused")
    return None


MASTER_STANDARDS = "MASTER_GENERATION_STANDARDS.md"
RELATIONSHIP_STANDARDS = "RELATIONSHIP_STANDARDS.md"
RELATIONSHIP_SECTIONS = {33, 44}


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def inherited_standards(root):
    """role -> hashes of the standards it inherits: its category context, the master standards and,
    for pair and household roles, the relationship standards. Bound into every contract approval."""
    root = Path(root)
    read = lambda name: _sha((root / name).read_bytes()) if (root / name).exists() else None
    master, relations = read(MASTER_STANDARDS), read(RELATIONSHIP_STANDARDS)
    out = {}
    for name in ("01-10", "11-20", "21-30", "31-40", "41-46"):
        package = json.loads((root / "contracts" / (name + ".json")).read_text(encoding="utf-8"))
        for section in package["sections"]:
            for row in section["roles"]:
                h = {"category_context": _sha(section["category_context"]), "master_standards": master}
                if row["unit"] == "pairs" or section["number"] in RELATIONSHIP_SECTIONS:
                    h["relationship_standards"] = relations
                out[row["id"]] = h
    return out


REVIEW_DIMENSIONS = (
    "category_and_role_requirements", "demographics_and_maturity",
    "canonical_species_and_world_features", "motif_minimums_and_distinctness",
    "occupation_or_overlay_and_relationships", "naming_visuals_and_safety",
    "conditional_requirements_and_exclusions",
)


def conditional_source_flags(contract):
    """Review navigation only; never turn a word match into an executable rule."""
    source = contract.source_standard
    flags = []
    if re.search(r"\b(?:if|where|when|unless|otherwise)\b", source, re.I):
        flags.append("conditional_language")
    if re.search(r"\b(?:if|where|when|unless) (?:the )?(?:world|canonical|supported|enabled|the setting|setting|pack)\b", source, re.I):
        flags.append("world_or_feature_support")
    if re.search(r"\b(?:if|where) (?:feasible|possible|compatible)\b", source, re.I):
        flags.append("feasibility_or_compatibility")
    return flags


def review_packet(root, role):
    """Read-only review handoff. Never creates an approval or writes a file."""
    c = load_contracts(root, apply_reviews=False)[role]
    source = None
    context = None
    source_file = None
    for name in ("01-10", "11-20", "21-30", "31-40", "41-46"):
        path = Path(root) / "contracts" / (name + ".json")
        package = json.loads(path.read_text(encoding="utf-8"))
        for section in package["sections"]:
            for row in section["roles"]:
                if row["id"] == role:
                    source, context, source_file = row, section["category_context"], str(path.relative_to(root))
                    break
            if source is not None:
                break
        if source is not None:
            break
    if source is None:
        raise ValueError("missing source role: " + role)

    def draft(contract):
        return {"id": role, "source_digest": c.source_digest,
                "status": "pending_independent_review", "author": None, "reviewer": None,
                "reviewed_at": None, "conditional_mode": contract.conditional_mode,
                "conditional_evidence": "", "mandatory": [asdict(p) for p in contract.mandatory],
                "quotas": [asdict(q) for q in contract.quotas],
                "relationship_types": contract.relationship_types,
                "motif_minimums": contract.motif_minimums,
                "source_rule_evidence": {k: "" for k in REVIEW_DIMENSIONS}}

    def notes(contract):
        out = {"compiler_notes": list(contract.notes)}
        if contract.people_relationship:
            types, same, adult_cp = contract.people_relationship
            out["people_relationship"] = {"types": [list(t) for t in types], "same_role": same,
                                          "adult_counterpart": adult_cp}
        return out

    alternatives = {}
    for mode in c.conditional_modes:
        branch = resolve_conditional(c, mode, "draft branch only; not reviewed")
        alternatives[mode] = {"draft": draft(branch), "motifs": branch.motifs}
    return {"source_file": source_file, "source_role": source, "category_context": context,
            "draft": draft(c), "compiled": notes(c), "conditional_alternatives": alternatives,
            "conditional_source_flags": conditional_source_flags(c),
            "review_instructions": "Review every source requirement against the proposed rules, record exceptions and add any missing executable rules. Do not mark approved without independent evidence. Conditional alternatives require a documented applicable setting or feasibility determination."}


def resolve_conditional(c, mode, evidence):
    """Resolve a source-defined alternative only with independently reviewed evidence."""
    if not c.conditional_modes:
        if mode:
            raise ValueError("unexpected conditional mode: " + c.id)
        return c
    if mode not in c.conditional_modes or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("conditional role requires explicit mode and evidence: " + c.id)
    female = Predicate("identity.gender", "in", ("female", "woman"))
    male = Predicate("identity.gender", "in", ("male", "man"))
    if c.id == "s33-maid":
        if mode == "mixed_service":
            return replace(c, conditional_mode=mode, quotas=c.quotas + (
                Quota("service_women", 18, (female,)), Quota("service_men", 2, (male,))))
        return replace(c, conditional_mode=mode, mandatory=c.mandatory + (female,),
                       motifs=c.motifs[:10] + ("ordinary adult female house servant",
                                               "additional distinct ordinary adult female maid"))
    if c.id == "s11-town-council-member":
        if mode == "double_if_feasible":
            minima = (2,) * len(c.motifs)
            if sum(minima) > c.quantity:
                raise ValueError("conditional motif minimum exceeds role capacity")
            return replace(c, conditional_mode=mode, motif_minimums=minima)
        return replace(c, conditional_mode=mode)
    raise ValueError("unimplemented conditional role: " + c.id)


def conversion_status(contracts):
    from production_feasibility import infeasible_roles
    return {
        "roles": len(contracts),
        "coverage_slots": sum(c.quantity for c in contracts.values()),
        "expansion_slots": sum(c.expansion_quantity or c.quantity for c in contracts.values()),
        "reviewed": sum(c.reviewed for c in contracts.values()),
        "pending_independent_review": sum(not c.reviewed for c in contracts.values()),
        "explicit_maturity_policy": sum(c.age_policy != "any" for c in contracts.values()),
        "typed_individual_predicates": sum(bool(c.mandatory) for c in contracts.values()),
        "typed_cohort_quotas": sum(bool(c.quotas) for c in contracts.values()),
        "typed_pair_relationships": sum(bool(c.relationship_types) for c in contracts.values()),
        "multi_representative_roles": sum(any(n > 1 for n in c.motif_minimums) for c in contracts.values()),
        "required_motif_slots": sum(sum(c.motif_minimums) for c in contracts.values()),
        "conditional_roles": sorted(c.id for c in contracts.values() if c.conditional_modes),
        "unresolved_conditional_roles": sorted(c.id for c in contracts.values() if c.conditional_modes and not c.conditional_mode),
        "conditional_source_review_backlog": {c.id: conditional_source_flags(c) for c in contracts.values() if not c.reviewed and conditional_source_flags(c)},
        "pending_roles": sorted(c.id for c in contracts.values() if not c.reviewed),
        "people_unit_relationship_roles": sum(bool(c.people_relationship) for c in contracts.values()),
        "infeasible_roles": infeasible_roles(contracts),
    }


def adult(profile, species):
    i = profile["identity"]
    row = species.get(i["species"], {})
    maturity = row.get("lifespan", {}).get("adult_at")
    # Library kinds may set a higher apparent-age floor (packs.json maturity.min_apparent_age, e.g. succubi: 20).
    floor = max(18, (row.get("maturity") or {}).get("min_apparent_age") or 0)
    from production_entities import age_floor
    return (type(maturity) is int and i["age"] >= max(age_floor(profile), maturity)
            and profile["appearance"]["apparent_age"] >= floor
            and i["life_stage"] not in {"child", "adolescent"})


def household_minor(profile, species):
    try:
        i = profile["identity"]
        maturity = species.get(i["species"], {}).get("lifespan", {}).get("adult_at")
        # Species adulthood below 18 never authorizes treating an under-18 person as an adult.
        return (type(maturity) is int and 0 <= i["age"] < 18
                and 0 <= profile["appearance"]["apparent_age"] < 18
                and i["life_stage"] in {"child", "adolescent"}
                and profile["rating"] == "PG" and "orientation" not in i
                and all(v.get("rating") == "PG" for v in profile.get("visuals", {}).get("variants", [])))
    except (KeyError, TypeError):
        return False


# NPC-28 (owner-recommended character review rubric, adopted 2026-11-25): per-category maximum scores, total 100.
RUBRIC = {"role_and_trope": 15, "naming_and_species": 10, "appearance_and_demographics": 10,
          "personality_depth_and_consistency": 15, "historical_accuracy_and_continuity": 10,
          "household_and_relationships": 10, "story_hook_quality_and_factual_grounding": 10, "dialogue": 5,
          "routines_ambitions_and_independent_life": 5, "originality_and_diversity": 5, "technical_completeness": 5}
RUBRIC_APPROVE = 95
# Lower bound of each outcome band, highest first; below the last bound the character is regenerated.
RUBRIC_BANDS = ((95, "approved"), (90, "minor_corrections"), (80, "substantial_revision"), (0, "regenerate"))
# NPC-30: the approving bands. 100 is reachable only with every category at its maximum (exceptional in every
# category, not merely nothing found wrong): the maxima sum to exactly 100.
RUBRIC_GRADES = ((100, "exceptional"), (98, "outstanding"), (95, "excellent"))
assert sum(RUBRIC.values()) == 100, "rubric maxima must total 100 so that 100 means every category at its maximum"


def rubric_total(scores):
    """Total of a rubric score sheet; ValueError unless it holds exactly the RUBRIC categories, each an int in
    0..its maximum."""
    if not isinstance(scores, dict) or set(scores) != set(RUBRIC):
        missing, extra = sorted(set(RUBRIC) - set(scores or {})), sorted(set(scores or {}) - set(RUBRIC))
        raise ValueError(f"scores need exactly the rubric categories (missing {missing}, unknown {extra})")
    for k, v in scores.items():
        if type(v) is not int or not 0 <= v <= RUBRIC[k]:
            raise ValueError(f"score {k} must be an integer 0-{RUBRIC[k]}")
    return sum(scores.values())


def rubric_band(total):
    return next(band for floor, band in RUBRIC_BANDS if total >= floor)


def rubric_grade(total):
    """exceptional (100), outstanding (98-99), excellent (95-97); None below RUBRIC_APPROVE."""
    return next((g for floor, g in RUBRIC_GRADES if total >= floor), None)


def unresolved_findings(review):
    """Ids of findings not marked resolved, any severity (NPC-30: any unresolved confirmed defect blocks approval)."""
    rows = review.get("findings") or []
    return [str(f.get("id", "?")) for f in rows if not isinstance(f, dict) or f.get("resolved") is not True]


def rubric_approved(review):
    """A review approves only with a valid score sheet whose recorded total matches and reaches RUBRIC_APPROVE, and
    with no unresolved finding (NPC-30), whatever the score."""
    try:
        total = rubric_total(review.get("scores"))
    except ValueError:
        return False
    return review.get("score_total") == total and total >= RUBRIC_APPROVE and not unresolved_findings(review)


def review_current(profile, review, contracts):
    roles = profile["identity"]["roles"]
    return (profile.get("status") == "complete" and review.get("status") == "approved" and rubric_approved(review)
            and bool(review.get("reviewer")) and bool(review.get("timestamp"))
            and review.get("content_hash") == digest(profile)
            and review.get("contracts") == {rid: contracts[rid].source_digest for rid in roles})


def individual_errors(profile, contracts, species=None):
    i = profile["identity"]
    from production_romance import availability_errors
    errors = availability_errors(profile, species) if species is not None else []
    roles = i["roles"]
    if not roles or len(set(roles)) != len(roles):
        return ["missing or duplicate roles"]
    if roles[0] not in contracts or contracts[roles[0]].kind != "occupational":
        errors.append("primary role must be occupational")
    for rid in roles:
        c = contracts.get(rid)
        if c is None:
            errors.append("unknown role: " + rid)
            continue
        if rid == "s08-beloved-aristocratic-princess-adventurer" and roles[0] != rid:
            errors.append("signature princess requires exclusive primary role: " + rid)
        if set(c.requires) - set(i["placement"]["requires"]):
            errors.append("missing prerequisites: " + rid)
        if not all(p.matches(profile) for p in c.mandatory):
            errors.append("mandatory rule failed: " + rid)
        if species is not None and c.age_policy == "adult" and not adult(profile, species):
            errors.append("adult role requires canonical adulthood: " + rid)
        maturity = (species or {}).get(i.get("species"), {}).get("maturity") or {}
        if species is not None and maturity.get("adult_only") and not adult(profile, species):
            errors.append("species is adult-only (packs.json maturity): " + rid)
        if maturity.get("pg_only") and (profile.get("rating") != "PG" or any(
                v.get("rating") != "PG" for v in profile.get("visuals", {}).get("variants", []))):
            errors.append("species is PG only (packs.json maturity): " + rid)
        if c.age_policy == "mixed_age" and species is not None:
            if not (adult(profile, species) or household_minor(profile, species)):
                errors.append("mixed-age role requires canonical adult or PG minor: " + rid)
        if c.age_policy == "mixed_family" and species is not None:
            if not any(q.eligible(profile, species) for q in c.quotas if q.id in {"family_adults", "family_minors"}):
                errors.append("family role requires valid adult or PG minor cohort: " + rid)
        if c.age_policy == "mixed_household" and species is not None:
            if not any(q.eligible(profile, species) for q in c.quotas if q.id in {"household_adults", "household_minors"}):
                errors.append("mixed household role requires valid adult or PG minor cohort: " + rid)
        if c.age_policy == "minor":
            if species is not None and not household_minor(profile, species):
                errors.append("minor role requires canonical PG minor: " + rid)
            if "orientation" in i or any(v.get("rating") != "PG" for v in profile.get("visuals", {}).get("variants", [])):
                errors.append("minor role requires PG-only variants and no orientation: " + rid)
    return errors


def valid_pair(role, a, b, profiles, reviews, contracts, species, pair_review):
    if a == b or a not in profiles or b not in profiles:
        return False
    contract = contracts.get(role)
    if not contract or contract.unit != "pairs":
        return False
    if (pair_review.get("role") != role or pair_review.get("status") != "approved"
            or set(pair_review.get("members", ())) != {a, b}
            or not pair_review.get("reviewer") or not pair_review.get("timestamp")
            or pair_review.get("contract_hash") != contract.source_digest
            or not pair_review.get("relationship_evidence")):
        return False
    from production_relationships import pair_errors
    if pair_errors(profiles[a], profiles[b], species):
        return False
    observed = []
    twin_role = contract.age_policy == "twins" or role == "s33-twin-siblings"
    if role == "s42-mixed-species-married-couple" and profiles[a]["identity"]["species"] == profiles[b]["identity"]["species"]:
        return False
    if role in {"s33-same-sex-married-couple", "s42-same-sex-innkeeping-couple", "s42-elderly-same-sex-adventuring-couple"}:
        aliases = {"female": "female", "woman": "female", "male": "male", "man": "male"}
        ga = aliases.get(normalize(profiles[a]["identity"].get("gender", "")))
        gb = aliases.get(normalize(profiles[b]["identity"].get("gender", "")))
        if ga is None or ga != gb:
            return False
    if twin_role:
        pa, pb = profiles[a], profiles[b]
        if pa["identity"]["age"] != pb["identity"]["age"]:
            return False
        a_adult, b_adult = adult(pa, species), adult(pb, species)
        if a_adult != b_adult:
            return False
        if a_adult and not all(20 <= p["appearance"]["apparent_age"] <= 65 for p in (pa, pb)):
            return False
        if not a_adult and not all(
                p["identity"]["species"] in species and p["identity"]["age"] < 18 and 6 <= p["appearance"]["apparent_age"] < 18
                and p["identity"]["life_stage"] in {"child", "adolescent"}
                and p["rating"] == "PG" and "orientation" not in p["identity"]
                and all(v.get("rating") == "PG" for v in p.get("visuals", {}).get("variants", []))
                for p in (pa, pb)):
            return False
    for x, y in ((a, b), (b, a)):
        p = profiles[x]
        if (role not in p["identity"]["roles"] or (not twin_role and not adult(p, species))
                or individual_errors(p, contracts, species)
                or not review_current(p, reviews.get(x, {}), contracts)
                or pair_review.get("content_hashes", {}).get(x) != digest(p)):
            return False
        links = p["relationships"]["family"] + p["relationships"]["others"]
        types = {link["relation"] for link in links if link.get("id") == y and link.get("relation")}
        if not types:
            return False
        observed.append(types)
    return any((x in observed[0] and y in observed[1]) or (y in observed[0] and x in observed[1])
               for x, y in contract.relationship_types)


def pair_count(role, records, profiles, reviews, contracts, species):
    pairs = set()
    for row in records:
        members = row.get("members", ())
        if len(members) == 2 and valid_pair(role, *members, profiles, reviews, contracts, species, row):
            pairs.add(tuple(sorted(members)))
    if role == "s33-twin-siblings":
        adults = sum(adult(profiles[a], species) for a, b in pairs)
        return min(3, adults) + min(3, len(pairs) - adults)
    return len(pairs)


def cohort_deficits(contract, profiles, reviews, contracts, species):
    eligible = [(p, reviews.get(cid, {})) for cid, p in profiles.items()
                if contract.id in p["identity"]["roles"] and not individual_errors(p, contracts, species)
                and review_current(p, reviews.get(cid, {}), contracts)]
    return {q.id: max(0, q.minimum - sum((contract.age_policy != "adult" or adult(p, species)) and q.matches(p, r, species)
                                        for p, r in eligible)) for q in contract.quotas}


class ReservationStore:
    """SQLite transactions serialize reservations across local planner processes."""
    def __init__(self, path):
        self.db = sqlite3.connect(path, timeout=30, isolation_level=None)
        self.db.execute("""CREATE TABLE IF NOT EXISTS reservations (
            identity TEXT PRIMARY KEY, full_name TEXT NOT NULL UNIQUE,
            role TEXT NOT NULL, preferred_name TEXT NOT NULL,
            unit TEXT NOT NULL, pair_id TEXT, status TEXT NOT NULL,
            UNIQUE(role, preferred_name))""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS reservation_details (
            identity TEXT PRIMARY KEY, contract_hash TEXT NOT NULL, quota_ids TEXT NOT NULL,
            required_evidence TEXT NOT NULL)""")
        self.db.execute("""CREATE TABLE IF NOT EXISTS reservation_motifs (
            identity TEXT PRIMARY KEY, motif_index INTEGER NOT NULL CHECK(motif_index >= 0))""")
        # NPC-27 task D: the relationship status the plan reserved for an identity, where the plan records one.
        self.db.execute("""CREATE TABLE IF NOT EXISTS reservation_availability (
            identity TEXT PRIMARY KEY, status TEXT NOT NULL)""")

    def close(self):
        self.db.close()

    def availability(self):
        """identity -> reserved relationships.availability.status (only identities whose plan recorded one)."""
        return dict(self.db.execute("SELECT identity, status FROM reservation_availability"))

    def bind_availability(self, statuses):
        """Record the plan's relationships.availability.status for already reserved identities. A different existing
        binding is refused; an identity that was never reserved is refused."""
        self.db.execute("BEGIN IMMEDIATE")
        try:
            have, added = self.availability(), 0
            for cid, status in sorted(statuses.items()):
                if not isinstance(status, str) or not status:
                    raise ValueError("invalid availability status: " + cid)
                if not self.db.execute("SELECT 1 FROM reservations WHERE identity=?", (cid,)).fetchone():
                    raise ValueError("identity was never reserved: " + cid)
                if cid in have:
                    if have[cid] != status:
                        raise ValueError(f"{cid}: already bound to availability status {have[cid]!r}")
                    continue
                self.db.execute("INSERT INTO reservation_availability VALUES (?,?)", (cid, status))
                added += 1
            self.db.execute("COMMIT")
            return added
        except BaseException:
            self.db.execute("ROLLBACK")
            raise


    def pending(self, role):
        rows = self.db.execute("""SELECT r.identity, r.full_name, r.preferred_name, r.role,
                                  d.contract_hash, d.quota_ids, d.required_evidence, m.motif_index
                                  FROM reservations r LEFT JOIN reservation_details d
                                  ON r.identity=d.identity LEFT JOIN reservation_motifs m
                                  ON r.identity=m.identity WHERE r.role=? AND r.status='open'
                                  ORDER BY r.identity""", (role,))
        return [{"identity": i, "full_name": n, "preferred_name": p, "role": r,
                 "contract_hash": h, "quota_ids": json.loads(q) if q else [],
                 "required_evidence": json.loads(e) if e else [], "motif_index": m}
                for i, n, p, r, h, q, e, m in rows]

    def reserve(self, unit, rows, contracts, approved_counts, *, pair_role=None, _inside_transaction=False):
        if not rows or not unit:
            raise ValueError("empty reservation")
        if pair_role and (pair_role not in contracts or contracts[pair_role].unit != "pairs"
                          or len(rows) != 2):
            raise ValueError("pair requires exactly two identities and a pair contract")
        if _inside_transaction and not self.db.in_transaction:
            raise ValueError("reservation requires active transaction")
        if not _inside_transaction:
            self.db.execute("BEGIN IMMEDIATE")
        try:
            if self.db.execute("SELECT 1 FROM reservations WHERE unit=?", (unit,)).fetchone():
                raise ValueError("unit already reserved")
            requested = Counter(r["role"] for r in rows)
            for rid, count in requested.items():
                c = contracts[rid]
                if c.kind != "occupational" or c.unit != "people" or not c.reviewed:
                    raise ValueError("role not approved for production: " + rid)
                pending = self.db.execute("SELECT COUNT(*) FROM reservations WHERE role=? AND status='open'", (rid,)).fetchone()[0]
                refusal = launch_refusal(c, pending + approved_counts.get(rid, 0))
                if refusal:
                    raise ValueError(refusal)
                if pending + approved_counts.get(rid, 0) + count > c.quantity:
                    raise ValueError(f"role capacity exhausted: {rid} (launch target {c.quantity})")
            if pair_role:
                c = contracts[pair_role]
                if not c.reviewed:
                    raise ValueError("pair contract not reviewed")
                pending = self.db.execute("SELECT COUNT(DISTINCT pair_id) FROM reservations WHERE pair_id LIKE ? AND status='open'",
                                          (pair_role + ":%",)).fetchone()[0]
                refusal = launch_refusal(c, pending + approved_counts.get(pair_role, 0))
                if refusal:
                    raise ValueError(refusal)
                if pending + approved_counts.get(pair_role, 0) >= c.quantity:
                    raise ValueError("pair capacity exhausted")
            for r in rows:
                name, preferred = normalize(r["full_name"]), normalize(r["preferred_name"])
                if not name or not preferred or not r["identity"]:
                    raise ValueError("empty identity fields")
                self.db.execute("INSERT INTO reservations VALUES (?,?,?,?,?,?,?)",
                                (r["identity"], name, r["role"], preferred, unit,
                                 pair_role + ":" + unit if pair_role else None, "open"))
                self.db.execute("INSERT INTO reservation_details VALUES (?,?,?,?)",
                                (r["identity"], r.get("contract_hash", contracts[r["role"]].source_digest),
                                 json.dumps(r.get("quota_ids", [])), json.dumps(r.get("required_evidence", []))))
                status = r.get("availability_status")
                if status is not None:
                    if not isinstance(status, str) or not status:
                        raise ValueError("invalid reserved availability status")
                    self.db.execute("INSERT INTO reservation_availability VALUES (?,?)", (r["identity"], status))
                idx = r.get("motif_index")
                if idx is not None:
                    if type(idx) is not int or not 0 <= idx < len(contracts[r["role"]].motifs):
                        raise ValueError("invalid reserved motif index")
                    self.db.execute("INSERT INTO reservation_motifs VALUES (?,?)", (r["identity"], idx))
            if not _inside_transaction:
                self.db.execute("COMMIT")
        except BaseException:
            if not _inside_transaction:
                self.db.execute("ROLLBACK")
            raise


def availability_mismatches(profiles, bound):
    """Profiles whose relationships.availability.status differs from the status their reservation binds."""
    out = []
    for cid, p in sorted(profiles.items()):
        if cid not in bound:
            continue
        rel = p.get("relationships") if isinstance(p.get("relationships"), dict) else {}
        av = rel.get("availability") if isinstance(rel.get("availability"), dict) else {}
        if av.get("status") != bound[cid]:
            out.append(f"{cid}: relationships.availability.status {av.get('status')!r} differs from the reserved "
                       f"{bound[cid]!r} (reservation binds it)")
    return out


# Evidence tokens (NPC-21). A reviewer asserts a token from the profile; the validator also requires the profile
# fields below to support it, so a token is never backed by the review alone. Unknown tokens (synthetic fixtures)
# carry no field check; REVIEW_RECORDS.md lists every token in use.
ATTRACTIVE_LEVELS = frozenset({"attractive", "very_attractive", "exceptional"})
STURDY_BUILDS = frozenset({"muscular", "sturdy", "stocky", "broad", "heavy"})
CAPABLE_BUILDS = frozenset({"athletic", "muscular", "sturdy", "stocky", "broad", "lean", "heavy"})
GRACE_WORDS = re.compile(r"\b(?:grace\w*|poised|elegant|light[- ]footed|fluid|composed|upright|straight[- ]backed|"
                         r"dignified|serene|measured|lithe|stately)\b", re.I)
STYLE_WORDS = re.compile(r"\b(?:fashion\w*|stylish|tailored|elegant|chic|fine|silk\w*|velvet|embroidered|"
                         r"jewel\w*|statement|flair|smart|well[- ]cut|bespoke|ornate)\b", re.I)
EXPERIENCE_WORDS = re.compile(r"\b(?:\d+|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|"
                              r"many|several|a dozen|decades?)\s+(?:years?|seasons|decades)\b|\bdecades?\b|\bveteran\b", re.I)
WEATHER_WORDS = re.compile(r"\b(?:weather\w*|sun[- ]?(?:browned|darkened|lined)|calloused|scarred|wind[- ]burned)\b", re.I)


def _get(profile, path, default=None):
    cur = profile
    for key in path.split("."):
        if not isinstance(cur, dict) or key not in cur:
            return default
        cur = cur[key]
    return cur


def _texts(profile, *paths):
    out = []
    for path in paths:
        v = _get(profile, path)
        out.extend(v if isinstance(v, list) else [v])
    return " ".join(x for x in out if isinstance(x, str))


def _attractive(p):
    return _get(p, "appearance.attractiveness") in ATTRACTIVE_LEVELS and (_get(p, "appearance.apparent_age", 0) or 0) >= 18


def _graceful(p):
    return bool(GRACE_WORDS.search(_texts(p, "appearance.posture", "appearance.build", "appearance.master")))


def _trait(p, name):
    v = _get(p, "personality.traits." + name)
    return v if type(v) is int else 0


EVIDENCE_SUPPORT = {
    "reviewed_romance_candidate": ("relationships.availability.interest open, presentation attractive, "
                                   "appearance.attractiveness attractive or above",
                                   lambda p: _get(p, "relationships.availability.interest") == "open"
                                   and _get(p, "relationships.availability.presentation") == "attractive" and _attractive(p)),
    "reviewed_beautiful_presentation": ("appearance.attractiveness attractive, very_attractive or exceptional", _attractive),
    "reviewed_attractive_presentation": ("appearance.attractiveness attractive, very_attractive or exceptional", _attractive),
    "reviewed_attractive": ("appearance.attractiveness attractive, very_attractive or exceptional", _attractive),
    "reviewed_graceful": ("appearance.posture, build or master describes grace or poise", _graceful),
    "reviewed_graceful_or_attractive_presentation": ("graceful posture text or attractiveness attractive+",
                                                     lambda p: _graceful(p) or _attractive(p)),
    "reviewed_stylish_presentation": ("wardrobe everyday, formal or quality describes deliberate style",
                                      lambda p: bool(STYLE_WORDS.search(_texts(p, "wardrobe.everyday", "wardrobe.formal",
                                                                               "wardrobe.quality", "wardrobe.palette")))),
    "reviewed_compassionate": ("personality.traits.warmth >= 1, or compassion/mercy in value tags",
                               lambda p: _trait(p, "warmth") >= 1 or bool(
                                   {"compassion", "mercy", "kindness"} & set(_get(p, "personality.living.value_tags", []) or [])
                                   | ({"mercy"} & set(_get(p, "personality.engine.values", []) or [])))),
    "reviewed_sturdy_or_muscular": ("appearance.body_build muscular, sturdy, stocky, broad or heavy",
                                    lambda p: _get(p, "appearance.body_build") in STURDY_BUILDS),
    "reviewed_physically_capable_or_weathered": ("appearance.body_build athletic, muscular, sturdy, stocky, broad, lean "
                                                 "or heavy, or weathered skin/marks",
                                                 lambda p: _get(p, "appearance.body_build") in CAPABLE_BUILDS
                                                 or bool(WEATHER_WORDS.search(_texts(p, "appearance.skin", "appearance.marks")))),
    "reviewed_welcoming_or_capable": ("personality.traits warmth >= 1 or sociability >= 1, or 3+ abilities.skills",
                                      lambda p: _trait(p, "warmth") >= 1 or _trait(p, "sociability") >= 1
                                      or len(_get(p, "abilities.skills", []) or []) >= 3),
    "reviewed_warm_or_dependable": ("personality.traits warmth, honesty or caution >= 1",
                                    lambda p: max(_trait(p, "warmth"), _trait(p, "honesty"), _trait(p, "caution")) >= 1),
    "reviewed_experienced_in_role": ("history.biography or history.facts give years, seasons or decades in the "
                                     "occupation, and apparent age 25+",
                                     lambda p: (_get(p, "appearance.apparent_age", 0) or 0) >= 25 and bool(EXPERIENCE_WORDS.search(
                                         _texts(p, "history.biography") + " " + " ".join(
                                             f.get("text", "") for f in (_get(p, "history.facts", []) or []) if isinstance(f, dict))))),
    "reviewed_former_adventurer": ("history biography or facts record an adventuring career",
                                   lambda p: bool(re.search(r"adventur", _texts(p, "history.biography") + " " + " ".join(
                                       f.get("text", "") for f in (_get(p, "history.facts", []) or []) if isinstance(f, dict)), re.I))),
    "reviewed_original_signature_identity": ("reviewer judgement; no structured field", lambda p: True),
    "reviewed_signature_public_private_contrast": ("personality.public_face differs from personality.private_self",
                                                   lambda p: bool(_get(p, "personality.public_face")) and
                                                   _get(p, "personality.public_face") != _get(p, "personality.private_self")),
    "reviewed_signature_canonical_rank_and_competence": ("reviewer judgement; no structured field", lambda p: True),
}


def evidence_supported(token, profile):
    rule = EVIDENCE_SUPPORT.get(token)
    if rule is None:
        return True
    try:
        return bool(rule[1](profile))
    except (TypeError, AttributeError):
        return False


def evidence_errors(profile, review):
    """Known tokens listed by a review that the profile's own fields do not support."""
    return ["evidence token not supported by profile fields: %s (needs %s)" % (t, EVIDENCE_SUPPORT[t][0])
            for t in review.get("evidence", ()) if t in EVIDENCE_SUPPORT and not evidence_supported(t, profile)]


def people_relationship_errors(profile, profiles, contracts, species=None):
    """People-unit reciprocal links (NPC-09): each role with a people_relationship needs a link of an allowed type
    to a present profile that links back with the matching type (and holds the same role where required)."""
    errors = []
    me = profile["id"]
    links = (profile.get("relationships") or {}).get("family", []) + (profile.get("relationships") or {}).get("others", [])
    for rid in profile["identity"]["roles"]:
        c = contracts.get(rid)
        if not c or not c.people_relationship:
            continue
        types, same_role, adult_counterpart = c.people_relationship
        ok = False
        for link in links:
            other = profiles.get(link.get("id"))
            if not other or link.get("id") == me:
                continue
            for mine, theirs in types:
                if link.get("relation") != mine:
                    continue
                back = (other.get("relationships") or {}).get("family", []) + (other.get("relationships") or {}).get("others", [])
                if not any(b.get("id") == me and b.get("relation") == theirs for b in back):
                    continue
                if same_role and rid not in other["identity"]["roles"]:
                    continue
                if adult_counterpart and species is not None and not adult(other, species):
                    continue
                ok = True
        if not ok:
            errors.append("people-unit role needs a reciprocal %s link%s: %s" % (
                "/".join(sorted({m for m, _ in types})), " to another holder of the role" if same_role else "", rid))
    return errors
