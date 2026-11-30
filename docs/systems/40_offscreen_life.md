# 40 Off-screen Life (38D)

Phase 40 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `offscreen.py`, `texture.py`, `turn.py` (`Game.offscreen`, `apply_offscreen`), `project.py` (`agenda`, `advance` kinds), `narration.py` (`ambient`), `play.py` · Rules: `rules/agendas.json` · Tests: `test_p40_offscreen.py` (14)

## 1. Executive assessment

Everyone in the world is busy with their own life, and none of it costs a model call. One pure function advances a settlement day by day. It runs trade and personal agendas: saving for an improvement, courting, feuding, mending a quarrel, opening a stall. The near tier (the PC's town, every turn) and the far tier (a town the PC returns to, caught up on arrival) are the same function. A property test confirms that one long advance equals many short ones. Completed steps that are newsworthy become town talk, so the player hears that the baker got his new oven.

## 2. Ideal player experience

You leave Marwick for a week. On your return, the stallholder has a covered stall and more on her table. The porter has opened a stall of his own at the market. The talk at the inn is that the smith and the widow are to be wed, and two apprentices had words in front of everyone. None of it waited for you. All of it can be seen, asked about and traced to events with their true dates.

## 3. Level of detail

| Tier | Who | How simulated | Model calls |
| --- | --- | --- | --- |
| Stage | Present with the PC | Speech plans, decisions, narration | The turn's narration |
| Near | The PC's settlement | `advance` every turn over the days since `sim_day` | 0 |
| Far | Other peopled settlements | `advance` on arrival over every day since they were left, events at their true times | 0 |
| Dormant | Unvisited settlements | Peopled on first arrival (phase 27) | 0 |

- **Promotion.** `Game.offscreen` runs right after peopling and before routines and arrivals, so a returning PC meets a settled present.
- **Demotion.** Demotion is simply not advancing. The settlement's `sim_day` stays put until the next visit.
- **Catch-up cap.** At most `max_catchup_days` (400). Beyond that the oldest days are skipped, which is the only place where near and far differ.

## 4. Agendas

| Agenda | Who (needs; trait weights) | Steps | Completion |
| --- | --- | --- | --- |
| Save for an improvement | Traders; caution, pride | Coin from trade accumulates | Pays the cost; an improvement from the role's list (+2 stock capacity each) |
| Court | Unpartnered, free and inclined (D5); warmth, sociability | A meeting about every ten days: it may warm either heart, or sour the match | Betrothal after months, then a wedding on the day set (D5, below) |
| Feud | Holds a grudge; pride, temper | Daily chance: resentment +1 both ways; first quarrel is news | Both at full resentment: they no longer speak |
| Mend | Holds a grudge; warmth, low temper | Daily chance: resentment −1, returned by chance | Both at 0: made up |
| Open a stall | Non-traders, if the town has a market; assertiveness, low caution | Coin accumulates | Pays 20; becomes a stallholder working at the market |

How agendas run:
- **Choosing:** a person without an agenda takes one with a daily chance of 0.12, weighted by traits among the agendas that fit them now.
- **Giving up:** an agenda is abandoned after 60 days, or when its target is gone.
- **The log:** past agendas are kept in a short log, so nobody courts the same person twice or feuds with someone they have mended with.
- **Determinism:** every roll is a pure function of the seed, the person and the day. People in the cells (phase 39) do nothing.

### Courtship over months (owner decision D5)

The seed no longer makes every adult single, and courtship no longer completes in days (the day-90 wedding wave, SIM-15: 83-100% of adults wed by day 90 in five of five seeds at 4df03e8). Tunables are in `rules/demography.json` `courtship`.

- **Who courts:** nobody married, betrothed, already courting, in mourning (`mourning_days` after a partner's death), or not interested in marrying (`disposition`). The target must be free the same way. A courtship begins at about `start_yearly` a year for someone fully inclined. Inclination is individual: by history (single 1.0, divorced 0.5, widowed 0.35, uninterested 0) and temperament (warmth, sociability, caution).
- **Whom:** among the eligible, weighted by the square of compatibility (`offscreen.compatibility`, 0..1): temperament closeness on five axes (0.4), shared values where recorded (0.2), and circumstances (0.4: wealth closeness, age closeness, how the two trades sit together).
- **Meetings:** about one in ten days. A meeting may warm the courter (more likely the better they suit), may be returned (the other's warmth, compatibility and inclination), or may sour the match (`sour_per_meeting` × (1 − compatibility)).
- **Betrothal:** both at full affection and the courtship at least `courtship_days` long, from 90 days for a perfect match to 365 for none. The agenda then carries `stage: engaged` and a `wed_day` 45-180 days ahead, 60 days later for a couple with under 20 copper between them. A betrothal is news ("are to be wed").
- **Wedding:** on or after `wed_day`, L5 permitting: partners both ways, news "were wed". A courtship is given up after 540 days, or when either is matched elsewhere or gives their heart to someone else; a betrothal is never given up by time.

Measured over five seeds (the engine's own advance in 30-day spans, applied through `apply_offscreen`): the married share of adults was 0% at seed, 88% at day 90 and 95% at day 730 before; it is 54% at seed, 58% at day 90 and 58% at day 730 now, with three weddings in ten town-years.

## 5. Decisions

1. **One function for near and far.** `advance(state, town, d0, d1)` keeps working views (stock, agenda fields, feelings) across the days and emits ordered proposals:
   - `agenda` events (a `relate` follows a step and is caused by it);
   - one `economy` summary per trader for the whole span, so a long absence is not thousands of events.
2. **The projector is narrow.**
   - An `agenda` event changes only the person's agenda fields (`agenda`, `agenda_log`, `improvements`, `role`, `routine`, `partner`).
   - It may set the target's `partner` only as a match.
   - It may change `role` only when a stall opens.
   - `advance` moves a settlement's `sim_day` forward only.
3. **News by newsworthiness.** The score is salience × people affected × novelty, where novelty is reduced if the same person had the same news within 30 days, including news earlier in the same span. Scores at or above 1.5 become a local `news` claim at the person's home, held by those involved. From there the phase 19 rumour machinery (and drift, phase 35) carries it.
4. **Trade moved here.** The phase 19 daily trade is now part of `advance`. It no longer stops at three days, and improvements raise the stock cap.

## 7. Texture packs (owner decision: on, live provider only)

`texture.prepare(game)` runs after a scene is shown, in the CLI, never inside a turn. It makes a pack of up to three smells, sounds and overheard lines for the PC's town. The pack is built from canon facts only: the town, its sites, the trades of its people, the season, and true news in its talk.

Every line passes:
- the meta-leak and id screens;
- the player's forbidden lines;
- the agency screen (nothing the PC does or feels);
- the invented-name check;
- a 140-character cap.

Lines that fail are dropped, and the pack is stored in meta, outside canon, keyed by a digest of the facts and the presentation version. A changed town gets a fresh pack.

The narrator receives the lines as `ambient`, which the budget trims first, and may borrow one as texture, never as fact. Offline play makes no packs. The cost is about $0.0005 per pack and is tracked in `texture_cost_usd`. The Batch API was considered and not used: at this price the saving does not justify the extra moving part.

## 9. Integration

- Autonomy (16) and the cells (39).
- Trade and talk (19), drift (35).
- Relationships (15) and personality (13).
- Scalability and peopling (27).
- Narration contract and budget (1, 26).
- Codex and chronicle (31, 33), through ordinary events.

## 15. Testing

- Property test over four seeds: a 90-day advance equals five uneven chunks, comparing stock, agendas, logs, improvements, roles, partners, routines and feelings.
- Agendas are deterministic and change the world: improvements, matched partners on both sides, news about townsfolk.
- An improvement raises stock capacity.
- Opening a stall makes a trader working at the market.
- The projector refuses scope violations and backwards advances.
- A town is not simulated while the PC is away and catches up on return at true times, with no gap.
- News becomes town talk.
- Newsworthiness favours novelty within a span and across spans.
- A three-day wait makes at most one model call.
- Texture packs: none offline; screened lines only; nothing canon written; cached by digest; reach the narration request.
- Replay is identical throughout.

## 16-20. Risks, roadmap, status

Feuds and courtships run on the same clamp as all relationships (±3), so they resolve within weeks. Moving to kin, retiring and handing over arrive with lifecourse (phase 41); faction-driven plans arrive with phase 43.

Acceptance: returning players can name a change in a town, with 0 extra model calls per turn. Implemented and tested offline. Adopt.
