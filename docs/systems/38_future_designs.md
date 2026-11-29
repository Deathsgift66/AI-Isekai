# 38 Future Systems, v2: Lifecourse, Language, Justice and Factions, Living Off-Screen

> **Status: design rationale for phases 39-43, all built.** Implementation status is in `STATUS.md`; where the build differs from this text, the phase document and the code win. Names changed in the build:
>
> | Design name | Built name |
> | --- | --- |
> | `rules/customs.json` | `rules/language.json`, `customs` section |
> | `rules/faction_plans.json` | `rules/factions.json` |
> | (town watch rules) | `rules/watch.json` (phase 39) |
> | `rules/agendas.json` | `rules/agendas.json` (unchanged; phase 40) |
> | `rules/lifecourse.json` | `rules/lifecourse.json` (unchanged; phase 41) |

Status: **Built** as phases 39-43: the watch (`39_watch.md`), off-screen life (`40_offscreen_life.md`), lifecourse (`41_lifecourse.md`), language and customs (`42_language_and_customs.md`) and faction strategy (`43_factions.md`). Each phase document records where the build differs from this design. Owner decisions taken: standard mortality by default (gentle and off available), PC death only through a confirmed risk with play continuing as an heir, framing allowed and detectable, texture packs on only with a live provider, and tongues by region with travellers' trades bilingual.

## 0. Why these four were hard, and the shared answer

Each idea, in its usual form, breaks a rule the engine lives by:

| Idea in its usual form | Rule it breaks |
| --- | --- |
| People die off-screen at random | Player agency and trust: a loss you could not see coming and could not touch feels like the game cheating |
| The model writes dialect and foreign speech | Code owns truth: invented words and meanings cannot be checked against the world |
| The model plans faction moves | No model writes canon; the plans would be unbounded, unreproducible and costly |
| A model call per NPC to live their day | The cost model: about 0.7 calls per turn and about 90% plan margins |

The shared answer has four parts:
1. **Code decides what happens**, from typed rules and seeded randomness.
2. **The player can always perceive what is coming**, through signals they can notice and act on.
3. **The model only voices what the player is present for**, through the narration contract it already uses.
4. **Everything is an ordinary event**, so replay, causality, the Codex, the chronicle and `health()` work unchanged.

Signals and agency are the design principle these systems add: *nothing that matters to the player happens without a perceivable signal and a window in which they can act on it.*

---

## A. Lifecourse: aging, birth, illness, death, inheritance (DS-12)

### A1. What it should feel like

- **Day 30:** Old Maren at the well coughs. On day 40 the stallholder mentions she is not getting up any more. The player brings a healer: she rallies for a season, then declines again. When she dies she asks for the player, and asks them to take her late husband's ring to her son in Nodenwick.
- **The funeral:** half the town is there, along with people the player has only heard of.
- **The son:** he takes over the well rights; he remembers the ring. Five in-game years later his daughter runs the well, and calls the player "the one who brought Grandmother's ring".

### A2. Invariants (enforced in code, tested)

| ID | Invariant |
| --- | --- |
| L1 | **No unforeshadowed loss.** A person bonded to the PC (stage acquaintance or closer, or an open promise, errand or thread with them) can die of natural causes only after at least `decline_days` (21) of decline in canon. The decline is perceivable when present: their condition and changed routines. It travels as talk when the PC is away. |
| L2 | **A window to act.** During a decline, care is possible and matters: a healer's treatment and remedies shift the outcome; a cure is possible for named illnesses with a known remedy. |
| L3 | **A goodbye.** A dying bonded person is given a last request (a typed "last wish" need, using phase 24 machinery) and, if the PC is in the settlement, a bedside scene beat. |
| L4 | **Violence is not lifecourse.** Lifecourse never kills by violence; killings stay with consequences, the watch and threads. |
| L5 | **A soap-opera cap.** At most `max_major_life_events` (3) per settlement per in-game month (deaths, births, marriages, departures), ranked by the PC's bonds so that what matters to the player is never crowded out. |
| L6 | **Tone is the player's.** `/mortality off | gentle | standard`. Gentle (the default) allows natural death only for elders and after twice the decline length. Off simulates aging and succession without deaths. |

