# 02 Speech

Phase 2 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `speech.py`, `project.py` (`utterance`), `store.utterances`, `narration.py`, `turn.record_speech` · Tests: `test_p02_speech.py` (19)

## 1. Executive assessment

AI dialogue fails in recognisable ways: everyone knows everything, answers drift into speeches, characters echo the player, repeat themselves, end every line with a question, and loop forever on the same topic. The cause is that one model decides both *what* a character communicates and *how*. This phase splits the two. Code decides the act and content of every NPC line from what that NPC knows, trusts and has already said; the model only words it inside the existing narration call; code checks the line and records it verbatim as canon.

## 2. Ideal player experience

- Ask the baker a price and get the price, in her own clipped way, in one line.
- Ask a stranger their name and learn it only if they choose to give it; after that the narration uses it.
- Ask the same thing three times and the person stops answering and turns back to work, and stays turned away for a while.
- People who do not know something say so; nobody recites the town's history unprompted.
- A suspicious person deflects a personal question; a trusted friend may confide a secret, and the player now holds it as a belief.
- After hundreds of exchanges, a character's own past lines are not recycled, and they do not address the player by name in every line.

## 3. Failure modes addressed

| Failure | Control |
| --- | --- |
| Omniscient NPCs | Content comes only from the speech plan, which reads the NPC's own role, workplace, settlement, routes, trade prices and held beliefs |
| Secrets leaked on request | Secret topics need trust at or above `trust_to_reveal_secret`; otherwise deflect or refuse; the narrator never sees secret content unless revealing |
| Echo and speeches | Per-act word caps; bigram echo of the player's words; one or two lines per beat |
| Loops | Same act on the same topic `limit` times with nothing new told forces refuse or leave, with a cooldown |
| Self-repetition, name spam, question habit | Speaker history checks (`repeated_line`, `name_address`, `closing_question_habit`) |
| Voice drift | Sentence-length target from the voice card |
| Speech by absent people or in silent beats | Structure checks from phase 1 |
| Lost record of what was said | Every spoken line is an `utterance` event, verbatim |

## 4. Architectural decisions

