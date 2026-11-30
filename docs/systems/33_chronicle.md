# 33 Chronicle (DS-15)

Phase 33 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `chronicle.py`, `recall.py` (second-person verb agreement), `turn.py` (`/chronicle`) · Rules: `rules/chronicle.json` · Tests: `test_p33_chronicle.py` (3)

## 1. Executive assessment

Long campaigns need a way to look back that is honest and cheap. A model-written recap invents, compresses away what mattered, and costs tokens each time. The chronicle is the player character's journal assembled from the observation index (phase 7). Every line is an event the character perceived or a fact they were told, rendered in the second person, dated, and citing the event id it came from. Reading it is free.

## 2. Ideal player experience

```
Day 1
  You came to Resmere Market. [EVT-000098]
  You met Bodsus Theford. [EVT-000102]
  Noted about Bodsus: pet, a black cat named Ash. [EVT-000105]
  You pay Bodsus Theford 2 copper. [EVT-000108]
Day 3
  You learned from Bodsus: Bodsus's cat Ash died. [EVT-000125]
```

The cat died on day 2 while you were away; it enters your story on day 3, when you were told.

## 3. What goes in

| Source | Rule |
| --- | --- |
| First arrival at a place | `move` of the PC to a place not seen before in the chronicle |
| Meeting someone | An introduction utterance addressed to the PC |
| Details noticed | `author` details established in the PC's scenes |
| Facts learned | `learn` or `tell` events to the PC, with the teller; talk about the PC itself stays in `/standing` |
| Deeds and turns of fortune | Promises made, kept or broken; injuries (wounds and worse) and healing; discoveries; deaths witnessed; rank-ups; trade (salience thresholds in rules) |

Small talk, rolls, time passing and anything the PC did not perceive are left out.

## 4. Decisions

1. **Events, not summaries.** The chronicle cannot drift from canon, because it is a query over canon filtered through the PC's perception.
2. **Citations on every line.** Players and support staff can trace any line to its event; `/correct` (phase 9) has a target.
3. **Second-person agreement fixed at the source.** `recall.render_text` now says "You pay", not "You pays", so recall packets read better too.

## 5-8. Commands

- `/chronicle`: the last 7 in-game days.
- `/chronicle day N`: one day.
- `/chronicle all`: the whole story, capped at the last 60 lines.

## 9. Integration

Phase 7 observations, phase 8 rendering, phase 31 Codex (the same perception rules; the Codex is by subject, the chronicle by time), phase 32 conditions, phase 22 promises, phase 29 (free commands).

## 15. Testing

- The chronicle tells the story with real event citations.
- An off-screen death appears only on the day the PC is told, credited to the teller.
- Day filters work, and reading costs no turn.

## 16-20. Risks, acceptance, status

Very long campaigns produce many lines. The day filter and line cap handle reading; chapter headings by place or arc are a natural next step. Acceptance: players can reconstruct what happened in a session from the chronicle alone. Implemented and tested offline. Adopt.
