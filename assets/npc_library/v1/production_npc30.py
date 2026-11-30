"""NPC-30 (owner ruling 2026-11-26): emotional-portrait clothing, adult terminology, story-premise registry.

    clothing_findings(profile)          -> errors   slot 05 clothing is an exact copy of slot 01 clothing
    juvenile_findings(profile, minor)   -> errors   an adult is never described as a boy, girl, lad, child ...
    framing_findings(profile)           -> errors   a head-and-shoulders/bust/close-up variant needs nothing below the shoulders
    device_findings(profiles)           -> (errors, warnings) saturated and banned devices (contracts/saturated_devices.json)
    npc30_findings(profile, minor)      -> (errors, warnings)
    premise_entry(profile)              -> the registry row of one character
    premise_registry(profiles)          -> {"characters": {id: row}} (registry/premises.json)
    premise_candidates(registry, profiles, threshold) -> ranked similar pairs for independent adjudication

Rule 1 (hard): the "emotional" variant's clothing equals the "master_portrait" variant's clothing character for
character. The emotional portrait changes only expression, posture and fitting surroundings.

Rule 3 (hard): in an adult's own descriptive fields (identity, appearance, personality, visual prompts) a juvenile
noun (boy, girl, lad, lass, child, kid, youngster, urchin ...) never names the character in the present. Only
references to the character are flagged: the head noun of the phrase that opens a field or clause ("The shy elf
girl at the herb row"), or a present-tense copula after a pronoun ("she is still a girl"). Past framing ("as a
boy", "when she was a girl", "boyhood"), similes ("like a boy"), possessives and other people ("a baker's boy",
"the girl's milking", "children"), quoted speech, capitalised nicknames in prose ("the Oven Boy"), kid leather ("kid
gloves"), history, hooks, relationships, speech and a minor's own profile all pass. An opening place or audience
phrase ("At Pennarloch, the quiet post lad") does not hide the head noun. Names (batch-7 review, name_findings):
aliases, titles and the preferred name, and naming phrases ("known as Dimpsey's girl", "call him the post lad"),
fail when a juvenile noun heads the name, possessive, job-noun and capitalised forms included; past names, other
people and bare quoted address pass; batch 1-6 hits are grandfathered by id (contracts/adult_terms.json).

Rule 2's concealment half lives with the other hook checks (production_npc27.concealment_gaps).

Rule 7 (warning, report only): the premise registry holds, per character, the primary motivation, central
conflict, significant flaw, defining historical event and hook premises as short normalised text drawn from
existing fields. `premise_candidates` screens all pairs by TF-IDF cosine over content stems (no model, no
dependency, about two seconds for 400) and ranks the pairs above the threshold; independent reviewers adjudicate
only those. A pair is exempt only when it is linked (household or recorded relationship) and its similarity is
carried by what the two deliberately share (a person, place or event both name): without those sentences the
residual similarity falls below the threshold. Household membership alone exempts nothing.

Deterministic, pure standard library. Rules 1 and 3 are wired into npc_library.validate through
profile_depth_findings; the registry is written by `npc_library.py premises`.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter
from itertools import combinations
from pathlib import Path

from production_npc27 import CAP, STOP, WORD, _own_names, _stem, entities

# ---------------------------------------------------------------- rule 1: emotional clothing


def clothing_findings(profile: dict) -> list[str]:
    variants = {v.get("slot"): v for v in (profile.get("visuals") or {}).get("variants") or [] if isinstance(v, dict)}
    master, emotional = variants.get("master_portrait"), variants.get("emotional")
    if master is None or emotional is None:
        return []                              # slot completeness is validate's own check
    out = []
    if "wardrobe_change_reason" in emotional:  # export would inject it into the prompt as an intentional change
        out.append(f"{emotional.get('id', 'emotional')}: the emotional variant carries no wardrobe_change_reason; its "
                   "clothing is the primary portrait's, unchanged (NPC-30)")
    a, b = master.get("clothing"), emotional.get("clothing")
    if not isinstance(a, str) or not isinstance(b, str) or not a.strip() or not b.strip():
        return out + ["visuals: the master_portrait and emotional variants both need clothing (NPC-30)"]
    if a != b:
        out.append(f"{emotional.get('id', 'emotional')}: clothing must be an exact copy of the master_portrait clothing; "
                   "the emotional portrait changes only expression, posture and surroundings (NPC-30)")
    return out


# ---------------------------------------------------------------- rule 3: adult terminology

JUVENILE = (r"boy|girl|lad|laddie|lass|lassie|child|kid|kiddie|youngster|urchin|schoolboy|schoolgirl|"
            r"tomboy|youngling|stripling|whelp|brat|imp")
TERM = re.compile(r"\b(" + JUVENILE + r")\b", re.I)
# Fields of the character's own description. Hooks, history, relationships, speech, schedule and wardrobe are not
# read; aliases are names other people use (speech). OPEN_PATH fields describe the character as a whole, so the noun
# that opens them (or a clause in them) names the character; list fields (fears, principles, goals ...) mostly speak
# of other people and take only the copula rule.
SELF_PATH = re.compile(r"^(?:identity\.(?:social_class|occupation|culture|origin)|appearance\.|personality\.|"
                       r"history\.reputation$|"
                       r"visuals\.variants\[\d+\]\.(?:expression|pose|framing|clothing|lighting))")
OPEN_PATH = re.compile(r"^(?:identity\.(?:social_class|occupation|culture|origin)|history\.reputation$|"
                       r"appearance\.(?:master|build|posture|species_features|proportions|grooming)$|"
                       r"personality\.(?:public_face|private_self|contradiction|temperament|motivation)$|"
                       r"visuals\.variants\[\d+\]\.(?:expression|pose|framing|clothing))")
SKIP_PATH = re.compile(r"\.negative|\.living\.triggers")
DET = r"(?:(?:the|a|an|this|that|still|only|just|little more than|no more than|nothing but|barely more than)\s+)"
# A modifier inside the opening noun phrase: no verb, preposition or conjunction (those end the phrase).
NOT_MOD = frozenset("""
is are was were be been has have had who which that whose whom with without from of in on at by for to as into
and or but nor so when while where after before since because if though although than like his her their its my
your our whose being calls called keeps kept tells told says said goes went comes came every each no any some all
other another one two three every
""".split())
PAST_LEAD = re.compile(r"(?:\bas an?|\bwhen (?:he|she|they|it) (?:was|were)(?: (?:still|only|just))? an?|"
                       r"\bsince (?:he|she|they|it) (?:was|were)(?: (?:still|only|just))? an?|\bfrom an?|\blike an?|"
                       r"\bas if (?:he|she|they) (?:were|was) an?|\bas though (?:he|she|they) (?:were|was) an?|"
                       r"\bonce an?|\bthen an?|\bformerly an?)(?:\s+[\w'-]+){0,3}\s*$", re.I)
COPULA = re.compile(r"\b(?:he|she|they|it)\s+(?:is|are|'s|remains?|seems?|looks?|stays?)\s+" + DET + r"*"
                    r"(?:[\w'-]+\s+){0,3}(" + JUVENILE + r")\b(?!['’]s)", re.I)
CLAUSE = re.compile(r"(?:^|[.;:!?]\s+|—\s*|--\s*)")
QUOTED = re.compile(r"[\"“][^\"”]*[\"”]|(?<![A-Za-z])'[^']{1,60}'(?![A-Za-z])")
LEATHER = re.compile(r"\bkid(?=[ -](?:gloves?|leather|skin|slippers?|boots?|shoes?|hide|mitts?|purse)\b)", re.I)


def _walk(node, path=""):
    if isinstance(node, str):
        yield path, node
    elif isinstance(node, dict):
        for k, v in node.items():
            if not str(k).startswith("_"):
                yield from _walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _walk(v, f"{path}[{i}]")


def _opening_head(text: str, start: int, end: int) -> bool:
    """The juvenile word at text[start:end] is the head of the noun phrase that opens a field or clause."""
    if end < len(text) and text[end:end + 2] in ("'s", "’s"):
        return False                                      # possessive: "a boy's boots" is someone else
    if end < len(text) and text[end] == "-":
        return False                                      # compound: "pot-boy" names another person's job
    before = text[:start]
    lead = CLAUSE.split(before)[-1] if CLAUSE.search(before) else before
    if before and not lead.strip() and not re.search(r"(?:^|[.;:!?—-])\s*$", before):
        return False
    words = lead.split()
    if len(words) > 5:
        return False
    intro = INTRO.match(lead)
    if intro:
        lead = lead[intro.end():]                         # "At Pennarloch, the quiet post lad": the head after it
        words = lead.split()
    if any(w.casefold().strip(",") in NOT_MOD or w[:1].isdigit() for w in words):
        return False                                      # a verb, preposition or quantifier ends the opening phrase
    if words and words[0].casefold().endswith("ing"):
        return False                                      # "showing a child": the phrase is an action, not the subject
    if any(w.endswith(("'s", "’s", "s'")) for w in words):
        return False                                      # "the miller's girl" is another person
    if any(w.endswith(",") for w in words[:-1]) and any(
            w.casefold() in ("a", "an", "the", "his", "her", "their") for w in words[1:]):
        return False                                      # "the front desk, a young boy": an appositive, someone else
    return True


# An opening place or audience phrase before a comma ("At Pennarloch, the quiet post lad who still rides the pass";
# "To the drovers, the post lad") does not end the opening noun phrase: the determiner phrase after the comma is the
# character (batch-7 review).
INTRO = re.compile(r"^\s*(?:at|in|on|to|among|around|across|along|about|for|throughout|everywhere in|up and down|"
                   r"down|up|on both sides of|from end to end of)\b[^,]{0,40},\s*(?=(?:the|a|an)\s)", re.I)

# Aliases, titles and the preferred name are what people call the character (batch-7 review: "Dimpsey's girl",
# "the post lad"). A juvenile noun at the head of one names the adult in the present: possessive ("Dimpsey's girl")
# and job-noun ("the post lad", "the bakehouse girl") forms included, capitalised or not. A parenthesis is the note
# of who uses it; the name passes when the name or note is past ("as a child", "once", "used to"), when the noun is
# not the head ("the girl's shadow", "mother of the lane boys", "boy-king") or when the noun is another person
# ("keeper of the stable boys", "friend to every child").
ALIAS_PATH = re.compile(r"^identity\.(?:aliases|titles)\[\d+\]$|^identity\.preferred_name$")
ALIAS_NOTE = re.compile(r"\s*[(\[][^)\]]*[)\]]")
ALIAS_PAST = re.compile(r"\b(?:as an? (?:child|girl|boy|lad|lass|youngster|kid|youngling)|as children|"
                        r"in (?:her|his|their) (?:childhood|girlhood|boyhood|youth|school days)|childhood|girlhood|"
                        r"boyhood|when (?:she|he|they) (?:was|were) (?:young|small|little|an? \w+)|used to|once|"
                        r"formerly|no longer|years ago|long ago|outgrown|first year|apprentice days)\b", re.I)
ALIAS_TAIL = re.compile(r"^(?:\s*$|\s*[,;:—]|\s+(?:at|of|on|in|from|by|under|over|behind|across|beyond|with|who|that|"
                        r"near|up|down|off|out|by|to|for)\b)", re.I)


def _alias_terms(text: str) -> list[str]:
    """Juvenile nouns heading an alias, title or preferred name (present, the character's own name)."""
    if ALIAS_PAST.search(text):
        return []
    core = re.sub(r"[\"“”‘’']", lambda m: "'" if m.group(0) in "’'" else " ", ALIAS_NOTE.sub("", text))
    core = re.sub(r"(?<![A-Za-z])'|'(?![A-Za-z])", " ", core)       # quote marks, not possessive apostrophes
    core = LEATHER.sub("   ", core)
    out = []
    for m in TERM.finditer(core):
        after = core[m.end():]
        if after[:2] == "'s" or after[:1] == "-":
            continue                                      # "the girl's shadow", "boy-king": not the head
        if not ALIAS_TAIL.match(after):
            continue
        words = core[:m.start()].split()
        if any(w.casefold().strip(",") in NOT_MOD for w in words):
            continue                                      # "mother of the lane boys", "friend to every child"
        out.append(m.group(1))
    return out


# A naming phrase in the character's own fields: "known on the quay as Dimpsey's girl", "the drovers call him the
# post lad", "nicknamed the bakehouse girl". The name is read through quotation marks that open right after the verb
# ("known as 'the post lad'"); a bare address ("calls him 'boy'"), other quoted speech, past naming ("was called",
# "called him", "as a child they called her") and
# a pronoun that is not the character's own gender ("calls her the kitchen girl" in a man's profile) pass.
NAMING = re.compile(r"\b(?:known(?:\s+[\w'’-]+){0,4}?\s+as|nicknamed|dubbed|styled|(?:is|are|'s|gets?|still|now|"
                    r"always|often)\s+called|calls?\s+(him|her|them))\s+", re.I)
NAMED_HEAD = re.compile(r"((?:[\w'’-]+\s+){0,4}?)(" + JUVENILE + r")\b(?!['’]s)(?!-)", re.I)
NAMING_PAST = re.compile(r"\b(?:was|were|had been|used to|once|as an? (?:girl|boy|lad|lass|child)|when (?:she|he|they) "
                         r"(?:was|were)|in (?:her|his|their) (?:youth|girlhood|boyhood|childhood)|years ago|as children)\b",
                         re.I)


def _named_terms(text: str, gender: str) -> list[tuple[int, str]]:
    out = []
    for v in NAMING.finditer(text):
        pron = (v.group(1) or "").casefold()
        if (pron == "him" and gender == "female") or (pron == "her" and gender == "male"):
            continue
        clause = CLAUSE.split(text[:v.start()])[-1]
        if NAMING_PAST.search(clause + " " + v.group(0)):
            continue
        rest = text[v.end():]
        quoted = rest[:1] in "\"“'‘"
        if quoted:
            rest = rest[1:]
            stop = re.search(r"[\"”’]|'(?![A-Za-z])", rest)
            rest = rest[:stop.start()] if stop else rest
        else:
            rest = QUOTED.sub(lambda m: " " * len(m.group(0)), rest)
            rest = re.split(r"[.;:!?,—]", rest, maxsplit=1)[0]
        m = NAMED_HEAD.match(rest)
        if not m or not m.group(1).strip() or any(w.casefold() in NOT_MOD for w in m.group(1).split()):
            continue                                      # a bare "boy" is address or insult, not a name
        if pron and any(w.casefold() in ("the", "a", "an") for w in m.group(1).split()[1:]):
            continue                                      # "calls her apprentice the bakehouse girl": her = possessive
        out.append((v.start(), m.group(2)))
    return out


def _adult_terms() -> dict:
    p = Path(__file__).resolve().parent / "contracts" / "adult_terms.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


# Self-inclusive plurals: a group the adult belongs to, named with a juvenile plural ("shares a loft with three
# other girls", "a dormitory of hill girls", "one of the stable lads"). Read in the self fields, the schedule and
# every visual prompt field (environment and constraints too: "with the other stable lads"). "The boys" alone, "a
# decade of farm boys" and "her boys" are other people; past framing ("as a girl she shared a loft with other
# girls") passes.
_JPL = r"(girls|boys|lads|lasses|lassies|kids|youngsters)"
GROUP = re.compile(r"\b(?:other|fellow)\s+(?:[\w'-]+\s+){0,2}" + _JPL + r"\b"
                   r"|\bone of the\s+(?:[\w'-]+\s+){0,2}" + _JPL + r"\b"
                   r"|\b(?:dormitory|dorm|loft|garret|room|bunkhouse|attic|band|gang|crowd|houseful|bunch|trio|pair|"
                   r"knot|row|table) of\s+(?:[\w'-]+\s+){0,2}" + _JPL + r"\b", re.I)
# Peer plurals: "<modifier> girls/boys/lads" where the modifier is the adult's own culture, origin or workplace
# ("hill girls" for a hill-born clerk, "desk girls" for a desk clerk, "shop girls" for a shop assistant), the plural
# matches the adult's gender and the adult is young (apparent age at most PEER_AGE): the plural names her own peer
# group. A head cook's "kitchen girls" (older, in charge) and a wine buyer's "barge boys" are other people; a type
# described in the possessive ("a western farm girl's love of colour") is not a plural and never read here.
PEER_AGE = 30
PEER = re.compile(r"\b(?<!['\u2019])([A-Za-z][\w'-]*)[ -](girls|boys|lads|lasses)\b(?!['\u2019])")
WORKPLACE = (("desk", "counter", "window", "receptionist", "clerk", "shop", "store"), ("kitchen", "cook", "scullery"),
             ("stable", "groom", "ostler", "livery"), ("mill", "miller"), ("dairy", "dairymaid"), ("farm", "farmer"))


def _peer_words(profile: dict) -> set[str]:
    idn = profile.get("identity") or {}
    text = " ".join(str(idn.get(k) or "") for k in ("occupation", "culture", "origin", "species", "kindred")) + " " + \
        " ".join(r.split("-", 1)[-1].replace("-", " ") for r in idn.get("roles") or [])
    words = {w[:5] for w in re.findall(r"[a-z]{4,}", text.casefold())}
    for group in WORKPLACE:
        if any(g[:5] in words for g in group):
            words |= {g[:5] for g in group}
    return words


# A collective ("a dormitory of hill girls") includes the adult only when the clause places her in it.
GROUP_MEMBER = re.compile(r"\b(?:bed|cot|bunk|place|seat|berth|shares?|shared|sharing|lives?|living|lodges?|lodging|"
                          r"sleeps?|sleeping|one of|among|joins?|belongs?)\b", re.I)
GROUP_PATH = re.compile(r"^(?:schedule\.|visuals\.variants\[\d+\]\.(?:environment|constraints|pose|framing|"
                        r"expression|clothing|lighting|description|life_basis))")
GROUP_PAST = re.compile(r"\b(?:as an? (?:girl|boy|lad|lass|child)|when (?:she|he|they) (?:was|were)|in (?:her|his|their) "
                        r"(?:youth|girlhood|boyhood|childhood)|years ago|used to|once|as children)\b", re.I)


def juvenile_findings(profile: dict, minor: bool) -> list[str]:
    if minor:
        return []
    errors = []
    idn = profile.get("identity") or {}
    gender = str(idn.get("gender") or "").casefold()
    apparent = (profile.get("appearance") or {}).get("apparent_age")
    young = isinstance(apparent, (int, float)) and apparent <= PEER_AGE
    peers = _peer_words(profile) if young else set()
    for path, text in _walk(profile):
        if SKIP_PATH.search(path):
            continue
        if SELF_PATH.match(path) or GROUP_PATH.match(path):
            masked = QUOTED.sub(lambda m: " " * len(m.group(0)), text)
            spans = []
            for m in GROUP.finditer(masked):
                clause = CLAUSE.split(masked[:m.start()])[-1]
                if GROUP_PAST.search(clause):
                    continue
                if m.group(0).split()[0].casefold() not in ("other", "fellow", "one") and not GROUP_MEMBER.search(clause):
                    continue                              # "the dormitory of the academy girls she inspects"
                spans.append((m.start(), m.end()))
                excerpt = text[max(0, m.start() - 40):m.end() + 30].strip()
                errors.append(f"'{m.group(0)}' counts this adult among {next(g for g in m.groups() if g)}; use an "
                              f"adult term (young women, young men) unless it is past or speech (NPC-30): "
                              f"...{excerpt}...")
            for m in PEER.finditer(masked) if young else ():
                mod, plural = m.group(1).casefold(), m.group(2).casefold()
                if (plural in ("girls", "lasses")) != (gender == "female") or (plural in ("boys", "lads")) != (gender == "male"):
                    continue
                if mod[:5] not in peers or any(a <= m.start() < b for a, b in spans):
                    continue
                clause = CLAUSE.split(masked[:m.start()])[-1]
                if GROUP_PAST.search(clause) or re.search(r"\b(?:his|her|their|my)\s+$", masked[:m.start()]):
                    continue
                excerpt = text[max(0, m.start() - 40):m.end() + 30].strip()
                errors.append(f"'{m.group(0)}' names this adult's own peer group with a juvenile plural; use an adult "
                              f"term (young women, young men) unless it is past or speech (NPC-30): ...{excerpt}...")
        if not SELF_PATH.match(path):
            continue
        masked = QUOTED.sub(lambda m: " " * len(m.group(0)), text)
        masked = LEATHER.sub("   ", masked)
        hits = set()
        for m in TERM.finditer(masked):
            word = m.group(1)
            if word[0].isupper() and m.start() > 0 and re.search(r"[A-Z][\w'-]*\s+$", masked[:m.start()]):
                continue                                  # capitalised nickname: "the Oven Boy"
            if PAST_LEAD.search(masked[:m.start()]):
                continue
            if OPEN_PATH.match(path) and _opening_head(masked, m.start(), m.end()):
                hits.add((m.start(), word))
        for m in COPULA.finditer(masked):
            if not PAST_LEAD.search(masked[:m.start(1)]):
                hits.add((m.start(1), m.group(1)))
        for pos, word in sorted(hits):
            excerpt = text[max(0, pos - 40):pos + 40].strip()
            errors.append(f"'{word}' describes this adult in {path}; use an adult term (young man, young woman, "
                          f"woman, man) unless it is past, another person or speech (NPC-30): ...{excerpt}...")
    return errors + ([] if profile.get("id") in set(_name_grandfathered()) else name_findings(profile))


def _name_grandfathered() -> list[str]:
    return ((_adult_terms().get("grandfathered") or {}).get("ids")) or []


def name_findings(profile: dict) -> list[str]:
    """Juvenile nouns in what people call an adult (batch-7 review): aliases, titles, preferred name, and naming
    phrases ("known as", "call him", "nicknamed") in the character's own fields. Called by juvenile_findings for
    adults not on contracts/adult_terms.json's grandfathered list."""
    errors = []
    gender = str((profile.get("identity") or {}).get("gender") or "").casefold()
    for path, text in _walk(profile):
        if ALIAS_PATH.match(path):
            for word in _alias_terms(text):
                errors.append(f"'{word}' names this adult in {path} ({text!r}); people call an adult by an adult term "
                              f"(woman, man, or a name without the juvenile noun) unless the name is past (NPC-30)")
        elif SELF_PATH.match(path) and not SKIP_PATH.search(path):
            for pos, word in _named_terms(text, gender):
                excerpt = text[max(0, pos - 20):pos + 60].strip()
                errors.append(f"'{word}' names this adult in {path}; people call an adult by an adult term unless the "
                              f"name is past or speech (NPC-30): ...{excerpt}...")
    return errors


# ---------------------------------------------------------------- framing vs required content (batch reviews 4-5)

# A tight framing shows the head and shoulders. A pose or constraint that needs something below the shoulders (a
# knee, a lap, the hips, a belt, legs, feet, a tail, kneeling or crouching, hands flat on a low work surface) cannot
# be drawn inside it: the image model either widens the shot or drops the content. Conservative by design: standing,
# sitting or seated alone, hands near the face, hands on a rail, wall, frame or gate bar, "knees drawn up", "chin on
# her knees", "at the foot of the stair", another person's boots ("his son's boots"), negated or out-of-frame clauses
# and hare's-foot charms all pass. Framings that name a wider shot ("half figure", "waist up", "full figure") pass.
FRAME_TIGHT = re.compile(r"\b(?:head[- ]and[- ]shoulders?|bust|close[- ]?up|shoulders? up|chest up)\b", re.I)
FRAME_WIDE = re.compile(r"\b(?:full|whole|half|waist|knees?|thighs?|hips?|figure|body|length)\b", re.I)
LOW_SURFACE = (r"bench|workbench|counter|countertop|table|tabletop|desk|vat|bar|anvil|barrel|tiller|plough|plow|ground|"
               r"floor|lectern|loom|trough|tub|forge|hearth|block|crate|churn|keg|lap|hips?|belt|waist|thighs?|knees?")
_BODY_OWNER = r"(?:his|her|their|its|one|both|the|a)\s+(?:(?:bare|own|left|right|bad|good|bent|bound|stiff|crossed|folded)\s+)?"
BELOW_SHOULDERS = re.compile(
    r"(?<!['’]s )\b" + _BODY_OWNER + r"(?:knees?|lap|thighs?|legs?|feet|foot|ankles?|toes|boots|shoes|hips?)(?![-\w])"
    r"|\b(?:at|on|from|in|through|behind|under)\s+(?:his|her|their|its|the)\s+belt\b"
    r"|\bkneel(?:s|ing)?\b|\bknelt\b|\bsquat(?:s|ting)?\b|\bcrouch(?:es|ing|ed)?\b|\bcross-legged\b|\bastride\b"
    r"|\b(?:her|his|their|its) tail\b|\btail (?:curl|lash|swish|wrapp|flick|twitch|rais|held|tuck|lower)\w*"
    r"|\b(?:at|on|round|around|about|from|below)\s+(?:his|her|their|its|the)\s+waist\b|\bchatelaine\b"
    r"|\b(?:in|on|across|into|from)\s+(?:[\w'-]+\s+)?lap\b|\bskirts?\b|\bhem\b"
    r"|\bbaskets?\b[^.;,]{0,20}\bon\s+(?:her|his|their|each|both|one)\s+(?:arms?|hips?)\b", re.I)
# Constraints list what must be visible: a below-shoulder garment named there needs a wider framing ("same tunic,
# belt and plait as the primary"). Another person's ("his son's boots") passes.
LOW_GARMENT = re.compile(r"(?<!['’]s )\b(?:belts?|girdle|sash|breeches|trousers|leggings|kilt|boots|shoes|clogs|"
                         r"stockings|apron strings)\b", re.I)
# Items the variant's own clothing hangs at the belt, waist or hip ("a ring of storehouse keys and a bundle of tally
# sticks at her belt"; "a belt hung with an adze, a caulking iron and a wooden mallet"): the pose or constraints
# naming one of them ("one hand on the keys") need the belt in frame, unless the clause lifts it up.
LOW_ANCHOR = re.compile(r"\b(?:at|on|from|in|through|tucked (?:in|into)|hanging from|hung from)\s+(?:the|her|his|their|its)\s+"
                        r"(?:belt|waist|hip|girdle|sash|waistband)\b", re.I)
HUNG_WITH = re.compile(r"\b(?:belt|girdle|sash)\b[^.;]{0,40}?\bhung with\s+([^.;]+)", re.I)
GARMENT_STOP = re.compile(r"\b(?:hat|hood|cape|cloak|coat|shirt|tunic|kirtle|gown|dress|boots|shoes|feet|legs|"
                          r"stockings|leggings|trousers|breeches|skirt)\b", re.I)
LIFTED = re.compile(r"\b(?:rais\w*|lift\w*|held up|holding up|holds up|hold\w* (?:it|them) up|up to (?:her|his|their|the))\b",
                    re.I)


def _low_items(clothing) -> set[str]:
    """Head nouns of what the clothing hangs at the belt, waist or hip."""
    if not isinstance(clothing, str):
        return set()
    phrases = []
    for seg in re.split(r"[;,](?![^,;]*\bhung with\b)", clothing):
        if (m := LOW_ANCHOR.search(seg)):
            phrases += re.split(r"\band\b", seg[:m.start()])
    for m in HUNG_WITH.finditer(clothing):
        for piece in re.split(r",|\band\b", m.group(1)):
            if GARMENT_STOP.search(piece):
                break
            phrases.append(piece)
    items = set()
    for ph in phrases:
        words = re.findall(r"[a-z][a-z'-]+", ph.casefold())
        if words and len(words[-1]) >= 4 and words[-1] not in ("with", "that", "which", "worn", "hung"):
            items.add(words[-1])
    return items


HANDS_LOW = re.compile(r"\b(?:hands?|palms?|fingers|fists?|elbows?|forearms?)\b[^.;,]{0,40}?\b(?:on|upon|against|across|in|"
                       r"into|gripping|grips|clutching|braced|resting|planted|pressed|flat|spread)\b[^.;,]{0,30}?"
                       r"\b(?:the|a|an|her|his|their|its)\s+(?!top\b)(?:[\w'-]+\s+){0,2}?(?:" + LOW_SURFACE + r")\b", re.I)
LEANS_LOW = re.compile(r"\b(?:leans?|leaning|bent|bends|bending|stooped|stooping)\s+(?:over|on|against|across|into)\s+"
                       r"(?:the|a|an|her|his|their)\s+(?:[\w'-]+\s+){0,2}?(?:" + LOW_SURFACE + r")\b", re.I)
WHOLE_BODY = re.compile(r"\b(?:full[- ](?:figure|length|body)|whole body|head to (?:toe|foot)|"
                        r"(?:feet|boots|legs) (?:visible|in frame|in view))\b", re.I)
NEAR_FACE = re.compile(r"\b(?:knees? (?:drawn )?up|(?:chin|cheek|face|forehead|head) (?:on|against|resting on) "
                       r"(?:his|her|their|its) knees?|(?:at|to) the foot of)\b", re.I)
OUT_OF_FRAME = re.compile(r"\b(?:no|not|never|without|out of (?:the )?frame|out of shot|cropped|unseen|hidden|"
                          r"below the frame|outside the frame|off[- ]frame)\b", re.I)
FRAME_CLAUSE = re.compile(r"[.;]|,\s+(?:and|but|while)\s+|\s+—\s+")


def framing_findings(profile: dict) -> list[str]:
    """Hard errors: a head-and-shoulders, bust or close-up variant whose pose or constraints need content below the
    shoulders. Every variant is read, not only slot 05."""
    out = []
    for v in (profile.get("visuals") or {}).get("variants") or []:
        if not isinstance(v, dict):
            continue
        framing = v.get("framing")
        if not isinstance(framing, str) or not FRAME_TIGHT.search(framing) or FRAME_WIDE.search(framing):
            continue
        fields = [("pose", v.get("pose"))] + [(f"constraints[{i}]", c) for i, c in enumerate(v.get("constraints") or [])]
        low = _low_items(v.get("clothing"))
        low_rx = re.compile(r"\b(?:" + "|".join(map(re.escape, sorted(low))) + r")\b", re.I) if low else None
        for field, text in fields:
            if not isinstance(text, str):
                continue
            for clause in FRAME_CLAUSE.split(text):
                if OUT_OF_FRAME.search(clause):
                    continue
                probe = NEAR_FACE.sub(" ", clause)
                m = (BELOW_SHOULDERS.search(probe) or HANDS_LOW.search(probe) or LEANS_LOW.search(probe)
                     or WHOLE_BODY.search(probe)
                     or (field != "pose" and LOW_GARMENT.search(probe))
                     or (low_rx and not LIFTED.search(probe) and low_rx.search(probe)))
                if m:
                    out.append(f"{v.get('id', 'variant')}: framing '{framing}' cannot show '{m.group(0)}' in {field} "
                               f"({clause.strip()[:90]}); widen the framing (half figure, waist up, head to knee) or "
                               f"keep the {field} above the shoulders (NPC-30)")
                    break
    return out


# ---------------------------------------------------------------- saturated and banned devices (batch-brief lessons)

SENTENCE = re.compile(r"(?<=[.!?])\s+")


def load_devices(path=None) -> list[dict]:
    from pathlib import Path
    p = Path(path) if path else Path(__file__).resolve().parent / "contracts" / "saturated_devices.json"
    return json.loads(p.read_text(encoding="utf-8"))["devices"] if p.exists() else []


def _device_hits(profile: dict, device: dict) -> list[tuple[str, str]]:
    """(field path, excerpt) where the device matches this profile; [] when it does not."""
    fields = re.compile(device.get("fields") or ".")
    texts = [(path, t) for path, t in _walk(profile) if fields.search(path)]
    excl = [re.compile(x, re.I) for x in device.get("exclude") or []]
    parts = [(re.compile(a.get("fields") or ".") if isinstance(a, dict) else None,
              re.compile(a["pattern"] if isinstance(a, dict) else a, re.I)) for a in device.get("all") or []]
    if not parts:
        return []
    if device.get("window") == "profile":
        hits = []
        for own, rx in parts:
            found = next(((path, sent) for path, t in texts if own is None or own.search(path)
                          for sent in SENTENCE.split(t) if rx.search(sent) and not any(x.search(sent) for x in excl)),
                         None)
            if found is None:
                return []
            hits.append(found)
        return hits
    hits = []
    for path, t in texts:
        for sent in SENTENCE.split(t):
            if any(x.search(sent) for x in excl):
                continue
            if all((own is None or own.search(path)) and rx.search(sent) for own, rx in parts):
                hits.append((path, sent))
                break
    return hits


def device_findings(profiles: dict[str, dict], devices: list[dict] | None = None) -> tuple[list[str], list[str]]:
    """Saturated and banned devices from the batch-brief lessons (contracts/saturated_devices.json). An `error`
    device is a hard error in every profile that uses it. A `warning` device warns in every profile that uses it once
    more than `max_profiles` profiles do (library-wide), naming the matching field so a reviewer adjudicates.
    A device's `grandfathered.ids` (profiles approved before the device checks, owner decision 2026-11-26) are never
    reported for that device, but they still count toward its cap: a new profile using an already-saturated device
    is flagged."""
    devices = load_devices() if devices is None else devices
    errors, warnings = [], []
    for d in devices:
        users = {cid: h for cid, p in profiles.items() if (h := _device_hits(p, d))}
        limit = d.get("max_profiles", 0)
        old = set((d.get("grandfathered") or {}).get("ids") or [])
        for cid, hits in sorted(users.items()):
            if cid in old:
                continue
            where = "; ".join(dict.fromkeys(f"{path}: {sent.strip()[:100]}" for path, sent in hits))
            if d.get("severity") == "error":
                errors.append(f"{cid}: {d['label']} is banned ({d.get('ruling', d['id'])}): {where}")
            elif len(users) > limit:
                warnings.append(f"{cid}: saturated device '{d['label']}' in {len(users)} profiles (limit {limit}; "
                                f"{d.get('ruling', d['id'])}): {where}")
    return errors, warnings

def npc30_findings(profile: dict, minor: bool) -> tuple[list[str], list[str]]:
    return clothing_findings(profile) + juvenile_findings(profile, minor) + framing_findings(profile), []


# ---------------------------------------------------------------- rule 7: story-premise registry

CLIP = 240                       # registry text is short: each entry at most this many characters


def _norm(text) -> str:
    """Whitespace-normalised, clipped at a word boundary to CLIP characters."""
    if not isinstance(text, str):
        return ""
    t = re.sub(r"\s+", " ", text).strip()
    return t if len(t) <= CLIP else t[:CLIP].rsplit(" ", 1)[0] + " ..."


def _g(d, *path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


DEFINING = re.compile(r"\b(?:since|after|when|lost|died|death|fire|flood|war|siege|plague|fled|exile\w*|ruin\w*|"
                      r"broke|betray\w*|left|married|widow\w*|founded|won|saved|killed|wounded|crippled|burned|"
                      r"ago|years|winters)\b", re.I)


def _defining_event(profile: dict) -> str:
    """The defining historical event: the history fact that reads most like a turning point (past markers), else the
    first sentence of the biography that does, else the first fact."""
    facts = [_norm(f.get("text")) for f in _g(profile, "history", "facts") or [] if isinstance(f, dict)]
    scored = sorted(((len(DEFINING.findall(f)), -i, f) for i, f in enumerate(facts) if f), reverse=True)
    if scored and scored[0][0] >= 2:
        return scored[0][2]
    bio = _g(profile, "history", "biography")
    for sentence in re.split(r"(?<=[.!?])\s+", bio if isinstance(bio, str) else ""):
        if len(DEFINING.findall(sentence)) >= 2:
            return _norm(sentence)
    return scored[0][2] if scored else ""


def premise_entry(profile: dict) -> dict:
    pers = profile.get("personality") or {}
    living = pers.get("living") or {}
    amb = living.get("ambition")
    ambition = amb.get("text") if isinstance(amb, dict) else amb
    long_goals = [g for g in (_g(pers, "goals", "long") or []) if isinstance(g, str)]
    motivation = _norm("; ".join(x for x in (_norm(ambition), _norm(pers.get("motivation"))) if x) or "; ".join(long_goals))
    flaw = living.get("significant_flaw")
    flaw = flaw.get("text") if isinstance(flaw, dict) else flaw
    conflict = _norm(pers.get("contradiction")) or _norm("; ".join(
        p for p in (_g(profile, "history", "problems") or []) if isinstance(p, str)))
    idn = profile.get("identity") or {}
    return {"name": idn.get("full_name"), "role": (idn.get("roles") or [None])[0],
            "household": _g(profile, "relationships", "household"),
            "motivation": motivation, "conflict": conflict, "flaw": _norm(flaw),
            "defining_event": _defining_event(profile),
            "hooks": [_norm(h) for h in profile.get("hooks") or [] if isinstance(h, str)],
            "devices": [_norm(x) for x in [_norm(living.get("possession")), _norm(pers.get("private_self")),
                                            *(pers.get("habits") or [])] if isinstance(x, str) and x]}


def premise_registry(profiles: dict[str, dict]) -> dict:
    return {"version": 1, "_doc": "Derived by `npc_library.py premises` (NPC-30); never edit by hand.",
            "characters": {cid: premise_entry(p) for cid, p in sorted(profiles.items())}}


def dump_registry(registry: dict) -> str:
    """One line per character: compact, greppable and diffable."""
    head = {k: v for k, v in registry.items() if k != "characters"}
    lines = [json.dumps(cid, ensure_ascii=False) + ": " + json.dumps(row, ensure_ascii=False, separators=(",", ":"))
             for cid, row in registry["characters"].items()]
    body = json.dumps(head, ensure_ascii=False)[:-1] + ', "characters": {\n' + ",\n".join(lines) + "\n}}\n"
    assert json.loads(body) == registry
    return body


FIELDS = ("motivation", "conflict", "flaw", "defining_event", "hooks")
PREMISE_THRESHOLD = 0.22          # TF-IDF cosine of the whole premise; about the top 0.05% of the 400-profile pairs
SAME_ROLE_THRESHOLD = 0.12        # same primary role: the owner's duplicates are same-occupation narrative devices
DEVICE_DF = 12                    # a device word (possession, private self, habits, motivation, conflict, hooks)
                                  # found in at most this many profiles, shared by two holders of the same role
DEVICE_MIN = 2                    # ... at least this many of them (one shared word is chance)
DEVICE_FIELDS = ("devices", "motivation", "conflict", "hooks")
CROSS_THRESHOLD = 0.25            # same section: one's hooks against the other's conflict, motivation and flaw
CONCEPT_RARE = 0.05               # a device concept in at most this share of profiles is distinctive
# Device concepts (NPC-30 recall pass): synonym families for the narrative devices the owner named, so that two
# premises using different words for the same device match ("hold-thing"/"moot"/"vote"; "overdue"/"not come back";
# "notebook"/"pocket book"/"tally of"). Same-section pairs sharing two concepts, one of them distinctive, or three
# concepts are candidates. Add a family when review confirms a duplicate the screen missed.
_N = (r"(?:\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|"
      r"eighteen|nineteen|twenty)")
DEVICE_CONCEPTS = {k: re.compile(v, re.I) for k, v in {
    "private_record": r"\b(?:note ?books?|pocket ?books?|private (?:book|ledger|tally|list|record)s?|"
                      r"book of (?:names|the lost|the dead)|(?:keeps?|kept|keeping) (?:a |her |his |their |an exact )?"
                      r"(?:private |secret |little )?(?:tally|ledger|list|record)s? of)\b",
    "party_overdue": r"\b(?:overdue|late back|(?:has|have|had) not (?:come back|returned)|failed to return|not yet back|"
                     r"missing (?:party|company))\b",
    "party_gatekeeping": r"\b(?:talk(?:s|ed)? \w+(?: \w+){0,4} out of|turn(?:s|ed)? (?:away|back) (?:a |their |the )?"
                         r"(?:\w+ ){0,3}(?:claim|party|contract|quest)s?|on a pretext|steer\w* \w+(?: \w+)? away|"
                         r"not ready|unready|above (?:its|their|his|her) rank|reaching above|stop bad contracts)\b",
    "lost_adventurers": r"\b(?:names of the lost|come home|came home|never came back|did not come back|notices?|"
                        r"widow'?s?|orphan'?s?|grieving famil\w+|under the ice|drowned)\b",
    "assembly_vote": r"\b(?:vot(?:e|es|ed|ing)|moot|hold-thing|the thing'?s?|assembly|quorum|sittings?|elders)\b",
    "quorum_count": r"\b" + _N + r" of (?:its |the |their )?" + _N + r"\b",
    "returning_party": r"\b(?:returning (?:party|parties|members|adventurers)|(?:a|the) (?:party|company) comes? "
                       r"(?:in|back|home)|parties come (?:in|back|home)|greets? (?:returning|every returning))\b",
    "old_wound": r"\b(?:lame|limp\w*|crushed|claw wound|old wound|scarred|stiff (?:\w+ )?leg|clouding eyes|deaf\w*)\b",
    "defers_decisions": r"\b(?:lets? (?:other people|others|everyone else|someone else) decide|waits? for (?:someone|"
                        r"others|other people) to (?:choose|decide)|cannot bear to disappoint|disappointing someone)\b",
    "refuses_advancement": r"\b(?:refused (?:it|the (?:post|promotion|place|offer))|turned down (?:the )?(?:post|promotion|"
                           r"place|offer)|does not want the (?:post|promotion|place)|offered (?:her|him|them) the "
                           r"[\w-]+(?: [\w-]+)?, (?:she|he|they) refused|(?:post|promotion) (?:he|she|they) (?:is|are) "
                           r"grooming)\b",
    "adventuring_past": r"\b(?:found trails for (?:them|the party)|pining for the road|years on the road with|"
                        r"former adventur\w+|retired from (?:the road|adventuring)|for (?:the|a) (?:party|company) in "
                        r"(?:forest|ruin))\b",
}.items()}


def premise_concepts(sentences: list[str]) -> set[str]:
    text = " ".join(sentences)
    return {k for k, rx in DEVICE_CONCEPTS.items() if rx.search(text)}


def _field_text(row: dict, f: str) -> str:
    v = row.get(f)
    return " ".join(v) if isinstance(v, list) else (v or "")


def _sentences(row: dict) -> list[str]:
    out = []
    for f in FIELDS:
        for t in (row.get(f) if isinstance(row.get(f), list) else [row.get(f) or ""]):
            out += [x for x in re.split(r"(?<=[.;!?])\s+", t) if x]
    return out


def _bag(sentences: list[str], own: set[str]) -> Counter:
    """Content stems of the premise, the character's own name removed."""
    text = " ".join(sentences)
    text = CAP.sub(lambda m: " " if m.group(0).casefold() in own else m.group(0), text)
    return Counter(_stem(w) for w in WORD.findall(text.casefold()) if len(w) >= 4 and w not in STOP)


def _names(text: str, own: set[str]) -> set[str]:
    """People, places and events a text names (capitalised mid-sentence, calendar words and function words
    dropped)."""
    return entities(text, own, mid_sentence=True)


def _vector(bag: Counter, idf: dict) -> dict:
    v = {s: (1 + math.log(k)) * idf[s] for s, k in bag.items() if idf.get(s)}
    norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
    return {s: x / norm for s, x in v.items()}


def _cos(a: dict, b: dict) -> float:
    if len(a) > len(b):
        a, b = b, a
    return sum(x * b.get(s, 0.0) for s, x in a.items())


def _links(p: dict) -> set:
    rel = p.get("relationships") or {}
    return {x.get("id") for k in ("family", "others") for x in rel.get(k) or [] if isinstance(x, dict) and x.get("id")}


def premise_candidates(registry: dict, profiles: dict[str, dict], threshold: float = PREMISE_THRESHOLD) -> list[dict]:
    """Ranked candidate pairs, for independent adjudication (never a validate error). A pair is a candidate when
    (1) its whole premises (motivation, conflict, flaw, defining event, hooks) reach a TF-IDF cosine over content
    stems of `threshold`, or (2) the two share a primary role and either reach SAME_ROLE_THRESHOLD or share a rare
    device word (in at most DEVICE_DF profiles: "notebook", "juggling") in their devices, motivation, conflict or
    hooks. Each candidate lists the per-field cosines, the matching fields and the shared device words.

    A pair is exempt only when it is linked (same household or a recorded relationship either way) and the
    similarity is carried by what they deliberately share: with every sentence that names a person, place or event
    both name dropped, the residual cosine falls below the threshold and no device word is left. Linked characters
    with duplicated personalities or ambitions stay candidates.

    Recall pass for pairs in the same catalog section: (3) shared DEVICE_CONCEPTS (two, one of them in at most
    CONCEPT_RARE of the profiles, or three), and (4) one character's hooks against the other's conflict,
    motivation and flaw (cross-field TF-IDF cosine of CROSS_THRESHOLD)."""
    rows = registry["characters"]
    ids = sorted(rows)
    own = {cid: _own_names(profiles.get(cid, {})) | {w.casefold() for w in CAP.findall(rows[cid].get("name") or "")}
           for cid in ids}
    sents = {cid: _sentences(rows[cid]) for cid in ids}
    bags = {cid: _bag(sents[cid], own[cid]) for cid in ids}
    df = Counter(s for b in bags.values() for s in b)
    n = len(ids)
    idf = {s: math.log(n / k) for s, k in df.items() if k > 1}        # a stem in one premise matches nothing
    vec = {cid: _vector(bags[cid], idf) for cid in ids}
    # Device words: lowercase content words only (names and sentence openers are not devices).
    dev = {cid: {_stem(w) for f in DEVICE_FIELDS for w in re.findall(r"(?<![\w'-])[a-z][a-z'-]+", _field_text(rows[cid], f))
                 if len(w) >= 4 and w not in STOP} for cid in ids}
    ddf = Counter(s for b in dev.values() for s in b)
    full = {cid: sents[cid] + list(rows[cid].get("devices") or []) for cid in ids}
    con = {cid: premise_concepts(full[cid]) for cid in ids}
    cdf = Counter(k for c in con.values() for k in c)
    rare = max(3, CONCEPT_RARE * n)
    hookv = {cid: _vector(_bag(list(rows[cid].get("hooks") or []), own[cid]), idf) for cid in ids}
    corev = {cid: _vector(_bag([_field_text(rows[cid], f) for f in ("conflict", "motivation", "flaw")], own[cid]), idf)
             for cid in ids}

    def concept_hit(shared_concepts):
        return len(shared_concepts) >= 3 or (len(shared_concepts) >= 2 and any(cdf[k] <= rare for k in shared_concepts))

    fvec = {}
    out = []
    for a, b in combinations(ids, 2):
        score = _cos(vec[a], vec[b])
        role = rows[a].get("role")
        same_role = role is not None and role == rows[b].get("role")
        role_words = tuple(w[:4] for w in (role or "").split("-")[1:] if len(w) >= 4)
        device = sorted(s for s in dev[a] & dev[b] if ddf[s] <= DEVICE_DF and not s.startswith(role_words)) \
            if same_role else []
        if len(device) < DEVICE_MIN:
            device = []
        same_section = role is not None and role[:3] == (rows[b].get("role") or "")[:3]
        concepts = sorted(con[a] & con[b]) if same_section and concept_hit(con[a] & con[b]) else []
        cross = max(_cos(hookv[a], corev[b]), _cos(corev[a], hookv[b])) if same_section else 0.0
        cross_hit = cross >= CROSS_THRESHOLD
        if not (score >= threshold or (same_role and (score >= SAME_ROLE_THRESHOLD or device)) or concepts
                or cross_hit):
            continue
        for cid in (a, b):
            if cid not in fvec:
                fvec[cid] = {f: _vector(_bag([_field_text(rows[cid], f)], own[cid]), idf) for f in FIELDS}
        fields = {f: round(_cos(fvec[a][f], fvec[b][f]), 3) for f in FIELDS}
        best = max(fields, key=fields.get)
        matching = [f for f in FIELDS if fields[f] >= SAME_ROLE_THRESHOLD or f == best]
        if device or concepts:
            matching.append("devices")
        if cross_hit:
            matching += [f for f in ("hooks", "conflict") if f not in matching]
        pa, pb = profiles.get(a, {}), profiles.get(b, {})
        house = rows[a].get("household")
        shared_house = bool(house) and house == rows[b].get("household")
        linked = b in _links(pa) or a in _links(pb)
        names_a = _names(". ".join(sents[a]), own[a]) | own[a]
        names_b = _names(". ".join(sents[b]), own[b]) | own[b]
        shared = (names_a & names_b) | (names_a & own[b]) | (names_b & own[a])
        residual, residual_device = score, device
        if (shared_house or linked) and shared:
            keep = lambda ss: [x for x in ss if not _names(x, set()) & shared]
            ka, kb = keep(sents[a]), keep(sents[b])
            residual = _cos(_vector(_bag(ka, own[a]), idf), _vector(_bag(kb, own[b]), idf))
            residual_device = [s for s in device if s in _bag(ka, own[a]) and s in _bag(kb, own[b])]
            residual_device = residual_device if len(residual_device) >= DEVICE_MIN else []
            kfa = ka + [x for x in rows[a].get("devices") or [] if not _names(x, set()) & shared]
            kfb = kb + [x for x in rows[b].get("devices") or [] if not _names(x, set()) & shared]
            residual_device += sorted(k for k in premise_concepts(kfa) & premise_concepts(kfb)
                                      if concepts and concept_hit(premise_concepts(kfa) & premise_concepts(kfb)))
            ha = [x for x in rows[a].get("hooks") or [] if not _names(x, set()) & shared]
            hb = [x for x in rows[b].get("hooks") or [] if not _names(x, set()) & shared]
            if cross_hit and max(_cos(_vector(_bag(ha, own[a]), idf), corev[b]),
                                 _cos(corev[a], _vector(_bag(hb, own[b]), idf))) >= CROSS_THRESHOLD:
                residual_device.append("hook-conflict")
        exempt = (shared_house or linked) and bool(shared) and residual < threshold and not residual_device
        reasons = ([f"premise cosine {score:.2f}"] if score >= threshold else []) + \
                  ([f"same role {role}"] if same_role else []) + ([f"device words {', '.join(device)}"] if device else []) + \
                  ([f"device concepts {', '.join(concepts)}"] if concepts else []) + \
                  ([f"hooks against conflict {cross:.2f}"] if cross_hit else [])
        out.append({"pair": [a, b], "roles": [role, rows[b].get("role")], "score": round(score, 3),
                    "reasons": reasons, "fields": fields, "device_words": device, "device_concepts": concepts,
                    "hook_conflict": round(cross, 3),
                    "matching": {f: [rows[a].get(f), rows[b].get(f)] for f in matching},
                    "shared_names": sorted(shared), "household": house if shared_house else None, "linked": linked,
                    "residual_without_shared": round(residual, 3), "exempt": exempt,
                    "exempt_reason": "deliberately shared event or relationship" if exempt else None})
    out.sort(key=lambda r: (r["exempt"], -r["score"], r["pair"]))
    return out
