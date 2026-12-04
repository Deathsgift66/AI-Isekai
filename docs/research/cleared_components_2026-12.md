# Cleared components: what was adopted and why (2026-12-02)

Source: the owner's cleared-files record (licenses and scans checked per file at pinned commits). Rule applied: adopt
only what the game needs now, keep every license obligation, and take no GPL option where a dual license offers one.

## Adopted

- **python-zstandard 0.25.0 and zstd 1.6.0.** These were already the save compression and were already pinned in
  `requirements.txt`. Added the BSD-3-Clause notices. For zstd, the BSD-3-Clause license is elected. Texts are in
  `licenses/third_party/`, listed in `THIRD_PARTY_NOTICES.md`.
- **SQLite.** It comes with Python and has no obligation; it is credited. The record gives 3.54.0 as the minimum when
  a database or its SQL may be untrusted, because 3.54.0 fixed FTS5 heap overflows.
  - This environment runs SQLite 3.53.1.
  - The game's full-text index lives in its own local file, built from the event log. A saved story never contains
    an FTS table.
  - `storage.unpack` therefore now refuses an online copy that holds any FTS table while SQLite is older than 3.54.0.
    Ordinary saves are unaffected.
- **Hypothesis 6.170.27** (MPL-2.0), for development only and never shipped. The cleared wheel hash was verified
  before installing. `runtime/tests/test_invariants_fuzz.py` runs random sequences of ordinary play and checks three
  things:
  - coin is conserved through buying, selling, gifts, setting down and picking up;
  - replaying the event log rebuilds the exact state;
  - no line ends in an engine error.

## Not adopted now

- **pydantic 2.14.4.** The interpreter already validates against JSON Schemas with `jsonschema`, which is pinned, and
  `runtime/contracts.py` holds the typed records. A second validation stack is not needed today.
  - Worth revisiting if the interpreter moves to "validate, retry with the error" across many schemas
    (research recommendation 1).
  - If adopted, the record notes that pydantic-core's wheel is not attested, so its hash must be pinned.
- **llguidance 1.9.1 and llama.cpp b12931.** The game drives local models through Ollama's structured outputs and does
  not build llama.cpp. Anyone building llama.cpp for this game must use the flags the record requires:
  - `-DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_UI=OFF`. The default build downloads a web-UI tarball with a "latest"
    fallback and checks it against a checksum from the same source.
  - Never enable `GGML_RPC` or `LLAMA_CONNECT`.
  - With `LLAMA_LLGUIDANCE=ON`, override its pinned llguidance (v1.0.1) to v1.9.1.
  - Keep the MIT notices for llama.cpp, plus its vendored json.hpp, cpp-httplib, stb, miniaudio, subprocess.h and
    xxhash.
- **dulwich 1.2.22.** The append-only SQLite event log already is the campaign's history, so git storage would
  duplicate it. The record also flags that dulwich, like git, runs shell commands from a repository's config
  (filters, merge drivers). It must never open a repository a player uploads.
- **sentence-transformers 6.3.0.** On HOLD in the record: the library is cleared, but no model is (nli-deberta and
  bge-small are reference-only). It waits until a model is cleared for the narration checker.
