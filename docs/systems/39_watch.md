# 39 Town Watch and Justice (38C)

Phase 39 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `watch.py`, `turn.py` (`Game.justice`), `speech.py` (answers and reports), `mechanics.py` (giving pays a fine), `referee.py` (the `flee` family), `consistency.py` (banishment at the gate), `autonomy.py` (no routine in the cells), `project.py` (`sentence` kind) · Rules: `rules/watch.json` · Tests: `test_p39_watch.py` (16)

## 1. Executive assessment

The watch is a group of people, not a stat. It knows only what someone saw, said or let slip. A crime nobody saw opens no case. A single report opens one, and corroboration earns a warrant. A watch member who meets a suspect with a warrant acts on it. The same machinery arrests NPC thieves, so the world has justice whether or not the player is involved. The player can pay, argue, bribe, refuse or run. Each choice is settled by rules and dice, and the player is never forced to pay. The player can also report crimes, truthfully or falsely. A false report can frame someone, and it can be found out.

## 2. Ideal player experience

- You smash a stall in a temper while two porters watch. That evening the gate warden stops you: "That'll be ten copper for the stall." You pay, and the matter is closed. The town remembers that you paid.
- You do it again. This time the fine is twenty. You refuse, and you spend the night in the cells, but your purse is untouched.
- A third offence ends with you escorted down the road. The gate says you are banished for thirty days.
- You saw the stallholder's boy pocket a ring, so you tell the warden. Two days later the boy is in the cells and the case is closed.
- You tell the warden your rival stole from the market, though they didn't. The watch opens a case against them. A few days later the lie comes out: their case is dropped, the town hears you lied, and the warden wants a word.

## 3. How the watch learns

| Source | Weight | How it reaches the watch |
| --- | --- | --- |
| A watch member saw it | 1.0 | `learn` (witnessed) |
| A report (victim, witness, or the PC) | 0.8 | `tell` to a watch member; NPCs report with probability `report_base` plus personality traits (honest people report, cautious people less so) |
| A second eyewitness | 0.8 | Their own statement: a `testimony` claim (`of` the original), learned by the watch |
| Mystery clues the watch collected | Mystery weights | Investigation starts the day after the victim reports, at most one lead per day |
| Town talk | 0.25 | Talk about the crime in the watch's settlement (phase 19) |

Evidence from reports later exposed as false counts for nothing. A case opens at evidence above 0 and a warrant is issued at 1.0. One report is a case; two independent eyewitnesses, or a member who saw it, are a warrant.

## 4. The ladder

The `record` is the number of closed cases against the PC (fined, jailed, banished, warned).

| Situation | Demand |
| --- | --- |
| No record, minor case (severity 1) | A warning, which closes the case |
| Otherwise | Fine = base × (1 + record) |
| Record ≥ `banish_at_record` − 1 | Fine, and refusal means banishment |

## 5. The player's answers (speech to the confronting member)

