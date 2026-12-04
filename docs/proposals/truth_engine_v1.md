# The engine holds the truth; the AI designs the scene (v1, plan)

Owner direction (2026-12-01): "make mechanical hold the truth and stop trying to make it design scenes". The engine keeps
canon (who is where and alive, money, items, time, what each person knows, relationships) and the safety lines, and checks
what the AI proposes. Scenes, events, reactions and wording are the AI's. With no model connected, the engine writes only a
plain minimal fallback. Based on two read-only audits of the code (2026-12-01).

## 1. What the audits found

- **Scene-writing in code** is about 6-8% of runtime Python (about 4-6k lines) plus about 100-150KB of written text in rules:
  the speech realiser (speech.py surface, voice.realise, rules/realiser.json 36KB), scene openers and recaps
  (scenecraft.py establishing/wake/bridge, rules/scenecraft.json), outcome wording per action family (referee.py:341-452,
  outcomes.py ~500 lines, rules/outcomes.json), ambient and texture lines (place.ambient_lines, texture.py), witness
  reactions (turn._witness_reactions), closing and pacing pickers (variety.py, pacing.py), encounter and road-event text.
- **Truth is already separate from text** in most places: effects (time, coin, items, hurt, clues, relationship changes)
  are canon; the wording rides on beats. So the change is mostly *deleting or shrinking text*, not rebuilding the engine.
- **Interruptions**: about 28 kinds of question, confirmation or refusal. Worst for play: "Do you mean to do that, or are
  you saying it?" (high), the Realism journey question (high), road refusals (high in travel), amount and quantity
  questions, who/which questions, fixture refusals ("There is no tree here"), and "That cannot happen right now".

## 2. The rule

| The engine (code) | The AI |
|---|---|
| Keeps canon: places, people, life and death, hp and wounds, money, items, time, knowledge, relationships | Decides what the scene is: what happens, who reacts and how, surprises, encounters |
| Rolls dice and applies caps (difficulty, harm, prices) | Words everything the player reads |
| Blocks only what breaks a canon fact or a safety line, and says why in one plain fact | Turns that fact into the scene ("you look for a tree; the square is all cobbles") |
| Records the AI's proposals as events once checked, so they are remembered and replay | Proposes structured changes (an encounter, a reaction, an effect) for the engine to check |
| Offline: a plain fallback (beat facts, one neutral line per act) | — |

Safety lines and minor protections never move: every gate stays in front of every reading, including best-guess ones.

## 3. Plan (each step its own gate: tests, full suite, adversarial run)

**Step A, stop interrupting (biggest effect, mostly deletions)**
1. "Said or done?": quoted is speech, unquoted is a deed; if the AI reader is connected and torn, it decides. No question.
2. Risk confirmations only where the PC could die or lose something permanent (and real-money account limits). Other
   risk goes ahead; the consequence is narrated. `/confirm on` brings all questions back for players who want them.
3. Journey: straight through by default (it already stops on hunger or exhaustion); "stages" stays as an option, not a
   question.
4. Amounts and quantities: defaults (one item; a wait to the next part of the day; "some coin" is the price or a small
   tip), stated in the result. Ask only when an unstated sum would leave the purse.
5. Who/which: the only candidate, or the one last spoken to or looked at; the AI reader decides otherwise. Safety
   who-questions about a possible child stay exactly as they are.
6. Refusals become one-line facts the AI narrates, with what *is* there: fixture gaps, absent people, no shops on the
   road, an unknown place, an unheld power. The bare "It cannot be done here." goes.
7. "That cannot happen right now": state the reason, or retry the turn without the offending effect.

**Step B, stop designing scenes**
1. Outcome wording: beats carry the band and the effects; the AI narrates them. Code keeps one neutral offline line.
2. Speech: the plan (act, what may be said, price, trust and secrecy gates) stays; the sentence surface goes to the AI.
   Offline: one plain line per act.
3. Scene openers, recaps, ambient lines, closings and pacing pickers: given to the AI as facts or dropped; offline keeps
   the look description from state.
4. Witness reactions: code says who saw what; the AI writes how they react.
5. Encounters and road events: the AI proposes (see wilderness_encounters_v1.md 4a); code checks caps and records.

**Step C, small-model and offline modes** (the old Phase 2) are then the *plain fallback* tier, smaller than before because
there is less scene text to keep.

## 4. What does not change

Replay, memory provenance, safety gates, saved games, world packs. Changed test expectations are justified one by one
(many existing tests assert today's questions and wording; those become tests of the new default instead).

## 5. Size

Step A about 2-3 days; Step B about 4-6 days (speech is the largest part); Step C as planned before. Rough figures.
