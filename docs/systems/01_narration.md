# 01 Narration

Phase 1 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `narration.py`, `prose.py`, `turn.py`, `mechanics.py`, `intent.py`, `store.py`, `llm.py` · Tests: `runtime/tests/test_p01_narration.py` (28)

## 1. Executive assessment

Narration is the only part of the game the player reads, so it is where every other system's failures surface: invented history, stolen agency, repetition, purple prose, and cost. This phase builds narration together with the turn core it needs, because narration cannot be judged in isolation from what it is asked to show. The design makes the narrator a renderer of decided beats, not an author of outcomes: it receives a perception-bound contract, writes tagged segments, and code verifies coverage, order, stopping point and agency before anything is shown. When a model fails, the scene degrades to a deterministic rendering instead of shipping a violation.

## 2. Ideal player experience

- The scene starts with the player's own action or words, exactly as they wrote them, then shows the world's response.
- It shows what changed and stops where the next decision is the player's. It never plays past that point.
- A familiar room is not re-described; a first visit is; a return after long absence mentions what is different.
- Length follows the moment: one sentence for a quiet beat, more for an arrival or a revelation, shorter when tense, shorter for terse players.
- Senses rotate so the world is not only seen.
- After 1,000 scenes the voice is still plain and specific, with no recurring stock phrases or tics (phase 5 adds long-window controls).

## 3. Failure modes addressed

| Failure | Status | Control |
| --- | --- | --- |
| Narrator writes the PC's speech, choices or feelings | Known, frequent in AI roleplay | No PC channel exists for the model; the runner renders PC action and speech; the will-boundary screen blocks the rest |
| Playing past the decision | Known | Stop beat must be the last segment; stop sequence; truncation to stop |
| Invented facts | Known | Narrator sees only contract facts; texture allowed only if it changes nothing; binding detail admission is phase 9 |
| Restating the player | Known | Bigram echo check on model text only |
| Stock phrases, rhetorical questions, dash chains | Known | Style check, span repair |
| Leaking ids, rules or meta talk | Hypothesized | Id stripping, meta-leak block |
| Model outage or malformed output | Known | Template fallback; turn still commits; cost of failed calls recorded |
| Cost blow-up from repair loops | Hypothesized | At most one span repair and one regeneration per turn |

## 4. Architectural decisions

1. **Beats, not free narration.** Resolution produces ordered beats with ids, a stop beat, anchors and a safe `plain` sentence. The narrator renders beats; code verifies them. Rejected: free prose checked afterwards for hallucination, because general claim checking is unreliable and expensive.
2. **Runner-owned PC channel.** The player's action (second-person conversion of their own sentence) and quoted speech are inserted by code. Rejected: asking the model not to write PC speech, which Design v3 and the Continuum papers both show is not enough on its own.
3. **Subject-aware will-boundary screen.** Second-person subjects are checked against will verbs, emotion states and an allowlist of perception, state and involuntary verbs, plus the verb family of the player's own intent. Object uses ("waits for you to answer") are not flagged.
4. **Repair ladder with a guaranteed floor:** automatic fixes, drop offending texture, one span repair, one regeneration, then template. The floor is always valid because templates are built from the same beats.
5. **Three lanes.** Reflex (template, no call), Express (one Haiku 5.5 call, thinking off), Deliberate (Sonnet 5.5, used from phase 3).
6. **SQLite turn commit** replacing git worktrees (00_architecture.md section 1).

## 5. Core components

| Component | Responsibility | Authority boundary |
| --- | --- | --- |
| `intent.parse` | Text to typed intent or a clarifying question | Sole source of PC will |
| `mechanics.resolve` | Intent to Outcome: proposed events, beats, stop, involuntary list, lane | Proposes canon; cannot write it |
| `Game.stage` | Assign ids and seq, schema-validate, apply through the projector | Only path to canon |
| `Game.contract` | Perception-bound NarrationContract | Sees staged state; passes only what the PC perceives |
| `narration.narrate` | Model call, parse, validate, repair, fallback | Presentation only |
| `prose` | Segment protocol, validators, naming auto-fix | Read-only judge, plus safe automatic edits |
| `store.commit_turn` | Atomic commit with head CAS | History |

## 6. Execution lifecycle

