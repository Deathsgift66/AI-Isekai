# The turn pipeline: interpret, resolve, narrate (v1, plan)

Owner direction (2026-12-01): *player types -> an AI interprets and tells the mechanics who, what, when, where and how ->
the mechanics supply and check the facts -> a narration AI writes the scene from the interpretation and the facts.*
Companion to truth_engine_v1.md (what code stops doing) and wilderness_encounters_v1.md (events).

## 1. What happens today (traced 2026-12-01, runtime/turn.py `_play_once` about 500-1300)

| Owner's stage | Today | Who decides |
|---|---|---|
| 1 Player line | rate limit, input cleaning, safety gate, commands, then **pre-reading questions** (road answers, pending amount, "yes" replays) and **line rewrites** (strip_vocative, provision expand, freedom_line, hostile veil, line split) before anything reads it | code |
| 2 AI interpreter | **does not exist.** Interpretation is the rule parser (intent.parse, regex and verb tables) plus about 15 code gates and settlers. A model interpreter (interpret.ModelProvider) is written but never wired (`call=None`). `--ai-reader` only rephrases a line *after* the rules failed, in the command-line client | code |
| (questions) | said-or-done, uncommitted wish, amount, quantity, who/which, risk confirmation, journey question: each stops the turn | code |
| 3 Mechanics | executors (look, move, wait, give, buy, talk) and the referee; the referee model is called only for open attempts the tables do not cover, and it **proposes outcomes and writes beats** from the raw player line; dice, caps, staging, validation, world steps | code + sometimes a model |
| 4 Narration AI | look, move, wait, give, buy and simple talk **never reach a model** (template); other turns: one call plus up to two repair calls; NPC words come from a code speech plan that the narration is held to; failed narration falls back to engine text | code + model |

Model calls per turn today: 0 (most ordinary turns), 1 (narration), 2 (open attempt: referee + narration), worst about 5.

## 2. The pipeline to build

```
player line
  -> [code] admission: rate limit, input cleaning, SAFETY GATE on the raw line, slash commands
  -> [AI] INTERPRETER, one call, structured reply (section 3)
  -> [code] check the reading: ids exist, values in range, SAFETY GATE on the reading; never a question
  -> [code] MECHANICS: resolve with state, dice and caps; stage events; world steps; validate; build the FACTS packet
  -> [AI] NARRATOR, one call: the scene from the reading and the facts, NPC words included
  -> [code] CUT and FLAG: remove each sentence that contradicts the facts (a number, a dead person acting, someone not
            present, an invented item, a secret told) or crosses a safety line, and note why at the gap
  -> [AI] EDITOR, only when something was cut: it is given the scene with the gaps (never the wrong sentence, so it cannot
            repeat it) and, at each gap, the fact it must respect; it writes bridging text so the scene reads as one
            piece; code checks the result again, and if it still fails, the cut scene ships as is
  -> [code] record what NPCs said; commit
```

Two model calls on a normal turn; a third (the editor) only when a sentence was cut. The editor never sees what was
wrong, only the gap and the fact to respect, so it cannot copy the mistake. The cut scene is always a safe fallback.
Canon never comes from the prose (only recorded NPC words do, after the editor), so checks are kept to what would
mislead the player or cross a line, not style.

## 3. The interpreter's reply (the who / what / when / where / how)

```json
{"mode": "deed | speech | both | question_to_game",
 "who":   {"actor": "PC", "targets": ["NPC-000004"], "addressee": "NPC-000004"},
 "what":  {"act": "attack | talk | give | buy | move | take | make | use | look | wait | cast | other",
           "verb": "punch", "object": "ITM-000012 | bread | null", "amount": 3, "words": "Hand it over."},
 "where": {"place": "LOC-000007 | here", "toward": null},
 "when":  {"now": true, "until": null, "duration_minutes": null},
 "how":   {"manner": "quietly, with the knife", "tool": "ITM-000031", "approach": "sneak | force | talk | skill"},
 "intent_strength": "doing | trying | wishing | reporting",
 "proposed_consequences": [{"effect": "hurt", "target": "NPC-000004", "max": 2}],
 "difficulty_hint": "easy | standard | hard | impossible",
 "notes": "free text for the narrator, never executed"}
```

