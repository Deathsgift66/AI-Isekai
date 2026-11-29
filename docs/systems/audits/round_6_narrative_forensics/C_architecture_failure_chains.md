# C. Narrative architecture and failure chains

Traced in code at the baseline `12960bb` (PIPE audit), then updated for the changes made by `65b6023`. Evidence layer A throughout. What the model does with any of this is layer B and unmeasured.

## 1. One turn in one paragraph

`Game.play` → `_play`: input cleaned, rate and cost gates, slash commands, confirm gate for risky verbs → `intent.parse` (verbs, targets, quoted speech) → `mechanics.resolve` (grammar resolvers or the referee model; writes **beats**, the lane, the stop beat, events, and for talk the **speech plan** from `speech.plan`) → stage events through `project.apply` → `world_events` (off-screen life, autonomy, rumours, consequences, belief revision by sighting) → `check_state` and `agency.authorised` (fail closed) → pacing and hooks → `Game.contract` (reference sheet, location card, context, memories, return diff, ambient; continuity and knowledge data for validation) → variety hints and `end_on` → cost routing → `narration.narrate` (template for reflex or no provider; else one call, then validation, then ship, drop a sentence, span repair, regenerate or template) → `record_speech` (model-voiced NPC lines become canon utterances) → `record_details` → `bond` → late `check_state` → `commit_turn` (one transaction) → checkpoint → derived index.

## 2. The twelve stages

| # | Stage (main code) | Authority | Discards or distorts (baseline) | Quality risk | Round 6 change |
| --- | --- | --- | --- | --- | --- |
| S1 | Input hygiene and gates (`turn._play`, `security.clean_input`) | May refuse or defer; never canon | Protocol-looking substrings | Low | None |
| S2 | Interpretation (`intent.parse`, `context.resolve_reference`) | Picks verb and target, may ask "Who do you mean?" | Anything the regexes miss: an unquoted remark becomes an attempt | Medium: every later stage inherits the verb | Gestures are their own verb (CRED-07) |
| S3 | World resolution (`mechanics.resolve`, `referee.py`) | **Canon** | Almost all world state; a talk beat is a fixed sentence plus the plan | High: second "first visit" source | Visit roll-up shared with S6; rest acts have their own facts; referee sees fixtures |
| S4 | NPC intention, the speech plan (`speech.plan`, `psychology.decide`, `willing.py`) | **Decides what the NPC says**, which becomes canon once voiced | The NPC's own memories when choosing the act; its own wrongs; who is asking | **Highest**: errors are authoritative and look natural | Answers from event identity and belief; willingness, patience, heat and repair; one stance; premise matching by roles and event classes |
| S5 | Memory retrieval (`recall.packet`, `recall.shared`) | Which past the narrator sees | Events outside a 200-per-entity recency window; the viewer's own lines; tell content; dates in `recent` | High, silent | Held memories join candidates; own lines kept with attribution; dated window; carried moves count |
| S6 | Context assembly (`Game.contract`, `portrait`, `place`) | What the narrator is told | Stance dropped for NPCs whose name is unknown; `visibly` joined from three sources unreconciled; familiarity from a second source | High: most contradictions are made here | One stance; wrongs the NPC did; kinship; political news on return; indoor/outdoor |
| S7 | Model view and budget (`model_view`, `budgeted_view`) | What survives the token budget | Whole keys by type order: memories went before hints | Medium, rising with campaign length | Item-level trim by value; scene card no longer charged. Trim now rarely binds (0 of 93 conversation turns at `87eeaad`) |
| S8 | Narration call (`llm.call`, `COST.route`, scripted narrator offline) | Wording only; NPC wording becomes canon | Offline: the scripted narrator renders only the plan's act | Unmeasured live | None |
| S9 | Validation (`narration._validate`, `continuity`, `prose`) | Ship, repair, regenerate or template | Keyword plus proximity: idioms blocked, paraphrased claims passed; speech exempt from claim checks | Medium | Claims by predicate, modality and argument role; testimony check on NPC speech; refusal-versus-agreement; rarity-weighted secret matching; request-derived will allowance |
| S10 | Repair, regenerate, template | Last resort | A harmless block discarded the whole attempt; the template drops every NPC line | Unmeasured live | Drop one flagged sentence instead of regenerating; repair notes quote the trigger without ids; code-owned facts fixed without a call |
| S11 | Render and canon write-back (`record_speech`, `record_details`, `bond`) | Writes utterances, details, bonds | Voiced apology or confession stored as salience-1 chatter | Medium | Told claims staged only when the shown line carries them |
| S12 | Commit and derived state (`store.commit_turn`, `memory.after_commit`) | One transaction | Nothing | Low | None |

## 3. Dependency graph: where errors start, travel and surface

Baseline graph from the PIPE audit. Red nodes are where the main defect families originated.

