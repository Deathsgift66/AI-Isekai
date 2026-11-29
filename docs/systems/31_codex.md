# 31 Codex

Phase 31 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `codex.py`, `turn.py` (`promote_dependant`, `dependant_life`, `/codex`, `/who`, `/place`), `speech.py` (sharing news) · Rules: `rules/codex.json` · Tests: `test_p31_codex.py` (9)

## 1. Executive assessment

Players invest in a persistent world through the people and places they come to know. They need to look that knowledge up without asking a model to remember it, and the record has to be honest: what *their character* knows, from where, and as of when. It must not show what is true in the world, or what a model guesses. The engine already keeps three layers apart:
- **World truth:** canon state and claims, with truth.
- **NPC knowledge:** beliefs with source and certainty, and decaying observations.
- **Player-character knowledge:** observations, beliefs from witnessing, being told, rumor or suspicion, and verbatim testimony.

The Codex is a free, read-only projection of the third layer. This phase also makes the beings characters mention real, so the world can change them while the player is away.

## 2. Ideal player experience

- **Day 1.** The stallholder mentions her black cat Ash. `/who Bodsus` shows "Pet: a black cat named Ash (day 1, described in narration)".
- **Away.** The player rides to another town; on day 2 Ash dies. Her Codex entry does not change, because the character does not know.
- **Day 3.** The player returns and says hello. She shares the news first. The entry now adds "Bodsus's cat Ash died (day 3, told by Bodsus)" and still records that she had a black cat named Ash.
- **Kin.** A brother she mentions "in Nodenwick" lives there and can be met.
- **Places.** `/place` shows when you were last somewhere, who you know there, what you saw there, and the talk that had reached it by your last visit, which goes stale when you have been away.

## 3. Design: what each line may say

| Section | Source (player-character layer only) | Label |
| --- | --- | --- |
| Name or epithet | `names_known` (introductions); otherwise "the stallholder" | |
| Identity | Role (visible); workplace only if the PC has been there; kin relation if the owner is known | |
| What you know | Details established in the PC's scenes (`author` events), each with its day | "described in narration" (a narrated detail is never shown as more certain than that; P1-1a), or "as you corrected it" for a `/correct` |
| Beliefs | PC beliefs about the person or their dependants | "you saw it", "told by Bodsus", "heard as talk" or "you suspect it" (marked "unconfirmed") |
| What they told you | Their own lines to the PC, verbatim: testimony, not truth (a lie stays a claim until caught) | "denied something" for lies |
| Open between you | Promises and debts | |
| Recently | Events the PC perceived that involved them, rendered from the PC's view | |
| Last seen | The PC's last observation involving them, or "Here now." | |
| Status | Only what the PC was told or saw (for example "dead, as far as you know") | |
| You used to believe | Superseded PC beliefs, kept | |

Never shown: true status, secrets the PC does not hold, the NPC's numeric feelings, anything observed by others only.

### Factions and stories (threads)

| Entry | What it may show | Never shown |
| --- | --- | --- |
| Faction | When the PC first heard of it: the first scene that named it, including paraphrases. A paraphrase is a distinctive word from its name, goal or plans plus its kind of group ("the barge company", "smith's guild", "the river traders"), or the capitalised head noun alone ("the Company") when no other faction shares it. These words are only used to recognise mentions and are never displayed; first mentions are indexed incrementally; where it is based only if a scene showed the faction and that place together; the PC's beliefs about it with source and certainty; talk about it that had reached a town by the PC's last visit; superseded beliefs | Its true goal, plans or clock |
| The PC's own thread | The PC's own aim in their own words, its stage, and the people in it the PC knows | |
| Another thread | A title the PC could give it ("Something unresolved around the stallholder", or the news's own "Word from ..."); the hints narration actually offered (someone seemed preoccupied, news from afar), with days; updates the PC witnessed; its stage only if they saw it change | The designer's name for it, its hidden stakes, deadline or heat |

`/codex` lists people, places, factions and stories; `/codex <name>` opens any of them, and `/who` and `/place` remain.

## 4. Dependants and life off-screen

- **Creation.** A `[detail OWNER key=value]` whose key is a dependant word (pet, cat, dog, horse, bird, goat, brother, sister, son, daughter, wife, husband, mother, father, child) creates a linked entity:
  - an animal is a `creature` at the owner's home;
  - a relative is a minor `npc`, placed in the settlement the value names, otherwise at the owner's home.
- **Naming and attachment.** The name comes from "named X" or a proper noun, otherwise "Bodsus's cat". The owner gains affection 3 toward it, so a death causes grief through the existing affect rules.
- **Animal deaths.** Animals have a small deterministic daily chance of dying (0.15% a day by default). The death is a `status_change` witnessed by those present, with a `loss` claim learned by the owner and anyone there.
- **Sharing news.** When the owner next greets or talks with the PC, a recent loss the PC has not heard comes first (act `share_news`). It becomes a `tell`, so the PC's belief is sourced "told by" the owner.

## 5. Decisions

1. **A projection, not a journal.** Nothing is written for the Codex, so it cannot drift from canon or leak: it is recomputed from the PC's own records on request, and reading it is free (no turn, no model call).
2. **History is kept.** Details persist and superseded beliefs move to "You used to believe". Ash is never erased.
3. **Staleness is honest and silent.** The Codex never says "this may be out of date". Like a person's memory, it is simply as of when the character last learned something.
4. **Testimony is not truth.** What people say is quoted, not promoted to fact; lies become visible only when the PC catches them (phase 17).
5. **Human relatives do not die at random.** Only animals have off-screen mortality; human deaths stay with authored threads and consequences. This is an owner decision.

## 9. Integration

Knowledge separation (12), recall (8), lies (17), affect and grief (6), relationships (15), continuity details (9), first-visit population (27; kin are real people there), consequences talk (22) and place talk (19). Commands are free under billing (29).

## 15. Testing

- A mentioned pet becomes a creature its owner loves, and the Codex shows it with its day.
- The full Ash scenario:
  - the death happens off-screen and the PC's Codex does not change;
  - the owner knows and the PC does not;
  - on return the owner shares the news first, sourced as told by her, with history kept;
  - replay is identical.
- The Codex never shows a stranger, an unknown name or a secret.
- A brother named in another town lives there.
- `/codex` and `/place` are free and reflect visits.
- Threads show the PC's own aims, but never another thread's stakes or deadline.
- Paraphrased faction names are recognised, with no false hits on "keep company" or "a company of players"; a faction heard of only by paraphrase enters the Codex.
- Factions never show their true aims; a rumour about one appears labelled "heard as talk" and "unconfirmed".

## 16-20. Risks, acceptance, status

Dependants need the narrator to tag details with the right keys, which is covered by the narration prompt's detail rules; live accuracy is unmeasured. Live acceptance: in playtests, players find a person's entry accurate and spoiler-free in 95% of checks, and returning players recognise outdated entries only through play. Implemented and tested offline. Adopt.
