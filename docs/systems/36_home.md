# 36 Home and Keepsakes (DS-11)

Phase 36 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `home.py`, `project.py` (`tenancy`, `keepsake` kinds), `psychology.py` (`rent` decision), `intent.py` and `mechanics.py` (`store`, `retrieve`), `turn.py` (`home_life`, `/home`, keepsake at creation), `mystery.py` (`burglary`, recovery on solving), `speech.py` (noticing keepsakes) · Rules: `rules/home.json` · Tests: `test_p36_home.py` (6)

## 1. Executive assessment

Attachment needs things that are *yours*: a place to come back to and objects that carry your story. In an isekai, the most precious object is the one that came with you from the old world. This phase gives every PC a keepsake from the life they left, lets them rent a room with a stash, and makes both part of the simulation:
- Rent is paid through the economy and falls due.
- An empty room can be burgled.
- A burglary is a solvable case that brings the thing back.
- People notice the keepsake and ask about it.

## 2. Ideal player experience

Ren still carries a cracked phone that will not wake. They take a room at The Broken Goat for 7 copper a week and leave the phone in the stash while they travel. On their return the room has been turned over and the phone is gone. The innkeeper saw the widow's son on the stairs that day, and a stallholder says he lost a bet and needed coin fast. Ren confronts the innkeeper with it, the case is solved, and the phone comes back. Had Ren skipped the rent, the innkeeper would have told the town.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Items conjured into the pack | The `keepsake` kind admits only an existing keepsake item owned by that PC, once (inventory from none to 1) |
| A tenancy that says one thing and stores another | The `tenancy` kind requires a real place, a real NPC landlord, the PC, and a change identical to the payload |
| Rent as a "gift" building affection | The payment carries `for: rent` (phase 31 review fix) |
| Using the stash from anywhere | Store and retrieve work only when the PC is in their rented room |
| Free lodging forever | Rent is due after 7 days; after 2 days' grace the tenancy lapses, and a "default" deed becomes the landlord's talk |
| Unfair loss | Burglary only while the PC is away; 1% a day, 12% if the rent has lapsed; the thief is fixed (the least honest local), with a witness and a motive held by people; solving returns the item |
| Players never noticing the loss | The PC learns of it on returning to the room (witnessed); the landlord shares it as news |

## 4. Decisions

1. **Lodging, not ownership, first.** Buying a house needs a property market; renting at an inn uses the existing landlord, economy and decisions. Ownership is the next step.
2. **The stash is a real container entity** (`stash_of` the PC) moved with ordinary `transfer` events, so theft, conservation and replay need nothing new.
3. **Burglary reuses the mystery engine.** Same rules of evidence (witness 1.0, motive 0.5, solved at 1.5), plus a return transfer when the case is solved.
4. **Keepsakes are chosen from the brief's spirit** (objects from the old world), seeded per campaign; whether players can gain new keepsakes (gifts from friends) is the natural extension.

## 5-8. Commands and data

- `/home`: the room, paid-until day and stash contents.
- "rent a room for the week" (to an innkeeper).
- "put my keepsake away in my room" and "take my keepsake out of my stash".

PC `home = {loc, landlord, status rented|lapsed, paid_until, rent}`. A stash item entity has its own `inventory`. A keepsake item entity has `owner` and `keepsake: true`.

## 9. Integration

Economy and decisions (14, 19), consequences talk (22), mysteries (34), the Codex (cases appear as stories), chronicle (33), agency (21; storing is the player's own act), security (30; free command).

## 15. Testing

- Every PC starts with a keepsake, and the projector refuses anything else entering that way.
- Renting pays rent (not a gift), records the tenancy and makes a stash; a stallholder will not let rooms.
- Store and retrieve work only at home and replay identically.
- Unpaid rent lapses and the landlord talks.
- A burgled keepsake is held by the fixed thief, found missing on return, and comes back when the case is solved.
- People notice a keepsake once.

## 16-20. Risks, status

Burglary rates are authored. Only one stolen item is taken per break-in, and one open burglary at a time. Implemented and tested offline. Adopt.