### A3. The life tapestry: deterministic, sealed and changeable

Each person has a *tapestry*: their life events drawn once, at seed or population, from `seed:life:<id>`, and stored as `schedule` rows (phase 16) with `cancel_if` conditions. Examples:
- illness onset at age 71, which a cure cancels;
- a marriage at 29, conditional on a partner relationship at "close";
- a move to kin, conditional on kin existing.

The future is fixed, so replay is exact and nobody's fate is rerolled when observed. It is also changeable through the player: a cure, a match-making, or moving someone into the PC's home cancels or reschedules rows by ordinary events. The tapestry is invisible; only its signals are perceivable.

The hazard model is an age-band table in `rules/lifecourse.json`:

| Age band | Yearly illness onset | Recovery chance per treated month | Partnership formation (if close) | Births (partnered, 20-40) |
| --- | --- | --- | --- | --- |
| 0-15 | 1% | 70% | | |
| 16-39 | 2% | 60% | 35% | 20% |
| 40-59 | 4% | 45% | 15% | |
| 60-74 | 8% | 30% | | |
| 75+ | 15% | 15% | | |

Death is never drawn directly: it is the end of an untreated or failed decline.

### A4. Succession, inheritance and the next generation

- **The `succession` kind.** It is projector-checked: the heir must be kin, a partner or an apprentice, and alive. It moves role, home, stock, debts owed to the dead and keepsakes. The shop continues, run by someone with a relationship to the old owner and memories of the PC (the heir's beliefs are seeded from the deceased's claims about the PC with a "told by" route, so reputation carries over and is softened).
- **Disputed inheritance.** When two heirs qualify, a typed `inheritance dispute` thread appears. It is a ready-made emergent story the player can mediate, using the phase 17 social machinery.
- **Things left to the PC.** If the deceased's bond with the PC was close, the most meaningful item goes to the PC as a new keepsake (phase 36), with its story.
- **Life stages.** Child, youth, adult and elder are derived from `born_t`. Routines, roles and speech registers change with the stage (phase 2 voice cards gain a stage modifier). Apprentices advance by the phase 23 practice rules applied to NPCs.

### A5. Time that can span years

Ordinary play advances about 1 in-game day per 8-12 turns, which is too slow for generations. The engine therefore supports **seasons of rest**:
- `/rest season` at home or an inn, confirmed (phase 21).
- **Analytical advance:** fire the tapestry rows in the window in order; settle the economy in weekly steps with carried stock (the group 4 fix); spread talk; let memories fade (phase 7, already a pure function of age); advance agendas (part D).
- **"While you were away".** The phase 8 return diff becomes a ranked summary: the five most important changes, ordered by the PC's bonds, plus anything touching their home, debts or threads. It is rendered by template, or by one express call if the owner enables it.
- **Guards.** At most one season per jump. No jump with an open bonded decline unless the player confirms "I will not be there". A jump is refused during an open errand deadline unless the player accepts breaking it.

### A6. The PC's own life (owner decisions)

The PC ages and keeps their scars. Owner choices:
- **Permadeath with an heir PC.** The heir inherits the home, keepsakes, and reputation at 50%; the Codex becomes "family stories" with "told by" sources.
- **Death as an injury floor.** The PC is carried home grievously wounded.

The default is the floor until the owner decides.

### A7. Tests (planned)

- Tapestry determinism and replay.
- Invariant property tests: generate 1,000 campaign-years and assert:
  - no bonded death without a decline of at least 21 days;
  - every bonded death had a last-wish need;
  - the soap cap is never exceeded;
  - gentle mode allows only elders.
- A cure cancels a scheduled death.
- Succession keeps the stall open and carries the debts.
- A disputed inheritance spawns exactly one thread.
- A season jump equals day-by-day simulation of the same rows (oracle test).

