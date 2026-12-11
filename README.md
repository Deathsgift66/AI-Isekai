# AI-Isekai

A turn-based, words-only story game set in one persistent fantasy world. You type what your character does; the game decides what happens and a language model writes the prose.

The core idea: **code owns truth, the model owns prose.** Every change to the world is an event checked and applied by deterministic code. The model only narrates what the code has already decided, so the world stays consistent across long campaigns: people remember you, injuries last, rumours drift, and towns go on living while you are away.

> **Status:** early development. The runtime and its test suite are substantial, but this is not a finished, playable product yet. Expect rough edges and breaking changes.

## Quick start

Requires Python 3.12 or newer.

```bash
pip install -r requirements.txt

# Play offline with the scripted narrator (no API key needed)
python3 -m runtime.play --new runtime/tests/fixtures/brief_example.yaml --seed demo --db /tmp/camp.db --offline
```

To have your own Claude or ChatGPT narrate for free (MCP server for Claude Desktop, or copy-and-paste `--relay` for any chat), see [docs/PLAY_WITH_YOUR_AI.md](docs/PLAY_WITH_YOUR_AI.md).

Pay-per-use API narration (Claude, OpenAI, or free local models through Ollama or LM Studio) and online saves (PostgreSQL/Supabase, Turso/libSQL, S3) are covered in the same guide.

To play with a live model narrator, set `ANTHROPIC_API_KEY` and drop `--offline`. Model calls cost money; all cost figures in the docs are estimates.

## Running the tests

```bash
python3 -m pytest -q                                   # everything, one process (hours on one CPU)
python3 tools/ci_shards.py all --shards 10 -j 4        # everything, 10 shards, 4 at a time (logs in .shard-logs/)
python3 tools/ci_shards.py run 3 --shards 10           # one shard, as CI runs it
python3 tools/ci_shards.py list 3 --shards 10          # the files of shard 3
python3 tools/ci_shards.py check --shards 10           # every test file in exactly one shard, nothing collected twice
```

Every test runs offline. The suite is far too long for one CI runner, so CI runs it as 10 shards in parallel
(`.github/workflows/tests.yml`; the `pytest` job aggregates them and is the single required check). Files are
assigned deterministically, longest first, from the measured seconds in `tools/test_timings.json`; a new test file is
picked up automatically (weighted as the median file). After large changes to the suite, refresh the weights with
`python3 tools/profile_tests.py -j 4` (about an hour). `ISEKAI_SHARDS` sets the default shard count. A single test that
hangs fails after `ISEKAI_TEST_TIMEOUT` seconds (default 120; CI uses 300; raise it on a loaded machine).

## Layout

```
runtime/        The game runtime; runtime/play.py is the command-line loop; tests in runtime/tests/
rules/          Game mechanics and tunables as JSON
assets/         NPC template library (characters, role contracts, standards and tooling)
docs/           Design and system documents (start with docs/Design_v3.md)
docs/systems/   Architecture, engineering standard, status board and one document per system
docs/legal/     Draft legal documents (not yet reviewed by a lawyer)
reference_impl/ Reference modules with self-tests
benchmarks/     Measurement and cost-model scripts
m0/             Early fun-test script and hand-written world
```

Where documents disagree, code, `rules/*.json` and the tests win. Then `docs/systems/STATUS.md` and the phase documents, then `docs/systems/00_architecture.md` and `INSTRUCTIONS.md`, then the design documents.

## Content and safety

The game is written for a general audience. Intimate scenes always cut to black, and a fixed set of absolute content lines is refused regardless of settings (see `docs/systems/48_discretion.md` and `docs/systems/49_safety.md`).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and [DISCLAIMER.md](DISCLAIMER.md). Report security issues privately as described in [SECURITY.md](SECURITY.md).

## License

Copyright © 2026 deathsgift66. Licensed under the GNU Affero General Public License v3.0 only (`AGPL-3.0-only`); see [LICENSE](LICENSE). If you run a modified version as a network service, the AGPL requires you to offer its source to its users. Commercial licences for uses the AGPL does not fit are available from the owner. To find the source of a copy you are running, type `/source` in the game.

Releases up to and including `v0.1.0` and every commit before the licence change (last MIT commit on the public repository's `main`: `943999f19371131958fd8ad74bb4c096a5b9b2cc`, 2026-12-04; first AGPL commit there: `b6f4d14eed99fd4cd850f29fcd60213907af8d70`, 2026-12-11) were published under the MIT License and remain available under it. Third-party components keep their own licences; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