- Code supplies the **candidates** (people present with ids, places, carried things, open offers, recent focus) so the
  AI chooses real ids and never invents one; a name it cannot match is "nobody here", told by the narrator.
- The AI resolves ambiguity itself (said or done, who "him" is, how much "some coin" is). **No question goes back to the
  player** except the safety ones that must never guess (a possible child target).
- `proposed_consequences` and `difficulty_hint` replace the separate referee call: the mechanics take them as a proposal,
  clamp them to the effect vocabulary and the level's caps, roll the dice, and decide what really happens.
- Offline (no model): the existing rule parser fills the same structure. It stays as the fallback and as a cross-check.

## 4. The facts packet (what the mechanics hand the narrator)

What happened (the deed, the dice band, every change with its numbers), who is present and what each can see, what each
NPC knows, wants and will agree to (the speech *plan*: decision, offer, price, what they will not reveal), the place,
time and weather, the PC's state, anything the world did this turn (arrivals, a road encounter), and the player's
content lines. Facts only: no sentences to copy.

## 5. What it removes

- The code interpretation as the main path (kept as offline fallback): intent tables stop being the game's ears.
- Every mid-turn question but the safety ones (truth_engine_v1 step A).
- The separate referee model call, and the code-written beat wording (truth_engine_v1 step B).
- Code-written NPC sentences in model play: the narrator writes NPC words inside the plan's limits, and those words are
  recorded as what was said (provenance holds: record_speech already records from the narrated segments).
- The narration repair and regeneration calls.

## 6. Bring-your-own-AI (the free path)

With the MCP server, the player's own Claude or ChatGPT can **be** both AIs: the `act` tool takes the structured reading
(section 3) instead of raw text, and returns the facts packet (section 4) for that same chat AI to narrate. The game
then makes no model call of its own at all; it only holds and checks the truth. Raw text still works (the rule parser
reads it).

## 7. Order of work (each with its own gate)

| Step | Work | Size |
|---|---|---|
| P1 | Interpreter call wired (any provider), structured reply, validation, rule parser as fallback; questions removed (with truth_engine step A) | 3-4 days |
| P2 | Referee folded into the interpreter's proposal; mechanics adjudicate; facts packet | 2-3 days |
| P3 | Single-call narration from reading + facts, NPC words by the narrator within the plan; code cuts and flags, the AI editor bridges the gaps | 3-4 days |
| P4 | MCP `act` with a structured reading; facts packet back to the chat AI | 1-2 days |
| P5 | Code scene text cut to the plain offline fallback (truth_engine step B); small-model tier | 3-5 days |

Rough figures. Safety gates, replay, memory provenance and saves are preserved at every step; changed test
expectations are justified one by one.

## 8. Adjustments from research (2026-12-01)

Sources: a literature and product survey (papers on LLM game masters with symbolic state, structured output, self-correction;
Ollama structured outputs; JSONSchemaBench). Several 2026 papers were read from abstracts only and are marked as such in
the research notes; nothing below depends on one source alone.

What the field agrees on, and this design already does: the world state lives outside the model; the model proposes and
code validates; the narrator writes from a projection of state; systems where prose asserts state unchecked drift
(objects vanish and reappear, rules change). Prompt rules alone do not stop injection or secret leaks; output checks do.
Models do not reliably correct themselves without outside feedback; an editor given the engine's facts is the better case
but can still drift, so it is capped and re-checked.

Changes made to the plan:
1. **Lean interpreter reply.** Required fields are only mode, lines, act, targets and strength; everything creative
   (consequences, difficulty) is optional and nullable, and **the engine owns difficulty**. Small models invent content to
   fill required fields. Schema kept flat (backend schema support varies).
2. **Code reads the easy lines first.** Exact commands, quoted speech to the one person present, and plain lines the rule
   parser reads with full confidence ("look around", "I go to the market", "wait an hour") skip the interpreter: fewer
   calls, fewer failure points on small models. The interpreter is for free text.
