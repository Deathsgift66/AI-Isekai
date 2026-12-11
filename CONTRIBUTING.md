# Contributing

Thanks for your interest. Issues and pull requests are welcome.

## Contribution policy

AI-Isekai is an independently maintained open-source project. Bug reports, suggestions and pull requests are welcome, but submission does not guarantee review, acceptance or implementation.

- External contributions are treated as untrusted until independently reviewed and verified.
- No external contributor receives write access by default, and nothing is merged automatically.
- Contributions must pass the security, architecture, safety and regression checks that apply.
- Telemetry, external data transmission, credential access and hidden functionality are not accepted.
- New dependencies need the maintainer's explicit approval.
- You must have the legal right to submit your work.
- The maintainer may reject or independently reimplement any proposed change.
- The maintainer has no obligation to provide support, maintenance, updates or responses.

All final development and integration decisions rest with the repository owner.

## Setup

Python 3.12 or newer.

```bash
pip install -r requirements.txt
python3 -m pytest -q
```

All tests run offline with a scripted narrator; no API key is needed.

## Ground rules

- **Code owns truth; models own prose.** Model output never writes game state directly. Events are the
  only source of change.
- Game tunables live in `rules/*.json`, not in code.
- A change to how past events replay needs a `project.SEMANTICS` bump (see
  `docs/systems/INSTRUCTIONS.md`); `test_golden_replay_guard` enforces it.
- Add or update tests with every behaviour change. Do not skip or weaken a test to make CI pass.
- Keep pull requests small and focused, with a short description of what changed and why.
- Safety filters (`runtime/safety.py`, `runtime/discretion.py`, `rules/safety.json`) must never be
  relaxed. Report a bypass privately (see `SECURITY.md`).

## NPC library

After adding or changing a character in `assets/npc_library/v1/`, run:

```bash
python3 assets/npc_library/v1/npc_library.py validate
python3 assets/npc_library/v1/npc_library.py manifest
```

## Licensing of contributions

AI-Isekai is licensed under `AGPL-3.0-only` and is also offered under separate commercial licences. To keep both possible:

- Sign off every commit (`git commit -s`), certifying the [Developer Certificate of Origin 1.1](https://developercertificate.org/).
- Accept the contributor licence agreement before your first pull request is merged. It lets the owner license your contribution under the AGPL and under commercial licences, while you keep your copyright and your contribution stays available under the AGPL. Pull requests from external contributors are not merged until the agreement is published (a draft is under legal review).
- Say in the pull request if AI tools generated substantial parts of it.

Contributions made while the project was MIT-licensed remain under the MIT License.
