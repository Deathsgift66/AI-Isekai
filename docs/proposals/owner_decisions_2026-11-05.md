# Owner decisions, 2026-11-05 (binding; quote the decision ID in code comments, tests and records)

| ID | Issue | Decision |
|---|---|---|
| D1 | Debts after death | Debts pass to the deceased's estate, not to the heir personally. Settle them from estate assets before any inheritance is distributed. Death must not erase debt. The same rules apply to NPCs. |
| D2 | Absent-town simulation | The 400-day catch-up cap is rejected as a permanent solution. Use a deterministic, scalable catch-up: births, deaths, marriages, economics and deadlines all progress during an absence. A 20-year absence represents 20 years. |
| D3 | Story progression | Build a story and quest progression engine. Threads have prerequisites, milestones, consequences, branching, failure and alternative resolutions. They cannot simply expire. |
| D4 | NPC combat deaths | NPCs can die, surrender, flee, be injured or be incapacitated. Players and NPCs use the same combat mechanics, scaled by each one's capabilities. |
| D5 | Marriage demographics | Seed a varied initial population: married, single, widowed, divorced, engaged, and not interested. Relationships form over realistic periods, based on compatibility, circumstances and individual choice. |
| D6 | Laws and curfews | Laws apply to NPCs and to the player. NPCs may break laws; each violation needs plausible detection, enforcement, exemptions and consequences. |
| D7 | Authorisation ledger | Put a deterministic digest of the ledger into the verified history chain. Authorisation evidence must survive replay and be independently verifiable. |
| D8 | Unrecognised verbs | Players write naturally ("I pick the lock."). Do not require `/do` or "I try to". Use explicit intent classification with uncertainty handling and strict execution authorisation. |
| D9 | Patience and trust | Selling is not gated by patience (accepted). Fulfilled promises build reliability-based trust, and other legitimate actions (rescue, help, sustained kindness) can build trust too. Broken promises have consequences. |
| D10a | "Look around" | No paid model call is required for basic observation. The engine builds factual environmental context locally, and model narration is used only where it materially improves quality. No API spend until explicitly authorised. |
| D10b | Relatives mentioned in narration | A casually mentioned relative does not automatically become a persistent character. A relative established as real needs a persistent identity, relationships, history and proper world-state integration. Narration must never quietly manufacture contradictory family histories. |
| D10c | Co-author attribution | Do not rewrite pushed history. Evaluate the attribution and correct it prospectively and transparently. |

## Additional directives

- **Combat and quests are missing features, not defects.** Audit them as major feature-completeness issues and design them properly. Combat needs meaningful decisions, tactics, injuries, equipment, abilities, enemy behaviour, terrain and lasting consequences.
- **Storage.** Investigate the projected 0.7-1.0 GB per campaign at 120k-190k turns before accepting it as a storage budget.
- **Validation order.**
  1. One fully green combined suite on the exact integrated commit. Results from separate branches are not proof of integration.
  2. Re-run the sealed tests on that same commit.
  3. Implement the decisions above.
  4. Run 30k-, 120k- and 190k-turn campaigns on the final engine (120k is contractual, 190k is the engineering target).
  5. Independent adversarial tests using genuinely different scenario generators.
- **No new broad audit round** until the current integration has been finished and verified.

## Subscription model (owner, 2026-11-05)
- Tiers: Low 3 / Mid 4 / High 6 new campaigns per month. All campaigns share one subscription-wide AI allowance.
- Campaign history persists after the monthly reset. Regenerating a completed opening counts as a new campaign (no free rerolls).
- Inference costs are protected by per-turn limits, rate controls, bounded retries and monitored spend.
- Turns are capped per month by subscription, not by campaign. The highest ("extreme") tier allows at most ~5,500 turns a month across all campaigns. So one campaign takes about 22 months to reach the contractual 120k turns, and about 35 months to reach 190k.

## Genesis v1.2 rulings (2026-11-05)
The 12 rulings are recorded in the appendix of docs/proposals/world_genesis_v1.2.md: tiers and prices, G-OPEN thresholds, Goddess refusal, when the weakness is revealed, turn 0, credits, Genesis failure, play after the allowance runs out, classes never close disciplines, 24-month retention, no onboarding questions, and the proposed $200 evaluation budget (not authorised).
