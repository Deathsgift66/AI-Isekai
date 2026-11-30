"""NPC naming validator (owner ruling NPC-07, name items of NPC-14).

Pure standard library. Rules live in naming_standards.json; the author guide is NAMING_CONVENTIONS.md.

    name_findings(profiles, species_rules, standards=None) -> (errors, warnings)
    capacity_report(species, standards=None) -> dict
    python3 production_names.py report [--json]

Errors are clear violations (exact duplicates, given-name frequency over the limit, forbidden
characters, famous identities, secret names in public fields, wrong order for clan-first
species). Everything else (near-duplicates, clustering, phonology, kin naming) is a warning for
the reviewer and never forces regeneration on its own.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
STANDARDS_PATH = ROOT / "naming_standards.json"
PROFILE_DIRS = (ROOT / "NPC", ROOT / "characters")

APOSTROPHES = "'’‘`´ʼ"
NAME_RE = re.compile(r"^[^\W\d_]+(?:[ -][^\W\d_]+)*$")
VOWELS = set("aeiouyæøœ")
KIN_SKIP_RULES = {"individual", "maker_line", "residence", "workshop"}


# ---------- loading and text helpers ----------

def load_standards(path: Path = STANDARDS_PATH) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def load_species_rules(repo: Path = REPO) -> dict:
    return json.loads((Path(repo) / "rules" / "species.json").read_text(encoding="utf-8"))["species"]


def norm(text: str) -> str:
    """Casefold, strip diacritics, keep letters; hyphens and other separators become spaces."""
    t = unicodedata.normalize("NFKD", str(text))
    t = "".join(c for c in t if not unicodedata.combining(c)).casefold()
    return " ".join(re.sub(r"[^\w]|[\d_]", " ", t).split())


def levenshtein(a: str, b: str, cap: int = 2) -> int:
    """Edit distance, early-exiting with cap+1 (same algorithm as runtime/names.py)."""
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        if min(cur) > cap:
            return cap + 1
        prev = cur
    return prev[-1]


def _deletions(s: str, depth: int) -> set[str]:
    out, frontier = {s}, {s}
    for _ in range(depth):
        frontier = {w[:i] + w[i + 1:] for w in frontier for i in range(len(w))}
        out |= frontier
    return out


def _words(s: str) -> list[str]:
    return s.split() if isinstance(s, str) else []


def _identity(p: dict) -> dict:
    ident = p.get("identity")
    return ident if isinstance(ident, dict) else {}


def _strs(v) -> list[str]:
    return [x for x in v if isinstance(x, str)] if isinstance(v, list) else []


# ---------- parsing ----------

def parse_name(full_name: str, row: dict | None, standards: dict) -> dict:
    """Split a full name into given, family tokens, affiliation and byname for this species row."""
    row = row or {}
    head, _, byname = str(full_name).strip().partition(",")
    m = re.search(r"\s+of\s+", head, flags=re.I)
    core, aff = (head[:m.start()], head[m.end():]) if m else (head, "")
    aff = re.sub(r"^(house|clan|the)\s+", "", aff.strip(), flags=re.I)
    aff = re.sub(r"\s+flight$", "", aff, flags=re.I)
    tokens = core.split()
    honor = {h.casefold() for h in standards["global"]["honorifics"]}
    honorific = []
    while len(tokens) > 1 and tokens[0].casefold() in honor:
        honorific.append(tokens.pop(0))
    if row.get("order") == "clan_first" and len(tokens) >= 2:
        given, family = tokens[-1], tokens[:-1]
    else:
        given, family = (tokens[0] if tokens else ""), tokens[1:]
    return {"given": given, "family": family, "affiliation": aff or None, "honorific": honorific,
            "byname": byname.strip() or None, "core": " ".join(tokens), "tokens": tokens}


def _row(standards: dict, sid: str) -> dict | None:
    return standards["species"].get(sid)


def _culture_pool(standards: dict, sid: str, seen=None) -> list[tuple[str, str, dict]]:
    seen = seen or set()
    if sid in seen or sid not in standards["species"]:
        return []
    seen.add(sid)
    row = standards["species"][sid]
    pool = [(sid, k, c) for k, c in row.get("cultures", {}).items() if c.get("use", "given") == "given"]
    for other in row.get("borrows", []):
        pool += _culture_pool(standards, other, seen)
    return pool


def cultures_for(profile: dict, standards: dict) -> list[tuple[str, str, dict]]:
    """Cultures whose phonology may apply: those matching identity.culture, else every candidate."""
    ident = _identity(profile)
    pool = _culture_pool(standards, ident.get("species", ""))
    text = " ".join(norm(ident.get(k, "")) for k in ("culture", "origin"))
    # a match term must start a word ("ice" must not match "spice"); it may be a prefix ("dwar" matches "dwarven")
    matched = [x for x in pool if any(norm(m) and re.search(r"\b" + re.escape(norm(m)), text)
                                      for m in x[2].get("match", []))]
    return matched or pool


def family_rule(profile: dict, standards: dict) -> tuple[str, list[str]]:
    sid = _identity(profile).get("species", "")
    row = _row(standards, sid) or {}
    rule = row.get("family_rule", "inherited")
    suffixes = []
    if rule not in KIN_SKIP_RULES | {"clan_first"}:
        cands = cultures_for(profile, standards)
        own = [c for c in cands if c[0] == sid] or cands
        if own and own[0][2].get("family_rule"):
            rule = own[0][2]["family_rule"]
        if own and "patronymic_suffixes" in own[0][2]:
            suffixes = own[0][2]["patronymic_suffixes"]
    return rule, suffixes


# ---------- phonology ----------

def _clusters(word: str) -> list[tuple[int, str]]:
    """Consonant runs with their start index; a leading y before a vowel is a consonant."""
    out, i = [], 0
    while i < len(word):
        is_cons = word[i] not in VOWELS or (word[i] == "y" and i == 0 and len(word) > 1 and word[1] in VOWELS)
        if is_cons:
            j = i + 1
            while j < len(word) and word[j] not in VOWELS:
                j += 1
            out.append((i, word[i:j]))
            i = j
        else:
            i += 1
    return out


def phonology_issues(given: str, culture: dict) -> list[str]:
    onsets = {"" if x == "_" else x for x in culture["onsets"].split()}
    codas = {"" if x == "_" else x for x in culture["codas"].split()}
    issues = []
    lo, hi = culture.get("given_letters", [1, 99])
    letters = norm(given).replace(" ", "")
    if not lo - 1 <= len(letters) <= hi + 2:
        issues.append(f"length {len(letters)} outside {lo}-{hi}")
    for bad in culture.get("forbid", "").split():
        if bad in letters:
            issues.append(f"forbidden cluster '{bad}'")
    for part in norm(given).split():
        for start, cl in _clusters(part):
            if len(cl) > culture.get("max_consonant_run", 3):
                issues.append(f"consonant run '{cl}'")
            elif start == 0:
                if cl not in onsets:
                    issues.append(f"onset '{cl}' not in inventory")
            elif start + len(cl) == len(part):
                if cl not in codas:
                    issues.append(f"coda '{cl}' not in inventory")
            elif not any(cl[:k] in codas and cl[k:] in onsets for k in range(len(cl) + 1)):
                issues.append(f"medial cluster '{cl}' not formed by coda+onset")
    return issues


# ---------- checks ----------

def _as_dict(profiles) -> dict[str, dict]:
    if isinstance(profiles, dict):
        return {str(k): v for k, v in profiles.items() if isinstance(v, dict)}
    out = {}
    for i, p in enumerate(profiles or []):
        if isinstance(p, dict):
            out[str(p.get("id") or f"#{i}")] = p
    return out


def _example_givens(standards: dict) -> set[str]:
    out = set()
    for sid, row in standards["species"].items():
        for ex in row.get("full_name_examples", []):
            out.add(norm(parse_name(ex, row, standards)["given"]))
        for c in row.get("cultures", {}).values():
            for ex in c.get("examples", []):
                out.add(norm(parse_name(ex, row, standards)["given"]))
    return out - {""}


def _structure(cid: str, p: dict, parsed: dict, standards: dict, errors: list, warnings: list) -> None:
    ident = _identity(p)
    sid = ident.get("species", "")
    row = _row(standards, sid)
    full = ident.get("full_name")
    g = standards["global"]
    pref = ident.get("preferred_name")
    for label, val in (("full_name", full), ("preferred_name", pref)):
        if not isinstance(val, str) or not val.strip():
            errors.append(f"{cid}: missing {label}")
            continue
        if any(c in val for c in APOSTROPHES):
            errors.append(f"{cid}: apostrophe in {label} '{val}' (never use apostrophes as exotic markers)")
        elif any(c.isdigit() for c in val):
            errors.append(f"{cid}: digit in {label} '{val}' (numbers such as legion ranks go in titles)")
        elif not NAME_RE.match(val.replace(",", "").strip()) or "  " in val:
            errors.append(f"{cid}: invalid characters in {label} '{val}' (letters, single spaces and hyphens only)")
    if not isinstance(full, str) or not full.strip():
        return
    public = [full, pref if isinstance(pref, str) else ""] + _strs(ident.get("aliases")) + _strs(ident.get("titles"))
    for text in public:
        low = text.casefold()
        if any(m in low for m in g["secret_markers"]):
            errors.append(f"{cid}: secret/true name marker in public identity field: '{text}'")
    given_n, core_n = norm(parsed["given"]), norm(parsed["core"])
    if given_n in {norm(x) for x in g["hard_ban_given"]} or core_n in {norm(x) for x in g["hard_ban_full"]}:
        errors.append(f"{cid}: '{full}' is a recognizable famous identity (hard ban)")
    if row is None:
        if not str(sid).startswith("kind:"):  # animals and creature kinds carry use-names, not a culture's naming system
            warnings.append(f"{cid}: no naming standard for species '{sid}'")
        else:
            warnings += [f"{cid}: use-name '{full}': {w}" for w in use_name_issues(full)]
        return
    if "," in full or re.search(r"\bcalled\b", full, flags=re.I):
        warnings.append(f"{cid}: byname or deed-name inside full_name; put it in aliases or titles")
    if parsed["honorific"] and not row.get("title_in_name"):
        warnings.append(f"{cid}: honorific '{parsed['honorific'][0]}' in full_name; titles belong in identity.titles")
    tokens = [norm(t) for t in parsed["tokens"]]
    if row.get("order") == "clan_first" and len(tokens) >= 2 and isinstance(pref, str):
        if norm(pref) == tokens[0] and norm(pref) != tokens[-1]:
            errors.append(f"{cid}: {sid} names are clan-first ('Clan Given'); '{full}' puts the given name first")
    if isinstance(pref, str) and pref.strip():
        known = set(tokens) | {norm(parsed["core"])} | {norm(a) for a in _strs(ident.get("aliases"))}
        known |= {norm(t) for t in _strs(ident.get("titles"))}
        if norm(pref) not in known and not any(norm(pref) in k for k in known):
            warnings.append(f"{cid}: preferred_name '{pref}' is not part of full_name and not recorded in aliases")
    rule, suffixes = family_rule(p, standards)
    if rule == "patronymic" and any(suffixes):
        second = norm(parsed["family"][0]) if parsed["family"] else ""
        if not second:
            warnings.append(f"{cid}: {sid} name lacks a patronymic/matronymic ('{full}')")
        elif not any(second.endswith(s) for s in suffixes if s):
            warnings.append(f"{cid}: '{parsed['family'][0]}' is not a patronymic (expected -{'/-'.join(s for s in suffixes if s)})")
    if row.get("lexical_given"):
        return
    cands = cultures_for(p, standards)
    if not cands:
        return
    results = [phonology_issues(parsed["given"], c) for _, _, c in cands]
    if all(results):
        best = min(range(len(cands)), key=lambda i: len(results[i]))
        warnings.append(f"{cid}: given name '{parsed['given']}' does not fit {cands[best][0]}/{cands[best][1]} phonology: "
                        + "; ".join(results[best][:3]))


def use_name_issues(name: str) -> list[str]:
    """Sanity for an animal or creature kind's use-name (no culture phonology applies): one to three words, each
    word 2-14 letters, a vowel in every word, no consonant run over four letters."""
    words = norm(name).split()
    issues = []
    if not 1 <= len(words) <= 3:
        issues.append(f"{len(words)} words; a use-name has one to three")
    for w in words:
        if not 2 <= len(w) <= 14:
            issues.append(f"'{w}' is {len(w)} letters (2-14)")
        if not set(w) & VOWELS:
            issues.append(f"'{w}' has no vowel")
        run = max((len(cl) for _, cl in _clusters(w)), default=0)
        if run > 4:
            issues.append(f"'{w}' has a consonant run of {run}")
    return issues


def _near_dupes(entries: list[tuple[str, str, str, str]], limits: dict) -> list[tuple[str, str, int]]:
    """entries: (cid, core, given, family). Returns near pairs (cid_a, cid_b, distance) with 0 < d <= threshold."""
    def thresh(a, b):
        return limits["near_distance_short"] if min(len(a), len(b)) <= limits["short_core_letters"] else limits["near_distance_long"]
    cand = set()
    index = defaultdict(set)
    for i, (_, core, _, fam) in enumerate(entries):
        depth = 2 if (not fam and len(core) > limits["short_core_letters"]) else 1
        for d in _deletions(core, depth):
            index[d].add(i)
        if fam:  # one small edit in each of given and family
            for gd in _deletions(entries[i][2], 1):
                for fd in _deletions(fam, 1):
                    index[(gd, fd)].add(i)
    for bucket in index.values():
        if 1 < len(bucket) < 200:
            b = sorted(bucket)
            cand.update((x, y) for k, x in enumerate(b) for y in b[k + 1:])
    for pos in (2, 3):  # same given (compare family) / same family (compare given)
        groups = defaultdict(list)
        for i, e in enumerate(entries):
            if e[pos]:
                groups[e[pos]].append(i)
        for b in groups.values():
            if 1 < len(b) < 400:
                cand.update((x, y) for k, x in enumerate(b) for y in b[k + 1:])
    out = []
    for x, y in sorted(cand):
        a, b = entries[x][1], entries[y][1]
        if a == b:
            continue
        t = thresh(a, b)
        d = levenshtein(a, b, t)
        if d <= t:
            out.append((entries[x][0], entries[y][0], d))
    return out


def _kin(profiles: dict, parsed: dict, standards: dict, warnings: list) -> None:
    parents, siblings, notes = defaultdict(set), defaultdict(set), {}
    for cid, p in profiles.items():
        rel = p.get("relationships") if isinstance(p.get("relationships"), dict) else {}
        notes[cid] = str(rel.get("family_note", ""))
        for link in rel.get("family", []) if isinstance(rel.get("family"), list) else []:
            if not isinstance(link, dict) or link.get("id") not in profiles or link.get("id") == cid:
                continue
            q, r = link["id"], link.get("relation")
            if "name" in str(link.get("note", "")).casefold():
                notes[cid] += " name"
            if r == "parent":
                parents[cid].add(q)
            elif r == "child":
                parents[q].add(cid)
            elif r == "sibling":
                siblings[cid].add(q)
                siblings[q].add(cid)

    def keys(cid):
        pr = parsed[cid]
        out = {norm(" ".join(pr["family"]))} if pr["family"] else set()
        if pr["affiliation"]:
            out.add(norm(pr["affiliation"]))
        return out - {""}

    def stem_matches(token, given, suffixes):
        token, given = norm(token), norm(given)
        return any(s == "" and token == given or s and token.endswith(s) and token[:-len(s)] in (given, given + "s")
                   for s in suffixes)

    def explained(cid):
        return "name" in notes.get(cid, "").casefold()

    for cid in sorted(parents):
        if cid not in parsed:
            continue
        rule, suffixes = family_rule(profiles[cid], standards)
        if rule in KIN_SKIP_RULES:
            continue
        ps = [q for q in sorted(parents[cid]) if q in parsed]
        if not ps:
            continue
        full = _identity(profiles[cid]).get("full_name")
        if rule == "patronymic":
            if not any(f for f in parsed[cid]["family"][:1]):
                continue
            token = parsed[cid]["family"][0]
            if not any(stem_matches(token, parsed[q]["given"], suffixes) for q in ps):
                copied = any(parsed[q]["family"][:1] and norm(parsed[q]["family"][0]) == norm(token) for q in ps)
                why = "copies a parent's patronymic instead of forming one from a parent's given name" if copied else \
                      "is not formed from a linked parent's given name"
                warnings.append(f"{cid}: patronymic '{token}' in '{full}' {why}")
            caff = norm(parsed[cid]["affiliation"] or "")
            paffs = {norm(parsed[q]["affiliation"] or "") for q in ps} - {""}
            if caff and paffs and caff not in paffs and not explained(cid):
                warnings.append(f"{cid}: clan '{parsed[cid]['affiliation']}' differs from every linked parent's clan")
        elif rule == "clan_first":
            fam = norm(" ".join(parsed[cid]["family"]))
            pf = {norm(" ".join(parsed[q]["family"])) for q in ps if family_rule(profiles[q], standards)[0] == "clan_first"}
            if fam and pf and fam not in pf and not explained(cid):
                warnings.append(f"{cid}: clan name in '{full}' matches no linked parent's clan")
        else:
            comparable = [q for q in ps if family_rule(profiles[q], standards)[0] == rule]
            if comparable and not any(keys(cid) & keys(q) for q in comparable) and not explained(cid):
                warnings.append(f"{cid}: family name in '{full}' matches no linked parent; follow the culture's rule or explain in family_note")
    done = set()
    for cid in sorted(siblings):
        for q in sorted(siblings[cid]):
            pair = tuple(sorted((cid, q)))
            if pair in done or cid not in parsed or q not in parsed:
                continue
            done.add(pair)
            r1, r2 = family_rule(profiles[cid], standards)[0], family_rule(profiles[q], standards)[0]
            if r1 != r2 or r1 in KIN_SKIP_RULES or explained(cid) or explained(q):
                continue
            if r1 == "patronymic":
                a, b = norm(parsed[cid]["affiliation"] or ""), norm(parsed[q]["affiliation"] or "")
                if a and b and a != b:
                    warnings.append(f"{cid}: sibling {q} carries a different clan")
            elif r1 == "clan_first":
                if norm(" ".join(parsed[cid]["family"])) != norm(" ".join(parsed[q]["family"])):
                    warnings.append(f"{cid}: sibling {q} carries a different clan name")
            elif not keys(cid) & keys(q) and keys(cid) and keys(q):
                warnings.append(f"{cid}: sibling {q} shares no family name; explain in family_note")


def name_findings(profiles, species_rules: dict, standards: dict | None = None, *,
                  accepted: dict | None = None) -> tuple[list[str], list[str]]:
    """Validate names across a set of profiles (dict id->profile or list of profiles).

    species_rules is rules/species.json["species"]. Returns (errors, warnings) as strings that start
    with the profile id ("names:" for library-wide groups)."""
    standards = standards or load_standards()
    profiles = _as_dict(profiles)
    g, limits = standards["global"], standards["global"]["limits"]
    errors, warnings = [], []
    parsed = {}
    for cid, p in sorted(profiles.items()):
        ident = _identity(p)
        sid = ident.get("species", "")
        if species_rules and sid not in species_rules and sid in standards["species"]:
            warnings.append(f"{cid}: species '{sid}' not in canonical species rules")
        full = ident.get("full_name")
        if isinstance(full, str) and full.strip():
            parsed[cid] = parse_name(full, _row(standards, sid), standards)
        _structure(cid, p, parsed.get(cid, {"given": "", "family": [], "core": "", "tokens": [], "honorific": [],
                                             "affiliation": None}), standards, errors, warnings)

    # exact duplicates
    by_full, by_core = defaultdict(list), defaultdict(list)
    for cid, pr in parsed.items():
        by_full[norm(_identity(profiles[cid])["full_name"])].append(cid)
        by_core[norm(pr["core"])].append(cid)
    for name, ids in sorted(by_full.items()):
        if len(ids) > 1:
            errors.append(f"names: duplicate full name '{name}': {', '.join(sorted(ids))}")
    for name, ids in sorted(by_core.items()):
        fulls = {norm(_identity(profiles[c])["full_name"]) for c in ids}
        if len(ids) > 1 and len(fulls) > 1:
            warnings.append(f"names: same core name '{name}' with different affiliations: {', '.join(sorted(ids))}")

    # given-name frequency
    discouraged = {norm(x) for x in g["discouraged_given"] + g.get("retired_examples", [])} | _example_givens(standards)
    givens = defaultdict(list)
    for cid, pr in parsed.items():
        if pr["given"]:
            givens[norm(pr["given"])].append(cid)
    for name, ids in sorted(givens.items()):
        lim = limits["max_discouraged_given_uses"] if name in discouraged else limits["max_given_uses"]
        if len(ids) > lim:
            kind = "discouraged/example" if name in discouraged else "given"
            errors.append(f"names: {kind} name '{name}' used {len(ids)}x (limit {lim}): {', '.join(sorted(ids)[:12])}")

    # discouraged family names, counted by household
    dfam = {norm(x) for x in g["discouraged_family"]}
    fam_houses = defaultdict(set)
    for cid, pr in parsed.items():
        rel = profiles[cid].get("relationships") if isinstance(profiles[cid].get("relationships"), dict) else {}
        house = rel.get("household") or cid
        for tok in [norm(t) for t in pr["family"]] + norm(pr["affiliation"] or "").split():
            if tok in dfam:
                fam_houses[tok].add(house)
    for name, houses in sorted(fam_houses.items()):
        if len(houses) > limits["max_discouraged_family_households"]:
            warnings.append(f"names: discouraged family name '{name}' used by {len(houses)} households")

    # near-duplicates
    entries = [(cid, norm(pr["core"]), norm(pr["given"]), norm(" ".join(pr["family"]))) for cid, pr in sorted(parsed.items())]
    for a, b, d in _near_dupes(entries, limits):
        warnings.append(f"names: near-duplicate names (distance {d}): {a} '{parsed[a]['core']}' / {b} '{parsed[b]['core']}'")

    # clustering within a role or a site
    groups = defaultdict(list)
    for cid, pr in parsed.items():
        ident = _identity(profiles[cid])
        for role in _strs(ident.get("roles")):
            groups[("role", role)].append(cid)
        place = ident.get("placement") if isinstance(ident.get("placement"), dict) else {}
        if isinstance(place.get("site"), str) and place["site"].strip():
            groups[("site", place["site"].strip())].append(cid)
    n = limits["prefix_letters"]
    for (kind, key), ids in sorted(groups.items()):
        if len(ids) < 2:
            continue
        ids = sorted(ids)
        same, pref, pre, init = defaultdict(list), defaultdict(list), defaultdict(list), Counter()
        for cid in ids:
            gn = norm(parsed[cid]["given"]).replace(" ", "")
            same[gn].append(cid)
            pn = _identity(profiles[cid]).get("preferred_name")
            if isinstance(pn, str):
                pref[norm(pn)].append(cid)
            if gn:
                pre[gn[:n]].append(cid)
                init[gn[0]] += 1
        for gn, cids in same.items():
            if gn and len(cids) > 1:
                warnings.append(f"names: {kind} {key}: given name '{gn}' shared by {', '.join(cids)}")
        for pn, cids in pref.items():
            if pn and len(cids) > 1 and len(same.get(pn, [])) < len(cids):
                warnings.append(f"names: {kind} {key}: preferred name '{pn}' shared by {', '.join(cids)}")
        allowed = 2 + len(ids) // 25
        for px, cids in pre.items():
            if len({norm(parsed[c]["given"]) for c in cids}) > 1 and len(cids) >= allowed:
                warnings.append(f"names: {kind} {key}: {len(cids)} given names start with '{px}': {', '.join(cids[:8])}")
        if len(ids) >= limits["initial_min_group"]:
            for letter, cnt in init.items():
                if cnt >= 3 and cnt / len(ids) > limits["initial_share"]:
                    warnings.append(f"names: {kind} {key}: {cnt}/{len(ids)} given names start with '{letter.upper()}'")

    _kin(profiles, parsed, standards, warnings)
    warnings += side_name_findings(profiles, standards, discouraged, accepted=accepted)
    return errors, warnings


# ---------- side characters (people named in a profile who are outside the library) ----------

SIDE_NAME = re.compile(r"[A-Z][a-z]+(?:-[A-Z][a-z]+)?")
SIDE_SKIP = {"the", "old", "young", "master", "mistress", "mother", "father", "aunt", "uncle", "granny", "gran", "nan",
             "sister", "brother", "lady", "lord", "sir", "dame", "widow", "little", "big", "a", "an", "his", "her",
             "their", "my", "saint", "captain", "sergeant", "doctor", "keeper", "first", "second", "third", "fourth",
             "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"}


def side_names(profile: dict) -> set[str]:
    """Given names of people outside the library: the first name word of each relationships.others entry with id null
    whose name is a proper name (an entry that opens with a lowercase word, "the Company inspector", is a description)."""
    rel = profile.get("relationships") if isinstance(profile.get("relationships"), dict) else {}
    out = set()
    for o in rel.get("others", []) if isinstance(rel.get("others"), list) else []:
        if (isinstance(o, dict) and o.get("id") is None and isinstance(o.get("name"), str)
                and o["name"].strip()[:1].isupper()):
            words = [w for w in SIDE_NAME.findall(o["name"]) if w.casefold() not in SIDE_SKIP]
            if words:
                out.add(norm(words[0]))
    return out - {""}


def _side_text(profile: dict) -> str:
    rel = profile.get("relationships") if isinstance(profile.get("relationships"), dict) else {}
    hist = profile.get("history") if isinstance(profile.get("history"), dict) else {}
    parts = [str(o.get("name", "")) for o in rel.get("others", []) if isinstance(o, dict)] if isinstance(rel.get("others"), list) else []
    parts += [str(rel.get("family_note", "")), str(hist.get("biography", ""))]
    parts += [str(f.get("text", "")) for f in hist.get("facts", []) if isinstance(f, dict)] if isinstance(hist.get("facts"), list) else []
    return " ".join(parts)


def side_name_findings(profiles: dict, standards: dict, discouraged: set | None = None, *,
                       accepted: dict | None = None) -> list[str]:
    """Warnings (never errors): a side-character given name mentioned in relationships.others, family_note,
    biography or facts of more than `max_side_name_profiles` profiles (default 2), and a discouraged name used for a
    side character. Library characters' own names are not side names."""
    g = standards["global"]
    limit = g["limits"].get("max_side_name_profiles", 2)
    discouraged = discouraged if discouraged is not None else {norm(x) for x in g["discouraged_given"] + g.get("retired_examples", [])}
    library = set()                 # library characters' own names and every place named in an identity
    for p in profiles.values():
        ident = _identity(p)
        place = ident.get("placement") if isinstance(ident.get("placement"), dict) else {}
        for text in (ident.get("full_name"), ident.get("origin"), ident.get("culture"), place.get("site")):
            if isinstance(text, str):
                library |= {norm(w) for w in SIDE_NAME.findall(text)}
    vocab = set().union(*(side_names(p) for p in profiles.values())) - library if profiles else set()
    users, warnings = defaultdict(set), []
    for cid, p in sorted(profiles.items()):
        words = {norm(w) for w in SIDE_NAME.findall(_side_text(p))}
        for name in sorted(words & vocab):
            users[name].add(cid)
        for name in sorted(side_names(p) & discouraged):
            warnings.append(f"{cid}: side character given name '{name}' is a discouraged name (naming_standards.json)")
    accepted = accepted or {}
    for name, ids in sorted(users.items()):
        ids = {c for c in ids if f"side name:{name}" not in accepted.get(c, ())}   # accepted by a current review
        if len(ids) > limit:
            warnings.append(f"names: side character name '{name}' appears in {len(ids)} profiles (limit {limit}): "
                            f"{', '.join(sorted(ids)[:12])} (a reviewer may accept it as 'side name:{name}')")
    return warnings


