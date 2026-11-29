# 14 Psychology

Phase 14 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `psychology.py`, `speech.py`, `mechanics.py` (`buy`, debt repayment), `turn.py` (obligation events), `seed.py` (trader stock), `intent.py` (`buy`, goods) · Rules: `rules/psychology.json`, `rules/economy.json` · Tests: `test_p14_psychology.py` (5)

## 1. Executive assessment

Emotion (6) and personality (13) shape how NPCs feel and sound; this phase gives them reasons to act. Each NPC has goals derived from canon, and requests from the player are decided by a transparent weighing of goals, relationship, current feelings, temperament, cost and a little seeded variation. Decisions that change the world become events: a sale moves coin and goods, a loan moves coin and creates a debt, an agreement to keep quiet becomes a promise the NPC can later break.

## 2. Ideal player experience

Buy bread and the coin and loaves change hands at the posted price; try when the stall is sold out or your purse is empty and you are told so. Ask a friend for a loan and they lend it, expecting it back within a week; ask someone you hit yesterday and they refuse and say why, in plain terms. Repay and the debt is cleared. Ask someone to keep a secret and whether they agree depends on who they are and how they feel about you, and the promise is real.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| NPCs agree to anything | Utility below threshold declines; costs (share of their coin) weigh against |
| NPCs refuse arbitrarily | Positive goal and relationship terms; trade accepted unless feelings run strongly negative |
| Emotion as dictator | Feelings are two weighted terms among many; a grateful but poor NPC can still decline a large loan |
| Unexplained decisions | Top contributing terms rendered as plain reasons ("has not forgotten what the PC did") |
| Payments taken without consent | Buying is the player's explicit choice at the asking price; loans and promises arise only from the player's own request |
| Infinite stock and free goods | Traders seeded with stock; transfers obey conservation and inventory bounds |

## 4. Decisions

1. **Goals are derived, not authored per turn**: livelihood (role), safety, keeping one's own secrets, belonging (faction), and value-implied goals for major NPCs.
2. **One decision function for all requests** (sell, lend, keep_secret, help) with weights in rules, so behavior is tunable and testable without code changes.
3. **Obligations are canon open items** (debts and promises), which pacing (4) interrupts on, opportunities (3) surface, and consequences (22) will enforce.
4. **Services have no stock** (meals, rooms, repairs); goods do.

## 5-8. Components and data

`goals`, `request_kind`, `decide → Decision{request, choice, score, reasons, say, conflicted, events, item, qty}`. Speech plans gain `decision`; `decide` act. Placeholders `_debt` and `_promise` become `promise` events at staging. Rules: request patterns, weights, acceptance thresholds, loan terms, reason phrases; economy: `stock_goods`, `services`, `stock_range`.

## 9. Integration

Uses relationships (15), affect (6), personality (13), economy (19 will make prices dynamic). Autonomy (16) will let NPCs pursue goals off-screen; social intelligence (17) adds bargaining and deception; consequences (22) handle overdue debts and broken promises.

## 10-20. Examples, persistence, performance, cost, security, testing, risks, roadmap, acceptance, status, recommendation

Examples in section 2. Decisions are deterministic per seed and turn; events replay. Constant-time scoring. No model calls; a decision adds about 20 tokens to a speech plan. Tests: goals from canon; buying with stock and purse limits; a loan creates a debt and repayment fulfils it; warm versus angry decisions differ with plain reasons; a promise to keep quiet. Risk: weights are authored; live evaluation should check that refusals and acceptances feel motivated. Live acceptance: blind raters judge at least 85% of sampled NPC decisions as consistent with what they know of the character. Implemented and tested offline. Adopt.

## Round 4 design decisions (G6)

A request that conflicts with what the NPC holds dear or dreads gets a negative term in `decide`: `rules/psychology.json` `veto` maps each request kind to values and fears that oppose it (`value_conflict` and `fear_conflict`, each -0.6). Only NPCs with a psychology profile (major NPCs) are affected. A friend usually declines, a close friend declines when a value and a fear both conflict, and a maximal friend still helps; the reason reads "hold to their own values" or "fear what it could bring". Sales are exempt.