### A8. Risks

Grief can feel manipulative. Answer: the player always had the signals and the window, and the goodbye is offered, not forced. Long jumps can hide too much. Answer: one season at a time, plus the ranked summary.

---

## B. Language, comprehension and customs (DS-17)

### B1. What it should feel like

- **Arriving:** the player arrives in the river delta where people speak Lowmere. The ferryman's words come through as tone and gesture, plus the one word they know, "brennach" (bread).
- **Learning:** after a week of trading at the market they catch the gist. After lessons with the bilingual innkeeper they follow conversations.
- **Misunderstanding:** early on they misheard "the bridge is closed" as "the bridge is close". They believed it, and paid for it.
- **Customs:** in the delta, refusing a host's tea is an insult and haggling is expected. The Codex has a "Customs you have learned" page.
- **The premise:** the isekai mystery remains. Why did the PC wake up speaking the city's tongue?

### B2. The key move: comprehension is filtered on structured plans, not prose

The model never invents a language. Speech already flows as a structured *speech plan* (act, topic, claims, say, voice) before any prose exists (phase 2). The comprehension filter runs on that structure, in code, before the narrator sees it:

| PC rank in language L | What the narrator receives for an NPC speaking L | What canon the PC gains |
| --- | --- | --- |
| 0 | Act family (greeting, refusal, question, warning), tone, gestures, plus up to 2 lexicon words the PC knows with their glosses | Nothing; `tell` events to the PC are suppressed |
| 1 (gist) | Act, topic noun, numbers and names | Claims at confidence 0.5; a deterministic misgloss chance (below) |
| 2 (working) | The full content of `say` without idiom or nuance; lies are not flagged as unusual | Claims at normal confidence |
| 3 (fluent) | Everything, including the idioms and humour markers in the voice card | Everything |

Because the narrator is given only what the PC understood, it *cannot* leak the rest. The phase 12 secret screen still runs as a second guard.

### B3. Languages as data

- **Lexicon.** Each culture (`names.py` already derives cultures and phonology from the seed) gains a lexicon of about 200 concept words generated from the same phonology: bread, water, bridge, closed, danger, friend, thief, the numbers 1-20, greetings and courtesy words. Words are deterministic per seed and culture.
- **Validation.** Narration may write foreign words only from the lexicon and only when the plan includes them, so the phase 2 sociolect validator generalises. A foreign-looking token not in the lexicon is the `unknown_term` finding (block). Accents are described ("vowels long and flat"), never spelled phonetically.
- **Literacy.** Signs, letters and notices have a language. `/inspect` shows them filtered by rank (rank 0 shows the script only; rank 2 shows the text).

### B4. Learning, by four routes

1. **Conversation practice:** 1 point per hour-clocked conversation in L (the phase 23 clock).
2. **Immersion:** 1 point per day spent in a settlement of L, at most 7 per week.
3. **Teaching:** a bilingual NPC teaches to rank 2 (phase 23 `teach`, role-agnostic for languages).
4. **Words by exposure:** a lexicon word heard 3 times in a plan where code knows its referent (prices name goods, greetings are greetings) is learned and shown in the Codex under "Words you know". The player can use known words, and the intent parser accepts them.

Thresholds reuse phase 23 ranks; ranks 0 to 2 take about 2 to 3 in-game weeks of active immersion.

### B5. Misunderstanding as gameplay, deterministic and fair

At rank 1, each heard claim has a misgloss chance (default 15%). The PC then learns a *derived* claim, false, with a flipped polarity or a swapped number or noun, from a fixed list of confusable pairs per lexicon ("closed" and "close", "three" and "thirty"). It is the same machinery as rumour drift (phase 35, `derived_from`), so causality can later explain the mistake. The misgloss happens only when the same rule would let a real person mishear, never on a word the PC already knows.

### B6. Customs as norms, with observation and repair

