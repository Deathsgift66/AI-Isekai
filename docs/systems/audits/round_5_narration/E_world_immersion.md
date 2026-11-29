# E. World immersion assessment (Round 5)

Audits covered: 13 environmental storytelling, 15 living settlements, 16 culture and language, 17 world reaction to the player (WLD5); 14 sensory realism (PRS); parts of 29-30 (ARC).

**Evidence limit.** MECHANICAL only: code, tests, offline runs. These show what the narrator is *given* about a place. They do not show whether the model's description is vivid, specific or stable across visits. That is MODEL and HUMAN evidence, not yet gathered.

## 1. Environmental detail

At audit the narrator got a place card of name, kind and functional tags. Terrain, population and route data were dead fields (WLD5-01). A wealthy trading city, a mountain village and a fishing town differed only in kind, tags and names. Test C: the card was identical on a 1-day, 1-month and 5-year return (WLD5 audit).

After B4 (derived place profile, read-side only; own random stream per place id; nothing stored or replayed):

| Added | Finding | Status |
| --- | --- | --- |
| Landscape, materials and two features on the place line | WLD5-01 | Fixed |
| Settlement kind, terrain and size on every card | WLD5-02 | Fixed |
| "Today" line: weekday, date, season, festival, market day, footfall | WLD5-04, WLD5-18 | Fixed |
| Street scene instead of "nobody of note" | WLD5-03 | Fixed. A night bug (03:00 showed "the crier calling news") was found by the review, fixed in `341807c` (RV5-18). |
| Offline ambient lines per site, keyed to the hour | WLD5-10 | Fixed |
| Journey lines carry landscape | WLD5-15 | Fixed (P3, not re-run) |
| Persistent fixtures kept apart from transient states | WLD5-09 | Fixed (P3, not re-run) |

What this does not tell us: the place line is a few derived facts. Whether the model turns them into distinct, non-repeating scenes is open (MODEL, HUMAN).

## 2. Geographic consistency

- At audit nothing prevented a ship in a mountain village. "River Gate" appeared in every terrain (26 of 300 forest seeds, 19 mountain, 31 marsh) (WLD5-06).
- B4 added a landscape model and a claim check. The reviewer measured it on 27 hand-written sentences: 8 of 15 hostile caught, 6 of 12 benign wrongly flagged. False positives included a ship on an inn sign, a toy boat, "river towns", "docks his pay".
- `341807c` scoped negation to the noun phrase, exempted reports, likenesses, goods, distance and verb senses, and added waves, salt wind, streams, ponds. On the same corpus: **15 of 15 caught, 0 of 12 flagged**.
- Caution: this is the same hand-written corpus the reviewer used to find the defects. A clean score on it is not a block rate on live prose.
- Weather is still one spell per seed. The card shows a local temperature (RV5-17: exposure now uses it too). Whether terrain alters weather beyond that is not stated as fixed (WLD5-05, not verified).

## 3. Sensory realism

- The sense hint rotated sound, smell, touch by least-recent use and never offered sight (PRS-10). It produced "sound" on 95% of turns in one run (ARC-21).
- Now one merged chooser, `place.pick_sense`, keyed to place kind, weather and hour; the earlier `choose_sense` was removed in the integration pass.
- Still absent: fatigue, hunger and cold in state; mechanics ignoring weather (PRS audit 14). Exposure classes exist for the will-boundary screen (cold, wet) and use the local temperature.
- Whether the sensory choice reads as relevant rather than checklist-like: HUMAN.

## 4. Cultural identity

| Item | State |
| --- | --- |
| One culture key per campaign; every far town the same tongue and the same 5 customs (WLD5-14) | Partly fixed. Terrain season notes and features were added. **Still one culture.** A DECISION. |
| Customs surface only after the PC learns them; mishearing, comprehension ranks, grace and apology repair | Worked before; unchanged. Strength noted by the audit. |
| Individuality inside a culture via `voice.fingerprint` | Worked before; the voice profile (D) adds register and trade words. |

Open test: strip names and ask raters which town a scene is from (HUMAN).

## 5. Settlement individuality

