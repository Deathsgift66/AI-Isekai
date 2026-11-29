# E. World writing and environmental realism

Sources: ENV audit (Audits 19, 20, 21, 22, 27; Scenarios C and F), fixes R6E and RF1, REVIEW6. Evidence layer A unless marked. Whether the narrator writes a place well is layer B and **unmeasured**.

## 1. Verdict by audit

| Audit | Baseline verdict | Final state |
| --- | --- | --- |
| 19 Physically credible environments | **Partial.** The narrator was given a rich place; the rules saw almost none of it. Fixtures were narrator-only; three crowd models disagreed; no indoor/outdoor | Fixtures shared by the referee, `/inspect` and the narrator; crowd, privacy and darkness follow footfall and light; storms expose you in the street, not by the hearth |
| 20 Atmosphere without repetition | **Works** for stability and caused variation; **fails** to reflect history | Political news reaches returns; the place profile is still a pure function of the seed (ENV-15, DESIGN) |
| 21 Social and cultural realism | Individuality within a role works; differences between roles are thin | Unchanged (ENV-07 open) |
| 22 Ordinary life | No forced drama (tension mean 0.03 over about 1,000 scenes); template collapse confined to rest acts | Each rest act has its own fact and real effects (eating consumes or pays) |
| 27 Character-driven originality | **Fails** for shortages: 30 of 30 seeds identical | Shortage response chosen from the seller's goals and traits (ask, share, hoard, make do) |
| Scenario C (political aftermath, long absence) | Mechanics work; the return is invisible | Office, law and plan news shown on return; a town lived in reads as a return |
| Scenario F (detail promotion) | Narrator details persist in prose but are inert in action | A pinned detail becomes a fixture everywhere; the referee refuses a fixture the place lacks and never grants an item |

## 2. Findings and status

| ID | Class | Problem (baseline) | Status at `65b6023` |
| --- | --- | --- | --- |
| ENV-01 | P2 | `pc_moves` counted moves the PC only witnessed: 59 of 105 rows phantom; familiarity and visit counts wrong | Fixed (R6E). Its actor filter dropped carried moves (cells, banishment): regression RV6-16, fixed in RF1 by reading `payload.entity` |
| ENV-02 | P2 | Fixtures and pinned details invisible to the referee and `/inspect` | Fixed (R6E) |
| ENV-03 | P2 | Packed market treated as private; empty 3 a.m. market gave crowd cover | Fixed (R6E) |
| ENV-04 | P2 | By the fire in a −4 °C storm: "huddle, shake, slip"; no indoor/outdoor | Fixed (R6E): `open_air`, indoor temperature |
| ENV-05 | P2 | Four years of retaliation, an election and a new law: return card silent | Fixed (R6E): up to two office/law/plan news items, masked names |
| ENV-06 | P2 | Shortage identical in 30 of 30 seeds | Fixed read-side (R6E): at least 3 outcomes over 24 seeds. Scarcity pricing not done |
| ENV-07 | P2 | An occupation is 3 trade words, a nudge, a rank and a sells list; no role knowledge or obligations | Open |
| ENV-08 | P3 | eat, drink, pray, wash, stretch, meditate shared one fact | Fixed (R6E). Collateral RV6-01 (will screen blocked them) fixed in RF2; RV6-18 grammar ("lets the time go by") fixed in RF2 |
| ENV-09 | P3 | Market ambience identical in blizzard and sun | Open |
| ENV-10 | P3 | Dead config key from WLD5-09 | Fixed (R6E) |
| ENV-11 | P3 | Returning to a city after living in its sites labelled first visit | Fixed (R6E) |
| ENV-12 | P3 | Any two sites 10 minutes apart; "out the back door" exits to the root | Partly: hops inside a town are one stay. Room graph not built |
| ENV-13 | P3 | Stale duplicated talk lines in `/standing` | Open |
| ENV-14 | P3 | Searching yields the same coins everywhere | Open |
| ENV-15 | DESIGN | Place profile never changes with prosperity, famine or conquest | Open (decision) |
| ENV-16 | DESIGN | No faction leaders; grudges never pass with turnover | Open (decision) |
| ENV-17 | EVIDENCE GAP | Does live prose vary revisits and avoid parroting the 55-token Place paragraph? | Unmeasured (B, C) |
| ENV-18 | EVIDENCE GAP | Does the referee model invent objects with no state behind them? | Unmeasured (B) |
| ENV-19 | FUTURE | A spatial model of rooms, exits, sight lines | Not recommended now |

## 3. What the returning player sees

The final directive asks whether a returning player can recognise the old town beneath the changes. Mechanically (A):
- **Recognisable:** the Place line (landscape, material, features) is stable by design; met NPCs keep their relationship axes; the home town catches up lazily on arrival.
- **Changed:** deaths, weddings, new stallholders, office changes and laws now appear in "since last visit"; the visit is labelled a return after 20 years by town name.
- **Missing:** the town's look never changes (ENV-15); a 100-year absence and a 1-day absence read alike apart from the news (PIPE-15); a faction's grudge stays at full strength for members who never met the PC (ENV-16).

Whether the prose makes the old town felt under the new is layer B and C.

## 4. Ordinary life

Three seeds, 324-340 scenes each of a daily cycle (shop, eat, work, travel, rest, pray, wait, sleep, talk):
- Hooks offered on about 5-6% of scenes, all drawn from canon. No invented drama: zero damage, crime or arrest; maximum tension 0.30.
- After R6E the rest family has its own facts and real costs: eating carried bread consumes it; a meal at an inn is paid for; water is free where there is water; a beggar cannot buy a meal.
- After RF2 each rest act is one model call (147 of 147 rest turns), not three.
- Hooks at a single place: about 4 distinct hooks in 300 turns. A one-place session is short of hooks (a design knob; R6E kept the 90-scene cooldown).

## 5. Unmeasured

- Whether the model uses the place card specifically or repeats it across revisits.
- Whether ordinary scenes stay calm in live prose, or the model invents errands.
- Whether roles sound different (B, C).
