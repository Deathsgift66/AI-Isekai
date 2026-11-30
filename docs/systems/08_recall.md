# 08 Recall

Phase 8 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `recall.py`, `index.py` (`fts_events`), `speech.py`, `referee.py`, `narration.py`, `turn.py` · Rules: `rules/recall.json` · Tests: `test_p08_recall.py` (8)

## 1. Executive assessment

Storing history (phase 7) is not recalling it. Recall fails in three ways: the right event is not retrieved, the wrong viewer gets it (the narrator mentions something the character never saw; an NPC "remembers" a theft it never noticed), or the model embroiders what it retrieved. Recall here is a code-built evidence packet per viewer: candidates from the index, filtered by what that viewer perceived and can still remember, scored, and rendered as a few event lines with relative dates. No model summarises history; every line is an event.

## 2. Ideal player experience

Hundreds of turns after paying the stallholder, he greets the player with that in mind; ask "do you remember me?" and he answers from his own memory, or honestly does not remember. Mention honey cakes and the narration can recall that the player once said their sister loves them. Return to a town after weeks away and see what has publicly changed. Nobody recalls what they never perceived.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Relevant past not retrieved | Cues from present people, targets, names and words in input; entity history plus full-text search over event text and spoken lines |
| Wrong viewer | Narration uses PC observations; speech uses the NPC's observations and memory strength; only the referee sees truth |
| Embellished recall | Narrator and speaker are told to use evidence only when relevant and add no history; continuity checks (phase 9) enforce |
| Packet bloat | k = 4 for narration, 3 for speech, 5 for the referee; minimum score 0.3 |
| Asking about things that never happened | Empty packet; NPC says it does not remember |

## 4. Decisions

1. **Precomputed packets instead of a recall tool loop.** Design v3 proposed a model-called `recall` tool; it adds a round trip and tokens on every use. Packets give the same evidence in one pass at a fixed small cost. A tool can be added later behind a switch if live tests show misses.
2. **Score** = 0.35 memory strength (1.0 for the referee) + 0.3 cue match (1.0 for targets and names, 1.3 for exact keyword hits, so a stated fact beats mere involvement, 0.6 for people merely present) + 0.2 salience/5 + 0.15 shared (involves two of the PC and present people).
3. **Full-text index of event text** (`fts_events`: summary, spoken words, names involved), excluding rolls and claims so secrets are never searchable as text.
4. **Return diff** lists public events at a place since the PC's last visit when away at least a day.

## 5-8. Components and data

`cues(w, text, targets)`, `packet(mem, w, viewer, cues, k)`, `render_text` (second person for the PC; speaker names for lines), `return_diff`. `World.recall(viewer, text, targets, k)` exposes packets to speech and the referee. Narration model view gains `remembered` and `since_last_visit`; speech plans gain `remembers`; the referee truth card gains `HISTORY` lines. New speech act `ask_memory`.

## 9. Integration

Depends on phase 7 observations and strength; feeds speech (2), referee (3), narration (1); continuity (9) validates use; knowledge separation (12) tightens what an NPC may *assert* beyond what it remembers; efficiency (26) measures packet tokens.

## 10-14. Examples, persistence, performance, cost, security

Planted gift retrieved at 10, 100 and 400 turns of noise from both the PC's and the NPC's view. Packets are derived per turn and not stored. Each packet is a few indexed queries over at most 200 candidates per focus entity. Adds about 20 tokens per evidence line to the uncached delta. Covert events stay out of NPC views; FTS excludes claim text.

## 15. Testing

Age-stratified retrieval (three ages); perspective exclusion of covert theft; full-text recall of the player's own words; absence; packets present in narration and speech requests; NPC answers a memory question from memory.

## 16. Risks

Lexical cues miss paraphrase ("the coin I gave you" versus "copper") beyond entity links; strength parameters are authored; very busy NPCs could crowd the 400-row window. Live recall accuracy is unmeasured.

## 17-20. Roadmap, acceptance, status, recommendation

Next: continuity validation of history claims (9). Live acceptance: on a 1,000-turn scripted campaign with 50 planted facts, at least 90% retrieved when cued, zero cross-viewer leaks. Implemented and tested offline. Adopt.
