"""Mutation check for runtime/assertion.py: each mutant is applied to a fresh copy of the module and must be
killed by the named tests of runtime/tests/test_assertion.py. Run: python3 -B benchmarks/assertion_mutants.py

The copy is a stand-alone package (runtime/__init__.py, the module, its rules file and the test file), so the
real tree is never touched and the tests import the mutated module as `runtime.assertion`."""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MOD = "runtime/assertion.py"
RULES = "runtime/assertion_rules.json"

# (name, file, [(old, new)], pytest -k expression naming the tests that must fail)
MUTANTS = [
    ("negation scope termination removed", MOD,
     [('TERMINATORS = _ws("terminators")', "TERMINATORS = frozenset()")],
     "test_scope_termination or (test_challenger_line and won)"),
    ('"cannot" not normalised', RULES, [('"cannot": "can not", ', "")], "test_cannot_normalised"),
    ("question mark ignored", MOD,
     [('if any(t.w == "?" for p in text_pieces for t in p.toks):', "if False:")],
     "test_question_mark_alone_asks"),
    ("quotes ignored", MOD, [("qspans, unbalanced = _quote_spans(text, raw)", "qspans, unbalanced = [], False")],
     "test_quotes_matter"),
    ("reported-speech check off", MOD,
     [("        else:\n            p.reported = True\n    # verbs", "        else:\n            pass\n    # verbs")],
     "test_reported_speech_check"),
    ("retraction off", MOD,
     [("    for idx, p in enumerate(pieces):\n        if p.marker is None:\n            continue",
       "    for idx, p in enumerate(pieces):\n        if True:\n            continue")],
     "test_retraction"),
    ("purpose clause treated as main", MOD,
     [('    if (c.reported or c.purpose) and c.mood == "hedged":', '    if c.reported and c.mood == "hedged":'),
      ("    if c.reported or c.purpose:\n        return \"no\"", "    if c.reported:\n        return \"no\""),
      ("and not clause.retracted and not clause.purpose and not clause.unsure", "and not clause.retracted and not clause.unsure")],
     "test_purpose_clause_is_not_main"),
    ("head_noun returns the first noun", MOD,
     [("for k in range(b - 1, a - 1, -1):", "for k in range(a, b):")],
     "test_head_noun_is_rightmost"),
    ("amount sums multiple numbers", MOD,
     [("    return Amount(tuple(items))",
       "    return Amount((Item(items[0].start, items[-1].end, text[items[0].start:items[-1].end],"
       " value=sum(x.value or 0 for x in items), unit=items[0].unit),))")],
     "test_amount_multiple_reported_separately"),
    ("fronted hypothetical frame ignored (cue list and whitelist both off)", MOD,
     [('if prev_frame_start(rest) and p.term in (",", ":") and len(rest) <= 8:', "if False:"),
      ("if end > k_front and not _front_safe(words[k_front:end], caps[k_front:end], {c - k_front for c in cm}):", "if False:"),
      ("            and not _front_safe(rest, caps[k_front:], {c - k_front for c in cm} | {len(rest)})):", "            and False):"),
      ("    if p.subject == \"none\" and not p.verbs and (p.hedge or p.neg) and not p.empty and not p.quoted:", "    if False:"),
      ('elif p.term == ":" and rest and not p.quoted', 'elif False and rest and not p.quoted')],
     "test_mft_hypothetical_frame"),
    ("unknown fronted phrase + colon ignored", MOD,
     [('elif p.term == ":" and rest and not p.quoted', 'elif False and rest and not p.quoted')],
     "test_mft_hypothetical_frame"),
    ("sarcastic tail tag ignored", MOD,
     [("if _tail_tag(text_pieces, SARC_TAIL_ONLY, 3):", "if False:")], "test_mft_sarcasm_tag"),
    ("sarcastic opener ignored (cue and whitelist both off)", MOD,
     [("if first is not None and any(x in SARC_EVAL", "if False and any(x in SARC_EVAL"),
      ("if end > k_front and not _front_safe(words[k_front:end], caps[k_front:end], {c - k_front for c in cm}):", "if False:"),
      ("            and not _front_safe(rest, caps[k_front:], {c - k_front for c in cm} | {len(rest)})):", "            and False):")], "test_mft_sarcasm_tag"),
    ("musing verbs not scoping", RULES,
     [('"hedge": "daydream|daydreams|daydreaming|daydreamed|dream of|dream about|dreams of|dreams about|dreaming of|dreaming about|dreamed of|fantasise|fantasize|fantasises|fantasizes|fantasising|fantasizing|fantasy about|imagine|imagines|imagining|', '"hedge": "')], "test_mft_musing"),
    ("past-time adverbials ignored", MOD,
     [('pk = _past_kind(words) or ("past" if p.past_in else None)', "pk = None")], "test_mft_past_adverbial"),
    ("scope depends on knowing the verb", MOD,
     [("            if infinitive:\n", '            if v and v[1] == "base" and nx not in DET and nx not in PREP and nx not in SUBJ_PRON:\n')],
     "test_mft_positional_scope"),
    ("apostrophe-less Id/Ill not normalised", MOD,
     [('if lw == "id" and nxt in', 'if False and lw == "id" and nxt in'),
      ('if lw == "ill" and prev not in', 'if False and lw == "ill" and prev not in')], "test_mft_missed_commitment"),
    ("any verb in the clause can act (main-verb rule off)", MOD,
     [("if vs[i] == \"act\" and c._acts and not any(", "if False and c._acts and not any(")], "test_mft_main_verb_only"),
    ("perfect aspect not past", MOD,
     [('elif ("have" in aux or "has" in aux) and main and main not in ("to", "got") and (', 'elif False and (')],
     "test_mft_perfect_aspect"),
    ("have to / got to read as perfect", MOD,
     [('main and main not in ("to", "got") and (', 'main and (')], "test_mft_perfect_aspect"),
    ("trailing ellipsis asks again", MOD,
     [("        allw = [w for p in text_pieces for w, _, _ in p.words]\n",
       "        allw = [w for p in text_pieces for w, _, _ in p.words]\n        if text.rstrip().endswith('...') and gi == len(ordered) - 1:\n            sarc = True\n")],
     "test_mft_pause"),
    ("inline fronted material not checked", MOD,
     [("if end > k_front and not _front_safe(words[k_front:end], caps[k_front:end], {c - k_front for c in cm}):", "if False:")],
     "test_mft_fronted_material"),
    ("fronted fragment before a comma not checked", MOD,
     [("            and not _front_safe(rest, caps[k_front:], {c - k_front for c in cm} | {len(rest)})):", "            and False):")],
     "test_mft_fronted_material"),
    ("interjection before an accept word is safe", MOD,
     [("        if w in INTERJ:\n            return False", "        if False:\n            return False")],
     "test_mft_fronted_material"),
    ("safe openers (sir, okay, with a sigh...) not whitelisted", MOD,
     [("        if w in SAFE_OPEN or w in ADVERBS", "        if False and w in SAFE_OPEN or w in ADVERBS")],
     "test_mft_safe_front"),
    ("unsure -> act", MOD, [('    if c.unsure:\n        return "ask"', '    if c.unsure:\n        return "act"')],
     "test_unsure_asks"),
]


