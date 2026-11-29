# 09 Continuity

Phase 9 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `continuity.py`, `prose.py` (`detail` segments), `narration.py`, `turn.py` (`record_details`, `/correct`) · Rules: `rules/continuity.json` · Tests: `test_p09_continuity.py` (5)

## 1. Executive assessment

Canon facts were already protected: the projector rejects stale writes, corrections supersede atoms, recall is perspective-filtered. What still drifts in long campaigns is presentation: a door that was red becomes blue, noon is narrated as night, drizzle becomes sunshine, someone who left town is "here", the purse holds a different sum. This phase gives the narrator a way to make a small detail binding, checks prose against canon on every scene, lets the player correct a presentation detail, and audits a whole campaign.

## 2. Ideal player experience

Once the inn's door is described as red it stays red in every later visit, because the scene card says so. The narrator never describes moonlight at midday or sunshine in the rain, never puts an absent friend in the room, and never miscounts the player's coin. If the player notices a slip, `/correct The Lantern Crown door is green` fixes a presentation detail on the spot; anything else is logged for review, and the player's word never rewrites world facts.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Descriptive drift across scenes | `[detail ENTITY key=value]` segments become `author` patches on the entity's `details` section; established details appear in every later scene card |
| Contradicting an established detail | Conflicting or invalid details are dropped before canon (they are optional, like texture) |
| Absent people described as present | Prose names of known NPCs not present and not in the recall packet are flagged |
| Wrong time of day or weather | Lexicons per day part and weather state |
| Wrong coin count | Numbers next to the PC's purse checked against inventory |
| Players unable to fix slips | `/correct` retcons presentation details with `retcon: true`; other reports logged |
| Undetected drift over a campaign | `continuity.audit` finds details rewritten without retcon and scenes shipped with continuity findings |

## 4. Decisions

1. **Binding detail admission is opt-in by the narrator and capped at two per scene**, keyed `key=value` so conflicts are decidable by code. Free-text details are not stored; texture stays non-binding.
2. **Presentation corrections are canon events** (`author` with `retcon`), auditable and replayable. World facts can be corrected only by the `correction` event path, never from player text.
3. **Prose checks are repair-level**: they trigger repair or regeneration but never block a turn on their own, because lexical checks have false positives.

## 5-8. Components and data

`details(state, eid)`, `parse_detail`, `check_details`, `check_prose(segs, names, present, remembered, part, weather, inventory)`, `audit(store)`. Contract `continuity {names, part, weather, pc, inventory, allowed, details}`; scene card section "ESTABLISHED DETAILS"; scene metadata `final_findings`; meta `continuity_reports`.

## 9. Integration

Uses recall packets (8) to allow mentioning absent people the PC remembers; consumes calendar weather; feeds variety (details are not "worn phrases"); phase 11 will connect corrections to causal dependants; phase 20 adds physical-law checks.

## 10-14. Examples, persistence, performance, cost, security

Door detail established, rejected when contradicted, corrected by the player. Details replay exactly. Checks are regex passes over a scene. Details add a few tokens to the cached scene block. Player corrections cannot touch attributes, inventories or relationships.

## 15. Testing

Detail becomes canon and appears in a later scene card; conflicting, invalid and foreign details never reach canon; four prose checks with positives and a clean negative; recall exemption; `/correct` retcon and report logging with replay equality; audit flags a rewrite without retcon.

## 16. Risks

Lexical time and weather checks can be fooled by figurative language ("a sunny smile"); details beyond `key=value` are not captured; semantic contradictions ("the empty room" when people are present) need sampled model review (phase 26).

## 17-20. Roadmap, acceptance, status, recommendation

Next: causal links for corrections (11), physical consistency (20). Live acceptance: in a 1,000-scene run, the audit finds zero unretconned detail rewrites and fewer than 1% of scenes ship with a continuity finding. Implemented and tested offline. Adopt.
