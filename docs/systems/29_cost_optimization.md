# 29 Cost Optimization

Phase 29 · Status: **Implemented, Tested, Integrated (offline); margins are estimates until replaced by live telemetry** · Modules: `cost.py`, `turn.py` (admission before any model call, premium routing, ledger after commit, `/plan`) · Rules: `rules/pricing.json` (tiers, fees, infrastructure, lane mix, token profiles) · Tests: `test_p29_cost.py` (6)

## 1. Executive assessment

The plans are priced per month in turns:

| Plan | Price | Turns per month | Rich (premium) scenes per month | Token cap per month |
| --- | --- | --- | --- | --- |
| Adventurer | $14.99 | 1,050 | 60 | 8M |
| Hero | $19.99 | 1,600 | 120 | 8M |
| Legend | $24.99 | 2,250 | 250 | 8M |
| Extreme | $49.99 | 5,500 | 700 | 16M |

The rich-scene allowances and caps are proposed defaults and an owner decision.

Cost safety needs three things: knowing what a turn costs, never letting a plan's heavy users cost more than the plan earns, and doing both without degrading ordinary play. Most of the saving was built in earlier phases:
- a third of turns are reflex, with no model call;
- ordinary scenes use the small model (Haiku 5.5);
- the static prompt is read from cache;
- prompts are budgeted (phase 26);
- the provider breaker stops paid retries during outages (phase 28).

This phase adds the money layer: a monthly ledger of billable turns, routing that caps the expensive lane at each plan's allowance, refusal before any model call once a plan's turns or tokens are used, and plan economics computed from rules.

## 2. Estimated economics (rules defaults; re-verify with live telemetry)

| Lane | Model calls | Estimated model cost per turn |
| --- | --- | --- |
| Reflex | 0 | $0 |
| Express | 1 narration on Haiku 5.5 | about $0.00015 |
| Deliberate | Haiku referee + Sonnet 5.5 narration | about $0.0035 |
| Blended (30% reflex, 62% express, 8% deliberate, +8% repairs) | | about $0.0004 |

| Plan | Price | Model cost at full use | Infrastructure (est.) | Card fees (est.) | Margin |
| --- | --- | --- | --- | --- | --- |
| Adventurer | $14.99 | $0.34 | $0.31 | $0.73 | about 91% |
| Hero | $19.99 | $0.61 | $0.48 | $0.88 | about 90% |
| Legend | $24.99 | $0.91 | $0.67 | $1.02 | about 90% |
| Extreme | $49.99 | $2.21 | $1.65 | $1.75 | about 89% |

All figures are estimates from the token profiles in rules. Phase 26's usage report and the live ledger replace them.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Charging for turns that did not happen | Ledger updated only after a successful commit; commands, clarifications, confirmations, refusals and errors are free |
| Premium cost runaway | Deliberate scenes beyond the plan's allowance are written by the express model; the scene's `routed` metadata says why |
| Heavy user beyond the plan | Turn allowance and token cap refuse the turn before any model call (`over_allowance: block`; an owner decision, the alternative being an overage top-up) |
| Silent price drift | All prices, fees, mix and profiles live in rules; `economics()` recomputes margins; tests require more than 70% margin on every plan |
| Ledger failure hurting play | Recording errors become incidents and never fail a committed turn |

## 4. Decisions

1. **Turns, not tokens, are the product.** Players buy turns; tokens are a safety cap, generous enough (8M/16M) that normal play never meets it.
2. **Degrade richness, not availability, within a plan.** Past the rich-scene allowance a scene is still written, just by the express model.
3. **Margins from rules, not from code.** A model or price change is a rules edit and `economics()` shows the new margins immediately.

## 9. Integration

Phase 26 usage report (tokens, cache share, repair rate) calibrates `turn_profiles`; phase 28 breaker and incidents; phase 21 confirmation turns are free; phase 25 timings sit beside cost per turn.

## 15. Testing

- Only committed turns are billed.
- Premium routing switches to the express model at the allowance.
- The turn allowance and the token cap refuse before any model call, and `/plan` reports usage.
- Every plan keeps more than 70% margin at full use with the default profiles.
- The ledger counts tokens and keeps about a year.

## 16-20. Risks, acceptance, status

The token profiles are estimates. Live output length, repair rate and lane mix decide the real numbers. Payment fees and infrastructure costs are placeholders. The billing month uses the server clock in UTC. Live acceptance: over 30 days of real play, model cost per billable turn within 25% of the profile, and no plan below 75% margin at the 95th percentile of usage. Implemented and tested offline. Adopt.
