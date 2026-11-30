"""Mannerism uniqueness: repeated tics, habits and signature gestures across profiles (batch-6 review lessons).

    mannerism_items(profile)            -> [(field path, text)] the profile's mannerism fields
    mannerism_findings(profiles, std)   -> (errors, warnings)

Reviews kept finding one engine tic or habit reused across profiles ("taps a thing and listens", greeting dogs by
name, scoring things out of ten, dusting flour off the hands). The check is cheap and deterministic (standard
library, no model) and reads its tunables from contracts/mannerism_families.json:

* Concept families (`families`): a family is used by a profile when one of its mannerism items matches every
  pattern in `all` and none in `exclude`. Above `max_profiles` users library-wide (2: the profile itself and at most
  one other) every non-grandfathered user warns, naming the item.
* Verb+object keys: each item is normalised to its first content verb and the object after it ("taps the cask with a
  knuckle" -> tap:cask). Above `key_max_profiles` users a key warns like a family. Context: a key whose object is
  plain body language (`generic_objects`: hands, head, chin ...) or whose verb is plain speech (`generic_verbs`)
  is not a signature and is never keyed; families carry the distinctive body-language cases.
* Near-exact copies: two items in different profiles whose content-stem sets overlap by at least `copy_jaccard`
  (with at least `copy_min_tokens` stems each) are an error in every non-grandfathered profile of the pair.

A profile's own tic, habits and gestures often restate one mannerism; each profile counts once per family or key.
`grandfathered.items` maps "family:<id>", "key:<verb>:<object>" and "copy" to profile ids approved before this
check (batches 1-5, owner decision 2026-11-26 pattern as contracts/saturated_devices.json): they are not reported for
that item but still count toward its cap, so any other profile using a saturated mannerism is flagged.
"""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

FIELDS = re.compile(r"^(?:personality\.engine\.tic|personality\.habits\[\d+\]|speech\.gestures\[\d+\])$")
WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*")
STOP = frozenset("""a an the his her their its my your our every each any all this that these those to of in on at by
for with and or as before after while when whenever into onto from it him them she he they who whose what own is are
be one so than then if behind between under below beside against toward towards across along without through
upon near""".split())
ADVERBS = frozenset("""always never often still only first quietly slowly softly gently absently sometimes usually
once twice also just almost carefully loudly""".split())
PARTICLES = frozenset("down up back out off away over round around about through".split())


def load_standard(path=None) -> dict:
    p = Path(path) if path else Path(__file__).resolve().parent / "contracts" / "mannerism_families.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def stem(word: str) -> str:
    w = re.sub(r"['’]s?$", "", word.lower()).strip("-")
    for suf, rep in (("ies", "y"), ("sses", "ss"), ("es", ""), ("ss", "ss"), ("s", ""), ("ed", ""), ("ing", "")):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            w = w[: -len(suf)] + rep
            break
    return w[:-1] if len(w) > 3 and w.endswith("e") else w


def content(text: str) -> list[str]:
    return [stem(w) for w in WORD.findall(text) if w.lower() not in STOP and w.lower() not in PARTICLES]


def mannerism_items(profile: dict) -> list[tuple[str, str]]:
    out = []

    def walk(node, path):
        if isinstance(node, str):
            if FIELDS.match(path):
                out.append((path, node))
        elif isinstance(node, dict):
            for k, v in node.items():
                if not str(k).startswith("_"):
                    walk(v, f"{path}.{k}" if path else str(k))
        elif isinstance(node, list):
            for i, v in enumerate(node):
                walk(v, f"{path}[{i}]")
    for top in ("personality", "speech"):
        walk(profile.get(top), top)
    return out


def verb_object(text: str, std: dict) -> str | None:
    """'verb:object' for a mannerism item, or None when it is plain body language or speech."""
    words = [w.lower() for w in WORD.findall(text)]
    skip = {stem(x) for x in std.get("skip_modifiers", [])}
    words = [w for w in words if w not in ADVERBS and w not in STOP and stem(w) not in skip]
    if not words:
        return None
    verb = stem(words[0])
    obj = next((stem(w) for w in words[1:] if w not in PARTICLES), None)
    gv = {stem(x) for x in std.get("generic_verbs", [])}
    go = {stem(x) for x in std.get("generic_objects", [])}
    if obj is None or verb in gv or verb in go or obj in go:
        return None
    return f"{verb}:{obj}"


