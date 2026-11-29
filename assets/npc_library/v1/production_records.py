"""Review-record writers. Every hash is computed here from the files themselves; a reviewer's input never
supplies a hash, so a record cannot bind to the wrong revision (NPC-01, NPC-16).

Records:
  contracts/executable/<role>.json     contract approval (read by production_contracts.load_contracts)
  reviews/characters/<id>.json         character review (read by production_planning.approved_profiles)
  reviews/pairs/<role>--<a>--<b>.json  pair review (read by production_contracts.valid_pair)
  reviews/world_policy.json            world policy (read by production_world.load_world_policy)
  reviews/visuals/<variant id>.json    image review (read by npc_library visual checks)
"""
import hashlib
import json
import re
from pathlib import Path

from production_contracts import (REVIEW_DIMENSIONS, RUBRIC_APPROVE, digest, rubric_band, rubric_grade, rubric_total, unresolved_findings, inherited_standards, load_contracts,
                                  review_packet, valid_pair, STALE)
from production_ledger import now

HASH_FIELDS = {"content_hash", "contracts", "contract_hash", "content_hashes", "source_digest",
               "inherited_standards", "species_sha256", "capabilities_sha256", "image_sha256",
               "primary_image_sha256", "profile_sha256", "style_sha256", "reviewed_at", "timestamp", "score_total", "grade"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _people(author, reviewer):
    if not isinstance(author, str) or not author.strip() or not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("author and reviewer identity strings are required")
    if author.strip().casefold() == reviewer.strip().casefold():
        raise ValueError("reviewer must differ from author")
    return author.strip(), reviewer.strip()


def _findings(body):
    """Findings: [{"id", "severity": "blocking"|"warning", "resolved": bool, "note"}]. Unresolved blocking
    findings never approve."""
    findings = body.get("findings", [])
    if not isinstance(findings, list) or any(not isinstance(f, dict) for f in findings):
        raise ValueError("findings must be a list of objects")
    open_blocking = [f.get("id", "?") for f in findings if f.get("severity") == "blocking" and not f.get("resolved")]
    if open_blocking:
        raise ValueError("unresolved blocking findings: " + ", ".join(map(str, open_blocking)))
    return findings


def _no_hashes(body):
    supplied = sorted(HASH_FIELDS & set(body))
    if supplied:
        raise ValueError("hashes and timestamps are computed by the tool, never supplied: " + ", ".join(supplied))


def contract_record(root, role, author, reviewer, body):
    """Approve one role contract. `body` holds source_rule_evidence (every review dimension), findings and
    optional strengthened rules (mandatory, quotas, motif_minimums, relationship_types, conditional_*)."""
    author, reviewer = _people(author, reviewer)
    _no_hashes(body)
    findings = _findings(body)
    packet = review_packet(root, role)
    draft = packet["draft"]
    mode = body.get("conditional_mode", "")
    if mode:
        # A conditional approval starts from the resolved branch, so the branch's own rules (motif minimums,
        # quotas, mandatory predicates) are carried into the record rather than the unresolved draft's.
        if mode not in packet["conditional_alternatives"]:
            raise ValueError("unknown conditional mode for " + role + ": " + mode)
        branch = packet["conditional_alternatives"][mode]["draft"]
        draft = {**draft, **{k: branch[k] for k in ("mandatory", "quotas", "motif_minimums")}}
    evidence = body.get("source_rule_evidence")
    if not isinstance(evidence, dict) or any(not isinstance(evidence.get(k), str) or not evidence[k].strip()
                                             for k in REVIEW_DIMENSIONS):
        raise ValueError("source_rule_evidence needs text for every dimension: " + ", ".join(REVIEW_DIMENSIONS))
    row = dict(draft)
    for key in ("mandatory", "quotas", "motif_minimums", "relationship_types", "conditional_mode", "conditional_evidence"):
        if key in body:
            row[key] = body[key]
    row.update({"status": "approved", "author": author, "reviewer": reviewer, "reviewed_at": now(),
                "source_rule_evidence": {k: evidence[k] for k in REVIEW_DIMENSIONS}, "findings": findings,
                "inherited_standards": inherited_standards(root)[role]})
    row = json.loads(json.dumps(row))          # tuples -> lists, as load_contracts reads them
    path = Path(root) / "contracts" / "executable" / (role + ".json")
    previous = path.read_bytes() if path.exists() else None
    _write(path, {"version": 1, "roles": [row]})
    try:
        c = load_contracts(root)[role]
        if not c.reviewed:
            raise ValueError("contract approval did not bind: " + STALE.get(role, "unknown reason"))
    except BaseException:
        if previous is None:
            path.unlink()
        else:
            path.write_bytes(previous)
        raise
    return path, row


def character_record(root, profile, contracts, species, author, reviewer, body, approve):
    """Review one character. content_hash and contracts are computed: the profile digest and, per role,
    the approved contract revision (never a review packet's source_digest)."""
    author, reviewer = _people(author, reviewer)
    _no_hashes(body)
    findings = _findings(body)
    cid = profile["id"]
    roles = profile["identity"]["roles"]
    unreviewed = [r for r in roles if r not in contracts or not contracts[r].reviewed]
    if unreviewed:
        raise ValueError("role contracts are not approved: " + ", ".join(unreviewed))
    for key in ("evidence", "role_evidence", "scores"):
        if key not in body:
            raise ValueError("review body needs " + key)
    acc = body.get("accepted_repetitions", [])
    if not isinstance(acc, list) or any(
            not isinstance(r, dict) or not isinstance(r.get("warning"), str)
            or not re.match(r"^(?:liked food|disliked food|hobby|plot device|side name):\S", r["warning"])
            or not isinstance(r.get("reason"), str) or len(r["reason"].split()) < 3 for r in acc):
        raise ValueError("accepted_repetitions: a list of {warning: '<liked food|disliked food|hobby|plot device|"
                         "side name>:<key>', reason: a sentence}; errors are never accepted")
    if "status" in body:
        raise ValueError("status is decided by the rubric total, never supplied")
    total = rubric_total(body["scores"])       # NPC-28: the tool computes the total and the outcome band
    status = rubric_band(total)
    open_ids = unresolved_findings({"findings": findings})
    if status == "approved" and open_ids:      # NPC-30: any unresolved finding blocks approval, whatever the score
        raise ValueError("unresolved findings block approval regardless of score: " + ", ".join(open_ids))
    record = {"character_id": cid, "status": status, "author": author, "reviewer": reviewer,
              "timestamp": now(), "content_hash": digest(profile),
              "contracts": {r: contracts[r].source_digest for r in roles},
              "findings": findings, "evidence": body["evidence"], "role_evidence": body["role_evidence"],
              "scores": dict(body["scores"]), "score_total": total}
    if status == "approved":
        record["grade"] = rubric_grade(total)  # NPC-30: exceptional 100, outstanding 98-99, excellent 95-97
    for key, value in body.items():
        record.setdefault(key, value)
    if approve is not None and total >= RUBRIC_APPROVE:
        approve(profile, record)               # raises when the record would not approve the profile (mandatory
                                               # contract violations included); below 95 the record is not an approval
    path = Path(root) / "reviews" / "characters" / (cid + ".json")
    _write(path, record)
    return path, record


def pair_record(root, role, members, profiles, reviews, contracts, species, author, reviewer, body):
    author, reviewer = _people(author, reviewer)
    _no_hashes(body)
    findings = _findings(body)
    a, b = sorted(members)
    if role not in contracts or not contracts[role].reviewed or contracts[role].unit != "pairs":
        raise ValueError("pair contract is not approved: " + role)
    if not isinstance(body.get("relationship_evidence"), str) or not body["relationship_evidence"].strip():
        raise ValueError("relationship_evidence is required")
    record = {"role": role, "members": [a, b], "status": "approved", "author": author, "reviewer": reviewer,
              "timestamp": now(), "contract_hash": contracts[role].source_digest,
              "content_hashes": {m: digest(profiles[m]) for m in (a, b)},
              "relationship_evidence": body["relationship_evidence"],
              "motif_indices": body.get("motif_indices", []), "findings": findings}
    if not valid_pair(role, a, b, profiles, reviews, contracts, species, record):
        raise ValueError("pair does not validate: reciprocal links, current character reviews and pair rules required")
    path = Path(root) / "reviews" / "pairs" / f"{role}--{a}--{b}.json"
    _write(path, record)
    return path, record


def world_record(repo, path, world_id, author, reviewer, evidence, allowed_species=None):
    """Library world policy: all canonical species by default, no optional feature enabled (NPC-13)."""
    from production_world import REGISTRY, load_world_policy
    author, reviewer = _people(author, reviewer)
    repo = Path(repo)
    species_raw = (repo / "rules" / "species.json").read_bytes()
    canonical = list(json.loads(species_raw)["species"])
    allowed = list(allowed_species) if allowed_species else canonical
    if not isinstance(world_id, str) or not world_id.strip() or not isinstance(evidence, str) or not evidence.strip():
        raise ValueError("world_id and setting evidence are required")
    record = {"version": 1, "status": "approved", "world_id": world_id.strip(), "author": author,
              "reviewer": reviewer, "reviewed_at": now(), "setting_evidence": evidence.strip(),
              "allowed_species": allowed, "enabled_features": [],
              "species_sha256": _sha(species_raw), "capabilities_sha256": _sha((repo / REGISTRY).read_bytes())}
    path = Path(path)
    previous = path.read_bytes() if path.exists() else None
    _write(path, record)
    try:
        load_world_policy(repo, path)
    except BaseException:
        if previous is None:
            path.unlink()
        else:
            path.write_bytes(previous)
        raise
    return path, record


IMAGE_STATUSES = ("generated", "approved", "rejected")


def image_record(root, profile, variant_id, image_bytes, status, author, reviewer, style, primary_identity, r2_key):
    """Visual review of one generated image. Derivatives bind to the approved primary's image digest."""
    if status not in IMAGE_STATUSES:
        raise ValueError("image status must be one of " + ", ".join(IMAGE_STATUSES))
    author, reviewer = _people(author, reviewer)
    variants = {v["id"]: v for v in profile["visuals"]["variants"]}
    if variant_id not in variants:
        raise ValueError("unknown variant: " + variant_id)
    if not isinstance(image_bytes, bytes) or not image_bytes:
        raise ValueError("image bytes required")
    record = {"variant_id": variant_id, "npc_id": profile["id"], "revision": profile["revision"],
              "slot": variants[variant_id]["slot"], "status": status, "author": author, "reviewer": reviewer,
              "reviewed_at": now(), "image_sha256": _sha(image_bytes), "asset": r2_key,
              "profile_sha256": digest(profile), "style_sha256": primary_identity["style_sha256"]}
    primary_id = profile["id"] + ".v01"
    if variant_id == primary_id:
        record.update({k: primary_identity[k] for k in ("bucket", "r2_key")})
    else:
        primary = Path(root) / "reviews" / "visuals" / (primary_id + ".json")
        prim = json.loads(primary.read_text(encoding="utf-8")) if primary.exists() else {}
        if prim.get("status") != "approved" or prim.get("profile_sha256") != digest(profile):
            raise ValueError("derivatives need the current primary portrait approved first")
        record["primary_image_sha256"] = prim["image_sha256"]
    path = Path(root) / "reviews" / "visuals" / (variant_id + ".json")
    _write(path, record)
    return path, record
