# Gameplay quality v1: making "is it fun, natural and alive" an acceptance criterion

Status: proposal, offline evidence only. Written for batch W1-QE at integrated tip `1dcce21`. It extends
`docs/systems/audits/round_5_narration/F_evaluation_framework.md` (the narration framework) and the audit and gate rules of
`docs/proposals/outclass_ai_dungeon_v1.md` (sections 9.2, 10 and 12). It does not replace either. Owner decisions are cited as D1-D10c
(`docs/proposals/owner_decisions_2026-11-05.md`).

Directive (owner): mechanical correctness must not hide a boring, repetitive or unnatural experience. Gameplay quality is a primary
acceptance criterion, with the same standing as state integrity.

Nothing in this document calls a model. Every number is an offline-narrator proxy unless a row says otherwise. Anything that
needs paid model narration is marked **BLOCKED (paid, not run)**.

## 1. Proxies are not quality

Three kinds of evidence, never mixed:

| Tier | What it is | Can it fail a build | Can it pass quality |
|---|---|---|---|
| **P, offline proxy** | A number computed from a transcript and the event log (`benchmarks/quality/`) | Yes, against a floor or ceiling set from a baseline | **No** |
| **M, model run** | The same proxies on live model prose | Yes | No |
| **H, human review** | Blind raters on anchored scales, with agreement reported | Yes | **Yes, only this tier, and only when agreement is reliable** |

Rules that follow (they restate section 9.2 and F section 9 for this scope):

1. A green proxy means "no known boring pattern got worse". It never means "good". A release claim of quality cites tier H.
2. A proxy that cannot discriminate (the template narrator scores low on variety by construction) is reported as information, not as a
   test failure, and is not turned into a threshold on text variety until a live baseline exists.
3. A proxy that is gameable is paired with the check that would catch the gaming (for example, memory "offered" with memory "surfaced",
   initiative "per day" with "visible to the player").
4. Every figure names the commit, denominator, seeds and narrator; rates carry a Wilson 95% interval.
5. Thresholds are never lowered to fit a budget. A gate without enough evidence stays closed (section 12 of the strategy).

## 2. The six dimensions at a glance

| # | Dimension | Offline proxies in `benchmarks/quality/` | Needs paid model narration (BLOCKED) | Human scales | Feeds |
|---|---|---|---|---|---|
| 1 | Natural conversation and character individuality | cross-NPC shared lines, template reuse, voice gap | prose naturalness, in-voice speech, blind speaker attribution on live text | Q1a, Q1b | NC-10; gate C; gate D head-to-head |
| 2 | NPC initiative, memory, motivation, independence | initiated events per day, spontaneous share, touching the PC, in-scene share, memory offered vs surfaced | memory phrased in the NPC's voice, initiative opened in speech | Q2a, Q2b, Q2c | NC-10; gate C "moments players remember" |
| 3 | Narration quality, variety, pacing | 4-gram and template reuse, openers, length distribution, near-equal adjacent lengths, dead turns | everything about prose quality | existing RUBRIC.md (8 dimensions) plus Q3 session scales | XC-7; gates B, C, D |
| 4 | Meaningful consequences and freedom of action | acts with an immediate or later effect, time to first reference, novel attempts adjudicated | whether a consequence is narrated so it is felt | Q4a, Q4b | gate A (offline), B, C |
| 5 | Combat fairness, challenge, tactical depth | **PENDING**: combat does not exist yet; measures defined in section 8 | all of it | Q5a, Q5b, Q5c (pending) | FS-8; gates C, D |
| 6 | Long-term progression without repetition | skill points per day, plateau, grind, rank-ups, repeated-practice share | whether growth is narrated as growth | Q6a, Q6b | gates C (retention), D |

## 3. Dimension 1: natural human conversation and character individuality

**What good looks like.** An NPC answers what was asked, in a register that fits who they are (trade, age, mood, relationship to the
player). Two NPCs asked the same thing answer differently, in words only they would use. The same NPC does not give the same stock reply
twice. A silent or curt NPC is curt on purpose (D9 trust and psychology cards), not because the template has nothing else. No one
speaks in third-person stage directions inside quotation marks.

**Failure modes.** Stock lines shared across NPCs ("Mm. Could be."); the same NPC looping one reply; role descriptions leaking into
speech ("Sells 1 ale for 1 copper.", "Has heard nothing new to pass on."); everyone sounds like the narrator; every NPC replies to
everything with a question or with a closing hook; no register change between a stranger and an old friend; answers that ignore the question.