def _compile(fam: dict):
    return ([re.compile(a, re.I) for a in fam.get("all") or []], [re.compile(x, re.I) for x in fam.get("exclude") or []])


def mannerism_findings(profiles: dict[str, dict], std: dict | None = None) -> tuple[list[str], list[str]]:
    std = load_standard() if std is None else std
    if not std:
        return [], []
    old = {k: set(v) for k, v in ((std.get("grandfathered") or {}).get("items") or {}).items()}
    items = {cid: mannerism_items(p) for cid, p in profiles.items() if isinstance(p, dict)}
    errors, warnings = [], []

    # concept families and verb+object keys: users per item, one count per profile
    users: dict[str, dict[str, list[str]]] = defaultdict(dict)
    labels, limits = {}, {}
    fams = [(f, *_compile(f)) for f in std.get("families") or []]
    for cid, rows in items.items():
        for path, text in rows:
            for f, alls, excl in fams:
                if alls and all(a.search(text) for a in alls) and not any(x.search(text) for x in excl):
                    users[f"family:{f['id']}"].setdefault(cid, []).append(f"{path}: {text.strip()[:90]}")
                    labels[f"family:{f['id']}"] = f"mannerism family '{f['label']}'"
                    limits[f"family:{f['id']}"] = f.get("max_profiles", 2)
            key = verb_object(text, std)
            if key:
                users[f"key:{key}"].setdefault(cid, []).append(f"{path}: {text.strip()[:90]}")
                labels[f"key:{key}"] = f"mannerism '{key}'"
                limits[f"key:{key}"] = std.get("key_max_profiles", 2)
    for item, who in sorted(users.items()):
        if len(who) <= limits[item]:
            continue
        for cid, where in sorted(who.items()):
            if cid in old.get(item, ()):
                continue
            others = ", ".join(sorted(x for x in who if x != cid)[:4]) + (" ..." if len(who) > 5 else "")
            warnings.append(f"{cid}: {labels[item]} in {len(who)} profiles (limit {limits[item]}; also {others}): "
                            f"{'; '.join(dict.fromkeys(where))}; give this character a mannerism of their own")

    # near-exact copies across profiles
    jac, least = std.get("copy_jaccard", 0.8), std.get("copy_min_tokens", 3)
    toks = [(cid, path, text, frozenset(content(text))) for cid, rows in items.items() for path, text in rows]
    toks = [t for t in toks if len(t[3]) >= least]
    generic = {stem(x) for x in std.get("generic_objects", [])}
    index = defaultdict(list)
    for i, t in enumerate(toks):
        for s in t[3]:
            index[s].append(i)
    copies: dict[str, list[str]] = defaultdict(list)
    for i, (cid, path, text, s) in enumerate(toks):
        shared = Counter(j for w in s for j in index[w] if j > i and toks[j][0] != cid)
        for j, n in shared.items():
            o = toks[j]
            if n / len(s | o[3]) >= jac and len((s & o[3]) - generic) >= least - 1:
                copies[cid].append(f"{path} '{text.strip()[:70]}' copies {o[0]} {o[1]} '{o[2].strip()[:70]}'")
                copies[o[0]].append(f"{o[1]} '{o[2].strip()[:70]}' copies {cid} {path} '{text.strip()[:70]}'")
    for cid, rows in sorted(copies.items()):
        if cid in old.get("copy", ()):
            continue
        errors.append(f"{cid}: mannerism is a near-exact copy of another profile's: {'; '.join(dict.fromkeys(rows))}")
    return errors, warnings


def mannerism_hits(profiles: dict[str, dict], std: dict | None = None) -> dict[str, list[str]]:
    """{item: sorted profile ids} for every family or key above its cap and "copy" for every profile in a copy pair,
    ignoring grandfathering. Used to build and audit `grandfathered.items`."""
    std = dict(load_standard() if std is None else std, grandfathered={})
    errors, warnings = mannerism_findings(profiles, std)
    out: dict[str, set] = defaultdict(set)
    for w in warnings:
        cid, rest = w.split(": ", 1)
        m = re.match(r"mannerism (?:family '([^']+)'|'([^']+)')", rest)
        fam = next((f["id"] for f in std.get("families") or [] if f["label"] == m.group(1)), None) if m.group(1) else None
        out[f"family:{fam}" if fam else f"key:{m.group(2)}"].add(cid)
    for e in errors:
        out["copy"].add(e.split(": ", 1)[0])
    return {k: sorted(v) for k, v in sorted(out.items())}
