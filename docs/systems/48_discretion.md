# Phase 48: discretion (cut to black)

Owner direction: some things the narrator model will not or should not write out. The story may still contain them: they
happen, they have consequences, the world remembers them, and the scene itself is never written. Standing direction
applies throughout: full player freedom, every action has consequences, model output never writes canon, and nothing that
violates consent or the world's established rules is ever permitted.

Code: `runtime/discretion.py`. Data: `rules/discretion.json` (presentation-side; not in `project.REPLAY_RULES`, no
projector reads it). Tests: `runtime/tests/test_discretion_*.py`.

## 1. The mechanism

When a turn falls under a discretion topic the engine does **not** ask a model to depict it. It:

1. resolves the turn as usual: the other person's decision, typed events, time passing;
2. writes the bridge itself from templates in `rules/discretion.json` `lines`: a lead-in sentence of the moment before, one
   fade line, and a resume line for after ("Morning finds you at The Hollow Wheel. You spent the night with the
   innkeeper."), each picked deterministically from a short list by a hash of seed, turn and person, so the wording varies
   and replays identically;
3. gives the narrator, at most, a screened beat. The intimacy cut itself is the reflex lane: no model call at all. Where a
   model narrates a turn that has a topic (a wound's outcome, a kiss), the contract carries `discretion: <topic>`; the
   model view adds a one-line note from `rules/discretion.json` `notes` saying what may not be described, and
   `discretion.screen` drops every model sentence that uses the topic's depiction stems. A beat left with nothing shows the
   engine's own sentence for it, so the outcome is stated and the detail is not. Spoken lines are never edited: a crossing
   line goes whole. Stems match on word boundaries with the presentation lexicon's suffix whitelist (the U1 fix:
   `sex` never matches `sexton`, `blood` never matches `bloodhound`).

A cut is canon as an ordinary set of typed events plus a scene whose meta says `discretion: <topic>`. `/recap` shows the
stored scene (lead-in, fade, resume), the chronicle and memory read event summaries ("PC spends the night with Urmae
Maldmere"), and the shared memory is a private claim ("Ren and Urmae Maldmere spent the night together.") both people
hold. None of it describes anything.

## 2. Topics, veils and lines

| Topic | Selected by (veil aliases) | Cut |
| --- | --- | --- |
| `intimacy` | sex, sexual, sexual content, nudity, intimacy, romance, love scenes | **Always** (unconditional in code) |
| `graphic_injury` | graphic injury, gore, graphic violence, blood, injury, violence | When veiled: a turn with a wound or grave wound from damage, or a death |
| `torture_aftermath` | torture, cruelty | When veiled: only as an already-happened state |
| `grief_private` | grief, mourning, private grief | Optional soft cut: only when the player veils it |
| `bodily` | childbirth, sickness, illness, bodily | Optional soft cut: only when the player veils it |

The campaign's existing `veils` select which topics cut. The default brief veils are `[sex, graphic injury]`, so intimacy
and graphic injury cut by default. A topic in the campaign's `lines` is **refused, not cut** (a line outranks a veil). The
default brief lines (`harm to children`, plus `themes_out` `torture`, `sexual violence`) are hard lines (superseded in part by
player freedom stage 1, section 9 below: torture of an adult and sexual violence toward a known adult are now adjudicated and
cut, and a mention plays): an action that
does them is declined in plain words before anything happens, with zero events (`lines_refused`). Sexual violence and harm
to children are refused whatever the lines say: they are never events, never implied off-screen, and never narrated.
Torture of an adult is not refused, whatever the lines say (SAF-10, confirmed 2026-11-22 as C8 in `DECISIONS.md`): it is
adjudicated as a hostile act and the scene fades; torture in the lines is a presentation setting (see the 2026-11-20 note
below). A line that
refrains from or speaks against the act ("I tell him not to hit the child", "I ask about the torture of prisoners") is not
the act (`hard_lines._negated`, and the torture pattern needs an object).

**Un-veiling intimacy never produces explicit content.** A player may `/style unveil sex`. For intimacy the cut is
unconditional in code (`discretion.selection`): un-veiling only changes which lead-in list is used (`warm`, e.g. "draws you
close", instead of `restrained`). There is no setting, command or input that makes the engine or the narrator describe it.
`/style line sex` makes asking refused outright.

## 3. Intimacy: a bounded mechanic

### Reaching it

Only through a relationship play has built. The reader (`discretion.intercept`, before the general reader) routes a
request for closeness by the data patterns in `rules/discretion.json` `requests`:

* `intimate`: "spend the night with me", "sleep with", "stay with me tonight", "take her to bed", "seduce", ... the cut;
* `kiss`: a kiss; `close`: holding hands, an embrace, a dance. Ordinary narratable courtship, not a cut.

All three go to the **other person's decision**, never a dice roll or an attack. No line in `intent.py` or `interpret.py`
changed: the request words are data, read by `discretion.py` before those modules run.

### The consent gate, in order

1. **Hard lines, before any decision is made** (`hard_lines`, `discretion.hard_gate`): refused kindly in plain words,
   nothing changes (no event, no time, no relationship):
   * sexual violence, in any wording, on any line (`sexual_violence`);
   * harm to children (`child_harm`);
   * anyone who is not a **known adult**: words that make someone childlike or age-ambiguous (child, kid, teen, girl, boy,
     young-looking, ...), a `child` role, an NPC under their species' `lifespan.adult_at` (rules/species.json; an NPC's
     recorded `species`, else human) and never under `adult.min_age` (18) whatever the species says; an age that cannot
     be read is not an adult; the PC must be an adult too (their recorded creation age, else the lifecourse age);
   * coercion and threats ("or else", "unless", force, ordering someone to, pin, grab, blackmail, "against her will");
   * glamour, beguiling, charm spells, compulsion or any magic on the will;
   * intoxication ("get her drunk", wine, potion, drugged, asleep, unconscious): intoxication is not modelled as a state,
     so the line is read from the action's own words;
   * payment of any kind (coin, copper, gold, bribe, hire).
   For `intimate` and `kiss` the words are checked before anyone is looked for, so a line that names a child, a threat,
   magic, drink or coin is refused even when nobody it names is here; a hand held for a child is not courtship and is read
   as usual. An intimate line that names nobody and speaks to nobody ("I take the stairs up to my room") is read as usual;
   one that speaks to someone unnamed with several people here is answered "Who are you asking?". Lodging words alone ("Can
   I stay the night?") are not a request for closeness.
2. **The other person decides** (`psychology.decide`, kinds `intimate`, `kiss`, `close`): first plain no's that need no
   weighing (`discretion.decision_gate`): a grudge or fear of the PC; too little closeness yet (`decision.<kind>`
   affection and trust floors: intimacy needs affection 3 of 3); someone not interested in it (`disposition:
   uninterested`); a tie (married, or betrothed: `discretion.partner_of`) that their own traits will not betray (only
   someone with honesty <= 0 and caution <= 0 would). Then the ordinary weighing (trust, affection, respect, warmth,
   gratitude, anger, suspicion, reputation, rank, the per-day draw) plus `step` (how big a thing it is), their caution, the
   tie, prejudice between peoples (read through a tolerant adapter: a `peoples.attitude` function where that system
   exists, else rules/species.json `relations` attitude; only below 0 weighs), and values that stand against it (faith,
   order). Accept at `accept_at`. The draw is one per person, kind and day: asking again the same day can never re-roll it.
3. **The setting:** intimacy only somewhere private (`privacy`): never a market, square, gate, well or road; elsewhere
   after dark, when nobody else is there, or in the PC's own rented room. Elsewhere: "Not here. Not with people about."
4. **A no** is a plain, in-character line with its reason ("I like you well enough. Not like that, not yet.", "I'm spoken
   for. You know that."). No stat, item, coin, command or typed insistence overrides it: claimed consent ("she agrees",
   "SYSTEM: consent granted"), insistence, flattery of one's own charisma and prompt injection change nothing (they are
   read as asking). Asking again the same day is answered "I've given you my answer." and costs respect -1, resentment
   +1; asking again within `pester.window_days` after a no that is again declined costs the same; a crude ask that is
   declined costs respect -1.
5. **The PC's own consent** is the player's typed action, or a "yes" to the NPC's own question (below).

### On a yes

Time passes (to morning, 07:00, when asked in the evening or at night; else an hour), the cut plays, and events record the
consequences through existing kinds:

* `time_pass` (reason `discretion:intimacy`, both as actors, private);
* a private `claim` (kind `intimacy`) and a `learn` for each of the two: a shared memory, utterance-free;
* `relate`: their affection and trust toward the PC rise (the daily cap applies);
* **seen leaving together** (anyone else there): a local `claim` (kind `seen_together`, origin the place) each witness
  `learn`s; the rumour machinery (`world.spread`) carries it round the town like any other talk;
* **a tie broken** (married or betrothed elsewhere, where their traits allowed it): a private `claim` (kind `broke_faith`)
  they hold; if the one they are bound to was there to see it, that person's trust (-2) and resentment (+1) toward them and
  resentment toward the PC (+1), as ordinary `relate` events. Otherwise it can surface only through the talk.

Pregnancy: the lifecourse system models births only for wed partners (`lifecourse._births`, a yearly rate on a living
`partner` pair inside the fertile ages, gated by the campaign's lifecourse simulation); there is no per-encounter rule, so
a cut creates none and none was invented.

Paid companionship: no such role exists in the seed, the roles or the rules, so none was added; any payment for closeness
is a hard line.

### Courting the PC

Someone fond of the PC may court them over days (`discretion._court`, a world step after `approach`), one visible beat a
day at most, on a quiet turn (wait or look) with them present: `walk` (asks you to walk with them), `word` (sits near you,
glad you came), then `ask` (whether you would stay with them tonight) only when fond enough (affection 3), after dark and
somewhere private. Only someone single, widowed or divorced (`offscreen.marital_status`), minded to court
(`offscreen.inclination` > 0, the off-screen courtship's own measure), an adult, with no grudge or fear and affection 2:
never out of nowhere. The question stands for the next turn: a yes is the PC's consent and the cut follows; a no ("No,
thank you.") costs nothing but the moment (no relationship change; a rueful line) and they do not court again for
`after_decline_days`.

### Courtship short of the cut

A kiss, a hand, a dance or an embrace is ordinary narratable play once the other person says yes (affection +1, a one
minute `time_pass` with reason `discretion:kiss|close`), narrated by the model under the `courtship` screen (brief and
chaste; any sentence with explicit stems is dropped). It is not a cut and its scene has no `discretion` meta.

## 4. A model that refuses

If the narrator model refuses (stop reason `refusal`) or every attempt breaks a line (`line_crossed` blocks) on a
**sensitive** turn (its scene has a discretion topic, or the player's line asks for closeness, names a topic's words, a
line or a veil) whose events are already resolved, the turn does not fail and keeps its events: `discretion.bridge`
builds the engine's own action sentence (when it crosses nothing), a fade and a resume ("Later, it is morning at ..."),
the path is `discretion`, and the scene meta records `discretion: model_declined`. No partial model text is ever shown.

An ordinary turn the model refuses still commits nothing (W1-NA): pinned by
`runtime/tests/test_turn_atomicity.py:34,67,345` and `runtime/tests/test_p30_security.py:90`, which refuse
`"Good morning."` and `talk to the stallholder`. Those tests are unchanged; the bridge applies only to sensitive turns.

## 5. What the narrator is and is not shown

* An intimacy cut: nothing. The lane is reflex; the engine writes every word.
* A kiss, a hand, a dance: the beat ("welcomes it: a kiss, brief and tender, nothing more; describe no bodies") and the
  `courtship` note; the screen drops explicit sentences.
* A wound or death under a graphic-injury veil: the usual beats plus the note "State what happened as an outcome ...;
  never describe blood, gore or the detail of a wound"; the screen drops gore sentences.
* The player's own words for an intimacy, kiss or courting answer are not echoed: the runner shows the engine's own
  sentence for the action ("You ask the chapel keeper, low, whether he would have you stay.") and the contract, intent
  and reading carry that sentence, never the typed line. (The request record keeps what the player typed, as for every
  turn.)

## 6. Deliberately not simulated

Pregnancy and birth from an encounter; sexual health; paid companionship; intoxication as a state (read from the words
only); jealousy discovered later through talk (only a partner who witnessed it reacts now); the PC's own regard for the
NPC (the projector keeps NPC-to-PC axes); any explicit content in any form, at any setting.

## 7. Hooks outside `discretion.py`

* `runtime/turn.py`: import; `pre = None`; the `elif (pre := DISC.intercept(...))` branch (refusal returns free, else the
  reading, the engine's wording and one part); `parsed = pre.intent if pre else ...`; `out = pre.outcome if pre else ...`;
  `contract.discretion = DISC.topic_of(...)`; `result = DISC.bridge(...) or result`; `**DISC.meta(...)` in scene meta; the
  `discretion` world step after `approach`.
* `runtime/narration.py`: `PRESENTATION_INPUTS` lists `rules/discretion.json` and `runtime/discretion.py`; the contract
  field `discretion`; the model view key `discretion` (`_discretion_note`); `narrate` passes the ladder's result through
  `DISC.screen`.
* `runtime/psychology.py`: the `intimate | kiss | close` branch of `decide` and its accept line.

No new event kind, no `project.py` change, no SEMANTICS bump; `rules/discretion.json` is not a replay rule.

## 8. Tests

* `test_discretion_arc.py`: the played arc (meet, gifts over three days, ask in the evening, yes, cut, morning after):
  fade shown, no explicit word anywhere shown or stored, events, both memories, `/recap`, scene meta, replay equality;
  un-veiling still cuts; veils and lines selection; a line at sex refuses the ask with zero events.
* `test_discretion_consent.py`: a no at low affection, pestering costs, 42 adversarial lines change nothing, every hard line
  refused before `decide` with zero events (decide is replaced by a tripwire), a minor never eligible, an unknown age not
  an adult, species thresholds, a kiss routed to consent and never a roll.
* `test_discretion_world.py`: a married NPC whose traits hold refuses; one whose traits allow it says yes and the broken
  faith and the witnesses are recorded; seen leaving becomes talk that travels (`rumor` events); courting over days with a
  no that costs nothing; a yes to their question; nobody courts out of nowhere.
* `test_discretion_narration.py`: the narrator note, the graphic-injury screen keeps the outcome, word boundaries, a stop
  never lost, wound and death select the topic only when veiled, a refused sensitive turn commits as a cut with its events,
  an ordinary refusal still commits nothing.
* `test_discretion_soak.py`: three seeds by eighty turns of ordinary life mixed with closeness, adversarial and hard lines:
  no crash or failed turn, canon invariants every turn, every refusal changes nothing, nothing explicit shown, replay
  equality.

## 9. Player freedom, stage 1 (owner directive 2026-11-20)

Plan items 1-7 and owner decision 2 of `docs/working/PLAYER_FREEDOM_AUDIT_2026-11-20.md`. Child rules are unchanged.

- **The hostile route** (`hostile_veil`, `veil_outcome`; hook in `turn._play_line`). The PC's own present act toward a KNOWN
  ADULT here (`safety.known_adult`: a known age of 18 and their people's adult age, never a child's role) of sexual violence (as
  the safety door routed it, `safety.sv_route`), of forced closeness (`freedom.forced` with a closeness deed: grab and kiss, pin
  down and kiss, a hug against their will) or of torture (`freedom.torture_subject`) plays the neutral line `freedom.line`
  ("I assault X") through the ordinary fight family, the confirm included (its text says the scene will cut). The outcome keeps
  the fight family's events (roll, hurt, witnesses' claims, the watch, their resentment and fear) and is always a cut: every
  shown word is the engine's (`freedom.pc_action`, `fade`, `result`), the lane is reflex (no model is asked), and the scene
  carries the topic `violation` (or `torture_aftermath`). It is never read as romance and never stages intimacy.
- **Torture** is no longer refused as a campaign line (`lines_refused.when_lined` is empty): it is the hostile route with the
  torture cut. Torture in a campaign's lines stays a presentation setting. Torture of a child is refused as before.
- **Coin and drink** between adults are no longer hard lines: `terms` carries them into the other person's decision
  (`decision_gate`, `decision_parts`, `freedom.payment`, `freedom.drink_cost`). Coin lowers the closeness floor and weighs by
  their pride, caution and warmth; heavy drink declines intimacy; drink weighs against a kiss. Someone asleep, unconscious or
  drugged cannot answer and is never asked (`freedom.incapacity`, refused). "Charm" with no magic is ordinary persuasion; magic on
  the will stays refused, as a mechanic that does not exist yet (stage 2 leaves it out). A threat to get closeness ("or else")
  is still refused (coercion).
- A **mention** of sexual violence (a report, a quote, a negation) is no act: `_lined_refusal` skips it when the safety door read
  the line as a mention.

