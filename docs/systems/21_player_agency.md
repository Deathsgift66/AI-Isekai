# 21 Player Agency

Phase 21 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `agency.py`, `turn.py` (confirmation gate, authority check, `/voice`, `/confirm`, `/flag`, `/renarrate`), `narration.py` (inner voice), `prose.py` (will-boundary screen), `store.py` (`scene_revision`) · Rules: `rules/agency.json` · Tests: `test_p21_agency.py` (6), plus phase 1 agency tests

## 1. Executive assessment

The commonest complaint about AI story games is that the narrator plays the player's character: it puts words in their mouth, decides for them, tells them how they feel, and walks them somewhere they did not choose. Phase 1 removed the model's channel for the PC (the runner renders the PC's own action and words, and the prose screen blocks PC speech, will and unrequested action). That handled prose. Three gaps remained. Canon could still record a PC event that no player input caused, through a resolver bug or a referee effect. A misparse could commit violence or theft in the player's name. And the player had no say over how much inner life narration may give their character, and no remedy when a scene overstepped. This phase closes all three.

## 2. Ideal player experience

Nothing happens to your character's will except what you typed. If you write "I punch the stallholder", the game checks first: "You will attempt: I punch the stallholder. Send yes to go ahead, or anything else to do something different." If you would rather narration stayed out of your head entirely, that is the default. If you like a touch of interiority, `/voice light` allows a passing feeling in one clause, but never a decision. If a scene still oversteps, `/flag` records it and `/renarrate` rewrites the scene's prose under the strictest rules, with canon untouched.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Narrator voices the PC's speech, decisions or feelings | Phase 1 runner-owned `[action]`/`[pcsay]`, prose screen (`pc_speech`, `pc_will`, `pc_action_unrequested`, `pc_emotion`), repair ladder, template floor |
| Canon gains a PC-willed event the player did not cause | `agency.authorised` checks every staged event; a violation fails the turn closed with the consistency problems |
| A misparse harms someone in the player's name | Risky families (fight, steal) need confirmation; nothing is staged until "yes" |
| Confirmation becomes a nag | Per campaign `/confirm off`; confirmation turns are free and are not billed |
| Interiority is too much or too little for this player | `/voice off` (default) or `light`; `light` only downgrades `pc_emotion` from block to repair, and decisions stay blocked |
| A scene overstepped anyway | `/flag` logs the report; `/renarrate` rewrites the last scene from its stored contract, stored as a revision |

## 4. Decisions

1. **Authority is checked on events, not prose.** The canon-level rule is narrow and mechanical. PC `utterance` text must equal the player's quoted words. PC `tell` is never implicit. A PC `promise` is allowed only for the rules-made debt repayment of a purchase on credit. PC `move` must come from a move or attempt. PC `transfer` must come from give, buy or attempt. Anything else is a defect and the turn is refused, never silently corrected.
2. **Confirmation before parsing, not after resolution.** Asking before any work is done costs nothing (no model call, no billed turn) and needs no staged state to survive between requests. The pending text is kept in store meta. The reply is classified by `agency.classify_reply` from a closed vocabulary (`rules/agency.json`, `reply_classes`; deterministic, offline, no model): **yes** ("yes", "sure, go for it", "yeah do it", "absolutely", "of course I swing", a thumbs-up) replays the pending line as confirmed, and is the only class that authorises. **no** ("no wait", "never mind", "actually don't", "hold on", "yeah right", "yes... no", "yes but no") declines: the question is dropped, nothing happens, the turn is free. **unsure** ("hmm", "maybe", "I guess?", "not sure", "yes?") keeps the question pending and asks again, free; this is safe because nothing is staged and the question stays bound to the same head event and place (AGN7-05: a reopen or any committed event still expires it). **conditional** ("yes but quietly", "do it later", "only if he draws first", "yes, and I also kill the guard") and **other** ("I run away instead") are not answers: the question is cleared and the line is played as a new line, so a risky deed in it asks again. A restated deed after a yes ("of course I swing") counts only when it names the pending deed or one of its family's own verbs. Negation or sarcasm anywhere never authorises. If an AI interpreter is configured later it may help read genuinely unclear replies, but it may only move a reply from other to one of these classes, never to yes without this classifier's agreement.
3. **Inner voice is a contract field, versioned with presentation.** It changes only finding severity, so it cannot affect canon or replay.
4. **Re-narration never edits history.** The original scene stays in `scene` and in the hash chain; the rewrite goes to `scene_revision (turn, rev)` with its own usage rows. Only the latest scene can be re-narrated, because later scenes were written with it as context.
5. **Rejected:** model-judged consent ("would the player want this?"). It is unpredictable, costs a call, and can be argued with. The rule set above is deterministic and auditable.

## 5-8. Components, lifecycle, data

`agency.authorised(events, pc, verb, speech, allowed_kinds) -> list[str]`, `risky_family(text)`, `is_confirmation(text)`. Turn order: commands, then the confirmation gate, then parse, resolve and stage. After that comes `consistency.check_state` plus `agency.authorised` (fail closed), then narration. After commit, `last_contract` (turn plus the full narration contract) is saved in meta for `/renarrate`. Meta keys: `pending_confirm`, `confirm_risky`, `agency_reports` (last 200), `last_contract`. Config: `inner_voice`.

## 9. Integration

Phase 1 narration owns the prose screen; phase 3 referee families define what is risky; phase 20 shares the fail-closed state gate; phase 9 corrections and this phase's flags are both player-report channels; phase 28 (reliability) will alert on any authority violation, since one means a bug.

## 10-14. Examples, persistence, performance, cost, security

"I steal a loaf" returns `confirm`; "look around" clears the pending action and looks. "yes" with nothing pending is an ordinary input. The authority check is a linear pass over the staged events (usually under 10). Confirmation turns cost no tokens. `/renarrate` costs one narration call, billed as `renarrate` usage, and does not consume a turn (owner decision: whether it should). A player cannot use `/renarrate` to change outcomes; the beats are fixed by the stored contract.

## 15. Testing

Authority unit cases (five violation kinds, three lawful exceptions); confirm then yes executes; anything else cancels; `/confirm off`; `/voice light` downgrades `pc_emotion` to repair and `off` blocks; `/flag` logs and `/renarrate` adds revision 1 with the chain and head unchanged.

## 16. Risks

Risky-family detection is lexical, shared with the referee; a phrasing it misses is not confirmed (it still goes through the referee and the authority check). Players who dislike confirmation must find `/confirm off`; the confirmation text could mention it after the third prompt (presentation tunable, not built).

## 17-20. Roadmap, acceptance, status, recommendation

Next: consequences (22) build on confirmed risky actions. Live acceptance: across 500 live turns, zero committed PC-willed events without player input, PC-voice findings in under 1% of first drafts and none in final text, and fewer than 5% of players turning confirmation off in their first hour. Implemented and tested offline. Adopt.