def run(tmp, expr):
    cmd = [sys.executable, "-B", "-m", "pytest", "-q", "-p", "no:cacheprovider", "-x", "--rootdir", str(tmp),
           "-c", "/dev/null", str(tmp / "runtime/tests/test_assertion.py"), "-k", expr]
    r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, env={"PYTHONPATH": str(tmp), "PATH": "/usr/bin:/bin"})
    return r.returncode, (r.stdout.strip().splitlines() or [""])[-1]


def fresh_copy():
    tmp = Path(tempfile.mkdtemp(prefix="assertion_mut_"))
    (tmp / "runtime/tests").mkdir(parents=True)
    (tmp / "runtime/__init__.py").write_text("")
    for rel in (MOD, RULES, "runtime/tests/test_assertion.py"):
        shutil.copy(ROOT / rel, tmp / rel)
    return tmp


def main():
    base = fresh_copy()
    rc, last = run(base, "test_scope_termination or test_cannot_normalised or test_unsure_asks")
    print(f"unmutated copy: {'pass' if rc == 0 else 'FAIL'} ({last})")
    shutil.rmtree(base)
    survivors = 0
    for name, rel, edits, expr in MUTANTS:
        tmp = fresh_copy()
        path = tmp / rel
        text = path.read_text()
        for old, new in edits:
            assert text.count(old) == 1, f"mutant {name!r}: pattern not found exactly once: {old[:60]!r}"
            text = text.replace(old, new)
        path.write_text(text)
        rc, last = run(tmp, expr)
        killed = rc != 0
        survivors += not killed
        print(f"{'KILLED  ' if killed else 'SURVIVED'} {name:40s} by {expr.split(' or ')[0]:44s} {last}")
        shutil.rmtree(tmp)
    print(f"{len(MUTANTS) - survivors}/{len(MUTANTS)} mutants killed")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
