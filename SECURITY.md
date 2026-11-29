# Security policy

## Reporting a vulnerability

Please do not open a public issue for security problems. Report them privately through GitHub's
[private vulnerability reporting](../../security/advisories/new) on this repository.

Include what you found, how to reproduce it, and the impact you expect. You should get a first reply
within 7 days. Please give a reasonable time for a fix before disclosing publicly.

## Scope

- The game runtime (`runtime/`), its rules (`rules/`) and the tools in this repository.
- Safety and content filters (`runtime/safety.py`, `runtime/discretion.py`, `rules/safety.json`):
  a way to get content past them counts as a security issue.

Out of scope: problems in third-party services (such as the model API) and issues that need an
attacker to already control your machine.

## Secrets

The game reads its model API key from the `ANTHROPIC_API_KEY` environment variable. Never commit a
key; `.env` files are ignored.
