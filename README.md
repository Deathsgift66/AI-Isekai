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

To play with a live model narrator, set `ANTHROPIC_API_KEY` and drop `--offline`. Model calls cost money; all cost figures in the docs are estimates.

## Running the tests

```bash
python3 -m pytest -q
```

Every test runs offline. The full suite takes around 30 to 45 minutes on one CPU.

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

[MIT](LICENSE) © deathsgift66
