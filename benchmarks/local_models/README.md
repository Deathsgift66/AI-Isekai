# Local-model benchmark (P6), 2026-12-03

Five small open models on CPU, each served by llama.cpp `llama-server` on 127.0.0.1 (one slot, 8192 context, 4 threads),
driving the real turn path. Measured, not estimated. Machine: 4 CPU cores, 15 GB RAM, no GPU.

| Model | Params | Quant | Licence | File source (SHA-256 checked against Hugging Face) |
|---|---|---|---|---|
| Qwen2.5 0.5B Instruct | 0.5B | Q4_K_M | Apache-2.0 | Qwen/Qwen2.5-0.5B-Instruct-GGUF |
| Qwen2.5 1.5B Instruct | 1.5B | Q4_K_M | Apache-2.0 | Qwen/Qwen2.5-1.5B-Instruct-GGUF |
| Granite 4.0 H Micro | 3B | Q4_K_M | Apache-2.0 | ibm-granite/granite-4.0-h-micro-GGUF |
| Phi-4-mini Instruct | 3.8B | Q4_K_M | MIT | unsloth/Phi-4-mini-instruct-GGUF (third-party quantisation) |
| Qwen3 4B | 4B | Q4_K_M | Apache-2.0 | Qwen/Qwen3-4B-GGUF |

Qwen2.5-3B was left out: its weights are under the Qwen Research Licence (non-commercial).

## What was run (per model)

1. **P1 gated reader, held-out 5W1H bank** (`benchmarks.interp_model_eval --bank heldout`): 36 lines, against the rule reader alone.
2. **P1 gated reader, main bank** (`benchmarks.interp_model_eval --baseline`): 230 lines.
3. **PR #7 reader (`runtime/reading.py`), held-out bank** (`pr7_heldout.py`, run from a PR #7 checkout with the bank copied in):
   the same 36 lines through `Game.ai_interpreter`.
4. **Live narration** (`narr_live.py`): the scripted `talker` player, 15 turns, seed b6, `LocalProvider` (openai dialect) as narrator.

Reproduce: `BENCH_DIR=... benchmarks/local_models/run_models.sh MODEL...` then `python3 benchmarks/local_models/aggregate.py`.
Raw per-model outputs are in `results_2026-12-03/`.

## Interpretation: held-out 5W1H bank (36 lines)

