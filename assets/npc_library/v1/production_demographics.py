"""Deterministic extraction of executable demographic rules from a role's own source row (NPC-18..NPC-21).

Pure functions of the source text: the same row always compiles to the same rules. Interpretation (NPC-18):
"Target"/"Proposed"/"at least" = hard minimum, never a maximum; "Preferred"/"Recommended"/"design target" =
soft note; "balanced genders" = at least 40% (rounded) of each binary gender; "mixed genders" = both present;
"majority" = more than half unless a number is given. A combined demographic ("four attractive adult women
apparent 20-30") is ONE joint quota (gender + age band + evidence token together), never three. Fixed-gender
roles (kin and gendered titles, "adult women", "women only") become mandatory predicates. Nothing here invents a
number the source does not state; everything it cannot read is left to the curated rules
(contracts/demographic_rules.json) and reported by `audit` as a gap.
"""
import re

FEMALE = ("female", "woman")
MALE = ("male", "man")
NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
       "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
       "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40}
NUMBER = r"(?:\d+|" + "|".join(sorted(NUM, key=len, reverse=True)) + r")"

# Evidence tokens for presentation words. Each token is defined, with the profile fields that must support it,
# in REVIEW_RECORDS.md and production_contracts.EVIDENCE_SUPPORT.
ATTRACTIVE = "reviewed_attractive_presentation"
TOKENS = {
    "beautiful": "reviewed_beautiful_presentation",
    "handsome": ATTRACTIVE, "attractive": ATTRACTIVE, "striking": ATTRACTIVE, "distinguished": ATTRACTIVE,
    "refined": ATTRACTIVE, "elegant": ATTRACTIVE, "well-presented": ATTRACTIVE, "well-groomed": ATTRACTIVE,
    "polished": ATTRACTIVE,
    "graceful": "reviewed_graceful",
    "stylish": "reviewed_stylish_presentation",
    "compassionate": "reviewed_compassionate",
    "sturdy": "reviewed_sturdy_or_muscular", "muscular": "reviewed_sturdy_or_muscular",
    "rugged": "reviewed_sturdy_or_muscular",
    "physically capable": "reviewed_physically_capable_or_weathered",
    "weathered": "reviewed_physically_capable_or_weathered",
    "welcoming": "reviewed_welcoming_or_capable", "capable": "reviewed_welcoming_or_capable",
    "warm": "reviewed_warm_or_dependable", "dependable": "reviewed_warm_or_dependable",
    "experienced": "reviewed_experienced_in_role",
}
# Words that describe a person but carry no reviewable token (recorded as notes, never as rules).
IGNORED_ADJ = {"adult", "young", "younger", "older", "accomplished", "senior", "distinct",
               "approachable", "varied", "independent", "ordinary", "unique", "fictional", "adult-only"}
GENDER_NOUNS = {"women": FEMALE, "woman": FEMALE, "girls": FEMALE, "girl": FEMALE, "female": FEMALE,
                "females": FEMALE, "men": MALE, "man": MALE, "boys": MALE, "boy": MALE, "male": MALE, "males": MALE}
SPECIES_NOUNS = {"dwarves": ("dwarf",), "dwarf": ("dwarf",), "wood elves": ("wood_elf",), "wood elf": ("wood_elf",),
                 "beastkin or wood elves": ("beastkin", "wood_elf"), "beastkin": ("beastkin",),
                 "humans": ("human",), "orcs": ("orc",), "goblins": ("goblin",)}
PERSON_NOUNS = ("adults", "adult", "nobles", "hosts", "designs", "people", "persons", "leaders", "leader",
                "servers", "members", "performers", "residents", "candidates", "young adults", "former adventurers")


def _n(word):
    word = word.lower()
    return int(word) if word.isdigit() else NUM[word]


