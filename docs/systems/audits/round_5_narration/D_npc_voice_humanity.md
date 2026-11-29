# D. NPC voice and humanity assessment (Round 5)

Audits covered: 04 natural speech, 05 unique voices, 06 intent and hidden motive, 07 conversation flow, 08 emotional subtext, 23 long-term voice (DLG); 09 personality to behaviour, 10 relationships, 11 emotional memory, 12 autonomy (NPC).

**Evidence limit.** Everything here is MECHANICAL: code, tests, and offline runs with the scripted narrator. Whether any NPC *sounds* different, warm, evasive or human is MODEL and HUMAN evidence that does not exist yet. This report says what the engine now gives the model to work with.

## 1. Character differentiation

| At audit | After Round 5 | Evidence |
| --- | --- | --- |
| Voice card = sentence-length bucket, 3 trait adjectives, 8-item tic list. No education, occupation, age, class or culture (DLG-09). | Structured profile: register, trade words, stance, an example line ("sounds like: ..."). Pool of 18 example lines shared by the whole cast. | MECHANICAL (test_round5_b2). Effect: MODEL, HUMAN. |
| Same input gave an identical `act` and `say` for every NPC on 8 of 21 inputs (offline). | Plans carry subject, `want`, fears, voice profile. | MECHANICAL |
| Tic injected into every plan, uniform over 8 phrases (DLG-10, NPC-14). | Tic in 28% of plans, "this once, lightly". No de-duplication within a town (NPC-14 partly fixed). | MECHANICAL |
| 5 of 8 traits did nothing on ordinary turns; only the word cap and register varied (NPC-13). | **Unchanged.** Plan content is still the same across traits. | MECHANICAL (NPC-13 not fixed) |
| Only 3 of 11 seeded NPCs, and none of the later NPCs, had a psychology block (NPC-16). | **Unchanged.** A decision is pending. | MECHANICAL (not fixed) |
| Tic and gesture pool of 8 and 10 (ARC-23). | **Unchanged.** Replay-hashed file. | MECHANICAL (not fixed) |

Risk to watch (RV5-22): a fixed example line per NPC, drawn from 18 lines, may turn into a catchphrase, or make unlike NPCs sound alike. Needs MODEL and HUMAN evaluation.

### Measured offline (scripted narrator; not live voice)

| Measure | `a2397ec` | After B5 and integration | After `341807c` |
| --- | --- | --- | --- |
| Voice separability, pooled S01-S30 | 0.144 | 0.150 | not re-measured |
| Voice separability, 1,000-turn campaign | 0.211 | **0.109** | not re-measured |
| Attribution accuracy, 1,000-turn campaign | 0.245 | 0.149 | not re-measured |
| Voice JSD between speakers, pooled | 0.380 | 0.265 | not re-measured |
| Share of NPC acts that are `dont_know` | 8.6% | **39.1%** | **11.7%** |

Reading: the drop in separability came mostly from the `dont_know` default (RV5-06). The reviewer's fix cut that share to 11.7%. Separability was not re-measured afterwards, so it is **unknown** whether it recovered. Voice cards are not rendered offline, so these numbers say nothing about the voice profiles themselves.

## 2. Personality-to-speech mapping

- Works (implemented before the round): traits feed emotion intensity, lend/help/secret decisions, honesty branches, word caps. Decisions carry stated reasons that reach the plan ("declines, because they are cold by nature and cannot spare it").
- Added: values, fears and a per-moment `want` reach speech; masked anger keeps the polite act and the leak goes into `subtext` (DLG-11 partly fixed, DLG-14 fixed). `contradiction` and `plan` fields are still unread.
- `guarded` is now a state, not a constant: it was true on every plan for the three major NPCs, including price questions (DLG-12, NPC-15 fixed).
- Secrets: natural probes ("do you have any secrets?") now engage them (DLG-13). The first version over-matched: the word "secret" in any sentence made a trusted NPC reveal their own (RV5-04, a regression from the baseline). Fixed in `341807c`: a probe gets a guarded answer; a reveal needs trust plus a topic that matches the claim.
- Open: "are you hiding something?" still separates secret holders from everyone else (RV5-13, a DECISION).

## 3. Conversation flow

| Defect | Status |
| --- | --- |
| Three different topicless questions made the NPC walk away (DLG-03) | Fixed. Thanks and farewells exempt from the cooldown. |
| "hello", "thanks", "how are you?" parsed as an attempt and rolled by the referee (DLG-01, PRS-01) | Fixed for these. "Morning!", "cheers", "I'll be going", "yes", "no" still did ("You morning.") at review (RV5-08). Fixed in `341807c`. |
| Nine questions got "I am the innkeeper at X" (DLG-04) | Subjects resolve (rumour, feelings, want, doings). But "don't know" took over (RV5-06). Reduced to 11.7%. |
| "and the bread?", "what did you just say?" (DLG-06) | Work. "Do you remember what I asked first?" failed at review (RV5-12), fixed in `341807c` (recap outranks `ask_memory`). "Tell me about the smith" still resolves only within the same town. |
| "how much is a room?" quoted the price of ale (DLG-05) | Fixed on the turn path. A direct call to `SP.plan` still says ale. |
| Unquoted turns missing from history (DLG-07) | Recorded, but with the command frame ("ask the innkeeper about the rumours") as the PC's literal words (RV5-05). Fixed in `341807c`. |

