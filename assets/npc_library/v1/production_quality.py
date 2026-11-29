"""Personality, romance, living-person and anti-sameness quality checks (NPC-03, 04, 05, 06, 08, 14).

quality_findings(profiles, contracts=None) -> (errors, warnings). Errors are hard failures (missing mandatory
characteristics, identical personalities or tics, minors with romance, out-of-range distributions in a completed
cohort, plain contradictions). Warnings are quality signals for review and never force regeneration (stock
phrases, repeated text, near-identical traits that differ elsewhere, distributions of an incomplete cohort).

Library vocabularies (vocabulary.json) are descriptive: the runtime does not read them. Pure stdlib.
"""
import json
import math
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
sys.path.insert(0, str(ROOT))
from production_entities import age_floor, entity_class, BEAST_CLASSES, NO_ROMANCE_CLASSES, INTELLIGENT_CLASSES  # noqa: E402

AVAILABLE = frozenset({"single", "divorced", "widowed"})
HIGH_ATTRACTIVENESS = frozenset({"attractive", "very_attractive", "exceptional"})
LOW_ATTRACTIVENESS = frozenset({"conventionally_unattractive", "plain"})
# Every intelligent class takes the personality, checklist and anti-sameness checks (policy 2026-11-25: humanoid,
# nonhuman intelligent, intelligent monster, spirit, divine, shapeshifter); animals, familiars, creatures and
# constructs take the adapted checks in _adapted. Spirits and divine beings also need their class block.
FULL_CLASSES = frozenset({None}) | INTELLIGENT_CLASSES
NATURE_FIELDS = ("behaviour", "temperament", "routine", "bond", "diet")
CLASS_BLOCKS = {"spirit": "supernatural", "divine": "supernatural", "construct": "construct"}
LIVING_FIELDS = ("baseline_mood", "ambition", "immediate_concern", "long_term_concern", "everyday_flaw", "significant_flaw",
                 "fear_tags", "possession", "food", "hobby", "opinion", "triggers", "boundaries", "life_outside")
ROMANCE_FIELDS = ("style", "courtship", "when_attracted", "expectations", "openness", "boundaries", "jealousy",
                  "marriage_interest", "rejection")
STOCK_PHRASES = ("dry wit", "warm smile", "sharp tongue", "quiet strength", "hidden depths", "eyes that betray",
                 "beneath her exterior", "fiercely loyal", "surprisingly gentle", "haunted by her past", "a soft spot for")
STOCK_RE = re.compile(r"\b(" + "|".join(re.escape(p).replace(r"\ ", r"\s+") for p in STOCK_PHRASES) + r")\b", re.I)
# Prose cues checked against engine traits (warning only: a cue word can be harmless in context).
PROSE_CUES = ((re.compile(r"\b(shy|timid|bashful|meek)\b", re.I), "assertiveness", (-2, 0)),
              (re.compile(r"\b(gregarious|chatty|talkative)\b", re.I), "sociability", (0, 2)),
              (re.compile(r"\b(aloof|icy|standoffish)\b", re.I), "warmth", (-2, 0)))
SENTENCE_WORDS = {"short": (1, 10), "medium": (5, 20), "long": (10, 60)}
WORD = re.compile(r"[a-z0-9']+")


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_vocabulary():
    return _json(ROOT / "vocabulary.json")


def load_contracts():
    return _json(ROOT / "contracts" / "personality_distributions.json")


def load_roles():
    cat = _json(ROOT / "role_catalog.json")
    return {r["id"]: {"qty": r["qty"], "section": s["number"]} for s in cat["sections"] for r in s["roles"]}


def min_distance():
    return _json(REPO / "rules" / "personality.json")["min_distance"]


def species_rules():
    return _json(REPO / "rules" / "species.json")["species"]


# ---------------------------------------------------------------- capacity (NPC-03: verify before reusing min_distance)

def capacity(dims=8, values=(-2, -1, 0, 1, 2), modulus=None):
    """Lower bound on how many trait vectors in values^dims keep pairwise L1 distance >= 3.

    Construction: {x : sum((i+1) * x_i) == 0 mod (2*dims+1)}. Two members differ by d with sum((i+1) d_i) == 0;
    |d|_1 = 1 gives +-(i+1), |d|_1 = 2 gives +-2(i+1) or +-(i+1)+-(j+1), all nonzero and within +-(2*dims), so
    every two members are at distance >= 3. Counted exactly by dynamic programming over residues."""
    m = modulus or 2 * dims + 1
    ways = Counter({0: 1})
    for i in range(dims):
        nxt = Counter()
        for r, n in ways.items():
            for v in values:
                nxt[(r + (i + 1) * v) % m] += n
        ways = nxt
    return ways[0]