1. **Plan in code, word in the model, one call.** The plan rides in the narration beat. Rejected: a separate NPC-voice call per line (doubles cost for ordinary talk) and free model dialogue (unbounded knowledge).
2. **Planned utterances are canon; the narrator only phrases them** (VAL-07, amended owner 2026-11-05, AG-2). What was said cannot later be paraphrased into something else; recall (phase 8) and continuity (phase 9) cite the recorded line. Before AG-2, VAL-07 read "canon follows the text the player saw", so any NPC sentence the narrator wrote became canon. Now only what the engine planned (`speech.plan`, the beat's speech brief) is canon, and the recorded words are the narrator's sentences that phrase the plan, or the plan's own line. See "AG-2" below.
3. **Name knowledge is canon.** An introduction is an utterance with `introduce: true`, accepted only if the line actually contains the name; it writes `names_known`. Replaces phase 1's "shared an event" rule.
4. **Topic keys are ids** (entity, goods, claim), so loops are detected across paraphrases.
5. **Prices and trades are rules data** (`rules/economy.json`), not prompt text.

## 5. Core components

| Component | Responsibility | Boundary |
| --- | --- | --- |
| `classify` | Player dialogue act from regex tables in `rules/speech.json` | Reads player text only |
| `topics` | Resolves entities, goods and the NPC's own secrets mentioned | Read-only |
| `plan` | NPC act, factual brief, word cap, voice card, local word, claims to tell, loop breaker | Decides content; writes nothing |
| `check_lines` | Validates spoken lines against plans and speaker history | Judge only |
| `_h_utterance` | Projector: speaker alive, claims held, `talk` log (last 12 per pair), `names_known` | Only writer of those tables |
| `record_speech` | Turns planned speech segments into utterance events, with the words `canon_speech` picks (AG-2) | Runs after narration, before commit |
| `narration.line_act`, `screen_unplanned`, `canon_speech` | AG-2: a sentence's act against its plan; drop unplanned acts from the line; the recorded words | Presentation code; never writes canon itself |

## 6. Execution lifecycle

1. Intent `talk` with the player's quoted words (or a described address). Several people present and no addressee: clarify.
2. `plan()` reads history between this NPC and the PC from the store (indexed by speaker and listener).
3. Pre-narration events: the PC's own utterance (verbatim), `tell` events for any claim the NPC reveals.
4. Narration renders the beat; validators include `check_lines`.
5. Post-narration (AG-2): `narration.hold_to_plan` drops each sentence of a narrated line whose act the plan does not carry (tier 1); `narration.canon_speech` picks the words each planned line records (tier 2); `record_speech` writes one `utterance` per planned turn of speech with those words; introductions verified by name.
6. Commit with the rest of the turn.

## AG-2: narration never creates mechanics (owner 2026-11-05)

Owner: "Narration can express an authorized event, but it shouldn't independently create mechanical obligations, agreements, or state
changes through extra dialogue." The rule, in code (`runtime/narration.py`, `turn.record_speech`; tunables `rules/narration.json` `line_acts`):

- **Only planned lines are canon.** An NPC line is canon only as the utterance its plan made: act, topic, claims, introduction and offer
  come from the plan, never from the words. A speech segment with no plan for that speaker in that beat records nothing (structure checks
  already drop it before it is shown).
- **Tier 1, screen (repair out).** Each sentence of a narrated line is read for what it does: `narration.line_act` calls the typed speech-act
  reading (`interpret.speech_acts`, `interpret.read_speech`, `interpret.bare_acceptance`) and the plan checks, plus grammar (a first-person
  future deed for the listener, an ultimatum, a cleft owning a deed) and closed classes (debt, kin, misdeed, the world's role table). A
  promise, threat, sum, offer, debt, agreement where the plan refuses, hearsay, confession, kin claim, third party, unplanned
  self-introduction or new name that the plan does not itself carry is dropped before anything is shown or recorded (deterministic, no
  model call; NF's repair). If what is left no longer carries the plan (its name, its told claim, its terms, its answer's figures or memory),
  the plan's own line replaces it, once. A planned line keeps its act: where the plan refuses, the words cannot agree; where it has no
  price, the words cannot name one; a question cannot become a promise.
- **Tier 2, canon (presentation only).** Of what is shown, `canon_speech` records only the sentences that phrase the plan: the plan's own
  sentences, or sentences that say something and whose every content word is the plan's own (its brief, name, terms, cited memory, own
  line; the names of the people present). Colour the narrator adds (manner, weather, the moment) stays on screen and in the scene text, and
  is never recorded as an utterance, indexed for recall, or read by claims, offers, promises, debts, agreements, introductions, rumours or
  relationships. A line with nothing of the plan's left records the plan's own line.
- **Why both.** Repairing out keeps the screen honest where it matters (the player never reads an obligation or agreement canon lacks, and
  a yes only ever answers terms on screen); keeping free colour as presentation, rather than deleting it, keeps NPC lines alive while canon
  holds only planned content, so the canon guarantee does not depend on a reader recognising every phrasing.
- **Replay.** No projector, event kind or payload change; `SEMANTICS` unchanged. Old campaigns whose utterances carry narrator-written
  sentences replay unchanged; the rule applies to new turns (`test_old_campaigns_with_extra_line_utterances_replay_unchanged`).
- Tests: `runtime/tests/test_ag2_narration_mechanics.py`; adversary `benchmarks/voy/narrators.py` `LineAdversary`, harness `benchmarks/voy/ag2.py`.

## 7. Algorithms

Act selection (first rule that applies): greeting, introduce when the name is unknown and trust is at least `trust_to_introduce` and the speaker is not suspicious; name question; farewell; thanks or apology; threat (warn, never capitulate by default); secret topic (reveal at trust ≥ 2, else deflect or refuse); goods or price (answer only for what the NPC's role sells); a person or place (answer with work location or travel time if the NPC would know: same settlement or connected by route); a question about themself; request or offer (acknowledge, promise nothing); otherwise small talk. Then the loop breaker and the cooldown override it.

Voice card: sentence length class, tic, outlook (slant), and a local word drawn with probability `sociolect_rate` only for residents of the current settlement, from a seeded generator keyed by NPC and turn.

Line checks: length over 1.5 times the cap; echo above 0.5 of the player's bigrams; overlap above 0.6 with any of the speaker's last six lines when the line has at least three bigrams and the player did not repeat the question; the PC's name used again within five lines; a question ending after two question endings; mean sentence length off target by more than 1.5 times.

## 8. Data contracts

`SpeechPlan`: `speaker, act, topic, topic_id, say, plain, max_words, voice, term, claims, introduce, name, guarded, repeat, recent`.

`utterance` event payload: `speaker, listener, act, topic, text (≤600), introduce?, claims?`. Projector side tables (lazy): `talk["A|B"]` last 12 `{seq, t, speaker, act, topic, claims}`; `names_known[holder]` sorted ids.

`rules/speech.json`: act regexes, word caps per act, trust thresholds, loop limit and cooldown, history size, repetition thresholds. `rules/economy.json`: `prices_copper`, `role_sells`.

## 9. Cross-system integration

Reads relationships (trust), beliefs and claims (knowledge plane), region (routes), economy, sociolect. Writes only utterance, tell and time events. Phase 6 (emotion) and 14 (psychology) will feed the act choice and voice; phase 12 replaces the knowledge reads with `knows()`; phase 17 adds deception (lying about held claims) and social reading; phase 5 extends repetition to gestures and structures.

## 10. Gameplay examples

- `"How much is bread?"` to the stallholder: answer "bread costs 2 copper"; same question to a smith: "Couldn't tell you".
- `"Hello there."` to an unmet stallholder: introduce; the line contains "Danil"; next turn the reference sheet names him.
- Third `"Where is Tubury?"`: leave; a fourth within 30 minutes gets the same brush-off.

## 11. Persistence and recovery

Utterances commit with the turn; a line that fails the projector (absent speaker, claim not held) is dropped from canon but stays in the scene text. Replay reproduces `talk` and `names_known` exactly (tested over 60 exchanges).

## 12-13. Performance and cost

No extra model call for ordinary conversation. The plan adds about 60-120 tokens to the uncached delta. History lookup uses an expression index on utterance speaker and listener.

## 14. Security and integrity

The player's words are recorded verbatim but are never interpreted as instructions; topic matching is substring matching against world names, so injected text cannot create facts. Secret content reaches the narrator only in a reveal plan.

## 15. Testing

Act classification (10 cases); introduction writes `names_known` and verbatim utterances; knowledge-limited answers (prices by trade, distances); loop breaker and cooldown; secret withheld at trust 0 and revealed at trust 2 with a claim; projector rejects unheld claims and dead speakers; seven line checks positive and negative; repeated question allowed to repeat the answer; speech by an absent id never reaches canon; 60-exchange run replays identically with bounded `talk` logs.

## 16. Risks

| Risk | Mitigation | Residual |
| --- | --- | --- |
| Rule-based act classification misreads subtle speech | Unknowns fall to small talk, never to invented facts; phase 10 adds a model fallback for ambiguous input | Real |
| Plans feel mechanical in live prose | The model words the plan in the character's voice; blind evaluation needed | Unknown |
| Topic substring matching misses paraphrases of secrets | Two words required, compared by word family (`leak_concepts`); the prompt gate keeps a secret the speaker or the PC lacks out of the plan and the narrator's prompt (12 section 16a); paraphrase detection after generation stays partial | Real, reduced |

## 17-18. Roadmap and acceptance

Next: emotion and psychology feed act choice (6, 14); deception and social reading (17); live evaluation of dialogue naturalness against a single-prompt baseline. Acceptance offline: met. Live: blind raters prefer planned dialogue at equal cost; fewer than 1 in 100 lines states something outside the plan. Not yet measured.

## 19. Deliverable status

All items in sections 5-8 are implemented and tested offline; live wording quality is unmeasured.

## 20. Recommendation

Adopt. Separating communication decisions from wording is what makes knowledge limits, loops and repetition enforceable at no extra model cost.
