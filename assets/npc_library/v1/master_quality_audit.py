"""Read-only master NPC preflight. Does not authorize generation or export."""
from __future__ import annotations
import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from production_entities import age_floor, maturity_rules  # noqa: E402

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parents[2]
# Owner allocation NPC-10 (style.json visual_standard_revision 4).
PERSON_CLASSES = {"humanoid", "nonhuman_intelligent", "intelligent_monster", "shapeshifter", "divine"}  # production_entities.PERSON_CLASSES
SLOTS = ["master_portrait", "occupation", "daily_life", "personal_hobby", "emotional", "social_environmental",
         "alternative_appearance", "signature_scene"]
LIFE_SLOTS = {"occupation", "daily_life", "personal_hobby", "social_environmental", "signature_scene"}
ROLE_RE = re.compile(r"\bs\d{2}-[a-z0-9-]+\b")
PLACEHOLDER = re.compile(r"\b(?:todo|tbd|fixme|placeholder|lorem ipsum)\b", re.I)

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def normalized(value):
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())

def slug(value):
    # Match the existing library convention; normalized collisions are checked separately.
    return re.sub(r"[^a-z0-9]+", "-", value.lower().replace("'", "")).strip("-")

def is_minor(identity, appearance, species):
    adult = species.get(identity["species"], {}).get("lifespan", {}).get("adult_at")
    if adult is None:
        return True
    return (identity["age"] < max(age_floor({"identity": identity}), adult) or appearance["apparent_age"] < 18
            or identity["life_stage"] in ("child", "adolescent"))

