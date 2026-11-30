# 10 Context Awareness

Phase 10 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `context.py`, `intent.py`, `turn.py` (`scene_context`, `second_action`, `visits`), `narration.py` · Tests: `test_p10_context.py` (8)

## 1. Executive assessment

Context failures look small and break immersion fast: "give it to her" goes to the wrong person, "go back" is not understood, quoted speech goes to nobody in a busy room, a conversation in progress is forgotten between turns, the narrator does not know the player is hurt. Each subsystem had a partial picture. This phase builds one derived scene context from canon and recent scene metadata and gives it to intent parsing and narration, so they agree about where the player is, who is there, what is going on and who "she" is.

## 2. Ideal player experience

Mid-conversation, a bare quoted line goes to the person you were talking to. "Give her two copper" means the woman you just spoke with. "Go back" returns to where you came from. "Go to Danil" takes you to where Danil is, if you know him. "Go to the market and then wait an hour" does both, in one scene; "go to the market and then punch the stallholder" goes to the market and asks you to send the punch yourself. The narrator knows you are bruised, who is wary of you, and what you still owe the person in front of you.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Pronouns resolved to the wrong person | Focus stack (targets, speakers, hook sources of the last three scenes, then people present); most recent matching pronoun wins |
| Descriptions ("the woman") guessed | Resolved only when exactly one present person matches; otherwise the player is asked |
| Lost conversation | Partner and exchange count derived from recent scene metadata |
| "Go back", "go to Danil" not understood | Previous place from the PC's move history; known NPCs elsewhere resolve to their location |
| Compound input half-ignored or over-executed | Two simple mechanical actions run in one scene; anything involving speech or attempts is left for the player with an explicit note |
| Narrator unaware of circumstances | Context lines in the contract: condition, conversation, who is hostile or wary, obligations to people present |

## 4. Decisions

1. **Derived, not stored.** The context is rebuilt each turn from canon and metadata; nothing can drift.
2. **Conservative references.** Ambiguity becomes a clarifying question, never a guess (phase 1 policy).
3. **No model intent parser yet.** Rules plus the phase 3 referee cover open input; a model parse would cost a call on every unusual sentence. The decision is revisited with live misparse telemetry (phase 26).
4. **Compound actions respect agency.** Only actions whose outcome is mechanical are chained; the player keeps control of speech and risky attempts.

## 5-8. Components and data

`SceneContext {place, place_id, previous_place, time, pc_condition, present[{id, label, pronoun, role, doing}], conversation, obligations_here, focus}`, `build(w, recent_meta, visits)`, `focus_stack`, `resolve_reference`, `pc_condition`. Intent `Scope` gains `context` and `elsewhere`; `split_compound`. Narration model view gains `context` lines.

## 9. Integration

Uses affect envelopes (6) for wary or hostile people, recall (8) for history, pacing (4) unchanged. Knowledge separation (12) will restrict what the context reveals about people the PC cannot see; autonomy (16) will add "just arrived" and "leaving" states.

## 10-14. Examples, persistence, performance, cost, security

Examples in section 2. No persistence beyond scene metadata. A few small queries per turn. Context lines add about 15-40 tokens. No new trust surface.

## 15. Testing

Conversation partner and condition; pronoun resolution from focus; go back; go to a known person; compound simple actions in one scene; compound with an attempt left undone; context in the narration request; conservative resolution with two candidates.

## 16. Risks

Rule coverage of English phrasing is finite; live misparse rate is unknown and is the first thing to measure. Focus from metadata ignores people mentioned only in narration.

## 17-20. Roadmap, acceptance, status, recommendation

Next: knowledge filtering of context (12), arrival and departure states (16), misparse telemetry and a gated model parser (26). Live acceptance: fewer than 3% of player inputs misparsed in a 500-turn playtest; zero wrong-person transfers. Implemented and tested offline. Adopt.
