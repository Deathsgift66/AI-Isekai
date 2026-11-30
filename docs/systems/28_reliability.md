# 28 Reliability

Phase 28 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `turn.py` (turn guard, incidents, circuit breaker, `health`, `/health`), `store.py` (`backup`), plus earlier layers (request ledger, CAS commit, repair ladder and template floor, index stale repair, checkpoints) · Rules: `rules/reliability.json` · Tests: `test_p28_reliability.py` (6)

## 1. Executive assessment

The rule this game lives by is that a turn either commits completely or leaves no trace, and the player is never charged for a turn that did not commit. Earlier phases built most of the machinery:
- an idempotent request ledger (a retried request returns the committed response);
- an atomic, compare-and-swap commit;
- a narration repair ladder ending in a template that cannot fail;
- a derived index that rebuilds from canon;
- checkpoints that fall back to full replay.

Three gaps remained:
- An unexpected exception inside a turn (a bug, not a provider error) escaped `play`, leaving the request "received" until the abandonment window (`ABANDON_AFTER_S`, 120 seconds), with the in-memory state possibly half-staged.
- A provider outage made every turn pay for retries before falling back.
- There was no single self-check of every layer against canon, and no verified backup.

## 2. Ideal player experience

If something breaks, the player sees "Something went wrong and nothing happened. Please try again", and trying again works. During a model outage, scenes keep coming (plainer, from the template) without long waits. Nothing the player did is ever lost, and nothing is ever recorded twice.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Bug mid-turn | `play` wraps the turn: incident recorded, request marked `failed` (free, retryable with the same id), in-memory state reloaded from the store |
| Error after the commit | Detected by the ledger; the committed response is returned and derived state caught up |
| Provider outage | Breaker: 3 consecutive provider errors on narrated turns open it for 60 s; turns resolve without a model (grammar or fallback referee) and narrate from the template; it closes after the cool-down |
| Duplicate or concurrent requests | Request ledger with payload hash, in-flight guard, abandonment after 120 seconds (`ABANDON_AFTER_S`) (phase 1); CAS on head seq and turn number (phases 1 and 25) |
| Index or checkpoint damage | Stale index repaired before use and rebuilt on reopen; bad checkpoints skipped (phase 27) |
| Silent divergence | `health()`: chain verification, replay equals live state, checkpoint path equals full replay, every checkpoint decodes, index at head and equal to a fresh rebuild (table checksums), stuck requests, incidents, breaker state; `/health` |
| Data loss | `store.backup(dest)`: an online SQLite backup, verified by replaying the copy |

## 4. Decisions

1. **Guard at the turn boundary, not inside every function.** One place decides what failure means: no commit, request failed, state reloaded. Inner code stays simple and raises.
2. **The breaker is in memory and per process.** It protects latency, not correctness, so it does not need to persist; a restart retries the provider at once.
3. **Health is read-only and thorough rather than cheap.** It runs on demand (operator or `/health`), not on every turn.

## 9. Integration

Uses phase 25 timings and phase 26 usage for operations dashboards (repair rate, cache share, budget breaches). Phase 30 (security) adds tamper evidence on top of the chain verification health already runs.

## 15. Testing

- A crash inside narration commits nothing, marks the request failed, records the incident, and the same request id then succeeds.
- An error after the commit returns the committed turn.
- The breaker opens after repeated failures, makes no paid calls while open, and closes after the cool-down.
- Health passes on a healthy campaign and detects an in-memory divergence.
- A backup is verified and reopens to identical state.
- A crash between commit and indexing is repaired on reopen.

## 16-20. Risks, acceptance, status

The operations side (alerting, dashboards, on-call) belongs to the hosting layer, which is not built in this repository. Live acceptance:
- zero committed duplicates or partial turns across fault-injection soak runs;
- turn error rate under 0.1% excluding provider outages;
- recovery from a provider outage within one cool-down.

Implemented and tested offline. Adopt.
