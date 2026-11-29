# 32 Lasting Injuries (DS-09)

Phase 32 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `conditions.py`, `project.py` (`condition` kind), `turn.py` (`conditions` step), `referee.py` (audited modifier), `psychology.py` (healer `treat` decision), `context.py`, `progression.py` · Rules: `rules/conditions.json` (hashed into `rules_version`) · Tests: `test_p32_conditions.py` (7)

## 1. Executive assessment

Before this phase, harm was a number: hit points went down and never came back, and a fall weeks ago changed nothing about today. Lasting injuries make the body part of the story. A blow leaves a bruise, a wound or a grave wound, at a body site. That changes what the character can do until it heals, heals on a real schedule, can be tended by a healer, and a grave wound leaves a mark for good. Everything is code, with no model calls.

## 2. Ideal player experience

You fall from a roof. Your left leg is wounded, about four days to heal, and climbing and sneaking are harder until then. The herbalist binds it, and two days later it's fine. Your hit points come back as it heals. A sword cut that nearly killed you heals in ten days but leaves a limp that you carry for the rest of the campaign. Narration knows about the limp, and so does `/progress`.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Injuries forgotten | Every injury is a `condition` event on the entity (`conditions.<cid>`); context and `/progress` describe active ones and scars |
| Invented maladies (curses, plagues) from model text | The projector accepts only rule-listed kinds and sites, and the change must state exactly what the payload says |
| Unexplained roll penalties | The modifier is recorded in the roll's `mods`, citing the condition atom; at most −2 |
| Injuries that never end | Recovery time by severity (1, 4 or 10 days), shortened by endure rank (−10% per rank, never below 40%), healer treatment (halves what remains, once) and rest (−20% of what remains, once a day) |
| Punishing permanence | Only grave wounds scar; only a leg scar (a limp) keeps a mechanical effect (athletics −1); the others are marks |
| NPCs immune | The same rules apply to everyone; a hurt NPC already raises a remedy errand (phase 24) |

## 4. Decisions

1. **Derived from damage, never declared.** Conditions come only from `damage` events, which come only from resolved actions, so nothing can be injured by narration alone.
2. **Site-based effects.** Arm, leg, ribs and head each affect a few skills; this is easy to read, easy to narrate, and keeps the modifier small.
3. **Healing returns hit points.** This closes the long-standing gap in which hit points never recovered.
4. **"Practice speeds recovery"** is read as conditioning: endurance rank shortens healing, and deliberate rest (the `rest` family) trims what remains.

## 5-8. Components, data

`conditions.severity_for / from_damage / active / skill_mod / due / treated / rested / describe`. Event `condition {entity, cid, status active|healed|scar, kind, site, why damage|treated|rested|healed|scarred, by?}` with change `conditions.<cid>` set to a dict `{kind, site, status, since, heals_t, amount, treated, rested_day?}`. A healer decision is a phase 14 `decide("treat")`, accepted only by healer roles (healer, herbalist, midwife, chapel keeper, priest) when there is an untreated wound.

## 9. Integration

Phase 3 referee (grammar failures hurt; modifier at roll time), phase 14 decisions, phase 23 endure rank, phase 24 remedy errands for hurt NPCs, phase 10 context (`pc_condition`), phase 11 causes (the condition cites its damage), phase 31 Codex (`/progress`).

## 15. Testing

- Severity scale.
- A failed climb leaves a condition that heals on time and returns hit points; replay is identical.
- A leg wound lowers athletics by exactly 1 with an audited source, and leaves persuade alone.
- A grave leg wound scars into a limp.
- The projector rejects invented kinds, unknown sites and payloads that disagree with the change.
- A healer tends the worst wound and halves the time left; a non-healer declines.
- Rest trims recovery once a day.

## 16-20. Risks, acceptance, status

The durations are authored. A model narrating a wound must stay consistent with its site; the scene context gives it the site, but live accuracy is unmeasured. Acceptance: in playtests, players can say what is wrong with their character and how long it will last, and fewer than 10% find injuries punishing rather than meaningful. Implemented and tested offline. Adopt.
