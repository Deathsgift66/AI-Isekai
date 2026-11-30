# 34 Real Mysteries (DS-16)

Phase 34 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `mystery.py`, `turn.py` (creation), `speech.py` (sharing clues, accusations), `referee.py` (the trace found by search; the `clue` effect), `codex.py` (the case file) · Rules: `rules/mystery.json` · Tests: `test_p34_mystery.py` (7)

## 1. Executive assessment

AI mysteries usually cheat: the model decides who did it when the player guesses, or forgets the clues it gave. Here the answer is canon from the first event of the campaign. A crime is generated from the seed at creation: a victim, a stolen keepsake, a culprit with a motive, the scene, and a red herring with an alibi. The truth is one secret claim, held only by the culprit. Each clue is its own claim, held by a particular person or lying at the scene. Code weighs the evidence the player actually holds when they accuse someone. The model narrates all of it and cannot change any of it.

## 2. Ideal player experience

Talk at the well says the water carrier's seal ring was stolen from her house.
- **Asking around:** a porter saw the smith near the house that night; a stallholder mentions the smith owes money all over town.
- **Searching:** the house turns up a smear of black forge soot on the sill; the gate warden remarks that the smith always has soot on his hands.
- **Accusing:** "Somo Tewick stole your seal ring." She is convinced, the case closes, she warms to you, the smith resents you, and the town hears you exposed a thief.
- **Too early:** accusing him before you had proof, she would have wanted proof.
- **Wrongly:** accusing the widow, who was at the inn all night, gives her a grudge and you a reputation for false accusations.

## 3. Structure of a case

| Claim | Held by | Sensitivity | Evidence weight |
| --- | --- | --- | --- |
| Announcement ("X's item was stolen from Y") | The victim; spreads as town talk from the scene (phase 19) | Public | |
| Truth ("C stole X's item") | The culprit only | Secret | |
| Witness ("C was seen near Y that night") | One witness | Local | 1.0 |
| Motive ("C owes money...") | One person | Local | 0.5 |
| Physical trace ("At Y: a smear of soot") | No one; found by searching the scene | Local | 0.5 |
| Connector ("C always has soot on his hands") | One person | Local | 0.5 |
| Alibi ("R was at the inn all night") | A friend of the red herring | Local | Clears R |

Solving needs a total weight of at least 1.5 against the right person, so a witness plus one other clue, or the motive with both halves of the trace.

## 4. Decisions

1. **Fixed at creation, from the seed.** The same seed gives the same culprit; replay is exact; the case is committed with the opening events (turn 0).
2. **Clues are knowledge, not prose.** Sharing a clue is a `tell` of a claim the NPC holds, and finding the trace is a `learn`. The `clue` effect in the referee compiles only for the physical trace of an open case at the current place, so a model referee proposing "the PC learns the truth" is dropped.
3. **Accusations are speech, judged by code.** A statement (not a question) naming someone with words like "stole", "thief" or "did it" in an open case is judged:
   - **Solved:** a `thread_update` to solved, the PC learns the truth, bonds shift, and the town hears a "solved" deed (+2 reputation).
   - **Unproven:** no change.
   - **Wrong:** the accused's resentment, and a "false accusation" deed (−1).
4. **The culprit can confess,** through the existing secret mechanics (phase 12), only to someone they trust enough, and only in private.
5. **No designer names leak.** The case thread lists only the victim and its public title; the Codex shows the clues the PC holds with their sources and never the truth until it is solved.

## 9. Integration

Seeding and the turn engine (turn 0 events), knowledge and secrets (12), speech plans (2), referee search (3), rumour spread (19), reputation deeds (22), relationships (15), Codex threads (31), chronicle (33).

## 15. Testing

- Every campaign has a fixed answer held only by the culprit, nothing on the thread names them, the same seed gives the same culprit, and replay is identical.
- Searching the scene finds the trace.
- A witness shares their clue when asked.
- The verdicts work: wrong, unproven with the right name but no proof, solved with enough evidence.
- An accusation in actual play closes the case.
- The model cannot move the answer: `clue` effects for the truth or a non-physical clue are dropped.
- The Codex shows clues but never the truth before it is solved.

## 16-20. Risks, roadmap, status

One case per campaign at creation. More cases (recurring crimes, cases tied to factions, the watch in the 38C design) can use the same builder on later world events. Accusation detection is lexical; question forms are excluded so that "Do you know who stole it?" is never an accusation. Acceptance: in playtests, players who pursue the case solve it in 70% of attempts, and nobody reports the answer changing. Implemented and tested offline. Adopt.