`rules/customs.json` holds, per culture, a set of typed norms:
- greeting form;
- hospitality (refusing food or drink, leaving early);
- bargaining (expected or rude);
- honorifics by rank;
- gift taboos;
- touch;
- religious observances by time of day;
- public conduct.

Each norm has:
- a **detector over intent and events, not prose:** for example "player refused a hosted offer", "bought without haggling", "addressed a rank-2 person by first name";
- **effects:** respect and affection deltas and a "rude" or "gracious" deed (phase 22);
- a **salience:** whether others notice.

Learning has three channels:
- *Witnessing* the norm practised (the phase 7 perception of NPC acts) teaches it.
- *Being corrected* teaches it: the offended NPC's plan includes "explains the custom", as a tell of a custom claim.
- *Teaching* teaches it.

Learned customs appear in the Codex and one line goes into the narration context ("Here, a guest accepts the first cup"), so the narrator can show the customs without inventing new ones.

**Repair:** an apology within the scene that names the custom halves the penalty (phase 15 apology rule, specialised).

### B7. Tests (planned)

- A rank-0 plan reaching the request contains no claim text.
- Rank 0 learns nothing from a tell.
- Rank 3 passes everything.
- An invented foreign word is blocked.
- A misgloss is deterministic, derived and false, and never touches known words.
- Practice, immersion and exposure raise rank and vocabulary by the expected amounts.
- A custom breach is detected from intent with the right penalty; an apology halves it; witnessing teaches the norm.

### B8. Risks

Frustration at rank 0. Answers: traders and innkeepers everywhere speak the common tongue; gist arrives within days; misgloss is rare and always explainable afterwards. Customs gotchas feel unfair. Answer: the first breach of a norm is forgiven with an explanation (a "foreigner's grace" per norm, per settlement).

---

## C. Justice and factions: the watch first, then institutions with plans (DS-18)

### C1. One justice engine for everyone

The mystery engine (phase 34) already turns a crime into a case: a fixed truth, clues held by people or found at the scene, and accusation judged on evidence. The watch is that engine applied by an institution to every crime, the PC's and NPCs' alike:

- **Report.** When a crime happens (theft, assault, burglary), the victim and witnesses *may* report it. The chance depends on their trust in the watch, their fear of the culprit and their relationship with the culprit. The watch only knows what was reported or what its own members perceived.
- **Investigate.** The case's clues are the same claim types. A watch investigator (a watch NPC on a schedule) visits witnesses and the scene over days; each visit is a code step that may move clue claims into watch beliefs. Investigation speed depends on the captain's diligence (traits) and the watch's workload (open cases).
- **Charge.** When the watch's evidence against someone reaches the phase 34 threshold, a warrant is issued (a claim, public). Watchmen who meet the suspect act on it.
- **Respond.** A ladder by severity and record: warning, fine (`transfer` to the watch purse), confiscation, a night or more in the cells (time passes, with a confirmation per phase 21), banishment (phase 20 access).

**Counterplay, all through existing systems:**
- pay or argue (a `persuade` check against the evidence the watch actually holds, so innocence and alibis matter);
- bribe (a trait-based check with a corruption risk deed);
- flee (a chase family, after which flight is itself a deed);
- clear yourself by bringing evidence (give the watch a clue the PC holds, which transfers belief);
- frame someone (plant evidence: a false claim with a fixed truth flag; possible, risky, and detectable by later clues).

Every watch action against the PC is an NPC act resolved by rules. The PC is never made to confess or pay without their input; refusing is a choice with consequences.

**NPC-on-NPC crime gets the same treatment:** a thief in the market is arrested days later with no PC involvement. The world has justice whether or not the player is looking. The player may help, as a witness, an informant or eventually a deputy (faction rank).

### C2. Institutions with resources, goals and typed plans

**Faction state:**
- treasury;
- members (NPCs with ranks);
- influence per settlement (0-100);
- assets (stalls, routes, offices);
- relations with other factions (−100 to 100);
- goals from seed and rules, each with a weight;
- `pc_salience`: how much the faction currently cares about the PC, raised by the PC's deeds affecting it.