# ---------- capacity ----------

def _culture_capacity(c: dict, limits: dict) -> dict:
    inv = [len(c[k].split()) for k in ("onsets", "nuclei", "codas")]
    v = inv[0] * inv[1] * inv[2]
    neighbours = sum(x - 1 for x in inv)
    lo, hi = c["given_syllables"]
    q = limits["quality_share"]
    raw = sum(v ** s for s in range(lo, hi + 1))

    span = 2 if v >= 400 else 3   # syllables that carry distinctness: two rich syllables, three light (CV) ones

    def usable(a, b):
        # Beyond the distinct span a further syllable adds ~3x variety, not a full factor of V.
        packed = sum(v ** s / (1 + s * neighbours) for s in range(min(a, span), min(b, span) + 1))
        return int(packed * q * (3 if b > span else 1))
    given = usable(lo, hi) + int(c.get("lexical_space", 0))
    fs = c.get("family_space", {})
    if "derived" in fs:
        family = given
    elif "syl" in fs:
        family = usable(*fs["syl"])
    else:
        n = fs.get("lexicon", 0)
        family = int(n + n * n * q)
    full = min(given * limits["max_given_uses"], given * max(family, 1))
    return {"given_raw": raw, "given_usable": given, "family_usable": family, "full_usable": full}