**Offline proxies (tier P).**

| Proxy | Definition (see `metrics.py`) | Baseline, offline narrator |
|---|---|---|
| NPC lines shared by 2 or more NPCs | share of NPC speech segments whose masked template was said by at least two different NPCs | 0.646 [0.60, 0.69], 318/492 |
| Template reuse | share of narrator segments whose names and roles are masked and which already occurred earlier in the session | 0.650 [0.63, 0.67], 1240/1909 |
| Voice gap | Jensen-Shannon distance between halves of different NPCs minus between halves of the same NPC, over words used in two or more lines; needs 6 or more lines per NPC | mean 0.035 bits, range -0.09 to 0.19; long-haul sessions -0.022 (no better than one NPC against itself) |
| Voice ratio | between over within; unstable when within is near zero, so read the gap first | mean 4.7, range 0.42 to 25 |
| Round 5 voice separability | `analysis.voices` on the pooled text, for cross-checking only | 0.205 |

The gap and ratio are reported as `None`, never zero, when fewer than two NPCs have enough lines. Within-NPC distance uses alternate
halves of one NPC's lines, so a lexically varied NPC is not penalised for variety.

**What a proxy cannot say.** Whether a line sounds like a person. The template narrator has no wit and no register; a low shared-line
share on live prose could still be flat or wrong in character.

**Needs paid model narration: BLOCKED (not run).** Natural prose, in-voice dialogue, register shifts with relationship, and blind
speaker attribution on live text. Same proxies re-run on live transcripts (tier M) once authorised.

**Human rubric (tier H), anchored 1-5.** Excerpt: three consecutive turns, 60 to 250 words, ids and tells stripped (`PROTOCOL.md` section 3).

*Q1a, naturalness of NPC speech*

| Score | Anchor | Example (written for this rubric) |
|---|---|---|
| 1 | Not speech. Stage direction, database text or a menu in quotes. | "Sells 1 ale for 1 copper." |
| 2 | Understandable but stilted, or answers a different question. Reads as a form being filled. | "I am the innkeeper. What would you like to order?" (to a question about a missing sister) |
| 3 | Plausible and on topic, generic. Could be anyone's line. | "Haven't seen her. Try the market, folks pass through there." |
| 4 | Natural, fits the speaker and the moment, one small flat note. | "Younger sister? Hm. No one that name through here, not since the thaw. Ask Tan at the stall, he hears everything and sells half of it." |
| 5 | Sounds like a particular person talking: rhythm, evasion, a detail only they would add, and it moves the scene. | "Aya. Aya. (wipes a cup he has already wiped) No. But the ferryman had a girl asking after a brother last month, and I'd not tell him I said so." |

*Q1b, voice individuality (rated across 3 or more NPCs in one excerpt set)*

| Score | Anchor |
|---|---|
| 1 | All speakers interchangeable; swapping names changes nothing. |
| 2 | Differences are labels only (title, a verbal tic repeated mechanically). |
| 3 | Some NPCs distinguishable by trade vocabulary; others blend. |
| 4 | Most speakers distinguishable by diction, length and attitude; one or two blend. |
| 5 | Every speaker distinguishable with the names hidden, and each stays consistent over the session. |

Also run the blind attribution task from `PROTOCOL.md` (raters match unlabeled lines to speakers; the chance level is reported).

**Blind pairwise protocol.** Section 7. **Inter-rater target.** Section 7.

**Gate feed.** Proxies: gate A non-regression only (a ceiling on shared lines once a live baseline exists; today a recorded
baseline). Human Q1a, Q1b: **NC-10** ("conversation feels natural and individual", owner-set pass mark); gate C requires NC-10;
gate D head-to-head includes both scales.

## 4. Dimension 2: NPC initiative, memory, motivation and independent behaviour

**What good looks like.** NPCs have lives that continue while the player is elsewhere (routines, agendas, trade, courtship, grudges;
D2, D5, D6). Sometimes an NPC walks up to the player, brings a message, asks for help or avoids them, and the cause is traceable to
the NPC's own goals or to something the player did. NPCs remember what the player did and said, at the right scale (a lie, a favour, a
broken promise: D9), and bring it up when it bears on the moment, not on every line.

**Failure modes.** NPCs exist only when addressed; initiative happens off screen and the player never learns of it; memory is stored but
never shows up in what is read; memory shows up as a log ("you went to South Gate"); every NPC recalls the same thing; an NPC remembers
a fact they could not know (a firewall breach, caught by the engine elsewhere); initiative interrupts at fixed intervals so it feels
scheduled.

