# Third-party notices

AI-Isekai ships or builds on the components below. Each was cleared on 2026-12-02 (license read from the pinned
commit, source and package scanned; the cleared-files record is kept privately). The full license texts are in
`licenses/third_party/`; their SHA-256 hashes match the cleared record.

## Shipped with the game

| Component | Version | License | Use | Text |
|---|---|---|---|---|
| python-zstandard | 0.25.0 | BSD-3-Clause | Compression of saved stories (runtime/storage.py) | `python-zstandard-0.25.0.LICENSE` |
| Zstandard (zstd, bundled by python-zstandard) | 1.5.7 | BSD-3-Clause, **elected** from "BSD-3-Clause OR GPL-2.0-only"; the GPL option is not taken | Compression library | `zstd-1.6.0.LICENSE` |
| SQLite (inside Python's `sqlite3`) | system | Public domain; no obligation, credit given with thanks | Campaign store, full-text index | `sqlite-3.LICENSE.md` |



## Optional at run time (the game reads exactly as before without them)

| Component | Version | License | Use | Text |
|---|---|---|---|---|
| spaCy | 3.8.18 | MIT | Sentence structure for reason and purpose clauses (runtime/parse.py), adopted 2026-12-03 | `spacy-3.8.18.LICENSE` |
| en_core_web_sm (spaCy English model) | 3.8.0 | MIT; its training sources are listed in `en_core_web_sm-3.8.0.LICENSES_SOURCES` (OntoNotes 5 is licensed to Explosion for this model) | The parse model | `en_core_web_sm-3.8.0.LICENSE` |

The model wheel came from the explosion/spacy-models GitHub release; SHA-256
`1932429db727d4bff3deed6b34cfc05df17794f4a52eeb26cf8928f7c1a0fb85` (computed on download; no upstream digest could be
fetched to compare it with). Install with `pip install -e .[nlp]` and the model wheel.

python-zstandard 0.25.0 bundles zstd 1.5.7 (`ZSTD_VERSION_*` in its `zstd/zstd.h`; corrected 2026-12-11 from 1.6.0). The
file `zstd-1.6.0.LICENSE` keeps its cleared name; its text is byte-identical to the zstd 1.5.7 `LICENSE`.

Copyright notices are kept as their licenses require. The names of the zstd and python-zstandard authors and their
contributors are not used to endorse or promote this game.

## Development and tests only (never shipped)

| Component | Version | License | Use | Text |
|---|---|---|---|---|
| Hypothesis | 6.170.27 | MPL-2.0 | Property tests of the engine's invariants (runtime/tests/test_invariants_fuzz.py) | `hypothesis-6.170.27.LICENSE.txt` |
| Ollama (local model server, not a Python package) | 0.40.19 | MIT | The AI-interpreter eval on this machine, bound to 127.0.0.1 (`benchmarks/w5_eval/run.py --reader`) | not bundled |
| Qwen3-4B-Instruct (via Ollama `qwen3:4b-instruct`) | 2507 | Apache-2.0 | The interpreter model for that eval | not bundled |

Hypothesis is not modified or distributed with the game. If an MPL-2.0 file were ever modified and distributed, that
file's source would be published under MPL-2.0.
