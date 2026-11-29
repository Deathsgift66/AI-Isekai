# reference_impl

Verified reference modules, each with its own self-test (`python3 reference_impl/codes.py`).

- `codes.py`: ported to `runtime/codes.py`, which is canonical. Change the runtime copy, not this one.
- `knows.py`: ported to `runtime/knows.py` (onto the index tables), which is canonical.
- `frames.py`: unported reference (per-turn encrypted zstd frames with range reads). Not used by the runtime; needs the Gutenberg corpus at `corpus/gutenberg/`.
- `prose_checks.py`: unported reference (agency screen, naming ladder, echo ratio, style fingerprint distance). The runtime's validators are in `runtime/prose.py`.