**Offline proxies (tier P).**

| Proxy | Definition | Baseline, offline narrator |
|---|---|---|
| NPC/faction initiated events per day | events whose actor is an NPC or a faction, on a closed list of kinds (`metrics.INITIATIVE_KINDS`: agenda, tell, move, learn, schedule fire, faction, life, succession, promises, sentence, attempt, claim); replies (utterance, relate, damage) and routine trade are excluded; per in-game day, with a denominator of at least one day | mean 6.4 (talker 3.7, long-haul 1.4, troublemaker 19.7 because of reactions) |
| Spontaneous per day | the same events inside turns where the player was not acting (wait, travel, look) | mean 2.2; long-haul 1.24 |
| Touching the PC per day | initiated events with the PC as a participant | mean 0.92; long-haul 0.12, explorer 0.15 |
| In the PC's scene | initiated events at the PC's location | 0.119 [0.08, 0.17], 27/226 |
| Unprompted NPC speech | NPC utterances in turns with no PC action | reported per session; 0 in the baseline |
| Memory offered per 100 turns | turns whose contract carried a remembered line (speaker or narrator) | 74; substantive (not just "you go to X") 57 |
| Memory surfaced per 100 turns | offered turns whose rendered text shares 2 or more content words with a remembered line, names masked | **2.7** |
| Old-line share | remembered lines at least a day old | per session in the JSON |

Pair these: initiative counts only matter with "touching the PC" and "in scene"; memory "offered" only matters with "surfaced". A change
that raises initiated events but leaves them invisible must not read as an improvement.

**What a proxy cannot say.** Whether an NPC's initiative is motivated and interesting, or whether a recalled memory is the right one.

**Needs paid model narration: BLOCKED (not run).** Memory worked into speech in the NPC's voice; an NPC opening a conversation with
words; whether recalled memory feels relevant rather than recited.

**Human rubric, anchored 1-5.**

*Q2a, initiative and independence*

| Score | Anchor | Example |
|---|---|---|
| 1 | NPCs only react; the world is still unless the player speaks. | Three days pass; nothing reaches the player. |
| 2 | Initiative exists but is generic or random, and unconnected to the NPC. | A beggar "approaches" with a rumour at turn 20, again at turn 40. |
| 3 | Some initiative with a visible cause, but rare or easily missed. | The smith mentions he closed early because his apprentice left. |
| 4 | NPCs pursue their own goals in ways the player runs into, and the cause is clear. | The innkeeper has quietly moved the player's room because a guest paid more; she says so before the player asks. |
| 5 | The player can tell NPCs were doing things while away, the things differ by person, and some demand a choice. | On return the ferryman is gone, his wife has taken the barge, and she wants to know what the player told him. |

*Q2b, memory*

| Score | Anchor | Example |
|---|---|---|
| 1 | NPC forgets something said minutes ago, or recalls something never said. | "Have we met?" after a long talk. |
| 2 | Memory only as a log line or a name-drop. | "You were at the gate earlier." |
| 3 | Recalls a past act accurately when asked. | Asked about the stolen comb, he says the player offered to look into it. |
| 4 | Brings up a past act unprompted when it bears on the moment, in the speaker's attitude. | "You, is it. The one who pocketed Tan's comb. Not in my shop." |
| 5 | Memory colours tone and choices over many days, differs by NPC according to what each witnessed or heard, and is sometimes wrong in a believable way. | The gate warden's version of the theft, passed on by two others, has grown a knife. |

*Q2c, motivation coherence.* 1: actions contradict the NPC's stated goals or traits. 3: plausible but generic. 5: every unprompted act can be explained by that NPC's
goals, fears and relationships, and the explanation is discoverable in play. Example for 5: the warden turns a blind eye to the
fence because her brother owes him money, and she flinches when it is mentioned.

**Gate feed.** Proxies: gate A non-regression (initiated per day and surfaced memory must not fall below the recorded baseline once the
owner sets floors; today only recorded). Human Q2a-c: **NC-10**; gate C also tracks "moments players report remembering".

## 5. Dimension 3: narration quality, variety and pacing

**What good looks like.** Scenes vary in length with what happens in them; description is specific; repeated visits to the same place
differ when the place changed; closings vary; no tic repeats; emotion is shown; the opening of one turn does not mirror the last.
(Quality definitions are in `rubrics/RUBRIC.md`; this section adds the session-level view.)