```mermaid
flowchart TD
  IN[player text] --> S2[S2 intent.parse<br/>regex verbs, targets]
  S2 -->|verb, target| S3[S3 mechanics.resolve<br/>beats, lane, first-visit flag]
  S3 -->|talk| S4[S4 speech.plan<br/>act + say, overlays]
  STATE[(canon state<br/>NPC->PC axes only)] --> S4
  STATE --> S5[S5 recall<br/>recency window, own lines dropped,<br/>regex-rendered summaries]
  S5 -->|remembers k=2| S4
  S5 -->|remembered k=4| S6
  STATE --> S6[S6 contract<br/>sheet, visibly, stance, context,<br/>familiarity]
  S3 --> S6
  S4 --> S6
  S6 --> S7[S7 model_view + budget<br/>whole-key trims by type]
  S7 --> S8[S8 model / scripted / template]
  S8 --> S9[S9 validators]
  S9 -->|repair/regen| S8
  S9 -->|fail| S10[S10 template]
  S9 --> S11[S11 render + utterances become canon]
  S10 --> S11
  S11 --> S12[(S12 commit)]
  S12 -->|next turn: tail, recent, memories, fingerprints| S4
  S12 --> S5

  E1{{PIPE-01/02/14 literal topic + premise tests}}:::origin --> S4
  E2{{PIPE-03 no NPC-side wrongs}}:::origin --> STATE
  E3{{PIPE-04/07/12 recall discards and rendering}}:::origin --> S5
  E4{{PIPE-08/09/10 channels computed separately}}:::origin --> S6
  E5{{PIPE-06 trim order}}:::origin --> S7
  S11 -. "a wrong 'say' voiced once is canon and becomes the NPC's 'recent' and memory" .-> S12
  classDef origin fill:#fde,stroke:#c36
```

## 4. Failure chains

Each chain was reproduced at the baseline (PIPE, VAL, CNV repro scripts).

| # | Chain | Path | Visible to the player as | First responsible component | Status at `65b6023` |
| --- | --- | --- | --- | --- | --- |
| 1 | Authority inversion | S4 → S8 → S11 → S12 → S4 | An NPC "forgets" a loan from last week; the denial is stored and replayed as what it said | `speech.plan` | Fixed for event-backed answers (R6A, RF1, RF1b). On sealed questions real history is still missed (3/20 strict) |
| 2 | Asymmetric relationships | STATE → S4 → S6 | A betrayer stays "fond"; "I forgive you" answered as if the PC were at fault | One-directional relationship model | Fixed read-side (R6A, RF1). NPCs still cannot betray the PC by any engine path (PIPE-03, DESIGN) |
| 3 | Silent memory loss | S5 → S7 | Long relationships lose their defining events first; six undated lines win | Recall window and trim order | Fixed (R6A, R6E) |
| 4 | Split sources of truth | S3 ∥ S6 | The home inn described as a first visit; warmth and coldness in one prompt | Facts computed twice | Fixed for visits and stance; PIPE-10 (name known versus met) open |
| 5 | Guess stored as fact | S2/S4 → S11 → rumour | "My brother is a coward" stored as an insult to the listener, then a true rumour | The insult regex was also the stored act | Fixed: low-confidence readings are stored as statements (R6C, RF2) |
| 6 | Speech exempt from checks | S8 → S9 → S11 | An NPC states invented history ("the year the old duke fell"); it becomes canon and recurs | Validators skipped speech | Testimony check (R6D, RF2); history without a marker word still passes |
| 7 | Harmless finding to template | S9 → S10 | A good scene with one idiom replaced by "X answers briefly", NPC voice gone | Keyword detectors at `block` severity | Fixed (R6D): figurative blocks 0/153; one flagged sentence dropped instead |
| 8 | Template staged unseen tells | S10 → S11 | Knowledge state says the PC was told something never shown | `record_speech` trusted the plan | Fixed (R6D, INT) |

## 5. Chains created by Round 6 (found by the review)

Per-batch tests could not see these. They appeared only when the merged build was played.

| ID | Systems that collided | Effect | Fixed in |
| --- | --- | --- | --- |
| RV6-01 (P1) | Will screen (Round 5) × rest acts (R6E) | Every eat/drink/pray/wash turn: 3 calls, template shipped. Calls per turn 0.78 → 1.16 on 532 ordinary-life turns; 105 three-call turns | RF2: 0.76 calls per turn, 0 three-call turns, 147/147 rest turns at 1 call |
| RV6-10 | `fate_belief` (R6A) × `witness_alive` order (R6A) × testimony exemption (R6D) | "The ferryman drowned", said while he stands in the room | RF1 |
| RV6-12 | Name masking (R6A) × person answers × belief revision | "The steward is the steward" | RF1 |
| RV6-14, -15 | Patience (R6B, INT) × loop key (R6A) × conversation cap | Thanks between questions never tired; personal questions ended the talk as repeats | RF1 |
| RV6-13 | `portrait.wronged` (R6A) × organic rumour | Gossip about a public brawl framed as betrayal | RF1 |
| RV6-17 | Creditor (INT) × keepsake and news overrides | Bread purchases "repaid" a debt | RF1 |
| RV6-02/03 | Memory cues (R6A) × conversation window (R6A) | False premises accepted; the PC's own question returned as the memory | RF1, RF1b |

## 6. Recurring root causes

1. **Many writers, no reconciler.** About 25 functions each write a fragment of the narrator's input. Round 6 reduced this (one stance, one visit source, belief-first answers) but did not add a contract-consistency check that would catch the next disagreement.
2. **Authority inverted against information.** Partly corrected: the plan now reads memories, beliefs and stance.
3. **Literal language as an interface.** Replaced by structure where the input is engine text (claims, rest facts). Where the input is free player text, structure helped but the sealed ceiling stays low (A, section 4).
4. **One-directional social model.** Read-side only; no engine path for NPC acts against the PC.
5. **Fixes applied to one consumer.** The review's cross-batch findings are this cause again, at merge time.
6. **Tests share the code's assumptions.** See H.

## 7. Coverage gaps that remain

- No test compares plan `say` with `remembers`, sheet stance with plan stance, or beat facts with familiarity in one assembled contract.
- No test exercises recall beyond the 200-event window on a long campaign (no long checkpoint exists on this build).
- Multi-NPC scenes beyond the wiring tests: the group argument (S28) is SMOKE ONLY because no stake between two NPCs can be declared.
