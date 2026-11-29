# F. Dialogue and conversational intelligence

Sources: CNV audit (Audits 15-18, Scenario B), HUM and CRED findings on classification, fixes R6A, R6B, R6C, INT, RF1, RF2, RF1b, REVIEW6 metrics, sealed held-out aggregates. Evidence layer A. The speech plan (act, say, mood, recent, voice card) is code and fully testable offline; the line a model writes from it is layer B and **unmeasured**.

## 1. Verdict by topic

| Topic | Baseline `12960bb` | Final `65b6023` |
| --- | --- | --- |
| Pragmatics (what a line is doing) | 39 of 48 test lines got a filler act; 4 confident wrong readings | 0 confident wrong readings on the 48; 37 of 48 neutral. Hints, sarcasm and jokes are still not read: neutral is safe, not understood |
| Threats | Explicit 6/12, veiled 0/12; fresh 1/10 at review | Clause structure: who does what to whom, ultimatums, veiled readings. Review probes 9/10; sealed recall 0.29 at precision 0.87 |
| Insults | A guess stored as fact: "My brother is a coward" became a canon insult and a true rumour | Grammatical target required; low readings stored as statements. Sealed recall 0.25, FP rate 0.02 |
| Memory questions | Literal word overlap; dont_know beside the answering memory | Event identity, roles and classes. Sealed: 3/20 strict, 7/20 lenient, false premises 0/20 |
| Conversation memory | 4 exchanges | Time-and-place window; cap 64 lines |
| Loops and repeats | Over-fired on different questions about one person; under-fired on true repeats | Keyed by entity and question kind; true repeats still end the talk |
| Arguments and repair | No arc; "no, I meant X" ignored | Heat (rebuke, warn, leave), apology replies, repair moves |
| Natural endings | Only the loop breaker could end a talk | Patience per sitting with a stated reason; a scene may end on the speaker's last words |
| Belief versus canon | NPC answered "where is X" from canon, not belief; no revision when the "dead" man walked in | Belief first; a sighting retires a false death or departure belief the same turn |
| Multi-person | One listener per line; unaddressed NPCs never speak | Unchanged (FUTURE). Minimal foundations recorded (section 6) |

## 2. Interpretation of free player language

This is where Round 6 learned the most. Each row: precision / recall / false-positive rate on sealed text written by an independent agent.

| Check | Base `12960bb` | After batches `87eeaad` | Final `65b6023` | Implementers' own splits |
| --- | --- | --- | --- | --- |
| Threats (120: 40 explicit, 30 veiled, 50 benign) | 0.40 / 0.03 / 0.06 | 0.86 / 0.17 / 0.04 | 0.87 / 0.29 / 0.06 | 8/10 (RF2 final split) |
| Insults (82 scored) | 0.35 / 0.25 / 0.45 | 0.86 / 0.30 / 0.05 | 0.91 / 0.25 / 0.02 | 4/5 |
| Real shared events recognised, strict (20) | 7/20 | 11/20 | 3/20 (7/20 lenient) | 30/30, 15/15, 9/10 |
| False premises accepted (20) | 1/20 | 4/20 | 0/20 | 20/20, 10/10, 10/10 rejected |

Final breakdown of the 20 real-event questions: 3 "remembers", 4 "recalls what the PC said", 5 small talk (not recognised as a memory question), 5 "does not remember", 3 other.

Reading: every rule set looked strong on its author's examples and weak on sealed text. Precision is high, so NPCs rarely react to something never said; they often fail to react to something that was. RF1 tightened the memory premise and lost recognition (11/20 → 3/20); RF1b's classes recovered dev scores but not sealed strict recognition. The recommended next step is not more rules but the "model interprets, code verifies" experiment (K, section 6).

## 3. Findings and status

