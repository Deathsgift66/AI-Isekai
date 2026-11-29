# Engineering Standard for the 30 Categories

Adopted 2026-11-04 from the owner's "Master Architecture, Engineering & Design Instructions", with the amendments in section 9. The owner gave final say on the standard to the implementer; this file is the version in force. `00_architecture.md` holds the decisions it produced.

## 1. What we are building

A persistent simulated world with independent characters, authoritative rules and historical memory, expressed through AI-written prose. The model is a component, never the authority over the world's existence, history, mechanics or character behavior. Every design keeps eight things apart: reality, knowledge, belief, cognition, expression, presentation, history and execution. The goal is the highest quality of gameplay per unit of computation, not the most generation.

## 2. Process for every category

1. **Ideal player experience.** Concrete gameplay outcomes in ordinary play, in exceptional moments, and after 100, 1,000 and 10,000 scenes; what separates excellent from average.
2. **Failure modes.** How conventional AI roleplay fails here, separated into known problems, hypothesized risks and measured deficiencies.
3. **Existing solutions.** What the runtime, earlier phases, research and comparable products already solve. Consult current sources when they would change the design; never claim novelty without evidence.
4. **Strongest practical design.** Every component has one responsibility, typed inputs and outputs, an authority boundary, a reason to exist, an implementation and a measurable success criterion. Prefer the simpler design at equal quality. No new language, database, agent or service for appearance.
5. **Attack the design.** Can it contradict history, leak knowledge, act for the player, change the world unintentionally, repeat itself, break on interruption, run up cost, or fail at scale? Revise until each critical weakness has a control.

## 3. Integration rules

- Extend the module that owns a responsibility instead of adding a competing one (`00_architecture.md` section 4).
- Speech never edits history; narration never decides psychology; creativity never overrides player choice; pacing never invents events; variety never changes motivations; emotion never dictates behavior from a number; memory never treats belief as truth.
- Where responsibilities touch, the document names the owner and the exact interface.
- A cross-system audit runs at the end of every group of six phases and at phase 30.

## 4. Concreteness

Each design gives data structures, the execution lifecycle with model and code steps marked, real algorithms (code, not "the AI decides"), storage (authoritative vs derived, indexes, transactions, revision checks, provenance, retention, invalidation, recovery, isolation), interfaces, failure recovery (model timeout, invalid output, database failure, retry, concurrent actions, unauthorized claims, stale cache, restart mid-turn) and deployment needs. Retries never duplicate actions or charges.

## 5. Player agency

The engine never invents the player's dialogue, intentions, decisions, voluntary actions, emotional reactions, consent or private thoughts. NPCs decide for themselves; the world may impose external consequences; narration stops at the next real decision. This holds in every subsystem.

## 6. Character realism

Behavior follows from traits, current states, experiences, relationships, knowledge and beliefs, goals, social expectations, physical and environmental circumstances, culture and past choices. Characters may be wrong, impulsive, deceptive or contradictory, but plausibly so. Intensity is not compulsion: affection is not consent, gratitude is not loyalty, fear is not submission, anger is not violence.

## 7. Writing quality

Natural, situation-specific prose. Avoid generic fantasy narration, exposition dumps, purple description, repeated gestures, constant pauses, predictable cliffhangers, repeated questions, riddling NPCs, recaps, restating the player, faux wisdom, unjustified speeches, customer-service voices, and turning every exchange into a quest. A direct answer stays direct; a simple beat may be one sentence; a major moment may be long. Characters differ in how they think, not only in vocabulary. Suitability, credibility and immersion decide quality, not length.

## 8. Memory, cost, testing, completion

