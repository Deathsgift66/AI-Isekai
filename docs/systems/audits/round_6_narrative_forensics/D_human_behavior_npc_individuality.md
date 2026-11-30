# D. Human behaviour and NPC individuality

Sources: HUM audit (Audits 09-14, 31), CNV Audit 18, LIT Audits 11 and 33, fixes R6B, INT, RF1, RF1b, REVIEW6, sealed held-out aggregates. Evidence layer A unless marked. How any of this reads on the page is layer B and **unmeasured**.

## 1. Verdict by area

| Area | Baseline `12960bb` | Final `65b6023` | Unmeasured |
| --- | --- | --- | --- |
| Personality | Traits changed 0 of 16 probe acts; reached the narrator only as a voice card | Willingness, patience and expression styles read traits. Timid NPCs placate a threat, brave ones warn | Whether the model renders the difference (B) |
| Autonomy and unwillingness | Defaults cooperative; a surly innkeeper answered 30 of 30 questions; an enemy confided its fears | Per-sitting patience (day budget 3-18 across 86 NPCs, median 11); refusals and deflections with reasons that fit the asker | Whether refusals read as motivated (B, C) |
| Relationships | Saturate within about 100 game days; 3,000 and 6,000 turns identical except a count | Unchanged (HUM-05 open). Stances now agree across channels; NPC-side wrongs read | Depth over long play (B, C) |
| Conversational goals | `want` is one random phrase, unrelated to the decision | Unchanged (HUM-13 open) | — |
| Emotion | One tendency per emotion for everyone; anger ≥ 45 refused everything | Fear has 6 styles, anger 4, chosen by temperament; decisions stand under anger for friends; apologies soften once a day | Expressive variety in prose (B) |
| Memory in conversation | Verbatim or nothing; brittle word matching | Answers by event, role and class. Sealed: 3/20 strict, 7/20 lenient, 0/20 false premises | Paraphrase versus quotation in prose (B) |
| Secrets | One scalar: trust ≥ 2 opened anything; clock trust counted | Multi-factor gate, sitting-wide coercion, earned trust only. Sealed: 5/14 must-hold revealed | — |
| Voice | Register and 18 example frames; static for 30 years | Unchanged (LIT-10, LIT-11 open) | Blind attribution (B, C) |

## 2. Behavioural identity: one variable at a time (baseline)

HUM's matrix changed one attribute at a time on a clean innkeeper and ran 16 probes (greet, small talk, price, sell, lend, help, feelings, fear, wants, insult, flatter, rumour, secret-ask, keep-secret, opinion, threat). Number of probes whose output changed:

| Attribute | act | say | voice card | stance |
| --- | --- | --- | --- | --- |
| warmth | 0 | 3 | 16 | 0 |
| honesty, pride | 0 | 1 | 16 | 0 |
| sociability | 0 | 0 (word cap 16) | 16 | 0 |
| assertiveness, caution, curiosity, temper | 0 | 0 | 16 | 0 |
| values (swap) | 0 | 3 | 0 | 0 |
| relationship trust | 1 | 4 | 0 | 0 |
| felt anger | 7 | 8 | 0 | 0 |
| irrelevant (hp, signature, tic, pronoun) | 0 | 0-1 | 0-1 | 0 |

Irrelevant edits correctly changed nothing. Relevant traits changed no act. Single cliff thresholds dominated: caution ≥ 1 forced a "wary" stance on 40% of NPCs (HUM-17, open); anger ≥ 45 flattened every act (HUM-09, fixed); trust ≥ 2 opened every secret (HUM-04, fixed).

## 3. What Round 6 changed