- Residents were interchangeable: after 5 years the market sheet listed "the stallholder" seven times (WLD5-16). A B4 test names this finding (P3, not re-run), so I record it as fixed; I did not check how unmet people are now told apart. Role is shown once met: "(the innkeeper)" (NPC-09).
- City population 4,000-12,000 had 8-12 NPCs. A footfall level in the Today line stands in for crowds (WLD5-18). The city is not modelled with thousands of people.
- A living-settlement loop wasted the simulation: `open_stall` start and abandon cycles 111 times in 5 years for 2-3 NPCs with no income, 361 private events in one town (WLD5-19). Fixed. A follow-up commit (`7403573`) stops an innkeeper counting as tradeless.
- Role timetables replaced two-state routines: 4 distinct 24-hour snapshots, was 2 (WLD5-17).

## 6. World change

| Measure | `a2397ec` | After Round 5 |
| --- | --- | --- |
| `since_last_visit` non-empty, of returns | 0 / 429 (and 0 of 632 in the audit's 10,000-turn run) | 13 / 34 |
| A 5-year return | Empty | Lists a death and weddings |
| Revisit memory | Two buckets; the 10th and 100th visit read like the 2nd | A visit-habit line: count and regulars |
| Hook kinds offered | 4 (25 hooks) | 6 (34 hooks): news 17, thread 5, agenda 4 |
| Town talk about the PC | One global line, never ages | Per-person, with decay; empty at day 274 |
| Dead threads still made hooks (ARC-01) | Yes | Terminal thread stages skipped |

Defects found by the review in this area, all fixed in `341807c`:
- **RV5-02:** the return lines named people the PC had never met ("Asba Ratbury and Grongre Tesford were wed" after a 40-day absence) and reported private life that cannot be seen on arrival. Now unmet people are rendered by epithet. The reviewer also proposed keeping only changes visible on arrival (a new stall, a shuttered door); the commit message states only the epithet change, so I do not claim that part was done.
- **RV5-03:** gossip about the PC or about the speaker (see D).

Cost: `since_last_visit` calls `store.state_at`, 26-34 ms on a 2,449-event campaign with 3 checkpoints. Move p95 rose from 28 to 54 ms (RV5-20, within budget; a snapshot at departure is proposed for 100k-turn campaigns).

## 7. Everyday life

- NPCs now move by role timetable, and the street line shows who is about by hour. Innkeeper and smith no longer stand at their posts at 03:00 (WLD5-17, fixed).
- There is no "busy" act and no `doing` line for an NPC at work (NPC-20, partly fixed). Whether being busy can refuse the PC is a decision (principle 7 against agency).
- Festivals: the Today line has a festival field (WLD5-04, fixed). Foods, dress and beliefs are still absent (WLD5-14).
- Humour and everyday awkwardness: not built (PRS-17, decision).

## 8. Player-world interactions

| Item | State |
| --- | --- |
| Strangers could not see a drawn sword, fine cloak or empty purse (WLD5-13) | Fixed: a "Strangers see you: ..." line, inventory-derived only (clean in the knowledge check) |
| Reputation had no visible or economic effect (WLD5-12) | Partly fixed. A standing phrase appears in manner. **Prices do not change after a deed** (bread stayed 2 copper). DECISION. |
| Town talk | Per-person views with decay (WLD5-11) |
| Wounds | Site and severity in context ("Wound just taken"). No encounter state (PRS-11). |
| Deeds spreading along roads (2 hops, with drift) | Worked before; unchanged |

Visible consequence now exists in the narrator's inputs, not in the economy. The model's use of it (too often? proportionate?) is MODEL; the audit proposed counting references per scene for a deed seeded at day 0, 3, 30, 100.

## 9. Compatibility

Place profile and card lines are read-side. They add no stored state and no new draws in `seed.py`, `region.py` or `names.py`. An old campaign opens and plays on with identical state (G, section 6).

## 10. Open questions for the live and human evaluation

1. Do the place facts make 20 first-visit and 20 revisit scenes per place kind distinct, without contradicting each other between visits?
2. Given a real change list, does the model convey change without inventing contradicting developments?
3. Given a footfall descriptor, does it avoid "always busy"?
4. Do cultural cues read as culture or as accent?
5. Does the model mention the town-talk line too often?
