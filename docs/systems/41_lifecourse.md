# 41 Lifecourse, Succession, Seasons and the PC's Heir (38A)

Phase 41 · Status: **Implemented, Tested, Integrated (offline)**

- **Modules:**
  - `lifecourse.py`
  - `offscreen.py` (the shared daily advance)
  - `turn.py`: `pc_fate`, `bedside`, `/rest`, `/mortality`
  - `mechanics.py` (delivering a wish; the season wait)
  - `referee.py` (the lethal flag)
  - `consequence.py` and `home.py` (lineage)
  - `consistency.py` (acts before a same-turn death stand)
  - `project.py` (`life`, `succession` kinds)
- **Rules:** `rules/lifecourse.json`
- **Tests:** `test_p41_lifecourse.py` (14)

## 1. Executive assessment

People age, fall ill, recover or decline, die, marry, have children who grow up and learn a trade, and leave their place to an heir. All of it runs inside the phase 40 daily advance, so the PC's town and a town caught up on return are the same simulation. A property test covers deaths, successions and births.

Fate is a pure function of the seed, the person and the day: a sealed tapestry that is computed, not stored. It is never rerolled when observed, and it changes only through what people do. The invariants that make loss fair are enforced in code and tested over simulated years.

## 2. Ideal player experience

The stallholder coughs on day 30, and by day 40 she is not getting up. The PC brings herbs, and she rallies for a while. When she is dying she asks for the PC, presses her late husband's comb into their hand and asks them to take it to her son. Word comes that she has died, and the town gathers at the graveyard. Her son takes over the stall, remembers what his mother said about the PC, and is moved when the comb arrives.

## 3. Invariants (tested)

| ID | Rule | Where |
| --- | --- | --- |
| L1 | Natural death only after a decline of at least 21 days (42 in gentle). The decline is visible (signals in the scene and `/inspect`; bedridden routine) and becomes talk. | `lifecourse.day`, `signal` |
| L2 | The window to act. The remedy given to the sick person is used over 14 days: recovery ×3, a named illness can be cured, and the chance of dying is halved. A healer in town helps (×1.5). | `lifecourse.day` |
| L3 | A goodbye. A dying person bonded to the PC gets a `last_wish` thread: a keepsake for their kin, or a goodbye. The bedside beat gives it when the PC is there. If they die first, the thread is "missed". | `_last_wish`, `bedside` |
| L4 | Lifecourse never wounds or kills by violence. | No damage events |
| L5 | At most 3 deaths, births and weddings a month per settlement among people not bonded to the PC. Bonded events always proceed. | `Cx.room`, `life_month` |
| L6 | `/mortality standard` (default; owner decision), `gentle` (elders only, double decline) or `off` (illness lingers, then lifts). | `mortality()` |

"Bonded" means acquaintance or closer, at odds with the PC, or holding an open promise with them.

## 4. Life in the daily advance

- **Age:** stored `born_day` for people born in play. For everyone else it is derived from seed, id and role (a widow is old; a child is a child).
- **Illness:** age-band onset rates, each illness with a remedy and a visible signal. The course runs ailing → bedridden (day 7, routine moved home) → dying (day 21) → death, at an age-band daily rate.
- **Births:** to partnered couples aged 20-40. The child has the family surname, `parents`, `children` on both parents, and `born_day`.
- **Growing up:** at 16 a child becomes an apprentice to a parent with a trade, working where the parent works.
- **Weddings:** come from phase 40 courtship and count toward L5.
- **Succession** (projector-checked kin):
  - The heir is the partner, else a grown child, else an apprentice.
  - The heir takes the role and routine; coin and stock pass through the trade ledger; the heir learns what the dead knew of the PC, as told.
  - Two grown children and no partner open one `inheritance` dispute thread, settled after 45 days.
  - A close friend who died without a wish given leaves the PC a keepsake (phase 36).
- **Widowhood:** the survivor's `partner` clears and `widow_of` is set.

### The seeded population's marital make-up (owner decision D5)

`seed.households` gives each adult (18+) of the starting town a status drawn by age from `rules/demography.json` `status_by_age`, on its own stream (`{seed}:demography`), so no draw of the main seed stream moves:

| Age | single | engaged | married | widowed | divorced | uninterested |
| --- | --- | --- | --- | --- | --- | --- |
| 18-24 | 0.56 | 0.10 | 0.28 | 0.01 | 0.01 | 0.04 |
| 25-34 | 0.20 | 0.06 | 0.62 | 0.03 | 0.04 | 0.05 |
| 35-49 | 0.08 | 0.03 | 0.68 | 0.08 | 0.06 | 0.07 |
| 50-64 | 0.04 | 0.01 | 0.60 | 0.22 | 0.06 | 0.07 |
| 65+ | 0.02 | 0.00 | 0.40 | 0.48 | 0.03 | 0.07 |

These are estimates for a pre-industrial market town (first marriage in the mid-twenties, about one adult in ten never marrying, widowhood common from the fifties), tunables until playtests say otherwise. A widow by role is widowed.

- **Married and engaged** people are paired among themselves, nearest in age within 15 years, never kin or sworn rivals of the seed ties; one left over takes a compatible single, else draws again among the unpaired statuses. Spouses get `partner` both ways and the past `wed_day` (they wed at 18-30). The elder of a betrothed pair holds a `court` agenda at stage `engaged`, courting since 90-300 days before the story, with a `wed_day` 20-150 days ahead. Both pairs are fond of each other (relate events, as the seed ties are).
- **Widowed and divorced** people carry `former_partner` {name, end: death or parted, day}: a history, not a person in the world, so it adds no entity and no relative to keep consistent (D10b).
- **Uninterested** people carry `disposition: uninterested` and never court or are courted.
- `offscreen.marital_status(state, npc)` reads all of this, and what play changes later (a wedding, `widow_of`), from canon fields.

