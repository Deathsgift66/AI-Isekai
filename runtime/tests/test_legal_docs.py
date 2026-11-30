"""The legal documents shipped with the game (docs/legal/, rules/legal.json, runtime/legal.py): every document is present,
versioned, carries the DRAFT banner, lists its placeholders, links only to documents that exist, and has a short summary;
the in-game commands show them page by page."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from runtime import legal as LEGAL, project

ROOT = Path(__file__).resolve().parents[2]
LEGAL_DIR = ROOT / "docs" / "legal"
REQUIRED = ("README.md", "RESEARCH.md", "PLACEHOLDERS.md", "COMPLIANCE_GAPS.md", "TERMS_OF_SERVICE.md", "PRIVACY_POLICY.md",
            "CONTENT_AND_SAFETY_POLICY.md", "AI_DISCLOSURE.md", "SUBSCRIPTION_AND_REFUND_TERMS.md", "COPYRIGHT_DMCA_POLICY.md",
            "COOKIE_NOTICE.md", "LAW_ENFORCEMENT_AND_REPORTING_POLICY.md", "DATA_RETENTION_SCHEDULE.md",
            "INCIDENT_RESPONSE_RUNBOOK.md")
PLACEHOLDER = re.compile(r"\[([A-Z][A-Z0-9 /&'.-]*[A-Z0-9])\](?!\()")
LINK = re.compile(r"\]\(([^)\s#]+?\.md)(#[^)]*)?\)")


def all_docs():
    return sorted(LEGAL_DIR.glob("*.md"))


def test_every_required_document_exists():
    names = {p.name for p in all_docs()}
    assert set(REQUIRED) <= names


@pytest.mark.parametrize("name", REQUIRED)
def test_each_document_is_versioned_and_carries_the_draft_banner(name):
    text = (LEGAL_DIR / name).read_text()
    first = text.splitlines()[0]
    m = LEGAL.FRONT.match(first)
    assert m, f"{name}: first line must be 'version: … | effective: … | last updated: …', got {first!r}"
    assert re.fullmatch(r"\d{4}\.\d{2}\.\d+", m["version"])
    assert "DRAFT — not legal advice" in "\n".join(text.splitlines()[:8])


def test_every_placeholder_is_listed_in_placeholders_md():
    listed = (LEGAL_DIR / "PLACEHOLDERS.md").read_text()
    rows = set(re.findall(r"^\| \[([A-Z][A-Z0-9 /&'.-]*[A-Z0-9])\] \|", listed, re.M))
    used = {tok for p in all_docs() for tok in PLACEHOLDER.findall(p.read_text())}
    assert used, "the drafts use placeholders (at least the effective date)"
    assert used <= rows, f"placeholders used but not listed in PLACEHOLDERS.md: {sorted(used - rows)}"


def test_minimum_age_is_decided_not_a_placeholder():
    assert LEGAL.LG["minimum_age"] == 18
    for p in all_docs():
        assert "[MINIMUM AGE]" not in p.read_text(), p.name
    for name in ("TERMS_OF_SERVICE.md", "PRIVACY_POLICY.md", "CONTENT_AND_SAFETY_POLICY.md", "AI_DISCLOSURE.md"):
        text = (LEGAL_DIR / name).read_text()
        assert "18 or older" in text or "18+" in text, name
    assert "under 18" in (LEGAL_DIR / "PRIVACY_POLICY.md").read_text()


def test_internal_cross_references_resolve():
    for p in all_docs():
        for target, _ in LINK.findall(p.read_text()):
            if "://" in target:
                continue
            assert (p.parent / target).resolve().exists(), f"{p.name} links to missing {target}"


def test_documents_list_ids_titles_versions_and_hashes():
    docs = LEGAL.documents()
    ids = [d["id"] for d in docs]
    assert {"terms", "privacy", "rules", "ai", "subscription", "copyright", "cookies", "law", "retention"} <= set(ids)
    for d in docs:
        raw = (ROOT / d["path"]).read_bytes()
        assert d["sha256"] == hashlib.sha256(raw).hexdigest()
        assert d["version"] and d["effective"] and d["title"]
        assert d["title"] in raw.decode()
    assert all(d["audience"] == "player" for d in LEGAL.documents("player"))


def test_every_document_has_a_five_to_eight_line_summary():
    for spec in LEGAL.LG["documents"]:
        assert 5 <= len(spec["summary"]) <= 8, spec["id"]
        assert all(isinstance(s, str) and s.strip() for s in spec["summary"])


def test_rules_legal_json_is_presentation_only():
    assert "legal.json" not in project.REPLAY_RULES
    assert set(LEGAL.LG["accept"]) == {"terms", "privacy"}
    for c in LEGAL.LG["changes"]:
        assert c["doc"] in {d["id"] for d in LEGAL.documents()} and c["summary"]


# ---------- the commands ----------

def test_terms_shows_the_summary_then_the_first_page_and_a_more_hint():
    out = LEGAL.command("/terms")
    spec = LEGAL.spec("terms")
    assert all(line in out for line in spec["summary"])
    assert "Terms of Service" in out and "DRAFT" in out
    n = len(LEGAL.pages("terms"))
    assert n >= 2 and f"Page 1 of {n}" in out and "/terms 2" in out


def test_paging_moves_through_the_text_without_repeating_the_summary():
    p2 = LEGAL.command("/terms 2")
    assert LEGAL.pages("terms")[1] in p2 and LEGAL.spec("terms")["summary"][0] not in p2
    last = len(LEGAL.pages("terms"))
    assert "more" not in LEGAL.command(f"/terms {last}").splitlines()[-1].lower() or "last page" in LEGAL.command(f"/terms {last}").lower()
    assert "no page" in LEGAL.command("/terms 999").lower()
    assert "no page" in LEGAL.command("/terms x").lower()
    joined = "\n".join(LEGAL.pages("terms"))
    assert joined.strip() == (LEGAL_DIR / "TERMS_OF_SERVICE.md").read_text().strip()


@pytest.mark.parametrize("cmd,doc", [("/privacy", "privacy"), ("/rules", "rules"), ("/ai", "ai"),
                                     ("/legal subscription", "subscription"), ("/legal retention", "retention")])
def test_each_document_command(cmd, doc):
    out = LEGAL.command(cmd)
    assert LEGAL.spec(doc)["title"] in out and LEGAL.spec(doc)["summary"][0] in out


def test_legal_lists_the_player_documents_with_versions():
    out = LEGAL.command("/legal")
    for d in LEGAL.documents("player"):
        assert d["title"] in out and d["version"] in out
    assert "Incident Response Runbook" not in out
    assert "not legal advice" in out.lower()


def test_other_text_is_not_a_legal_command():
    for t in ("/help", "/recap", "look around", "", "/termsx", "I read the terms"):
        assert LEGAL.command(t) is None
