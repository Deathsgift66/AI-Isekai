# 37 Inspect (DS-20)

Phase 37 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `inspection.py`, `turn.py` (`/inspect`, alias `/x`) · Tests: `test_p37_inspect.py` (6)

## 1. Executive assessment

Players of a words-only game constantly need "what is here, and what can I do?". Asking the model invites invention: wares that are not sold, doors that are not there, clues that do not exist. `/inspect` answers from the same code the turn engine uses, so everything it lists is real and possible. It filters through what the character knows, so it never spoils. It is free: no turn and no model call.

## 2. What it shows

| Target | Shows |
| --- | --- |
| Here (`/inspect`) | Open or shut now and access (phase 20); who is here, by name or role as the PC knows them; each seller's wares in stock with asking prices (phase 19); whether the place is worth searching; your room if it is here (phase 36); what your injuries make harder (phase 32); the nearby sites and roads with walking hours |
| Another place | Last visit, walking time from here, and only what the Codex knows; never its present contents |
| A thing (`/inspect keepsake`, `/inspect bread`) | What it is (keepsakes "from the life you left", with the moves you made); how many you carry, its weight and your load; whether it is in your stash; what you can do now (give it to someone here, put it away at home, buy more from a seller here) |
| A person | Their Codex entry (phase 31) plus what their role makes possible now (buy, rent a room, tend a wound if you are hurt, teach, ask if they need anything) |
| A faction or story | Its Codex entry |

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Invented options | Every option is computed from the rules that will judge it: role tables, stock, hours, access, home, conditions |
| Spoilers | A search spot says only "worth searching"; clues and truths are never read; distant places show the PC's knowledge, not the present |
| Turn cost | It is a free command, like `/codex`, `/home` and `/chronicle` |
| Name shadowing | The module is named `inspection.py` so it cannot shadow Python's standard `inspect` |

## 4. Decisions

1. **Options are invitations, not buttons.** `/inspect` says "ask them to teach you", and the player still has to do it in play, where the decision (phase 14) can still say no.
2. **Read the present only where the PC is.** Anywhere else is memory, from the Codex.

## 9. Integration

Phases 19, 20, 31, 32, 34 (spoiler safety), 36, and 14 (the decisions behind each option).

## 15. Testing

- Inspecting here shows hours, people, wares and roads, and is free.
- It never reveals a hidden clue at the crime scene.
- Keepsake and goods views list real options; unknown names are refused.
- A person view offers what the role allows.
- Injuries show what they make harder.
- A distant place shows travel time, not its present.

## 16-20. Status

Item views cover goods and keepsakes; fixtures (doors, chests, signs) arrive when places gain authored features. Implemented and tested offline. Adopt.