- **Memory:** authoritative history independent of summaries; facts, events, observations, testimony, beliefs, memories, relationships, obligations, causal links and scenes kept apart; corrections never silently rewrite unrelated history; lookups never load the whole campaign; NPC recall ability is distinct from engine memory.
- **Cost:** deterministic code first; reuse state; retrieve only what is relevant; compact task-specific contracts; one call for ordinary expressive turns; escalate only when it pays; cache stable prefixes; never re-reason unchanged situations; measure cost per successful turn including retries. Optimize quality-adjusted cost, not tokens alone.
- **Testing:** functional, integration, historical, long-run, human-rated, performance, economic and adversarial, against a matched baseline. Isolated kernel tests never prove superiority; simulated numbers are never presented as production numbers.
- **Completion:** a category is production-ready only when it runs in the integrated game with enforced boundaries, passes functional and qualitative evaluation, stays stable in long runs, meets performance and cost targets, has tested recovery and security, does not degrade other categories, and documents acceptable limits. Until then it is reported as designed, prototyped, implemented, tested or integrated.

## 9. Amendments made by the implementer

1. **Integrated, not standalone.** Reference code lives in the shared runtime and runs against the real projector, store and schema. Standalone kernels with private stores are not produced; that was the main defect of the v3.5-v3.8 kernels.
2. **Projections only.** Subsystem state is derived from canonical events and rebuilt on replay. Tunables live in `rules/*.json`; the files the projector reads are listed in `project.REPLAY_RULES` and hashed into `rules_version`, and a deliberate change to replay output bumps `project.SEMANTICS` (00_architecture.md, "Replay versions").
3. **Offline evaluability.** Every model-facing contract has a deterministic scripted provider and adversarial fixtures, so the pipeline, validators and repair paths are tested without an API key. Prose *quality* still needs live evaluation; the live harness is built but not run without the owner's approval of spend.
4. **Documents.** Markdown in `docs/systems/NN_name.md` using the 20-section structure, depth scaled to the category, followed by a section-to-code-to-test table so nothing is claimed that does not exist.
5. **Files.** Edits land as complete files in git; the pull request diff is the review record.
6. **Kill switches.** Every optional subsystem names its switch and fallback (Design v3 principle 7).
7. **Maturity reporting.** STATUS.md carries the evidence ladder and the owner's 0-5 maturity score per category, with the minimums in `00_architecture.md` section 7.
8. **Owner decisions.** When a design needs a product decision the owner has not made, the phase proceeds on a stated default, records it in STATUS.md, and keeps the default behind a config switch.

## 10. Priorities when requirements conflict

1. Integrity and player authority. 2. Believable, enjoyable gameplay. 3. Continuity. 4. Reliability. 5. Responsiveness. 6. Economic efficiency. 7. Maintainability. 8. Novelty. An excellent but unaffordable design is redesigned before launch.

Every major decision answers four questions: does it make the experience demonstrably better, can it be built and validated reliably, does it keep every world, character and agency guarantee, and is its cost justified? A "no" means redesign.

## 11. Declaring the words a system's players will type (the reader's vocabulary)

The typo corrector and the "not understood" check read a vocabulary built by `intent.lexicon()`. It is built ONLY from the
sources named in `rules/lexicon.json` `sources`; a rules file that is not listed contributes nothing, so adding a rules file (or a
new key to an unlisted one) can never change how an ordinary line is read.

A new system that wants words players type to be understood (goods, places, roles, skills, verbs) adds ONE entry to `sources`:
`{"file": "mysystem.json", "paths": ["goods", "verbs.typed"]}` (only those key paths contribute), or `{"file": "mysystem.json",
"except": ["regexes"]}` (everything but those top-level keys), or `{"file": "mysystem.json"}` (every key and string; only for a file
that holds nothing but player-typable words). Regex fragments and foreign-language word lists must stay out (that is why
`safety.json` is not listed). A one-off word with no system behind it goes in `rules/lexicon.json` `words`. Tests:
`runtime/tests/test_p1_lexicon_sources.py` (the word set of the base is unchanged; an arbitrary new rules file with odd words
changes neither the vocabulary nor any reading).