| ID | Class | Problem | Status |
| --- | --- | --- | --- |
| CNV-01 | P1 | Pragmatics: 39 of 48 lines got filler; hints told "hears little" | Partly: confident wrong readings removed (R6C). Understanding not built |
| CNV-02 | P1 | Threats missed | RF2 structural reading; sealed recall 0.29 |
| CNV-03 | P2 | One word picks the topic ("the gate warden" → North Gate) | R6C, RF1 (RV6-24) |
| CNV-04 | P1 | Misread insult written into canon and spread as rumour | R6C, RF2: no low-confidence reading is stored |
| CNV-05 | P2 | Unquoted statements become attempts: "You nice weather we're having." | Open. Re-run at `65b6023` for this report: 8 of 12 unquoted remarks still route to an attempt. One now meets R6E's rest acts: "I don't suppose you could spare a bite to eat." resolves as the PC eating a meal bought for 2 copper. Not filed by any audit; observed here, layer A, one repro |
| CNV-06 | DESIGN | Nothing may be asked back; ambiguity always resolved | Open (decision) |
| CNV-07 | P2 | Repair moves not read | R6B |
| CNV-08 | P1 | Conversation memory of 4 exchanges | R6A, RF1 (cap 64) |
| CNV-09 | P1 | Loop breaker over- and under-fires | R6A, RF1 (RV6-15) |
| CNV-10 | P2 | One referent, gender-blind | R6A |
| CNV-11 | P2 | Arguments have no arc | R6B (heat resets on thanks: noted by the review) |
| CNV-12 | DESIGN | Minds change by trust number only | Open (decision) |
| CNV-13 | P2 | Secrets unreachable by natural probing | R6C; RF1b earned trust on every reveal path |
| CNV-14, 15, 16 | P3 | Keepsake override on any statement; undated `recent`; unrelated line offered as memory | 15 fixed (R6A, R6E); 16 addressed in part by RF1's pool exclusions (RV6-03), not re-verified with its repro; 14 open |
| CNV-17 | DESIGN | Farewell is a response, not a state; no NPC will to end | Patience gives NPCs a reason to end (R6B); farewell state open |
| CNV-18 | FUTURE | Multi-person dynamics | Not built |
| CNV-19 | P3 | Two definitions of "public" | R6E aligned privacy with footfall; not re-verified as a single definition |
| CNV-20 | P2 | Witnesses do not react | Open |
| CNV-21 | EVIDENCE GAP | Identity versus state in prose | Unmeasured (B) |
| CNV-22 | DESIGN | No fatigue, formality or rank of the PC | Open (S07 BLOCKED on fatigue) |
| CNV-23 | P3 | Emotion shrinks every speaker to the same length | Open |
| CNV-24 | P1 | Speaks from canon, not belief | R6A; RV6-10 ordering fixed in RF1 |
| CNV-25 | P1 | No belief revision on sight | R6A; RV6-10, RV6-11 fixed in RF1, RF2 |
| CNV-26 | P2 | No surface for recognition (shock, relief) | Open |

## 4. Conversation as a process: measured (REVIEW6 metrics, scripted narrator)

Three conversations of 30 exchanges (93 turns), same inputs at both trees:

| Metric | Base `12960bb` | `87eeaad` |
| --- | --- | --- |
| dont_know rate | 42.2% | 6.7% |
| leave acts | 0 | 30 (patience 27, repeat 3) |
| refuse | 0 | 2 |
| word target distinct values | 7 | 11 |
| word target modal share | 54% | 47% |

At RF1 the same script gave 41 leave acts, all for patience, none for repeat: patience now sees the whole sitting, and the script keeps asking after the NPC has ended the talk, so most are "has already ended this" replies. The first ending is the calibrated quantity: stallholder at line 7, widow at line 12, innkeeper at line 20.

## 5. Scenario B: the disputed death

Built through real events: a false death claim, rumours to the innkeeper and the scribe, a conversation, then the "dead" man walks in.
- Holds (A): canon truth is never altered by a rumour; beliefs are separate rows with source and confidence; the PC receives the rumour as told, not as fact.
- Fixed: the NPC now answers from its belief ("so they have heard"); a sighting retires the false belief in the same turn, including when the person arrives during the world step (RV6-10); a true departure is not retired by a visit (RV6-11).
- Open: no recognition cue in the plan (CNV-26), so shock and relief are left to the model; the PC who never met him gets no revision (as designed).

## 6. Multi-person dynamics (Audit 17: foundations only)

What exists: every NPC at a place perceives local and public events; secrets are withheld with others listening; "Who are you speaking to?" when several are present.
What does not: more than one listener per line; overhearing by distance or volume (the `overheard` route is never emitted); bystander reactions; an unaddressed NPC speaking; companions.

Minimal foundations that would avoid later rework (recorded, not built):
1. Optional `audience` and `volume` on `utterance`, keeping `listener` as the addressee.
2. `learn` with route `overheard` for non-addressees, only when the line carries claims.
3. A bystander reaction hook in the plan (default silent).
4. `record_speech` accepting a speaker other than the PC for NPC-to-NPC lines.

Items 1 and 2 touch `project.py` and `perception.py` and need a SEMANTICS gate. Any new reveal path must go through the same secret gate as RF1b's (RV6-21 shows the class).

## 7. Unmeasured

- Whether a model reads sarcasm and hints better from the raw player words than the plan does (a plan ablation on the 48 pragmatics lines would show it).
- Whether `recent`, `want` and `subtext` produce dialogue that develops over 30 exchanges.
- Whether patience endings read as a tired person or as a timer.
