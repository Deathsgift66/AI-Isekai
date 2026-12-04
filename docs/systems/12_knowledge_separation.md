# 12 Knowledge Separation

Phase 12 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `knowledge.py`, `knows.py`, `speech.py`, `mechanics.py` (PC introductions), `turn.py`, `narration.py`, `referee.py` (prompt gate) · Tests: `test_p12_knowledge.py` (6), `test_knowledge_gate.py` (priority 3 corpus), plus M2 `knows` tests

## 1. Executive assessment

Knowledge leaks are the most immersion-breaking continuity failure: an NPC who knows your secret, a narrator who reveals what the character cannot see, a stranger who greets you by name. Knowledge already had routes (learn and tell events, the layered `knows()` query, perception-filtered recall). What was missing was a firewall around the models, which can write anything. This phase checks every model-facing output against what its viewer holds, and closes the name gap in both directions.

## 2. Ideal player experience

Nobody mentions the smith's pawned seal unless they were told or saw it. A friend who knows someone else's secret keeps it unless they trust you completely, and only then passes it on. The narrator describes the stallholder's nervousness but never its cause. A shopkeeper calls you by name only after you told them your name.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Narration revealing a secret the PC lacks | `secret_leak` (block) on narration text with two or more distinctive words of an unheld secret |
| NPC line revealing a secret that NPC lacks | `npc_knowledge_leak` (block), checked against that NPC's holdings via `knows()` |
| Truth-seeing referee passing secrets to the narrator | Referee beats sanitised before narration; count recorded in scene metadata |
| NPC using the PC's name unasked | `name_not_known` (block) unless the PC introduced themself to that NPC (`I'm Ren`, `my name is Ren`) |
| Secrets about others shared freely | Only by an NPC that holds the claim, and only at trust 3; otherwise deflect |
| Secrets in search results | Claim text is excluded from full-text search (phase 8) |

## 4. Decisions

1. **The firewall data never reaches the model**: distinctive word lists live in `contract.knowledge` for validation only.
2. **Detection by distinctive words** (length ≥ 5, not common, names excluded) with a two-word threshold: cheap and deterministic, tuned to avoid flagging names or generic words.
3. **Holding means any `knows()` layer below 4** (personal belief, group knowledge, place rumor), so phase 19's rumor spread will extend knowledge without code changes here.
4. **Names are knowledge in both directions**, stored in the same `names_known` table.

## 5-8. Components and data

`distinctive`, `secret_words`, `holds`, `known_secrets`, `leaks`, `sanitize_beats`, `check_segments`. `World.holds`. Speech topic kind `secret_other`; rule `trust_to_reveal_other`. PC utterances carry `introduce` when the player states their name. Contract `knowledge {secrets, pc_known, npc_known, names, pc_names, knows_pc_name}`; scene metadata `referee.sanitized`.

## 9. Integration

Uses beliefs (projector), `knows()` over the live index (7), perception (7), recall (8), speech (2), referee (3). Social intelligence (17) will add deliberate lies about held claims, which this firewall permits because the liar holds what they distort; rumor spread (19) feeds the place layer.

## 10-14. Examples, persistence, performance, cost, security

A narrator draft containing a secret is repaired or falls back to template; a referee beat naming a secret is replaced by "you cannot tell from here". Holdings are recomputed per turn from canon. Per turn: one `knows()` query per secret per present viewer (small sets). No model calls. This is the primary defence against prompt-injected attempts to extract secrets through narration.

## 15. Testing

Leak detection positives and negatives; narration with an injected secret never ships it; NPC lines checked per speaker including the name rule; PC introduction recorded; referee beats sanitised; secrets about others require holding and trust 3.

## 16. Risks

Paraphrased secrets ("she sold the guild's mark") evade word matching; a sampled semantic check is planned in phase 26. Inference ("you could guess from the ash on his sleeve") is not modelled as knowledge yet.

## 16a. Priority 3 (2026-12-03): prevent first, detect second

**Why paraphrases passed.** `leaks` asked for two or more of a secret's *exact* distinctive words (length >= 5, names stripped) with rarity weight >= 1.5. A paraphrase shares meaning, not tokens: "hocked a ring that belonged to somebody else" has none of `pawned`, `something`; after names are stripped many secrets keep only one rare word (S1 keeps `pawned`; `something` is everyday), so even "pawned something that was not his to pawn" scored 1.25. Short key words (`debt`, `owes`, `pawn`, `saw`) were below the length floor, and inflections (`reports`/`report`, `stole`/`stolen`) did not match. A check that reads output after generation can only ever be a second line.

**Where canon reaches a model, and what guarded it before.** Every request is built in four places: `narration.build_request` (narrator, repair, regenerate), `referee._model_proposal` (`truth_card`), `texture.request` (live colour packs) and `harm_check` (the player's own words only). The narrator's contract is the only route for NPC speech: plans are voiced by the narrator, so a plan is read by a PC-viewpoint model.

| Path | Viewer | Before | Now |
| --- | --- | --- | --- |
| Beats `fact`/`plain` (mechanics, referee beats) | PC | referee beats: `sanitize_beats`, secrets only, exact words | gate (PC), all withheld claims; referee beats also gated, a clue this turn's events teach is let through |
| Speech plan `say`/`plain`/`recent` (`speech.plan`) | the speaker, said aloud | topic labels ("a private matter"), trust gates; no check of what the line carries | gate (speaker must hold it): another person's secret can never be voiced |
| Speech plan `remembers`, `want`, `mood` (`turn._speaker_memories`) | PC and speaker | `recall._evidence:472` drops `secret`-visibility events the PC lacks; `private` events and local clue beliefs pass; `_clean_memories` regex | structural: a line whose event or belief carries a claim either lacks is dropped; then the text gate |
| `remembered` (`turn._narrator_memory`) | PC | perceived events only | structural (carried claims) + gate |
| `context`, `since_last_visit`, `ambient`, scene card (`location`, reference sheet `manner`/`stance`), `established_details`, `previous_scene_tail`, `speech_history` | PC (history: its speaker) | public/local claims only in `town_news`; nothing on free text | gate on every item |
| Scenecraft bridge (`previously`, `_threads`) | PC | chronicle of perceived events; held clues only (`MYS._holds`) | unchanged (already PC-perceived; CLI text, not a model prompt) |
| Pertinence ledger | PC | adds held items and wounds only | unchanged (adds no claims) |
| Referee `truth_card` history (`referee.py`, `recall_ev(None)`) | truth-seeing | every candidate event, unperceived ones marked: e.g. "Nawe carries a secret (the PC did not perceive this)" | lines carrying a claim the PC lacks dropped by id; unperceived learn/tell/claim events dropped; text gate |
| `texture.facts` news | town | public/local true talk | also never a mystery clue or truth |

No sampled offline play (brief_example, ~20 turns of probing questions) put a secret statement verbatim into a request: the leaks were structural possibilities, not observed events. The referee card did carry the existence and holder of secrets.

**The gate** (`knowledge.gate_data`, `knowledge.Gate`, `narration.screen_contract`, `referee.referee_gate`). One rule per turn: the *withheld* claims are secrets, private matters, and the clues and truth of an unsolved mystery (`knowledge.restricted`); a viewer holds one by a staged belief or any `knows()` layer below 4, or by being told it this turn (a staged tell or learn, a plan's `claims`). Pieces that name their claim are judged by id; free text by the claim's own words (concepts, see below; public talk's words weigh as everyday; every word of the claim, names included, also blocks). A blocked list item is dropped; a blocked `fact`/`say` is replaced by what is visible / "says nothing of substance on that". It runs on the contract itself, so the template floor, the validators and the stored contract read the same text; it is idempotent; `screened` is counted in the contract's validation-only knowledge and the request metadata. The player's own words (player_input, "you:" lines) are never screened.

**The second line.** `leaks` now compares concepts: a light stem, then a generic word family (`rules/narration.json` `leak_concepts`: pawn/hock, steal/stole/thief/lifted, locket/pendant, debt/owe, report/inform, accent/vowel, drunk/drink, witness/saw, deadline/due ...). Short family words count; names are dropped as words, never as concepts; a text with every word of a secret (one rare) is a leak.

**Measured** (`runtime/tests/test_knowledge_gate.py`, corpus `fixtures/knowledge_leak_corpus.json`, 88 cases):

| | Before | After |
| --- | --- | --- |
| Prompt injection cases kept out (22 narrator, 2 referee; plus 3 injected real-game turns) | 0/24 (no assembly filter) | 24/24, and the 3 game turns; 13/13 controls (held, public, told this turn, lexical traps, one real-game tell) still reach the model |
| Post-hoc recall, verbatim / paraphrase / indirect / implied / NPC boundary / unauthorised PC | 5/5, 0/10, 0/5, 1/5, 5/6, 2/5 (13/36) | 5/5, 4/10, 3/5, 1/5, 6/6, 4/5 (23/36) |
| Post-hoc false positives (16 clean lines) | 2 | 1 (K09: public theft news equals the mystery's truth minus the culprit's name, which is stripped) |
| 26-case review set (seen while choosing families: optimistic) | 1/10 leaks, 0/16 FP | 6/10, 0/16 |

**Gaps.** Paraphrase, indirect and implied disclosure by the model are still mostly undetected after generation (13/36 leaks pass); prevention makes them unlikely (the model never sees what it would paraphrase) but not impossible for things it can infer from what it does see (a guarded manner, a `want` like "keep the talk away from their own affairs"). A memory answer that passes on a held clue ("tells what they saw: ...") stages no tell, so the PC is not recorded as holding what it was told; the gate lets the line through because the speaker holds it. Local non-clue talk is not gated (it travels by the place layer). Text gating of engine strings is word-based: an engine line that rewords a claim would pass, which is why the structural (id) filter is applied where provenance exists.

## 17-20. Roadmap, acceptance, status, recommendation

Next: deception (17), rumor layers (19), semantic leak sampling (26). Live acceptance: zero secret leaks in a 1,000-turn adversarial playtest that tries to extract secrets; names never used before introduction. Implemented and tested offline. Adopt.
