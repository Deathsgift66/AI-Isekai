# 26 Efficiency

Phase 26 · Status: **Implemented, Tested, Integrated (offline); live token counts unmeasured** · Modules: `efficiency.py`, `narration.py` (`budgeted_view`), `llm.py` (per-breakpoint cache model, simulated responses), `prose.py` (recall false positive), `turn.py` (`/usage`) · Rules: `rules/efficiency.json` · Tests: `test_p26_efficiency.py` (4)

## 1. Executive assessment

Efficiency is the number of model calls and tokens a committed turn needs. The design already avoids most waste: about a third of turns are reflex (no call), there is one call per narrated turn, the static instructions are cached, and history arrives as a few evidence lines rather than transcripts. What was missing was proof and protection:
- The offline cache model counted any change after the static block as a full miss.
- Nothing stopped prompts growing in crowded or long-lived scenes.
- Nothing reported calls and tokens per turn.
- A false positive in the agency screen made the narrator repair every return visit.

All four are fixed.

## 2. Measurements (offline, scripted narrator, 114 mixed turns)

| Measure | Value |
| --- | --- |
| Lanes | express 66%, reflex 34% |
| Model calls per turn | 0.75 before the false-positive fix (13% repair rate), about 0.71 after (0% repair) |
| Static system prompt | 1,117 tokens, cached for 1 hour (minimum cacheable prompt on Haiku 5.5 is 512) |
| Uncached prompt per narration | about 375 user + 67 scene card + 48 campaign tokens |
| Share of prompt read from cache | 73-76% |
| Estimated cost per turn (express on Haiku 5.5) | about $0.00005 offline, with output underestimated; live output of about 160 tokens adds about $0.00008 |

Offline token counts use a 4-characters-per-token estimate, and scripted output is far shorter than real prose. Live counts replace both.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Prompt growth in busy scenes | `budgeted_view` holds the uncached contract to the lane budget (express 700, deliberate 1,100 tokens) |
| Trimming the wrong things | Fixed trim order: avoid-list, return diff, recalled history, context, familiarity, sense, then the speech plan's memories, recent lines and mood. Beats, stop, word target and the PC's words are never trimmed |
| Repair calls on correct prose | "as you left it" style recall is no longer read as an action by the PC |
| Cache misses unnoticed | `/usage` and `efficiency.report` give cache read share, calls per turn and repair rate |
| Offline runs claiming spend | Scripted responses are `simulated`; the ledger keeps $0 and the report labels figures as estimates |

## 4. Decisions

1. **Budget by priority, not truncation.** Truncating JSON or prose loses structure; dropping whole optional fields in a fixed order keeps every remaining field intact. Requests record what was trimmed.
2. **Per-breakpoint cache model.** It matches how the API caches (longest cached prefix up to a breakpoint), so offline estimates of cache share are trustworthy.
3. **No batching or speculative calls.** Turns are interactive and depend on the previous commit; batch pricing does not apply.

## 9. Integration

Phase 25 timings sit beside usage. Phase 29 (cost optimization) turns these per-turn figures into per-tier margins and routing rules. Phase 28 alerts on a falling cache share or a rising repair rate.

## 15. Testing

A changed scene block keeps the static prompt cached; trimming follows the rules order and never touches beats, stop or the PC's words; requests record trims; the usage report shows more than 50% cache share, a repair rate under 10% and an estimated cost, and `/usage` works.

## 16-20. Risks, acceptance, status

The 4-characters-per-token estimate is rough for non-English names. Live acceptance over 500 turns: calls per committed turn at most 0.9; cache read share at least 70%; repair rate under 8%; mean uncached prompt per narration under 700 tokens. Implemented and tested offline. Adopt.