def capacity_report(species: str, standards: dict | None = None) -> dict:
    """Estimate how many distinct, non-confusable names a species supports.

    given_usable = sum over syllable counts s <= span (2, or 3 for light CV inventories) of
    V^s / (1 + s * neighbours), a packing bound that keeps names more than one sound-slot apart
    (V = onsets x nuclei x codas); x3 when names run longer than the span; x quality_share (the
    fraction an author would accept); plus any lexical space. full_usable is capped by the
    given-name frequency limit. Borrowing species share their donors' pools."""
    standards = standards or load_standards()
    row = standards["species"].get(species)
    if row is None:
        raise KeyError(species)
    limits = standards["global"]["limits"]
    cultures = {k: _culture_capacity(c, limits) for k, c in row.get("cultures", {}).items() if c.get("use", "given") == "given"}
    given = sum(c["given_usable"] for c in cultures.values())
    full = sum(c["full_usable"] for c in cultures.values())
    if row.get("use_name_space"):
        given += row["use_name_space"]
        full += row["use_name_space"] * limits["max_given_uses"]
    shared, todo = [], list(row.get("borrows", []))
    while todo:                      # donors counted once, transitively
        other = todo.pop(0)
        if other in shared or other == species:
            continue
        shared.append(other)
        sub = standards["species"][other]
        todo += sub.get("borrows", [])
        for c in sub.get("cultures", {}).values():
            if c.get("use", "given") == "given":
                cap = _culture_capacity(c, limits)
                given += cap["given_usable"]
                full += cap["full_usable"]
    return {"species": species, "cultures": cultures, "given_usable": given, "full_usable": full, "shares_pool_with": shared}


