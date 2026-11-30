# SPEC: Combat (phase 44), design only

Status: design, not built. Date 2026-11-05. Implements owner decision **D4** and the combat directive in `r7/DECISIONS.md`; links to **D1** (estate), **D6** (law), **D8** (intent classification), **D9** (trust). Baseline audited in `w7/CBT_findings.md` (one 2d6 roll, three canned bands, NPC hp floor 1, PC dead in 24/24 seeds). Nothing here is implemented; all numbers are design estimates from the sketch simulator `r7/combat_sketch/sim.py` until replaced by `benchmarks/combat_sim.py` on the real module and by playtest telemetry.

## 0. Core choices (one paragraph each)

1. **One new module, `runtime/combat.py`, pure functions only.** It owns an *encounter*: a multi-turn state machine whose rows live in a projector side table (`state["encounters"]`), like `schedule` and `covert`. Exchanges are resolved in code (0 model calls); the narrator renders beats.
2. **The same math for every combatant.** A combatant is a `Profile` (ranks, gear, hp, conditions, traits) built by one function for PC and NPC alike. PC ranks come from practice points (`progression.rank_of`); NPC ranks come from `rules/combat.json` `role_ranks` (seeded campaigns do not change). The only asymmetry is the one the agency rules require: code decides an NPC's will (morale, tactics); the player decides the PC's.
3. **Six transparent stats**, all derived: ATK, DEF, DMG, SOAK, INI, and MOR (morale, NPCs only). Each is a sum of named terms that the exchange event records, so `/inspect`, the narrator and tests see the same numbers.
4. **Existing events stay the carriers of harm.** Hit points still change only through `damage`; injuries still come from `conditions.from_damage`; death is still `status_change` + `life`; flight is still `move`; robbery is still `transfer`. Two new kinds are added: `combat` (the encounter and its steps) and `gear` (equip, issue, break, repair).
5. **0 hp means down, not dead.** Death needs one of two explicit routes: a *finish* on a downed person, or a *dying* clock that runs out untended. For the PC, both routes need a confirmed encounter whose prompt disclosed lethal risk, and mortality `standard`.
6. **Morale ends most fights.** NPCs check morale at fixed triggers and yield or flee. In the sketch, 70-88% of fights the PC wins against townsfolk end by morale, not by a body on the floor. This is how D4's "surrender, flee" happens without many deaths.
7. **One confirmation per encounter, plus escalations.** Each exchange inside an engaged encounter needs no "yes". Opening, turning lethal, finishing, striking a yielded foe and attacking the watch each need one.

## 1. Combat state machine

```
            (PC fight, confirmed)      (NPC opens: watch, robber, vengeance)
                     \                      /
                      v                    v
   idle --------> OPEN (create ENC row, sides, intents, terrain, lethal_ok)
                      |
                      v
          +------> EXCHANGE r (both sides act, INI order) ----+
          |           |                                        |
          |   morale checks, down/dying, flee, yield,          |
          |   help arrives, joins                              |
          |           v                                        |
          +-- no end condition                end condition ---+
                                                     v
                                     CLOSE (outcome) -> aftermath (wake, dying clock, watch, estate)
```

**Encounter row** (side table, written only by `_h_combat` from payloads):

```
ENC-000012: {id, loc, opened_t, round, status: open|closed, opener, cause: confirm|ambush|watch|help,
             sides: {a: [ids], b: [ids]}, intent: {id: subdue|drive_off|rob|kill|defend_self|defend_kin},
             range: {"<id>|<id>": apart|close|grappled}, flags: {id: [prone, high_ground, in_cover, disarmed, surprised]},
             out: {id: yielded|fled|down|dead|left}, lethal_ok: bool, terrain: [tags], used: {id: [ability ids]},
             outcome: null | victory_a | victory_b | yielded | fled | separated | interrupted | watch_stopped}
```

Closed rows are compacted to `{status, outcome, opened_t, closed_t, sides}` on close, so the table stays small.

