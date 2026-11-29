# L. Final quality verdict

## The verdict in three lines

1. **No area is model verified or human evaluated.** No live model has produced text for this engine and no human has rated any. Layers B and C are empty.
2. **The engine's side is better and independently checked**: answers from events and beliefs, temperament-driven refusal and patience, claims judged by grammar, shared fixtures and shelter, honest scenario statuses, all 30 mutation survivors killed, replay identical, 1,861 tests passing.
3. **Two things fail at layer A**: reading free player language (sealed recall about 25-40%), and long-term variety in the engine's own material (it saturates). Whether the model hides or amplifies these is unknown.

## 1. Rating key

| Rating | Meaning |
| --- | --- |
| Mechanically verified | Code, tests and offline runs show the engine side works as intended, including on text or situations its authors did not write |
| Model verified | Live model output was evaluated. **Not given to any area** |
| Human evaluated | Human readers or players rated it. **Not given to any area** |
| Partially demonstrated | Some mechanical evidence; important parts open or shown only on the authors' own examples |
| Untested | No evidence of the kind the area needs |
| Failing | Layer A evidence shows the intended behaviour is not produced |

Each area gets a rating per layer. The **overall** rating is the honest summary: an area whose quality lives in prose cannot be rated above Untested overall.

## 2. The fifteen areas

| # | Area | Layer A (mechanical) | Layer B (model) | Layer C (human) | Overall |
| --- | --- | --- | --- | --- | --- |
| 1 | Narration quality | Partially demonstrated | Untested | Untested | **Untested** |
| 2 | NPC dialogue | Partially demonstrated; interpreting player language **Failing** on sealed text | Untested | Untested | **Partially demonstrated** |
| 3 | Humanlike behaviour | Partially demonstrated | Untested | Untested | **Partially demonstrated** |
| 4 | Character individuality | Partially demonstrated | Untested | Untested | **Partially demonstrated** |
| 5 | Psychological depth | Partially demonstrated | Untested | Untested | **Partially demonstrated** |
| 6 | Emotional realism | Partially demonstrated | Untested | Untested | **Untested** |
| 7 | Relationship depth | Mechanically verified for coherence; **Failing** over long play | Untested | Untested | **Failing** (long play) |
| 8 | World immersion | Partially demonstrated | Untested | Untested | **Untested** |
| 9 | Environmental consistency | Mechanically verified | Untested | Untested | **Mechanically verified** |
| 10 | Narrative originality | Partially demonstrated | Untested | Untested | **Untested** |
| 11 | Narrative pacing | Partially demonstrated | Untested | Untested | **Partially demonstrated** |
| 12 | Player agency | Mechanically verified | Untested | Untested | **Mechanically verified** |
| 13 | Historical continuity | Canon: Mechanically verified. NPC recall of shared history: **Failing** on sealed questions | Untested | Untested | **Mechanically verified** (canon) / **Failing** (recall in conversation) |
| 14 | Long-term variety | **Failing** (engine material saturates) | Untested | Untested | **Failing** (engine side) |
| 15 | Overall narrative experience | Partially demonstrated | Untested | Untested | **Untested** |

## 3. Evidence behind each rating

**1. Narration quality: Untested.**
- Works (A): the contract is richer; figurative sentences blocked 69/153 → 0/153; valid natural passages needing a model call 42% → 8%; a single flagged sentence is dropped instead of discarding the scene; the prompt is unchanged at 446 words.
- Open (A): second-person micro-actions blocked by policy; arrivals restate place, time, weather; time and weather checks narrow (VAL-17).
- Nothing is known about the prose.

**2. NPC dialogue: Partially demonstrated.**
- Works (A): dont_know 42.2% → 6.7% over 3×30 conversations; answers by event and belief; repair moves; argument heat; conversation window by time and place; loop breaker by question kind; 48-line pragmatics corpus with no confident wrong reading.
- Fails (A, sealed): threats recall 0.29 (precision 0.87), insults 0.25 (precision 0.91); 5 of 20 real-event questions not recognised as memory questions. Hints, sarcasm and jokes are read as neutral.
- Open: unquoted statements become attempts ("You nice weather we're having.", CNV-05).

