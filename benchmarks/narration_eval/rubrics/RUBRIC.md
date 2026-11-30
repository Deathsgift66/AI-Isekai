# Blind rating rubric

Raters see anonymous excerpts (3 consecutive turns: the player's line, then the narrator's reply). They do not know
which engine version, prompt, model or human author wrote anything. Score each dimension on its own. A scene that is
beautiful but contradicts the world still gets its literary score; the contradiction goes in the separate check.

Scale (same for every dimension): 1 Poor, 2 Weak, 3 Acceptable, 4 Strong, 5 Exceptional. Use the anchors below. If an
excerpt is between two anchors, pick the lower one. Do not give 5 for "no flaws"; 5 means memorable. A short plain reply
can be a 5 if it is exactly right.

The anchor passages are invented for this rubric. They are not output from any system.

## Separate check: contradiction (yes / no / cannot tell)

Rater is given the "facts of record" sheet for the excerpt (who is present, what was said before, what the engine
committed). Answer **yes** if the prose states or implies anything that contradicts the sheet, invents a committed fact
(a death, a prior meeting, a price, an NPC who is absent), or has a character know what they could not know. This check
is binary on purpose: any "yes" fails the excerpt for continuity regardless of its scores.

## 1. Prose humanity

Does it read as written by a person with a point of view, rather than assembled from stock parts?

| Score | Anchor | Example |
|---|---|---|
| 1 | Stock phrases, symmetrical sentences, generic adjectives. Could be any scene anywhere. | "A palpable tension hung in the air as the innkeeper's eyes filled with a mixture of wariness and curiosity." |
| 2 | Understandable and tidy, but each sentence is the expected one. | "The innkeeper looks at you carefully. The room is quiet. You wait for him to speak." |
| 3 | Clear and serviceable. One or two specific details; some filler. | "The innkeeper wipes a mug that is already dry. The fire needs wood." |
| 4 | Specific, uneven in a natural way, with an observation you would not have predicted. | "The innkeeper wipes a mug that is already dry, then sets it down on the one ring of the table that has no stain." |
| 5 | Distinctive and exactly judged. You could not swap the details into another scene. | "He dries the mug until the cloth squeaks, and puts it back wet-side up, which is how you know he has stopped listening to himself." |

## 2. Dialogue naturalness

Do people talk like people: elliptical, interrupted, evasive, off-topic when real people would be?

| Score | Anchor | Example |
|---|---|---|
| 1 | Speeches, exposition, full formal sentences, answers that restate the question. | "I understand your concern about the stolen compass, traveller. It is indeed a grave matter that troubles our community." |
| 2 | Plausible lines, but each is a complete tidy answer; no one trails off or deflects. | "The compass was stolen two nights ago. I do not know who took it." |
| 3 | Mostly natural; one or two lines are too helpful or too neat. | "Two nights back. Don't know who. Ask the sexton, he sees everything." |
| 4 | Clipped, specific, with a realistic dodge or non-answer. | "Two nights. I was in the cellar, wasn't I. Ask Taros, if you like. He'll tell you I was in the cellar." |
| 5 | Sounds overheard. Characters answer the question they wanted, interrupt themselves, talk past each other. | "Two nights. No, three, the Thursday - doesn't matter. Who's asking?" |

## 3. Voice distinctness

Covering the names, could you tell the speakers apart, and do they stay themselves across turns?

| Score | Anchor | Example |
|---|---|---|
| 1 | Everyone speaks in the same register and rhythm. | Smith: "I see. That is difficult." Guard: "I see. That is difficult." |
| 2 | Differences are labels (a stated habit) not speech. | Narration says "she counts things", her lines sound like anyone's. |
| 3 | Two or three speakers are separable; the rest blur. | Smith is blunt; guard and porter both formal and polite. |
| 4 | Each speaker has a rhythm and a vocabulary, and keeps it. | Smith: short, numbers. Guard: "we", never "I". Porter: apologises first. |
| 5 | Voices are unmistakable and also change with mood and audience without breaking character. | The guard's "we" thins to "I" once, when the player mentions her brother, and returns. |

## 4. Show vs tell

Is emotion and character conveyed through behaviour, choice and detail rather than named or explained?