1. `begin_request` checks the ledger: committed id returns the stored result; a reused id with a different payload or an in-flight id is rejected.
2. Slash commands answer without game time or charge.
3. Intent parse; ambiguity returns `clarify` (free).
4. Resolution (code).
5. Staging through the projector; schema errors fail the request without charge.
6. Contract: location card, reference sheet (unmet NPCs described by role), word target, sense hint, familiarity, previous scene tail.
7. Narration (model or template), validation, repair.
8. Commit events, scene, segments, scene metadata, chain row and usage rows in one transaction.

## 7. Algorithms

**Word target** (`narration.word_target`): `base(lane) * (0.7 + 0.8 * novelty) * mirror * (1 - 0.3 * tension)`, clamped to `[floor, ceiling(lane)]`, where novelty sums weighted state changes, new facts, new entities, resolved checks and first visits, and mirror is the player's word count over 30 clamped to `[0.6, 1.4]`. `max_tokens = target * 1.4 * 1.7 + 60`, so the hard cutoff only trips on real overruns.

**Validation order** (`prose.validate`): leaks (auto-strip ids), naming (auto-shorten repeated full names), structure (tags, beat ids, order, mandatory beats, single stop last, speaker present and allowed), agency, forbidden lines, anchors (each shown beat mentions one of its anchors), echo, style.

**Agency screen:** for each `you` in subject position, look at up to three following words, skipping adverbs. A will verb not in the intent family blocks as `pc_will`; a first verb outside perception, state, involuntary and intent family blocks as `pc_action_unrequested`; "you are/feel <emotion>" blocks as `pc_emotion`; a quote followed by "you say" blocks as `pc_speech`.

**Echo:** share of the player's content-word bigrams reproduced in model text; flagged above 0.5 when the player wrote at least four bigrams.

**Sense rotation:** senses detected in the last five scenes by lexicon; the hint is the least used of sound, smell, touch.

**Familiarity:** first visit when the PC moves somewhere never visited; "return after absence" when the last visit is over a day old; otherwise familiar, and the look beat says to describe only what is notable now.

## 8. Data contracts

Segment protocol (model output): `[narrate bN]`, `[speech bN NPC-ID]`, `[texture]`, `[stop bN]`, then `<|end_scene|>`. Runner segments: `[action]`, `[pcsay]`.

`NarrationContract` (model view): `lane, beats[{id, kind, fact, plain, anchors, speaker, mandatory}], stop, word_target, sense, familiarity, tension, already_shown{action, speech}`. The scene card and reference sheet go in cached system blocks; the player's input is wrapped as `<player_input>` data.

Scene row: `text`, `segments` (with `source`: model, runner, template), `meta` (`presentation_version`, lane, path, word target, words, senses, focus, intent, verb, findings, model, cost, contract beats). `presentation_version` hashes `rules/narration.json` and the narrator prompt; canon rules stay in `rules_version`.

## 9. Cross-system integration

- Reads: staged state (reality), `location_visit`, met set (phase 12 replaces with name knowledge), recent scenes (store).
- Writes: scene rows only. No event originates in narration in this phase; binding new details are a phase 9 admission path.
- Contracts consumed later: speech (phase 2) fills `[speech]` lines from a voice contract; pacing (phase 4) replaces the word-target formula and beat emphasis; variety (phase 5) adds long-window phrase and opener caps; agency (phase 21) adds consent and inner-voice policy.

## 10. Gameplay examples

- *"go to the market"*: move event; beat b1 `arrive` with first-visit card and who is present; Express lane; ends on the arrival.
- *"I say "Two loaves, please.""*: runner prints the quote verbatim; b1 `npc` with the stallholder as the only permitted speaker; the narrator may give one short line.
- *"check my inventory"*: Reflex lane, no model call, no event.
- *"I juggle three apples"*: attempt with no world change in this phase (phase 3 resolves open-ended attempts).

## 11. Persistence and recovery