**Plan library** (`rules/faction_plans.json`): typed plans, each a small graph of steps. Every step has:
- preconditions over canon;
- a duration;
- costs (coin, members' time);
- effects as existing event kinds (economy price and stock, transfer, relate, claim, move, status_change, schedule);
- visibility (who perceives it);
- a signal (what talk or sight foreshadows it, at least one step ahead);
- counters (which player actions cancel or weaken it: exposing a claim, a persuade check on a member, sabotage through an attempt family, buying out an asset).

Examples:

| Plan | Steps |
| --- | --- |
| Corner the bread market | Buy grain futures (signal: carts at the guildhall); lean on a rival baker (relate and threats); raise prices (economy); quietly sell to the hungry at a premium |
| Win the council seat | Gifts to council members (transfers); a public endorsement (claim); discredit the rival (spread a derived false claim, phase 35); the vote (a scheduled event, resolved by influence) |
| Retaliate against X | Warn (a tell); sabotage (an attempt against X's assets); expel (access rules); feud (a mutual relationship spiral) |
| Recruit the PC | Approach (an offer through phase 24 offers); test (an errand); induct (rank) |

**Selection:** each faction acts weekly in world time. It scores feasible plans by goal weight × feasibility × opportunity × (1 − risk), with seeded tie-breaks. **Escalation is bounded:** the PC becomes a target only when `pc_salience` passes thresholds, and responses scale through the ladder (warn before harm). Factions never directly kill the PC; harm goes through the same referee and consequence rules as everything else.

**The model's role:** it narrates the visible steps and the signals. It may fill typed *slots*, for example the wording of a public endorsement, which code validates for names (phase 20) and for claims (no new facts). It never chooses a plan, a target or an effect.

### C3. Politics as emergent structure

- **Offices** (council seat, watch captain, harbourmaster) are assets with holders and terms.
- **Succession to offices** uses part A and votes resolved by influence and relations.
- **Laws** are per-settlement rules (curfews, tolls, banned goods) in `rules/law.json`. They change only through a "pass a law" plan step, so the world's rules can shift through politics while each change remains an auditable event that `consistency.py` enforces from that moment on.

### C4. Tests (planned)

**Watch:**
- An unwitnessed crime is never pursued.
- Reports depend on traits and relationships.
- Investigation converges to the phase 34 threshold on the true culprit and never on an alibied person, unless framed.
- The ladder escalates with record.
- Bribery is a check, not an automatic success.
- NPC-on-NPC cases close without the PC.
- Refusing to pay creates a warrant and never forced payment.

**Factions:**
- The same seed gives the same plans.
- Preconditions are enforced, and steps use only the declared event kinds.
- Every harmful step to the PC had a signal at least one step earlier.
- Each counter cancels its step.
- `pc_salience` thresholds gate targeting.
- A law change is enforced from its event onward and not before.

---

## D. Living off-screen without a model call per person (DS-01 to DS-03)

### D1. What it should feel like

Everyone is busy with their own life. The baker saves for a second oven and gets it in autumn. Two apprentices fall out over a girl and stop speaking. The ferryman moves to his sister's town after his wife's death (part A). None of it waits for the player; all of it can be learned, asked about and explained.

### D2. Level of detail with promotion and demotion

| Tier | Who | How simulated | Model calls |
| --- | --- | --- | --- |
| Stage | Present with the PC | Full speech plans, decisions and narration | The turn's narration call |
| Near | Same settlement | Each time advance: routines, needs, trade, bonds, health, agenda steps | 0 |
| Far | Other peopled settlements | Analytical advance on observation or on a season jump, committed as events with their true times (as phase 22 surfaces thefts) | 0 |
| Dormant | Unvisited settlements | None; peopled on first visit with a backstory consistent with world time (part A tapestries started in the past) | 0 |

**Promotion and demotion:**
- *Promotion.* When the PC approaches (on the road to a town), its far state is advanced to now before arrival, so the arrival sees a settled present.
- *Demotion.* Leaving a town stops per-turn simulation; its next observation advances it analytically. The two are equivalent, which property tests verify against the near-tier simulation.

### D3. Agendas: personal plans in the same typed form as factions

Each person holds one or two agendas from `rules/agendas.json`:
- save for X;
- court Y;
- feud with Z;
- learn a trade;
- move to kin;
- pay off a debt;
- open a stall;
- retire and hand over;
- mend a friendship.

Agendas are chosen by the phase 14 decision function from goals and traits: cautious people save, proud people feud, warm people court and mend. Each step is a dice-gated event with preconditions, such as a "court" step that is a relate event between two NPCs when both are free in the evening. Agendas create the **news** of the world. A newsworthiness score (salience × number of people affected × novelty) decides which completed steps become talk (phase 19, with drift from phase 35). That is how the player hears that the baker got his oven.

### D4. Where model calls are worth their cost

1. **On-stage narration:** already paid.
2. **"While you were away"** (A5): at most one express call per long absence, optional; there is a template fallback.
3. **Optional texture packs via the Batch API:** between sessions, at batch prices, a short pack per settlement the PC is heading to (smells, sounds, three overheard lines). It is generated from canon facts only and validated by the narration screens before use. It is flavour, never canon. Estimated cost is about $0.0005 per pack, off by default; owner decision.

### D5. Cost check

| Item | Model calls per turn |
| --- | --- |
| Simulation | 0 |
| Return summaries | About 0.01 (one per about 100 turns) |
| Texture packs | 0 (batch, outside turns) |

The phase 29 estimate of about 89-91% margin holds.

### D6. Tests (planned)

- Agendas advance deterministically and replay.
- Analytical advance of a town equals near-tier simulation over the same window (property test over seeds).
- Promotion before arrival leaves no gap.
- Newsworthiness ranks are stable.
- No on-stage behaviour requires an off-screen model call (asserted by a provider that fails on any call outside narration).

---

## E. How the four interlock

```
Lifecourse ──deaths, heirs, last wishes──► Agendas (move to kin, retire) ──► News ──► Rumour drift ──► Reputation
     │                                         │                                       ▲
     └──inheritance disputes──► Threads        └──crimes──► Watch (mystery engine) ────┘
Language ──comprehension──► what the PC can learn from any of the above, and from whom
Customs ──breaches──► deeds ──► Reputation, Watch (in places where custom is law)
Factions ──plans──► Economy, Law, Offices ──► needs ──► Errands (phase 24)
```

Each part produces ordinary events, so it feeds the Codex, the chronicle and causality with no new plumbing.

## F. Rollout, acceptance, owner decisions

| Order | Part | Why first | Live acceptance target |
| --- | --- | --- | --- |
| 1 | The watch (C1) | It completes consequences and reuses the mystery engine; high value, low risk | 80% of players who commit a witnessed crime meet a proportionate response; 0 responses to unwitnessed acts |
| 2 | Agendas and LOD (D) | Every NPC feels alive at zero model cost | Returning players can name a change in a town; 0 extra model calls per turn |
| 3 | Lifecourse in gentle mode (A) | Emotional depth, built on agendas and the time jump | 0 bonded deaths without the 21-day signal window; over 70% of players with a dying friend reach the goodbye |
| 4 | Language and customs (B) | Needs travel and regions to matter | Rank 2 within 3 in-game weeks of immersion; misgloss complaints under 5% |
| 5 | Faction strategy (C2-C3) | Builds on the watch, agendas and talk | Every harmful plan step foreshadowed; players report counterplay in over 50% of faction conflicts |

**Owner decisions:**
- the default mortality mode (gentle is proposed);
- PC death (an injury floor is proposed);
- whether texture packs are on;
- whether framing is allowed;
- language reach (whole regions or individual settlements).