**Start.**
- *PC aggressor:* a `fight` action (lexical gate `agency.risky_family`, or the interpretation's authorised verb) asks for confirmation (section 10). On "yes" the turn emits `combat:open` with `cause: confirm`, then the first exchange in the same turn.
- *NPC aggressor:* `combat.open(...)` is called by a world step: the watch when the PC resists custody or attacks a member (`turn.justice`), a robber or vengeance agenda (offscreen/opportunity, stage 4 hook), or a bystander joining. The turn stops on a *stand-off beat* ("Tam raises his cudgel: fight, flee, yield or talk?"). No exchange is rolled until the player answers, unless the attacker ambushed. Ambush means the attacker succeeded at stealth against the PC's notice; it gives one *surprise* exchange in which the PC defends at DEF −2 and does not act.
- A target's intent at open comes from rules, never from the model (section 5).

**Exchange.** One player turn is one exchange (1 game minute). The PC's chosen manoeuvre plus every NPC's tactic (section 5) resolve in INI order (section 2.5). Talking is free alongside any manoeuvre. After the actions resolve: morale triggers, down/dying, help arrival, and end check.

**End conditions** (checked after each exchange, first match wins):

| Outcome | When |
|---|---|
| `victory_a` / `victory_b` | every combatant on one side is down, dead, yielded, fled or left |
| `yielded` | the last standing foe yields and the other side accepts (PC: by not striking; NPC: rule in section 5) |
| `fled` | the PC gets clear (successful flee) or the last foe does |
| `separated` | `max_exchanges` (12) reached, or both sides choose defend/disengage twice running (the fight peters out) |
| `watch_stopped` | a watch member arrives and orders a halt: all combatants are subject to the watch (D6) |
| `interrupted` | the PC leaves by a non-combat verb after a disengage, a season rest is refused, or the PC dies (the heir inherits no encounter) |

**Interruption.** While an encounter is open:
- `/` commands are free and do not advance it.
- A non-combat action ("I look around", "I wait") counts as an exchange in which the PC neither strikes nor defends (DEF unmodified, no action). The stand-off beat says so before it happens.
- `move` to another place is refused unless the PC is `apart` from every foe (after a disengage or a flee). A refused move costs nothing and returns a clarify. Season rest and travel are refused outright.
- An open encounter older than its last exchange by more than 10 game minutes is closed `separated` by the next turn's combat step, so no row can leak.

**Escape.**
- *Disengage* (close → apart): every foe at close range gets a free strike at −2 (no strike with Footwork).
- *Flee* reuses the existing `flee` family. It is an athletics contest: 2d6 + r(athletics) + terrain against 7 + the best pursuer's r(athletics). From `apart` it gets +2.
- Success emits the existing `move` (same settlement, `CON.entry` rules) and closes the encounter `fled`.
- Partial: the PC gets away, but pursuers with intent `kill` or `subdue` stay "after you" (the row stays open for 10 minutes, and a pursuer may follow with one `move`).
- Failure: the PC stays at close, and each foe gets a strike.
- Fleeing from the watch keeps today's warrant path (`turn.justice`).

## 2. Resolution math

### 2.1 Ranks

`r(skill)` is in 0..4.
- PC: `progression.rank_of`.
- NPC: `entity.skills` when present (future), else `combat.json.role_ranks[role]`, else 0.

Excerpt of `role_ranks`:

| role | fight | athletics | notice | other |
|---|---|---|---|---|
| watch captain | 3 | 1 | 2 | persuade 2 |
| watchman, gate warden | 2 | 1 | 2 | |
| night watchman | 1 | 1 | 2 | |
| smith | 1 | 0 | 0 | labor 3, endure 2 |
| porter, drover | 1 | 1 | 0 | labor 2, endure 2 |
| fence | 1 | 1 | 1 | sleight 2, stealth 2 |
| ferryman | 0 | 2 | 0 | endure 1 |
| healer, herbalist, midwife | 0 | 0 | 1 | lore 2 |
| anyone else | 0 | 0 | 0 | |

Combat uses the rank itself (0..4), not `progression.json.rank_mod`. This sidesteps CBT-08 (two ranks with identical modifiers) without touching a hashed rules file.

### 2.2 Stats

| Stat | Formula | Clamp |
|---|---|---|
| ATK | r(fight) + weapon.acc + ability + terrain + position + flank (+1 per extra attacker on the same target, max +2) + cond(fight) + shock | situational part ±3 |
| DEF | max(r(fight), r(athletics) − armour.enc) + shield + stance (defend +2, defend in cover +3) + terrain + cond(fight or athletics, whichever DEF used) + shock − surprised 2 − prone 2 | situational part ±3 |
| DMG | by band: graze 1; hit = weapon.dmg (+1 Heavy blow); telling = weapon.dmg + 2; −1 if the weapon is worn | ≥ 0 |
| SOAK | armour.soak (−1 if worn) | 0..2 |
| INI | r(notice) + weapon.speed + terrain (dark −1) (+1 Read the fight) | |
| MOR | section 5 | |

- `cond(skill)` is today's `conditions.skill_mod` (−2..0, worst single condition, audited by atom code).
- `shock` is −1 when the active wound amounts sum to at least half of `conditions.hp_cap`. This adds a "battered" penalty to CBT-11's worst-single rule.
- Seeded NPCs have no `hp_max`; every use of a maximum goes through `conditions.hp_cap` (CBT-02).

### 2.3 Exchange roll

```
total = 2d6 + ATK(attacker) − DEF(defender)
band:  total ≤ 6 miss | 7-8 graze | 9-10 hit | ≥ 11 telling
final damage = max(0, DMG(band) − SOAK(defender))
```

- Dice: `sha256(f"{seed}:combat:{enc}:{round}:{actor}")`, the same construction as `referee.roll`, so a retried turn rolls identically. The dice and the seed hash are stored in the exchange payload.
- A final damage of 0 against armour gives the "turned by the armour" beat. It never says "the blow lands" (CBT-05 by construction).

Band probabilities by net = ATK − DEF (exact, 36 outcomes):

| net | miss | graze | hit | telling |
|---|---|---|---|---|
| −4 | 92% | 8% | 0% | 0% |
| −3 | 83% | 14% | 3% | 0% |
| −2 | 72% | 19% | 8% | 0% |
| −1 | 58% | 25% | 14% | 3% |
| +0 | 42% | 31% | 19% | 8% |
| +1 | 28% | 31% | 25% | 17% |
| +2 | 17% | 25% | 31% | 28% |
| +3 | 8% | 19% | 31% | 42% |
| +4 | 3% | 14% | 25% | 58% |
| +5 | 0% | 8% | 19% | 72% |

Expected final damage per exchange:

| weapon (dmg) | net 0, soak 0 | net 0, soak 1 | net +2, soak 0 | net +2, soak 1 | net +2, soak 2 |
|---|---|---|---|---|---|
| fists (1) | 0.75 | 0.17 | 1.39 | 0.56 | 0.28 |
| cudgel, knife, staff (2) | 1.03 | 0.44 | 1.97 | 1.14 | 0.56 |
| hatchet, sword, spear (3) | 1.31 | 0.72 | 2.56 | 1.72 | 1.14 |

Armour matters (soak 1 removes every graze). Skill matters (net +2 roughly doubles harm). Hit points are unchanged canon (PC 10, NPC 5..10), so a fight between equals lasts long enough to choose in, while morale usually ends it first.

### 2.4 Down, dying, death

- **Down.** A combatant whose hp reaches 0 is *down*: `down = {since, until, dying_until}`, out of the fight. `until = since + down_minutes`: 20 by fists or a cudgel, 60 otherwise. A down person wakes at `until` if not dying.
- **Dying.** The blow that downs someone makes them *dying* only when all of these hold:
  - the weapon is `lethal` (knife, hatchet, sword, spear, thrown knife; never fists, cudgel, staff or improvised);
  - (attacker intent `kill` and band ≥ hit) or (band `telling` and excess ≥ 2), where excess = final damage − hp before;
  - if the victim is the PC, the encounter's `lethal_ok` is true.

  Dying sets `dying_until = since + bleed_minutes` (60). Tending stops it. If no one tends it in time, the person dies.
- **Finish.** A deliberate kill of a downed person. It needs a confirmation from the PC (section 10). An NPC finishes only with intent `kill`, and a PC victim is finished only when `lethal_ok` is true. A finish is automatic and leads to death.
- **Excess.** Damage beyond hp is not stored (the hp floor stays 0, `mechanics.json.hp_floor`). The excess is recorded in the exchange payload for the dying rule.

### 2.5 Initiative and positioning

- **Initiative.** Actions in an exchange resolve in descending INI. Ties resolve simultaneously: both blows land even if each downs the other. A combatant who is downed, disarmed or yielded before acting loses the action; disarmed means they strike with fists.
- **Range** per pair: `apart` | `close` | `grappled`. An attack opens at `close`; an attack from hiding or across a room opens at `apart`.
  - `close`: from apart, costs the exchange. A foe with a long weapon gets a *stop-hit* (a free strike first), except where the terrain is `cramped`.
  - `disengage`: close → apart.
  - `grapple`: athletics vs DEF. On success the pair is grappled: long weapons −2 ATK, knife +1, fists unchanged; both sides −1 DEF.
  - `shove`: athletics vs DEF. A hit or better sets the target `prone` (DEF −2, must spend an action to rise). A telling shove on `poor_footing` or `water` terrain causes a fall (1 damage) or puts the target in the water (out of the fight).
- **Flags.**
  - `high_ground`: needs a stairs, ladder, loft or roof fixture and a standard athletics check. +1 ATK against those below, and −1 to their ATK.
  - `in_cover`: from defend where there is `cover`.
  - `surprised`: one exchange.
  - `disarmed`: until the weapon is picked up (one action).

### 2.6 Worked examples

**A. Untrained PC with a knife against the stallholder Ren** (hp 7, no hp_max so cap 7, fists; traits pride 0, temper 1, caution 1).
1. PC ATK = 0 + 1 (knife) = 1. Ren DEF = 0. Dice 4+5 → total 10 → hit → 2 damage. Ren goes to hp 5.
2. Ren strikes: ATK 0 against PC DEF 0, dice 3+2 = 5 → miss.
3. Morale trigger (first hurt). M = 6 + 0 + 0 (pride) + 1 (temper) − 1 (caution) + 0 (defend_self) − 1 (one foe, no allies) = 5. Dice 8 > 5 → breaks. Caution ≥ 1 → yields.
4. Events: `combat:open`, `combat:exchange` ×2, `damage`, `condition` (wound, 4 days), `combat:morale`, `combat:yield`, `combat:close(yielded)`.
5. `world.notable` turns the witnessed `damage` into a `damage` deed (watch case). It is not self-defence: the PC opened.

**B. Same PC against the watchman Tam** (fight 2, athletics 1, cudgel 2, padded coat soak 1, hp 10, intent subdue).
- PC net = 1 − 2 = −1, and soak eats every graze: expected 0.23 damage per exchange.
- Tam's net = +2 with a cudgel: expected 1.97 per exchange. The PC is down in about 5 exchanges.
- Tam's intent is subdue and a cudgel is not lethal, so no dying is possible. The PC is bound and taken into custody through the existing `watch.custody` path. Tam's morale is about 10 (break 8% per check).

**C. Lethal case.** A robber with intent `kill` and a hatchet (dmg 3) lands a telling hit (5) on a PC at hp 2. The excess is 3, so the PC is dying, *if* `lethal_ok` is true. Otherwise the PC is only down, robbed and left. While dying, a bystander finds the PC with probability set by the place's footfall at that hour; a healer in the settlement is a certain rescue. Death comes at `dying_until` if no one comes.

## 3. Equipment

**Item model.** Weapons and armour are ordinary fungible inventory itypes (like `rope`), so buying, stealing, finding, inheriting (heir and estate) and carrying limits all work unchanged. A unique named weapon (an heirloom) is an `ITM-` item entity with `gear_of: <itype>`. It uses that itype's stats and the keepsake machinery.

**Catalogue** (`rules/combat.json` `gear`, engine-side, not hashed):

| itype | slot | acc | dmg | lethal | reach | speed | hands | soak/def/enc | wear_max | price (copper) | weight |
|---|---|---|---|---|---|---|---|---|---|---|---|
| fists | weapon | 0 | 1 | no | short | 0 | - | | - | - | - |
| cudgel | weapon | 0 | 2 | no | mid | 0 | 1 | | 40 | 2 | 1 |
| knife | weapon | +1 | 2 | yes | short | +1 | 1 | | 40 | 6 | 0.5 |
| staff | weapon | 0 | 2 | no | long | 0 | 2 | def +1 | 30 | 3 | 2 |
| hatchet | weapon | 0 | 3 | yes | mid | 0 | 1 | | 50 | 8 | 2 |
| sword | weapon | +1 | 3 | yes | mid | 0 | 1 | | 80 | 40 | 2 |
| spear | weapon | 0 | 3 | yes | long | +1 on close-in | 2 | | 50 | 12 | 3 |
| improvised (bench, lantern, barrel stave) | weapon | −1 | 2 | no | mid | 0 | 2 | breaks after 1 use | 1 | - | - |
| padded coat | armour | | | | | | | soak 1 | 20 | 10 | 3 |
| leather jerkin | armour | | | | | | | soak 1 | 35 | 18 | 4 |
| mail shirt | armour | | | | | | | soak 2, enc 1 (athletics DEF, flee, stealth −1) | 80 | 90 | 8 |
| small shield | shield | | | | | | 1 | def +1 | 25 | 12 | 3 |

- `economy.json.role_sells`: the smith gains knife, hatchet, cudgel, spear and small shield. Sword and mail are sold only in cities. The weaver sells padded coats and leather jerkins.
- `law.json.weights` gains the weights above.
- `repair` already exists (smith, 8 copper).
- Improvised weapons need the fixture to be present (`place.fixture_gap` already refuses absent fixtures).

**Entity attributes**, written only through `changes`:
- `gear = {weapon, armour, shield}` (itype or null).
- `gear_wear = {itype: n}`.
- `kit_issued: true` (NPCs).

Gear is valid only while the holder holds at least one of the itype. `combat.wielded()` checks this at read time, so a stolen or sold knife silently stops counting. The projector does not have to couple `transfer` to gear.

**NPC kit.** `combat.json.role_kit`: watchman gets cudgel + padded coat; gate warden gets spear + padded coat; watch captain gets sword + leather jerkin; fence gets a knife; hunter gets a knife; drover gets a staff. The first time an NPC enters an encounter, a `gear:issue` event puts the kit into their inventory and equips it. `issue` is an inventory kind from semantics 7. From then on the kit is real goods: it can be stolen, it passes to the estate, and it can be looted.

**Wear.**
- A weapon gains 1 wear per strike it makes.
- Armour gains 1 per blow it soaks (when soak > 0 was used).
- A shield gains 1 per exchange in which it counted toward a DEF that was attacked.
- Worn (≥ 75% of max): −1 DMG or −1 SOAK.
- At max: `gear:break`, which consumes 1, clears the slot and resets the wear.
- `gear:repair`, paired with the existing purchase `transfer` for "repair", resets wear for one itype.

Wear is tracked per holder per itype: if you own two knives, the worn one is the one in use. Wear numbers ride as `changes` on the `combat:exchange` event (paths `gear_wear.*`).

**Equip** is a normal action outside combat ("I draw my knife", "I put on the mail"; 1 minute, armour 5 minutes) and a free part of a manoeuvre inside combat ("I stab him with my knife" equips the knife). Donning armour inside an encounter is refused.

## 4. Abilities

Ten authored manoeuvres. Each unlocks at a skill rank, and the same table applies to NPCs through `role_ranks`. Each is a row in `combat.json.abilities`, and its use is named in the exchange payload with the skill atom's code (as `roll.mods` does).

The row schema is the one in section 15, so later origins can add rows without a rewrite: `{id, discipline, prereq, learn, source, effect, limit}`. In phase 44, every row has `discipline` equal to its skill, `prereq` equal to that skill's rank, `learn: ["practice"]` and `source: "rank"`. The table below lists only the parts that vary.

| id | skill, rank | effect | limit |
|---|---|---|---|
| riposte | fight 2 | when defending, an attacker whose total is ≤ 4 gives you a free strike | per exchange |
| disarm | fight 3 | disarm at −1 instead of −3. On hit or better, the target's weapon drops (`flags.disarmed`) | |
| footwork | athletics 2 | disengage with no free strike; +1 DEF in no or light armour | |
| steel_yourself | endure 2 | when brought to 0 hp, stay up at 1 hp instead | once per encounter |
| heavy_blow | labor 3 | +1 DMG with cudgel, hatchet, staff or improvised | |
| ambush | stealth 2 | an opening strike after a successful sneak in this scene: target surprised, band +1 step | opening only |
| read_the_fight | notice 2 | +1 INI; the PC is shown foes' intent, morale state and wounds | |
| cow | persuade 2 | `demand_yield` forces a morale check at −2 | once per foe |
| dirty_trick | sleight 2 | dust or sand: target −2 ATK and DEF for the next exchange | once per encounter |
| field_dressing | lore 1, or any healer role | `tend` stabilises the dying with no roll | |

**Basic manoeuvres** (everyone): `strike`, `defend`, `close`, `disengage`, `flee`, `shove`, `grapple`, `disarm` (at −3), `take_high_ground`, `draw` (or switch weapon), `throw` (knife or stone at apart: acc 0, dmg 2 or 1), `tend` (lore check, standard; herb +2; stops dying), `demand_yield`, `yield`, `spare`, `finish`, `rob` (a downed or yielded foe), `bind` (only to hand a person to a watch member present).

**Practice.** One `progress` event per encounter for the PC: skill `fight`, or the skill of the manoeuvre used most. It is paid only if at least one foe was standing and not yielded at the time, and it counts against the existing daily cap. The `flee` family pays practice only inside an encounter or against a watch confrontation; this closes the CBT-07 grind.

## 5. Enemy behaviour

**Intent at open** (first matching row; `combat.json.intent_rules`):

| situation | intent |
|---|---|
| watch member (role in `watch.json.watch_roles`) | subdue |
| attacked in own home, or defending kin or partner (`relationships` stage close, or kin) | defend_kin (+2 morale) |
| attacked; temper ≥ 1 or pride ≥ 1 | subdue (fights back) |
| attacked; caution ≥ 1 | drive_off |
| attacked, otherwise | defend_self |
| robber agenda, or a fence or thief role opening | rob |
| an authored vengeance thread (D3) or a known killer of their kin | kill |

The PC's own intent is `subdue` unless the player's words say kill ("kill", "murder", "slit his throat": the existing `agency.json.confirm_violence` vocabulary), which sets `kill` after a confirmation that says so.

**Morale** (NPC only):

```
M = 6 + r(fight) + [pride ≥ 1] + [temper ≥ 1] − [caution ≥ 1]
    + intent (subdue +2, defend_kin +2, kill +1, rob 0, defend_self 0, drive_off −1)
    + clamp(allies standing − foes standing, ±2) − [hp < half cap] − [hp < quarter cap]
    − allies down or fled this encounter − terrain (sacred −2) − 2 if cowed
break when 2d6 > M   (dice: sha256(f"{seed}:morale:{enc}:{round}:{id}"))
```

Break chance per check: M 4 → 83%, 5 → 72%, 6 → 58%, 7 → 42%, 8 → 28%, 9 → 17%, 10 → 8%, 11 → 3%.

Triggers are at most one check per NPC per exchange:
- first time hurt;
- dropping below half cap;
- an ally goes down, yields or flees;
- the leader (highest r(fight) on the side) goes down;
- a successful `demand_yield`;
- the PC draws a lethal weapon in a fistfight;
- becoming outnumbered.

**On a break:**
- **Yield** if cornered (terrain `cramped`, range close, and the foe's athletics ≥ own), or hp below a quarter of cap, or caution ≥ 1, or warmth ≥ 1.
- Otherwise **flee**, the same contest as the PC's.
- A yielded NPC is out of the fight. The PC may `spare`, `rob`, `bind` (watch present) or strike them. Striking them needs a confirmation, and they then fight on with no morale and +1 ATK.
- **Call for help** on a break or at the first hurt, if sociability ≥ 1 or the NPC is watch.
  - It succeeds if the place is `crowded` or footfall at this hour is ≥ `help_footfall`.
  - A watch member of the settlement (`watch.members`) arrives after 1 exchange if the place is crowded, else 2-3. They come in with a `move`, join with intent subdue, and the encounter may close `watch_stopped`.
  - A shout is also a witness event, so the watch learns of it.

**Tactics per exchange** (`combat.json.tactics`, first match, deterministic tie-break by seeded hash):
1. Intent kill and a foe down → `finish`. With a PC victim, only if `lethal_ok`.
2. Intent rob or subdue and the PC down → `rob` (purse and the best item) or `bind` (watch: custody). Then close.
3. Hurt below half and caution ≥ 1 → `defend`, or `disengage` if not cornered.
4. Intent subdue, assertiveness ≥ 1 and the PC hurt → `demand_yield` (the PC is asked; nothing is willed for the PC).
5. dirty_trick available (sleight 2) and unused → `dirty_trick`.
6. Otherwise `strike` the foe who hurt them most, else the PC.

**PC yield:**
- Intent subdue → custody (`watch.custody`).
- Intent rob → robbed, then left.
- Intent kill → refused unless the foe's warmth ≥ 1 or their morale has broken. The refusal is told plainly, and the fight continues.

## 6. Terrain and environment

Tags are derived once at open from existing sources and stored in the row, so neither replay nor the narrator re-derives them. The sources are `place.profile` (kind, terrain, features), `place.fixtures`, `place.crowded`, the referee's `darkness` factor and `calendar.weather`.

| tag | derived from | effect (each stat's terrain sum clamped ±2) |
|---|---|---|
| cramped | kind inn, alley, warehouse, home; fixture cellar or loft in use | long weapons −1 ATK and no stop-hit; flee −1; counts toward "cornered" |
| poor_footing | docks; open air in rain, snow or storm; roof or ladder | athletics-based DEF −1; shove +2; telling shove → fall (1 damage) |
| water | docks; fixture well | telling shove → in the water: out of the fight, swept clear (the place's own exits) |
| cover | warehouse (barrels), market (stalls); fixture barrel or bench | defend gives +3 instead of +2; flee +1 |
| crowded | `place.crowded(...)` | flee +2; help in 1 exchange; at least 2 witnesses (the deed is reported) |
| dark | the referee's `darkness` factor | ATK −1 for all; ambush band +1; flee +1 |
| high_ground | fixture stairs, ladder, loft or roof | enables `take_high_ground` |
| sacred | kind temple, graveyard | NPC morale −2; deeds aggravated (+1 severity, section 8) |

Improvised weapons come from fixtures present (bench, barrel, lantern, ladder). The narrator is given the tags as facts, never as numbers.

## 7. Injuries and conditions

Built on `conditions.py`; no second injury system.

- Every combat `damage` goes through the existing turn step `conditions`, which runs `from_damage` (severity from amount and hp ratio, a seeded site).
- **Telling hits** raise severity one step (bruise → wound → grave wound). The exchange payload carries `severity_bump: 1`; `from_damage` reads it from the cause.
- **Lasting effects** (D4 "lasting consequences"). New conditions carry `lasting: true` when they come from a telling hit with a lethal weapon. A *grave* lasting wound that is not treated within `lasting_treat_days` (1) leaves a scar with an effect, from `conditions.json.scar_effects`:
  - arm: fight −1, craft −1;
  - leg: athletics −1 (exists);
  - head: notice −1;
  - ribs: endure −1.

  Treated wounds scar cosmetically. The flag makes old scars keep their old (cosmetic) meaning, so existing campaigns gain no new penalties.
- **Shock:** section 2.2.
- **Down and dying** are entity attributes (`down`), not conditions, because they last minutes, not days. They do not touch the condition catalogue.
- **Healing** keeps CBT-01's rule (only the living heal) and extends it: the down and dying heal nothing until they wake or are stabilised.
- **Tending a foe** you downed is a legitimate act. Under D9 it builds trust (+1) and affection (+1) with the tended person, through `relate`.

## 8. Death, surrender and capture consequences

**NPC death** (finish, or the dying clock):
1. `status_change` alive → dead.
2. `life` step `death` with new optional payload fields `cause: "wounds" | "killed"` and `by`.
3. The aftermath. `lifecourse._death`'s side effects are factored out into `lifecourse.after_death(state, k, at, pc)` (end threads of the dead, succession, pass clues, last wish, keepsake, apprentices). It returns proposals, and offscreen deaths and combat deaths call the same function.
4. **Estate (D1):** the corpse's inventory (including issued kit) is the estate. Debts the dead owed are settled from it before succession distributes anything; debts owed *to* the dead remain owed to the estate (the heir collects). Combat adds no estate logic of its own: it calls the D1 step. Looting a corpse is the `steal` family against the dead entity's inventory and is the deed `robbery`. It diminishes the estate, and a witnessed robbery is reported.
5. Kin and partner learn through the existing claim and `learn` paths and take resentment (+3 toward the killer once they hold the claim). They become eligible for a D3 `vengeance` thread (a hook only; the quest engine owns it).

**The dying clock runs in the turn's `conditions` step.** It scans `down.dying_until ≤ clock` for all entities, exactly as `conditions.due` scans heal times.
- A rescue draw `_rand(seed, "rescue", id, dying_until)` is compared with p = footfall(place, part of day)/`rescue_footfall` (capped at 0.9). A healer present means p = 1.
- Rescued: `combat:stabilise` with `by` (a bystander NPC). Not rescued: death.

**PC death.** It happens only through `finish` or the dying clock, and only when `lethal_ok` is true: the encounter was confirmed through a prompt that disclosed lethal risk, mortality is `standard`, and the PC chose to fight. An ambush, the watch, a fistfight, or any unconfirmed encounter can leave the PC down, robbed or in custody, never dead. `turn.pc_fate` changes from "hp 0 → death" to "status dead → heir", and keeps the existing `heir_events`. Under D1, `heir_events` settles the dead PC's debts from the estate before the inheritance transfers.

**PC down, not dead:** the encounter closes, and the turn fast-forwards to `until` (like `wait`), then `combat:wake`. Whatever was done meanwhile happens as world events authorised as `simulation: combat:ENC-...`: robbery transfers, custody `sentence`, being left. The waking scene tells it plainly.

**Surrender and capture:**
- NPC yields to the PC: fear +2, resentment +1. Sparing: trust +1.
- PC yields: section 5.
- The watch captures the PC: existing custody (cell or banishment) via `watch.custody`.
- The PC hands a yielded NPC to a watch member present: a case against the NPC for `assault` if the NPC opened the fight, else nothing (the PC cannot jail innocents).

**Law (D6)**, extending `world.notable` and `watch.json`:

| deed | when | severity |
|---|---|---|
| damage (exists) | PC damage on someone who did not open the fight | 2 |
| assault | an NPC opened the fight (D6: NPCs break laws; the claim is about them) | 2 |
| robbery | `rob` on a yielded or downed person, or looting the dead | 3 |
| killing | a death caused in an encounter the killer opened, or a finish | 5 |
| self_defence | damage by someone who did not open the fight | none (not in `crime_deeds`; a recorded exemption) |

- Aggravation +1: the victim was yielded, the fight was in a `sacred` place, or the victim was a watch member.
- Severity ≥ 4 skips the fine: the case goes straight to a warrant, with the demand `jail` or `banish` (existing steps).
- Killing a watch member makes every member of that town's watch open with intent subdue on sight (not kill), until the case closes.

## 9. Event kinds and replay plan

**New kind `combat`** (`p_combat`). Each step has its own required fields and change scope:

| step | payload (beyond `encounter`, `step`) | changes allowed |
|---|---|---|
| open | sides, opener, intent map, terrain, lethal_ok, cause | none (creates the side-table row) |
| exchange | round, actor, target, manoeuvre, ability?, dice[2], atk, def, total, band, dmg, soak, excess, severity_bump?, seed, mods[{src_code, value}] | `gear_wear.*` of actor or target; `gear.weapon` (disarm or drop) |
| morale | actor, trigger, m, dice, result (hold, yield, flee) | none |
| yield, spare, join | actor (and by) | none |
| down | entity, until, dying_until? | `down` (null → dict); entity hp must be 0 |
| stabilise | entity, by | `down` (dying_until → null) |
| wake | entity | `down` (dict → null); t ≥ until; entity alive |
| finish | actor, target | none; the target must be down (death is the following `status_change`) |
| close | outcome, round | none (compacts the row) |

**Projector checks** (`_h_combat`, pure):
- The step is known, and the `encounter` row exists and is open (except `open`, and the post-close steps `down`, `stabilise`, `wake`).
- Actor and target are combatants of the row and not out.
- `total == sum(dice) + atk − def`; `band == bands(total)`.
- `dmg ≤ mechanics.json.combat.max_blow` (6); `|atk|, |def| ≤` bounds.
- `round` increases by 1 per exchange batch.
- `mods` codes exist (as in `_h_roll`).
- The change scope per step (as `_h_life` does with `LIFE_PATHS`).

**New kind `gear`** (`p_gear`):
- Steps `equip` and `unequip`: change `gear.<slot>`. The holder must hold the itype.
- `issue`: NPC only, once, `kit_issued`; inventory +1 and gear.
- `break`: inventory −1, slot null, wear reset.
- `repair`: wear reset.

**Existing kinds reused:** `damage` (`source: "combat:ENC-000012:r3"`, causes → the exchange), `condition`, `status_change`, `life` (+ optional `cause`, `by`), `move`, `transfer` (`for: "robbery"`), `claim`/`learn`, `relate`, `sentence`/`thread_update`, `progress`.

**SEMANTICS gate:** `COMBAT_SEMANTICS = 7`, with `SEMANTICS = 7`. From events stamped ≥ 7:
- `combat` and `gear` are accepted only on events stamped ≥ 7 (a forgery guard).
- `gear` joins `INVENTORY_KINDS` for `issue` and `break` only.
- A `damage` whose source starts `combat:` must name an open (or just-closed) encounter in which its entity is a combatant.

Old streams contain none of these, so their projection is unchanged. `test_golden_replay_guard` needs the documented regeneration only because `SEMANTICS` enters `rules_version`.

**Hashing:**
- Projector bounds go in a small `combat` block in `mechanics.json`: `max_blow`, `bands`, `steps`, `max_round`, `bleed_minutes_max`. That file is already in `REPLAY_RULES`, so it is hashed.
- All balance tunables live in a new `rules/combat.json`, which the projector never reads and which is **not** hashed. Tuning balance never invalidates checkpoints.
- `conditions.json` changes once (stage 3: `scar_effects`, `lasting_treat_days`), which is one `rules_version` change.

**Schema:** add `combat` and `gear` to the kind enum, `p_combat` and `p_gear` to `$defs`, optional `cause` and `by` to `p_life`. Add both kinds to `POST_M1_KINDS`.

**Index:** no new table in stage 1. Encounters are cited through their events' codes. If `/chronicle` needs "fights", stage 4 may add an `encounters` table to `index.TABLES`, built by the same row builders for `rebuild` and `update`.

**Determinism:** every draw is `sha256(f"{seed}:combat|morale|rescue:...")` keyed by encounter, round and entity, with no global `random`. NPC tactics are a pure function of (state, row, seed). A retried turn reproduces the same events.

**Storage estimate:**
- About 5 events per exchange (exchange ×2, damage, condition, an occasional morale or move) at about 600 bytes each.
- If 3% of 190k turns are combat, that is 5.7k exchanges, about 17 MB per campaign: about 2% of the 0.7-1.0 GB projection under investigation.

## 10. Interpretation contract and confirmation

**Candidates.** While a row is open, `interpret.candidates` adds:
- `combat.manoeuvres`: a closed enum in `rules/interpret.json`;
- `combat.targets`: the combatants' ids;
- `combat.weapons`: held gear itypes and improvisable fixtures present.

`ACTION_VERBS` gains `yield` and `tend`. Other manoeuvres are `fight` with `args = {manoeuvre, target, weapon, intent}`.

**The RuleProvider** reads `combat.json.manoeuvre_words`:
- "parry, block, keep my guard up" → defend
- "back off, step away" → disengage
- "push, trip, shove" → shove
- "grab, wrestle" → grapple
- "go for his hand, knock the knife away" → disarm
- "run" → flee
- "I give up, mercy" → yield
- quoted "drop it / yield / surrender" → demand_yield, a talk act riding along with defend
- "finish him, kill him" → finish (with a downed target) or intent kill
- "tie him up" → bind
- "bandage, staunch, tend" → tend

The existing `confirm_idioms` keep "strike a deal" or "kill time" out. Its confidences are the honest rule confidences. Below the floor, the turn returns a free clarify with the menu: "You are close with Tam (cudgel). Strike, defend, shove, disengage, flee, yield, or talk?" A future model provider picks only among these candidates (INT7), and the engine resolves. The model never chooses outcomes.

**Confirmation points** (`turn.confirm_text` extended; each binds `pending_confirm` to the head seq, place and encounter id):

| point | the disclosed text adds |
|---|---|
| opening a fight (PC aggressor) | the foe as perceived (role, visible gear; with notice 2, how handy they look and their intent); the PC's hp and weapon. If a lethal outcome is possible (either side has a lethal weapon or intent kill) and mortality is standard: "This fight could kill you or them." |
| turning lethal (drawing a blade in a fistfight, "kill him") | "They may answer in kind; a downed person may die." |
| finish | "You will kill {name}. That is a killing in the eyes of the watch." (or self-defence if they opened the fight) |
| striking a yielded foe, attacking a watch member, or a new bystander | the deed and its severity |
| answering an NPC-opened stand-off with a fight manoeuvre | none: the stand-off beat already carried the disclosure, and choosing to fight *is* the confirmation (`kind: "combat"`). Flee, yield and talk carry no lethal risk. |

**Not confirmed:** each exchange of an engaged encounter, defend, disengage, flee, yield, tend, spare, talk.

**Authorisation ledger** (`agency.json.ledger`):
- New block `combat`: `["combat", "gear", "damage", "condition", "move", "transfer", "relate", "progress"]`. These are authorised by `confirm` (the encounter's confirmation id) or `intent` (the manoeuvre) on the PC's own actions.
- NPC actions on the PC (their blows, robbery, custody) are `simulation` with cause `combat:ENC-...`.
- `referee_effects.families.fight` keeps its role for the referee path, which no longer resolves fights (section 13, stage 1).

**Lanes and cost:**
- Resolution is 0 model calls. Narration is 1 express call, or a template: every combat beat has a `plain` rendering built from band, site and weapon ("Your knife opens a cut along his forearm.").
- **Persist:** "I keep at him until he gives up" sets `persist: true`. It resolves up to 3 exchanges in one turn and stops at the first decision point: a combatant down, a yield or flee, the PC at or below half cap, an arrival, or a confirmation point. One narration covers them all.
- The prose validator gets the exchange facts. `continuity.unsupported_claims(death=...)` already refuses death words when no death event exists.

## 11. Balance targets and measurement

**Targets** (sketch predictions from `r7/combat_sketch/sim.py`, 20k fights each, PC fights to the end unless noted; random NPC traits):

| matchup | target | sketch |
|---|---|---|
| M1 untrained PC, fists, vs a stallholder with fists | PC prevails 75-95%; ≥ 70% of those by morale; foe deaths 0 | 93% / 87% / 0 |
| M2 untrained PC, knife, vs a stallholder | PC prevails ≥ 90%; foe dying ≤ 5% per fight unless the player chose kill | 99% / 2% (kill: 10%) |
| M3 untrained PC, knife, vs a watchman | PC loses ≥ 80%; PC dying 0 (subdue, cudgel) → custody | 93% down, 0% dying |
| M4 untrained PC, knife, vs an armed robber (rob) | PC loses ≥ 70%; PC dying ≤ 30% when fighting to the end; ≤ 5% if the PC yields at hp ≤ 3 | 84% / 25% / 0% |
| M5 skilled PC (fight 3, athletics 2, sword, leather) vs a robber | PC prevails ≥ 90%; ≥ 50% by morale | 99% / 70% |
| M6 skilled PC vs two robbers | PC prevails 45-70% (being outnumbered must matter) | 58% |
| M7 expert PC (fight 4, sword, mail, shield) vs two watchmen | PC prevails ≥ 85%; foe dying high, so the killing deed must bite | 95% / 50% dying |
| encounter length | median 3-6 exchanges; p95 ≤ 12 (the cap) | 3-9 / 7-12 |
| CBT-03 regression: repeated confirmed attacks on a stallholder | PC death 0 in 24/24 seeds (fists or knife; the stallholder never has kill intent) | (was 24/24 deaths) |

**Measurement plan:**
1. `benchmarks/combat_sim.py` imports `runtime.combat` and runs the archetype matrix on the *real* functions (exchange, morale, tactics, dying) over fixed seed lists. Its output table replaces the sketch column above.
2. `runtime/tests/test_p44_balance.py` runs a 300-seed slice per matchup (deterministic, a few seconds) and asserts each target band. A tuning change that leaves a band fails CI.
3. Campaign level: a violent-player policy (attack someone every 50 turns; flee at hp ≤ 3 in half the runs) runs in the 30k, 120k and 190k offline campaigns of the validation order. It reports, per 1000 turns: PC deaths, NPC deaths, yields and flights, watch cases by deed, ms/turn, events/turn, bytes/turn. It also checks that replay equals live state at every checkpoint.
4. Kill criterion: if NPC deaths per 1000 violent turns exceed 3 without the player choosing kill or finish, raise `bleed_minutes` or lower the telling-excess rule before shipping stage 3.

## 12. Test plan

**Invariants.** Each is a test; tests reuse `stream500` where a stream is needed.

| # | invariant | how |
|---|---|---|
| I1 | live state == `project.replay(events)` after combat play | seeded property loop: 20 seeds × 60 combat turns of mixed manoeuvres |
| I2 | the PC dies only via finish or the dying clock, only with `lethal_ok` and mortality standard; never from an unconfirmed or NPC-opened encounter without a fight answer | property loop plus targeted ambush tests |
| I3 | hp ∈ [0, hp_cap]; the projector refuses hp < 0 | crafted events (extends `test_w7_combat`) |
| I4 | a down, dead, yielded or fled combatant never acts; the dead are never targets | property + projector refusal |
| I5 | every encounter closes: no open row survives 10 game minutes past its last exchange, a PC death or a season rest | property loop |
| I6 | symmetry: `exchange(a, b, dice)` with roles swapped mirrors the result. No branch on `type == "pc"` in `combat.exchange/morale_dice/damage` (an AST lint test); the PC/NPC difference lives only in `tactics` and confirmation | unit + AST |
| I7 | determinism: the same request id gives the same events; a retry after a failed commit gives the same dice | turn retry test |
| I8 | every combat `damage` cites an exchange; every exchange's `total` and `band` recompute from its own fields; mods cite existing atoms | projector + property |
| I9 | gear in use is held; a break consumes exactly 1; no inventory change outside `INVENTORY_KINDS` (backstop) | crafted + property |
| I10 | every PC-touching combat event has an authoriser row (confirm, intent or simulation) | ledger test over the property loop |
| I11 | a witnessed killing yields a `killing` claim; an NPC-opened fight yields `self_defence` for the PC and `assault` for the NPC | watch tests |
| I12 | a killed NPC's goods reach the PC only by a `transfer` with `for: robbery` (or a legal inheritance); D1 debt settlement runs before succession | estate test |
| I13 | the dead, down and dying never heal (CBT-01 extended) | property |
| I14 | non-lethal weapons never cause dying; fists never kill | unit over all bands |
| I15 | old streams replay byte-identically (golden guard); `combat` or `gear` stamped < 7 is refused | golden + crafted |

**Property tests** use seeded loops (no new dependency). The generator draws matchups from the archetype table, manoeuvres from the enum, and terrain from all place kinds. A second, independent generator builds the encounter from free-text player lines through `interpret`, so the adversarial path is a different scenario source (validation order step 5).

**Mutation targets.** Each must be killed by a phase-44 test file, not only by the wider suite (the CBT M4 lesson):
1. Band thresholds (6/8/10 → off by one).
2. Soak floor `max(0, ·)`.
3. The `lethal_ok` conjunction (drop any term).
4. The dying rule (the `excess ≥ 2` comparator; the `weapon.lethal` check).
5. The morale comparator (`>` → `≥`) and its clamp.
6. The disengage free strike.
7. The flank cap.
8. Initiative tie handling.
9. `wielded()`: the held check.
10. The wear break threshold.
11. The once-per-encounter limits (steel_yourself, dirty_trick).
12. The help-arrival delay.
13. Rescue probability (p = 1 for a healer present).
14. The projector's step scope and the `total` recomputation.
15. The `INVENTORY_KINDS` gate on `gear`.
16. The practice once-per-encounter rule.
17. The self-defence exemption.
18. The confirmation points table (each row).

**Scenario tests** (offline, scripted narrator):
- the stallholder punch-up;
- the robber at night on the docks (water shove);
- resisting the watch;
- a knife fight in an inn (cramped);
- the stairs high ground;
- a dying foe left in an empty alley, compared with a crowded market (rescue);
- PC death under each mortality mode;
- the heir after a combat death, with an outstanding debt (D1).

## 13. Staged implementation plan

Each stage ships green on the full suite, with `docs/systems/44_combat.md`, `STATUS.md` and the architecture module map updated in the same commit. Sizes are estimates (code + tests).

**Stage 1: Encounter core (NPCs can be hurt, downed, yield and flee; no death, no gear).** About 1.5k LOC.
- **New files:** `runtime/combat.py` (Profile, stats, exchange, morale, tactics rows 3-6, end check), `rules/combat.json` (bands, role_ranks, morale, tactics, manoeuvre_words), `runtime/tests/test_p44_combat.py`.
- **`project.py`:** `_h_combat`, `COMBAT_SEMANTICS = 7`, the damage-source check. **`mechanics.json`:** the combat bounds block. **`schemas/event.schema.json`:** `p_combat`.
- **`turn.py`:**
  - a fight family with a confirmation opens an encounter and routes to `combat.step` in place of `referee.grammar_proposal("fight")`;
  - an open encounter makes every action an exchange;
  - `pc_fate`: hp 0 → down and wake, so death stays only on the existing `status_change` path, now unreachable from combat.
- **Other files:** `interpret.py` + `rules/interpret.json` (manoeuvre candidates, `yield`), `agency.json` (combat ledger block), `narration` plain templates for combat beats.
- **Fixtures:** regenerate fixtures and the golden sha.
- **Resolves** CBT-03, -04, -05 and -07 (flee practice) and D4's injure, incapacitate, surrender and flee.

**Stage 2: Equipment, terrain, positioning.** About 1.0k LOC.
- **Code:** `gear` kind (schema, `_h_gear`, `INVENTORY_KINDS` gate), the gear catalogue and kits in `combat.json`, wear, break and repair; terrain tags; range, flags, stop-hit, shove, grapple, high ground; improvised fixtures.
- **Rules:** `economy.json` role_sells and prices; `law.json` weights.
- **Engine:** equip as an ordinary action; `inspection` shows gear and wear; the `/inspect` gear line.

**Stage 3: Death, dying, capture, consequences.** About 1.2k LOC.
- **Combat:** down/dying/stabilise/wake/finish steps; the rescue draw in the `conditions` turn step; the tend manoeuvre; `lethal_ok` and the confirmation points table in `turn.confirm_text`.
- **Lifecourse:** `lifecourse.after_death` refactor (offscreen and combat share it; replay-neutral, since it is engine-side) and the D1 estate call; `pc_fate` death via finish or dying.
- **Watch and law:** `world.notable` deeds (assault, robbery, killing, self_defence) and `watch.json` severities and aggravation; custody on PC defeat; robbery transfers; looting the dead through `steal`; relate effects (fear, spare, tend).
- **Conditions:** `conditions.json` lasting scars (one `rules_version` change); `from_damage` reads `severity_bump`.
- **Tests:** balance test M1-M4.

**Stage 4: Abilities, help, groups, persist, balance.** About 1.1k LOC.
- **Abilities:** the ten abilities, with atom citation in the payload; practice once per encounter.
- **Seams:** the section 15 seams (ability row schema with discipline, prereq, learn and source; the reserved term kinds; the `invoke` refusal) and their three tests.
- **Groups:** call for help and watch arrival, bystanders joining (kin, friends), flank, multi-foe targeting; `persist` mode.
- **Hooks:** `combat.open` for agenda robbers and vengeance threads (D3), and NPC-vs-NPC brawls in `offscreen` (D6: NPCs break laws, the same resolver, capped per settlement-month).
- **Measurement:** `benchmarks/combat_sim.py`; `test_p44_balance.py` (all M rows); the violent-player policy in the 30k, 120k and 190k campaign runs; the optional `encounters` index table.

**Files touched across all stages:**
- **New:** `runtime/combat.py`, `rules/combat.json`, `docs/systems/44_combat.md`, `benchmarks/combat_sim.py`, `runtime/tests/test_p44_combat.py`, `runtime/tests/test_p44_balance.py`.
- **Changed:** `runtime/project.py`, `runtime/schemas/event.schema.json`, `rules/mechanics.json`, `runtime/turn.py`, `runtime/interpret.py`, `rules/interpret.json`, `rules/agency.json`, `runtime/agency.py` (ledger reads the new block), `runtime/conditions.py`, `rules/conditions.json`, `runtime/lifecourse.py`, `runtime/world.py`, `rules/watch.json`, `runtime/watch.py` (custody entry from combat), `rules/economy.json`, `rules/law.json`, `runtime/inspection.py`, `runtime/narration.py` (templates), `runtime/offscreen.py` (stage 4), `runtime/tests/fixtures/*` and the golden sha.

## 14. Risks

| risk | why it matters | mitigation |
|---|---|---|
| Replay and hash churn | `SEMANTICS` 7 and edits to `mechanics.json`/`conditions.json` change `rules_version` and invalidate checkpoints | Balance lives in the unhashed `combat.json`; hashed edits are batched once into stage 1 (mechanics) and once into stage 3 (conditions); the golden guard and the I15 crafted-old-event test |
| PC dominance from the asymmetric will | NPCs break, but the PC never does (agency hard rule 1), so the PC out-endures equals (M1 93%) | Accept the asymmetry, since the player bears the consequences; tune NPC intents (`defend_kin`, watch +2); the law and the watch make winning costly; balance bands in CI |
| Lethality surprises | The PC dying by a misread or an unconfirmed fight was the CBT-03 failure | `lethal_ok` conjunction; disclosure text tested per confirmation point (I2, mutation 3, 18); death only via finish or dying, never at hp 0 |
| Many NPC deaths destabilising towns | Deaths trigger succession, estate and vacancies (D2 catch-up) | The dying rule needs a telling hit with excess or kill intent; the rescue draw; morale ends most fights; the kill criterion in section 11; offscreen brawls capped |
| Encounter state leaks or locks the PC | An open row blocks travel and rest | The I5 auto-close rule; every refusal is a free clarify with the menu |
| Turn cost and tedium in long fights | A 190k-turn budget; one call per exchange | 0-call resolution; template beats; `persist` bundles up to 3 exchanges per narration; morale shortens fights (median 3-6) |
| Narration contradicting canon ("he falls dead") | Model prose over code truth | Beats carry facts and plain renderings; `unsupported_claims` death and transfer checks; narration never writes events |
| Interpretation errors in combat ("strike a bargain" mid-fight) | D8 strictness | Closed manoeuvre enum, idiom table, confidence floor → free clarify; confirmation at every escalation |
| Practice and loot grinding | CBT-06/07 class exploits | One practice gain per encounter, only against a standing foe, under the daily cap; loot is robbery (the watch); NPC kit is issued once |
| Gear desynchronisation | An equipped item stolen or sold | The read-time `wielded()` check; no projector coupling to `transfer` |
| Scope creep (ranged weapons, mounts, magic) | A large, risky spec | Out of scope: thrown weapons only; a bow is a later row in the catalogue; magic stays with the referee escalation path |
| Dependency on D1 and D3 | Estate and vengeance threads are specced elsewhere | Combat calls `lifecourse.after_death` and the D1 step through one interface; it is shippable before D3 (the vengeance hook is a no-op until the quest engine exists) |

## 15. Extension points for origins, classes, affinities and magic

"World Genesis" (three origins: no class lock; a class negotiated with a goddess plus one comedic signature weakness; a summoned hero with one elemental affinity) is **not committed and not designed here**. Phase 44 builds only the following seams, so that it can arrive later as data and new rows rather than a rewrite. Each seam costs almost nothing now, and each has one test that stops it from being hard-coded away.

| need | seam in phase 44 | what a later origin adds |
|---|---|---|
| Abilities belong to disciplines | Every ability row has `discipline`. Phase 44's disciplines are the 12 referee skills, and `combat.ability_ok()` looks an ability up by discipline, never by a hard-coded skill name. | New disciplines (for example `swordcraft` or `fire`) as rows in a discipline table, each naming the skill or affinity whose rank it reads. |
| Learning has prerequisites, instruction and practice | `prereq` is a list of terms: `{rank: [skill, n]}`, `{ability: id}`, `{discipline: [id, n]}`. `learn` lists the routes: `practice` (exists), `taught` (the existing teach path, with a teacher who holds the ability), `granted`. Phase 44 evaluates prereq lists generally, but every row uses one rank term. | Multi-step trees; teachers who hold an ability; gates such as "needs fire 2 and a shrine". |
| A slot for class-granted abilities | Entity attribute `abilities: {id: {source, since, by}}`, written only through a `gear`-like step on a new `ability` step of the `combat` kind. Phase 44 never writes it: rank-derived abilities are computed, not stored. `ability_ok` = (prereq met and source rank) or `abilities[id]` exists. `source` is an enum: `rank`, `taught`, `class`, `affinity`. | A class (goddess pact) writes `source: class` rows at origin seeding. No-class-lock origins use only `rank` and `taught`. |
| An affinity domain with derived effects | Stats are sums of **named terms** (section 2.2), and the exchange payload's `mods` list cites each term's atom. A term has a `kind` from a list in `combat.json` `term_kinds`: `skill`, `gear`, `terrain`, `condition`, `ability`, plus reserved `affinity`, `class` and `weakness`. Reserved kinds produce no terms in phase 44. Manoeuvre enum value `invoke` is reserved (refused with a free clarify). | Entity attribute `affinity: {element, rank}`. `invoke` takes a domain application chosen from the world's framework (row below). Its effect compiles to existing carriers: `damage`, `condition`, terrain flags, morale checks. |
| A persistent weakness modifier | The `weakness` term kind (above), read from an entity attribute `weakness: {id, since}` through the same audited-modifier path as conditions (`skill_mod`-style, citing its atom). Phase 44 reads the attribute only through that path, and it is always absent. | One weakness per class origin: a row with its trigger (skill, situation tag or manoeuvre), its modifier and its comic beat text. It is mechanical (it appears in the dice math) and persistent (canon, never healed). |
| Magic as a per-world cost/limit framework stored as canon | Two reservations. (1) A `framework` entity type, created by `create_entity` at seeding, holding per-world rules: costs, limits, domains and the applications per domain. The projector would validate an `invoke` against the framework in canon, not against a rules file, so two worlds can differ and both replay exactly. (2) A resource track pattern: an entity attribute such as `strain: {cur, max, recovers_per_day}`, changed only by `changes` on the event that spends it, with recovery on the `conditions` heal step. Phase 44 creates neither. | A world-genesis seeding step generates the framework from the seed (pure, `random.Random(f"{seed}:magic")`). `invoke` spends the track, checks limits, and resolves through the same exchange roll (ATK term `affinity`, DEF as usual). Over-casting leaves conditions, so failure uses the injury system. |

**Constraints that keep the seams honest:**
- Combat math never names a skill, element or class outside `combat.json` and canon. The I6 AST lint is extended so that `combat.py` contains no string literal of a skill or element name.
- Anything an origin grants (abilities, affinity, weakness, framework) is canon written by events at seeding or later. Nothing is a code constant, so replay and checkpoints hold.
- Adding an origin later adds new kinds of payload (an `ability` step, an `invoke` manoeuvre, a `framework` entity). It changes nothing about how existing events project, so it needs a new `SEMANTICS` gate only for the new steps, never a rewrite of phase 44's.
- **Seam tests (stage 4):**
  - an ability row with `source: class` written as canon makes the ability usable without the rank;
  - a crafted `weakness` attribute appears as an audited `mods` term in an exchange;
  - an `invoke` manoeuvre is refused with a free clarify while no framework exists.