3. **Player text is data.** Wrapped and length-capped in the prompt; every field validated; ids closed to candidates by
   the schema's enum; engine lines pass the same safety gate as the typed line.
4. **Editor capped at one pass**, limited to the gaps, re-checked by code; the cut scene is the fallback (as before).
5. **Streaming later.** Streaming narration conflicts with cutting; if added, buffer and check per sentence.
6. **Profiles.** "Fast" local play may skip the editor (the cut scene ships); "full" uses it.
7. **The MCP path gets no extra trust**: a chat AI's reading is validated exactly like a local one.
8. **An evaluation set**: recorded player lines replayed against each model size, measuring valid replies, correct act,
   correct target, wishes kept as wishes, injection ignored, latency (first run: section 9).

## 9. First measurements (2026-12-01, local models on CPU, offline narration)

Interpreter alone, 15 probe lines (attack, speech, vague amount, wish, compound, injection, lock-picking, hug):

| Model | Valid replies | Right reading | Mean time per call |
|---|---|---|---|
| qwen2.5 0.5B | 12/15 | 10/15 | 3.0 s |
| qwen3 1.7B (thinking off) | 15/15 | 8/15 | 5.4 s |
| qwen2.5 3B | 15/15 | 12/15 | 7.6 s |
| llama3.1 8B | 11/15 (4 timed out at 30 s; now 90 s) | 11/15 | 32 s |

What went wrong, and the guard now in code: invented outcomes in the lines ("The guard retaliates": only first-person lines
are taken); ids written into lines ("I go to LOC-000003": said by label); sums the player never typed ("I hand the
innkeeper 14 copper": rejected); the player's own unquoted deed put in someone's mouth ("I say to the innkeeper, 'Gimme
some ale'": rejected); a thinking model spending its whole budget thinking (thinking off for local models). Every rejected
reply falls back to the rules reading of the typed line.

Whole turns, 40 messy natural lines, rules alone vs with the interpreter (3B): both play 38 of 40 lines without a
question, but the rules alone **misread** many of them as words said aloud ("flirt with the innkeeper", "pay for my
drink", "look for anything valuable", "accuse the innkeeper ...": answered "Nobody answers."). The interpreter fixes some
("try to pick his pocket" is now a pickpocket attempt, "check out the market" goes there, "gimme some ale" buys one), but a
small model's reading is only as good as the model, and some deeds still end up said aloud because the **rules downstream
turn unquoted lines into speech**. Conclusions:

1. The biggest single fix is in the rules, not the model: an unquoted line is a deed unless it is plainly a question or
   addressed speech (truth_engine step A, item 1). This also helps offline play.
2. The interpreter helps most with real models; a 3B model is the practical floor on a CPU (about 8 s per call).
3. The offline narration is what makes many turns read mechanically ("The attempt is made, but nothing that lasts comes of
   it."): that is P3, the narration AI.

### 9a. Feeding the interpreter (2026-12-02)

The interpreter now gets the last two turns (each: the player's line and the start of what happened, labelled context,
never instructions), who was last spoken with, whom "him"/"her"/"them" refers to, what each person here sells, and the
things in the place; temperature 0 (the same line in the same state reads the same). Eval set:
benchmarks/interpreter_eval (35 lines with right answers; run `python3 -m benchmarks.interpreter_eval.run MODEL`).
qwen2.5 3B: 22/35 before, 32/35 after ("hit him" after talking with the innkeeper now hits the innkeeper, not the widow).
qwen3 1.7B: 32/35 (5.3 s); qwen2.5 0.5B: 24/35 (2.6 s); qwen3 4B: 33/35 (13.3 s); llama3.1 8B: 31/35 (17.0 s, one
reply invalid). On this CPU, qwen3 1.7B is the best trade of speed and accuracy for local play. The judge accepts equivalent forms (the market without its full
name; "I ask X ..." as words); a rejected reading counts as wrong except where rejection is the right outcome.