def audit(root=ROOT, repo=REPO):
    errors, warnings = [], []
    def error(msg):
        errors.append(msg)
    catalog = read(root / "role_catalog.json")
    coverage = read(root / "coverage.json")
    species = read(repo / "rules" / "species.json")["species"]
    maturity = maturity_rules(species, root)
    namespec = read(root / "naming_standards.json")
    if set(namespec["species"]) != set(species):
        error("Naming species keys differ from canonical species.")
    for sid, definition in species.items():
        row = namespec["species"].get(sid, {})
        if row.get("canonical_naming") != definition["naming"]:
            error(f"{sid}: naming source drift")
        if not all(row.get(k) for k in ("phonetics", "structure", "full_name_examples", "notes")):
            error(f"{sid}: incomplete naming guidance")
    if set(namespec["beastkin_kindreds"]) != set(species["beastkin"]["kindreds"]):
        error("Beastkin kindred guidance differs from canonical definitions.")
    style = read(root / "style.json")
    if [s["id"] for s in style["slots"]] != SLOTS or style.get("visual_standard_revision") != 4:
        error("Canonical visual slot registry mismatch")
    roles, sections = {}, {}
    cov = {s["number"]: s for s in coverage["sections"]}
    if len(cov) != len(coverage["sections"]):
        error("Duplicate coverage section")
    total = launch_total = 0
    for sec in catalog["sections"]:
        num = sec["number"]
        if num in sections:
            error(f"Duplicate section {num}")
        sections[num] = sec
        qty = sum(r["qty"] for r in sec["roles"])
        launch = sum(r.get("launch_qty", r["qty"]) for r in sec["roles"])   # NPC-32 launch tier
        total += qty
        launch_total += launch
        cs = cov.get(num, {})
        if cs.get("expansion_qty") != qty or cs.get("launch_qty") != launch:
            error(f"Section {num}: coverage subtotal mismatch")
        cr = cs.get("roles", [])
        if len(cr) != len(sec["roles"]):
            error(f"Section {num}: coverage role count mismatch")
        for i, r in enumerate(sec["roles"]):
            rid = r["id"]
            if rid in roles:
                error(f"Duplicate role {rid}")
            roles[rid] = (sec, r)
            if r["unit"] not in ("people", "pairs") or type(r["qty"]) is not int or r["qty"] < 1:
                error(f"{rid}: invalid unit or quantity")
            if i >= len(cr) or any(cr[i].get(k) != r[k] for k in ("id", "unit")) or cr[i].get("expansion_qty") != r["qty"] \
                    or cr[i].get("launch_qty") != r.get("launch_qty", r["qty"]):
                error(f"{rid}: coverage mismatch")
    if (set(sections) != set(cov) or launch_total != coverage["slots"]
            or total != coverage.get("expansion", {}).get("slots")):
        error("Global catalogue/coverage mismatch")
    docs = defaultdict(list)
    for path in sorted((root / "trope_standards").glob("*.md")):
        # A supplement may coexist; main category document must contain a row for every role.
        m = re.match(r"(\d{2})-", path.name)
        if m:
            docs[int(m.group(1))].append(path)
    for num, sec in sections.items():
        files = [p for p in docs[num] if "supplement" not in p.name]
        if len(files) != 1:
            error(f"Section {num}: expected one main standard, found {len(files)}")
            continue
        rows = defaultdict(list)
        for line in files[0].read_text(encoding="utf-8").splitlines():
            if not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip("|").split("|")]
            if not cells:
                continue
            ids = ROLE_RE.findall(cells[0])
            if len(ids) == 1:
                rows[ids[0]].append(cells)
        for r in sec["roles"]:
            rr = rows.get(r["id"], [])
            if len(rr) != 1:
                error(f"{r['id']}: standard row missing or duplicated in {files[0].name}")
            # Most category tables use baseline then revised; legacy table formats
            # are deliberately sent for human reconciliation, not guessed.
            elif len(rr[0]) >= 3 and rr[0][1].isdigit() and rr[0][2].isdigit():
                if int(rr[0][2]) != r["qty"]:
                    error(f"{r['id']}: revised standard quantity differs from catalogue")
            else:
                warnings.append(f"{r['id']}: verify legacy standard quantity layout manually")
        for rid in set(rows) - {r["id"] for r in sec["roles"]}:
            error(f"{files[0].name}: unexpected role {rid}")
    seen_ids, seen_names, seen_given = {}, {}, {}
    complete = 0
    for path in sorted(set((root / "NPC").rglob("*.json")) | set((root / "characters").rglob("*.json"))):
        try:
            c = read(path)
            cid, identity, app = c["id"], c["identity"], c["appearance"]
            rid = identity["roles"][0]
            full, preferred = identity["full_name"], identity["preferred_name"]
            for value, seen, label in ((cid, seen_ids, "ID"), (normalized(full), seen_names, "normalized full name"),
                                       ((rid, normalized(preferred)), seen_given, "role preferred name")):
                if value in seen:
                    error(f"{path}: duplicate {label} also in {seen[value]}")
                seen[value] = path
            if not full.strip() or not preferred.strip() or PLACEHOLDER.search(full + " " + preferred):
                error(f"{cid}: invalid or placeholder name")
            if cid != "npc-" + slug(full) or path.stem != cid:
                error(f"{cid}: name/ID/file stem mismatch")
            sid = identity["species"]
            if sid not in species:
                # packs.json defines library-only packs and kinds (never deployable); anything else fails closed.
                definition = maturity.get(sid)
                if definition is None or set(definition.get("requires", ())) - set(identity["placement"]["requires"]):
                    error(f"{cid}: unsupported species mapping")
            if sid == "beastkin":
                kindred = normalized(identity.get("kindred", "")).replace(" beastkin", "").replace("-kindred", "")
                if kindred not in species["beastkin"]["kindreds"]:
                    error(f"{cid}: invalid beastkin kindred")
            if sid == "oni" and (len(full.split()) < 2 or normalized(full.split()[0]) == normalized(preferred)):
                warnings.append(f"{cid}: review clan-first oni name and preferred name")
            if sid == "fae" and re.search(r"\btrue name\b", full + " " + preferred, re.I):
                error(f"{cid}: possible true-name exposure in public identity")
            tags = set(identity["placement"]["requires"])
            for role in identity["roles"]:
                if role not in roles:
                    error(f"{cid}: unknown role {role}")
                    continue
                missing = set(roles[role][1]["requires"]) - tags
                if missing:
                    error(f"{cid}: missing role prerequisites {sorted(missing)}")
            if rid in roles and roles[rid][0]["kind"] != "occupational":
                error(f"{cid}: primary role is not occupational")
            minor = is_minor(identity, app, maturity)
            variants = c["visuals"]["variants"]
            if minor:
                if c["rating"] != "PG" or any(v["rating"] != "PG" for v in variants) or "orientation" in identity:
                    error(f"{cid}: minor rating/orientation violation")
                if identity["life_stage"] not in ("child", "adolescent"):
                    error(f"{cid}: minor life stage mismatch")
                if not any(f["relation"] in ("parent", "guardian") for f in c["relationships"]["family"]):
                    warnings.append(f"{cid}: verify named responsible guardian and actual links")
            if any(roles[r][0]["number"] == 35 for r in identity["roles"] if r in roles) and not minor:
                error(f"{cid}: adult holds child category role")
            for v in variants[1:]:
                if v["clothing"] != variants[0]["clothing"] and not v.get("wardrobe_change_reason", "").strip():
                    error(f"{cid}: changed wardrobe requires a documented reason")
                if v["slot"] in LIFE_SLOTS and not v.get("life_basis", "").strip():
                    error(f"{cid}: life scene requires profile evidence")
            if c["status"] == "complete":
                complete += 1
                if [v["slot"] for v in variants] != SLOTS or [v["id"] for v in variants] != [f"{cid}.v{i:02d}" for i in range(1, len(SLOTS) + 1)]:
                    error(f"{cid}: expected exactly eight ordered visual slots and IDs")
                if (c["identity"].get("entity_class") or "humanoid") in PERSON_CLASSES and not c["personality"].get("engine"):
                    error(f"{cid}: missing engine personality")
            if any(v["status"] == "not_generated" and v["asset"] is not None for v in variants):
                error(f"{cid}: an image that is not generated has no asset")
            if any(v["status"] not in ("not_generated", "generated", "approved", "rejected") for v in variants):
                error(f"{cid}: unknown image status (npc_library.py validate checks the review records)")
        except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError) as exc:
            error(f"{path}: unreadable or incomplete profile: {exc}")
    pairs = sum(r["qty"] for _, r in roles.values() if r["unit"] == "pairs")
    warnings.append(f"{pairs} pair slots require reviewed linked-pair evidence; legacy coverage does not prove pairs.")
    warnings.append("Semantic quality, explicit cohort quotas, feature availability, relationship evidence and approval hashes require independent review; this preflight is not a production gate by itself.")
    if not complete:
        warnings.append("No complete profiles: passing structural checks does not validate generation quality.")
    return errors, warnings, {"sections": len(sections), "roles": len(roles), "slots": launch_total, "expansion_slots": total, "complete_profiles": complete}

