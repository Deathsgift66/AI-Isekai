# Open-source building blocks for the pipeline (web research, 2026-12-02)

Licenses were checked on the live repository and model pages; items marked UNVERIFIED could not be confirmed.
GPL/AGPL code is read for ideas only, never copied. Non-commercial weights are not used.

## Most useful

| # | Project | License | Pipeline step | What to borrow |
|---|---|---|---|---|
| 1 | Intra (github.com/ianb/intra-game) | GPL-3.0: ideas only | interpreter, engine, narration | Closest design to ours (append-only events, logic in code). "Attempt vs. action" in the parsed input; a fixed list of questions the model answers in order (possible? trivial? outcomes? difficulty? roll?); state shown to the model in the format it writes back; per-NPC event views; a 20-model regression sweep from checkpoints. Write-up: ianbicking.org/blog/2025/07/intra-llm-text-adventure |
| 2 | Ollama structured outputs / llama.cpp json_schema | llama.cpp MIT; Ollama UNVERIFIED | interpreter, small models | Already in use (runtime/llm.py). Unsupported schema features are skipped silently (prefixItems, nested $ref, not, conditionals, properties mixed with anyOf/oneOf), and min/max bounds work only on integers. Also put the schema in the prompt, because llama.cpp doesn't show it to the model. |
| 3 | Instructor (github.com/567-labs/instructor) | MIT | interpreter, API models | Pattern: validate, then retry with the validation error fed back (up to 2 times). |
| 4 | MiniCheck (github.com/Liyan06/MiniCheck) | code Apache-2.0; Flan-T5-Large checkpoint MIT; Bespoke-7B CC BY-NC (do not use) | checker | Given engine facts and one narration sentence, says supported or unsupported. |
| 5 | Vectara HHEM-2.1-Open (HF vectara/hallucination_evaluation_model) | Apache-2.0 | checker | About 0.1B, runs on CPU; gives a 0–1 support score. |
| 6 | cross-encoder/nli-deberta-v3-small; AlignScore | Apache-2.0; MIT | checker | Fast contradiction pre-filter. |
| 7 | NuExtract 2.0 (2B/8B) | MIT (4B is Qwen Research: avoid) | interpreter, small models | Template extraction: verbatim strings, enums, null when the information is missing. Fits the who/what/when/where/why/how slots. |
| 8 | FIREBALL dataset (github.com/zhudotexe/fireball) | CC-BY-4.0, but the README says "research only": ask the authors before training on it | evaluation | About 25k real D&D sessions as (state, command, state after, narration). |
| 9 | Latitude Wayfarer-2-12B | Apache-2.0 | narration on 12–16 GB machines | Second-person adventure narration with consequences. Settings: ChatML, temperature 0.8, min_p 0.025, repetition penalty 1.05. |
| 10 | Outlines / llguidance | Apache-2.0 / MIT | interpreter | Grammar-constrained output, if Ollama's JSON mode is not enough. |

## Worth a look
- **NCP-Bench** (arXiv 2608.08160): commitments plus a player who pushes back adversarially. Fact conflicts in 40–68% of runs; a good template for adversarial consistency tests.
- **ChatRPG** (MIT; arXiv 2502.19519): a narrator agent separate from a record-keeping agent; the static GM failed at updating world state.
- **SCORE** (arXiv 2503.23512): rule that an item marked lost or destroyed must not reappear.
- **arXiv 2601.23206**: narrow fine-tunes for small models, plus retry with an LLM judge.
- **AI Town** (MIT), **Generative Agents** (Apache-2.0): NPC memory and schedules.
- **SillyTavern**, **KoboldCpp** (AGPL): the lorebook idea only.
- **TextWorld** (MIT; bundles GPL parts), **TALES** (MIT): test harnesses.
- **Jericho** (GPL-2.0), **LIGHT** (MIT, archived): reference only.
- **GLiNER** (code Apache-2.0; check each checkpoint's license).
- No maintained Inform 7 + LLM bridge was found.

## Recommendations
1. **Interpreter:** keep schema-constrained JSON at temperature 0. Build the enums from the IDs the engine says are present, validate the result, and retry up to twice with the error fed back. Add an attempt-vs-action field.
2. **Checker in three layers, all permissively licensed and CPU-friendly:**
   - deterministic checks of names, items and places against the engine state;
   - the NLI-deberta-small contradiction pre-filter;
   - HHEM-2.1-Open or MiniCheck-Flan-T5-Large against facts verbalized from the engine.
   Cut only factual claims (atmosphere is "unsupported" but harmless), and calibrate the thresholds on our own logs.
3. **Regression:** run a replay-based suite across every model tier, with adversarial "player pushes against the facts" scripts.
4. **Narration:** benchmark Wayfarer-2-12B against qwen3-8b and llama3.1-8b on that suite. Below 8B, plan narrow fine-tunes plus retry.
5. **Data:** use FIREBALL for evaluation only until its terms are cleared, and generate our own training triples from the event log.
