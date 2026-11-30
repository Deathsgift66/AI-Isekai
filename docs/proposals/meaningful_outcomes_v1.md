# Meaningful outcomes v1: every major action category leaves a mark that matters

Owner alpha blocker AG-3 (`scratchpad/w1/ALPHA_GATES.md`). Batch AG3, base 4bb3a39. Status: **exploration, crafting,
persuasion and trade pass every gate; relationships passes seven of eight (later use in the event log 0.242 against 0.25);
combat and magic gates defined, pending their builds. Offline proxy (§3).**

> "Adjudicating 95% of novel actions sounds excellent. But if an explorer's actions rarely have visible lasting effects,
> the player may experience that as superficial freedom." (owner)

The gameplay-quality baseline (`gameplay_quality_v1.md` §6) showed it: acts with a later observable effect were 0.78 for a
troublemaker, 0.25 for a trader and 0.09 for an explorer. Successful interpretation was being confused with meaningful
gameplay: a search "turned up nothing hidden", a carving "came out well" and nothing existed afterwards, a won haggle moved
one number nobody read.

## 1. What counts as a meaningful outcome

An adjudicated action (success, partial or failure) has a meaningful outcome when it leaves **all four**:

| Property | Means | How it is checked |
|---|---|---|
| Typed canon effect | an event of a typed kind (a claim, a made item, a transfer, a promise, a relationship change, an injury) compiled by the effect core (`runtime/effects.py`), not a sentence | the event log; effect kinds per category in `rules/outcomes.json` `harness.categories` |
| Persistent | it is still true later unless an event changed it: no reset when the player leaves, nothing silently vanishes | the end state against the log (`reversal`) |
| Observable now | the turn's own engine facts name it (the find, the thing made, who promised what) | the turn's contract beats |
| Used or referenced later | later play uses it (an event cites it, names its id, uses its goods, or the person it changed acts toward the PC) or the world shows it again (a look lists the find, the pack lists the thing, the person acts in the stance the bond gave them) | later events and later engine facts |

**Failure must change something too**: a cost (materials ruined, respect lost), time, an injury, suspicion, or knowledge
(someone saw you and talks). Time alone does not count as a mark in the gates.

**Anti-patterns (each is a gate failure, not a style note):**
- *Flavour-only text*: a beat says something happened and no event makes it true ("the work comes out well", nothing made).
- *Reset-on-leave*: a find or a thing that exists only in the turn's prose and is gone on return.
- *Outcomes nothing reads*: a number moves that no later decision, roll, price, line or event consults.
- *Binding the player by outcome*: a roll that commits the PC to a promise, debt or purchase (AG-1: only the NPC binds itself).
- *Free value*: a made thing worth more than its materials and work (the plausibility budget, effect core §3.4).
- *Infinite faucet*: finds and gathering without the place's find budget (referee `discover` per day and week).

## 2. Contracts per category

Bands are the referee's (`success`, `partial`, `failure`). Every effect below is a typed op of the effect core (§5) and
passes its seven checks and the authorisation ledger; a refused effect leaves the referee's own outcome, said honestly
(for example "it comes to nothing: this is not the place for that work").

### 2.1 Exploration (search, climb, sneak, flee)

| Band | search | climb | sneak (eavesdrop, hide) | flee |
|---|---|---|---|---|
| success | the place's next feature, in order cache → hiding place → way through, as a true claim the PC holds; with all three known, goods from the known cache (the place's find budget) | a high feature: a way across the roofs to another place, or a perch | what a present person holds and the PC does not, overheard (citing a known hiding place); else a hiding place found | away along a known way (cited), else to another public place of the town |
| partial | as success (the cache yields less) | as success | only common talk (public, local) is caught | as success, and someone sees which way |
| failure | watched: the watcher's trust falls and they hold "seen poking about" (local talk that travels); alone: time only | the referee's fall (damage, an injury condition) | the referee's suspicion, and the one who noticed talks | a hard fall before getting far (damage) |

- **The player sees** the find named in the turn ("the search turns up a loose hearthstone with a dry hollow behind it"),
  and again in every later look (place fixtures list known features), the narrator card and `/inspect`.
- **Later play can** gather from a cache, run along a way, listen from a hiding place, and hear its own find come back as
  town talk when someone saw it (claims with an origin travel through `world.spread`); suspicion changes later odds
  (`distrusted`) and how the watcher is described.