| ID | Problem | Fix | Test (examples) | Remaining |
| --- | --- | --- | --- | --- |
| HUM-01 | Enemy and stranger confide fears and feelings | Willingness score per subject (stage, trust, sociability, caution, warmth, slant, resentment, grudge, values); public part only near the bar | `test_hum01_enemy_does_not_confide_fears_or_feelings` | Bar values hand-set |
| HUM-02 | No patience across topics | Per-sitting budget from temperament, rank, mood, duty hours (timetable); statements cost half; one courtesy refund per sitting | `test_rv614_*`, `test_patience_reads_the_whole_sitting…` | About 30 uncalibrated weights; fiddler has no timetable row |
| HUM-03 | dont_know as random catch-all | Real ignorance only for "what do you know about X"; otherwise small talk in role; excuse from traits | `test_hum03_*` | — |
| HUM-04, RV6-04, RV6-23 | Clock and gifts buy secrets; threats ignored | Coercion read across the sitting (threat line, veiled threat, fear of the PC); trust from the clock, time, gifts, payments or words capped at 1; a kept promise is earned | `test_hum04_62_days_of_thanks_do_not_open_a_secret`, `test_rv604_*`, `test_rf1b_*` | Sealed 5/14 must-hold revealed; a small loan repaid on time may now farm confidences (untested hypothesis, A §3 q12) |
| HUM-08, HUM-11 | One response per emotion; timid = brave | Expression styles by weighted traits; threat response by style | `test_hum11_timid_and_brave_differ_under_threat` | Prose is layer B |
| HUM-09 | Anger cliff overrode `decide` | Decision stands; for friends anger is subtext | `test_hum09_friend_deciding_to_help_still_helps_when_angry[40..60]` | — |
| HUM-12 | Values only subtract | Signed value terms in willingness; `contradiction` counts | `test_hum12_*` | `psychology.decide` unchanged (DESIGN) |
| HUM-15 | Exact-token memory | Stems, then roles (RF1), then event classes (RF1b) | `test_hum15_*`, `test_rv602_*`, `test_rf1b_*` | Sealed real-event recall low |
| PIPE-08 | Mood, visibly, stance, act disagree | One `Stance` read by every channel | `test_pipe08_*` | — |
| LIT-06 | Three "sorry" in seven turns erased a betrayal | Apology softens once per 1,440 minutes (SEMANTICS 5, gated) | `test_lit06_*` | `apology_reply` uses the 120-minute sitting: a plan can say "accepts it" while canon softens nothing (P3) |
| RV6-14 | Patience holes | Refund once, statements half, night by timetable, conversation cap 24 → 64 | `test_rv614_*` | — |

Patience calibration (RF1, 86 named NPCs in 8 worlds): day budget min 3, median 11, max 18, 15 distinct values; by sociability −2..+2 the mean is 5.9 / 7.2 / 10.0 / 11.9 / 14.2; bitter 7.0, hopeful 13.6; at night 4 at rest and 9 on duty. In the reviewer's 3×30 script the first ending came at line 7 (stallholder), 12 (widow) and 20 (innkeeper).

## 4. Hidden contradictions (Audit 10)

- Representable and reaching behaviour: loyal but resentful (declines "has not forgotten", stage estranged); forgiving but distrustful; resentment easing while trust stays low.
- Data only: cruel to the world but loving to a spouse; arrogant but doubting; religious doubt (`contradiction` is now read by willingness, not by decisions).
- Not representable: prejudice toward a group; lying only to protect kin; fear for a specific person; courage under fear; mind change by reasons (CNV-12, DESIGN).

## 5. Relationships beyond scores (Audit 11)

Real offline play with one innkeeper (HUM, A):

| Player turns | Game day | Affection / trust | Stage | What changed |
| --- | --- | --- | --- | --- |
| 10 | 0 | 1 / 0 | stranger | polite stranger |
| 100 | 4 | 3 / 0 | fond | warm greeting |
| 1,000 | 40 | 3 / 1 | friend | greets by name |
| 3,000 | 122 | 3 / 2 | close friend | "shorthand and teasing" on the sheet |
| 6,000 | 243 | 3 / 2 | close friend | byte-identical to 3,000 except the count |

Nothing like routines, shorthand, private jokes, comfortable silence or recurring topics exists in state (HUM-05, HUM-06). Ordinary talk is not a bond input (PIPE-16, DESIGN). These are open.

## 6. Voice and identity across contexts

- One innkeeper in 14 contexts (CNV-21): register, lexicon, stance, example line and tic identical in every context. Emotion enters through mood text, word caps and sentence-length targets only. Identity persists, but context does not shape speech.
- 30 simulated years, 11 NPCs (LIT-11): a voice card changed only when the NPC changed trade. Age, marriage, bereavement and success are not inputs.
- 20 seeds, 202 NPCs (LIT-10): the only voice anchor is one of 18 sentence frames with a trade word substituted.
- Within a role, individuality is real (ENV Audit 21): 24 seeds gave 24 distinct trait vectors per role, 4-5 registers, 9-10 lexicon triples.

## 7. What cannot be judged offline

- Whether a model turns register, stance, `want`, `subtext`, mood and expression style into visibly different people (HUM-21, CNV-21, EVIDENCE GAP).
- Whether two NPCs at the same emotion are distinguishable. Needs a blind attribution test (8 NPCs × 6 situations × several samples; K).
- Whether a refusal reads as a person with reasons or as the system failing.
- Staleness of one NPC after 1,000 visits.

## 8. Open items (by player impact)

1. Sealed secret gate: 5/14 must-hold secrets revealed.
2. Relationship saturation and no shared history beyond counts (HUM-05, HUM-06, PIPE-16).
3. Voice anchors from 18 frames; voices never develop (LIT-10, LIT-11).
4. `want` unrelated to the decision (HUM-13); caution dominates stance (HUM-17).
5. Values only for major NPCs (HUM-16) and not in `psychology.decide` (HUM-12 remainder).
6. Emotion display ignores who is asking (HUM-07).