**3. Humanlike behaviour: Partially demonstrated.**
- Works (A): willingness by asker and subject (an enemy no longer confides fears); patience per sitting calibrated over 86 NPCs (day budget 3-18, median 11); decisions stand under anger for friends; apologies soften once a day.
- Open: about 30 hand-set weights; no mind change by reasons (CNV-12); fatigue does not exist (S07 BLOCKED).

**4. Character individuality: Partially demonstrated.**
- Works (A): 24 seeds give 24 distinct trait vectors per role; acts now vary by temperament (timid placates, brave warns).
- Limits (A): one closed act set and fixed `say` strings; voice anchors from 18 frames; register and example line identical across 14 emotional contexts.
- Whether NPCs sound different on the page needs blind attribution (B, C).

**5. Psychological depth: Partially demonstrated.**
- Works (A): loyal-but-resentful and forgiving-but-distrustful reach the decision; values raise or lower willingness; `contradiction` is read.
- Open: values only for 3 major NPCs per campaign (HUM-16); values not in `psychology.decide`; prejudice, lying for kin, fear for a specific person not representable.

**6. Emotional realism: Untested.**
- Inputs (A): fear has 6 expression styles and anger 4, chosen by temperament; emotion labels removed from plan text; grief reminders reopen grief after 400 days.
- Realism is a property of prose and readers; neither exists.

**7. Relationship depth: Failing over long play.**
- Coherence verified (A): one stance read by mood, sheet, feelings and act; NPC-side wrongs read; betrayal and forgiveness answered from the right side.
- Fails (A): axes saturate by about day 120; the state at 6,000 turns equals 3,000 apart from a count; 9 NPCs with up to 4,560 exchanges stayed acquaintances because ordinary talk is not a bond input; no shared history beyond counts (HUM-05, HUM-06, PIPE-16).

**8. World immersion: Untested.**
- Inputs (A): place profile, today line, fixtures, ambient lines, political news on return, recognisable town on a 20-year return.
- Immersion is layer B and C.

**9. Environmental consistency: Mechanically verified.**
- (A): fixtures shared by the referee, `/inspect` and the narrator; the referee refuses a fixture the place lacks and grants no item; storms expose you only in the open; crowd, privacy and darkness follow footfall and light; visits roll up to the town; carried moves count.
- Gaps: ambience ignores weather (ENV-09); fixed 10-minute walks inside a town; no room graph.

**10. Narrative originality: Untested.**
- Engine side (A): shortages now vary by seller (at least 3 outcomes over 24 seeds); factions differ by kind.
- Limits (A): about 4 distinct hooks per place in 300 turns; the three founding roles carry the opening secret in every world.
- Originality of story and prose is untested.

**11. Narrative pacing: Partially demonstrated.**
- Works (A): talk length by act and moment (7-19 distinct targets in runs, not one); condolence and reunion weighted; scenes may end on the speaker's last words.
- Open: danger gets the discovery pace note (LIT-03); silence cannot be played (LIT-13).

**12. Player agency: Mechanically verified.**
- (A, sealed): will boundary precision 0.97, recall 0.90, false-positive rate 0.03 (base recall 0.73).
- Rest acts are one call, not three (calls per turn 1.16 → 0.76 on 532 ordinary-life turns); courtesy gestures no longer roll dice; risky actions confirm.
- Gaps: body-part subjects ("your hand moves to your purse") escape the screen (RV6-22); the policy blocks benign micro-actions.

**13. Historical continuity: Mechanically verified for canon; Failing for recall in conversation.**
- Canon (A): events are the only source of change; replay of a baseline campaign at `65b6023` gives the identical state hash; golden guards unchanged; beliefs separate from truth; rumours never alter canon.
- Recall (A, sealed): real shared events recognised 3/20 strict, 7/20 lenient; false premises 0/20.
- Open: disclosures fade in about a week (HUM-14); recall beyond 200 events per entity never exercised.

**14. Long-term variety: Failing (engine side).**
- (A): 160 distinct (act, say) pairs in 10,000 turns, 96% of plan lines exact repeats; voices static over 30 years; hooks fixed (297/300 → 16/300) but scarce at one place.
- All long-term variety rests on the model; untested.

**15. Overall narrative experience: Untested.**
- Mechanical groundwork is stronger than at any earlier round. Whether a player experiences a convincing society cannot be known without B and C.

## 4. Remaining work, ordered by player impact