def capacity_report(roles=None):
    roles = roles or load_roles()
    largest = max(r["qty"] for r in roles.values())
    full, narrow = capacity(), capacity(values=(-1, 0, 1))
    return {"space": 5 ** 8, "min_distance": min_distance(), "capacity_full_range": full,
            "capacity_three_values_per_trait": narrow, "largest_role_qty": largest,
            "supported": min(full, narrow) >= largest, "threshold_scaled": False}


# ---------------------------------------------------------------- helpers

def _g(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def _role(p):
    roles = _g(p, "identity", "roles") or []
    return roles[0] if roles else None


def _adult(p, species):
    i, a = p.get("identity", {}), p.get("appearance", {})
    adult_at = _g(species, i.get("species"), "lifespan", "adult_at")
    age, apparent = i.get("age"), a.get("apparent_age")
    if not isinstance(age, int) or not isinstance(apparent, int):
        return False
    return (age >= max(age_floor(p), adult_at if isinstance(adult_at, int) else 18) and apparent >= 18
            and i.get("life_stage") not in {"child", "adolescent"})


def _full(p, species):
    cls = p.get("entity_class", _g(p, "identity", "entity_class"))
    if cls not in FULL_CLASSES:
        return False
    sp = species.get(_g(p, "identity", "species")) if species else None
    return cls is not None or not isinstance(sp, dict) or sp.get("humanoid", True)


def _norm(text):
    return " ".join(WORD.findall(str(text).casefold()))


def _jaccard(a, b):
    a, b = set(WORD.findall(a.casefold())), set(WORD.findall(b.casefold()))
    return len(a & b) / len(a | b) if a | b else 1.0


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def _temperament_category(vocab, tag):
    return vocab["temperament"]["tags"].get(tag)


def _descriptors(p):
    """Behavioural fingerprint beyond the trait vector (NPC-03: similarity also considers behaviour and speech)."""
    pers, liv = p.get("personality", {}), _g(p, "personality", "living") or {}
    return {"temperament": (pers.get("temperament_tags") or [None])[0], "humour": pers.get("humor_style"),
            "speech": _g(p, "speech", "style"), "mood": _g(liv, "baseline_mood", "tag"),
            "ambition": _g(liv, "ambition", "tag"), "flaw": _g(liv, "significant_flaw", "tag")}


def _linked(p, q):
    ids = {l.get("id") for l in (_g(p, "relationships", "family") or []) + (_g(p, "relationships", "others") or [])}
    hp, hq = _g(p, "relationships", "household"), _g(q, "relationships", "household")
    return q.get("id") in ids or (hp is not None and hp == hq)


def resolve(contracts, role_id, key, roles=None):
    """Role override > category (by role id or section) > defaults."""
    if key in contracts.get("roles", {}).get(role_id, {}):
        return contracts["roles"][role_id][key]
    section = (roles or {}).get(role_id, {}).get("section")
    if section is None and role_id and re.match(r"^s\d+-", role_id):
        section = int(role_id[1:role_id.index("-")])
    for cat in contracts.get("categories", {}).values():
        if key in cat and (role_id in cat.get("roles", []) or section in cat.get("sections", [])):
            return cat[key]
    return contracts.get("defaults", {}).get(key)


# ---------------------------------------------------------------- per-profile checks

def _vocab_errors(cid, p, vocab):
    errors = []
    pers, liv = p.get("personality", {}), _g(p, "personality", "living") or {}
    checks = [("temperament", t, vocab["temperament"]["tags"]) for t in pers.get("temperament_tags") or []]
    checks += [("humour", pers.get("humor_style"), vocab["humour"]), ("speech style", _g(p, "speech", "style"), vocab["speech_styles"]),
               ("mood", _g(liv, "baseline_mood", "tag"), vocab["moods"]), ("ambition", _g(liv, "ambition", "tag"), vocab["motivations"]),
               ("everyday flaw", _g(liv, "everyday_flaw", "tag"), vocab["flaws"]),
               ("significant flaw", _g(liv, "significant_flaw", "tag"), vocab["flaws"])]
    checks += [("fear", t, vocab["fears"]) for t in liv.get("fear_tags") or []]
    checks += [("value", t, vocab["values"]) for t in liv.get("value_tags") or []]
    checks += [("trigger", _g(t, "tag"), vocab["triggers"]) for t in liv.get("triggers") or []]
    for label, tag, allowed in checks:
        if tag is not None and tag not in allowed:
            errors.append(f"{cid}: unknown {label} tag {tag!r} (vocabulary.json)")
    return errors


def _missing(cid, p, adult, eligible):
    errors = []
    pers, liv = p.get("personality") or {}, _g(p, "personality", "living")
    if not isinstance(liv, dict):
        errors.append(f"{cid}: missing living-person checklist (personality.living)")
    else:
        errors += [f"{cid}: missing living-person item personality.living.{k}" for k in LIVING_FIELDS if not liv.get(k)]
    for path in (("personality", "temperament_tags"), ("personality", "humor_style"), ("personality", "public_face"),
                 ("personality", "private_self"), ("personality", "contradiction"), ("personality", "habits"),
                 ("speech", "style"), ("speech", "samples"), ("schedule",), ("appearance", "body_build"),
                 ("appearance", "marks"), ("identity", "class_band")):
        if path[0] == "speech" and entity_class(p) == "spirit" and "speech" not in p:
            continue                                   # a mute spirit has no speech block (schema: speech optional)
        if not _g(p, *path):
            errors.append(f"{cid}: missing mandatory {'.'.join(path)}")
    romance, attractive = _g(p, "relationships", "romance"), _g(p, "appearance", "attractiveness")
    if not adult:
        if romance is not None:
            errors.append(f"{cid}: minor or immature character cannot carry a romance profile")
        if attractive is not None:
            errors.append(f"{cid}: minor or immature character cannot carry an attractiveness classification")
        return errors
    if attractive is None:
        errors.append(f"{cid}: adult requires appearance.attractiveness")
    if eligible and not isinstance(romance, dict):
        errors.append(f"{cid}: uncommitted adult requires relationships.romance")
    elif isinstance(romance, dict):
        errors += [f"{cid}: missing romance item relationships.romance.{k}" for k in ROMANCE_FIELDS if not romance.get(k)]
    return errors


def _adapted(cid, p):
    """NPC-05 adapted per entity class (NPC-12): animals, familiars and creatures take the compact nature block
    (behaviour, temperament, routine, bond, diet) with fears, habits and a schedule; spirits, divine beings and
    constructs take their class block. Nothing humanoid is demanded of them."""
    cls, errors = entity_class(p), []
    if cls in BEAST_CLASSES:
        nature = p.get("nature")
        if not isinstance(nature, dict):
            errors.append(f"{cid}: {cls} requires the nature block (behaviour, temperament, routine, bond, diet)")
        else:
            errors += [f"{cid}: missing nature.{k}" for k in NATURE_FIELDS if not nature.get(k)]
        for path in (("personality", "fears"), ("personality", "habits"), ("schedule",)):
            if not _g(p, *path):
                errors.append(f"{cid}: missing mandatory {'.'.join(path)}")
    if cls in CLASS_BLOCKS and not isinstance(p.get(CLASS_BLOCKS[cls]), dict):
        errors.append(f"{cid}: {cls} requires the {CLASS_BLOCKS[cls]} block")
    if cls in NO_ROMANCE_CLASSES:
        if _g(p, "relationships", "romance") is not None or _g(p, "relationships", "availability") is not None:
            errors.append(f"{cid}: {cls} carries no romance profile or availability")
        if _g(p, "appearance", "attractiveness") is not None:
            errors.append(f"{cid}: {cls} carries no attractiveness classification")
    return errors


def _consistency(cid, p, vocab):
    errors, warnings = [], []
    pers = p.get("personality") or {}
    traits = pers.get("traits") or {}
    pub, priv = pers.get("public_face"), pers.get("private_self")
    if isinstance(pub, str) and isinstance(priv, str):
        if _norm(pub) == _norm(priv):
            errors.append(f"{cid}: public_face and private_self are identical")
        elif _jaccard(pub, priv) >= 0.7:
            warnings.append(f"{cid}: public_face and private_self barely differ")
    tags = pers.get("temperament_tags") or []
    cats = [_temperament_category(vocab, t) for t in tags]
    for tag, cat in zip(tags, cats):
        for trait, (lo, hi) in vocab["temperament"]["categories"].get(cat, {}).get("traits", {}).items():
            v = traits.get(trait)
            if not isinstance(v, int):
                continue
            gap = max(lo - v, v - hi, 0)
            if gap >= 2:
                errors.append(f"{cid}: temperament {tag!r} contradicts {trait} {v} (expects {lo}..{hi})")
            elif gap == 1:
                warnings.append(f"{cid}: temperament {tag!r} sits uneasily with {trait} {v} (expects {lo}..{hi})")
    for a, b in vocab["temperament"]["exclusive_pairs"]:
        if a in cats and b in cats:
            warnings.append(f"{cid}: temperament tags pair {a} with {b}; make sure personality.contradiction explains it")
    prose = " ".join(str(x) for x in (pub, pers.get("temperament"), pers.get("social")) if isinstance(x, str))
    for rx, trait, (lo, hi) in PROSE_CUES:
        m, v = rx.search(prose), traits.get(trait)
        if m and isinstance(v, int) and not lo <= v <= hi:
            warnings.append(f"{cid}: prose calls them {m.group(0)!r} but {trait} is {v}")
    avail, attract = _g(p, "relationships", "availability", "presentation"), _g(p, "appearance", "attractiveness")
    if avail == "attractive" and attract in LOW_ATTRACTIVENESS:
        errors.append(f"{cid}: availability presentation 'attractive' contradicts attractiveness {attract!r}")
    if avail == "ordinary" and attract in {"very_attractive", "exceptional"}:
        warnings.append(f"{cid}: availability presentation 'ordinary' with attractiveness {attract!r}")
    return errors, warnings + _speech(cid, p, traits)


def _speech(cid, p, traits):
    warnings = []
    samples = [s for s in _g(p, "speech", "samples") or [] if isinstance(s, str)]
    length = _g(p, "speech", "sentence_len")
    sentences = [s for x in samples for s in re.split(r"[.!?]+", x) if WORD.search(s)]
    if not sentences or length not in SENTENCE_WORDS:
        return warnings
    avg = sum(len(WORD.findall(s.casefold())) for s in sentences) / len(sentences)
    lo, hi = SENTENCE_WORDS[length]
    if not lo <= avg <= hi:
        warnings.append(f"{cid}: speech samples average {avg:.1f} words per sentence but sentence_len is {length}")
    soc, ass = traits.get("sociability"), traits.get("assertiveness")
    if length == "long" and isinstance(soc, int) and soc <= -1:
        warnings.append(f"{cid}: long sentences for a taciturn character (sociability {soc})")
    if length == "long" and ass == 2:
        warnings.append(f"{cid}: long sentences for a blunt character (assertiveness 2)")
    if length == "short" and soc == 2 and isinstance(ass, int) and ass <= 0:
        warnings.append(f"{cid}: short sentences for a talkative, yielding character")
    return warnings


# ---------------------------------------------------------------- cohort checks

def _distribution(label, tag_lists, n_target, complete, spec, vocab, tol, small):
    errors, warnings = [], []
    if not spec or not tag_lists:
        return errors, warnings
    n = len(tag_lists)
    counts = Counter()
    for tags in tag_lists:
        tags = tags[:1] if spec.get("count") == "primary" else tags
        keys = {(_temperament_category(vocab, t) or t) if spec.get("by") == "category" else t for t in tags}
        counts.update(keys)
    ranges = dict(spec["ranges"])
    if spec.get("count") == "primary":
        ranges.update({k: [0.0, 0.0] for k in counts if k not in ranges})
    if not complete:
        if n_target < small:
            return errors, warnings
        for key, (lo, hi) in sorted(ranges.items()):
            if counts[key] > math.ceil(hi * n_target - 1e-9) + tol:
                warnings.append(f"{label}: {key} already {counts[key]} of a planned {n_target} (max {hi:.0%})")
        return errors, warnings
    for key, (lo, hi) in sorted(ranges.items()):
        c, lo_c, hi_c = counts[key], math.floor(lo * n + 1e-9), math.ceil(hi * n - 1e-9)
        msg = f"{label}: {key} {c}/{n} outside {lo:.0%}-{hi:.0%}"
        if c < lo_c - tol or c > hi_c + tol:
            errors.append(msg)
        elif c < lo_c or c > hi_c:
            warnings.append(msg + " (within tolerance)")
    return errors, warnings


def _cohort(rid, members, contracts, roles, vocab, species, dist):
    errors, warnings = [], []
    qty = roles.get(rid, {}).get("qty")
    complete = qty is not None and len(members) >= qty
    tol = contracts.get("tolerance", {}).get("people", 1)
    small = contracts.get("tolerance", {}).get("small_cohort_size", 8)
    ids = sorted(members)
    for i, a in enumerate(ids):
        pa = members[a]
        ta = _g(pa, "personality", "traits") or {}
        for b in ids[i + 1:]:
            pb = members[b]
            tb = _g(pb, "personality", "traits") or {}
            if not ta or set(ta) != set(tb):
                continue
            d = sum(abs(ta[k] - tb[k]) for k in ta)
            if d == 0:
                errors.append(f"{rid}: {a} and {b} have identical personality trait vectors")
                continue
            if d >= dist:
                continue
            justified = any(e.get("id") == other for x, other in ((pa, b), (pb, a))
                            for e in _g(x, "personality", "similarity_exception") or [])
            if justified:
                continue
            da, db = _descriptors(pa), _descriptors(pb)
            shared = [k for k in da if da[k] is not None and da[k] == db[k]]
            msg = f"{rid}: {a} and {b} trait distance {d} < {dist}"
            if len(shared) >= 3:
                errors.append(f"{msg} and they also share {', '.join(shared)}; differentiate or add personality.similarity_exception")
            else:
                warnings.append(f"{msg} (differ in behaviour/speech; add personality.similarity_exception if intended)")
    tics = defaultdict(list)
    for cid in ids:
        tic = _g(members[cid], "personality", "engine", "tic")
        if isinstance(tic, str) and _norm(tic):
            tics[_norm(tic)].append(cid)
    errors += [f"{rid}: identical distinctive tic for {', '.join(v)}" for v in tics.values() if len(v) > 1]
    humour = Counter(_g(members[c], "personality", "humor_style") for c in ids)
    humour.pop(None, None)
    limit = resolve(contracts, rid, "humour_max_share", roles)
    if limit is not None and len(ids) >= 4:
        for style, c in humour.items():
            if c > max(1, math.ceil(limit * len(ids))):
                warnings.append(f"{rid}: humour style {style!r} {c}/{len(ids)} exceeds {limit:.0%}")
    tags = [list(_g(members[c], "personality", "temperament_tags") or []) for c in ids]
    tags = [t for t in tags if t]
    e, w = _distribution(f"{rid} temperament", tags, qty or len(ids), complete,
                         resolve(contracts, rid, "temperament", roles), vocab, tol, small)
    errors += e
    warnings += w
    open_adults = [members[c] for c in ids if _adult(members[c], species)
                   and _g(members[c], "relationships", "availability", "interest") == "open"]
    styles = [[_g(p, "relationships", "romance", "style")] for p in open_adults if _g(p, "relationships", "romance", "style")]
    if complete:  # how many will be romance-open is unknown until the cohort is complete
        e, w = _distribution(f"{rid} romance style", styles, len(styles), True,
                             resolve(contracts, rid, "romance", roles), vocab, tol, small)
        errors += e
        warnings += w
    singles = [members[c] for c in ids if _adult(members[c], species)
               and _g(members[c], "relationships", "availability", "status") in AVAILABLE]
    if (complete and len(singles) >= small and not resolve(contracts, rid, "all_singles_open_allowed", roles)
            and all(_g(p, "relationships", "availability", "interest") == "open" for p in singles)):
        warnings.append(f"{rid}: every uncommitted adult is seeking romance; single NPCs are not all seeking (NPC-04)")
    return errors, warnings


# ---------------------------------------------------------------- library-wide text checks

def _stock_phrases(profiles):
    warnings, users = [], defaultdict(set)
    for cid, p in profiles.items():
        found = {m.group(0).casefold() for s in _strings(p) for m in STOCK_RE.finditer(s)}
        for phrase in found:
            users[re.sub(r"\s+", " ", phrase)].add(cid)
        if len(found) >= 3:
            warnings.append(f"{cid}: uses {len(found)} stock phrases ({', '.join(sorted(found))})")
    limit = max(2, math.ceil(0.05 * len(profiles)))
    for phrase, ids in sorted(users.items()):
        if len(ids) > limit:
            warnings.append(f"stock phrase {phrase!r} in {len(ids)} profiles: {', '.join(sorted(ids)[:8])}")
    return warnings


def _shingles(text, n=5):
    words = WORD.findall(text.casefold())
    return {" ".join(words[i:i + n]) for i in range(len(words) - n + 1)}


def _repeated_text(profiles, min_shared=4, max_df=5):
    warnings = []
    index, hooks = defaultdict(set), defaultdict(set)
    for cid, p in profiles.items():
        text = " ".join(list(_strings(p.get("hooks") or [])) + list(_strings(p.get("history") or {})))
        for sh in _shingles(text):
            index[sh].add(cid)
        for h in p.get("hooks") or []:
            if isinstance(h, str) and _norm(h):
                hooks[_norm(h)].add(cid)
    pairs = Counter()
    for ids in index.values():
        if 2 <= len(ids) <= max_df:
            s = sorted(ids)
            for i, a in enumerate(s):
                for b in s[i + 1:]:
                    pairs[a, b] += 1
    for (a, b), c in sorted(pairs.items()):
        if c >= min_shared and not (_linked(profiles[a], profiles[b]) or _linked(profiles[b], profiles[a])):
            warnings.append(f"{a} and {b}: hooks/history repeat {c} five-word passages")
    warnings += [f"identical hook in {', '.join(sorted(ids))}" for ids in hooks.values() if len(ids) > 1]
    return warnings


# ---------------------------------------------------------------- library-wide repetition (food, hobby, devices)

KEY_CUT = re.compile(r"[,;:(]|\s(?:with|in|on|from|at|eaten|when|while|after|before|for|that|which|bought|made|served)\s")
KEY_LEAD = re.compile(r"^(?:(?:a|an|the|any|his|her|their|some|good|proper|fresh|hot|cold|plain|old)\s+)+")


def load_repetition():
    path = ROOT / "repetition_standards.json"
    return _json(path) if path.exists() else {"food": {}, "hobby": {}, "plot_devices": {"phrases": {}}}


CONCEPT_FIELDS = {"hobby": ("hobby",), "favourite": ("food", "favourite"), "disliked": ("food", "disliked"),
                  "possession": ("possession",)}


def load_concepts(path=None):
    """contracts/repetition_concepts.json: hobby, food and possession concepts counted across wordings."""
    p = Path(path) if path else ROOT / "contracts" / "repetition_concepts.json"
    return _json(p) if p.exists() else {"concepts": [], "grandfathered": {"items": {}}}


def concept_hits(profile, concepts):
    """The concept ids one profile uses: a concept counts when one of its fields matches all its patterns and none
    of its exclusions (kites flown, built or owned are one concept whatever the wording)."""
    liv = _g(profile, "personality", "living") or {}
    texts = {}
    for name, path in CONCEPT_FIELDS.items():
        v = liv
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        if isinstance(v, str) and v.strip():
            texts[name] = v
    out = set()
    for c in concepts:
        for name in c.get("fields") or CONCEPT_FIELDS:
            t = texts.get(name)
            if t and all(re.search(rx, t, re.I) for rx in c.get("all") or ()) and \
                    not any(re.search(rx, t, re.I) for rx in c.get("exclude") or ()):
                out.add(c["id"])
                break
    return out


def repetition_key(text):
    """The head phrase of a free-text food or hobby: text before the first comma or qualifying preposition, without
    leading articles. "fried sprats in a paper twist, eaten walking" -> "fried sprats"."""
    t = " ".join(str(text).casefold().split())
    t = KEY_CUT.split(" " + t + " ", maxsplit=1)[0].strip()
    t = KEY_LEAD.sub("", t)
    return " ".join(WORD.findall(t))


GENERIC_ACTIVITY = frozenset({"keeping", "playing", "growing", "making", "collecting", "copying", "reading", "writing",
                              "breeding", "building", "taking", "going", "mending", "tending", "raising", "watching"})
HOBBY_FILLER = frozenset({"a", "an", "the", "her", "his", "their", "own", "old", "small", "little", "and", "of"})


def hobby_key(text):
    """A hobby's activity: its leading -ing word ("fishing the mill pond" -> "fishing"); for a generic verb
    ("keeping", "playing") the verb and its object ("keeping bees"); otherwise its first two words."""
    words = [w for w in repetition_key(text).split() if w not in HOBBY_FILLER]
    if words and words[0].endswith("ing") and words[0] not in GENERIC_ACTIVITY:
        return words[0]
    return " ".join(words[:2])


# Near-identical items (batch-5 review, 2026-11-26): "grilled squid" and "squid grilled on a skewer", "goat ribs
# roasted" and "goat ribs slow-roasted", "plays knucklebones" and "knucklebones for coppers", "refereeing the
# dockhands' wrestling bouts" and "wrestling at the fair rings" are one dish or one pastime. near_food_key drops
# serving vessels, cooking methods, temperature and word order; a dish that is only a staple ("bread", "oatcakes",
# "fish") keeps its method ("fried oatcakes") or gives no near key at all, so generic words never pool.
FOOD_METHOD = frozenset("""
fried grilled roasted roast smoked boiled baked stewed toasted poached steamed pickled salted dried cured raw charred
seared braised broiled griddled scorched blackened spitted skewered stuffed glazed crisp crispy hot cold warm fresh
thick thin plain whole sliced chopped minced mashed crushed cooked melted burnt slow stone ash fire deep pan spit
""".split())
FOOD_STAPLE = frozenset("""
bread flatbread oatcake bannock crispbread loaf roll bun biscuit cake pie pudding porridge gruel pottage soup stew broth
fish meat mutton pork beef lamb sausage egg bacon ham cheese milk apple fruit vegetable rice bean tea ale wine beer
water food dish meal thing sweet
""".split())
FOOD_VAGUE = frozenset("anything everything something any kind kinds form sort sorts own".split())
FOOD_VESSEL = re.compile(r"^(?:(?:a|an|the|his|her|their|one|two|three|some)\s+)?(?:pot|bowl|cup|heel|slice|plate|dish|"
                         r"crock|jug|mug|handful|wedge|loaf|round|basket|bag|twist|skewer|stick|piece|hunk|chunk|lump|"
                         r"platter|pan|kettle|bucket|pint|glass|flask|jar|pair|few)s?\s+of\s+")
FOOD_CUT = re.compile(r"\s(?:over|under|until|like|than|so|cut|done|the way|as|of any|in any)\s")
PLAY_VERB = frozenset({"play", "plays", "playing", "played"})
SPECTATOR_VERB = frozenset({"refereeing", "watching", "judging", "umpiring", "betting", "following", "attending"})


def _singular(w):
    for suf, rep in (("ies", "y"), ("oes", "o"), ("ses", "s"), ("s", "")):
        if len(w) > 3 and w.endswith(suf) and not w.endswith(("ss", "us", "is")):
            return w[:-len(suf)] + rep
    return w


def near_food_key(text):
    """A food's dish, order-free and without vessel, method or temperature: "squid grilled on a skewer" and "grilled
    squid" -> "squid"; "goat ribs slow-roasted" -> "goat rib". A lone staple keeps its method ("fried oatcakes" ->
    "fried oatcake") and a bare staple ("bread", "fish of any kind") gives "" (no near key)."""
    t = FOOD_VESSEL.sub("", " ".join(str(text).casefold().split()))
    t = FOOD_CUT.split(" " + t + " ", maxsplit=1)[0]
    words = [re.sub(r"'s?$", "", w) for part in repetition_key(t).split() for w in part.split("-")]
    content = [_singular(w) for w in words if w and w not in HOBBY_FILLER and w not in FOOD_VAGUE]
    core = [w for w in content if w not in FOOD_METHOD]
    if not core:
        return ""
    if len(core) == 1 and core[0] in FOOD_STAPLE:
        return " ".join(sorted(content)) if len(content) > 1 else ""
    return " ".join(sorted(core))


def near_hobby_key(text):
    """A hobby's pastime with play and spectator verbs dropped and nouns singular: "plays knucklebones with the stable
    boy" and "knucklebones for coppers" -> "knucklebone"; "refereeing the dockhands' wrestling bouts" -> "wrestling"."""
    words = [w for w in repetition_key(text).split() if w not in HOBBY_FILLER]
    if words and words[0] in PLAY_VERB | SPECTATOR_VERB:
        words = [w for w in words[1:] if w not in ("on", "at") and not w.endswith("'")]
    if words and words[0].endswith("ing") and words[0] not in GENERIC_ACTIVITY:
        return words[0]
    return " ".join(_singular(w) for w in words[:2])


def repetition_findings(profiles, standards=None, accepted=None, over_limit=None):
    """Warnings: the same liked or disliked food, hobby or configured plot-device phrase in more profiles than
    repetition_standards.json allows. Each food and hobby counts under its head key (repetition_key, hobby_key) and
    under its near key (near_food_key, near_hobby_key), so the same dish or pastime in different wording pools; a
    configured distinctive ingredient (food.ingredients) counts wherever it appears in a food. A group already
    reported under another key with the same profiles is not repeated. `accepted` maps a profile id to the keys
    ("hobby:fishing") its current independent review accepts (REVIEW_RECORDS.md); accepting any key of an item
    accepts all its keys, and an accepting profile does not count toward the limit. `grandfathered.items` maps
    "<label>:<key>" to profiles approved before the near-key check (owner decision 2026-11-26): they count toward the
    limit, but a group warns only while it holds a profile not grandfathered for that key. Concepts
    (contracts/repetition_concepts.json, or `standards["concept_table"]`) pool one hobby, food or possession across
    wordings ("kite-flying", "a home-made linen kite") under "concept:<id>", capped by concept.max_profiles, with their
    own grandfathered list. `over_limit`, when a list,
    receives ("<label>:<key>", ids) for every group above its limit, grandfathered or not (to build that list)."""
    std = standards or load_repetition()
    table = std["concept_table"] if "concept_table" in std else load_concepts()
    old = {**((table.get("grandfathered") or {}).get("items") or {}), **((std.get("grandfathered") or {}).get("items") or {})}
    accepted = accepted or {}
    users = defaultdict(set)
    item_keys = defaultdict(set)              # (cid, label, key) -> every key of the same item
    ingredients = (std.get("food") or {}).get("ingredients") or {}

    def add(cid, section, label, keys):
        keys = {k for k in keys if k}
        for k in keys:
            users[(section, label, k)].add(cid)
            item_keys[(cid, label, k)] |= keys

    for cid, p in profiles.items():
        liv = _g(p, "personality", "living") or {}
        food = liv.get("food") if isinstance(liv.get("food"), dict) else {}
        for side, label in (("favourite", "liked food"), ("disliked", "disliked food")):
            if isinstance(food.get(side), str):
                t = food[side]
                add(cid, "food", label, {repetition_key(t), near_food_key(t)} |
                    {name for name, rx in ingredients.items() if re.search(rx, t, re.I)})
        if isinstance(liv.get("hobby"), str):
            add(cid, "hobby", "hobby", {hobby_key(liv["hobby"]), near_hobby_key(liv["hobby"])})
        for k in concept_hits(p, table.get("concepts") or []):
            add(cid, "concept", "concept", {k})
        text = " ".join(_strings(p))
        for name, rx in (std.get("plot_devices", {}).get("phrases") or {}).items():
            if re.search(rx, text, re.I):
                users[("plot_devices", "plot device", name)].add(cid)
    warnings, seen = [], set()
    for (section, label, key), ids in sorted(users.items(), key=lambda kv: (kv[0][0], kv[0][1], -len(kv[0][2]), kv[0][2])):
        limit = (std.get(section) or {}).get("max_profiles", 2)
        ids = {c for c in ids
               if not any(f"{label}:{k}" in accepted.get(c, ()) for k in item_keys.get((c, label, key), {key}))}
        if len(ids) > limit and over_limit is not None:
            over_limit.append((f"{label}:{key}", sorted(ids)))
        if len(ids) > limit and ids - set(old.get(f"{label}:{key}", ())) and (label, frozenset(ids)) not in seen:
            seen.add((label, frozenset(ids)))
            warnings.append(f"repetition: {label} {key!r} in {len(ids)} profiles (limit {limit}): {', '.join(sorted(ids)[:12])}"
                            f" (a reviewer may accept it as '{label}:{key}')")
    return warnings


# ---------------------------------------------------------------- entry points

def _profiles(profiles):
    if isinstance(profiles, dict):
        return dict(profiles)
    return {p["id"]: p for p in profiles}


def quality_findings(profiles, contracts=None, *, species=None, roles=None, vocabulary=None, distance=None, accepted=None):
    """Return (errors, warnings) for a batch, a cohort or the whole library. Incomplete cohorts never fail on
    distributions. The receptionist 75% attractive+single+open quota stays in production_romance.cohort_findings."""
    profiles = _profiles(profiles)
    contracts = contracts if contracts is not None else load_contracts()
    species = species if species is not None else species_rules()
    roles = roles if roles is not None else load_roles()
    vocab = vocabulary or load_vocabulary()
    dist = distance or min_distance()
    errors, warnings = [], []
    cohorts = defaultdict(dict)
    for cid, p in sorted(profiles.items()):
        if not _full(p, species):
            errors += _adapted(cid, p)
            continue
        adult = _adult(p, species)
        eligible = adult and _g(p, "relationships", "availability", "status") in AVAILABLE
        errors += _vocab_errors(cid, p, vocab) + _missing(cid, p, adult, eligible)
        if entity_class(p) in CLASS_BLOCKS:
            errors += _adapted(cid, p)                 # spirits and divine beings: their supernatural block too
        e, w = _consistency(cid, p, vocab)
        errors += e
        warnings += w
        if _role(p):
            cohorts[_role(p)][cid] = p
    for rid, members in sorted(cohorts.items()):
        e, w = _cohort(rid, members, contracts, roles, vocab, species, dist)
        errors += e
        warnings += w
    warnings += _stock_phrases(profiles) + _repeated_text(profiles) + repetition_findings(profiles, accepted=accepted)
    return errors, warnings


def cohort_report(profiles, role_id, contracts=None, *, species=None, roles=None, vocabulary=None):
    """Counts for one role cohort: progress, temperament (primary and any-tag categories), humour, romance styles."""
    profiles = _profiles(profiles)
    contracts = contracts if contracts is not None else load_contracts()
    species = species if species is not None else species_rules()
    roles = roles if roles is not None else load_roles()
    vocab = vocabulary or load_vocabulary()
    members = {c: p for c, p in profiles.items() if _role(p) == role_id}
    qty = roles.get(role_id, {}).get("qty")
    primary, cats, humour, romance, status = Counter(), Counter(), Counter(), Counter(), Counter()
    for p in members.values():
        tags = _g(p, "personality", "temperament_tags") or []
        primary.update(tags[:1])
        cats.update({_temperament_category(vocab, t) or t for t in tags})
        humour[_g(p, "personality", "humor_style") or "missing"] += 1
        if _adult(p, species):
            status[_g(p, "relationships", "availability", "status") or "missing"] += 1
            if _g(p, "relationships", "availability", "interest") == "open":
                romance[_g(p, "relationships", "romance", "style") or "missing"] += 1
    errors, warnings = quality_findings(members, contracts, species=species, roles=roles, vocabulary=vocab)
    return {"role": role_id, "members": len(members), "target": qty, "complete": qty is not None and len(members) >= qty,
            "temperament_primary": dict(primary), "temperament_categories": dict(cats), "humour": dict(humour),
            "adult_status": dict(status), "romance_open_styles": dict(romance),
            "contracts": {k: resolve(contracts, role_id, k, roles) for k in ("temperament", "romance", "humour_max_share")},
            "errors": errors, "warnings": warnings}


if __name__ == "__main__":
    print(json.dumps(capacity_report(), indent=1))