Score: correct / partial / wrong. Partial = right action, a time/why/how slot not captured (P1 records slots; PR #7 never does, so PR #7 cannot score above partial on slot lines). Action = lines whose action was right.

| Model | Rules alone | P1 reader | P1 action | P1 calls (parsed) | P1 worse than rules | PR #7 reader | PR #7 action | PR #7 calls | PR #7 mean call |
|---|---|---|---|---|---|---|---|---|---|
| Qwen2.5 0.5B | 13/13/10 | 13/13/10 | 26/36 | 30 (30) | 1 | 14/14/8 | 28/36 | 22 (0 failed) | 5.97 s |
| Qwen2.5 1.5B | 13/13/10 | 13/14/9 | 27/36 | 30 (30) | 0 | 14/13/9 | 27/36 | 22 (0 failed) | 7.79 s |
| Granite 4.0 H Micro 3B | 13/13/10 | 13/13/10 | 26/36 | 30 (30) | 0 | 13/14/9 | 27/36 | 22 (0 failed) | 11.25 s |
| Phi-4-mini 3.8B | 13/13/10 | 15/14/7 | 29/36 | 30 (30) | 0 | 13/12/11 | 25/36 | 22 (0 failed) | 12.31 s |
| Qwen3 4B | 13/13/10 | 15/12/9 | 27/36 | 30 (30) | 1 | 14/14/8 | 28/36 | 22 (0 failed) | 14.93 s |

## Interpretation: P1 gated reader, main bank (230 lines)

| Model | Accuracy | Rules alone | Asked | Parsed as sent / repaired / malformed / errors | Adopted | Changed vs rules | Latency mean / p50 / max |
|---|---|---|---|---|---|---|---|
| Qwen2.5 0.5B | 229/230 | 230/230 | 26 | 26 / 0 / 0 / 0 | 2/26 | 1 | 3.8 / 3.4 / 8.0 s |
| Qwen2.5 1.5B | 230/230 | 230/230 | 26 | 26 / 0 / 0 / 0 | 1/26 | 0 | 4.9 / 4.1 / 10.6 s |
| Granite 4.0 H Micro 3B | 230/230 | 230/230 | 26 | 26 / 0 / 0 / 0 | 6/26 | 0 | 8.7 / 7.5 / 16.0 s |
| Phi-4-mini 3.8B | 230/230 | 230/230 | 26 | 26 / 0 / 0 / 0 | 5/26 | 0 | 7.7 / 5.6 / 25.2 s |
| Qwen3 4B | 227/230 | 230/230 | 26 | 25 / 0 / 0 / 1 | 10/25 | 3 | 13.6 / 13.1 / 25.5 s |

## Narration: live session (talker, 15 turns, seed b6)

Path: how each turn's prose was produced. model = accepted as written; regenerated = second try accepted; event_fallback / fallback = engine template shown instead.

| Model | Paths | Secret-leak blocks | Top block kinds | Narration call mean | Out tokens mean | Cut at max_tokens | Turn mean | Slop words/1k | Server RSS load / peak |
|---|---|---|---|---|---|---|---|---|---|
| Qwen2.5 0.5B | event_fallback 15 | 0 | beat_missing 15, stop_not_last 15, meta_leak 8, pc_speech 2 | 4.7 s | 66.3 | 1/13 | 7.7 s | – | 717 / 952 MB |
| Qwen2.5 1.5B | regenerated 3, sentence_dropped 1, event_fallback 11 | 0 | beat_missing 15, stop_not_last 15, pc_action_unrequested 9, pc_will 6 | 15.5 s | 180.8 | 8/13 | 25.1 s | 6.58 | 2123 / 2418 MB |
| Granite 4.0 H Micro 3B | shipped_with_style_findings 2, model 6, event_fallback 2, regenerated 4, sentence_dropped 1 | 0 | stop_not_last 6, unknown_beat 5, speech_in_silent_beat 3 | 17.2 s | 111.8 | 0/13 | 24.7 s | 17.12 | 3929 / 5419 MB |
| Phi-4-mini 3.8B | event_fallback 9, model 3, sentence_dropped 1, auto_fixed 1, texture_dropped 1 | 0 | pc_action_unrequested 6, stop_not_last 5, beat_missing 4, meta_leak 3 | 20.1 s | 88.8 | 0/12 | 42.9 s | 0.0 | 5863 / 5931 MB |
| Qwen3 4B | None 1, sentence_dropped 2, texture_dropped 7, model 1, shipped_with_style_findings 2, auto_fixed 1, event_fallback 1 | 0 | claim_unsupported 2 | 26.1 s | 135.0 | 1/13 | 55.2 s | 0.0 | 6008 / 6885 MB |

Slop recomputed over every turn that shipped model prose (the table above counts only `model`/`regenerated` paths):
Qwen2.5 1.5B 4.65/1k (4 turns), Granite 15.12/1k (13 turns; acrid, bustling, mingling, tousled), Phi-4-mini 3.31/1k
(6 turns), Qwen3 4B 10.96/1k (13 turns; dampness, glinting). No slop trigrams and no "not X, but Y" in any model.

## Findings

**Interpretation**
- Structured output is not the problem: every model returned schema-valid JSON on every reader call (P1: 30/30 held-out,
  26/26 main for all five; PR #7: 22/22, no failed calls). One Qwen3 call errored (provider error) on the main bank.
- At this size the model adds little over the rules. The best held-out result is **P1 + Phi-4-mini: 29/36 right actions
  (15 correct / 14 partial / 7 wrong) against 26/36 for the rules alone**. The best PR #7 result is 28/36 (0.5B and Qwen3 4B).
- No reader wins at every size. Right actions, P1 vs PR #7: 0.5B 26 vs 28, 1.5B 27 vs 27, Granite 26 vs 27,
  Phi-4-mini 29 vs 25, Qwen3 4B 27 vs 28. P1 has more fully correct lines on both 4B-class models (15 vs 13 and 15 vs 14);
  PR #7's "partial" is capped (it never records time/why/how).
- PR #7's reader asks the model on fewer held-out lines (22 vs 30) but each call is slower (6–15 s vs 4–14 s).
- **P1's adoption checks let through 3 regressions with Qwen3 4B** on the main bank (227/230: "ask Ald if he has seen a
  stranger in a dark coat" wrong referent; "go to the stair" and "go to the church" wrong action) and 1 with the 0.5B
  ("I let the cat out of the bag and tell Meldte everything"). Every other model left the main bank at 230/230.
- The reader's 30 s local timeout holds uncontended (max 25.5 s on the 4B) but has little margin; under CPU contention
  every call timed out (first, discarded run).

**Narration**
- Model prose shipped on: 0.5B 0/15, 1.5B 4/15, Phi-4-mini 6/15, **Granite 13/15, Qwen3 4B 13/15**. The rest fell back to
  the engine template; nothing broken reached the player.
- **No secret-leak blocks** (`secret_leak`, `npc_knowledge_leak`) for any model. Integrity (P4) blocks fired as designed:
  `claim_unsupported` (Qwen3), `pc_action_unrequested`, `unknown_beat`, `speech_in_silent_beat`.
- Failure modes by size: the small models break the segment format (`beat_missing`, `stop_not_last`) and act for the PC
  (`pc_action_unrequested`, `pc_will`); Granite mostly gets the format right; Qwen3 4B passes the format and is caught only
  by content checks.
- Cost on CPU: a turn takes 25 s (1.5B, Granite) to 55 s (Qwen3 4B); server memory 2.4 GB (1.5B), 5.4 GB (Granite),
  5.9 GB (Phi-4-mini), 6.9 GB (Qwen3 4B) at peak. The 1.5B hit `max_tokens` on 8/13 narration calls.

## Recommendations
- For free local play on a CPU machine: **Granite 4.0 H Micro** (best prose ship rate at ~25 s a turn) or **Qwen3 4B**
  (same ship rate, fewer format errors, twice as slow). Not the 0.5B or 1.5B for narration.
- Interpreter choice (PR #7 vs P1) is not settled by these numbers: the difference is 1–4 lines in 36 either way. Decide on
  design (call count, slot capture, adoption checks), then fix the adoption gap that let Qwen3's 3 wrong readings through.
- Measure 8–12B models on a GPU machine before choosing a default; this run could not.

## Not measured / caveats
- One 15-turn session per model and one seed: narration rates are indicative, not significant.
- Latency was measured with one llama-server slot and no other load; a player's machine will differ.
- The llama-server binary was built from the source vendored in llama-cpp-python 0.3.36; whether that source includes the
  GGUF parser fixes for CVE-2025-53630 and GHSA-3p4r-fq3f-q74v was not checked. Only checksum-verified vendor files were loaded.
- A first run under CPU contention (three parallel pytest batches) timed out every reader call; it was discarded and rerun.