# ---------- CLI ----------

def _load_profiles() -> dict[str, dict]:
    out = {}
    for d in PROFILE_DIRS:
        for p in sorted(d.rglob("*.json")) if d.is_dir() else []:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (ValueError, OSError):
                continue
            if isinstance(data, dict) and isinstance(data.get("identity"), dict):
                out[str(data.get("id", p.stem))] = data
    return out


def report(as_json: bool = False) -> int:
    standards, species = load_standards(), load_species_rules()
    profiles = _load_profiles()
    errors, warnings = name_findings(profiles, species, standards)
    by_species = Counter(_identity(p).get("species", "?") for p in profiles.values())
    givens = Counter(norm(parse_name(_identity(p).get("full_name", ""), _row(standards, _identity(p).get("species", "")),
                                     standards)["given"]) for p in profiles.values() if _identity(p).get("full_name"))
    caps = {sid: capacity_report(sid, standards) for sid in sorted(standards["species"])}
    data = {"profiles": len(profiles), "by_species": dict(sorted(by_species.items())), "top_given": givens.most_common(15),
            "errors": errors, "warnings": warnings,
            "capacity": {sid: {"given_usable": c["given_usable"], "full_usable": c["full_usable"], "shares_pool_with": c["shares_pool_with"]}
                         for sid, c in caps.items()}}
    if as_json:
        print(json.dumps(data, indent=1))
        return 0
    print(f"profiles: {len(profiles)}")
    for sid, n in data["by_species"].items():
        print(f"  {sid}: {n}")
    if givens:
        print("top given names: " + ", ".join(f"{g} {n}" for g, n in data["top_given"]))
    print(f"errors: {len(errors)}  warnings: {len(warnings)}")
    for e in errors[:40]:
        print("  ERROR " + e)
    for w in warnings[:40]:
        print("  warn  " + w)
    print("capacity (estimated distinct usable names; given / full):")
    for sid, c in data["capacity"].items():
        note = f"  (shares {', '.join(c['shares_pool_with'])})" if c["shares_pool_with"] else ""
        print(f"  {sid:<11} {c['given_usable']:>12,} / {c['full_usable']:>12,}{note}")
    return 0


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0] != "report":
        print("usage: python3 production_names.py report [--json]", file=sys.stderr)
        sys.exit(2)
    sys.exit(report("--json" in args))
