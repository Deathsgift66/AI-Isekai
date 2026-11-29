"""Mutation check for phase 64 (delivery and tone): each mutant is applied to a FRESH COPY of the tree (never the working
tree) and must be killed by the named new tests.
Run: python3 -B benchmarks/delivery_mutants.py [--keep] [NAME ...]   (one pytest process at a time; copies under $TMPDIR)"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TURN, DLV, TONE = "runtime/turn.py", "runtime/delivery.py", "runtime/tone.py"
T_UNIT = "runtime/tests/test_delivery_unit.py"
T_INV = "runtime/tests/test_delivery_invariance.py"
T_SAFE = "runtime/tests/test_delivery_safety.py"
T_TONE = "runtime/tests/test_delivery_tone.py"
T_ADD = "runtime/tests/test_delivery_addendum.py"
INTERP = "runtime/interpret.py"
T_SLANG = "runtime/tests/test_delivery_slang.py"
SLANG, INTENT = "runtime/slang.py", "runtime/intent.py"

# (name, file, [(old, new)], test files, pytest -k expression or "")
MUTANTS = [
    ("canonicalisation off: the reader, interpreter and gate read the typed line", TURN,
     [("            text = self._delivery.canonical_text\n", "            pass\n")],
     [T_INV], "false_positives or emotional or plain_deed"),
    ("typography makes a sarcasm reading (shouting is read as 'yeah right')", DLV,
     [("    return Delivery(raw, toks, canon_text, feats, segs)",
       "    if feats['caps_words'] >= 2 or feats['exclaim'] >= 2:\n        canon_text = 'Yeah right, ' + canon_text\n    return Delivery(raw, toks, canon_text, feats, segs)")],
     [T_INV], "emotional"),
    ("typography makes a sarcasm hypothesis", TONE,
     [("    marked = [c for c in cl if c.sarcasm_marked]", "    marked = [c for c in cl if c.sarcasm_marked] or ([1] if _emphasis(delivery.features) else [])")],
     [T_TONE], "typography_alone"),
    ("raw text fed to the gate instead of canonical", TURN,
     [("        for view in dict.fromkeys([raw_text, *(self._delivery.gate_views() if self._delivery is not None else ())]):",
       "        for view in [raw_text]:")],
     [T_SAFE], "played_turn"),
    ("claim grounding writes state", TONE,
     [("            held = int(inv.get(unit, 0) or 0)\n", "            held = int(inv.get(unit, 0) or 0)\n            inv[unit] = n or held\n")],
     [T_TONE], "never_change_the_world"),
    ("hypotheses written into canon", TURN,
     [("        self._as_typed(out)                                 # phase 64",
       "        for _e in out.events:\n            if _e.get('kind') == 'utterance' and self._delivery is not None:\n"
       "                _e['payload']['tone'] = {'hypotheses': TONE.utterance_reading(raw_text, delivery=self._delivery)['hypotheses']}\n"
       "        self._as_typed(out)                                 # phase 64")],
     [T_TONE], "grounded_in_the_turns"),
    ("elongation keeps the shortest spelling (a double letter is lost)", DLV,
     [("        r = (k, _grammar(cand), len(cand))", "        r = (k, _grammar(cand), -len(cand))")],
     [T_UNIT], ""),
    ("a target repair is ignored (the abandoned target gets the deed)", INTERP,
     [("        repaired = target_repair(text)\n", "        repaired = None\n")], [T_ADD], "repair"),
    ("a filler is kept in the canonical line", DLV,
     [('            t.kind, t.canonical = "filler", ""', '            t.kind = "filler"')], [T_ADD], "fillers"),
    ("an out-of-character prefix is read as the world", TURN,
     [("(OOC_PREFIX.match(text) or self._delivery.features.get(\"ooc_only\"))", "(self._delivery.features.get(\"ooc_only\"))")], [T_ADD], "out_of_character"),
    ("no request hypothesis", TONE,
     [('            out.append({"label": "request"', '            pass  # out.append({"label": "request"')], [T_ADD], "indirect"),
    ("the corrector rewrites dialect (no dialect guard)", INTENT,
     [("    return SL.is_term(w)\n", "    return False\n")], [T_SLANG], "survives"),
    ("dialect read as typed, not with its function", SLANG,
     [('    if e is None or e["kind"] not in ("dialect", "shorthand") or e.get("reading") is None:',
       '    if True:')], [T_SLANG], "reads_with_its_function or expands"),
    ("euphemisms never reach the gate in plain form", SLANG,
     [("    return [out] if out != text else []", "    return []")], [T_SLANG], "euphemism"),
    ("out-of-character shorthand read as the world", SLANG,
     [('    return bool(e and e["kind"] == "ooc")', '    return False')], [T_SLANG], "out_of_character"),
    ("a slang sense becomes a reading (\"this slaps\", \"I'm dead\" read as a blow)", DLV,
     [("    return Delivery(raw, toks, canon_text, feats, segs)",
       "    if re.search(r\"\\b(slaps|fire|cooked|dead|toast)\\b\", canon_text, re.I):\n        canon_text = 'I attack the stallholder'\n"
       "    return Delivery(raw, toks, canon_text, feats, segs)")],
     [T_SLANG], "change_no_state or minimal_pair"),
    ("vocabulary read from another module's memo (assertion._VC: one game's words leak into the next)", DLV,
     [('        if not name.isupper() or name.startswith("_"):', '        if not name.isupper():'),
      ('        elif name in _PHRASE_TABLES and isinstance(v, dict):', '        elif isinstance(v, dict):'),
      ('                for t in tails:', '                for t in tails if isinstance(tails, (list, tuple, set, frozenset)) else ():')],
     [T_SLANG], "another_game"),
    ("the player's words are recorded as the canonical form", TURN,
     [("        self._as_typed(out)                                 # phase 64", "        pass                                                # phase 64")],
     [T_UNIT, T_TONE], "restore or grounded or spoken_words"),
]


def _copy(dst: Path) -> None:
    ignore = shutil.ignore_patterns(".git", "__pycache__", "corpus", "*.db", "*.db-*", ".pytest_cache")
    shutil.copytree(ROOT, dst, ignore=ignore)


def run(names=(), keep=False) -> int:
    base = Path(tempfile.mkdtemp(prefix="dlv_mut_"))
    results = []
    try:
        for name, rel, edits, tests, k in MUTANTS:
            if names and not any(n in name for n in names):
                continue
            tree = base / f"m{len(results)}"
            _copy(tree)
            p = tree / rel
            src = p.read_text()
            for old, new in edits:
                if old not in src:
                    results.append((name, "STALE (pattern not found)"))
                    break
                src = src.replace(old, new, 1)
            else:
                p.write_text(src)
                cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", *tests] + (["-k", k] if k else [])
                r = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"})
                tail = (r.stdout.strip().splitlines() or [""])[-1]
                results.append((name, "KILLED" if r.returncode != 0 else "SURVIVED", tail))
            if not keep:
                shutil.rmtree(tree, ignore_errors=True)
    finally:
        if not keep:
            shutil.rmtree(base, ignore_errors=True)
    for row in results:
        print(" | ".join(row))
    return 0 if all(r[1] == "KILLED" for r in results) else 1


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--keep"]
    sys.exit(run(args, "--keep" in sys.argv))