Realised over 200 seeds (2,111 adults): single 12.6%, engaged 3.4%, married 53.5%, widowed 17.3%, divorced 6.1%, uninterested 7.0%. The rules' expectation is 14.1 / 3.6 / 58.9 / 12.2 / 5.0 / 6.3: pairing loses a few marriages, and widows by role add widowhood. Towns peopled on first arrival (`scale.populate`) are not yet given households.

## 5. Seasons of rest

`/rest season`, only at home or an inn, states its costs before the player confirms:
- gravely ill friends you will not be with;
- promises that will break;
- rent that will run out.

On "yes" the season passes as one turn (90 days, uninterrupted). The town advances day by day as always, so it equals ordinary play. "While you rested" gives the five most important changes: deaths, illness, weddings, successions, births, lost room and lapsed promises, ranked by the PC's bonds.

## 6. The PC's own life (owner decision)

The PC can die only of a risk the player confirmed, and only in standard mortality. Otherwise the floor holds at 1 hp.

On death:
- **The heir:** a new PC of the same family appears at the PC's room (or where they fell) and play continues as them.
  **Ruled 2026-11-22 (C3 in `DECISIONS.md`), not yet built:** no family relationship may be invented to produce an heir; the
  heir must be someone already established. With no eligible heir: an epilogue and a read-only campaign. Today
  `heir_events` always creates the heir; the edge case is specified and tested before that changes (stage 3).
- **Inheritance:** they get the purse, pack, keepsakes and room.
- **Family stories:** up to 150 of the PC's beliefs are learned "as told".
- **Name:** the family's reputation passes at half weight per generation (`lineage`).
- `pc_id` switches after the commit.

Model text never decides any of this.

## 9. Integration

- Off-screen life (40): one advance, with agendas, trade, news and catch-up.
- Relationships (15) and promises (14, 24).
- Conditions and healers (32).
- Home and keepsakes (36).
- Consequences (22).
- Referee (3), agency and confirmation (21), consistency (20).
- Codex threads (31), chronicle (33), inspect (37).

## 15. Testing

- **Invariants over two simulated years**, three seeds per mortality mode, with stressed illness and birth rates:
  - L1: no death without the decline (gentle: elders only; off: none);
  - L3: every bonded dying person has a wish;
  - L5: the cap is never exceeded for the unbonded;
  - L4: no wounds.
- **Chunking:** 300 days with deaths, successions, births and recoveries, in one span or four uneven ones, gives the same world.
- A remedy treats and can cure.
- Succession keeps the shop, widows the partner, and passes the stock; the projector refuses non-kin.
- Children are born, named and parented, and grow into apprentices.
- Two grown heirs dispute exactly once, then settle.
- **Bedside and delivery:**
  - a dying friend hands over the keepsake, giving it to the kin fulfils the wish, and it replays;
  - without kin it is a goodbye, the death reaches the PC as a beat, and nothing is "left" after a goodbye.
- **Settings:** `/mortality`; `/rest season` refused at the market, confirmed at the inn, the season passes with a summary, no gap in the town's days, and it replays.
- **PC death:** the unconfirmed blow leaves the floor; the confirmed one kills; the heir inherits, the lineage is half weight, play goes on, and it replays.

## 16-20. Risks, roadmap, status

Grief can feel manipulative. Our answer is that the signals, the window and the goodbye are always there first. Moving to kin in another town needs kin elsewhere: today kin are born where their parents live.

Acceptance: 0 bonded deaths without the signal window; over 70% of players with a dying friend reach the goodbye. Implemented and tested offline. Adopt.

## Round 4 decisions: refilled trades, newcomers, old age, lapsing threads (G7, G9, G12)

* G7 (`rules/lifecourse.json` `refill`): each week a vacated essential trade (`essential_trades`, one per site kind in `seed.ROLE_BY_SITE`) goes to a living apprentice of `apprentice_min_age` or more (`life` step `took_trade`, news line). On the first of each month, if the settlement's living adults (not children) number fewer than the people it was seeded with (everyone recorded for it who was not born or did not arrive in play), a newcomer arrives with chance `newcomer_chance`: a `create_entity` event built by `scale.newcomer` (a pure function of seed, settlement, id and day), who takes a vacated trade first and may join a faction of the town (`newcomer_faction_chance`). At most one per settlement per month. Measured over 100 years of season rests (seeds p2, p3, w1), the 10-12 person home city was 0, 3 and 1 people at year 100 before and is 13, 12 and 17 after, with the innkeeper and the smith filled.
* Role changes keep a person's age: a seeded person's age comes from their role until `born_day` is stored, so `_grow`, `_graduate` and `took_trade` store `born_day` (a `life` change) before the role changes.
* G9 (`old_age_onset`): illness onset per year follows a piecewise-linear curve from age 65 (0.08 at 65, 0.2 at 75, 0.5 at 85, 1.0 at 95), never below the band value. Death still needs the usual decline, so the longest-lived person in a 60 year run falls from 111-121 to the low 100s at most.
* G12 (`rules/agency.json` `thread_lapse`): a seeded main thread (anchor want, regret or left_behind) that is still open with clock 0 when its `deadline_t` passes (or `personal_days` / `regional_days` after planting, for threads seeded without one) closes with a `thread_update` to `missed`, a town-talk line, and a `/chronicle` entry. The PC is a participant of the event.