| # | Work | Why it matters to the player | Evidence | Size | Needs approval |
| --- | --- | --- | --- | --- | --- |
| 1 | Run live phases 1 and 2 (K §2) and the blind human rating | Every prose-quality question is open; the long-term sameness question needs real output | none | M | Yes (spend, raters) |
| 2 | "Model interprets, code verifies" experiment, sealed corpora as acceptance (K §6) | NPCs ignore most threats and insults and miss real shared history | A, sealed | M | Yes (design, spend) |
| 3 | Unquoted statements become attempts (CNV-05) | "You nice weather we're having. The attempt comes to nothing." on ordinary remarks; and "I don't suppose you could spare a bite to eat." resolves as the PC eating a meal bought for 2 copper (a rest act the player did not ask for, spending their money) | A: CNV's repro re-run at `65b6023` for this report, 8 of 12 unquoted remarks routed to an attempt | S | No |
| 4 | Secret gate: 5/14 must-hold secrets revealed on sealed text; test whether a small loan repaid on time farms confidences | Mysteries and confidences leak | A, sealed; hypothesis | S-M | No (fresh held-out set needed to verify) |
| 5 | Plan vocabulary and voice anchors (LIT-09, LIT-10): more `say` material per act from the NPC's own state; examples from role and slant, not 18 frames | Repetition after hundreds of turns | A, 10,000 turns | M | No |
| 6 | Relationship growth beyond counts (HUM-05, HUM-06, PIPE-16): ordinary talk as a bond input, shared moments, recurring topics | Long friendships stop changing | A | M | Owner decision (DESIGN) |
| 7 | FAILED scenarios: S24 (no errand is ever offered, so none can be refused), S30 (the stallholder never answers on return) | A whole scenario's intent cannot happen | A | S-M | No |
| 8 | Conversation texture: silence (LIT-13), recognition on a "dead" person's return (CNV-26), witnesses reacting (CNV-20), danger pacing (LIT-03), a goodbye after betrayal | Key emotional beats are flat or impossible | A | S each | Some DESIGN |
| 9 | Missing mechanics behind 8 BLOCKED scenarios: companion, household and PC spouse, oath that vetoes, fatigue; multi-person foundations (F §6) | Whole kinds of human story cannot be built | A | L | Owner decisions |
| 10 | Long checkpoint on the current build (30,000+ turns, offline) | Recall beyond 200 events and saturation are unmeasured | none | S (time only) | No |
| 11 | P3 remainder: body-part subjects in the will screen (RV6-22); "you prays" in the narrator view; testimony needs absent persons' canon status; LIT-06 sitting window (120 min) versus canon window (1,440 min); fiddler timetable; ENV-09, ENV-13, ENV-14; VAL-17; CNV-14; HUM-07, HUM-13, HUM-17; PIPE-10, -11, -14, -15, -17 | Local oddities | A | S each | No |
| 12 | Tools: a contract-consistency check (plan versus memories versus sheet versus familiarity); calibrate `analysis.py` thresholds on more than one baseline; a guard for fluent noise substitution; port the 10 stale catalogue mutants; calibrate or remove the ~30 hand weights | Catches the next cross-channel contradiction before players do | A | S-M | No |
| 13 | Owner decisions: CNV-06 asking back, CNV-12 mind change by reasons, CNV-17 farewell state, CNV-22 rank and formality, PIPE-03 NPC acts against the PC, LIT-08 scene shape, LIT-11 voice growth, ENV-15 changing places, ENV-16 faction leaders, VAL-15 arrival restatement, CRED-09 one stage vocabulary, HUM-12 values in decisions | They set what characters and places are allowed to do | — | — | Yes |

## 5. What would change these ratings

- **To Model verified** (areas 1-6, 8, 10, 11, 14, 15): paired live runs at baseline and final (K phase 1), several samples, automated reports compared with the anti-gaming guards, then the specific checks in K §5.
- **To Human evaluated**: the blind protocol with calibrated agreement (alpha ≥ 0.667) on each dimension, about 95 excerpts per system, pairwise preference and the discrimination task.
- **Area 2 and 13 out of Failing**: sealed recall for threats and insults at or above the K §6 thresholds and real shared events at least 14/20, with precision held.
- **Area 7 and 14 out of Failing**: a long run in which relationship state and plan material keep changing after 3,000 turns, and blind raters cannot tell from wording alone that two NPCs share one engine at 500 exchanges.

Round 6 does **not** declare any narrative quality objective achieved. The suite passing says the code does what it says.