- **Pay:** "I'll pay", or giving the coin. Copper moves to the watchman and the case closes as fined. If the PC cannot afford the fine, it counts as a refusal.
- **Argue:** "I'm innocent", "no proof". The chance is `argue_base` − 0.2 × evidence + 0.1 × Persuade rank. Success drops the charge.
- **Bribe:** this works only on a watchman with honesty ≤ −1 and costs half the fine, paid privately. An honest watchman refuses and doubles the fine.
- **Refuse:** the PC is carried to the watch house (gate or a member's home) for a night (480 minutes), and the case closes as jailed. On a banishment demand, the PC is then escorted to the nearest town and barred from this one until the stated day. The purse is never touched.
- **Flee:** the `flee` referee family (Athletics, hard). On success the PC gets clear (moved to a site with no watch member), the case returns to warrant marked `fled`, and a "fled" deed spreads (−1). On failure the PC goes to the cells.

## 6. NPCs

An NPC suspect with a warrant is carried to the watch house and jailed for `npc_jail_days`. Autonomy gives them no routine until released. An open mystery naming them closes as `solved_by_watch`, and the arrest becomes public news. The PC's own losses are left for the PC to pursue.

Townsfolk who break a town's laws (a curfew, banned goods; owner decision D6) are dealt with off-screen on the same ladder: a case opened and closed at once (`law` names the law), a warning, a fine paid to the watch, the cells. Detection, exemptions and rates are in `rules/watch.json` `npc_law`; see 43_factions.md section 5.

## 7. Reports and framing

Telling a watch member "I want to report X, I saw them steal" works as follows:
- **The PC holds a crime claim matching that person and deed:** that claim is passed on (`tell`).
- **The PC does not:** a `report` claim is created with `by` set to the PC, and its truth is set by the world's record (true only if a real crime of that kind by that person exists).

The PC can name only people present, met or heard of. A false report is real evidence, so the framed person gets a case.

Each day a false report has a `frame_detect_daily` chance to come out. When it does:
- an exposure claim (`exposes`) spreads with a "false report" deed (−2);
- the report stops counting;
- the framed person's case is dropped if the remaining evidence is below a warrant, and they are released from the cells;
- the reporter gets a `false_report` case at warrant.

Reporting is the player's consent to the `tell` (agency, phase 21). Quoted speech never triggers the risky-action confirmation.

## 9. Integration

Knowledge layers (12), speech plans (2), referee (3), autonomy (16), world talk (19), consistency and entry (20), agency (21), consequences and reputation (22), progression (Persuade, 23), mysteries (34).

## 12. Data

- **Case:** a thread with kind `case`, `suspect`, `deed`, `severity`, `town`, a stage (open → warrant → confronted → warned/fined/jailed/banished/dropped/bribed) and a `demand` {step, fine, by, fled?}.
- **`sentence` event:** must close a real case about that entity. Banishment must set `banned.<town>` to a future `until`.
- **New claim fields:** `by`, `exposes`, `of`.

## 15. Testing

- An unseen crime opens no case.
- One report opens a case; two eyewitnesses bring a warrant.
- Confrontation and payment, by speech or by giving coin.
- An unaffordable fine counts as refusal: the cells, with time passing, and the purse untouched.
- Arguing weighed both ways; bribing a crooked versus an honest watchman.
- Fleeing on success and on failure.
- A repeat offender is banished and kept out until the day it ends.
- A warning for a first minor case.
- An NPC arrest that holds them in the cells.
- A true report passed on.
- A false report frames, is exposed, the charge is dropped, the reporter is charged once, and the report never re-fires.
- `sentence` refuses non-cases.
- Replay is identical throughout.

## 16-20. Risks, roadmap, status

- Detection of answers and reports is lexical, as with accusations (34).
- One watch per settlement, found by role.
- Offices, laws and faction influence over the watch arrive with phase 43.

Acceptance: in playtests, no player reports being punished for something nobody could have known, and refusing never costs the purse. Implemented and tested offline. Adopt.

## Causal S1 (2026-11-20)
- Reports are made in person (`watch.report_to`): to a member standing with the reporter at once, otherwise after `report_delay_minutes` (the walk to the watch house) while the reporter is in the watch's town; nothing reaches it from another town.
- Evidence counts only what identifies the suspect (`watch.identifies`): the member saw it, an eyewitness or someone who knows the suspect told them, or the member knows the suspect. Town talk counts once the watch knows the suspect or already holds such an account.
- Investigation suspects whom the clues held by the watch point at; the mystery's hidden truth is never read to choose suspects.

## S1 fixes and S2 (2026-11-20)
- A holder reports a claim once, to whichever member (`watch.reports_made`); a report goes to the watch of the town where the holder learned it.
- Victims and witnesses also report what happened when they cannot say who did it. A reported crime with no name opens a case with no suspect, one per deed and town (`watch.unknown_cases`). On a clock fixed when it opened (rules/watch.json `unknown_case`): a patrol (on-duty members notice street offences off-screen), then a bounty announced as public talk, in effect two days later (those who know who did it come forward more readily). Only evidence names a suspect; the case then converts to an ordinary case.
