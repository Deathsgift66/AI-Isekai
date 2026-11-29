# 12 Knowledge Separation

Phase 12 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `knowledge.py`, `knows.py`, `speech.py`, `mechanics.py` (PC introductions), `turn.py`, `narration.py` · Tests: `test_p12_knowledge.py` (6), plus M2 `knows` tests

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

## 17-20. Roadmap, acceptance, status, recommendation

Next: deception (17), rumor layers (19), semantic leak sampling (26). Live acceptance: zero secret leaks in a 1,000-turn adversarial playtest that tries to extract secrets; names never used before introduction. Implemented and tested offline. Adopt.