def balanced_minimum(quantity):
    """NPC-18: at least 40% of each gender (8+); the same proportion below 8. A hard minimum rounds up,
    so the count never falls below 40% (11 people -> 5, not 4)."""
    return min((4 * quantity + 9) // 10, quantity // 2)


def majority_minimum(quantity):
    return quantity // 2 + 1


def _pred(field, op, value):
    return {"field": field, "op": op, "value": list(value) if isinstance(value, tuple) else value}


def _gender_pred(g):
    return _pred("identity.gender", "in", g)


def _age_pred(lo, hi):
    return _pred("appearance.apparent_age", "between", (lo, hi))


ADJ_WORDS = sorted(list(TOKENS) + sorted(IGNORED_ADJ) + ["female", "male", "feminine", "masculine", "well presented"],
                   key=len, reverse=True)
ADJ = r"(?:" + "|".join(re.escape(a) for a in ADJ_WORDS) + r")"
NOUN_WORDS = sorted(list(SPECIES_NOUNS) + [g for g in GENDER_NOUNS] + list(PERSON_NOUNS) + ["femalepairs", "malepairs"],
                    key=len, reverse=True)
NOUN = r"(?:" + "|".join(re.escape(n) for n in NOUN_WORDS) + r")"
RANGE = r"(\d+)\s*[–-]\s*(\d+)"
GROUP = re.compile(
    r"(?P<lead>,?\s*\bincluding\b|,|\band\b|/)?\s*(?:(?:target|proposed|at least|exactly|including)\s+)*"
    r"\b(?P<n>" + NUMBER + r")(?:/(?P<of>\d+))?\s+"
    r"(?P<adj>(?:" + ADJ + r"(?:,\s*|\s+or\s+|\s+and\s+|\s+))*)"
    r"(?P<noun>" + NOUN + r")?\b"
    r"(?P<post>(?:\s*(?:apparent|aged)\s+" + RANGE + r"(?:\s+apparent)?(?:\s+or\s+senior\s+" + RANGE + r")?)?"
    r"(?:\s+(?:and\s+)?" + ADJ + r"(?:\s+or\s+" + ADJ + r")*)?)", re.I)
SOFT = re.compile(r"\b(?:preferred|prefer|recommended|design target)\b", re.I)
NOT_A_COUNT = re.compile(r"^\s*(?:per motif|variants|per |distinct|slots|reserves|templates|profiles|pairs|motifs|"
                         r"adult and|minor|adults and|independent|unique|reserve)", re.I)


def _tokens(adjs):
    """Map the adjectives of one group to (single evidence token or '', notes)."""
    words = [a.strip().lower().replace("well presented", "well-presented") for a in re.split(r",|\bor\b|\band\b|\s(?=\S)", adjs) if a.strip()]
    # rejoin two-word adjectives split above
    text = " " + " ".join(words) + " "
    found = []
    for adj in sorted(TOKENS, key=len, reverse=True):
        if " " + adj + " " in text:
            found.append(TOKENS[adj])
            text = text.replace(" " + adj + " ", " ")
    found = list(dict.fromkeys(found))
    if not found:
        return "", []
    if len(found) == 1:
        return found[0], []
    fam = set(found)
    attractive = {"reviewed_beautiful_presentation", ATTRACTIVE}
    if fam <= attractive:
        return ATTRACTIVE, []
    if fam <= attractive | {"reviewed_graceful"}:
        return "reviewed_graceful_or_attractive_presentation", []
    # Unrelated tokens in one group ("experienced compassionate"): the same person needs all of them, so they
    # form one joint token set ("a+b"), never separate quotas.
    return "+".join(sorted(fam)), []


def _parse_group(m, quantity):
    n = _n(m.group("n"))
    noun = (m.group("noun") or "").lower()
    adjs = (m.group("adj") or "") + " " + re.sub(r"(?:apparent|aged)\s+" + RANGE + r"(?:\s+apparent)?(?:\s+or\s+senior\s+" + RANGE + r")?", " ", m.group("post") or "", flags=re.I)
    preds, adult = [], False
    gender = GENDER_NOUNS.get(noun[:-5]) if noun in ("femalepairs", "malepairs") else GENDER_NOUNS.get(noun)
    if noun in ("femalepairs", "malepairs"):
        n *= 2
    low_adj = adjs.lower()
    if gender is None and re.search(r"\b(?:female|feminine)\b", low_adj):
        gender = FEMALE
    if gender is None and re.search(r"\b(?:male|masculine)\b", low_adj):
        gender = MALE
    if gender:
        preds.append(_gender_pred(gender))
    if noun in SPECIES_NOUNS:
        sp = SPECIES_NOUNS[noun]
        preds.append(_pred("identity.species", "in", sp))
    ages = re.findall(RANGE, m.group("post") or "")
    if ages:
        nums = [int(x) for x in re.findall(r"\d+", (m.group("post") or ""))]
        preds.append(_age_pred(min(nums), max(nums)))
    token, notes = _tokens(adjs)
    if noun == "former adventurers":
        token = "reviewed_former_adventurer"
    if re.search(r"\badults?\b", noun + " " + low_adj):
        adult = True
    for word in ("accomplished", "senior", "younger", "older"):
        if re.search(r"\b" + word + r"\b", low_adj):
            notes.append(f"'{word}' has no executable predicate; reviewer checks it")
    return {"n": n, "of": int(m.group("of")) if m.group("of") else None, "preds": preds, "evidence": token,
            "adult": adult, "lead": _lead(m.group("lead")), "notes": notes,
            "has_gender": bool(gender), "text": m.group(0).strip(" ,/")}


def _lead(text):
    text = (text or "").strip().lower()
    return "including" if "including" in text else "," if "," in text else text


def _merge(parent, child):
    fields = {p["field"] for p in child["preds"]}
    preds = [p for p in parent["preds"] if p["field"] not in fields] + child["preds"]
    return {**child, "preds": preds, "evidence": child["evidence"] or parent["evidence"],
            "adult": child["adult"] or parent["adult"]}


def _clauses(text):
    return [c.strip() for c in re.split(r";|(?<=[a-z0-9)])\.(?:\s+|$)", text) if c.strip()]


ELIDED = re.compile(r"\b(" + NUMBER + r") (female|male) and (" + NUMBER + r") (female|male) (pairs|leaders?|nobles)\b", re.I)


def parse_counts(clause, quantity):
    """Groups of one clause, with `including` and comma subgroups merged into their parent group."""
    clause = ELIDED.sub(lambda m: f"{m.group(1)} {m.group(2)} {m.group(5)} and {m.group(3)} {m.group(4)} {m.group(5)}", clause)
    clause = re.sub(r"\b(female|male) pairs\b", r"\1pairs", clause, flags=re.I)
    clause = re.sub(r"\b((?:adult )?(?:women|men)) majority \(at least (" + NUMBER + r")\)", r"at least \2 \1", clause, flags=re.I)
    groups = []
    for m in GROUP.finditer(clause):
        rest = clause[m.end("n"):]
        if NOT_A_COUNT.match(rest) or re.match(r"\s*(?:per|variants|distinct|reserves)\b", rest, re.I):
            continue
        g = _parse_group(m, quantity)
        if not g["preds"] and not g["evidence"]:
            if g["lead"] in ("", "and", "/") and g["text"]:
                groups.append({**g, "skip": True})   # a parent for later `including` groups
            continue
        if groups and (g["lead"] == "including" or (g["lead"] == "," and not g["has_gender"])):
            parent = groups[-1]
            g = _merge(parent, g)
        groups.append({**g, "skip": False})
    return [g for g in groups if not g["skip"]]


def _fixed_gender_from_text(clause, quantity):
    c = clause.strip().lower()
    c = re.sub(r"^(?:two|three|four) (?:variants )?per motif,?\s*", "", c)
    first = c.split(",")[0].strip()
    if re.fullmatch(r"(?:gay |clearly )?adult (?:women|woman)|(?:women|female adults?) only|female adults", first):
        return FEMALE
    if re.fullmatch(r"(?:gay |clearly )?adult (?:men|man)|(?:men|male adults?) only|male adults", first):
        return MALE
    m = re.fullmatch(r"(" + NUMBER + r") (?:distinct )?adult (women|men)", first)
    if m and _n(m.group(1)) == quantity:
        return FEMALE if m.group(2) == "women" else MALE
    if re.search(r"\bmale religious office\b", c) and not re.search(r"\bfemale\b", c):
        return MALE
    return None


# Gendered role-name words. A word forces its gender unless the name also carries an opposite-gender word or the
# row itself counts the opposite gender ("Six women and two men" overrides "lady-in-waiting").
NAME_FEMALE = {"grandmother", "mother", "daughter", "aunt", "niece", "sister", "wife", "widow", "princess", "queen",
               "goddess", "empress", "duchess", "matriarch", "priestess", "nun", "lady", "heroine", "girl",
               "villainess", "baroness", "countess", "marchioness", "viscountess", "saintess", "sorceress",
               "noblewoman", "craftswoman", "woman", "bachelorette", "mistress", "maid", "maiden"}
NAME_MALE = {"grandfather", "father", "son", "uncle", "nephew", "brother", "husband", "widower", "prince", "king",
             "emperor", "duke", "patriarch", "boy", "baron", "count", "marquis", "viscount", "sorcerer",
             "nobleman", "man", "bachelor", "god", "fianc"}
NEUTRAL_FOR_FEMALE = {"priest", "monk", "master", "actor", "waiter", "seamster", "saint", "fisherman", "coachman", "strongman", "swordsman"}
NEUTRAL_FOR_MALE = {"actress", "waitress", "seamstress", "saintess", "fisherwoman", "coachwoman", "strongwoman",
                    "swordswoman"}


def fixed_gender_from_name(rid, standard):
    words = rid.split("-")[1:]
    female = [w for w in words if w in NAME_FEMALE]
    male = [w for w in words if w in NAME_MALE]
    if female and male:
        return None
    gender = FEMALE if female else MALE if male else None
    if gender is None:
        return None
    if set(words) & (NEUTRAL_FOR_FEMALE if gender == FEMALE else NEUTRAL_FOR_MALE):
        return None
    opposite = r"\b(?:men|man|male|boys?|husbands?)\b" if gender == FEMALE else r"\b(?:women|woman|female|girls?|wives)\b"
    if re.search(opposite, standard, re.I):
        return None
    return gender


# Species named by the role title, restricted to what the row's own species guidance lists.
NAME_SPECIES = {"dwarven": ("dwarf",), "dwarf": ("dwarf",), "elven": ("wood_elf", "high_elf", "dark_elf"),
                "orc": ("orc",), "goblin": ("goblin",), "beastkin": ("beastkin",), "vampire": ("vampire",),
                "fairy": ("fae",), "fae": ("fae",), "gnome": ("gnome",), "halfling": ("halfling",),
                "merfolk": ("merfolk",), "mermaid": ("merfolk",), "merman": ("merfolk",), "lizardfolk": ("lizardfolk",),
                "demonkin": ("demonkin",), "giantkin": ("giantkin",), "drakekin": ("drakekin",),
                "minotaur": ("pack:minotaur",), "slime": ("pack:slime",), "ogre": ("pack:ogre",),
                "kobold": ("pack:kobold",), "troll": ("pack:troll",), "centaur": ("pack:centaur",),
                "harpy": ("pack:harpy",), "lamia": ("pack:lamia",), "arachne": ("pack:arachne",),
                "hobgoblin": ("pack:hobgoblin",), "dryad": ("pack:dryad",)}
# "enabled X definition" species guidance names a family of library kinds (packs.json); nothing else may stand in.
DEFINITION_FAMILIES = {
    "enabled undead definition": ("kind:skeleton", "kind:lich", "kind:revenant", "kind:ghost", "kind:vampire_spawn", "vampire"),
    "enabled dragon definition": ("kind:dragon",),
    "enabled deity definition": ("kind:deity",), "enabled deity": ("kind:deity",),
    "enabled divine definition": ("kind:deity", "kind:angel"), "enabled celestial entity": ("kind:deity", "kind:angel"),
    "enabled spirit definition": ("kind:elemental", "kind:nature_spirit", "kind:ghost", "kind:spirit_beast"),
    "enabled demon realm definition": ("kind:demon", "kind:demon_lord"),
    "enabled demon realm entity": ("kind:demon", "kind:demon_lord"),
    "demonkin or enabled demon definition": ("demonkin", "kind:demon", "kind:succubus", "kind:incubus"),
    "enabled succubus/incubus definition only": ("kind:succubus", "kind:incubus"),
    "enabled living dungeon definition": ("kind:dungeon_core", "kind:living_dungeon", "kind:dungeon_avatar"),
    "enabled sentient object definition": ("kind:sentient_object",),
    "enabled construct definition": ("kind:golem", "kind:automaton", "kind:living_doll"),
    "enabled spirit beast definition": ("kind:spirit_beast",),
    "enabled familiar definition": ("kind:cat", "kind:owl", "kind:raven", "kind:wolf", "kind:hound", "kind:rabbit",
                                    "kind:spirit_beast", "pack:slime"),
    "enabled cat familiar definition": ("kind:cat",),
    "enabled dog/wolf familiar definition": ("kind:hound", "kind:wolf"),
    "enabled owl familiar definition": ("kind:owl",),
    "enabled spirit fox definition": ("kind:spirit_beast",),
    "enabled griffin mount definition": ("kind:griffin",),
    "enabled pegasus mount definition": ("kind:pegasus",),
    "enabled spirit horse definition": ("kind:spirit_beast",),
    "supported dire wolf definition": ("kind:wolf",),
    "supported raven definition": ("kind:raven",),
    "supported rabbit definition": ("kind:rabbit",),
}


def species_rule(rid, guidance, standard, canonical):
    """Mandatory species set or None: an explicit 'X required/only', a definition family, or a role title that
    names a species the guidance also limits itself to."""
    g = (guidance or "").strip()
    if g in DEFINITION_FAMILIES:
        return DEFINITION_FAMILIES[g], "species guidance '" + g + "'"
    for clause in _clauses(standard):
        m = re.fullmatch(r"([a-z_]+) (?:required|only)", clause.lower())
        if m and m.group(1) in canonical:
            return (m.group(1),), "'" + clause + "'"
    listed = tuple(t.strip() for t in g.split(";") if t.strip())
    for word in rid.split("-")[1:]:
        if word in NAME_SPECIES and listed and set(listed) <= set(NAME_SPECIES[word]):
            return listed, "role title '" + word + "' with species guidance '" + g + "'"
    return None


# Kin lexicon for reciprocal people-unit links: (relation this holder records, relation the counterpart records).
KIN = {
    "couple": (("spouse", "spouse"), ("partner", "partner")),
    "siblings": (("sibling", "sibling"),), "sibling": (("sibling", "sibling"),),
    "parent-and-adult-child": (("child", "parent"), ("parent", "child")),
    "spouse": (("spouse", "spouse"), ("partner", "partner")),
    "parent": (("child", "parent"), ("ward", "guardian")), "stepparent": (("child", "parent"), ("in_law", "in_law")),
    "grandparent": (("grandchild", "grandparent"),), "grandmother": (("grandchild", "grandparent"),),
    "grandfather": (("grandchild", "grandparent"),),
    "aunt": (("niece_nephew", "aunt_uncle"),), "uncle": (("niece_nephew", "aunt_uncle"),),
    "niece": (("aunt_uncle", "niece_nephew"),), "nephew": (("aunt_uncle", "niece_nephew"),),
    "cousin": (("cousin", "cousin"),), "in-law": (("in_law", "in_law"),),
    # Holder is the child or ward: the counterpart is the parent or guardian.
    "child": (("parent", "child"), ("guardian", "ward")), "adopted-child": (("parent", "child"), ("guardian", "ward")),
    "stepchild": (("parent", "child"), ("in_law", "in_law")), "foster-child": (("guardian", "ward"), ("parent", "child")),
    "ward": (("guardian", "ward"),), "son": (("parent", "child"),), "daughter": (("parent", "child"),),
    "married": (("spouse", "spouse"),),
}
# The counterpart is necessarily an adult when the holder links to a parent, guardian or grandparent.
ELDER_LINKS = frozenset({"parent", "guardian", "grandparent"})
ANY_KIN = (("parent", "child"), ("child", "parent"), ("sibling", "sibling"), ("spouse", "spouse"),
           ("partner", "partner"), ("grandparent", "grandchild"), ("grandchild", "grandparent"),
           ("aunt_uncle", "niece_nephew"), ("niece_nephew", "aunt_uncle"), ("cousin", "cousin"),
           ("in_law", "in_law"), ("guardian", "ward"), ("ward", "guardian"))


def people_relationship(rid, standard, unit):
    """Reciprocal link requirement for a people-unit role whose source demands reciprocal kinship."""
    if unit != "people" or not re.search(r"\breciprocal(?:ly)?\b(?! bonds)", standard, re.I):
        return None
    name = rid.split("-", 1)[1]
    same_role = bool(re.search(r"Counts are people, not pairs", standard))
    types = None
    if "business-partner" in name:
        types = (("spouse", "spouse"), ("partner", "partner"), ("business_partner", "business_partner"))
    for key in sorted(KIN, key=len, reverse=True):
        if types is None and re.search(r"(?:^|-)" + re.escape(key) + r"(?:-|$)", name):
            types = KIN[key]
    if types is None:
        types = ANY_KIN
    # adult_counterpart only when the linked person is explicitly adult: the row says the linked identities,
    # couple, generations or marriage are adult, or the holder's link names a parent/guardian. "Adults only" or
    # "adult partnership" describing the holder (or a different relationship) does not qualify.
    adult = bool(re.search(r"\b(?:existing adult identities|adult couple|adult generations|adult marriage|"
                           r"adult (?:spouses?|siblings?|relatives?|counterparts?))\b", standard, re.I)) \
        or all(mine in ELDER_LINKS for mine, _ in types)
    return {"types": [list(t) for t in types], "same_role": same_role, "adult_counterpart": adult}


NOT_MARRIED = ("single", "courting", "divorced", "widowed")
MARITAL_TITLES = (   # role-title wording -> relationship status the title itself states
    (r"(?:^|-)single-(?:mother|father|parent)(?:-|$)", ("single", "divorced", "widowed", "separated")),
    (r"(?:^|-)eligible-adult-(?:bachelor|bachelorette)$", ("single", "divorced", "widowed")),
    (r"(?:^|-)matchmaking-candidate$", ("single", "divorced", "widowed")),
    (r"(?:^|-)(?:political-)?marriage-candidate$", NOT_MARRIED),
    (r"(?:^|-)arranged-marriage-candidate$", NOT_MARRIED + ("engaged",)),
    (r"(?:^|-)(?:queen-consort|prince-consort|royal-spouse-from-a-foreign-kingdom)$", ("married",)),
    (r"(?:^|-)arranged-marriage-royal-fianc$", ("engaged",)),
    (r"(?:^|-)political-engagement-partner$", ("engaged",)),
    (r"(?:^|-)(?:stepparent|villains-spouse-partner|farmers-spouse-partner)$", ("married", "partnered")),
)


def marital_rule(rid, unit):
    name = rid.split("-", 1)[1]
    for pattern, statuses in MARITAL_TITLES:
        if re.search(pattern, name):
            return _pred("relationships.availability.status", "in", statuses) if len(statuses) > 1 else \
                _pred("relationships.availability.status", "eq", statuses[0])
    if re.search(r"(?:^|-)(?:widowed|widow|widower)(?:-|$)", name):
        return _pred("relationships.availability.status", "eq", "widowed")
    if "divorced-separated" in name:
        return _pred("relationships.availability.status", "in", ("divorced", "separated"))
    if re.search(r"(?:^|-)married(?:-|$)", name):
        # A title naming both marriage and partnership ("married couple / established partnership") allows both.
        if re.search(r"(?:^|-)partner(?:ship|ed)?(?:-|$)", name):
            return _pred("relationships.availability.status", "in", ("married", "partnered"))
        return _pred("relationships.availability.status", "eq", "married")
    if unit == "pairs" and "unmarried-couple" in name:
        return _pred("relationships.availability.status", "in", ("partnered", "engaged"))
    return None


def age_column(guidance):
    """Apparent-age column -> (bucket, rule). Plain range: hard bracket for every holder. Qualified range
    ("dominant", "mostly", "typically", "majority", "e.g.", "default adult"): more than half within it (NPC-18
    majority), never a hard bracket. Mixed adult/minor and minor-only forms are compiled elsewhere; anything
    without a number is a note."""
    g = (guidance or "").strip()
    if not g:
        return "none", None
    m = re.fullmatch(r"(\d+)\s*[–-]\s*(\d+)(?: (?:adults?|adult only))?", g)
    if m:
        return "hard", (int(m.group(1)), int(m.group(2)))
    m = re.fullmatch(r"(?:explicit age; default adult |(?:e\.g\.|mostly|typically) )?(\d+)\s*[–-]\s*(\d+)"
                     r"(?: (?:dominant|mostly|typically|majority))?", g)
    if m:
        return "majority", (int(m.group(1)), int(m.group(2)))
    if re.search(r"\d", g) and re.search(r"minor", g):
        return "mixed_or_minor (compiled by age policy)", None
    return "note", g


def extract(section, row, *, context="", canonical=(), conditional=False):
    """-> {"mandatory": [...], "quotas": [...], "notes": [...], "people_relationship": dict|None}"""
    rid, qty, std = row["id"], row["qty"], row["specific_standard"]
    people = qty * 2 if row["unit"] == "pairs" else qty
    mandatory, quotas, notes = [], [], []
    design_target = any(w.lower() in rid for w in re.findall(r"(\w+) cohort is a design target", context))
    # A category standard that requires both genders "in each role" applies to every role of the category.
    section_mixed = bool(re.search(r"include both men and women[^.]*\bin each role\b", context, re.I))
    fixed = None
    for clause in ([] if conditional else _clauses(std)):
        soft = bool(SOFT.search(clause)) or design_target
        g = _fixed_gender_from_text(clause, qty)
        if g and not soft:
            fixed = fixed or g
        groups = parse_counts(clause, qty)
        explicit_genders = {tuple(p["value"]) for grp in groups for p in grp["preds"] if p["field"] == "identity.gender"}
        for grp in groups:
            if grp["of"] and grp["of"] != qty:
                notes.append(f"'{grp['text']}': denominator {grp['of']} differs from quantity {qty}")
            if grp["n"] > people:
                notes.append(f"'{grp['text']}': count {grp['n']} exceeds role quantity; not encoded")
                continue
            if soft:
                notes.append("soft (preferred/design target, not enforced): " + grp["text"])
                continue
            notes.extend(grp["notes"])
            if "exactly" in clause.lower():
                notes.append("'exactly' encoded as a minimum; maximum not executable: " + grp["text"])
            quotas.append({"minimum": grp["n"], "predicates": grp["preds"], "evidence": grp["evidence"],
                           "adult_only": grp["adult"], "source": grp["text"]})
        low = clause.lower()
        if soft:
            continue
        m = re.search(r"((?:adult )?(?:women|men|female|male|wood elf|wood elves|dwarf|dwarves))[ -]majority", low)
        if m:
            subject = m.group(1).replace("adult ", "")
            n = majority_minimum(people)
            pred = _gender_pred(FEMALE if subject in ("women", "female") else MALE) if subject in ("women", "men", "female", "male") \
                else _pred("identity.species", "in", SPECIES_NOUNS.get(subject, (subject.replace(" ", "_"),)))
            quotas.append({"minimum": n, "predicates": [pred], "evidence": "", "adult_only": "adult" in m.group(1),
                           "source": m.group(0)})
        if re.search(r"\b(?:balanced (?:adult )?genders?|balanced gender|gender-balanced|balanced masculine/feminine)\b", low) \
                and not {FEMALE, MALE} <= explicit_genders:
            n = balanced_minimum(people)
            if n:
                for gname, gv in (("women", FEMALE), ("men", MALE)):
                    quotas.append({"minimum": n, "predicates": [_gender_pred(gv)], "evidence": "", "adult_only": False,
                                   "source": "balanced genders (NPC-18: >=40% each)", "id": "balanced_" + gname})
        if re.search(r"\b(?:mixed genders?|varied genders|both sexes|both genders|across genders|"
                     r"both counts and countesses|include (?:both )?(?:men and women|women and men))\b", low) or section_mixed:
            for gname, gv in (("women", FEMALE), ("men", MALE)):
                if gv not in explicit_genders:
                    quotas.append({"minimum": 1, "predicates": [_gender_pred(gv)], "evidence": "", "adult_only": False,
                                   "source": "mixed genders (NPC-18: both represented)", "id": "mixed_" + gname})
        for word, gv in (("men", MALE), ("women", FEMALE)):
            if re.search(r"\b" + word + r"\b[^;]*\brepresented\b", low) and gv not in explicit_genders:
                quotas.append({"minimum": 1, "predicates": [_gender_pred(gv)], "evidence": "", "adult_only": False,
                               "source": word + " represented", "id": "represented_" + word})
        m = re.fullmatch(r"(?:adults? )?" + RANGE + r" apparent", low)
        if m and not groups:
            mandatory.append(_age_pred(int(m.group(1)), int(m.group(2))))
        if re.search(r"\bboth apparent elderly\b", low):
            notes.append("'both apparent elderly' has no numeric bracket in the row; reviewer sets it")
    if section_mixed and not conditional and not any(q.get("id", "").startswith("mixed_") for q in quotas):
        for gname, gv in (("women", FEMALE), ("men", MALE)):
            quotas.append({"minimum": 1, "predicates": [_gender_pred(gv)], "evidence": "", "adult_only": False,
                           "source": "category: both men and women in each role", "id": "mixed_" + gname})
    if not conditional:
        fixed = fixed or fixed_gender_from_name(rid, std)
    if fixed:
        mandatory.append(_gender_pred(fixed))
    sp = species_rule(rid, row.get("species_guidance"), std, canonical)
    if sp:
        mandatory.append(_pred("identity.species", "in", sp[0]))
    mr = marital_rule(rid, row["unit"])
    if mr:
        mandatory.append(mr)
    bucket, rng = age_column(row.get("apparent_age_guidance"))
    people_n = qty * 2 if row["unit"] == "pairs" else qty
    if bucket == "hard":
        mandatory.append(_age_pred(*rng))
    elif bucket == "majority":
        quotas.append({"minimum": majority_minimum(people_n), "predicates": [_age_pred(*rng)], "evidence": "",
                       "adult_only": rng[0] >= 18, "source": "apparent-age column '%s' (majority)" % row["apparent_age_guidance"],
                       "id": "age_majority_%d_%d" % rng})
    elif bucket == "note":
        notes.append("apparent-age column '%s' has no numeric bracket; reviewer checks maturity" % rng)
    pg_text = any(re.search(r"\bPG only\b|\bPG nonhumanoid\b|\bnonhumanoid PG\b", c) and not re.search(r"\b(?:minors?|child|children)\b", c, re.I)
                  for c in _clauses(std)) and not re.search(r"\badults?\b", std, re.I)
    # Section 43 is not blanket PG (owner, NPC-26): nonhumanoid forms are PG-only through
    # production_entities.pg_only; clearly adult humanoid companions follow the standard adult rules.
    if pg_text:
        mandatory.append(_pred("rating", "eq", "PG"))
    # Drop gender quotas implied by a fixed gender, and quotas for the other gender (they cannot coexist).
    if fixed:
        kept = []
        for q in quotas:
            g = [p for p in q["predicates"] if p["field"] == "identity.gender"]
            if g and tuple(g[0]["value"]) != fixed:
                notes.append("quota for the other gender dropped by fixed-gender role: " + q["source"])
                continue
            q = {**q, "predicates": [p for p in q["predicates"] if p["field"] != "identity.gender"] + [_gender_pred(fixed)]}
            kept.append(q)
        quotas = kept
    out_q, seen = [], set()
    for q in quotas:
        q["id"] = q.get("id") or _qid(q)
        while q["id"] in seen:
            q["id"] += "_x"
        seen.add(q["id"])
        if q["minimum"] >= 1:
            out_q.append(q)
    return {"mandatory": _dedupe(mandatory), "quotas": out_q, "notes": list(dict.fromkeys(notes)), "age_bucket": bucket,
            "people_relationship": people_relationship(rid, std, row["unit"])}


def _qid(q):
    parts = []
    for p in q["predicates"]:
        if p["field"] == "identity.gender":
            parts.append("women" if tuple(p["value"]) == FEMALE else "men")
        elif p["field"] == "identity.species":
            parts.append("_".join(v.replace(":", "_") for v in p["value"]))
        elif p["field"] == "appearance.apparent_age":
            parts.append("apparent_%d_%d" % tuple(p["value"]))
    if q["evidence"]:
        parts.insert(0, q["evidence"].replace("reviewed_", "").replace("_presentation", ""))
    return "src_" + ("_".join(parts) or "adults")


def _dedupe(preds):
    out = []
    for p in preds:
        if p not in out:
            out.append(p)
    return out