| Failure | Behavior |
| --- | --- |
| Model timeout or 5xx | One retry (SDK retries as well), then template; turn commits |
| Invalid structured output | Parse findings drive repair; template floor |
| Database failure mid-commit | Transaction rolls back; request stays `received`; retry after 120 s is allowed |
| Player retries a request | Stored response returned; no new calls or events |
| Concurrent writers | Head CAS: the second commit raises Conflict; its model usage is still recorded as uncommitted cost; nothing is charged to the player |
| Unauthorized claim in prose | Blocked by validators; never committed as canon |
| Restart mid-turn | Nothing written except the `received` row |

## 12. Performance

Offline, a full turn (parse, resolve, stage, narrate with the scripted provider, validate, commit) runs in about 1-3 ms on the test container; the 200-turn long-run test finishes in under a second. Live latency is dominated by the model call and is measured in phase 25.

## 13. Cost engineering

Prompt layout: static rules and exemplar (about 900 tokens, 1-hour cache), campaign tone and lines (5-minute cache), scene card and reference sheet (5-minute cache), then the uncached delta (contract, player input, previous tail). Thinking is off for narration on Haiku 5.5 and Sonnet 5.5, because thinking tokens bill as output. Estimated Express turn on Haiku 5.5 at a 70-word target: about 1,300 cached-read tokens, 350 fresh input tokens and 130 output tokens, roughly $0.0001 per turn before repairs. Repairs are bounded at two extra calls and are logged per turn. These are estimates; phase 29 replaces them with measured telemetry.

## 14. Security and integrity

Player input is passed as delimited data and the prompt states it is never an instruction. Model output cannot create events in this phase. Ids and meta talk are stripped or blocked. Lines from the brief are hard blocks. Phase 30 adds injection test suites and per-campaign isolation.

## 15. Testing

`test_p01_narration.py`: pricing and long-prompt rates; scripted provider stop, cache and truncation behavior; store CAS, duplicates, two writers, reopen-replay equality; intent parsing; agency screen positives and negatives; structure, leak, naming, echo and style checks; span repair, regeneration, template floor, provider outage, cut-off output; verbatim PC speech; zero calls on Reflex; a 200-turn random run that verifies the chain, replays to identical records and re-checks agency on stored scenes. Not yet done: live model evaluation and blind human rating.

## 16. Risks

| Risk | Effect | Mitigation | Residual |
| --- | --- | --- | --- |
| Agency screen false positives | Extra repair calls, plainer scenes | Subject heuristic, intent families, allowlist | Needs live-output tuning |
| False negatives (subtle will) | PC voice stolen | Multiple detectors plus phase 21 sampled review | Real |
| Template fallback reads flat | Lower quality on failure turns | Rare by design; logged per turn | Real until live rates known |
| Haiku quality insufficient | Weak prose | Lane escalation exists; blind eval decides routing | Unknown |

## 17. Roadmap

Phase 2 replaces NPC lines with the speech module. Phase 3 resolves open-ended attempts with a referee. Phase 4 takes over word targets and beat emphasis. Phase 5 adds long-window repetition control. Phase 9 adds binding detail admission. Phase 21 hardens agency with consent and inner-voice policy.

## 18. Acceptance criteria

- No shown scene contains a blocked agency finding (automated: met offline).
- Every scene ends on its stop beat (automated: met offline).
- Retries never duplicate events, calls or charges (automated: met).
- Live: fewer than 1 in 200 shown scenes with a violation found by human review; blind preference not worse than single-prompt baseline at equal cost. Not yet measured.

## 19. Deliverable status

| Item | Code | Test |
| --- | --- | --- |
| Turn engine, lanes, commands | `turn.py` | long run, reflex, commands via play |
| Store, CAS, ledger, usage | `store.py` | store tests |
| Provider layer, pricing, scripted provider | `llm.py` | provider tests |
| Intent rules | `intent.py` | intent tests |
| Deterministic resolution for look, move, wait, inventory, give, talk | `mechanics.py` | long run |
| Contract, prompt layout, repair ladder | `narration.py` | repair tests |
| Segment protocol and validators | `prose.py` | validator tests |
| CLI | `play.py` | manual |
| Live Anthropic provider | `llm.AnthropicProvider` | not run (no key; spend needs owner approval) |

## 20. Recommendation

Adopt. The beat contract plus runner-owned PC channel gives narration a structure code can verify, which is the precondition for every later category. The open question is live quality at Haiku cost, which needs the evaluation harness run with the owner's approval of spend.