**Failure modes.** Fixed-length scenes; the same opening or closing across turns ("The X looks up."); every turn ending on a question or hook;
long stretches of dead turns (refusals, "Nobody answers"); stacked similes; a monotone mix of scene types; time that never moves or
leaps with no mention.

**Offline proxies (tier P).** Reuse the Round 5 analyser for density measures (`benchmarks/narration_eval/analysis.py`). The quality harness adds
session-level measures from play:

| Proxy | Baseline, offline narrator |
|---|---|
| 4-gram reuse across turns (pooled share of a turn's 4-grams seen earlier) | 0.494 (talker 0.47, trader 0.59, troublemaker 0.34) |
| Distinct templates per segment | 0.364 (trader 0.18, explorer 0.60) |
| Distinct narration openers | per session in the JSON |
| Words per turn p10, p50, p90 | p50 mean 9.4; talker 9.7, explorer 10.8 |
| Adjacent turns of near-equal length (within 20%) | 0.363 [0.34, 0.39]; talker 0.53 |
| Short turns (8 words or fewer) | per session in the JSON |
| Dead turns (the world refused it, or an action committed nothing; look, inventory, gesture are never dead) | 0.017 [0.01, 0.02], 23/1380 |
| Scene-type entropy and longest same-type run | per session in the JSON |
| Minutes per turn, zero-time share | per session in the JSON |
| Round 5 cross-check: pooled campaign repeated 4-gram share | 0.904 (flags: window repetition, gesture loop, voices merge, duplicate text) |

The template narrator renders the engine's own plain sentences, so low variety is expected and is information (F section 5): it
tells us what the engine hands the narrator, not what a live model writes.

**Needs paid model narration: BLOCKED (not run).** Everything about prose quality, show-versus-tell, rhythm and voice. D10a: basic
observation (look around) needs no paid call; model narration is used only where it materially improves quality, and that "materially"
is exactly what tier H must show.

**Human rubric.** The eight anchored dimensions and the contradiction check in `rubrics/RUBRIC.md` stand. Add two session-level scales,
rated on 10-turn windows (about 400 to 900 words):

*Q3a, variety across the window.* 1: the same shape and phrases every turn. 2: a few recurring openers and closers. 3: varied sentences, recurring
beats. 4: scenes differ in length, shape and closing; one noticeable tic. 5: each turn feels written for its moment; nothing repeats that
the reader would notice. Example for 1: "The smith looks up. The innkeeper looks up. The warden looks up."

*Q3b, pacing.* 1: scenes drag or rush at odds with what happens (a theft takes a paragraph of scenery; a quiet dinner is two words). 3: acceptable
but even. 5: quiet moments breathe, tense ones tighten, and time skips are felt.

**Gate feed.** Proxies: gate A non-regression guard on dead turns (ceiling 0.10; baseline 0.017). Human: **XC-7** (narrative quality)
and the blind head-to-head in gate D.

## 6. Dimension 4: meaningful consequences and freedom of action

**What good looks like.** What the player does changes something that stays changed: a lie is remembered, a theft raises a warrant, a kind
act opens a door days later. The player can try anything a person could try (D8: natural verbs, no "I try to" prefix); the world
adjudicates, with rolls and honest failure, rather than refusing or ignoring. Impossible attempts get a believable in-world "no" or a
failed roll, not silence. The first sign of a consequence arrives soon enough to connect to the act, and the long tail persists (D3, D6, D9).

**Failure modes.** Acts that change nothing; consequences that arrive with no link to the cause; "It cannot be done here" for a legal
act; a free-form act parsed as a different verb ("I run away" read as a move to an unknown place); an act silently ignored; every outcome
the same; consequences only for violence.

**Offline proxies (tier P).**

| Proxy | Definition | Baseline, offline narrator |
|---|---|---|
| Acts with an immediate reaction | PC acts (talk, transaction, attempt) whose turn includes a reaction-kind event with a non-PC participant | 0.207 [0.18, 0.24], 163/786 |
| Acts with a later observable effect | a later turn holds an event citing the act's code in `causes`, or a reaction-kind event sharing a non-PC participant in a turn where the player was not acting, or a memory line sharing 2 or more content words with the act | 0.438 [0.40, 0.47], 344/786; troublemaker 0.78, trader 0.25, explorer 0.09 |
| Time to first reference (median turns) | from the act to the earliest later effect | 7.0 (range 1 to 37) |
| Novel attempts adjudicated | free-form attempts (no engine verb at the head) that were rolled or recorded, over all tried | 0.946 [0.92, 0.97], 298/315 |
| Not adjudicated, listed | the harness prints the inputs that were refused or ignored | 17 of 315; 9 of them are "I run away", read as a move |

A later effect is attributed by cause links and shared participants, so it can over- or under-count; it is a pointer. The act's own
bookkeeping events (roll, progress, time pass, transfer) and ambient trade never count as consequences.

**What a proxy cannot say.** Whether the consequence is proportionate, fair, or felt. A warrant that nobody mentions scores as an effect.

**Needs paid model narration: BLOCKED (not run).** Whether consequences are narrated so the player connects them to the act; whether
refusals read as in-world; free-form acts that need model interpretation (D8 classification beyond the rule provider).

**Human rubric, anchored 1-5.**

*Q4a, consequences are felt*

| Score | Anchor | Example |
|---|---|---|
| 1 | Nothing follows. | The player insults the warden at turn 5; at turn 30 he greets them warmly. |
| 2 | A mechanical number moves; the player cannot tell why. | A rumour appears with no link to the act. |
| 3 | A consequence follows and can be traced, but is generic or late. | The warden is cold two days later. |
| 4 | Proportionate, specific consequences arrive with a visible link and shape later choices. | The warden stops the player at the gate and names the stolen comb. |
| 5 | Consequences compound across people and days, and the player has a real way to repair, escalate or exploit them. | The comb's owner pays a drover to follow the player; paying the fine ends it but the fence now trusts the player less. |

*Q4b, freedom of action*

| Score | Anchor | Example |
|---|---|---|
| 1 | Anything off a short menu is refused or ignored. | "I stack the crates to reach the window" gets "It cannot be done here." |
| 2 | Odd acts are accepted but resolved identically. | Every odd attempt "comes to nothing". |
| 3 | Reasonable acts adjudicated; unusual acts often refused or misread. | "I run away" is read as travel to a place that does not exist. |
| 4 | Unusual acts mostly adjudicated, with believable success, failure and cost. | Juggling for a crowd earns a few glances and a coin, or a scowl from the guard. |
| 5 | Almost any human act is taken seriously, impossible ones fail in-world with a reason, and results differ by circumstance. | Trying to fly earns a crowd, a bruised knee and a nickname. |

**Gate feed.** Proxies feed gate A as non-regression guards (`test_quality_harness.py`: novel attempts adjudicated at least 0.80,
troublemaker acts with a later effect at least 0.50). Human Q4a, Q4b feed gate B's live-sample review and gate C.

## 7. Human-review protocol, shared by all dimensions

Reuse `benchmarks/narration_eval/rubrics/PROTOCOL.md`, `RUBRIC.md` and `agreement.py` unchanged; this section only adds what the
six dimensions need. Nothing below has been run.

**Excerpts.** Units are 3-turn excerpts for Q1; 10-turn windows for Q3; a "slice" of an in-game week for Q2, Q4 and Q6 (the rater gets a
facts-of-record sheet from the event log so they can tell memory from invention, as in `PROTOCOL.md` section 2). Strata: dialogue,
arrival or description, downtime, conflict, return after absence.

**Blind pairwise protocol.** For every A/B claim ("revised is better than baseline", "better than AI Dungeon"):

1. Same seed, same scripted inputs, same excerpt boundaries for both systems; the harness's scripted players give the inputs.
2. Excerpts are stripped of ids and template tells and length-matched (a gap over 25% is truncated or stratified).
3. Each rater sees every pair in a personal random order with positions of A and B randomised, rating each excerpt on the scale first,
   then choosing a preferred one or "no difference" for each scale separately.
4. At least 3 raters per pair, 5 preferred; raters are readers of fantasy fiction, not engine developers, and do not see the proposal
   or any proxy number.
5. A sealed key holds the system labels; its SHA-256 is recorded before rating starts.
6. Report per scale: mean score per system, the preference share with a Wilson 95% interval, the number of excerpts (not ratings), and
   the raters' agreement. Planning sizes come from `PROTOCOL.md` section 5 (about 95 excerpts per system to see a 0.40 to 0.60 shift).

**Inter-rater agreement target.** Krippendorff alpha, ordinal (`agreement.py`): a scale counts for pass or fail only at alpha 0.667 or above
with the lower bootstrap bound above 0.5 (tentative) and is called reliable at 0.800. A scale that stays under 0.667 after two
calibration rounds is reported "not measured reliably", the anchors are revised, and no pass or fail statement uses it. Raters are not
dropped to raise alpha. Each rater's mean sits within 0.5 of the group mean.

**Pass marks.** Owner-set (NC-10, FS-8, XC-7 in the strategy's section 10). This proposal recommends reporting, per scale, the share rated 4 or 5
with its interval, and requires no scale to be systematically weak (a mean under 3.0 in any strata blocks the gate even if the overall mean is high).

## 8. Dimension 5: combat fairness, challenge and tactical depth (PENDING)

Combat does not exist yet (D4 requires it, with players and NPCs using the same mechanics). Nothing below is measured today; the harness
reports `combat: pending` and the tests assert it is not scored as zero. These are the measures to build with the system:

**What good looks like.** A fight is decided by choices, not only dice: terrain, numbers, preparation, retreat and surrender are real
options; a prepared weaker side can win; the same tactic does not always work; both sides follow the same rules (D4); losing has
consequences that are not a game over; fights end in different ways (flee, yield, incapacitate, die); NPCs do not
play as dumb or omniscient.

**Failure modes.** One dominant action wins every fight; outcomes depend on the roll alone; challenge unrelated to the player's
preparation; death spirals; NPCs that never flee; the narrator invents hits the engine did not rule; fights that last long without
changing state; unfair surprise with no counterplay.

**Offline proxies (to build; they need the combat system and a scripted tactic bank).**

| Proxy | Definition |
|---|---|
| Fairness | win rate of the same build against a matched encounter across 500 seeds with Wilson interval; a matched encounter should win 40 to 60% (owner may adjust) |
| Dominance | share of won fights in which a single tactic class (attack-only) made up 80% or more of actions, compared against a mixed bank; target low |
| Tactical depth | spread of outcomes across a tactic bank (retreat, terrain, ranged, bribe, yield); a bank with one winner has no depth |
| Same rules | an NPC and a PC with equal stats and equal tactics have equal win rates over many seeds (symmetry test, D4) |
| Outcome variety | share of fights ending by flee, yield, incapacitation, death, and other, each non-zero |
| Pacing | rounds to resolution; share of fights over 10 rounds; dead rounds (no state change) |
| Authority | the narrator wrote no hit, wound or death the engine did not rule (same oracle as the canon checks) |
| Cost of losing | after a loss, the PC can still play; recorded wounds persist (D4 and lasting injuries) |

**Human scales (pending).** Q5a, fairness (could the player see why they won or lost); Q5b, tactical depth (more than one real option); Q5c, tension
and pacing. Anchors to be written with the system and calibrated like the others.

**Needs paid model narration: BLOCKED (not run).** Blow-by-blow narration quality; the narrator never rules outcomes.

**Gate feed.** FS-8 ("fights feel tactical and fair", playtesters, owner-set pass mark): gate C, gate D. Until combat exists, FS-8 stays open and
no release gate may claim combat quality.

## 9. Dimension 6: long-term progression without repetitive or artificial-feeling gameplay

**What good looks like.** The character grows by doing (phase 23): different activities build different skills; progress arrives at a cadence that
rewards play without grinding; there are visible moments of change (a rank, a teacher, a new ability); growth is not only numbers
(standing, relationships, knowledge, means); after weeks there is still something to work toward; repeating one action is not the best way
to grow.

**Failure modes.** Plateau (nothing new after the first days); grind (one repeated action is the optimal path); flat cadence (the same
points every day regardless of what was done); gains with no narration; unlockable power that ignores the story; rank-ups that cluster
at the start.

**Offline proxies (tier P).**

| Proxy | Definition | Baseline, offline narrator |
|---|---|---|
| Skill points per in-game day | `progress` events' deltas per day over the session span | long-haul 3.07 (2.93 to 3.29); explorer 2.8; talker 0 |
| Progress events per day, rank-ups, distinct skills | from the event log | per session in the JSON |
| Plateau | last 3 full days gained nothing after earlier gains, or the final third of the days gained under a quarter of the first third | 1/6 of sessions of 3 or more days (explorer); long-haul 0/3 |
| Grind | one skill earns over half of all points while 3 or more skills were used | 0/6 |
| Longest gap without any gain (days) | from the daily series | per session in the JSON |

Sessions shorter than 3 in-game days report `span_too_short`, not a verdict. The scripted long-haul player rotates six practice families
by design, so it will not trip the grind check unless the engine rewards one action disproportionately; a dedicated "grinder" player is the
follow-up (section 11).

**What a proxy cannot say.** Whether progress feels earned or artificial; a smooth cadence can still be dull. Sessions of 12 days cannot say
anything about month three; the longitudinal run (F section 7) and live alpha retention are the evidence for that.

**Needs paid model narration: BLOCKED (not run).** Whether growth is narrated as growth rather than a number; teacher and trainer scenes.

**Human rubric, anchored 1-5.**

*Q6a, growth is felt*

| Score | Anchor | Example |
|---|---|---|
| 1 | Nothing changes after the first sessions. | Week three plays like week one. |
| 2 | Numbers rise; nothing in the fiction shows it. | "You gain 1 point in craft." |
| 3 | Some visible changes (a rank, a new option) but rare. | A teacher shows a better grip on the hammer. |
| 4 | Regular, varied signs of growth in what the player can do and how people treat them. | The smith lets the player work the bellows unsupervised. |
| 5 | The player can tell, unprompted, how they are different from a week ago and wants to see what comes next. | Strangers now ask for the player by trade; a rival noticed. |

*Q6b, not repetitive or artificial*

| Score | Anchor | Example |
|---|---|---|
| 1 | One repeated action is the obvious way to progress. | Sweeping the same floor for hours. |
| 2 | Progress feels metered by a timer. | "You are rested; you can practise again." |
| 3 | Several routes, one clearly best. | Work always beats everything else. |
| 4 | Several viable routes; the best one depends on the situation. | Haggling pays off in the market, climbing on the docks, and the player picks by where they are. |
| 5 | Progress follows what the player chooses to do and care about, and nothing feels like a quota. | The player takes up carving because a dead man's tools were left to them, and is better at it a month later without ever being told to practise. |

**Gate feed.** Proxies: gate A non-regression recorded (plateau and grind flags must not rise). Human Q6a, Q6b: gate C (with retention at day 7 and
30 and turns per session, the owner's targets) and gate D.

## 10. What fails a build today, and what cannot pass

Gate A (internal offline completion; no paid authorisation) gets these automatic checks in `runtime/tests/test_quality_harness.py`:

| Guard | Floor or ceiling | Baseline |
|---|---|---|
| Novel attempts adjudicated (explorer, troublemaker, long-haul, seed q1, 60 to 100 turns) | at least 0.80 | 0.93 (63/68) |
| Dead turns (talker, explorer, troublemaker, long-haul) | at most 0.10 | 0.018 (5/280) |
| Troublemaker acts with a later observable effect | at least 0.50 | 0.90 (45/50) at 60 turns; 0.78 pooled over 3 seeds |

These are non-regression floors with wide margins; they say "the world still answers free-form acts and carries consequences forward", nothing more.

Everything that makes a release claim of quality is human or live and is blocked:

| Item | Blocked by | Gate |
|---|---|---|
| Q1a, Q1b, Q2a-c, Q3a-b, RUBRIC.md dimensions, Q4a-b, Q6a-b on live prose | paid model narration, then paid human review | B (live sample), C (NC-10, XC-7), D |
| Same proxies on live transcripts (tier M), with thresholds set from a live baseline | paid model run | B, C |
| Combat measures and Q5a-c | combat system not built | C (FS-8), D |
| Blind head-to-head against AI Dungeon on matched prompts, all dimensions | paid model runs, paid raters, the competitor's output | D |
| Retention, turns per session, remembered moments | alpha players, owner-set targets | C |

A gate that cannot gather this evidence stays closed.

## 11. The harness, and how to use it

Code: `benchmarks/quality/` (`players.py`, `session.py`, `metrics.py`, `run_quality.py`). Offline, deterministic, no key, no network.

```bash
python3 -m benchmarks.quality.run_quality --out /tmp/qh                       # 3 seeds x 5 styles, under a minute
python3 -m benchmarks.quality.run_quality --seeds q1,q2 --styles talker,trader --turns 60 --out /tmp/qh --save-sessions
python3 -m benchmarks.quality.run_quality --compare before.json after.json   # headline table side by side
```

It plays five scripted styles (talker, explorer, trader, troublemaker, long-haul) with `narration.scripted_narrator` on the example brief,
per seed. A player reads the world as a person would (who is here, which places are open, what the PC carries) and writes natural input
lines; the engine answers; the session record (inputs, narrator prose, events, memory lines) feeds pure metric functions. It writes
`quality_report.json` (no timestamps; two runs are byte-identical) and `quality_report.md`. The baseline on `1dcce21` is committed as
`benchmarks/quality/baseline_1dcce21.json` and `.md`.

Not duplicated: voice separability, repeated n-grams and AI-pattern densities stay in `benchmarks/narration_eval/analysis.py`; the harness
runs it on the pooled text and prints its headline for cross-checking.

### Baseline on 1dcce21 (offline narrator; seeds q1 to q3; 15 sessions, 1,380 turns)

Offline-narrator proxies. The template narrator is expected to score low on variety; that is information, not a failure.

| Proxy | Overall | Notes |
|---|---|---|
| 4-gram reuse across turns | 0.494 | trader 0.59, troublemaker 0.34 |
| Template reuse (segments) | 0.650 [0.63, 0.67] | trader 0.82, explorer 0.40 |
| NPC lines shared by 2+ NPCs | 0.646 [0.60, 0.69] | troublemaker 0.90, long-haul 0.82 |
| Voice gap (bits) / ratio | 0.035 / 4.7 | long-haul -0.022 / 0.89 |
| NPC/faction initiated events per day | 6.4 | spontaneous 2.2; touching the PC 0.92 |
| Initiated events in the PC's scene | 0.119 [0.08, 0.17] | 27/226 |
| Acts with an immediate reaction | 0.207 [0.18, 0.24] | troublemaker 0.58, talker 0.06 |
| Acts with a later observable effect | 0.438 [0.40, 0.47] | troublemaker 0.78, explorer 0.09 |
| Median turns to first reference | 7.0 | 1 to 37 |
| Memory offered / substantive / surfaced per 100 turns | 74 / 57 / 2.7 | |
| Novel attempts adjudicated | 0.946 [0.92, 0.97] | 298/315 |
| Words per turn, median | 9.4 | |
| Dead turns | 0.017 [0.01, 0.02] | 23/1380 |
| Adjacent turns of near-equal length | 0.363 [0.34, 0.39] | talker 0.53 |
| Skill points per in-game day | 5.9 overall; long-haul 3.07 | |
| Sessions flagged plateau / grind | 1/6 / 0/6 | sessions of 3 or more days only |
| Combat | PENDING | |

### The three weakest areas this reveals (offline narrator, so read them as what the engine and templates hand the narrator)

1. **NPC voice and stock replies.** About two thirds of NPC lines are the same template across different NPCs, and in long sessions the voice gap is
   zero or negative: NPCs are no easier to tell apart than one NPC is from itself. Stock lines include role descriptions leaking into quotes
   ("Sells 1 ale for 1 copper.", "Declines, because they hold to their own values and are cold by nature."). The engine's voice cards do not yet
   reach the surface text; a live narrator may fix it, but the speech plan that feeds it should be inspected first.
2. **Memory and consequences are stored but rarely shown, and are thin outside violence.** The engine offers a remembered line on 57 of 100 turns
   but only 2.7 per 100 appear in what the player reads. Acts with a later effect are 0.78 for a troublemaker but 0.25 for a trader and 0.09 for
   an explorer: kindness, trade and clever attempts leave little behind. The first reference arrives after 7 turns on median and up to 37.
3. **NPC independence is mostly invisible.** Spontaneous NPC events run about 2 per in-game day, but only 12% happen where the player is and only
   0.12 a day touch the player in a long haul. The player rarely finds out that NPCs have lives.

Also found (not one of the three, but concrete): "I run away" is parsed as a move to an unknown place and refused (9 of the 17 free-form acts the
world did not adjudicate); "flee" alone works. This is a freedom defect for the intent layer to take (D8), not for this batch.

### Limits

- Proxies describe the template narrator and the engine's structured output. They say nothing about live prose.
- The scripted players use fixed input pools and one example brief; they stress breadth, not the full variety of real players. Seeds change
  the world and the script, not the style of speech of a real person.
- Several proxies attribute causes heuristically (shared participants, token overlap) and can over- or under-count; they are pointers for a human look.
- Sessions of 60 to 160 turns span at most about 14 in-game days. They cannot show month-scale repetition or progression plateaus; use the
  longitudinal plan in F section 7 and the alpha.
- Follow-ups: a "grinder" player for progression (repeat one action), an "ordinary player" player with free dialogue drawn from a
  sealed written corpus (people who did not write the rules), and live-transcript support once a live transcript exists (the session record is plain JSON, so a live run only needs a converter, not new metrics).
- The thresholds in section 10 are floors from one baseline. After a live baseline (tier M) they should be reset by the owner.
