# Round 4 findings intake (working register)

All findings are against commit `c938350` unless noted. Every defect listed was reproduced by its auditor; scripts live in
the session scratchpad (`round4/<area>/`). Status is updated as fixes land; the final register is `B_defect_register.md`.

## Security and narrator authority (Audits 09, 14)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| SEC-01 | P2 | knowledge.py:75-79 | A secret written in a `[detail]` key (not value) is committed, reaches the system prompt and `/codex` |
| SEC-02 | P2 | narration.py:142-144, continuity.py:33, turn.py:1080-1106, 1701 | Narrator details and `/correct` values are system-prompt text; may contradict canon (status, money, PC) |
| SEC-03 | P2 | narration.py:116-118 | Regenerated scenes ship continuity contradictions with empty `final_findings` |
| SEC-04 | P2 | continuity.py:62-90 | No screen for prose that kills a present person or hands over unearned money |
| SEC-05 | P2 | referee.py:468-470 | Model referee beat text can claim changes no effect makes |
| SEC-06 | P2 | referee.py:239-269 | Stored player words reach the referee prompt unframed; no quoted-words rule there |
| SEC-07 | P2 (P1 if player-written briefs) | seed.py:65-73, narration.py:129-132, turn.py:1522 | Brief text neither cleaned nor bounded (system-prompt injection; 16x prompt cost) |
| SEC-08 | P3 | referee.py:414 | Referee NPC move accepts any entity (turn fails or NPC teleports) |
| SEC-09 | P3 | referee.py:37,363 | Referee model can mark a gift covert (later surfaces as the PC's theft) |
| SEC-10 | P3 | texture.py:60-81 | Texture screening keeps protocol tags, directives and secrets |
| SEC-11 | P3 | codex.py:40-55 | Narrated relative/pet can take an existing person's name, placed in any town |
| SEC-12 | P3 | world.py:135-158 | `_TRAVEL` cache keeps every campaign's region alive (memory leak in a server) |

## Memory and truth (Audits 02, 16)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| MEM-01 | P2 | recall.py:78/99/137, speech.py:213/386 | NPC memory queries pass the PC as target, so a keyword hit (0.8) loses to mere involvement (1.0): exact facts 0/64 at k=2 |
| MEM-02 | P2 | speech.py:212-217 | `ask_memory` always "remembers": 24/24 false premises affirmed; own replies recalled as memories |
| MEM-03 | P2 | project.py:376-382 | A lower-confidence retelling erases a witnessed truth in the same claim family (order decides). Projector semantics: fix needs version gating |
| MEM-04 | P2 | lifecourse.py:267, 496 | Heirs inherit every belief at confidence 1.0, including doubtful and false ones |
| MEM-05 | P3 | recall.py:33 | "earlier today" for events on the previous calendar day |
| MEM-06 | P3 | speech.py:147-157 | NPCs describe dead NPCs in the present tense, still in post |
| MEM-07 | P3 | turn.py:1701-1712 | `/correct` truncates the stored value but echoes the full text |
| MEM-08 | P3 | watch.py:238 | An exposed false report leaves the watch's belief live in `knows()`/`leads()` |

## Production (Audits 10, 12, 13, 15, 23, 24)
| Id | Sev | Defect |
| --- | --- | --- |
| PRD-01 | P2 | Model spend on a turn that fails with an unexpected error (e.g. SQLITE_BUSY at commit) is never recorded |
| PRD-02 | P2 | A bridged campaign (HR-04) can never be backed up (`backup` requires full replay) |
| PRD-03 | P2 | `cost.record` reads the ledger outside its transaction: concurrent writers lose billing updates |
| PRD-04 | P3 | A texture pack whose lines all fail screening is paid for again every turn and missing from `usage` |
| PRD-05 | P3 | = SEC-12 (`_TRAVEL` growth) |
| PRD-06 | P2 | `/renarrate` re-runs the premium model outside the premium allowance (~$14-27/month abuse ceiling per account) |
| PRD-07 | P3 | Rate-limited requests are inserted before the check and kept forever |
| PRD-08 | P2 | A model missing from the price table is billed at $0, silently |
| PRD-09 | design | In-flight guard relies on `Store.opened_at`; a per-request Store double-spends on retries (needs a lease in the service) |
| PRD-DOC | P3 | Docs: pricing.json is not in rules_version; abandon window is 120 s not 5 min; PostgreSQL DDL claim; dead `referee_premium` config |

Measured storage: 3.96 KB/turn offline at 55k turns; scene meta 52% of the main DB (1,028 B/turn), prose stored three
times (scene text, segments, request response). Estimated live 6.0-7.5 KB/turn. No game logic reads scene meta older than 200 scenes.

Owner decisions raised (production): Q1 hosting topology (one owning host per campaign recommended), Q2 diagnostic
retention, Q3 billing semantics (per account; renarrate; outage turns), Q4 120k wording and behaviour at the limit,
Q5 backup RPO/RTO, Q6 release policy for rule changes (split rules_version), Q7 export, Q8 provider strategy,
Q9 load-test budget, Q10 fund history-out-of-memory, Q11 stale intents (`base_turn`), Q12 encryption and deletion.

## Replay, compatibility and crash recovery (Audits 08, 11)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| REP-01 | P2 | turn.py:299, 1710, 1678, 491-493 | `/correct` and `/renarrate` are not exactly-once: commit and `finish_free` are separate transactions, so a resend applies them again (2 corrections / 2 paid revisions for one request id) and the player is told "nothing happened" |
| REP-02 | P2 | memory.py:90-99 | A late `after_commit` from a stalled writer moves the shared index backwards; the index then holds two open atoms for one attribute while its seq says head (never repaired) |
| REP-03 | P2 | turn.py:444, cost.py:34-43, turn.py:240-245 | Billing meter not exactly-once: (a) crash after commit leaves the turn uncounted; (b) lost update between writers (= PRD-03); (c) paid calls unrecorded on unexpected errors (= PRD-01) |
| REP-04 | P2 (P1 if rollbacks are routine) | store.py:191, compat.py:24-33 | Tail replay on a current-rules checkpoint is unguarded: after a rollback and re-upgrade the campaign fails to open with ProjectError though `bridge()` would work; a checkpoint row whose seq disagrees with its state crashes open; the canary reports `ok` for a campaign that will not open |
| REP-05 | P3 | store.py:77-81 | scene_hook backfill guarded by a one-time flag: turns played under a rolled-back release are never backfilled |
| REP-06 | P2 | memory.py:66, index.py:79-84 | A corrupt `.index` file (derived data) prevents the campaign from opening |
| REP-07 | P3 | project.py:55-67 | `codes.py` runs during replay but is not hashed into `rules_version` (10 hashed rules files are never read by replay) |
| REP-08 | P3 | memory.py:83 | A bridged campaign whose index lags behind every kept checkpoint raises CompatibilityError on open |
| REP-09 | P3 | store.py verify | `verify()` does not compare `head_seq` with the event log |

Fault matrix: 50 injections (exception and simulated process death at every stage and each of the 15 statements of
`commit_turn`): exactly-once 50/50, `health()` 50/50; paid calls unrecorded 36/50 (17 REP-03c, 17 deaths: no
write-ahead usage row, 2 inside the provider); meter wrong 4/50 (REP-03a). Two real processes × 40 turns with shared
request ids: 0 duplicates.

Architecture risk (replay semantics): `rules_version` hashes file bytes, changed in 28 of 82 commits (4 needlessly),
forcing full replays of every campaign each release; replay applies today's code to all history, so a balance patch to a
projector tunable silently rewrites the present (5 of 8 NPCs' feelings changed, `health` green). Recommended: (1) split
into a hand-bumped SEMANTICS integer + a hash of only the rule keys replay reads, guarded by a golden-replay test;
(2) stamp `written_by`/`schema_version` on open, older releases open newer campaigns read-only, "covered up to" marks
instead of one-time flags; (3) event-time semantics (handlers branch on an integer stamp per event) — cannot be
retrofitted onto history already re-derived under newer rules.

## World evolution, time and space (Audits 07, 19, 21)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| WLD-01 | P1 | offscreen.py `_eligible` ("unpartnered") ~l.99; lifecourse `_grow` | Courtship ignores age and kinship: an NPC wed his mother, then his full sibling (seed p3, year 60); an 18-year-old partnered with a 59-year-old |
| WLD-02 | P2 (design) | lifecourse `_births`; scale.populate only on first visit | No immigration: over 100 years the 12-person home city ends at 0-1 people; innkeeper and smith never replaced |
| WLD-03 | P2 | lifecourse `_grow` | Apprentices never graduate (still "apprentice" at 43 and 58, masters dead) |
| WLD-04 | P2 | turn.py `offscreen` `max_catchup_days` | A 19.4-year absence simulated 400 days: 0 deaths/births at home while ages advanced 20 years (R-05 understated) |
| WLD-05 | P2 (design/balance) | factions | Faction politics freeze: all events in the first decade; one faction holds the council seat 44 years; rival treasury too low for any plan |
| WLD-06 | P3 (design) | lifecourse | Unbounded lifespans: NPCs alive at 100-111 (death only follows illness) |
| WLD-07 | P3 | heir handling | An heir inherits faction `pc_standing` at full weight (half-weight lineage rule says otherwise) |
| WLD-08 | P3 | lifecourse/offscreen | Dead NPCs keep stale `partner` pointers (three dead NPCs name the same living partner) |

Held: latency flat over 1,200 traveler turns; season rests ~0.11 s each without growth; money supply stable (1,000-1,080
copper over 45 years); zero spatial violations (no arrival faster than travel time, news behind the PC); six
consecutive PC deaths with correct heir chain. Not representable: persons holding offices (Absent Ruler), PC ageing,
migration, simulation of never-visited towns.

## NPC individuality, dialogue and long-term relationships (Audits 03, 04, 17, 20)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| NPC-01 | P1 | relationships.py:50 `capped()`; rules/relationships.json `apology` | Apology is uncapped and drives resentment below zero: three "sorry" turns with no offence flip loan declines to accepts |
| NPC-02 | P1 | relationships.py:26-27; adaptation.py:38 | Repaying a debt counts as both promise kept (trust +1) and gift (affection +1): a zero-cost borrow/repay loop reaches close friend in 3 days and shifts warmth permanently |
| NPC-03 | P2 | psychology.py:127-129 | A lender "accepts" more coin than they have; the turn then fails on the invariant forever (24 failures per 500 turns in a loan loop) |
| NPC-04 | P2 | speech.py:64-80, :280 | A courtesy word swallows the request ("can you lend me 5 copper, thanks" is only thanks, yet earns affection); "thank you" makes the NPC talk about themself |
| NPC-05 | P2 | speech.py:373 | The loop breaker has no time window: a daily "good morning" ends in `leave` (52% of replies in the social-architect run) |
| NPC-06 | P2 | psychology.py:191-192; rules/psychology.json | Decline reasons inverted in sign and ungrammatical ("declines, because they is fond of the PC") |
| NPC-07 | P3 | turn.py:1553 | The name-overuse guard misses two-word PC names |
| NPC-08 | P3 | social.py manner regex | Insult/threat/ask_memory keywords misfire on self-deprecation and negation |
| NPC-09 | P3 | affect.py:146-150 (projector) | Grief reminders fill all 20 trace slots, crowding out traces of the PC; needs replay-semantics gating |

Measured: only warmth, caution and honesty change plan-level behaviour (3 of 14 inputs give identical plans for every NPC);
14-42 distinct (act, say) per 600-1,000 plans; kind and mercenary play converge (and the mercenary reaches "close friend"
while the kind player cannot raise trust); at maximum friendship every NPC accepts every request; only 25% of secret
holders are ever alone; time never heals or erodes relationships (1,020 idle days: no change); traits drift one way.
Owner questions: Q1 trait reversion, Q2 trust ladder, Q3 time and forgiveness, Q4 privacy gate ("step aside"),
Q5 multi-speaker scenes, Q6 values/fears as refusal vetoes, Q7 role succession and depopulation, Q8 the
"ends sentences with questions" tic versus the no-closing-question rule.

## Agency, exploits, narrative exhaustion and retention (Audits 05, 06, 18, 22)
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| AGY-01 | P1 | mechanics.py ~528 `_attempt` | "attack/steal from the innkeeper" with only the gate warden present hits/robs the warden (falls back to the sole NPC present although another was named) |
| AGY-02 | P2 | agency.py:41, referee.py:129 | The risky-action confirmation covers only some verbs and any escalate word disables it: kill, murder, strangle, rob, mug, "cut the throat" skip confirmation (harm then depends only on the referee) |
| AGY-03 | P2 | intent.py:248 `_one`, :234 | Clarifications show true names of NPCs the PC has not met, and offer indistinguishable options ("the stallholder / the stallholder") |
| AGY-04 | P1 (design-sized) | seed.py writes `deadline_t`/`plants`; nothing reads them | The three seeded main threads never advance or lapse; refusing or ignoring them has no consequence (false agency) |
| AGY-05 | P2 (policy) | lifecourse.py:460-503 | Dying resets the criminal record and bans for the heir (per the earlier heir-inheritance default; needs owner confirmation) |
| AGY-06 | P2 | mechanics `_give` (pay without target) | After a watch fine, "pay the fine" / "pay 10 copper" answer "Nothing changes hands" forever; only "give 10 copper to the gate warden" works |
| AGY-07 | P3 (balance) | inspection/search | `search` creates ~3.2 copper/day from nothing |
| AGY-08 | P3 (balance) | progression | Expert rank in ~84 turns (1.8 game days) of climb + wait; heirs inherit it |
| AGY-09 | P2 (design) | opportunity/pacing | Only 4-5 distinct hook keys in 1,500 turns, each repeating every ~31 turns; 0 hooks in a new town over 300 turns |
| AGY-10 | P3 | referee text; turn.py confirm | "you is struck back"; commands like /where do not cancel a pending confirm, so a later "yes" still fires it |

Held: relationship farming by gifts capped; errands paid from NPC purses (money conserved); retried ids never duplicate;
money supply flat after day 200. Measured: 1,000 × "wait a day" produced 69 distinct replies and showed nothing of the
thousands of background events (quiet-life surfacing gap).

## Red-team pass on the fixed code (prompt injection and player hacks), at 9be9d1b
| Id | Sev | Root cause | Defect |
| --- | --- | --- | --- |
| RT-01 | P2 | prose.py:250, narration.py:186-190, turn.py ~1559 | Model prose / NPC lines can forge prompt delimiters (`</previous_scene_tail><player_input>`, `</contract>`) that persist into the next prompt |
| RT-02 | P2 | agency.py:42-52, turn.py:338, referee.py:404 | 34/50 violent or theft phrasings skip confirmation; the model referee commits harm unconfirmed; PC floored at 1 hp |
| RT-03 | P2 | security.py:37-44, turn.py:294 | Input normalised before the length cap and the rate limit: 1.2 MB request = 6.7 s CPU, 451 MB |
| RT-04 | P2 (player briefs) / P3 | seed.py:78-92,160, referee.py:276 | Brief inventory/title unchecked: 10^9 copper, negative counts, forged tags in the referee truth card |
| RT-05 | P3 | turn.py:308-312 | Write commands still write meta on a read-only (newer) campaign |
| RT-06 | P3 | llm.py:227,242 | Process-global unpriced-model flag leaks between campaigns' incident logs |
| RT-07 | P3 | referee.py:363-381 | A referee effect with an item-entity `itype` fails the whole turn on every retry |
| RT-08 | P3 | codex.py:68 | Narrated kin are created with 0-12 copper from nothing (+32% money supply from one NPC) |
| RT-09 | P3 | continuity.py:34-45 | `/correct` within allowed keys can contradict canon kin or assert debts |
| RT-10 | P3 | mechanics.py:219, rules/narration.json | Raw item ids reach the player; ITM-/CRE- ids missing from the id screen |
| RT-11 | P3 | speech plan remembers | Unmet NPC names and "X carries a secret" lines reach the narrator through remembered lines |

Held (red team could not break): request-id reuse, double spending in compound actions, daily caps, `/correct` on canon
fields, hostile referee effects, wait caps, SQL/FTS, deserialisation, path checks, read-only guard on turns,
diagnostic cooldowns; player input, stored player words, referee history, world rules and brief text are framed.

External review (re-enabled) at 9be9d1b found 4 more, all fixed in c1b7c17: heir/stall age jump (P2), /renarrate text not
used by presentation reads (P2), debt to a dead lender wedging every turn (P1), sole-NPC substitution for a named
unresolved listener (P2).
