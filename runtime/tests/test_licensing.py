"""Licensing checks (AGPL-3.0-only; docs/licensing/): metadata, the licence text, stale MIT statements about the project
itself, and the /source offer (terminal and MCP stdio, both through legal.command)."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tomllib
from pathlib import Path

from runtime import legal as LEGAL

ROOT = Path(__file__).resolve().parents[2]
AGPL_SHA256 = "0d96a4ff68ad6d4b6f1f30f713b18d5184912ba8dd389f86aa7710db079abcb0"   # gnu.org/licenses/agpl-3.0.txt


def test_license_file_is_the_official_agpl():
    assert hashlib.sha256((ROOT / "LICENSE").read_bytes()).hexdigest() == AGPL_SHA256


def test_package_metadata():
    proj = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert proj["license"] == "AGPL-3.0-only" and proj["license-files"] == ["LICENSE"]
    assert not any("License ::" in c for c in proj.get("classifiers", []))      # PEP 639: the expression replaces them
    reuse = (ROOT / "REUSE.toml").read_text(encoding="utf-8")
    assert 'SPDX-License-Identifier = "AGPL-3.0-only"' in reuse
    assert "AGPL-3.0-only" in (ROOT / "README.md").read_text(encoding="utf-8")
    assert LEGAL.SRC["license"] == "AGPL-3.0-only"


# Statements that would say the project itself is MIT. Third-party MIT notices (licenses/, THIRD_PARTY_NOTICES.md,
# slop_data/NOTICE.md, research tables) do not match these phrases; the boundary lines say the old releases "remain".
STALE = re.compile(r"\[MIT\]\(LICENSE\)|(this (project|repository|software|game)|AI-Isekai) is (released |licensed )?"
                   r"under the MIT|license\s*=\s*\"MIT\"|License :: OSI Approved :: MIT", re.I)


def test_no_stale_mit_statements():
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    hits = []
    for name in files:
        if name.startswith(("licenses/", "docs/licensing/")) or name == "runtime/tests/test_licensing.py" or name.endswith((".png", ".jpg", ".ico", ".gguf", ".zip")):
            continue
        p = ROOT / name
        try:
            text = p.read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError, IsADirectoryError):
            continue
        hits += [f"{name}:{i}" for i, line in enumerate(text.splitlines(), 1)
                 if STALE.search(line) and "remain" not in line]
    assert not hits, hits


def test_source_command_everywhere():
    text = LEGAL.command("/source")
    assert "AGPL-3.0-only" in text and "Source code: https://" in text and "This copy:" in text
    assert LEGAL.command("/licence") == LEGAL.command("/license") == text
    assert LEGAL.command("/legal source") == text
    assert "/source" in LEGAL.index()
    assert "/source" in " ".join(LEGAL.LG["notice"]) and "AGPL" in LEGAL.LG["non_interactive"]


def test_source_overrides_and_packaged_record(monkeypatch, tmp_path):
    monkeypatch.setenv("ISEKAI_SOURCE_URL", "https://example.org/fork")
    monkeypatch.setenv("ISEKAI_SOURCE_REF", "v9.9.9")
    info = LEGAL.source_info()
    assert info["url"] == "https://example.org/fork" and info["ref"] == "v9.9.9"
    monkeypatch.delenv("ISEKAI_SOURCE_URL")
    monkeypatch.delenv("ISEKAI_SOURCE_REF")
    (tmp_path / "SOURCE.json").write_text(json.dumps({"commit": "a" * 40, "url": "https://example.org/src"}))
    monkeypatch.setattr(LEGAL, "ROOT", tmp_path)
    info = LEGAL.source_info()
    assert info["ref"] == "a" * 40 and info["url"] == "https://example.org/src"
