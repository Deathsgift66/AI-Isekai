"""NPC template library tool (assets/npc_library/v1): validate, manifest, reserve, review, close, coverage.

Templates are authored content, not campaign state. Nothing here is read by seeding, replay or the turn engine, and
nothing here is hashed into `rules_version`. See docs/systems/66_npc_library.md.

    python3 assets/npc_library/v1/npc_library.py validate
    python3 assets/npc_library/v1/npc_library.py manifest      # rewrites manifest.json and coverage.json
    python3 assets/npc_library/v1/npc_library.py export --out DIR   # fully expanded image jobs, one JSON line each
    python3 assets/npc_library/v1/npc_library.py approve-world --world-id W --author A --reviewer B --evidence TEXT
    python3 assets/npc_library/v1/npc_library.py approve-contract --role R --author A --reviewer B --record FILE
    python3 assets/npc_library/v1/npc_library.py reserve --unit u00001 --candidates FILE [--requests FILE]
    python3 assets/npc_library/v1/npc_library.py review-character --id npc-x --author A --reviewer B --record FILE
    python3 assets/npc_library/v1/npc_library.py close --unit u00001
    python3 assets/npc_library/v1/npc_library.py premises [--candidates FILE] [--include-open]   # registry/premises.json (NPC-30)
    python3 assets/npc_library/v1/npc_library.py rename-reservation --unit u00001 --old npc-a --new npc-b --name "B Name"
    python3 assets/npc_library/v1/npc_library.py change-reservation-motif --unit u00001 --id npc-a --motif 0 --reason TEXT
    python3 assets/npc_library/v1/npc_library.py apply-launch-scope --map FILE [--dry-run]      # launch tier (NPC-32)
    python3 assets/npc_library/v1/npc_library.py approve-launch-contract --role R ... --evidence TEXT --author A --reviewer B
    python3 assets/npc_library/v1/npc_library.py lock-contracts [--write]
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
import sqlite3
from contextlib import closing
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

# Support direct CLI invocation and importlib-based regression tests.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from production_contracts import availability_mismatches, digest, load_contracts, individual_errors, people_relationship_errors, pair_count, valid_pair, cohort_deficits, ReservationStore, normalize, conversion_status, review_packet, adult
from production_planning import read_reviews, approved_profiles, verify_unit_rows, motif_deficits, transactional_plan_batch
from production_relationships import relationship_errors
from production_households import household_errors
from production_romance import availability_report, cohort_findings
from production_world import load_capability_registry, load_world_policy, validate_world_profiles, library_features, deployable, policy_sha256
import production_ledger as ledger
from production_npc27 import npc27_findings
from production_mannerisms import mannerism_findings
from production_npc30 import npc30_findings, device_findings, premise_registry, premise_candidates, dump_registry, PREMISE_THRESHOLD
import production_records as records
import production_launch as launch
from production_linked import reserve_linked, close_linked
from production_entities import (entity_class, entity_findings, age_floor, maturity_rules as _maturity_rules,
                                 PERSON_CLASSES)

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
CHAR_DIR, HOUSE_DIR, UNIT_DIR = ROOT / "NPC", ROOT / "households", ROOT / "roster" / "units"
LEGACY_CHAR_DIR = ROOT / "characters"
# Reference packages (NPC-15): testing fixtures, never production content. They live outside NPC/ and households/,
# so validate, manifest, coverage, relocate and the reservation tools never read them; test_reference_packages.py
# validates them in a temporary copy of the library.
REFERENCE_DIR = ROOT / "reference"
RATINGS = {"PG": 0, "PG-13": 1}
INVERSE = {"parent": "child", "child": "parent", "spouse": "spouse", "partner": "partner", "sibling": "sibling",
           "grandparent": "grandchild", "grandchild": "grandparent", "guardian": "ward", "ward": "guardian",
           "aunt_uncle": "niece_nephew", "niece_nephew": "aunt_uncle", "cousin": "cousin", "in_law": "in_law",
           "former_spouse": "former_spouse"}
BLOOD = {"parent", "child", "sibling", "grandparent", "grandchild"}
ELDER_OF = {"parent", "grandparent", "guardian"}          # the holder of this relation's target is older than the holder
DEPTH = {"major": (3, 600, 3), "named": (2, 350, 2), "extra": (1, 200, 1)}   # samples, biography chars, facts
ANACHRONISM = re.compile(r"\b(zip(?:per|pers|ped)?|t-shirts?|tee shirts?|jeans|denim|sneakers|trainers|hoodies?|sweatshirts?|"
                         r"nylon|polyester|spandex|lycra|plastic|velcro|wristwatch(?:es)?|sunglasses|baseball caps?|"
                         r"smartphones?|headphones|bikinis?|miniskirts?|tuxedos?|neckties?|business suits?)\b", re.I)
MINOR_BANNED = re.compile(r"\b(romanc\w*|flirt\w*|seduc\w*|sensual\w*|allur\w*|revealing|low-cut|cleavage|lingerie|"
                          r"provocative\w*|sultry|sexy|erotic\w*|nude|naked|undress\w*|bare-chested|midriff|plunging|slipping|"
                          r"immodest\w*|adult pose|adult makeup|bath time)\b", re.I)
EXPOSURE_NEG = re.compile(r"\b(slipping|nightdress|nightshirt|nightwear|neckline|cleavage|midriff|nude|naked|bare skin|revealing|adult pose|adult makeup|nudity|sexual|explicit|exposed|lingerie|underwear)\b", re.I)
PLACEHOLDER = re.compile(r"\b(TODO|TBD|FIXME|lorem ipsum|placeholder)\b", re.I)


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def normalized_name(s: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", s).casefold().split())


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower().replace("'", "")).strip("-")


def folders() -> dict[str, Path]:
    """role id -> its folder: NPC/<NN-section-title>/<role-name>/<full name>/ (owner direction 2026-11-23)."""
    return {r["id"]: CHAR_DIR / f"{s['number']:02d}-{_slug(s['title'])}" / _slug(r["name"])
            for s in catalog()["sections"] for r in s["roles"]}


def char_path(c: dict, fold: dict[str, Path] | None = None) -> Path:
    """Where a character lives: the folder of its primary role, which is the first id in identity.roles."""
    name = c["identity"]["full_name"]
    if (not name.strip() or name in (".", "..") or name != name.strip()
            or name.endswith(".") or any(ch in name for ch in '/\\\\<>:"|?*') or any(ord(ch) < 32 for ch in name)):
        raise ValueError("unsafe character folder name: " + repr(name))
    cid = c["id"]
    if not re.fullmatch(r"npc-[a-z0-9-]+", cid):
        raise ValueError("unsafe character ID: " + repr(cid))
    return (fold or folders()).get(c["identity"]["roles"][0], CHAR_DIR / "_unfiled") / name / f"{cid}.json"


# Owner default allocation (NPC-10): the primary portrait first, then seven images that use it as reference.
VISUAL_SLOTS = ("master_portrait", "occupation", "daily_life", "personal_hobby", "emotional", "social_environmental",
                "alternative_appearance", "signature_scene")
LIFE_SLOTS = {"occupation", "daily_life", "personal_hobby", "social_environmental", "signature_scene"}
IMAGE_STATUSES = {"not_generated", "generated", "approved", "rejected"}


def style() -> dict:
    st = _json(ROOT / "style.json")
    if (st.get("visual_standard_revision") != 4 or tuple(s["id"] for s in st["slots"]) != VISUAL_SLOTS
            or [s["n"] for s in st["slots"]] != list(range(1, 9))
            or [s.get("requires_primary_reference") for s in st["slots"]] != [False] + [True] * 7):
        raise ValueError("invalid canonical visual standard")
    return st


def catalog() -> dict:
    return _json(ROOT / "role_catalog.json")


def roles() -> dict[str, dict]:
    return {r["id"]: {**r, "section": s["number"], "section_title": s["title"], "kind": s["kind"]}
            for s in catalog()["sections"] for r in s["roles"]}


def contract_findings() -> list[str]:
    """Reconcile all source contract packages with the authoritative catalogue."""
    expected = roles()
    seen = set()
    errors = []
    for name in ("01-10", "11-20", "21-30", "31-40", "41-46"):
        try:
            package = _json(ROOT / "contracts" / (name + ".json"))
            for section in package["sections"]:
                source = (REPO / section["source"]).resolve()
                if not source.is_relative_to((ROOT / "trope_standards").resolve()):
                    errors.append(f"invalid contract source path: {section['number']}")
                    continue
                raw = source.read_bytes()
                blob = hashlib.sha1(f"blob {len(raw)}".encode() + bytes([0]) + raw).hexdigest()
                if blob != section["source_blob"]:
                    errors.append(f"stale category source revision: {section['number']}")
                lines = raw.decode("utf-8").splitlines()
                for row in section["roles"]:
                    rid = row["id"]
                    if rid in seen:
                        errors.append(f"duplicate contract: {rid}")
                    seen.add(rid)
                    ref = expected.get(rid)
                    if not ref or section["number"] != ref["section"] or section["kind"] != ref["kind"] or any(row[k] != ref[k] for k in ("name", "qty", "unit", "requires")):
                        errors.append(f"contract/catalogue mismatch: {rid}")
                    if not row.get("motifs") or not row.get("specific_standard") or not row.get("source_line"):
                        errors.append(f"incomplete contract: {rid}")
                        continue
                    line_number = row["source_line"]
                    if type(line_number) is not int or not 1 <= line_number <= len(lines):
                        errors.append(f"invalid contract source line: {rid}")
                        continue
                    line = lines[line_number - 1]
                    fields = [f"`{rid}`", row["specific_standard"], *row["motifs"]]
                    fields.extend(row[k] for k in ("apparent_age_guidance", "species_guidance") if row.get(k))
                    if any(field not in line for field in fields):
                        errors.append(f"contract source text mismatch: {rid}")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            errors.append(f"invalid contract package {name}: {exc}")
    errors.extend(f"missing contract: {rid}" for rid in sorted(set(expected) - seen))
    return errors


def reservation_path() -> Path:
    return ROOT / "roster" / "reservations.sqlite3"


def reserved_availability() -> dict[str, str]:
    """identity -> relationships.availability.status bound by its reservation (NPC-27 task D); empty without a ledger."""
    db = reservation_path()
    if not db.exists():
        return {}
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reservation_availability'").fetchone():
            return {}
        return dict(con.execute("SELECT identity, status FROM reservation_availability"))


def bind_availability(plan_path: Path) -> int:
    """Bind relationships.availability.status from a batch plan (plan.json: identities[].id and .availability.status)
    to identities already in the reservation ledger. Returns how many bindings were added."""
    plan = _json(plan_path)
    rows = plan.get("identities") if isinstance(plan, dict) else plan
    if not isinstance(rows, list):
        raise ValueError("plan must hold an identities list")
    statuses = {r["id"]: r["availability"]["status"] for r in rows
                if isinstance(r, dict) and isinstance(r.get("availability"), dict) and r["availability"].get("status")}
    db = reservation_path()
    if not db.exists():
        raise ValueError("no reservation ledger")
    store = ReservationStore(db)
    try:
        return store.bind_availability(statuses)
    finally:
        store.close()


def change_reservation_motif(unit: str, identity: str, motif: int, reason: str,
                             by: str = "npc_library change-reservation-motif") -> tuple[int | None, str]:
    """Move a reserved identity of an open unit to another motif of its role (a reviewer's ruling), audited in the
    ledger's reservation_motif_changes. Refuses a motif already covered by independently approved profiles whose
    review verifies it plus other open reservations, up to the role's motif minimum. Returns (old index, motif)."""
    db = reservation_path()
    if not db.exists():
        raise ValueError("no reservation ledger")
    with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
        row = con.execute("SELECT role FROM reservations WHERE identity=? AND unit=?", (identity, unit)).fetchone()
    if not row:
        raise ValueError(f"{identity} is not reserved in unit {unit}")
    contract = load_contracts(ROOT).get(row[0])
    if contract is None or not contract.motifs:
        raise ValueError(f"role {row[0]} has no motifs")
    minimums = contract.motif_minimums or (1,) * len(contract.motifs)
    if type(motif) is not int or not 0 <= motif < len(contract.motifs):
        raise ValueError(f"motif index {motif} is not one of the role's {len(contract.motifs)} motifs")
    reviews = read_reviews(ROOT)
    holders = sum(1 for cid, r in reviews.items() if cid != identity and r.get("status") == "approved"
                  and motif in ((r.get("role_evidence") or {}).get(row[0]) or {}).get("motif_indices", ()))
    store = ReservationStore(db)
    try:
        old = ledger.change_motif(store, unit, identity, motif, len(contract.motifs), minimums[motif], holders,
                                  reason, by)
    finally:
        store.close()
    return old, contract.motifs[motif]


def _profile_before_renames(identity: str, chars: dict) -> str | None:
    """The library id holding this reserved identity's profile: itself, or the id it was renamed from in the
    ledger (a ledger-only rename leaves the profile under the old id until the author renames it)."""
    seen = set()
    db = reservation_path()
    while identity not in chars and identity not in seen and db.exists():
        seen.add(identity)
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            if not con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reservation_renames'").fetchone():
                return None
            row = con.execute("SELECT old_identity FROM reservation_renames WHERE new_identity=? ORDER BY rowid DESC",
                              (identity,)).fetchone()
        if not row:
            return None
        identity = row[0]
    return identity if identity in chars else None


def rename_reservation(unit: str, old: str, new: str, full_name: str, preferred: str | None = None,
                       by: str = "npc_library rename-reservation") -> list[str]:
    """Rename a reserved identity of an open unit in the ledger (identity, full and preferred name). Refuses a
    closed unit, a new id or name already reserved or held by another library profile, and a name with
    production_names errors. A library profile already under the new id is accepted only when it is in the same
    unit with the same name (the author renamed it first). Returns production_names warnings for the new name."""
    import production_names
    chars = load_characters(True)
    target = chars.get(new)
    if target is not None and (target.get("unit") != unit
                               or normalize(target.get("identity", {}).get("full_name", "")) != normalize(full_name)):
        raise ValueError("new identity already in the library: " + new)
    for cid, c in chars.items():
        if cid not in (old, new) and normalize(str(c.get("identity", {}).get("full_name", ""))) == normalize(full_name):
            raise ValueError(f"name already in the library: {full_name} ({cid})")
    if target is not None:
        candidate = {k: v for k, v in target.items() if not k.startswith("_")}
    elif (source := _profile_before_renames(old, chars)) is not None:
        candidate = json.loads(json.dumps({k: v for k, v in chars[source].items() if not k.startswith("_")}))
        candidate["id"] = new
        candidate.setdefault("identity", {})["full_name"] = full_name
        candidate["identity"].pop("preferred_name", None)   # the old preferred name belongs to the old name
    else:
        raise ValueError(f"no library profile under {old} or {new} to check the name against")
    std = production_names.load_standards()
    preferred = preferred or candidate.get("identity", {}).get("preferred_name") or \
        production_names.parse_name(full_name, production_names._row(std, candidate["identity"].get("species", "")), std)["given"]
    candidate["identity"]["preferred_name"] = preferred
    profiles = {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in chars.items() if cid not in (old, new)}
    profiles[new] = candidate
    errors, warnings = production_names.name_findings(profiles, species_rules())
    mine = lambda msgs: [m for m in msgs if re.search(r"(?<![\w-])" + re.escape(new) + r"(?![\w-])", m)]
    if mine(errors):
        raise ValueError("new name fails production_names: " + "; ".join(mine(errors)))
    db = reservation_path()
    if not db.exists():
        raise ValueError("no reservation ledger")
    store = ReservationStore(db)
    try:
        ledger.rename_identity(store, unit, old, new, full_name, preferred, by, normalize)
    finally:
        store.close()
    return mine(warnings)


def open_units() -> set[str]:
    """Units still being written. Their characters are committed as work in progress and are left out of validation,
    the manifest, coverage and export until the unit is closed (`close --unit`)."""
    units = {p.stem for p in UNIT_DIR.glob("*.json") if _json(p).get("status") == "open"}
    db = reservation_path()
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            units.update(row[0] for row in con.execute("SELECT DISTINCT unit FROM reservations WHERE status='open'"))
    return units


def load_characters(include_open: bool = False) -> dict[str, dict]:
    out, seen, skip = {}, set(), (set() if include_open else open_units())
    paths = {p for p in set(CHAR_DIR.rglob("*.json")) | set(LEGACY_CHAR_DIR.rglob("*.json")) if REFERENCE_DIR not in p.parents}
    for p in sorted(paths):
        try:
            d = _json(p)
        except (ValueError, OSError):
            d = {"id": p.stem, "unit": "", "_unreadable": True}
        if not isinstance(d, dict) or not isinstance(d.get("id", p.stem), str):
            d = {"id": p.stem, "unit": "", "_unreadable": True}
        cid = d.get("id", p.stem)
        if cid in seen:
            raise ValueError(f"duplicate character ID: {cid} ({p})")
        seen.add(cid)
        if d.get("unit") in skip:
            continue
        d["_path"] = p
        out[cid] = d
    return out


def load_households() -> dict[str, dict]:
    return {p.stem: _json(p) for p in sorted(HOUSE_DIR.glob("*.json"))}


def species_rules() -> dict:
    """Canonical species only (rules/species.json). Naming checks take exactly this."""
    return _json(REPO / "rules" / "species.json")["species"]


def maturity_rules() -> dict:
    """Canonical species plus the library-only packs and kinds of packs.json (never deployable, NPC-13)."""
    return _maturity_rules(species_rules())


def library_species(world_species: dict) -> dict:
    """The world's canonical species plus the library-only packs and kinds: authored, reviewed, reserved and counted
    as library content, never deployable (NPC-13; production_world.deployable checks the world species only)."""
    return {**world_species, **{k: v for k, v in maturity_rules().items() if v.get("library_only")}}


def is_minor(c: dict, sp: dict) -> bool:
    """Under 18 (animals, familiars and creatures: under their kind's adult age), under the species' own adult age,
    or drawn to look under 18: all are minors for every visual rule, whatever the entity class."""
    idn = c["identity"]
    adult_at = sp.get(idn["species"], {}).get("lifespan", {}).get("adult_at")
    if adult_at is None:
        return True  # unknown maturity cannot authorize adult content
    return (idn["age"] < max(age_floor(c), adult_at) or c["appearance"]["apparent_age"] < 18
            or idn["life_stage"] in ("child", "adolescent"))


def _texts(node) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [t for k, v in node.items() if not k.startswith("_") for t in _texts(v)]
    if isinstance(node, list):
        return [t for v in node for t in _texts(v)]
    return []


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z']+", s.lower())


def _look_contradiction(text: str, look: dict) -> str | None:
    """The engine's own fixed-look check (runtime.scenecraft) applied to authored text, for hair and eye colour."""
    from runtime import scenecraft as SC
    cf = SC.CFG["look"]
    lk = {s: cf[s]["show"][look[s]] for s in ("hair", "eyes") if look.get(s)}
    if not lk:
        return None
    for sent in re.split(r"(?<=[.;!?])\s+", text):
        slot = SC._contradicts(sent, lk, "")
        if slot:
            return f"{slot}: {sent.strip()[:90]}"
    return None


def look_finding(app: dict, variants: list[dict]) -> str | None:
    """Hair and eye colour checked field by field (joined text let one field's colour run into the next field's
    "hair"), never in the negative lists, which name wrong colours on purpose."""
    for text in [app["master"], *(t for v in variants for k, val in v.items() if k != "negative" for t in _texts(val))]:
        clash = _look_contradiction(text, app["look"])
        if clash:
            return clash
    return None


NO_PEOPLE_MIX = {37, 38, 39, 43}       # sections whose roles name a people or a kind of being


def subcategory_findings(chars: dict[str, dict], rl: dict[str, dict], sp: dict, only_full: bool = True) -> list[str]:
    """What a finished sub-category (everyone whose primary role it is) must show (owner direction 2026-11-23): several
    peoples and more than one gender."""
    by = defaultdict(list)
    for c in chars.values():
        by[c["identity"]["roles"][0]].append(c)
    out = []
    for rid, cs in sorted(by.items()):
        r = rl.get(rid)
        if not r or (only_full and len(cs) < r["qty"] * (2 if r["unit"] == "pairs" else 1)):
            continue
        adults = [c for c in cs if not is_minor(c, sp)]
        if r["section"] not in NO_PEOPLE_MIX and len({c["identity"]["species"] for c in cs}) < min(3, len(cs)):
            out.append(f"sub-category {rid}: fewer than three peoples")
        if len({c["identity"]["gender"].casefold() for c in cs}) < 2:
            out.append(f"sub-category {rid}: only one gender")
    return out


LAUNCH_DOCS = ("docs/systems/66_npc_library.md", "assets/npc_library/v1/AUTHORING.md")   # repo-relative


def launch_docs() -> dict[str, str]:
    return {name: (REPO / name).read_text(encoding="utf-8") for name in LAUNCH_DOCS if (REPO / name).exists()}


def launch_holders(contracts=None):
    """(holders, covered, quota_met, reserved, holder_sets) of closed, independently approved content: rid ->
    approved holders in the role's unit (verified pairs for pair rows), rid -> motif indices they cover, rid ->
    {quota id: holders meeting it}, rid -> open reservations in the ledger (primary roles, and the secondary roles
    and pair rows of open linked units), rid -> {holder or pair: motif indices}."""
    contracts = contracts or load_contracts(ROOT, scope="expansion")
    reviews, sp = read_reviews(ROOT), maturity_rules()
    approved = approved_profiles(load_characters(), reviews, contracts, sp)
    holders, quota_met, sets = Counter(), defaultdict(Counter), defaultdict(dict)
    pair_records = [_json(p) for p in sorted((ROOT / "reviews" / "pairs").glob("*.json"))]
    for cid, p in approved.items():
        for rid in p["identity"]["roles"]:
            c = contracts[rid]
            if c.unit == "pairs":
                continue
            holders[rid] += 1
            sets[rid][cid] = set(reviews[cid].get("role_evidence", {}).get(rid, {}).get("motif_indices", ()))
            for q in c.quotas:
                if (c.age_policy != "adult" or adult(p, sp)) and q.matches(p, reviews[cid], sp):
                    quota_met[rid][q.id] += 1
    for rid, c in contracts.items():
        if c.unit != "pairs":
            continue
        verified = [r for r in pair_records if r.get("role") == rid and len(r.get("members", ())) == 2
                    and valid_pair(rid, *r["members"], approved, reviews, contracts, sp, r)]
        if verified:
            holders[rid] = pair_count(rid, verified, approved, reviews, contracts, sp)
            for r in verified:
                key = "+".join(sorted(r["members"]))
                sets[rid][key] = sets[rid].get(key, set()) | {i for i in r.get("motif_indices", ()) if type(i) is int}
    reserved = Counter()
    db = reservation_path()
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            tables = {t for (t,) in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            for role, n in con.execute("SELECT role, COUNT(*) FROM reservations WHERE status='open' GROUP BY role"):
                reserved[role] += n
            for pid, in con.execute("SELECT DISTINCT pair_id FROM reservations WHERE status='open' AND pair_id IS NOT NULL"):
                reserved[pid.split(":")[0]] += 1
            if "linked_units" in tables:
                open_units = {u for (u,) in con.execute("SELECT DISTINCT unit FROM reservations WHERE status='open'")}
                for unit, payload in con.execute("SELECT unit, payload FROM linked_units"):
                    if unit not in open_units:
                        continue
                    snap = json.loads(payload)
                    for item in snap.get("people", {}).values():
                        for rid in item.get("roles", [])[1:]:      # the primary role is a reservations row
                            if rid in item.get("rows", {}):
                                reserved[rid] += 1
                    for row in snap.get("pairs", []):
                        reserved[row["role"]] += 1
    covered = {rid: set().union(*v.values()) for rid, v in sets.items() if v}
    return dict(holders), covered, {k: dict(v) for k, v in quota_met.items()}, dict(reserved), {k: dict(v) for k, v in sets.items()}


def launch_consistency(contracts, with_holders: bool = True) -> list[str]:
    holders = covered = None
    if with_holders:
        holders, covered, _, _, _ = launch_holders()
    return launch.consistency_findings(catalog(), contracts, launch_docs(), holders, covered)


def apply_launch_scope(map_path: Path, dry_run: bool = False) -> dict:
    """Validate a launch map and write it: role_catalog.json launch fields, the documents' launch target line, the
    expansion archive, then manifest/coverage. All files are restored if anything fails (one command, atomic)."""
    from production_ledger import now
    raw = map_path.read_bytes()
    mapping = json.loads(raw)
    cat = catalog()
    expansion = load_contracts(ROOT, scope="expansion")
    holders, covered, quota_met, reserved, holder_sets = launch_holders(expansion)
    errors = launch.validate_map(mapping, cat, expansion, holders, covered, reserved, quota_met, holder_sets)
    if errors:
        raise ValueError(f"launch map refused ({len(errors)} errors): " + "; ".join(errors[:12]))
    new = launch.apply_map(cat, mapping, today=now()[:10], map_sha256=hashlib.sha256(raw).hexdigest())
    before = {rid: c.launch_digest for rid, c in load_contracts(ROOT).items()}
    summary = {"launch_total": new["launch"]["total"], "expansion_total": new["launch"]["expansion_total"],
               "decisions": new["launch"]["decisions"]}
    if dry_run:
        changed = launch.apply_launch(expansion, new, launch.load_approvals(ROOT))[0]
        summary["contracts_changed"] = sum(changed[r].launch_digest != before[r] for r in before)
        return summary
    paths = [ROOT / "role_catalog.json", ROOT / launch.ARCHIVE, ROOT / "manifest.json", ROOT / "coverage.json",
             *(REPO / n for n in LAUNCH_DOCS)]
    saved = {p: p.read_bytes() if p.exists() else None for p in paths}
    try:
        _dump(ROOT / "role_catalog.json", new)
        for name in LAUNCH_DOCS:
            doc = REPO / name
            doc.write_text(launch.rewrite_marker(doc.read_text(encoding="utf-8"), new), encoding="utf-8")
        (ROOT / launch.ARCHIVE).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / launch.ARCHIVE).write_text(launch.archive(expansion), encoding="utf-8")
        contracts = load_contracts(ROOT)
        errs = launch_consistency(contracts)
        if errs:
            raise ValueError("launch consistency failed: " + "; ".join(errs[:8]))
        manifest()
    except BaseException:
        for p, data in saved.items():
            if data is None:
                p.unlink(missing_ok=True)
            else:
                p.write_bytes(data)
        raise
    summary["contracts_changed"] = sum(contracts[r].launch_digest != before[r] for r in before)
    summary["launch_status"] = dict(sorted(Counter(c.launch_status for c in contracts.values()).items()))
    summary["needs_reapproval"] = sum(c.launch_status in ("pending", "invalid") for c in contracts.values())
    return summary


def approve_launch_contracts(items: dict[str, str], author: str, reviewer: str) -> list[str]:
    """Record independent launch approvals (rid -> evidence): each binds the role's current launch_digest and its
    approved expansion digest. Refuses identical, deferred, unapproved or infeasible launch contracts."""
    from production_ledger import now
    from production_feasibility import role_feasibility
    author, reviewer = records._people(author, reviewer)
    if not isinstance(items, dict) or not items:
        raise ValueError("no roles to approve")
    contracts = load_contracts(ROOT)
    holders, _, quota_met, _, holder_sets = launch_holders(load_contracts(ROOT, scope="expansion"))
    rows = {}
    for rid, evidence in sorted(items.items()):
        c = contracts.get(rid)
        if c is None:
            raise ValueError("unknown role: " + rid)
        if not isinstance(evidence, str) or len(evidence.split()) < 3:
            raise ValueError(f"{rid}: evidence must be a sentence on the scaled quotas and motifs")
        if c.launch_status == "identical":
            raise ValueError(f"{rid}: launch contract equals the approved expansion contract; nothing to approve")
        if c.launch_status in ("deferred", "invalid") or not c.reviewed:
            raise ValueError(f"{rid}: launch contract is {c.launch_status if c.reviewed else 'on an unapproved expansion contract'}")
        f = launch.launch_feasibility(c)
        if not f["feasible"]:
            raise ValueError(f"{rid}: launch contract infeasible: {f['reason']}")
        why = launch.fill_shortfall(c, holders.get(rid, 0), holder_sets.get(rid, {}), quota_met.get(rid, {}))
        if why:
            raise ValueError(f"{rid}: launch contract cannot be filled with its approved holders: {why}")
        rows[rid] = {"launch_digest": c.launch_digest, "expansion_digest": c.source_digest, "launch_qty": c.quantity,
                     "launch_motifs": list(c.launch_motifs), "status": "approved", "author": author,
                     "reviewer": reviewer, "reviewed_at": now(), "evidence": evidence.strip()}
    path = ROOT / launch.APPROVALS
    previous = path.read_bytes() if path.exists() else None
    data = {"version": 1, "_doc": "Independent launch-contract approvals (NPC-32), written by npc_library.py "
            "approve-launch-contract. Each binds a role's launch_digest and approved expansion digest.",
            "roles": {**launch.load_approvals(ROOT), **rows}}
    data["roles"] = dict(sorted(data["roles"].items()))
    records._write(path, data)
    try:
        now_c = load_contracts(ROOT)
        unbound = [rid for rid in rows if now_c[rid].launch_status != "approved"]
        if unbound:
            raise ValueError("launch approval did not bind: " + ", ".join(unbound))
    except BaseException:
        if previous is None:
            path.unlink()
        else:
            path.write_bytes(previous)
        raise
    return sorted(rows)


def lock_contracts(write: bool) -> list[str]:
    """Check (or with write, rewrite) contracts/lock.json. Writing refuses while any role is unapproved."""
    contracts, approvals = load_contracts(ROOT), launch.load_approvals(ROOT)
    lock_path = ROOT / launch.LOCK
    lock = _json(lock_path) if lock_path.exists() else {}
    findings = launch.lock_findings(ROOT, contracts, approvals, lock)
    if write:
        blocking = [f for f in findings if "not approved" in f or "re-approval" in f]
        if blocking:
            raise ValueError(f"lock refused: {len(blocking)} roles unapproved: " + "; ".join(blocking[:5]))
        _dump(lock_path, launch.build_lock(ROOT, contracts, approvals))
        return []
    return findings


def validate(include_open: bool = False) -> tuple[list[str], list[str]]:
    from jsonschema import Draft202012Validator
    errors, warnings = [], []
    errors.extend(contract_findings())
    contracts = load_contracts(ROOT)
    try:
        errors.extend(launch_consistency(contracts))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        errors.append(f"launch scope check failed: {exc}")
    schema = Draft202012Validator(_json(ROOT / "schema" / "character.schema.json"))
    try:
        sp, role_ids, st = maturity_rules(), roles(), style()
    except (ValueError, OSError, KeyError, TypeError) as exc:
        return errors + [f"library rules/style load failed: {exc}"], warnings
    traits = _json(REPO / "rules" / "personality.json")
    lo, hi = traits["range"]
    slots = [s["id"] for s in st["slots"]]
    try:
        chars, houses, fold = load_characters(include_open), load_households(), folders()
        pending = set() if include_open else {c["id"] for c in load_characters(True).values()} - set(chars)
    except (ValueError, OSError, TypeError) as exc:
        return errors + [f"library load failed: {exc}"], warnings
    houses = {h: v for h, v in houses.items() if not set(v.get("members", [])) & pending}
    names, samples, shingles = {}, {}, defaultdict(set)
    valid: dict[str, dict] = {}

    for cid, c in chars.items():
        path = c.pop("_path")
        if c.pop("_unreadable", False):
            errors.append(f"{cid}: file is not valid JSON")
            continue
        bad = sorted(schema.iter_errors(c), key=lambda e: tuple(map(str, e.absolute_path)))
        if bad:
            errors += [f"{cid}: schema /{'/'.join(map(str, e.absolute_path))}: {e.message[:140]}" for e in bad[:8]]
            continue
        err = lambda msg: errors.append(f"{cid}: {msg}")
        valid[cid] = c
        for finding in individual_errors(c, contracts, sp) + people_relationship_errors(c, chars, contracts, sp):
            err(finding)
        idn, app, vis = c["identity"], c["appearance"], c["visuals"]["variants"]
        try:
            expected_path = char_path(c, fold)
        except ValueError as exc:
            err(str(exc))
            valid.pop(cid, None)
            continue
        if path != expected_path:
            err(f"file is {path.relative_to(ROOT)}, expected {expected_path.relative_to(ROOT)} (run the tool's 'relocate')")
        key = normalized_name(idn["full_name"])
        if key in names:
            err(f"full name '{idn['full_name']}' is also {names[key]}")
        names[key] = cid

        species, cls = idn["species"], entity_class(c)
        for finding in entity_findings(c, sp):
            err(finding)

        minor = is_minor(c, sp)
        if minor:
            if idn["age"] < max(age_floor(c), sp.get(species, {}).get("lifespan", {}).get("adult_at", 18)) and idn["life_stage"] not in ("child", "adolescent"):
                err(f"age {idn['age']} is under adulthood for {species}: life_stage must be child or adolescent")
            if c["rating"] != "PG" or any(v["rating"] != "PG" for v in vis):
                err("minor: the character and every variant must be rated PG")
            hit = MINOR_BANNED.search(" ".join(_texts(c.get("wardrobe", {})) + _texts(c["visuals"]) + _texts(c["hooks"]) + _texts(app)))
            if hit:
                err(f"minor: '{hit.group(0)}' has no place in a minor's appearance, wardrobe, hooks or visuals")
            if "orientation" in idn:
                err("minor: no orientation is recorded for a minor")
        elif idn["life_stage"] in ("child", "adolescent"):
            err("life_stage says minor but the age does not")

        if "engine" not in c["personality"] and cls in PERSON_CLASSES:
            err("personality.engine is required")
        tv = c["personality"]["traits"]
        if set(tv) != set(traits["traits"]) or not all(lo <= v <= hi for v in tv.values()):
            err("traits must be exactly the eight of rules/personality.json within its range")
        for r in idn["roles"]:
            if r not in role_ids:
                err(f"role '{r}' is not in role_catalog.json")
        if len(set(idn["roles"])) != len(idn["roles"]):
            err("duplicate role ids")
        known = [role_ids[r] for r in idn["roles"] if r in role_ids]
        if known and known[0]["id"] == idn["roles"][0] and known[0]["kind"] != "occupational":
            err("the first role must be an occupational one (it decides the folder); list overlays after it")
        required = {tag for r in known for tag in r["requires"]}
        if required - set(idn["placement"]["requires"]):
            err(f"missing role prerequisites: {sorted(required - set(idn['placement']['requires']))}")
        if any(r["section"] == 35 for r in known) and not minor:
            err("a role from the children's section needs a minor; give an adult an adult role")

        n_s, n_bio, n_f = DEPTH[idn["tier"]]
        if cls not in PERSON_CLASSES and "speech" not in c:
            n_s = 0                                   # animals, mute spirits and constructs need no speech samples
        samples_have = len(c.get("speech", {}).get("samples", []))
        if samples_have < n_s or len(c["history"]["biography"]) < n_bio or len(c["history"]["facts"]) < n_f:
            err(f"tier {idn['tier']} needs {n_s}+ speech samples, a {n_bio}+ character biography and {n_f}+ facts")
        hard, soft = profile_depth_findings(c, minor)
        for finding in hard:
            err(finding)
        warnings.extend(f"{cid}: {w}" for w in soft)

        ids = [v["id"] for v in vis]
        if ids != [f"{cid}.v{i + 1:02d}" for i in range(len(vis))]:
            err("variant ids must be <id>.v01, .v02, ... in order")
        have = [v["slot"] for v in vis]
        if c["status"] == "complete" and have != slots:
            err("complete profile must have exactly the canonical slots in order")
        if have != slots[:len(have)]:
            err("visual slots must be a canonical ordered prefix")
        for v in vis[1:]:
            if v["clothing"] != vis[0]["clothing"] and not v.get("wardrobe_change_reason", "").strip():
                err(f"{v['id']}: changed wardrobe requires a documented reason")
            if v["slot"] in LIFE_SLOTS and not v.get("life_basis", "").strip():
                err(f"{v['id']}: life scene requires profile evidence")
        if any(RATINGS[v["rating"]] > RATINGS[c["rating"]] for v in vis):
            err("a variant is rated above its character")
        for finding in visual_findings(c, st):
            err(finding)
        if c["visuals"]["style"] not in st["styles"]:
            err(f"visual style '{c['visuals']['style']}' is not in style.json")
        seen = []
        for v in vis:
            if v["slot"] in ("master_portrait", "emotional"):
                w = set(_words(v["expression"]))
            else:
                w = set(_words(v["environment"] + " " + v["pose"]))
            if any(len(w & o) / max(1, len(w | o)) > 0.75 for o in seen):
                err(f"{v['id']} repeats another variant")
            seen.append(w)

        blob = " ".join(_texts(c.get("wardrobe", {})) + _texts(c["visuals"]) + _texts(app))
        hit = ANACHRONISM.search(blob)
        if hit:
            err(f"anachronism '{hit.group(0)}' in appearance, wardrobe or visuals")
        if app["height_cm"] and (m := re.search(r"\b(\d{2,3}) ?cm\b", app["master"])) and int(m.group(1)) != app["height_cm"]:
            err(f"master says {m.group(1)} cm but height_cm is {app['height_cm']}")
        hit = EXPOSURE_NEG.search(" ".join(n for v in vis for n in v["negative"]))
        if hit:
            err(f"negative lists name wrong hair, props or setting, never exposure ('{hit.group(0)}')")
        hit = PLACEHOLDER.search(" ".join(_texts(c)))
        if hit:
            err(f"placeholder text '{hit.group(0)}'")
        clash = look_finding(app, vis)
        if clash:
            err(f"text contradicts appearance.look ({clash})")
        if abs(app["apparent_age"] - idn["age"]) > 12 and species in ("human", "orc", "goblin", "beastkin", "halfling"):
            warnings.append(f"{cid}: apparent age {app['apparent_age']} is far from age {idn['age']}")

        for s in c.get("speech", {}).get("samples", []):
            k = " ".join(_words(s))
            if k in samples and samples[k] != cid:
                err(f"speech sample is also used by {samples[k]}: {s[:60]}")
            samples[k] = cid
        for field in (app["master"], c["history"]["biography"], c["personality"].get("private_self", ""), c["personality"].get("contradiction", "")):
            w = _words(field)
            for i in range(len(w) - 7):
                shingles[" ".join(w[i:i + 8])].add(cid)

    # the same eight-word run in two people's master description, biography or private self is copying, kin aside
    shared = Counter()
    for ids in shingles.values():
        if 1 < len(ids) <= 4:
            for a in ids:
                for b in ids:
                    if a < b:
                        shared[a, b] += 1
    for (a, b), n in sorted(shared.items()):
        kin = valid[a]["relationships"]["household"] and valid[a]["relationships"]["household"] == valid[b]["relationships"]["household"]
        if n >= (6 if kin else 3):
            errors.append(f"{a} and {b}: {n} shared eight-word runs (near-duplicate text)")

    by_job = defaultdict(list)
    for cid, c in valid.items():
        by_job[c["identity"]["occupation"].casefold(), tuple(sorted(c["personality"]["traits"].items()))].append(cid)
    warnings += [f"same occupation and identical traits: {', '.join(v)}" for v in by_job.values() if len(v) > 1]
    # every character is unique (owner direction): within one sub-category (primary role) no shared given name,
    # temperament or look. As in life, a given name may recur across sub-categories.
    first, temper, looks = defaultdict(list), defaultdict(list), defaultdict(list)
    for cid, c in valid.items():
        idn, app = c["identity"], c["appearance"]
        first[idn["roles"][0], normalized_name(idn["preferred_name"])].append(cid)
        temper[idn["roles"][0], tuple(sorted(c["personality"]["traits"].items()))].append(cid)
        looks[idn["roles"][0], idn["species"], idn["gender"].casefold(), app.get("hair", {}).get("color", "-").casefold(),
              app.get("eyes", {}).get("color", "-").casefold(), json.dumps(app["look"], sort_keys=True) if "hair" not in app else ""].append(cid)
    for label, groups in (("sub-category and given or preferred name", first), ("role and trait values", temper), ("role, people, gender, hair and eye colour", looks)):
        for v in groups.values():
            v = sorted(set(v))
            kin = {f["id"] for x in v for f in valid[x]["relationships"]["family"]}
            if label.startswith("role, people") and all(x in kin for x in v):
                continue                              # relatives in one trade may look alike
            if len(v) > 1 and not all(valid[x]["source"] == "pr12" for x in v):
                errors.append(f"not unique, same {label}: {', '.join(v)}")

    # Generic demographic quotas are advisory; role contracts take precedence.
    warnings += subcategory_findings(valid, role_ids, sp)

    errors.extend(relationship_errors(valid, sp))
    errors.extend(cohort_findings(valid, sp, role_ids, read_reviews(ROOT)))
    for cid, c in valid.items():
        rel = c["relationships"]
        for f in rel["family"]:
            o = valid.get(f["id"])
            if f["id"] == cid or o is None:
                errors.append(f"{cid}: family member {f['id']} is not a valid character in the library")
                continue
            if not any(b["id"] == cid and b["relation"] == INVERSE[f["relation"]] for b in o["relationships"]["family"]):
                errors.append(f"{cid}: {f['id']} does not record the inverse of '{f['relation']}'")
            if "note" in f and re.search(r"as described|see (the )?family note|see above", f["note"], re.I):
                errors.append(f"{cid}: the note on the link to {f['id']} must say the actual reason, in a sentence")
            if f["relation"] in ELDER_OF and o["identity"]["age"] <= c["identity"]["age"]:
                errors.append(f"{cid}: {f['relation']} {f['id']} is not older")
            if f["relation"] in BLOOD and "note" not in f and f["id"] > cid:
                # kin share a surname and a family likeness, unless the link's note says why not (adopted, married name, ...)
                la, lb = c["appearance"]["look"], o["appearance"]["look"]
                if c["identity"]["species"] == o["identity"]["species"] and not any(la[k] and la[k] == lb[k] for k in la):
                    errors.append(f"{cid}: {f['relation']} {f['id']} shows no family likeness (hair, eyes, build or mark); share one or explain in the link's note")
        for o in rel["others"]:
            if o["id"] is not None and o["id"] not in valid:
                errors.append(f"{cid}: relationship target {o['id']} is not in the library (use id null for people outside it)")
        hid = rel["household"]
        if hid is not None and cid not in houses.get(hid, {}).get("members", []):
            errors.append(f"{cid}: not listed in household {hid}")
    errors.extend(household_errors(houses, valid))
    errors.extend(availability_mismatches(valid, reserved_availability()))

    errors += [f"{p.relative_to(ROOT)}: image files are stored in R2, never in the repository"
               for p in ROOT.rglob("*") if p.suffix.lower() in IMAGE_SUFFIXES]
    try:
        accepted, bad = accepted_repetitions(valid, read_reviews(ROOT))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        accepted, bad = {}, [f"review records unreadable for accepted repetitions: {exc}"]
    errors += bad
    e, w = integrated_findings(valid, contracts, sp, accepted)
    de, dw = device_findings(valid)           # saturated and banned devices (contracts/saturated_devices.json)
    me, mw = mannerism_findings(valid)        # repeated tics, habits, gestures (contracts/mannerism_families.json)
    return errors + e + de + me, warnings + w + dw + mw


ACCEPTABLE_REPETITION = re.compile(r"^(?:liked food|disliked food|hobby|concept|plot device|side name):\S.*$")


def accepted_repetitions(profiles: dict[str, dict], reviews: dict[str, dict]) -> tuple[dict[str, set], list[str]]:
    """Library repetition warnings a profile's independent review accepts (NPC-29 follow-up, REVIEW_RECORDS.md):
    review["accepted_repetitions"] = [{"warning": "hobby:fishing", "reason": "..."}]. Counted only while the review
    is current (its content_hash is the profile's digest). Only repetition and side-name frequency warnings can be
    accepted; errors never. A malformed entry is an error and accepts nothing."""
    accepted, errors = {}, []
    for cid, p in profiles.items():
        rows = (reviews.get(cid) or {}).get("accepted_repetitions")
        if rows is None:
            continue
        ok = isinstance(rows, list) and all(
            isinstance(r, dict) and isinstance(r.get("warning"), str) and ACCEPTABLE_REPETITION.match(r["warning"])
            and isinstance(r.get("reason"), str) and len(r["reason"].split()) >= 3 for r in rows)
        if not ok:
            errors.append(f"{cid}: review accepted_repetitions must be a list of {{warning: '<liked food|disliked food|"
                          "hobby|concept|plot device|side name>:<key>', reason: a sentence}}")
            continue
        if reviews[cid].get("content_hash") == digest(p):
            accepted[cid] = {r["warning"] for r in rows}
    return accepted, errors


def integrated_findings(profiles: dict[str, dict], contracts, sp, accepted: dict | None = None) -> tuple[list[str], list[str]]:
    """Hook point for the naming and quality validators; each is skipped while its module is absent. `accepted`
    holds the repetition keys each profile's current review accepts."""
    errors, warnings = [], []
    # Names take the canonical species only; quality takes its own personality distributions
    # (contracts/personality_distributions.json, loaded by the module) and the maturity rules with packs and kinds.
    acc = {"accepted": accepted} if accepted else {}
    for module, func, args, kw in (("production_names", "name_findings", (profiles, species_rules()), acc),
                                   ("production_quality", "quality_findings", (profiles,), {"species": sp, **acc})):
        try:
            mod = __import__(module)
        except ImportError:
            continue
        e, w = getattr(mod, func)(*args, **kw)
        errors.extend(e)
        warnings.extend(w)
    return errors, warnings


VALUE_WORDS = {"loyalty": ("loyal", "faithful to", "allegian", "devot"), "order": ("order", "law", "rule", "duty", "discipline", "proper"),
               "mercy": ("merc", "compassion", "kind", "forgiv", "gentle", "care for", "caring"),
               "profit": ("profit", "money", "wealth", "coin", "gain", "trade", "bargain", "rich"),
               "pride": ("pride", "proud", "honou", "honor", "reputation", "standing", "dignity", "name"),
               "faith": ("faith", "god", "goddess", "divine", "piety", "pious", "prayer", "temple", "spirit"),
               "freedom": ("free", "independen", "liberty", "own way", "own master", "unbound"),
               "family": ("family", "kin", "child", "son", "daughter", "household", "parent", "mother", "father", "sister", "brother", "clan", "home"),
               "knowledge": ("knowledge", "learn", "truth", "study", "curio", "understand", "know", "lore", "craft"),
               "safety": ("safe", "secur", "protect", "caution", "careful", "stability", "survival", "shelter")}
HOOK_STOP = set("that this with from they them their there were what when where which while would could should about after before "
                "into over under than then have has had been being your yours some only also very just more most such once".split())


def _stems(text: str) -> set[str]:
    return {w[:5] for w in _words(text) if len(w) >= 4 and w not in HOOK_STOP}


def npc_slug(full_name: str) -> str:
    ascii_name = unicodedata.normalize("NFKD", full_name).encode("ascii", "ignore").decode()
    return "npc-" + _slug(ascii_name)


def profile_depth_findings(c: dict, minor: bool) -> tuple[list[str], list[str]]:
    """Cheap deterministic checks that catch a weak profile. Hard errors first, warnings second."""
    hard, soft = [], []
    idn, app, pers = c["identity"], c["appearance"], c["personality"]
    n = len(re.findall(r"\S+", app["master"]))
    if not 90 <= n <= 130:
        hard.append(f"appearance.master is {n} words; the standard is 90-130 (AUTHORING.md)")
    if idn["tier"] == "major" and len(c["speech"]["samples"]) > 5:
        hard.append("tier major takes 3-5 speech samples")
    faces = [" ".join(_words(pers[k])) for k in ("public_face", "private_self", "contradiction") if k in pers]
    if len(faces) == 3 and len(set(faces)) < 3:
        hard.append("public_face, private_self and contradiction must say different things")
    engine = pers.get("engine", {}).get("values", [])
    stated = " ".join(_words(" ".join(pers["values"])))
    agree = [v for v in engine if any(stem in stated for stem in VALUE_WORDS.get(v, (v,)))]
    if engine and not agree:
        hard.append(f"personality.engine.values {engine} disagree with personality.values")
    elif engine and engine[0] not in agree:
        soft.append(f"personality.values do not reflect the first engine value '{engine[0]}'")
    # NPC-27: a hook is backed by an explicit history fact; biography text alone never backs a hook.
    backing = _stems(" ".join(f["text"] for f in c["history"]["facts"]))
    for hook in c["hooks"]:
        if not _stems(hook) & backing:
            hard.append(f"hook has no backing fact in history.facts (biography never backs a hook): {hook[:60]}")
    e27, w27 = npc27_findings(c)
    hard += e27
    soft += w27
    e30, w30 = npc30_findings(c, minor)       # NPC-30: emotional clothing, adult terminology
    hard += e30
    soft += w30
    if c["id"] != npc_slug(idn["full_name"]):
        hard.append(f"id must be {npc_slug(idn['full_name'])} (npc-<slug of full name>)")
    rel = c["relationships"]
    if minor and not (any(f["relation"] in ELDER_OF for f in rel["family"])
                      or any(o["relation"].casefold() == "guardian" for o in rel["others"])):
        hard.append("minor: needs a parent, grandparent or guardian in relationships")
    return hard, soft


def _visual_record(vid: str) -> dict | None:
    path = ROOT / "reviews" / "visuals" / f"{vid}.json"
    try:
        return _json(path) if path.exists() else None
    except ValueError:
        return None


def visual_findings(c: dict, st: dict) -> list[str]:
    """Image status (NPC-10): not_generated with asset null, or generated/approved/rejected backed by a current
    visual review record whose image sha256 and R2 key match; derivatives cite the approved primary's digest."""
    out, primary = [], None
    for i, v in enumerate(c["visuals"]["variants"]):
        status = v["status"]
        if status not in IMAGE_STATUSES:
            out.append(f"{v['id']}: image status '{status}' must be one of {', '.join(sorted(IMAGE_STATUSES))}")
            continue
        if status == "not_generated":
            if v["asset"] is not None:
                out.append(f"{v['id']}: asset must be null until the image is generated")
            continue
        rec = _visual_record(v["id"])
        if (not rec or rec.get("status") != status or rec.get("variant_id") != v["id"] or rec.get("npc_id") != c["id"]
                or rec.get("revision") != c["revision"] or rec.get("profile_sha256") != digest(c)
                or not re.fullmatch(r"[0-9a-f]{64}", str(rec.get("image_sha256", "")))
                or v["asset"] != r2_key(c, v, st) or rec.get("asset") != v["asset"]):
            out.append(f"{v['id']}: status {status} needs a current visual review record "
                       f"(reviews/visuals/{v['id']}.json with image sha256, asset = its R2 key)")
            continue
        if status != "generated" and (not rec.get("reviewer") or rec.get("reviewer") == rec.get("author") or not rec.get("reviewed_at")):
            out.append(f"{v['id']}: {status} needs an independent reviewer")
        if i == 0:
            primary = rec if status == "approved" else None
        elif not primary or rec.get("primary_image_sha256") != primary["image_sha256"]:
            out.append(f"{v['id']}: a derivative must reference the approved primary portrait's image sha256")
    return out


def relocate() -> int:
    """Move every character file to the folder of its primary role."""
    fold, n = folders(), 0
    for c in load_characters(True).values():
        src = c["_path"]
        if "identity" in c and c["identity"].get("roles") and src != (dst := char_path(c, fold)) and not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            src.rename(dst)
            n += 1
    for d in sorted((p for p in CHAR_DIR.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    return n


def world_policy_path() -> Path:
    return ROOT / "reviews" / "world_policy.json"


def library_world(path: Path | None = None) -> tuple[str | None, str | None, frozenset]:
    """(world_id, policy sha256, enabled features) of the reviewed library world policy, or Nones."""
    path = path or world_policy_path()
    try:
        _, features = load_world_policy(REPO, path)
        return _json(path)["world_id"], policy_sha256(path), features
    except (OSError, ValueError, KeyError, TypeError):
        return None, None, frozenset()


def visual_ready(c: dict, st: dict) -> bool:
    vis = c["visuals"]["variants"]
    return [v["slot"] for v in vis] == list(VISUAL_SLOTS) and all(v["status"] == "approved" for v in vis) and not visual_findings(c, st)


def _pct(f: int, q: int) -> float:
    return round(100 * f / q, 2) if q else 100.0


def coverage(chars: dict[str, dict], *, detailed: bool = True) -> dict:
    """Profile coverage counts only independently approved profiles in units closed in the ledger, bound to the
    library world, with the reserved contract revision still current. Visual coverage is counted separately.
    Launch figures (NPC-32: launch_qty and the launch-scale contracts) are primary; expansion figures (qty and
    the full-scale contracts) are reported beside them."""
    contracts = load_contracts(ROOT)
    expansion = load_contracts(ROOT, scope="expansion")
    reviews = read_reviews(ROOT)
    sp = maturity_rules()
    world_id, _, features = library_world()
    counted = ledger.counted(chars, ledger.closed_ledger(reservation_path()), contracts, world_id)
    approved = approved_profiles(counted, reviews, contracts, sp)
    st = style()
    visual = Counter(r for c in approved.values() if visual_ready(c, st) for r in c["identity"]["roles"])
    pair_records = [_json(p) for p in sorted((ROOT / "reviews" / "pairs").glob("*.json"))]
    filled = Counter(r for c in approved.values() for r in c["identity"]["roles"])
    cat = catalog()
    scope = launch.role_scope(cat)
    sections = []
    tot = Counter()
    for s in cat["sections"]:
        rows = []
        for r in s["roles"]:
            rid = r["id"]
            verified_pairs = []
            if r["unit"] == "pairs":
                verified_pairs = [p for p in pair_records if p.get("role") == rid and len(p.get("members", ())) == 2
                                  and valid_pair(rid, *p["members"], approved, reviews, contracts, sp, p)]
            raw = pair_count(rid, verified_pairs, approved, reviews, contracts, sp) if r["unit"] == "pairs" else filled[rid]
            seen = (sum(all(visual_ready(approved[m], st) for m in p["members"]) for p in verified_pairs)
                    if r["unit"] == "pairs" else visual[rid])
            out = {}
            for tag, c in (("launch", contracts[rid]), ("expansion", expansion[rid])):
                target = c.quantity
                missing_motifs = motif_deficits(c, approved, reviews, verified_pairs)
                have = min(raw, max(0, target - len(missing_motifs)))
                deficits = cohort_deficits(c, approved, reviews, contracts, sp)
                if any(deficits.values()):
                    have = min(have, max(0, target - max(deficits.values())))
                have = min(have, target)
                out[tag] = (target, have, min(have, seen), missing_motifs, deficits)
            (lq, lf, lv, lm, ld), (eq, ef, ev, em, ed) = out["launch"], out["expansion"]
            row = {"id": rid, "name": r["name"], "unit": r["unit"],
                   "launch_qty": lq, "launch_decision": scope[rid]["decision"], "filled": lf, "missing": lq - lf,
                   "visual_filled": lv, "expansion_qty": eq, "expansion_filled": ef, "expansion_missing": eq - ef,
                   "expansion_visual_filled": ev, "deployable": not set(r["requires"]) - features}
            if scope[rid]["into"]:
                row["launch_into"] = scope[rid]["into"]
            if detailed:
                row.update({"missing_motif_indices": lm, "quota_deficits": ld,
                            "expansion_missing_motif_indices": em, "expansion_quota_deficits": ed})
            rows.append(row)
        sec = Counter()
        for x in rows:
            sec.update({"launch_qty": x["launch_qty"], "filled": x["filled"], "visual_filled": x["visual_filled"],
                        "expansion_qty": x["expansion_qty"], "expansion_filled": x["expansion_filled"],
                        "expansion_visual_filled": x["expansion_visual_filled"]})
        tot.update(sec)
        sections.append({"number": s["number"], "title": s["title"], "kind": s["kind"],
                         "launch_qty": sec["launch_qty"], "filled": sec["filled"], "visual_filled": sec["visual_filled"],
                         "complete": sec["filled"] >= sec["launch_qty"],
                         "expansion_qty": sec["expansion_qty"], "expansion_filled": sec["expansion_filled"],
                         "expansion_visual_filled": sec["expansion_visual_filled"],
                         "expansion_complete": sec["expansion_filled"] >= sec["expansion_qty"], "roles": rows})
    return {"version": 3, "_doc": "Profile coverage of role_catalog.json: independently approved characters and verified pairs "
            "in units closed in the reservation ledger for this world. Launch figures (launch_qty, the launch-scale "
            "contracts; NPC-32) are primary: slots, filled, percent, complete. expansion holds the same for the full "
            "catalogue qty (the post-launch expansion target). Visual coverage (all eight images approved) is "
            "separate. A role with deployable false is library content whose mechanic is not enabled in the world. "
            "A target is a target, not a cap.",
            "world_id": world_id, "launch_scope_applied": launch.applied(cat),
            "slots": tot["launch_qty"], "filled": tot["filled"], "percent": _pct(tot["filled"], tot["launch_qty"]),
            "visual_filled": tot["visual_filled"], "complete": tot["filled"] >= tot["launch_qty"],
            "expansion": {"slots": tot["expansion_qty"], "filled": tot["expansion_filled"],
                          "percent": _pct(tot["expansion_filled"], tot["expansion_qty"]),
                          "visual_filled": tot["expansion_visual_filled"],
                          "complete": tot["expansion_filled"] >= tot["expansion_qty"]},
            "sections": sections}


def manifest(write: bool = True) -> tuple[dict, dict]:
    errors, _ = validate()
    if errors:
        raise ValueError("manifest blocked by validation: " + "; ".join(errors[:5]))
    chars = load_characters()
    sp = maturity_rules()
    rows = []
    for cid, c in chars.items():
        idn = c["identity"]
        rows.append({"id": cid, "name": idn["full_name"], "species": idn["species"], "age": idn["age"],
                     "life_stage": idn["life_stage"], "minor": is_minor(c, sp), "occupation": idn["occupation"],
                     "tier": idn["tier"], "rating": c["rating"], "status": c["status"],
                     "variants": len(c["visuals"]["variants"]), "household": c["relationships"]["household"],
                     "revision": c["revision"], "source": c["source"],
                     "path": str(c["_path"].relative_to(ROOT))})
    count = lambda k: dict(sorted(Counter(r[k] for r in rows).items()))
    man = {"version": 1, "_doc": "Generated by npc_library.py manifest. Do not edit by hand.",
           "characters": len(rows), "complete": sum(r["status"] == "complete" for r in rows),
           "image_specs": sum(r["variants"] for r in rows), "households": sum(set(h.get("members", [])) <= set(chars) for h in load_households().values()),
           "minors": sum(r["minor"] for r in rows),
           "by_species": count("species"), "by_life_stage": count("life_stage"), "by_tier": count("tier"),
           "by_rating": count("rating"), "by_source": count("source"), "entries": rows}
    cov = coverage(chars, detailed=False)
    if write:
        _dump(ROOT / "manifest.json", man)
        _dump(ROOT / "coverage.json", cov)
        (ROOT / launch.ARCHIVE).parent.mkdir(parents=True, exist_ok=True)
        (ROOT / launch.ARCHIVE).write_text(launch.archive(load_contracts(ROOT, scope="expansion")), encoding="utf-8")
    return man, cov


def r2_key(c: dict, v: dict, st: dict) -> str:
    """The one R2 object a variant's image is stored at; nothing is stored in git."""
    return st["storage"]["key_pattern"].format(npc_id=c["id"], revision=c["revision"], variant_id=v["id"],
                                               rating=st["storage"]["rating_folders"][v["rating"]])


IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif", ".bmp", ".tiff", ".psd"}


def expand(c: dict, v: dict, st: dict) -> dict:
    """One image job with every reference resolved, for a generator that cannot follow them."""
    sty, app, idn = st["styles"][c["visuals"]["style"]], c["appearance"], c["identity"]
    slot = next(s for s in st["slots"] if s["id"] == v["slot"])
    parts = [sty["prompt"], f"Character: {idn['full_name']}, {idn['gender']}, {idn.get('kindred') or idn['species'].replace('pack:', '').replace('kind:', '').replace('_', ' ')}, "
             f"apparent age {app['apparent_age']}, {app['height_cm']} cm.", app["master"],
             f"Species features: {app['species_features']}.", f"Permanent marks: {'; '.join(app['marks']) or 'none'}.",
             f"Clothing: {v['clothing']}", f"Setting: {v['environment']}", f"Pose: {v['pose']}", f"Expression: {v['expression']}",
             f"Framing: {v['framing']}. {slot['direction']}"
             + (" " + slot["nonhuman_direction"] if entity_class(c) not in PERSON_CLASSES and slot.get("nonhuman_direction") else ""),
             f"Lighting: {v['lighting']}",
             "Must keep: " + "; ".join(v["constraints"]) + "."]
    if slot["requires_primary_reference"]:
        parts.append("Use the approved primary portrait as direct visual input. Preserve facial features, hairstyle, apparent age, species anatomy, build, signature accessories and art style. Preserve wardrobe except documented contextual changes.")
    if v.get("wardrobe_change_reason"):
        parts.append("Intentional wardrobe change: " + v["wardrobe_change_reason"])
    return {"npc_id": c["id"], "variant_id": v["id"], "slot": v["slot"], "canon": v["canon"], "rating": v["rating"],
            "requires_primary_reference": slot["requires_primary_reference"], "primary_variant_id": c["id"] + ".v01" if slot["requires_primary_reference"] else None,
            "revision": c["revision"], "style": c["visuals"]["style"], "priority": slot["priority"],
            "aspect": sty["aspect"][slot["aspect"]], "resolution": sty.get("resolution", {}).get(slot["aspect"]),
            "visual_standard_revision": st["visual_standard_revision"], "prompt": " ".join(p.strip() for p in parts if p.strip()),
            "negative_prompt": ", ".join([*sty["negative"], *v["negative"]]), "status": v["status"], "asset": v["asset"],
            "storage": st["storage"]["provider"], "bucket": st["storage"]["bucket"], "r2_key": r2_key(c, v, st)}


def _visual_digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")).hexdigest()


def primary_reference_identity(c: dict, st: dict) -> dict:
    """Bind an external review record to immutable inputs; not itself an approval."""
    primary = c["visuals"]["variants"][0]
    if primary["slot"] != "master_portrait" or primary["id"] != c["id"] + ".v01":
        raise ValueError("invalid primary portrait")
    return {"npc_id": c["id"], "revision": c["revision"], "variant_id": primary["id"],
            "profile_sha256": digest(c), "style_sha256": _visual_digest(st),
            "bucket": st["storage"]["bucket"], "r2_key": r2_key(c, primary, st)}


def prepare_referenced_job(c: dict, v: dict, st: dict, *, approved_record: dict | None = None,
                           primary_bytes: bytes | None = None) -> tuple[dict, bytes | None]:
    """Prepare, never dispatch. Caller must obtain the record from a trusted independent review ledger.
    A provider adapter must pass returned bytes as a real image input or fail closed.
    This helper does not authorize export, verify reviewer identity, or replace visual QA.
    """
    if v not in c["visuals"]["variants"]:
        raise ValueError("variant is not part of the character profile")
    job = expand(c, v, st)
    expected = primary_reference_identity(c, st)
    if not job["requires_primary_reference"]:
        if approved_record is not None or primary_bytes is not None:
            raise ValueError("primary generation cannot use a derivative or reference input")
        return job, None
    if (not approved_record or approved_record.get("status") != "approved"
            or not approved_record.get("reviewer") or not approved_record.get("author")
            or approved_record["author"] == approved_record["reviewer"] or not approved_record.get("reviewed_at")):
        raise ValueError("independently approved primary portrait required")
    if any(approved_record.get(k) != value for k, value in expected.items()):
        raise ValueError("stale or mismatched primary portrait approval")
    if not isinstance(primary_bytes, bytes) or not primary_bytes:
        raise ValueError("actual primary portrait image bytes required")
    digest = hashlib.sha256(primary_bytes).hexdigest()
    if approved_record.get("image_sha256") != digest:
        raise ValueError("primary portrait bytes do not match approved SHA-256")
    job["primary_reference"] = {**expected, "image_sha256": digest}
    return job, primary_bytes


PREMISE_REGISTRY = ROOT / "registry" / "premises.json"


def premises(threshold: float = PREMISE_THRESHOLD, write: bool = True,
             include_open: bool = False) -> tuple[dict, list[dict]]:
    """NPC-30: the story-premise registry (derived; rewritten here) and the ranked near-duplicate candidates. The
    candidates are a review worklist, never a validate error. The registry file always holds closed units only;
    with include_open the candidate screen also reads open (in-progress) units, so a batch's authors can screen
    their own characters against the library and each other. Returns the closed-unit registry."""
    def strip(cs):
        return {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in cs.items()}
    chars = strip(load_characters())
    reg = premise_registry(chars)
    if write:
        PREMISE_REGISTRY.parent.mkdir(parents=True, exist_ok=True)
        PREMISE_REGISTRY.write_text(dump_registry(reg), encoding="utf-8")
    if include_open:
        chars = strip(load_characters(include_open=True))
        return reg, premise_candidates(premise_registry(chars), chars, threshold)
    return reg, premise_candidates(reg, chars, threshold)


def export(out: Path | None) -> int:
    raise ValueError("Image export disabled pending reviewed contract enforcement, trusted primary-reference pipeline and owner authorization")


# ---------- the roster planner: units of work that never overlap, so production can stop and resume ----------

def _units() -> dict[str, dict]:
    return {p.stem: _json(p) for p in sorted(UNIT_DIR.glob("*.json"))}


def plan(n_units: int, size: int, briefs: Path | None, role: str | None = None) -> list[dict]:
    """The unreviewed roster planner is retired. Units are reserved against reviewed contracts with `reserve`."""
    raise ValueError("legacy roster planner disabled: reserve reviewed units with `reserve` "
                     "(--requests for a batch, linked input for households, spouses and pairs)")


def brief(u: dict, rl: dict) -> str:
    lines = [f"# Unit {u['id']}: section {u['section']}, {rl[u['slots'][0]]['section_title']}", "",
             "Author one complete character per slot. Set `unit` to this unit id in every file.",
             "Exactly eight visual slots: " + ", ".join(VISUAL_SLOTS) + ". Follow AUTHORING.md and VISUAL_PRODUCTION.md.", "", "## Slots (role id: catalog name; suggested people)"]
    lines += [f"- `{r}`: {rl[r]['name']}; suggested: {s}" + (f"; world pack: {', '.join(rl[r]['requires'])}" if rl[r]["requires"] else "")
              + ("; KIN SLOT: make this person a relative or housemate of another character in this unit" if r in u.get("kin", []) else "")
              for r, s in zip(u["slots"], u["species"])]
    lines += ["", "## Overlays to give to whichever of these characters they truly fit (add the role id to that character's roles; skip one that fits nobody)"]
    lines += [f"- `{r}`: {rl[r]['name']}" + (" (a pair: two characters both carry it)" if rl[r]["unit"] == "pairs" else "") for r in u["overlays"]]
    if u.get("role"):
        lines += ["", f"All {len(u['slots']) - len(u.get('kin', []))} main slots are the same sub-category, so make them as unlike each other as real "
                  "holders of one job are: different peoples (use the suggestions), a mix of genders (female, male and where it fits "
                  "nonbinary), ages, body types, classes, temperaments and levels of competence. No two may share a given name."]
    lines += ["", f"Typical setting: {u['settlement']}, {u['region']}. Favour surnames starting with: {', '.join(u['name_initials'])}.",
              "A role name that states a people (Elven, Dwarven, Goblin, ...) overrides the suggested people."]
    return "\n".join(lines) + "\n"


def launch_packet(role: str) -> dict:
    """Read-only launch re-approval handoff: the expansion and launch contracts side by side (NPC-32)."""
    from production_feasibility import role_feasibility
    from production_contracts import LAUNCH_PENDING
    c, e = load_contracts(ROOT)[role], load_contracts(ROOT, scope="expansion")[role]
    side = lambda x: {"quantity": x.quantity, "unit": x.unit,
                      "quotas": [{"id": q.id, "minimum": q.minimum, "maximum": q.maximum} for q in x.quotas],
                      "motif_minimums": list(x.motif_minimums)}
    return {"role": role, "launch_status": c.launch_status, "pending_reason": LAUNCH_PENDING.get(role),
            "launch_digest": c.launch_digest, "expansion_digest": c.source_digest,
            "launch_decision": launch.role_scope(catalog())[role],
            "kept_motifs": {i: c.motifs[i] for i in c.launch_motifs}, "expansion": side(e), "launch": side(c),
            "feasibility": launch.launch_feasibility(c),
            "motif_genders": {i: launch.motif_gender(c.motifs[i]) for i in c.launch_motifs},
            "review_instructions": "Check that the scaled quotas and kept motifs still express the source standard at "
            "launch size (NPC-26 rounding: minimums up, maximums down, achievable). Approve with approve-launch-contract."}


def _launch_gate(contracts, role_ids, approved) -> None:
    from production_contracts import launch_refusal
    held = Counter(r for p in approved.values() for r in p["identity"]["roles"])
    for rid in sorted(role_ids):
        c = contracts[rid]
        refusal = launch_refusal(c, held[rid] // (2 if c.unit == "pairs" else 1))
        if refusal:
            raise ValueError(refusal)


def plan_reviewed(role, unit, candidates_path, size, reserve=False, world_path=None):
    """Use the same world-validated path as multi-occupation units."""
    return plan_reviewed_batch({role: size}, unit, candidates_path, reserve, world_path)


_ID = re.compile(r"(?<![a-z0-9-])(npc-[a-z0-9-]+)(?![a-z0-9-])")
_ROLE = re.compile(r"(?<![a-z0-9-])(s\d\d-[a-z0-9-]+)(?![a-z0-9-])")


def _scoped(errors: list[str], ids: set[str], role_ids: set[str]) -> list[str]:
    """Findings that concern this unit: they name one of its identities or roles, a category those roles belong to,
    or nothing specific at all. An unrelated draft elsewhere in NPC/ never blocks another unit."""
    sections = None
    out = []
    for e in errors:
        named, named_roles = set(_ID.findall(e)), set(_ROLE.findall(e))
        m = re.search(r"category source revision: (\d+)$", e)
        if named or named_roles:
            if named & ids or named_roles & role_ids:
                out.append(e)
        elif m:
            if sections is None:
                rl = roles()
                sections = {rl[r]["section"] for r in role_ids if r in rl}
            if int(m.group(1)) in sections:
                out.append(e)
        else:
            out.append(e)
    return out


def _unit_scope(unit: str, contracts, world_path, candidate_profiles, scope_roles):
    """Shared pre-checks for batch and linked units; returns (species, features, world_id, policy hash, reviews,
    approved, existing)."""
    if world_path is None:
        raise ValueError("reviewed world policy required")
    if not re.fullmatch(r"u[0-9]{5,}", unit):
        raise ValueError("invalid unit ID")
    species = library_species(load_world_policy(REPO, world_path)[0])
    world_id, phash = _json(world_path)["world_id"], policy_sha256(world_path)
    features = library_features(REPO)          # library content: gated roles reservable, flagged undeployable
    validate_world_profiles(candidate_profiles, contracts, species, features)
    if any(_json(p).get("status") == "open" for p in UNIT_DIR.glob("*.json")):
        raise ValueError("legacy open units require reconciliation")
    if (UNIT_DIR / (unit + ".json")).exists():
        raise ValueError("unit ID already exists")
    existing = load_characters(True)
    ids = {cid for cid, p in existing.items() if set(p.get("identity", {}).get("roles", ())) & scope_roles}
    errors, _ = validate()
    errors = _scoped(errors, ids | {p["id"] for p in candidate_profiles}, scope_roles)
    if errors:
        raise ValueError("existing library validation failed: " + "; ".join(errors[:5]))
    reviews = read_reviews(ROOT)
    closed = load_characters()
    in_scope = {cid: p for cid, p in closed.items() if set(p.get("identity", {}).get("roles", ())) & scope_roles}
    approved = approved_profiles(closed, reviews, contracts, species)
    if set(in_scope) - set(approved):
        raise ValueError("closed library contains unapproved profiles for these roles: " + ", ".join(sorted(set(in_scope) - set(approved))[:5]))
    return species, features, world_id, phash, reviews, approved, existing


def _store(reserve: bool):
    """The real ledger for a reservation, or a disposable in-memory copy for a preview."""
    db = reservation_path()
    if reserve:
        db.parent.mkdir(parents=True, exist_ok=True)
        return ReservationStore(db)
    store = ReservationStore(":memory:")
    if db.exists():
        with closing(sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)) as con:
            con.backup(store.db)
    return store


def _binder(unit, world_id, phash, kind):
    def bind(store):
        ledger.bind(store, unit, world_id, phash, kind)
        ledger.check_bindings(store, world_id, phash)
    return bind


def plan_reviewed_batch(requests, unit, candidates_path, reserve=False, world_path=None):
    """Preview, or with reserve=True write, a world-bound batch of reviewed primary occupations in one transaction."""
    if world_path is None:
        raise ValueError("reviewed world policy required")
    if (not isinstance(requests, dict) or not requests
            or any(not isinstance(rid, str) or type(n) is not int or n < 1 for rid, n in requests.items())
            or sum(requests.values()) > 80):
        raise ValueError("invalid batch requests")
    contracts = load_contracts(ROOT)
    for rid in requests:
        c = contracts.get(rid)
        if not c or not c.reviewed or c.kind != "occupational" or c.unit != "people":
            raise ValueError("role is not approved for individual batch planning: " + rid)
    _launch_gate(contracts, set(requests), {})       # deferred or awaiting launch re-approval: refuse early
    candidates = _json(candidates_path)
    if not isinstance(candidates, list):
        raise ValueError("candidates must be a JSON array")
    species, features, world_id, phash, reviews, approved, existing = _unit_scope(
        unit, contracts, world_path, candidates, set(requests))
    _launch_gate(contracts, set(requests), approved)
    validate_world_profiles([p for p in existing.values() if set(p.get("identity", {}).get("roles", ())) & set(requests)],
                            contracts, species, features)
    readable = [p for p in existing.values() if "full_name" in p.get("identity", {})]
    names = {normalize(p["identity"]["full_name"]) for p in readable}
    preferred = {(p["identity"]["roles"][0], normalize(p["identity"]["preferred_name"])) for p in readable}
    available = [p for p in candidates if p["id"] not in existing
                 and normalize(p["identity"]["full_name"]) not in names
                 and (p["identity"]["roles"][0], normalize(p["identity"]["preferred_name"])) not in preferred]
    _, _, enabled = library_world(world_path)
    store = _store(reserve)
    try:
        ledger.init(store)
        ledger.check_bindings(store, world_id, phash)
        rows = transactional_plan_batch(store, unit, requests, contracts, approved, reviews, available, species,
                                        before_commit=_binder(unit, world_id, phash, "batch"))
    finally:
        store.close()
    by_id = {p["id"]: p for p in available}
    return [{**r, "deployable": deployable(by_id[r["identity"]], contracts, species, enabled)} for r in rows]


def plan_linked_preview(unit, candidates_path, world_path, reserve=False):
    """Preview, or with reserve=True write, an explicit linked unit (household, spouses, pairs) atomically."""
    if not re.fullmatch(r"u[0-9]{5,}", unit):
        raise ValueError("invalid unit ID")
    contracts = load_contracts(ROOT)
    if (UNIT_DIR / (unit + ".json")).exists():
        raise ValueError("unit ID already exists")
    if any(_json(p).get("status") == "open" for p in UNIT_DIR.glob("*.json")):
        raise ValueError("legacy open units require reconciliation")
    data = _json(candidates_path)
    if not isinstance(data, dict) or set(data) != {"profiles", "obligations", "pairs"}:
        raise ValueError("linked input must contain profiles, obligations and pairs")
    profiles = data["profiles"]
    if (not isinstance(profiles, dict) or not 1 <= len(profiles) <= 80
            or not isinstance(data["obligations"], dict) or not isinstance(data["pairs"], list)):
        raise ValueError("invalid linked input")
    scope = {r for p in profiles.values() for r in p["identity"]["roles"]}
    for p in profiles.values():
        if any(r not in contracts or not contracts[r].reviewed for r in p["identity"]["roles"]):
            raise ValueError("unreviewed or unknown role: " + p["id"])
    _launch_gate(contracts, scope, {})
    species, features, world_id, phash, reviews, approved, existing = _unit_scope(
        unit, contracts, world_path, list(profiles.values()), scope)
    _launch_gate(contracts, scope, approved)
    readable = [p for p in existing.values() if "full_name" in p.get("identity", {})]
    names = {normalize(p["identity"]["full_name"]) for p in readable}
    preferred = {(p["identity"]["roles"][0], normalize(p["identity"]["preferred_name"])) for p in readable}
    for cid, p in profiles.items():
        i = p["identity"]
        if (cid in existing or normalize(i["full_name"]) in names
                or (i["roles"][0], normalize(i["preferred_name"])) in preferred):
            raise ValueError("candidate collides with existing profile: " + cid)
    pair_reviews = [_json(p) for p in sorted((ROOT / "reviews" / "pairs").glob("*.json"))]
    _, _, enabled = library_world(world_path)
    store = _store(reserve)
    try:
        ledger.init(store)
        ledger.check_bindings(store, world_id, phash)
        snap = reserve_linked(store, unit, profiles, data["obligations"], data["pairs"], contracts, approved,
                              reviews, pair_reviews, species, features,
                              before_commit=_binder(unit, world_id, phash, "linked"))
    finally:
        store.close()
    return {**snap, "deployable": {cid: deployable(p, contracts, species, enabled) for cid, p in profiles.items()}}


def reserve_unit(unit, candidates_path, world_path=None, requests=None):
    """The production entry point: a batch when `requests` maps roles to counts, otherwise a linked unit."""
    world_path = world_path or world_policy_path()
    if requests is not None:
        return plan_reviewed_batch(requests, unit, candidates_path, True, world_path)
    return plan_linked_preview(unit, candidates_path, world_path, True)


def _mentions(errors: list[str], cid: str) -> list[str]:
    return [e for e in errors if cid in _ID.findall(e)]


RELATION_FINDING = re.compile(r"household|relationship|family|inverse|spouse|partner|guardian|parent|likeness|pair", re.I)


def stage_checks(p: dict, errors: list[str], reviews, contracts, species, st, closed: bool) -> list[str]:
    """NPC-02 staged completion for one identity, from live checks; authoring finishes without images."""
    cid, vis = p["id"], p["visuals"]["variants"]
    mine = _mentions(errors, cid)
    findings = visual_findings(p, st)
    checks = {
        "profile_complete": p.get("status") == "complete" and not any(": schema " in e or "not valid JSON" in e for e in mine),
        "household_relationships_complete": not any(RELATION_FINDING.search(e) for e in mine),
        "mechanical_validation_passed": not mine,
        "character_review_passed": cid in approved_profiles({cid: p}, reviews, contracts, species),
        "image_prompts_complete": [v["slot"] for v in vis] == list(VISUAL_SLOTS),
        "primary_portrait_approved": bool(vis) and vis[0]["status"] == "approved" and not any(f.startswith(vis[0]["id"]) for f in findings),
        "derivatives_approved": bool(vis) and all(v["status"] == "approved" for v in vis) and not findings,
    }
    checks["production_ready"] = closed and all(checks.values())
    return ledger.reached_stages(checks)


def close_units(units, world_path=None, closed_by="npc_library close"):
    """Close finished units: every identity validates, is independently approved and exactly matches its reservation
    (verify_unit_rows, or close_linked for linked units); then the ledger marks the unit closed with its stages."""
    world_path = world_path or world_policy_path()
    world_id, phash, _ = library_world(world_path)
    if not world_id:
        raise ValueError("reviewed world policy required (approve-world)")
    species = library_species(load_world_policy(REPO, world_path)[0])
    features = library_features(REPO)
    db = reservation_path()
    if not db.exists():
        raise ValueError("no reservation ledger")
    contracts, reviews = load_contracts(ROOT), read_reviews(ROOT)
    pair_reviews = [_json(p) for p in sorted((ROOT / "reviews" / "pairs").glob("*.json"))]
    everyone = {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in load_characters(True).items()}
    errors, _ = validate(include_open=True)
    st = style()
    store = ReservationStore(db)
    try:
        for unit in units:
            b = ledger.binding(store, unit)
            if (b["world_id"], b["policy_sha256"]) != (world_id, phash):
                raise ValueError("unit bound to another world or a stale world policy: " + unit)
            profiles = {cid: c for cid, c in everyone.items() if c.get("unit") == unit}
            if not profiles:
                raise ValueError(f"unit {unit}: no characters found")
            mine = _scoped(errors, set(profiles), set())
            mine = [e for e in mine if set(_ID.findall(e)) & set(profiles)]
            if mine:
                raise ValueError(f"unit {unit} does not validate: " + "; ".join(mine[:5]))
            validate_world_profiles(profiles.values(), contracts, species, features)
            stages = {cid: stage_checks(p, errors, reviews, contracts, species, st, True) for cid, p in profiles.items()}
            hook = lambda s, unit=unit, stages=stages: ledger.mark_closed(s, unit, closed_by, stages)
            if b["kind"] == "linked":
                unit_pairs = [r for r in pair_reviews if set(r.get("members", ())) <= set(profiles)]
                close_linked(store, unit, profiles, reviews, unit_pairs, contracts, species, features, before_commit=hook)
                continue
            rows = ledger.unit_rows(store, unit)
            if not rows or any(r["status"] != "open" for r in rows):
                raise ValueError("unit is not open: " + unit)
            verify_unit_rows(rows, profiles, reviews, contracts, species)
            store.db.execute("BEGIN IMMEDIATE")
            try:
                if store.db.execute("SELECT COUNT(*) FROM reservations WHERE unit=? AND status='open'", (unit,)).fetchone()[0] != len(rows):
                    raise ValueError("unit changed while closing: " + unit)
                store.db.execute("UPDATE reservations SET status='done' WHERE unit=? AND status='open'", (unit,))
                hook(store)
                store.db.execute("COMMIT")
            except BaseException:
                store.db.execute("ROLLBACK")
                raise
    finally:
        store.close()


def close_reviewed(unit, world_path=None):
    close_units([unit], world_path)


def _review_body(path: Path) -> dict:
    body = _json(path)
    if not isinstance(body, dict):
        raise ValueError("review input must be a JSON object")
    return body


def write_character_review(cid, author, reviewer, body):
    chars = load_characters(True)
    if cid not in chars:
        raise ValueError("unknown character: " + cid)
    profile = {k: v for k, v in chars[cid].items() if not k.startswith("_")}
    errors, _ = validate(include_open=True)
    mine = _mentions(errors, cid)
    if mine:
        raise ValueError("character does not validate: " + "; ".join(mine[:5]))
    contracts, sp = load_contracts(ROOT), maturity_rules()

    def approve(p, record):
        if cid not in approved_profiles({cid: p}, {cid: record}, contracts, sp):
            reasons = individual_errors(p, contracts, sp) or [
                "role_evidence needs, per role, status approved, occupational_or_overlay_evidence, "
                "source_standard_evidence and motif_indices; open attractive adults need the availability evidence"]
            raise ValueError("record would not approve the profile: " + "; ".join(reasons))
    return records.character_record(ROOT, profile, contracts, sp, author, reviewer, body, approve)


def write_pair_review(role, members, author, reviewer, body):
    chars = {cid: {k: v for k, v in c.items() if not k.startswith("_")} for cid, c in load_characters(True).items()}
    if any(m not in chars for m in members) or len(set(members)) != 2:
        raise ValueError("two distinct library characters required")
    return records.pair_record(ROOT, role, members, chars, read_reviews(ROOT), load_contracts(ROOT), maturity_rules(),
                               author, reviewer, body)


def write_image_review(variant_id, image: Path, status, author, reviewer):
    cid = variant_id.rsplit(".", 1)[0]
    chars = load_characters(True)
    if cid not in chars:
        raise ValueError("unknown character: " + cid)
    c = {k: v for k, v in chars[cid].items() if not k.startswith("_")}
    st = style()
    v = next((v for v in c["visuals"]["variants"] if v["id"] == variant_id), None)
    if v is None:
        raise ValueError("unknown variant: " + variant_id)
    return records.image_record(ROOT, c, variant_id, Path(image).read_bytes(), status, author, reviewer, st,
                                primary_reference_identity(c, st), r2_key(c, v, st))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    v = sub.add_parser("validate")
    v.add_argument("--unit", help="show only the findings that name a character of this unit")
    sub.add_parser("manifest")
    pm = sub.add_parser("premises", help="rewrite registry/premises.json and screen story premises for near-duplicates (NPC-30)")
    pm.add_argument("--candidates", type=Path, help="write the ranked candidate pairs here (default: print a summary)")
    pm.add_argument("--threshold", type=float, default=PREMISE_THRESHOLD)
    pm.add_argument("--include-open", action="store_true",
                    help="also screen open (in-progress) units; registry/premises.json still holds closed units only")
    sub.add_parser("coverage-details", help="print live approved coverage with motif and quota deficits")
    sub.add_parser("romance-audit", help="report adult relationship availability and completed cohort deficits")
    sub.add_parser("contract-status", help="report executable rule coverage and independent review backlog")
    sub.add_parser("world-capabilities", help="validate canonical prerequisite registry and report statuses")
    rp = sub.add_parser("contract-review-packet", help="print one source-linked draft for an independent reviewer")
    rp.add_argument("--role", required=True)
    rp.add_argument("--launch", action="store_true", help="print the launch contract beside its expansion contract (NPC-32)")
    al = sub.add_parser("apply-launch-scope", help="validate a launch map and write launch_qty, decisions and launch_motifs (NPC-32)")
    al.add_argument("--map", required=True, type=Path, help="JSON {role: {launch_qty, decision, into, launch_motifs, reason}}")
    al.add_argument("--dry-run", action="store_true", help="validate and summarize without writing")
    la = sub.add_parser("approve-launch-contract", help="record independent approvals of launch-scale contracts (NPC-32)")
    la.add_argument("--role", nargs="+", help="roles to approve with one --evidence sentence")
    la.add_argument("--evidence", help="the reviewer's finding on the scaled quotas and kept motifs")
    la.add_argument("--record", type=Path, help="JSON object {role: evidence} for a batch")
    la.add_argument("--author", required=True)
    la.add_argument("--reviewer", required=True)
    lk = sub.add_parser("lock-contracts", help="check contracts/lock.json (with --write, rewrite it once every role is approved)")
    lk.add_argument("--write", action="store_true")
    sub.add_parser("relocate")
    cl = sub.add_parser("close", help="close finished units: validate, verify against the reservation, mark closed")
    cl.add_argument("--unit", nargs="+", required=True)
    cl.add_argument("--world", type=Path, help="world policy (default reviews/world_policy.json)")
    cl.add_argument("--by", default="npc_library close", help="who closes the units")
    rs = sub.add_parser("reserve", help="reserve a world-bound unit: a batch (--requests) or a linked household/pair unit")
    rs.add_argument("--unit", required=True)
    rs.add_argument("--candidates", required=True, type=Path)
    rs.add_argument("--requests", type=Path, help="JSON object mapping primary role IDs to counts (batch)")
    rs.add_argument("--world", type=Path, help="world policy (default reviews/world_policy.json)")
    ac = sub.add_parser("approve-contract", help="write an independently reviewed role contract approval")
    ac.add_argument("--role", required=True)
    rc = sub.add_parser("review-character", help="write an independent character review record")
    rc.add_argument("--id", required=True)
    rq = sub.add_parser("review-pair", help="write an independent pair review record")
    rq.add_argument("--role", required=True)
    rq.add_argument("--members", nargs=2, required=True)
    for x in (ac, rc, rq):
        x.add_argument("--author", required=True)
        x.add_argument("--reviewer", required=True)
        x.add_argument("--record", required=True, type=Path, help="JSON review body: evidence and findings, no hashes")
    aw = sub.add_parser("approve-world", help="write the reviewed library world policy (all canonical species, no optional feature)")
    aw.add_argument("--world-id", required=True)
    aw.add_argument("--author", required=True)
    aw.add_argument("--reviewer", required=True)
    aw.add_argument("--evidence", required=True)
    aw.add_argument("--species", nargs="+")
    aw.add_argument("--out", type=Path)
    ri = sub.add_parser("review-image", help="record a generated image's sha256 and its visual review")
    ri.add_argument("--variant", required=True)
    ri.add_argument("--image", required=True, type=Path)
    ri.add_argument("--status", required=True, choices=records.IMAGE_STATUSES)
    ri.add_argument("--author", required=True)
    ri.add_argument("--reviewer", required=True)
    sg = sub.add_parser("stages", help="print (and with --record store) each identity's completion stages")
    sg.add_argument("--unit", required=True)
    sg.add_argument("--record", action="store_true")
    ba = sub.add_parser("bind-availability", help="bind each reserved identity's relationship status from its batch plan")
    ba.add_argument("--plan", type=Path, required=True)
    rn = sub.add_parser("rename-reservation", help="rename a reserved identity of an open unit in the ledger")
    rn.add_argument("--unit", required=True)
    rn.add_argument("--old", required=True)
    rn.add_argument("--new", required=True)
    rn.add_argument("--name", required=True, help="new full name")
    rn.add_argument("--preferred", help="new preferred name (default: the profile's, else the given name)")
    rn.add_argument("--by", default="npc_library rename-reservation", help="who renames")
    cm = sub.add_parser("change-reservation-motif", help="move a reserved identity of an open unit to another motif of its role")
    cm.add_argument("--unit", required=True)
    cm.add_argument("--id", required=True)
    cm.add_argument("--motif", required=True, type=int, help="0-based index into the role contract's motifs")
    cm.add_argument("--reason", required=True, help="the ruling, in a sentence")
    cm.add_argument("--by", default="npc_library change-reservation-motif", help="who changes it")
    ro = sub.add_parser("roster")
    ro.add_argument("--role", required=True, help="list who already holds this primary role")
    e = sub.add_parser("export")
    e.add_argument("--out", type=Path)
    p = sub.add_parser("plan")
    p.add_argument("--units", type=int, default=10)
    p.add_argument("--size", type=int, default=8)
    p.add_argument("--briefs", type=Path)
    p.add_argument("--role", help="fill this one catalogue role (sub-category) until its quantity is met")
    pr = sub.add_parser("plan-reviewed", help="preview or reserve a reviewed single-role pilot")
    pr.add_argument("--role", required=True)
    pr.add_argument("--unit", required=True)
    pr.add_argument("--candidates", required=True, type=Path)
    pr.add_argument("--size", type=int, default=8)
    pr.add_argument("--world", required=True, type=Path)
    pr.add_argument("--reserve", action="store_true", help="write the world-bound reservation")
    pb = sub.add_parser("plan-reviewed-batch", help="preview or reserve an exact reviewed multi-occupation unit")
    pb.add_argument("--requests", required=True, type=Path, help="JSON object mapping primary role IDs to counts")
    pb.add_argument("--unit", required=True)
    pb.add_argument("--candidates", required=True, type=Path)
    pb.add_argument("--world", required=True, type=Path)
    pb.add_argument("--reserve", action="store_true", help="write the world-bound reservation")
    lp = sub.add_parser("plan-linked", help="preview (or --reserve) an explicit linked unit")
    lp.add_argument("--unit", required=True)
    lp.add_argument("--candidates", required=True, type=Path)
    lp.add_argument("--world", required=True, type=Path)
    lp.add_argument("--reserve", action="store_true", help="write the world-bound reservation")
    cr = sub.add_parser("close-reviewed")
    cr.add_argument("--unit", required=True)
    cr.add_argument("--world", type=Path)
    a = ap.parse_args(argv)
    sys.path.insert(0, str(REPO))
    if a.cmd in WRITE_COMMANDS:
        try:
            return _dispatch(a)
        except (ValueError, OSError, KeyError) as exc:
            print(f"ERROR: {a.cmd}: {exc}", file=sys.stderr)
            return 1
    return _dispatch(a)


WRITE_COMMANDS = {"apply-launch-scope", "approve-launch-contract", "lock-contracts", "bind-availability", "rename-reservation", "change-reservation-motif", "close", "close-reviewed", "reserve", "approve-contract", "review-character", "review-pair",
                  "approve-world", "review-image", "stages"}


def _dispatch(a) -> int:
    if a.cmd == "validate":
        errors, warnings = validate(include_open=bool(a.unit))
        if a.unit:
            try:
                mine = [cid for cid, c in load_characters(True).items() if c.get("unit") == a.unit]
            except (ValueError, OSError, TypeError) as exc:
                mine = []
                errors.append(f"unit load failed: {exc}")
            # Never hide global contract, path, duplicate, or load failures in a unit check.
            if not mine:
                errors.append(f"unit {a.unit}: no characters found")
            print(f"unit {a.unit}: {len(mine)} characters")
        for w in warnings:
            print("warning:", w)
        for x in errors:
            print("ERROR:", x)
        print(f"{len(errors)} errors, {len(warnings)} warnings")
        return 1 if errors else 0
    if a.cmd == "bind-availability":
        print(f"{bind_availability(a.plan)} availability bindings added")
        return 0
    if a.cmd == "rename-reservation":
        for w in rename_reservation(a.unit, a.old, a.new, a.name, a.preferred, a.by):
            print("warning:", w)
        print(f"{a.unit}: {a.old} -> {a.new} ({a.name})")
        return 0
    if a.cmd == "change-reservation-motif":
        old, label = change_reservation_motif(a.unit, a.id, a.motif, a.reason, a.by)
        print(f"{a.unit}: {a.id} motif {old} -> {a.motif} ({label})")
        return 0
    if a.cmd == "contract-review-packet" and a.launch:
        print(json.dumps(launch_packet(a.role), indent=2, ensure_ascii=False))
    elif a.cmd == "contract-review-packet":
        print(json.dumps(review_packet(ROOT, a.role), indent=2, ensure_ascii=False))
    elif a.cmd == "apply-launch-scope":
        print(json.dumps(apply_launch_scope(a.map, a.dry_run), indent=2))
        if not a.dry_run:
            print("written: role_catalog.json, coverage.json, manifest.json, contracts/expansion/compiled.json, "
                  "launch target lines; changed launch contracts need approve-launch-contract, then lock-contracts --write")
    elif a.cmd == "approve-launch-contract":
        if a.record:
            items = _json(a.record)
        elif a.role and a.evidence:
            items = {r: a.evidence for r in a.role}
        else:
            raise ValueError("give --role ... --evidence TEXT, or --record FILE")
        done = approve_launch_contracts(items, a.author, a.reviewer)
        print(f"{len(done)} launch contracts approved; run lock-contracts --write when every role is approved")
    elif a.cmd == "lock-contracts":
        findings = lock_contracts(a.write)
        for f in findings[:50]:
            print("ERROR:", f)
        print("lock written" if a.write else f"{len(findings)} lock findings")
        return 1 if findings else 0
    elif a.cmd == "world-capabilities":
        entries, revision = load_capability_registry(REPO)
        print(json.dumps({"sha256": revision, "features": entries}, indent=2))
    elif a.cmd == "contract-status":
        from production_contracts import STALE, LAUNCH_PENDING
        contracts = load_contracts(ROOT)
        status = conversion_status(contracts)
        cat = catalog()
        lock_path = ROOT / launch.LOCK
        lock_diff = launch.lock_findings(ROOT, contracts, launch.load_approvals(ROOT), _json(lock_path)) if lock_path.exists() else ["no lock"]
        consistency = launch_consistency(contracts, with_holders=False)
        states = Counter(c.launch_status for c in contracts.values())
        print(json.dumps({**status, "stale_approvals": dict(STALE), "launch": {
            "scope_applied": launch.applied(cat), "launch_slots": status["coverage_slots"],
            "expansion_slots": status["expansion_slots"], "status": dict(sorted(states.items())),
            "needs_reapproval": {r: m for r, m in sorted(LAUNCH_PENDING.items()) if contracts[r].launch_status != "deferred"},
            "deferred": sorted(r for r, c in contracts.items() if c.launch_status == "deferred"),
            "lock_mismatches": len(lock_diff), "consistency_errors": consistency,
            "infeasible": {r: f["reason"] for r, c in sorted(contracts.items()) if c.quantity and c.launch_status != "identical"
                           and not (f := launch.launch_feasibility(c))["feasible"]}}}, indent=2))
        return 1 if consistency else 0
    elif a.cmd == "coverage-details":
        errors, _ = validate()
        if errors:
            raise ValueError("coverage blocked by validation: " + "; ".join(errors[:5]))
        print(json.dumps(coverage(load_characters()), indent=2, ensure_ascii=False))
    elif a.cmd == "romance-audit":
        chars, sp, rl, reviews = load_characters(), maturity_rules(), roles(), read_reviews(ROOT)
        approved = approved_profiles(chars, reviews, load_contracts(ROOT), sp)
        findings = cohort_findings(chars, sp, rl, {cid: reviews[cid] for cid in approved})
        print(json.dumps({"authored": availability_report(chars, sp),
                          "independently_approved": availability_report(approved, sp),
                          "completed_cohort_deficits": findings}, indent=2))
        return int(bool(findings))
    elif a.cmd == "premises":
        reg, cands = premises(a.threshold, include_open=a.include_open)
        open_cands = [c for c in cands if not c["exempt"]]
        screened = len(load_characters(include_open=True)) if a.include_open else len(reg["characters"])
        if a.candidates:
            _dump(a.candidates, {"threshold": a.threshold, "characters": screened, "include_open": a.include_open,
                                 "registry_characters": len(reg["characters"]),
                                 "candidates": len(open_cands), "exempt": len(cands) - len(open_cands), "pairs": cands})
        for c in open_cands[:20]:
            print(f"warning: premise candidate {c['pair'][0]} / {c['pair'][1]} score {c['score']} "
                  f"({', '.join(f for f in c['matching'])})")
        print(f"{screened} characters screened{' (open units included)' if a.include_open else ''}, "
              f"{len(reg['characters'])} in the registry, {len(open_cands)} premise candidates for review, "
              f"{len(cands) - len(open_cands)} exempt (shared event or relationship)")
    elif a.cmd == "manifest":
        man, cov = manifest()
        print(f"{man['characters']} characters, {man['image_specs']} image specs, launch coverage {cov['filled']}/{cov['slots']} "
              f"({cov['percent']}%), expansion {cov['expansion']['filled']}/{cov['expansion']['slots']}")
    elif a.cmd == "close":
        close_units(a.unit, a.world, a.by)
        print(f"{', '.join(a.unit)}: closed")
    elif a.cmd == "reserve":
        out = reserve_unit(a.unit, a.candidates, a.world, _json(a.requests) if a.requests else None)
        print(json.dumps(out, indent=2))
    elif a.cmd == "approve-contract":
        path, _ = records.contract_record(ROOT, a.role, a.author, a.reviewer, _review_body(a.record))
        print(path.relative_to(ROOT))
    elif a.cmd == "review-character":
        path, _ = write_character_review(a.id, a.author, a.reviewer, _review_body(a.record))
        print(path.relative_to(ROOT))
    elif a.cmd == "review-pair":
        path, _ = write_pair_review(a.role, a.members, a.author, a.reviewer, _review_body(a.record))
        print(path.relative_to(ROOT))
    elif a.cmd == "approve-world":
        path, _ = records.world_record(REPO, a.out or world_policy_path(), a.world_id, a.author, a.reviewer, a.evidence, a.species)
        print(path)
    elif a.cmd == "review-image":
        path, _ = write_image_review(a.variant, a.image, a.status, a.author, a.reviewer)
        print(path.relative_to(ROOT))
    elif a.cmd == "stages":
        errors, _ = validate(include_open=True)
        contracts, reviews, sp, st = load_contracts(ROOT), read_reviews(ROOT), maturity_rules(), style()
        closed_ids = ledger.closed_ledger(reservation_path())
        out = {cid: stage_checks({k: v for k, v in c.items() if not k.startswith("_")}, errors, reviews, contracts, sp, st, cid in closed_ids)
               for cid, c in load_characters(True).items() if c.get("unit") == a.unit}
        if a.record and out:
            store = ReservationStore(reservation_path())
            try:
                ledger.record_stages(store, out)
            finally:
                store.close()
        print(json.dumps(out, indent=2))
    elif a.cmd == "roster":
        for c in load_characters(True).values():
            i = c.get("identity", {})
            if i.get("roles", [None])[0] == a.role:
                print(f"{i['full_name']} | {i['species']} {i['gender']} {i['age']} | {c['rating']} | "
                      f"{c['appearance'].get('hair', {}).get('color', '-')} hair, {c['appearance'].get('eyes', {}).get('color', '-')} eyes | "
                      f"{c['personality'].get('public_face', c.get('nature', {}).get('behaviour', ''))[:110]}")
    elif a.cmd == "relocate":
        print(f"{relocate()} files moved")
    elif a.cmd == "export":
        print(f"{export(a.out)} image jobs", file=sys.stderr)
    elif a.cmd == "plan-reviewed":
        print(json.dumps(plan_reviewed(a.role, a.unit, a.candidates, a.size, a.reserve, a.world), indent=2))
    elif a.cmd == "plan-reviewed-batch":
        print(json.dumps(plan_reviewed_batch(_json(a.requests), a.unit, a.candidates, a.reserve, a.world), indent=2))
    elif a.cmd == "plan-linked":
        print(json.dumps(plan_linked_preview(a.unit, a.candidates, a.world, a.reserve), indent=2))
    elif a.cmd == "close-reviewed":
        close_reviewed(a.unit, a.world)
        print(f"{a.unit}: closed")
    elif a.cmd == "plan":
        for u in plan(a.units, a.size, a.briefs, a.role):
            print(u["id"], "section", u["section"], u.get("role") or "", len(u["slots"]), "slots")
    return 0


if __name__ == "__main__":
    sys.exit(main())
