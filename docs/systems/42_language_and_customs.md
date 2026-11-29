# 42 Language and Customs (38B)

Phase 42 · Status: **Implemented, Tested, Integrated (offline)**

- **Modules:**
  - `language.py`
  - `mechanics.py` (the filter in conversation)
  - `speech.py` (lessons, asking about customs)
  - `turn.py`: `immersion`, `customs`, `/codex words`, narration context
  - `narration.py` (the `unknown_term` screen)
  - `inspection.py` (signs)
  - `project.py` (`language` kind)
- **Rules:** `rules/language.json`
- **Tests:** `test_p42_language.py` (11)

## 1. Executive assessment

The model never invents a language and never learns what the PC could not have understood. Comprehension is applied to the structured speech plan in code, before the narrator sees anything. The narrator is told only what the PC understood, so it cannot leak the rest.

A regional tongue is generated from the seed for the settlements two or more roads from the starting city. It has a 200-word lexicon in the same phonology the name generator uses. The PC learns it four ways:
- conversation practice;
- immersion;
- lessons from bilingual people;
- words heard where their meaning is plain.

Mishearing at gist level is deterministic and fair. Customs are typed norms judged from intent and events. A stranger is forgiven once per norm per town, and the norm is explained.

## 2. Ideal player experience

The PC reaches Murbury and greets the smith, who answers in Ralnalvik: a gruff tone, a gesture at the forge. After the third time they hear the word *mede* for bread at the market, it goes into "Words you know". The innkeeper speaks the common tongue and gives lessons for 3 copper. At gist level the PC hears "the north gate is open at night"; it was closed, and the mistake can be traced later.

On the first day the PC walks up to a woman and asks for the well without a greeting. She lets it pass and explains: here you greet before you ask. The next time it costs goodwill, and an apology takes back half.

## 3. Comprehension (by PC rank in the speaker's tongue)

| Rank (points) | Narrator receives | PC gains |
| --- | --- | --- |
| 0 (0) | The kind of reply, tone, and at most two known words with meanings (`foreign_*` act, `words`). Only requests that are greetings, thanks or apologies are understood; anything else is "not understood". | Nothing; no `tell` |
| 1 gist (10) | The kind of reply, topic and numbers | `learn` at confidence 0.5; with 15% chance a misheard, derived, false claim instead |
| 2 working (25) | The content | `tell` as normal |
| 3 fluent (45) | Everything | Everything |

Speaking the tongue:
- **Who speaks the common tongue:** its area (the start city and its neighbours) and travellers' trades: innkeepers, stallholders, merchants, traders, guild clerks, ferrymen, stewards and gate wardens (owner decision). Anyone who speaks the common tongue uses it with the PC.
- **Screen:** `unknown_term` repairs any model-quoted speech, from a speaker the PC cannot understand, that contains words outside the plan's known words.
- **Mishearing:** it needs a confusable word in the claim (closed/open, north/south, three/thirty, and so on) and never touches a word the PC knows.

## 4. Learning

| Route | Amount |
| --- | --- |
| Practice | +1 per conversation turn in the tongue, at most 6 a day |
| Immersion | +1 per day spent in the tongue's area |
| Lessons | "Teach me <tongue>" to a bilingual person: +4 points for 3 copper, up to working knowledge |
| Words by exposure | A goods, greeting or number word heard 3 times in a plan where code knows its meaning |

Rank 2 takes about two to three weeks of active immersion. `/codex words` shows each tongue's rank, the words known with their meanings, and the customs learned.

## 5. Customs

| Norm | Area | Detected from | Effect |
| --- | --- | --- | --- |
| Greet before asking | Foreign | First words of the day to a local with no greeting | Affection −1, "rude" |
| Haggle before paying | Foreign | A purchase with no haggling words to that seller in the last two hours | Respect −1 |
| Elders not by first name | Foreign | Speech using an elder's first name | Respect −1, "rude" |
| No blades as gifts | All | Giving a knife or arrows | Affection −1, trust −1, "rude" |
| Accept the host's cup | Foreign | Refusing words to an innkeeper | Affection −1, "rude" |

How a breach is handled:
- **Foreigner's grace:** the first breach of a norm per town, if the PC did not know it, costs nothing. The offended person explains the custom: a custom claim told to the PC.
- **Later breaches,** or a breach the PC already knew, cost the effects, plus a "rude" deed (−1 reputation) where the norm says so.
- **Repair:** an apology to the same person on the next turn moves back half. The relationship recovery rule halves it naturally.

How customs are learned:
- by grace, as above;
- by asking ("what are the customs here?");
- by watching: a 20% chance per custom per day spent in the area.

Learned customs of the current area go to the narrator as context lines ("Custom here: …"). In foreign areas, `/inspect` shows that signs are written in the local tongue and whether the PC can read them.

## 9. Integration

- Speech plans and the voice screen (2).
- Knowledge: tell, learn and confidence (12).
- Rumour drift's `derived_from` (35).
- Progression-style ranks (23).
- Relationships and their recovery rule (15).
- Consequences (22).
- Codex (31), inspect (37), immersion through the turn's day change.

## 15. Testing

- Tongues by region; bilingual trades; a stable, distinct lexicon.
- Rank 0 learns nothing, and the narration request contains no claim text.
- Rank 1 learns at half confidence, or a derived false misheard claim when a mishearing is forced; rank 2 learns by `tell`.
- Mishearing is deterministic, needs a confusable word, and never touches known words.
- The filter by rank.
- The invented-word screen.
- Practice capped per day, a word learned by exposure, immersion per day, a paid lesson capped at working knowledge, `/codex words`, signs in `/inspect`.
- Customs: grace with an explanation, then offence once known, then an apology repairs; asking teaches; watching over days teaches all of the area's customs.
- The projector keeps `language` events to their fields and never lowers points.
- Replay is identical throughout.

## 16-20. Risks, roadmap, status

- **Rank-0 frustration:** travellers' trades speak the common tongue, gist comes within days, and mishearing is rare and always traceable.
- **Two tongues:** the start area's and one regional tongue; more can be added per region generator later.
- **Lexical detectors:** the customs detectors are lexical over intent, as with the watch.

The premise mystery stays open: why did the PC wake speaking the city's tongue?

Acceptance: rank 2 within three in-game weeks of immersion; misgloss complaints under 5%. Implemented and tested offline. Adopt.