def self_test():
    assert normalized("  AELIRA  Vale ") == normalized("aelira vale")
    assert normalized("Ａｌｄｅｎ") == "alden"
    assert slug("O'Rian of Vale") == "npc-orian-of-vale"[4:]
    sp = {"high_elf": {"lifespan": {"adult_at": 80}}}
    assert is_minor({"species":"high_elf","age":79,"life_stage":"adult"},{"apparent_age":30},sp)
    assert is_minor({"species":"human","age":30,"life_stage":"adult"},{"apparent_age":17},sp)
    assert not is_minor({"species":"high_elf","age":80,"life_stage":"adult"},{"apparent_age":30},sp)
    assert len(SLOTS) == len(set(SLOTS)) == 8 and LIFE_SLOTS < set(SLOTS)
    style = read(ROOT / "style.json")
    assert [s["id"] for s in style["slots"]] == SLOTS and style["visual_standard_revision"] == 4
    wolf = {"species": "kind:wolf", "age": 4, "life_stage": "adult", "entity_class": "animal"}
    assert not is_minor(wolf, {"apparent_age": 30}, maturity_rules({}, ROOT))
    assert is_minor({**wolf, "entity_class": "humanoid"}, {"apparent_age": 30}, maturity_rules({}, ROOT))
    assert is_minor({"species": "pack:unknown", "age": 500, "life_stage": "adult"}, {"apparent_age": 30}, sp)
    print("Basic helper self-tests passed (not an end-to-end validation).")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    errors, warnings, counts = audit()
    for finding in errors:
        print("ERROR:", finding)
    for finding in warnings:
        print("WARNING:", finding)
    print(json.dumps({**counts, "errors": len(errors), "warnings": len(warnings)}, sort_keys=True))
    return 1 if errors else 0

if __name__ == "__main__":
    raise SystemExit(main())
