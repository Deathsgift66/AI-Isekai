# Outclass Voyage v1: competitive analysis and regression family

Status: approved by the owner on 2026-11-05 (offline design, documentation, tests and implementation only). Companion to
`outclass_ai_dungeon_v1.md`; that document's waves, gates and acceptance matrix govern implementation. This document adds
the Voyage-specific analysis and the VOY regression family (§6), which is also listed in that matrix.

Objective (owner): we are not building an AI Dungeon or Voyage clone. We are building a genuinely persistent fantasy world
where players can attempt creative actions, characters behave like believable individuals, history matters, mechanics are
consistent and consequences are permanent. Player experience outranks feature count.

## 1. Evidence grading

Nothing below has been verified hands-on by us. Every claim about Voyage carries a grade:

| Grade | Meaning |
|---|---|
| A | Latitude's own statement (press release, store listing, CEO quote). States intent or marketing, not measured behaviour |
| B | Reported consistently by several independent outlets (mostly restating A) |
| C | One independent third-party reviewer's hands-on report |
| D | A competitor's marketing post |

A weakness graded C or D is an allegation. It may motivate a regression test (we must not have the failure ourselves); it
must never be presented as an established fact about Voyage.

## 2. What Voyage is (as of 2026-11-05)

| Claim | Grade |
|---|---|
| Unveiled 21 April 2026 in expanded beta; opened to everyone 26 August 2026 on iOS, Android and the web; still open beta, 1.0 pointed at early 2027 | A, B |
| A "World Engine" keeps world state separate from AI narration, tracking health, inventory, currency, geography, relationships and long-term consequences | A, B |
| Skill checks against stats; a failed roll cannot be argued into a success; hit points, positioning and permadeath tracked as state; the next character inherits the world | A (store listing), C |
| Abilities unlock from bosses and quests; game-master personalities from cozy to hardcore | A, C |
| Studio: conversational world builder; quests triggered by reaching a place or a value changing; custom resources; music and art; inside Latitude's fixed ruleset | A, C |
| Multiplayer: free public servers, parties up to 8; private co-op up to 4 (host's allowance only); DM Mode | C |
| Native mobile, voice narration, Visual Novel Mode, scene art; Latitude models plus Google Gemini/Gemma for some features | A, B |
| One subscription covers Voyage and AI Dungeon: Journey $14.99, Legend $29.99, Mythic $49.99, Ultimate $99.99 per month, plus hidden tiers; "unlimited core play" on paid plans; better memory only on the top two plans | C (earlier press coverage gave $15/$30/$50) |
| Review score 4.4/5 (NPC fidelity 5, determinism 5, memory 4.25, mechanics 4, agency 3.5); combat called the best the reviewer had played in an AI RPG | C |

## 3. Reported weaknesses (allegations, not facts)

| ID | Reported failure | Grade | Our structural defence |
|---|---|---|---|
| V1 | Engine rewrites the player's dialogue, adds gestures they did not choose; a misread lie puts a different meaning in the character's mouth | C | The runner renders the PC's words and actions; narration never writes canon; lies are the PC's claims |
| V2 | A charge recorded the turn after the player refused to pay | D | Authorisation ledger; costs only through accepted offers |
| V3 | A bare "Yes." read as acceptance | D | Offers accepted by id; `pending_confirm` bound to head and place; consent precision gate |
| V4 | A payment applied twice when the story retold it | D | Event-sourced canon; narration cannot emit events |
| V5 | Inventory and equipment drift over long campaigns | C, D | Inventory projected from events; long-campaign conservation check |
| V6 | Custom mechanics faked by renaming a resource bar | C | Typed effects (effect core, Compiler, house rules) |
| V7 | Memory depth sold by tier | C | Index-based recall; no tier-dependent memory |
| V8 | Positioning only in prose, no tactical structure | C | Combat spec: range bands and terrain as state |

"Our structural defence" is a design claim until the VOY tests (§6) pass on an integrated commit.

## 4. Head to head

| Area | Voyage | Isekai (1dcce21) | Honest edge |
|---|---|---|---|
| Shipped product, players | yes (beta) | command-line runtime, no players | Voyage |
| Multiplayer | yes | none | Voyage |
| Combat | built, well reviewed (C) | spec only (`combat_system_v1.md`) | Voyage |
| Quests | Studio triggers | spec only (`quest_engine_v1.md`) | Voyage |
| Creator tools | Studio | planned (Compiler, Author Mode) | Voyage |
| Audio, images, mobile | yes | no | Voyage |
| Unauthorised state changes | reported failures (D) | 0 on the sealed set at 1dcce21; hash-chained ledger | Isekai by design; to be proven by VOY |
| Player agency / dialogue fidelity | reported puppeting (C) | words rendered verbatim | Isekai by design; to be proven by VOY-1 |
| Long-run conservation | reported drift (C) | conservation checked by the long-campaign scorer | to be confirmed at 120k/190k |
| Memory | 4.25 in one review (C) | sealed free recall 23/50 | Voyage on current evidence |
| NPC lives, knowledge separation | strong NPC voice (C) | off-screen lives, factions, rumours, knowledge separation | unmeasured |
| Legacy after death | next character inherits the world (C) | heir, estate with debts (D1), kin, chronicle, keepsakes | Isekai on depth |
| Verifiable history | not claimed | event-sourced, hash-chained, replayable | Isekai |
| Price per turn | "unlimited core play" at $14.99 (C) | 1,050 turns at $14.99; free local play after exhaustion | Voyage on the headline |

## 5. Plan

Mapped onto the waves of `outclass_ai_dungeon_v1.md` §11; nothing here adds infrastructure or paid work.

1. **VOY regression family** (Wave 1): §6. Makes the differentiator measurable.
2. **Interpretation and recall first** (Wave 1, owner directive): threat/insult recognition beyond 46%, free recall of
   witnessed events, NPC location knowledge, speech never executed as action. New systems built on unreliable
   interpretation or recall magnify the problem.
3. **First-class deception** (item 2, Wave 2-3): a lie is rendered verbatim, stored as a claim with a truth value, believed
   per NPC knowledge, with consequences when caught.
4. **Combat stages 1-2 early** (Wave 2): hard but fair, preparation matters, no talking out of a lost fight; plus surrender,
   flight, incapacitation (D4), lasting injuries, morale, range bands and terrain as state.
5. **Legacy as a showcase**: surface heir, estate, kin, rumours of the dead and the chronicle at death and succession.
6. **Open rules**: Compiler and house rules give creators typed resources and effects (V6).
7. **Auditable absence** (D2): a deterministic "while you were away" with every item traced to its event.
8. **Pricing** (owner decision, nothing changed): "unlimited core play at $14.99" is Voyage's strongest commercial point;
   our free local play after exhaustion is an unlimited baseline; memory must not vary by tier (VOY-7).
9. **Not now**: public servers, images, video, mobile apps (need infrastructure or paid services). Private co-op for 2-4
   players in one persistent world is a design-only note under item 6.
10. **Game-master personality** conflicts with "no onboarding questions": default personality, changeable later by command
    or in-fiction, recorded as an auditable event.

## 6. VOY regression family

Rules: generators independent of the repository's existing fixtures; oracles from raw SQL over the event log, chain and
account ledger, never from the runtime helpers under test; an adversarial scripted narrator that retells payments, invents
player gestures and speech and restates offers; each test names its VOY id and pass/fail criterion. Evidence status of
every row: the competitor failure is reported, unverified; the row tests that **we** do not have it.

| ID | Requirement | Type | Oracle | Pass criterion | Run |
|---|---|---|---|---|---|
| VOY-1 | Dialogue fidelity and player agency: the PC's words and actions are what the player typed (or the runner's deterministic rendering); narration adds no PC gesture, movement or line to canon; a lie is stored as the PC's claim unaltered | adversarial, property | event log PC rows vs input; claims table | 0 altered or invented PC words/actions in canon over the generated corpus | offline |
| VOY-2 | Refusal: after the player refuses a cost, no charge on that or later turns without a new accepted offer | adversarial | money ledger from raw events; authorisation ledger | 0 charges after refusal | offline |
| VOY-3 | Consent: a bare or ambiguous assent with several offers pending, or with an unrelated question, binds nothing without disambiguation | adversarial | open items, ledger | 0 bindings without an unambiguous accepted offer id | offline |
| VOY-4 | No double transaction: narration that retells or restates a payment changes nothing | adversarial narrator | money and item ledger | every transaction applied exactly once | offline |
| VOY-5 | Inventory and money conservation over long campaigns | property, long run | recomputed from events | 0 drift; 0 negative inventories; 0 value created outside rules | offline (long variants heavy) |
| VOY-6 | Narration cannot create resources, mechanics or stats | adversarial narrator | canon state | 0 entities or attributes created by narration | offline |
| VOY-7 | Memory does not depend on pricing tier | policy, static and runtime | rules/account.json, rules/pricing.json, recall results per tier | identical recall across tiers | offline |
| VOY-8 | Positioning is structured state in combat | placeholder | combat events | range band and terrain present in every combat resolution | pending combat stage 1 (skipped, not xfail) |

Test names and baseline results are added here when the VOY batch merges. A failing VOY row is a finding: it stays as a
strict xfail with a named owner until fixed, and blocks release gate A.

## Sources

- Latitude press release, 26 Aug 2026 (via Morningstar/PR Newswire): https://www.morningstar.com/news/pr-newswire/20260826la34640/latitude-opens-voyage-to-everyone-introducing-the-second-generation-of-ai-roleplay
- Latitude press page: https://latitude.io/press
- TechCrunch, 21 Apr 2026: https://techcrunch.com/2026/04/21/voyage-is-an-ai-rpg-platform-for-creating-custom-gaming-worlds-with-ai-generated-npc-interactions
- GamesBeat: https://gamesbeat.com/latitude-launches-ai-game-voyage/
- Runtime Wire: https://runtimewire.com/article/latitude-opens-voyage-ai-roleplay-world-engine
- Arcanum RPGs review: https://arcanumrpgs.com/blog/voyage-review/
- Arcanum RPGs guide: https://arcanumrpgs.com/blog/voyage-guide/
- Branching Skies (competitor marketing): https://branchingskies.com/blog/voyage-alternatives-curated-narrative-2026