- **Not done:** `go to` along a found way is not shorter (mechanics `_move` is not this batch's); open exploratory acts
  ("I follow the gutter") need the referee model (E2) and are reported, not counted.

### 2.2 Crafting (craft, repair, mend, build, cook, carve, sew, forge, brew, fix)

| Band | Outcome |
|---|---|
| success | a unique item: the player's own noun phrase ("a small figure", "a mended strap"), kind, quality `fine`, materials used, maker, day and a value the budget allows (`value ≤ materials + rate[rank] × hours × tool × place × quality`, capped by the kind and the day). Carried things enter the maker's pack (new kind `make`); built things stay where they were made |
| partial | the same, quality `plain` (worth three quarters) |
| failure | a botched piece (worth nothing), materials used up, and for edged or hot work a cut or a burn |

- **The player sees** the thing named in the turn, in every pack check, and (for built things) in every look ("a small
  cairn, your own work").
- **Later play can** give it (it changes hands as itself and is a gift), use it as a tool for later work (a carved spoon
  helps cooking: the tool factor applies and the new thing records its tool), and come back to what was built.
- **Not done:** selling (no sell verb in the intent layer), eating made food (the rest act eats only bread and ale), long
  projects as quest threads (effect core E2), NPCs remarking on a made thing (speech).

### 2.3 Persuasion (persuade, convince, haggle, bargain, negotiate, bribe, flatter, charm, plead, reason with)

The aim comes from which of the family's own verbs was used (`rules/outcomes.json` `persuade_aims`): price, favour or
information.

| Band | price (a seller) | favour | information |
|---|---|---|---|
| success | the seller binds themself: the next purchase from them a copper cheaper within three days; plus the referee's trust | they owe the PC a good turn within three days | they tell the PC something they hold (never a secret, never talk about the PC) |
| partial | the same, today only | the same, today only | only common talk |
| failure | the referee's lost respect | the same | the same |

- **The player sees** who promised what in the turn (without sums: the narration checks sums against events).
- **Later play feels it:** the purchase is cheaper, cites the promise and closes it; a good turn is done later, never in the
  same breath (≥ 60 minutes): when the PC next deals with that person, or is simply with them, they hand over something
  useful and the promise is kept; trust changes later odds (`trusted`, `distrusted`).
- **AG-1:** every commitment's holder is the NPC; nothing here binds the PC (tested on every accepted row and in play).

### 2.4 Trade (buy; hand-overs)

| Outcome | Detail |
|---|---|
| a sale | coin and goods change hands (existing); the seller's stock falls, so scarcity raises the next price (existing) |
| custom | a paid purchase makes the seller trust a customer they know (trust +1, the daily cap applies) |
| a friendlier price | a seller who trusts the PC, or who promised a price, sells a copper cheaper (never below one; the larger break, not both); the payment cites the reason |
| a good turn owed | thrown in with the sale (never the coin or the goods sold), citing the promise |
| refused | a decline states its reason (the price, sold out, the law, feelings); it binds nothing and is not a failed attempt |

- **Not done:** selling to traders (intent verb), renting through the room offer by "yes" (the offer acceptance is AG-1's),
  price memory as player knowledge.

### 2.5 Relationships (help, perform, gifts, thanks and apologies)

| Act | success | partial | failure |
|---|---|---|---|
| help (work) | paid for it (wages from their purse), or, with an empty purse, they owe the PC a good turn | they are glad of the hand (affection) | the help goes badly (respect falls) |
| perform | the referee's warmth for one listener, and a second listener warms too | one listener stops and smiles (affection) | the referee's lost respect |
| gifts (coin, goods, made things), thanks, apologies | the existing bonds (phase 15) | | |

- **Bonds change behaviour visibly:** someone made fond by sustained kindness (D9: two deeds of play that raised their
  affection, one on an earlier day; no grudge; seeded bonds do not count) presses goods on the PC, or with nothing to give
  tips them off (a `tell`), at most once a day when together; someone the PC gave a grudge talks them down (a claim that
  travels); the engine's facts show the bond when the person acts ("the innkeeper is glad of the help; the innkeeper has
  grown fond by now"); help well given builds trust (D9), and trust changes the odds of later persuasion and work.
- **Not done:** gift reactions scaled by the gift's value; NPC-initiated beats in the turn's narration for world events
  (turn.world_events adds beats only for arrivals; proposed patch in the record).

### 2.6 Combat (defined now; gates block combat stage 1, Wave 2)

Meaningful outcome: every exchange changes hp, a condition, position or morale (D4); 0 hp is down, not dead; injuries
persist as conditions and weigh on later rolls (audited mods); a fight is remembered (attempt events, grudges), witnessed
(claims that travel, the watch, D6) and can end by surrender or flight with consequences. Failure is never "nothing
happens": the attacker is struck back, loses position or morale, or is seen. Gates (`rules/outcomes.json`
`harness.gates.combat`): effect rate ≥ 0.95 (lower bound ≥ 0.90), failures that leave a mark ≥ 0.90, later used or
referenced ≥ 0.60, used in the log ≥ 0.40, ≥ 4 effect types, 0 reversals, median turns to first use ≤ 10, ≥ 100 adjudicated
exchanges. The effect kinds are defined in `rules/outcomes.json`; the harness reports PENDING until the build exists, and
combat stage 1 adds its outcome player (a `combat` category in `players.CATEGORIES`).

### 2.7 Magic (defined now; gates block magic F1)

Meaningful outcome (`outclass_ai_dungeon_v1.md` §6, combat §15): an `invoke` spends a canon resource track (strain),
validated against the world's framework entity in canon, and compiles through the core to existing carriers (damage,
condition, terrain, morale, knowledge); over-casting leaves conditions (failure uses the injury system); a spell invented in
play becomes a project, then a precedent. Gates: effect rate ≥ 0.90, failures that leave a mark ≥ 0.80, later used or
referenced ≥ 0.50, ≥ 3 effect types, 0 reversals, strain spent on every invoke (to be added as a magic-specific gate at F1).

## 3. The outcome harness

`benchmarks/quality/` extended (not duplicated): one scripted **outcome player** per category (`players.CATEGORIES`) that
tries varied creative actions of its category and, like a person, comes back to use what came of them (an explorer runs for
it and searches where it found something, moving on when a place is picked clean; a crafter checks the pack and gives what
it made; a persuader buys from whoever it bargained with; a trader buys what it can afford and eats it; a befriender returns
to the same few people). Players see only what a person at the table sees (`View`, including what they just read).

`benchmarks/quality/outcomes.py` (pure, crafted-session unit tests) reads the session record: per act its typed effects
(the PC's own, never ambient ticks), whether a failure left a mark, later use by four channels (cause link, id in a later
payload, its goods used, the person acting toward the PC outside the PC's own act, including trust changing the odds of a
later roll and an injury's audited roll modifier), later reference (the engine's facts naming the find, the thing, or the
bond), distinct effect types, time to first use, and reversals. Acts the interpretation layer misread as talk, and open
acts only the offline placeholder answered, are counted and listed but are not adjudications of the category (they belong
to AG-1 and the referee model).

    python3 -m benchmarks.quality.run_outcomes --out /tmp/oh              # 6 seeds x 5 categories x 70 turns, ~90 s
    python3 -m benchmarks.quality.run_outcomes --compare before.json after.json

The report is byte-identical for the same code, seeds and turns. It is an offline proxy: it can fail a build, it cannot pass
quality (human rubric Q4a in `gameplay_quality_v1.md` §6 still applies).

## 4. Gate table (offline proxy, seeds o1-o6, 70 turns per session)

Before: the 4bb3a39 runtime played by the same players and measured by the same harness
(`benchmarks/quality/outcome_baseline_4bb3a39.{json,md}`). After: 4bb3a39 with this batch
(`benchmarks/quality/outcome_after_ag3.{json,md}`). Point estimate [Wilson 95%] (k/n).

| Category | Typed persistent effect (≥ 0.80, LB ≥ 0.70) | Failures leave a mark (≥ 0.60, LB ≥ 0.45) | Later used or referenced (≥ 0.50, LB ≥ 0.40) | Later used, event log (≥ 0.25) | Types (≥ 3) | Reversal (0) | Median turns to use (≤ 20) | Verdict |
|---|---|---|---|---|---|---|---|---|
| exploration, before | 0.112 [0.07, 0.19] (12/107) | 0.170 [0.09, 0.30] | 0.500 [0.25, 0.75] (6/12) | 0.500 | 6 | 0 | 5.5 | FAIL |
| exploration, after | **0.865 [0.80, 0.91] (115/133)** | **0.797 [0.68, 0.88]** | **0.835 [0.76, 0.89]** | **0.704** | 12 | 0 / 115 | 6.0 | **PASS** |
| crafting, before | 0.000 [0.00, 0.02] (0/224) | 0.000 | n/a | n/a | 0 | n/a | n/a | FAIL |
| crafting, after | **1.000 [0.98, 1.00] (217/217)** | **1.000 [0.94, 1.00]** | **0.889 [0.84, 0.92]** | **0.562** | 5 | 0 / 217 | 3.0 | **PASS** |
| persuasion, before | 0.347 [0.29, 0.41] (87/251) | 1.000 | 0.563 [0.46, 0.66] | 0.092 | 2 | 0 | 12.0 | FAIL |
| persuasion, after | **1.000 [0.98, 1.00] (247/247)** | 1.000 [0.94, 1.00] | **0.875 [0.83, 0.91]** | **0.506** | 6 | 0 / 247 | 2.0 | **PASS** |
| trade, before | 0.979 [0.89, 1.00] (47/48) | not gated | 0.851 [0.72, 0.93] | 0.468 | 2 | 0 | 5.5 | FAIL (sample 48 < 60, 2 types) |
| trade, after | 0.873 [0.81, 0.92] (124/142) | not gated | 0.879 [0.81, 0.93] | 0.532 | 3 | 0 / 124 | 3.0 | **PASS** |
| relationships, before | 0.466 [0.40, 0.53] (108/232) | 0.366 [0.24, 0.52] | 0.454 [0.36, 0.55] | 0.046 | 4 | 0 | 7.0 | FAIL |
| relationships, after | **0.862 [0.81, 0.90] (219/254)** | **0.636 [0.49, 0.76]** | **0.635 [0.57, 0.70]** | 0.242 [0.19, 0.30] | 10 | 0 / 219 | 2.0 | **FAIL on one gate** |
| combat | defined (§2.6) | | | | | | | PENDING, blocks combat stage 1 |
| magic | defined (§2.7) | | | | | | | PENDING, blocks magic F1 |

Relationships misses "later used in the event log" (0.242 < 0.25; the other seven gates pass). Most unused relationship
effects are repeated same-day help or gifts to the same person: the D9 daily cap correctly lets them build nothing new, so
only the coin moves. Bonds are used in the log when the person later acts (kindness once fond over two days, a good turn
kept) and when trust changes later odds; they are shown again in 0.64 of acts (stance in speech, the bond clause in facts).
The threshold was set before measuring and is not lowered here; the staged plan (§6) names the mechanics that would close
it. Not counted as adjudicated (listed in the reports): acts the interpretation layer took as talk (exploration 11,
relationships 20 of 274) and open acts only the offline placeholder answered (exploration 21). Narration failures: 2 of
2,100 turns (both a validator reading a sentence as the PC acting; see the record).

## 5. What was built (smallest set that makes outcomes matter)

- **Effect core (`runtime/effects.py`, additive):** ops `place.feature`, `knowledge.overhear`, `knowledge.tell`,
  `knowledge.witnessed`, `resource.gather`, `item.make`, `commitment`, `commitment.keep` (kept in `AG3_SHAPES`, apart from
  the E1 algebra), the optional `via` citation and `tool_item`, and builders for the world acting on its own (`kindness`,
  `follow_through`, `gossip`, `hand_item`). CC-1..5 stay green; the legacy profile is untouched (CC-2).
- **New kind `make`** (a made thing entering its maker's pack): `project.py` handler, `INVENTORY_KINDS`, schema enum, the
  referee ledger list in `rules/agency.json`. New events only: `rules_version` changes, SEMANTICS unchanged, golden files
  unchanged.
- **Router (`runtime/outcomes.py`):** one call in `mechanics._attempt` after the roll; `mechanics._buy` (price breaks,
  favours thrown in) and `mechanics._give` (handing over a single thing).
- **Read side:** `place.fixtures` lists finds the PC knows and things built there; `relationships.bond_triggers` adds custom;
  `autonomy.settle` adds follow-through, kindness and grudges.
- **Rules:** `rules/outcomes.json` (features by kind of place, crafts by verb, persuasion aims, commitments, gates).

## 6. Staged plan for what is not done

1. Interpretation (AG-1 owner): "I eavesdrop on ...", "I tell a story for ..." read as talk; a sell verb; room offer
   acceptance by "yes".
2. Referee model path (E2): open attempts ("I follow the gutter") get typed effects through the same core.
3. Projects on the quest graph (D3, E2): long crafting and building as threads with milestones.
4. Turn engine (shared file): beats for world-initiated events at the PC's place (kindness, follow-through, gossip) so they are
   narrated in the turn they happen; the shorter walk along a found way in `_move`.
5. Rest act: eating made food.
6. Combat stage 1 and magic F1: build against §2.6 and §2.7 and run their outcome players.
7. Relationships, to close the last gate: reciprocity for gifts (a person already fond who is given more owes a good turn:
   a commitment of the NPC, kept later), coordinated with AG-1 and the recall fixtures that assume no NPC ever gives the PC
   anything; gift reactions scaled by value; respect lost changing whether help is accepted.