Not built: NPC-initiated purposes (DLG-21). Every conversation is still the player's interview. Misunderstanding, interrupting, topic change and humour have no source other than the model's improvisation (DLG-17 area, PRS-17).

New defect found by the review and fixed: NPCs told the PC rumours **about the PC**, or about themselves, repeatedly. In the 1,000-turn run, 17 of 25 `share_rumour` acts were "Ren gave offence...", told to Ren; one NPC told it three times (RV5-03). `341807c` skips claims about the listener or the speaker and masks unmet names.

## 4. Behavioural consistency and knowledge

Reviewer check of what the narrator and NPCs may know (MECHANICAL):

| Channel | Result |
| --- | --- |
| Portrait `heard` (per-NPC views with decay) | Clean |
| "Strangers see the PC" | Clean (inventory-derived only) |
| Voice | Clean |
| Narrator memory lines | Clean (single viewpoint, names masked) |
| `since_last_visit` and news hook | Leaked names of people not yet met (RV5-02). Fixed in `341807c`. |
| Rumour `say` | Leaked unmet names (RV5-03). Fixed. |
| Secrets | Cue mismatch revealed them (RV5-04). Fixed. |

No hidden canon reached the narrator except through RV5-04, where the NPC chose to reveal it.

## 5. Emotional realism

- Grief: a bereaved NPC showed nothing, because grief targets the dead person and speech filtered to the PC (NPC-18). Fixed: "answers shortly, distracted by a loss" is reachable.
- Condolence and forgiveness were `statement`; "I'm so sorry about your loss" counted wrongly as an apology (NPC-11). Fixed: new acts and grief-aware plans.
- Sub-threshold feelings: one insult left no trace ten days later (NPC-12). The portrait now reads the axes ("guarded toward the PC"). "Give it to me or I will hurt you" is still a `statement` (partly fixed).
- Memory subjectivity: still objective only (NPC-21, not verified). Forgiveness speed is the same for everyone (NPC-22, a decision).
- Whether the model shows these with restraint, and does not repeat a betrayal verbatim, is MODEL and HUMAN. Test E in F is the planned check.

## 6. Relationship effects

| Item | State |
| --- | --- |
| Stage was a tag: stranger, acquaintance and wary produced identical lines; friend and close friend too (NPC-05) | Partly fixed: a stage-aware greeting plus a portrait descriptor. Other acts are still identical across stages (2 to 3 of 7 probe acts differ). |
| Betrayal had no stage (NPC-06) | Fixed. New read-side stages: estranged, betrayed, family, partner, customer, fond. Example: "greets the PC stiffly, with old warmth gone wary". |
| Gifts did not outrank chatter in memory (NPC-01) | Fixed: a gift (weight 1.085) outranks chatter; a cumulative history line exists. |
| NPC remembered its own line as "you said" (NPC-02) | Fixed. |
| NPC-NPC ties never voiced (NPC-10) | Partly fixed: opinion only on "what do you think of". No kin or rival wording. |
| Reputation was one ageless town line (WLD5-11) | Fixed: per-person `heard_of_pc` with decay. Context line is empty at day 274. |
| One grievance in up to five channels (RV5-15) | **Not fixed.** Risks principle 6 (history should not dominate). |

## 7. Long-term voice drift

- At audit nothing drifted, and since voice was label-deep, consistency held trivially (DLG-19).
- Round 5 did not add development. A life event still does not change how a person talks.
- No long-run voice evidence exists. The 1,000-turn runs use the scripted narrator. Checkpoints at 1k, 10k and 30k turns with a live narrator are in the longitudinal plan (F, section 7) and have not run.

## 8. Dialogue-quality testing

| Test | Status |
| --- | --- |
| Blind voice identification: 8 NPCs by 6 identical situations, names removed (F, Audit 05 procedure) | Written, not run |
| Relationship legibility: same NPC at 6 stages by 5 PC lines | Written, not run. Offline stage matrix exists (`NPC_stage_matrix`). |
| Test D: 17-exchange conversation, then a 40-turn variant | Offline run done on the scripted narrator. Live run not done. |
| Test E: grief, betrayal, forgiveness at +0, +1, +7, +30, +90 days | Offline smoke only |
| Voice-identification result | **None measured with a model or a person.** |

Of the 30 adversarial scenarios, 8 have their preconditions in the seeded world; 22 are smoke runs until fixtures are built.

## 9. Off-screen life reaching the player

- Asking "what's the news?" or "how have you been?" used to give "is the innkeeper at X" (NPC-08). Now news and doings branches exist, then a fallback to the NPC's own doings or what the town can see (RV5-06).
- NPCs move by role timetable: 4 distinct 24-hour snapshots, was 2 (NPC-20 partly fixed). No "busy" act exists; whether availability may refuse the PC is a decision.
- A role now shows in the reference sheet: "(the innkeeper)" (NPC-09).