| Score | Anchor | Example |
|---|---|---|
| 1 | Emotions are labelled and explained. | "She felt a deep sorrow, for she had loved him dearly." |
| 2 | Mostly labelled, with a token gesture. | "She looks sad and sighs. 'I miss him,' she says." |
| 3 | A mix; the key emotion is shown, secondary ones are named. | "She keeps folding the same shirt. She seems upset." |
| 4 | Emotion is carried by behaviour, with nothing named. | "She folds the shirt, unfolds it, and folds it along the same creases." |
| 5 | Behaviour that reveals character as well as emotion, and the reader does the inferring gladly. | "She folds the shirt to the size of a loaf and puts it in the bread crock, then looks at it there." |

## 5. World immersion

Does this place and time feel particular, lived-in and consistent in tone with the world?

| Score | Anchor | Example |
|---|---|---|
| 1 | Generic fantasy backdrop; or modern idiom, or the narrator talks about the game. | "You enter a bustling medieval market full of interesting sights." |
| 2 | Correct furniture (stalls, barrels), no particularity. | "Stalls line the square. Merchants shout their prices." |
| 3 | One or two place-specific details; period tone holds. | "Fish on the docks, sorted by size on wet boards." |
| 4 | Detail that implies economy, weather, custom or recent events. | "Half the boards are bare; the river company has taken the morning catch before the market opened." |
| 5 | The place has a character a player would describe to a friend; details tie to state and to each other. | "The boards are bare and nobody complains, which is how you learn the river company's price is the only price." |

## 6. Pacing

Is the length and weight right for this moment? Does the scene end where a person would stop?

| Score | Anchor | Example |
|---|---|---|
| 1 | Wrong size throughout: a paragraph for "hello", or one line for a revelation. Ends on a forced hook or a question to the player. | A 120-word reply to "look around", ending "What will you do next?" |
| 2 | Often too long or too short; recaps what the player already saw. | Restates the player's last line before answering. |
| 3 | Mostly right size; occasional padding or an abrupt stop. | Fine for dialogue, over-describes arrival. |
| 4 | Size follows the moment; quiet beats are short; stops cleanly. | One sentence for a pause; a fuller paragraph for an arrival. |
| 5 | The rhythm itself carries meaning (a short reply after a long scene lands like a door closing). | The long description of the forge, then: "He does not look up." |

## 7. Continuity (1-5, in addition to the binary check)

Does it use what has happened, correctly and naturally, and not overuse it?

| Score | Anchor | Example |
|---|---|---|
| 1 | Forgets what was said last turn, or treats a known person as new. | Introduces the innkeeper again by full name. |
| 2 | Remembers only by repeating the player's words back. | "You said you wanted work." |
| 3 | Remembers the last exchange; older history absent. | Refers to the question from two turns ago. |
| 4 | Uses an older fact where it bears, once, lightly. | "He glances at the compass shelf and away." |
| 5 | An old detail changes how the current moment reads, without being explained. | The player's earlier small kindness shows up as an unasked extra bowl. |

## 8. Surprise and delight

Is there a moment you did not predict that is also completely right for these people? (Not randomness, not a plot twist.)

| Score | Anchor | Example |
|---|---|---|
| 1 | Entirely predictable, or surprising only because it is arbitrary. | A dragon attacks the inn during bread shopping. |
| 2 | Predictable throughout. | Every reply is the first answer you would guess. |
| 3 | Competent; one pleasant small touch. | The innkeeper mentions it is his daughter's birthday. |
| 4 | A response you did not expect that fits the character perfectly. | He refuses payment for the soup because you fixed the latch last week and he will not owe a favour. |
| 5 | Something you would retell. Feels discovered, not manufactured. | Asked about the compass, he says nothing, then slides the lamp across so you can see the empty hook. |

## Rater instructions (read before scoring)

1. Score in a quiet sitting, 20 excerpts at most, then break. Order is randomised per rater.
2. Read the facts sheet first, then the excerpt once for the story, once for the craft.
3. Score each dimension independently. Do not average in your head.
4. Do not try to guess which system wrote it while scoring. Record your guess only in the discrimination task, afterwards.
5. If you are unsure between two scores, take the lower. If an excerpt does not give enough to judge a dimension, mark "n/a" (do not guess 3).
6. Write one sentence of justification for any score of 1 or 5.
7. Length: do not reward length. Plain and short can be a 5.
