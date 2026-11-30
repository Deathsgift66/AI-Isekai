# Phase 44: customization tiers U1 (presentation) and U2 (character)

Spec: `docs/proposals/outclass_ai_dungeon_v1.md` section 7 rows U1 and U2; acceptance row CA-1. Owner rulings that bind: no
onboarding questions (defaults apply; preferences change later by command or in play) and D10b (an established relative needs a
persistent identity; narration never manufactures family).

## U1 presentation

Settings per campaign: `length` (short, medium, long), `tone` (plain, lyrical, terse, wry, grim, or the world's own), `pov`
(second, third), `tense` (present, past), and the player's `lines` and `veils`. Set with `/style` (`/style length short`,
`/style pov third`, `/style line <topic>`, `/style veil <topic>`, `/style unline|unveil <topic>`, `/style reset`). Tunables:
`rules/presentation.json` (not in `project.REPLAY_RULES`; it is a `PRESENTATION_INPUTS` file, so it changes `presentation_version`).

* **Canon impact none.** The narrator still writes the canonical form (second person, present tense). `NarrationResult.segments`
  and `.text` stay canonical: canon, validators, variety, pacing, the recorded utterances and the stored scene text read those.
  `presentation.display` builds the player's text from a copy: shape the length, enforce lines and veils, then move the prose to the
  chosen person and tense. Quoted speech is never re-voiced. `NarrationResult.shown` is what the player reads; `narrate` and
  `lock_speech` attach it.
* **Recorded and reproducible.** Settings live in the campaign config (`style`, `lines`, `veils`); every change is appended to the
  `style_log` meta (turn, settings). The narration contract carries a snapshot (`style`), so `/renarrate` reproduces a scene under the
  settings it was played with. The display is kept in the scene's meta (`display`); `/recap` and a resume read it through
  `presentation.scene_text`.
* **Lines and veils.** A line is never narrated: a sentence that crosses one is dropped (player words included). A veiled topic is
  narrated as a fade (a short fade line, one per run of crossing sentences). A topic matches its own words and, where it is in the
  typed lexicon in `rules/presentation.json`, the stems that stand for it. Model narration also gets both in the prompt contract
  (existing `Never depict` and `Fade out` lines, plus a fade instruction).
* **Length.** The narrator's word target is `pacing target x length multiplier` (`narration.target_for`); `contract.word_target` stays the
  pacing one, and `presentation.baseline_words` measures a model scene against it, so length never changes pacing. For the template
  narrator, short drops colour and secondary sentences (never a sentence that says who is present) and long adds a place colour
  line before the stop; the colour line is not repeated back to back.
* **Person and tense.** A verb lexicon (rules) drives the transform: `you` to the PC's name or pronoun (name for the first subject, where
  another person in the scene shares the pronoun, and always for a lone `they`), verbs conjugated, past tense for the whole narration.

## U2 character

`/character` shows the sheet; `/pronouns`, `/appearance`, `/character sheet|note|relative`. Each is an `author` event on the PC (ledgered,
replayed like every other): pronouns in the `pronouns` section (retcon to change), appearance as a `key: value` line in `details` (the
narrator is shown it as the stranger's view of the PC; a rewrite is a retcon), the sheet and identity notes in their own sections (the player's;
never sent to the narrator as fact). Identity grows through play: `/character` adds what play has made of the PC (`progression.summary`).

* **Pronouns** are used by third-person narration, and `presentation.check_pc_pronouns` (called from `narration._validate`) holds
  narration and NPC speech to them (a finding in a sentence that names the PC and no one else); the prompt tells the model.
* **D10b.** `/character relative ...` is recorded as an unverified claim (`claims` section). It creates no entity, no kin link, no relation,
  and is not sent to the narrator. A relative becomes real only through the existing establishment path (`codex.dependant_from_detail`).
* **No setup questions.** Nothing is asked at campaign start; defaults apply; nothing is recorded unless the player chooses.
  Superseded by the owner's 2026-11-11 ruling: phase 46 (`46_character_creation.md`) asks "who are you" at the start; every
  question stays skippable and a campaign with no answers is unchanged.

## Replay

No new event kind, no `project.py` change, no SEMANTICS bump. Old campaigns have no `style` config and render exactly as before. `rules/presentation.json`
is not in `REPLAY_RULES`, so `rules_version` is unchanged.

## Tests

`runtime/tests/test_u1_presentation.py`, `runtime/tests/test_u2_character.py`.
