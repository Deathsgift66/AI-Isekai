# Persistent Isekai: Implementation Spec

> **Status: normative for algorithms, prompts and the event contract rationale; superseded in four places.** Superseded: the repository layout in section 0 (the real layout is in `docs/systems/00_architecture.md` section 4 and `docs/systems/INSTRUCTIONS.md`), the event kind list in section 2 (truth is `runtime/schemas/event.schema.json` and `HANDLERS` in `runtime/project.py`), git worktree staging in section 4 (the store commits in one SQLite transaction; see `00_architecture.md` section 1), and the M3 tickets in section 14 (replaced by the phase documents `docs/systems/NN_*.md` and `docs/systems/STATUS.md`).

Nov 1, 2026 · @Jon

Companion to [Design v3](Design_v3.md). Where v3 says what, this says how: schemas, algorithms, prompts, tool definitions and acceptance tests. Code blocks marked *verified* ran in this session (reference modules `codes.py`, `frames.py`, `knows.py`, `prose_checks.py`).

## 0. Conventions and repository layout

- **Language:** Python 3.12, standard library plus `zstandard`, `cryptography`, `jsonschema`, `anthropic`. No ORM; SQL is written out. Data formats are language-neutral (JSON, YAML, Markdown, SQL) for a later TypeScript port.
- **IDs:** entity IDs `TYPE-NNNNNN`; atom codes `§xxxxc` (section 3); event sequence numbers are the campaign-wide integer `seq`.
- **Time:** `t` is integer game minutes since campaign epoch. Real time is never stored on canon except `recorded_at` on events.
- **Determinism:** every projector, renderer and checker is a pure function of canon and config. Model calls happen only in the Resolver, Narrator, NPC voice, intent fallback and batch jobs.
- **Errors:** a turn either commits whole or leaves no trace except a ledger row in state `failed` with a reason.

```
isekai/
  runtime/
    play.py            CLI entry: session lease, turn loop
    router.py          scene mode, model, output budget (§5)
    compile.py         packet compiler (§6)
    resolve.py         Resolver call, roll/recall tool loop (§7)
    narrate.py         Narrator and NPC voice calls (§7)
    validate.py        invariants, citations, agency, naming, style (§9)
    commit.py          staging, replay check, CAS commit, ledger (§4)
    project.py         event projector: applies changes, maintains atoms
    index.py           SQLite index build and incremental update (§1)
    knows.py           epistemic inheritance (§8)
    frames.py          archive frames, encryption, range reads (§10)
    mirror.py          client sync protocol (§11)
    jobs/              chapter_close.py, oracle.py, salience.py, showrunner.py, letters.py (§12)
    schemas/           event.schema.json, proposal.schema.json, narration.schema.json, record schemas
    prompts/           resolver.md, narrator.md, npc_voice.md, style_block.md, exemplars/
    templates/         stub.yaml, card.yaml (renderers per atom kind)
    tests/             unit, fixtures/, scenarios/, golden/
  rules/               mechanics.json, economy.json, calendar.json, world-rules.md, narration-rules.md
  campaign/            manifest.json, config.json, ledger.jsonl, chain.jsonl, brief.md, checkpoints/
  world/ entities/ threads/ knowledge/ narrative/ schedule/   (records: YAML front matter + Markdown)
  events/ CH-NNN/EVT-*.json (open)  CH-NNN.frames + CH-NNN.idx (closed)
  scenes/ CH-NNN/TURN-*.md (open)
  .cache/memory.db     SQLite, gitignored, rebuilt by index.py
```

**Config keys that matter** (`campaign/config.json`): `models: {resolver_default, resolver_premium, narrator_default, narrator_premium, voice_default, voice_premium, intent}`, `budget: {chapter_block_max: 3000, delta_recompile: 400, recall_per_turn: {resolver: 2, voice: 1}}`, `inner_voice: off|light`, `pace: slow|normal|fast`, `lines: [], veils: []`, `premium_turns_per_month`.

## 1. Storage schema (SQL)

The same DDL runs on SQLite (local, `.cache/memory.db`) and Postgres (hosted; add `campaign_id` as the leading column of every primary key and index). Everything here is derived from canon and rebuilt by `index.py`.

```sql
-- atoms: one row per citable fact; code is the §-less 5-char body+check
CREATE TABLE atom(
  code TEXT PRIMARY KEY, kind TEXT NOT NULL,        -- fact|edge|belief|claim|event|open_item
  subject TEXT NOT NULL, attr TEXT, value TEXT,      -- value is JSON text
  valid_from INTEGER NOT NULL, valid_to INTEGER,     -- game minutes
  rec_from INTEGER NOT NULL, rec_to INTEGER,         -- event seq
  event_seq INTEGER NOT NULL, salience INTEGER DEFAULT 0,
  zoom INTEGER DEFAULT 1, usage REAL DEFAULT 0,      -- adaptive salience state
  supersedes TEXT, anchor TEXT);                     -- prior code; sensory anchor (<=40 chars)
CREATE INDEX atom_open ON atom(subject, attr) WHERE valid_to IS NULL AND rec_to IS NULL;
CREATE INDEX atom_time ON atom(subject, valid_from);

CREATE TABLE competitor(code TEXT, other TEXT, PRIMARY KEY(code, other));  -- mutually exclusive atoms

CREATE TABLE entity(id TEXT PRIMARY KEY, type TEXT, name TEXT, short TEXT, pronoun TEXT,
  tier TEXT, status TEXT, home_loc TEXT, loc TEXT, faction TEXT, isolated INTEGER DEFAULT 0,
  salience REAL DEFAULT 0, mood TEXT, mood_t INTEGER, rev INTEGER, card_cache TEXT);
CREATE TABLE alias(alias_norm TEXT, entity_id TEXT, scope_loc TEXT, valid_from INTEGER, valid_to INTEGER,
  PRIMARY KEY(alias_norm, entity_id, valid_from));
CREATE TABLE descriptor(entity_id TEXT, tag TEXT, PRIMARY KEY(entity_id, tag));   -- 'red-haired','guard','north gate'

CREATE TABLE edge(src TEXT, type TEXT, dst TEXT, weight REAL, valid_from INTEGER, valid_to INTEGER,
  rec_from INTEGER, rec_to INTEGER, event_seq INTEGER, visibility TEXT, code TEXT,
  PRIMARY KEY(src, type, dst, valid_from)) WITHOUT ROWID;
CREATE INDEX edge_rev ON edge(dst, type, src) WHERE valid_to IS NULL;

CREATE TABLE relationship(a TEXT, b TEXT, affection INTEGER, trust INTEGER, respect INTEGER, fear INTEGER,
  resentment INTEGER, reasons TEXT, first_seq INTEGER, last_seq INTEGER, count INTEGER, PRIMARY KEY(a, b));

CREATE TABLE claim(id TEXT PRIMARY KEY, statement TEXT, truth TEXT, sensitivity TEXT, about TEXT, derived_from TEXT);
CREATE TABLE belief(holder_id TEXT, claim_id TEXT, stance TEXT, slant TEXT, confidence REAL,
  source_kind TEXT, source_event INTEGER, valid_from INTEGER, valid_to INTEGER, code TEXT,
  PRIMARY KEY(holder_id, claim_id, valid_from));
CREATE TABLE group_claim(group_id TEXT, claim_id TEXT, valid_from INTEGER, valid_to INTEGER, PRIMARY KEY(group_id, claim_id, valid_from));
CREATE TABLE place_claim(loc_id TEXT, claim_id TEXT, variant_id TEXT, arrived_t INTEGER, PRIMARY KEY(loc_id, claim_id));
CREATE TABLE membership(entity_id TEXT, group_id TEXT, valid_from INTEGER, valid_to INTEGER, PRIMARY KEY(entity_id, group_id, valid_from));

CREATE TABLE event(seq INTEGER PRIMARY KEY, id TEXT, turn INTEGER, t_start INTEGER, t_end INTEGER, kind TEXT,
  loc TEXT, salience INTEGER, summary TEXT, rules_version TEXT, chapter INTEGER, code TEXT);
CREATE TABLE event_entity(entity_id TEXT, seq INTEGER, role TEXT, PRIMARY KEY(entity_id, seq)) WITHOUT ROWID;
CREATE TABLE thread_event(thread_id TEXT, seq INTEGER, PRIMARY KEY(thread_id, seq));

CREATE TABLE open_item(id TEXT PRIMARY KEY, kind TEXT,                 -- promise|debt|deadline|plant|complication
  holder TEXT, counterparty TEXT, due_t INTEGER, trigger TEXT, status TEXT, wording TEXT, event_seq INTEGER, code TEXT);
CREATE TABLE schedule(id TEXT PRIMARY KEY, due_t INTEGER, prereq TEXT, cancel_if TEXT, effects TEXT,
  interruptible INTEGER, visibility TEXT, status TEXT);

CREATE TABLE location_visit(loc_id TEXT PRIMARY KEY, last_seq INTEGER, last_t INTEGER);
CREATE TABLE manifest(turn INTEGER, atom_code TEXT, zoom INTEGER, score REAL, step INTEGER, cited INTEGER DEFAULT 0,
  PRIMARY KEY(turn, atom_code));                                           -- open chapter only
CREATE TABLE near_miss(turn INTEGER, atom_code TEXT, input_span TEXT);
CREATE TABLE frame_index(chapter INTEGER, seq INTEGER, kind INTEGER, offset INTEGER, length INTEGER, crc INTEGER,
  PRIMARY KEY(chapter, seq, kind));

CREATE VIRTUAL TABLE fts USING fts5(entity_id UNINDEXED, names, aliases, title, body,
  content='', contentless_delete=1, tokenize="unicode61 tokenchars '-_§'");
CREATE VIRTUAL TABLE fts_names USING fts5(entity_id UNINDEXED, names, tokenize='trigram', detail='none');
```

**Rules.** `atom.value` for single-valued attributes closes the previous open row on write (projector sets `valid_to`, `rec_to`, inserts `competitor` pairs). Multi-valued attributes close only by explicit event. `relationship` is a projection of `relate` events; its `reasons` holds the top three contributing event codes per axis as JSON. `entity.card_cache` holds the rendered L2 card and is invalidated by any atom change on that subject. FTS weights at query time: `bm25(fts, 0, 10, 8, 4, 1)`.

## 2. Event contract

Every event validates against `event.schema.json` before staging. The projector is a dispatch table from `kind` to a pure function `(state, event) -> state'` that also emits atom rows.

```json
{
  "$id": "event.schema.json", "type": "object", "additionalProperties": false,
  "required": ["id","seq","turn","t_start","t_end","kind","participants","changes","visibility","rules_version","recorded_at"],
  "properties": {
    "id": {"pattern": "^EVT-[0-9]{6}$"}, "seq": {"type":"integer","minimum":0}, "turn": {"type":"integer"},
    "t_start": {"type":"integer"}, "t_end": {"type":"integer"},
    "kind": {"enum": ["move","transfer","consume","damage","heal","learn","tell","relate","promise","fulfil",
             "break_promise","create_entity","author","develop","status_change","thread_update","schedule",
             "cancel_schedule","roll","time_pass","correction","complication"]},
    "location_id": {"type":"string"},
    "participants": {"type":"array","items":{"type":"object","required":["id","role"],
                     "properties":{"id":{"type":"string"},"role":{"enum":["actor","target","witness","mentioned"]}}}},
    "changes": {"type":"array","items":{"type":"object","required":["entity","path","op","before","after"],
                "properties":{"entity":{"type":"string"},"path":{"type":"string"},"op":{"enum":["set","add","remove","inc"]},
                              "before":{},"after":{}}}},
    "causes": {"type":"array","items":{"pattern":"^§[0-9a-hj-km-np-tv-z]{5}$"}},
    "salience": {"type":"integer","minimum":0,"maximum":5}, "anchor": {"type":"string","maxLength":40},
    "visibility": {"enum":["public","local","private","secret"]},
    "summary": {"type":"string","maxLength":160},
    "payload": {"type":"object"},
    "rules_version": {"pattern":"^[0-9a-f]{12}$"}, "recorded_at": {"type":"string","format":"date-time"}
  }
}
```

**Per-kind payloads** (validated by a sub-schema selected on `kind`):

| Kind | Payload | Projector effect |
| --- | --- | --- |
| `move` | `{entity, from, to, mode}` | Closes `loc` atom, opens new; `location_visit` if entity is PC |
| `transfer` | `{item or itype, qty, from, to}` | Owner atoms; conservation check sums to zero |
| `tell` | `{speaker, listener, claim_id, stance_asserted, verbatim?}` | `belief` row for listener (route `told_by`), slant from listener psychology; `wording` to open\_item if a promise |
| `learn` | `{entity, claim_id, route, source_event?, inferred_from?}` | `belief` row; `inferred_from` codes must be held by entity |
| `relate` | `{a, b, axis, delta, reason_code}` | `relationship` axis clamped to ±3; recovery cap: a positive delta on an axis cannot exceed half the largest negative delta in the last 50 events on that axis |
| `promise` | `{holder, counterparty, wording, due_t?, trigger?}` | `open_item(kind=promise)`; verbatim wording |
| `complication` | `{trigger, sketch, source_roll_code}` | `open_item(kind=complication)` + `schedule` row |
| `author` / `develop` | `{entity, section, patch or text, retcon?}` | Prose change; `develop` on an ability checks per-chapter cap |
| `correction` | `{target_code, field, from, to, reason}` | New atom superseding target; dependency scan job queued |
| `roll` | `{check, difficulty, mods:[{src_code, value}], dice, band, seed}` | None; audit only |

*Implementation notes (M1, `runtime/project.py`):* `promise` and `complication` payloads carry explicit `id` (`OI-NNNNNN`) and `complication` a `schedule_id` (`SCH-NNNNNN`) so later events can address them; `fulfil`/`break_promise` take `{item_id}`, `schedule` takes `{id, due_t, effects}`, `cancel_schedule` takes `{id}`. Payload attributes are checked against `changes`, which remain the only writes to entity attributes. Recovery cap is `max(1, floor(|largest negative| / 2))`. `author` over existing text requires `retcon: true`.

**Projector contract.** `apply(state, ev)`: for each change, assert `read(state, change.entity, change.path) == change.before` else raise `StaleWrite`; write `after`; emit atom rows with `valid_from=ev.t_start`, `rec_from=ev.seq`, `event_seq=ev.seq`. `rules_version = sha256(mechanics.json + economy.json + project.py source)[:12]`. Replay from a checkpoint loads the rules bundle matching each event's `rules_version` from `rules/history/`.

## 3. Canon codes

A code is `§` + four base32 characters (counter) + one Luhn mod-32 check character. Alphabet `0123456789abcdefghjkmnpqrstvwxyz` (no i, l, o, u). Four characters cover 1,048,576 atoms per campaign; the counter is `campaign/manifest.json: atom_counter`, allocated inside the commit transaction.

```python
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"; IDX = {c: i for i, c in enumerate(ALPHABET)}

def luhn32(body):
    factor, total = 2, 0
    for ch in reversed(body):
        add = IDX[ch] * factor
        total += add // 32 + add % 32
        factor = 1 if factor == 2 else 2
    return ALPHABET[(32 - total % 32) % 32]

def encode(n):            # n < 32**4
    body = "".join(ALPHABET[(n >> s) & 31] for s in (15, 10, 5, 0))
    return "§" + body + luhn32(body)

def decode(code):         # raises ValueError on shape, alphabet or check failure
    body, check = code[1:5], code[5]
    if code[0] != "§" or len(code) != 6 or luhn32(body) != check: raise ValueError
    return sum(IDX[c] << s for c, s in zip(body, (15, 10, 5, 0)))
```

*Verified:* 62,000 single-character substitutions, 100% caught; 1,552 adjacent transpositions, 99.87% caught; an invented code such as `§abcde` fails the check.

**Validity rule.** `decode` only proves the code is well formed. A cited code is accepted when it also appears in `turn.shown` (the set of codes rendered into this turn's packet) or `turn.recalled` (returned by `recall` this turn). Both sets are kept in the runner per turn; the validator rejects anything else with reason `code_not_shown`.

**Rendering.** Codes appear in packets without spaces (`§k3f9q`). The Narrator never emits codes into prose; it cites them in the `assertions` array only. The runner strips any stray `§` token from rendered prose.

## 4. Turn transaction and commit protocol

**Ledger.** `campaign/ledger.jsonl`, one row per request: `{request_id, base_rev, state, sha, scene_path, started_at, finished_at, reason}` with `state ∈ received | resolved | narrated | committed | delivered | failed`. Before any work, the runner looks up `request_id`: `committed` or `delivered` returns the stored scene; `received`–`narrated` older than 120 s is treated as abandoned and restarted; anything else is a duplicate in flight and is rejected.

**Lease.** One runner per campaign holds `campaign/.lease` (`{owner, expires_at}`) renewed every 60 s, expiring after 10 idle minutes. The CAS at commit still protects against a second writer.

```python
def play_turn(campaign, request_id, text):
    led = ledger.get(request_id)
    if led and led.state in ("committed", "delivered"): return scenes.load(led.scene_path)
    ledger.put(request_id, state="received", base_rev=campaign.head)
    intent = parse_intent(text, campaign)                       # §5; may return Clarify(question)
    if isinstance(intent, Clarify): return intent                 # no turn consumed
    fired = scheduler.fire_due(campaign, until=intent.t_estimate) # injected events, may set intent.interrupted
    mode, model, budget = router.decide(campaign, intent)         # §5
    packet = compiler.build(campaign, intent, mode)               # §6; records turn.shown
    with staging(campaign) as st:                                 # worktree (git) or SAVEPOINT (postgres)
        proposal = resolver.run(packet, model, tools=[roll, recall]) if mode in (FULL, HARD) else code_resolve(intent, mode)
        outcome  = mechanics.apply(st, proposal)                  # events staged, bounds enforced
        validate.state(st, outcome, packet)                      # invariants + citations; raises Reject
        perc     = perception.filter(st, outcome)
        prose    = narrate.run(perc, mode, model, budget)         # tagged segments, stop sequence
        prose    = validate.prose(prose, packet, perc)            # agency, naming, style; repairs or regenerates once
        canon.append(st, outcome.events + prose.detail_events)   # new_details -> author events
        replay.check(st)                                          # staged events over base reproduce staged records
        chain.extend(st, outcome.events, prose.text)              # sha256(prev_hash + events + scene)
        sha = st.commit()
    if not cas(campaign.head_ref, expected=led.base_rev, new=sha):
        st.discard(); ledger.put(request_id, state="failed", reason="base_moved"); raise Retry
    ledger.put(request_id, state="committed", sha=sha, scene_path=prose.path)
    deliver(prose); ledger.put(request_id, state="delivered")
    telemetry.write(turn_record)                                  # §13
```

**Staging.** Local: `git worktree add` on a temp branch from `base_rev`; commit; `git update-ref refs/campaign/head <new> <expected>` is the CAS. Hosted: one Postgres transaction; `UPDATE campaign SET head=$new, rev=rev+1 WHERE id=$c AND head=$expected` returning a row is the CAS.

**Hash chain.** `campaign/chain.jsonl` rows `{turn, prev, hash}` with `hash = sha256(prev || canonical_json(events) || scene_text)`. `/verify` recomputes from the last checkpoint; the client mirror stores the chain too, so the player can verify offline.

**Streaming.** `narrate.run` streams tokens to the client flagged `pending: true`; the client renders them grey. On `delivered`, the server sends `{final: true, turn, hash}`; on regeneration it sends `{replace: true}` with the new text and a one-line notice.

**Failure table**

| Failure | Where | Response |
| --- | --- | --- |
| Resolver JSON invalid | `resolver.run` | One repair call with the schema error; then `failed: resolver_schema` |
| `Reject` from state validation | `validate.state` | Up to 2 revision calls with reasons; then fail |
| Prose violation | `validate.prose` | Span repair; else regenerate once; else truncate to last valid beat |
| `max_tokens` hit before stop marker | `narrate.run` | Continue once from cut; else truncate; never charged |
| CAS fails | commit | Discard, reload head, ask client to resubmit (idempotent on request\_id) |
| Crash after commit | any | Next `play_turn` with same request\_id delivers stored scene |

## 5. Router: scene mode, model and output budget

**Intent parsing.** `parse_intent` tries rules first: a verb table (`go|walk|ride|travel → move`, `buy|purchase → buy`, `ask|tell|say|"…" → talk`, `attack|strike|draw → fight`, `wait|rest|sleep → wait`, …), target resolution through `alias` scoped by current location then region then global, pronouns through the focus stack (ranked entities of the last 3 scenes), and descriptions through `descriptor` AND-matched and filtered by location. Rules handle the input when exactly one parse scores above 0.8; otherwise Haiku parses with the same output schema. Two targets with material impact (combat, trade, secret) return `Clarify`.

**Scene mode decision** (first rule that matches wins):

| Order | Condition | Mode |
| --- | --- | --- |
| 1 | Scene flagged `lethal`, or intent reveals a claim with `sensitivity=secret`, or thread with heat ≥ 4 resolves, or participant is a major NPC with `trust ≤ −2` and intent is confrontational | Hard |
| 2 | ≥ 2 NPC participants, or a named foe, or any check required by mechanics for this verb | Full |
| 3 | Verb `fight` and all foes are extras | Skirmish |
| 4 | Verb `talk` with exactly one NPC, no check verb (\`persuade | lie |
| 5 | Verb in \`move | buy |
| 6 | Otherwise | Full |

Conversation exits to Full for one turn when the parsed verb is a check verb, a `guarded` claim is requested, a physical action appears, or presence changes; it returns to Conversation on the next qualifying turn without recompiling the scene block.

**Model choice.** `premium = (mode == HARD) or (plan.premium_budget_left and mode == FULL and (new_scene or thread_heat >= 3))`. Resolver: `resolver_premium` if premium else `resolver_default`. Narrator and voice: per plan (`Legend` uses premium voice and narrator on Conversation and Full; others only when `premium`). Premium turns decrement `plan.premium_budget_left`.

**Output budget.**

```python
def output_budget(mode, novelty, player_len, tension, pace):
    base = {LIGHT: 60, CONVERSATION: 90, SKIRMISH: 90, FULL: 160, HARD: 220}[mode]       # tokens
    nov  = min(1.0, (novelty.state_changes * 0.15 + novelty.new_facts * 0.1 + novelty.new_entities * 0.3 + novelty.check_resolved * 0.25))
    mirror = clamp(player_len / 40, 0.6, 1.4)          # player wrote 40 tokens -> 1.0
    tens = 1.0 - 0.3 * tension                         # tense scenes shorter
    pace_k = {"slow": 0.8, "normal": 1.0, "fast": 1.3}[pace]
    tokens = base * (0.6 + 0.9 * nov) * mirror * tens * pace_k
    return int(clamp(tokens, 40, CEILING[mode]))      # CEILING: light 120, conversation 200, skirmish 180, full 420, hard 600
```

`novelty` is computed from the resolved outcome before narration. The budget sets `max_tokens`; the Narrator is also told the target in words (`about 90 words`) because models follow stated targets better than hard cutoffs.

## 6. Packet compiler

`compiler.build(campaign, intent, mode)` returns `Packet(blocks=[static, chapter, scene, delta], shown=set(codes), manifest=[...])`. Blocks map to the four cache breakpoints in order.

### 6.1 Algorithm

```python
def build(c, intent, mode):
    seeds = participants(c.scene) | intent.targets | carried_plot_items(c.pc) | top_threads(c, 3)
    near_miss_check(c, intent.text)                                   # §6.5
    must = coverage(c, seeds)                                         # dict slot -> atoms; every slot filled or 'none'
    cands = expand(c, seeds) | postings(c, seeds, intent.time_range) | fts(c, intent) # candidates with provenance step
    cands -= must.atoms()
    scored = [(score(a, c, intent), a) for a in cands if a.code not in c.scene.base_codes]
    keep = [a for s, a in sorted(scored, reverse=True) if s >= FLOOR][:MAX_CANDS]
    pre = {a for a in keep if preexpand(c, a, mode)}                  # usually recalled in this kind of scene
    body = render(must, level=L2) + render(keep, level=lambda a: L2 if a in pre or rank(a) < TOP_CARDS else L1)
    if c.scene.base is None or scene_changed(c) or c.scene.delta_tokens > 400:
        c.scene.base = compile_scene_block(c, must, body); deltas = []
    else:
        deltas = journal_delta(c.scene.base, must, body)
    static  = cached(STATIC_RULES + STYLE_BLOCK + TOOLS)            # identical across campaigns per model
    chapter = cached(c.recap + c.chapter_digest + pc_sheet(c) + relationship_index(c))[:3000 tokens]
    scene   = cached(c.scene.base)
    delta   = render_deltas(deltas) + last_scene(c) + reference_sheet(c) + focus_line(c) + intent_block(intent)
    return Packet([static, chapter, scene, delta], shown=codes_in(static, chapter, scene, delta), manifest=...)
```

**Constants:** `FLOOR = 0.35`, `MAX_CANDS = 40`, `TOP_CARDS = 6`. Expansion: edge types `member_of, owes, promised, rival_of, ally_of, located_at, carries, knows_about`; depth 1; depth 2 only through `event` or `thread` nodes; fan-out 8 per node ordered by `weight * recency`; nodes with degree > 50 contribute only edges whose far end is already a seed.

**Score** (all terms min-max normalised over the candidate set):

```latex
score = 0.25\,R + 0.20\,S + 0.10\,T + 0.20\,U + 0.15\,M + 0.10\,E
```

`R = 1/(1+hops)`, `S = salience/5`, `T = thread_heat/5`, `U = 1` if attached to an open item or plant, `M = 1` if named in input, `E = 0.995^(hours since last access)`. Weights are tuned against the golden set; never by feel.

### 6.2 Coverage contract (slots)

| Scope | Slots |
| --- | --- |
| Each participant | identity card (L2), relationship axes with PC + top reason codes, open items with PC, last meeting (L1), knowledge sheet for scene topics (§8.3), mood |
| Location | state card, occupants (L1 each), return diff if `location_visit.last_t < now - 1 day` |
| PC | state in words, pinned memories (L1), active goals, inner\_voice setting |
| Binding | every `open_item` due before `t_end + 24h`, every `schedule` row due before `t_end` |

An empty slot renders as `none` (e.g. `open items: none`) so the model never guesses whether something was omitted.

### 6.3 Rendering templates

Stubs and cards are produced by `templates/stub.yaml` and `card.yaml`, one entry per atom kind, fixed field order: code, game date, actor, verb, object, anchor.

```
stub.event.transfer:  "{code} {date} {actor} gave {object} to {target}{anchor?' · '+anchor}"
stub.event.promise:   "{code} {date} {actor} promised {target}: “{wording}”{due?' by '+due}"
stub.belief:          "{code} {holder} {stance} {claim.short} since {date}{slant?' ('+slant+')'}"
stub.open_item:       "{code} OPEN {kind} {holder}→{counterparty}: “{wording}”{due?' due '+due}"
card.npc: |
  {code} {name} ({short}, {pronoun}) · {tier}{status!='alive'?' · '+status}{loc!=home?' · at '+loc}
  →PC {axes_nondefault} [{reason_codes}]{mood?' · mood '+mood}
  goals: {goals[:2]} · voice: {voice_line}
  {secrets_guarded_count? 'guards '+n+' matter(s)'}
  knows: {knowledge_sheet_short}
```

`axes_nondefault` prints only axes ≠ 0 (`trust+2 resentment−1`). Dates render as `d212` (campaign day) in stubs and as calendar text in prose. Defaults per record type live in the static block once (`defaults: npc alive, unhurt, at home, axes 0`).

### 6.4 Packet layout

```
[static | cache 1h] rules · narration rules · style block + exemplars · tool schemas · defaults · stub legend
[chapter | cache 5m] campaign recap · chapter digest · PC sheet · relationship index (L1 per known NPC) · brief + anchors
[scene | cache 5m] location card · participant cards · knowledge sheets · binding items · reference sheet · history stubs/cards (NOW / PAST)
[delta | uncached] Δ/+/− lines · last scene text · focus line (she=NPC14; it=ITEM21) · output budget · player input · parsed intent
```

`cache_control` is placed on the last block of each cached segment. Nothing in the first three blocks contains a timestamp, turn number or token count.

### 6.5 Journal deltas and near-misses

Delta grammar, one line each: `Δ {code} {what changed} ({superseded code})`, `+ {stub}`, `− {code}`. `journal_delta` diffs the new `must + body` against `scene.base` by code and zoom level. **Near-miss:** FTS the player's input against atoms the PC holds; if a hit with BM25 rank ≤ 3 is not in `scene.base ∪ must`, write `near_miss(turn, code, span)` and add 1 to that atom's `usage`.

### 6.6 Manifest

For the open chapter, `manifest` rows `(turn, atom_code, zoom, score, step)` are written at compile time and `cited` is set by the validator. At chapter close they are dropped; `retriever_version`, `base_rev` and the parsed intent are kept in the scene front matter so any manifest can be recompiled.

## 7. Tools and prompts

### 7.1 Tool definitions

```json
{"name": "roll", "description": "Resolve one check. Call only after you have committed to difficulty and modifier sources. Returns the band only.",
 "input_schema": {"type":"object","required":["check","actor","difficulty","mods"],"properties":{
   "check":{"type":"string"},"actor":{"type":"string"},"vs":{"type":"string"},
   "difficulty":{"enum":["easy","standard","hard","extreme"]},
   "mods":{"type":"array","maxItems":4,"items":{"type":"object","required":["src","value"],
           "properties":{"src":{"pattern":"^§[0-9a-hj-km-np-tv-z]{5}$"},"value":{"type":"integer","minimum":-2,"maximum":2}}}}}}}
```

`roll` returns `{"band": "success"|"partial"|"failure", "code": "§…"}`. The runner rejects a `src` not in `turn.shown`, clamps the total to ±4, seeds with `sha256(campaign_id, request_id, check_index)`, and writes a `roll` event.

```json
{"name": "recall", "description": "Expand codes you were shown as stubs. Use before quoting exact words or numbers from the past.",
 "input_schema": {"type":"object","required":["codes","level"],"properties":{
   "codes":{"type":"array","maxItems":6,"items":{"pattern":"^§[0-9a-hj-km-np-tv-z]{5}$"}},"level":{"enum":["card","full"]}}}}
```

`recall` returns the rendered card or full text per code and adds the codes to `turn.recalled`. Codes not in `turn.shown` return `unknown code`. Per-turn cap from config.

### 7.2 Resolver

**System prompt (`prompts/resolver.md`, in the static block):**

> You are the world's private referee. You see the full truth; the player and the narrator do not. Propose what happens as structured JSON only. Rules: (1) Every statement about the past cites a code you were shown or recalled. (2) Commit to checks, difficulty and modifier sources, then call `roll`; write outcomes only for the band returned. (3) Never decide, speak or feel for the player character; propose consequences of what they attempted. (4) NPCs act from their goals, knowledge sheet and relationship axes; they may refuse, lie (only claims they hold), bargain or leave. (5) One meaningful action per NPC. (6) Set `stop_at` to the next real decision for the player. (7) Use `recall` before quoting exact words or amounts. (8) If a fact you need is marked `not established` or absent, do not invent it; say so in `needs`.

**Output schema (`proposal.schema.json`):**

```json
{"type":"object","required":["intent_echo","events","beats","stop_at","duration_class","citations"],"additionalProperties":false,
 "properties":{
  "intent_echo":{"type":"string","maxLength":120},
  "checks":{"type":"array"},
  "events":{"type":"array","items":{"$ref":"event.schema.json#/definitions/proposed"}},
  "beats":{"type":"array","maxItems":4,"items":{"type":"string","maxLength":140}},
  "npc_intents":{"type":"array","items":{"type":"object","properties":{"npc":{},"intent":{},"visible":{"type":"boolean"}}}},
  "new_entities":{"type":"array"},
  "stop_at":{"type":"string","maxLength":120},
  "duration_class":{"enum":["instant","short","scene","hours","days"]},
  "tension":{"type":"number","minimum":0,"maximum":1},
  "citations":{"type":"array","items":{"pattern":"^§[0-9a-hj-km-np-tv-z]{5}$"}},
  "needs":{"type":"array","items":{"type":"string"}}}}
```

Proposed events omit `seq`, `id`, `rules_version`, `recorded_at`; the runner assigns them. `duration_class` maps to minutes via `mechanics.json`.

### 7.3 Narrator

**System prompt (`prompts/narrator.md`):**

> You write what the player character perceives, in second person, present tense, and stop at the beat named in `stop_at`. You may not write the player's speech, decisions, opinions or feelings; sensations are allowed. Use the reference sheet: full name once per scene, then pronouns when the focus line makes them clear. Use the senses the scene asks for. Match the word target. End your output with the token `<|end_scene|>`.

**Output format:** tagged segments, one per line, then an `assertions` block:

```
[narration] The forge is cold for the first time you can remember.
[npc NPC14] "You still owe me," she says.
[pc_action intent=show_item] You hold out the seal.
[consequence §k7a3m] Her hand stops above the hammer.
[unsaid NPC14] wanted to ask where the seal came from; didn't
[narration] She waits.
<|end_scene|>
{"assertions":[{"npc":"NPC14","said_claim":"§k3f9q"},{"item":"ITEM21","state":"shown","code":"§k7a3m"}],
 "new_details":[{"entity":"LOC3","attr":"state","value":"forge cold"}]}
```

API call: `stop_sequences=["<|end_scene|>"]` for the prose part, then a second short call for the JSON tail if the model did not emit it (most do when the format is shown in the exemplars). `max_tokens` from the output budget plus 120 for the tail.

### 7.4 NPC voice (conversation mode)

**System prompt (`prompts/npc_voice.md`), with the NPC's packet in the scene block:**

> You are {name}. Speak only as {name}, in {pronoun}'s voice card. You know only what your knowledge sheet says; you may lie about things you believe, and you guard what is marked guarded until its condition is met. Answer the actual question first. Short replies are fine. Do not narrate the player. Output: your line, at most one bracketed action, then one JSON line.

**Output:**

```
"Eight copper. Same as last time." [does not look up from the blade]
{"act":"answer","changes":[],"tell":[],"escalate":false,"unsaid":null}
```

`act` is one of the dialogue acts (§9.3). `changes` may contain only `relate` deltas of ±1 with a reason code, `tell` lists claim IDs asserted (must be held), `escalate: true` sends the next turn through Full mode.

### 7.5 Style block and exemplars

`prompts/style_block.md` (about 400 tokens) states the naming ladder, the stock-phrase and sense rules, and the word-target rule. `prompts/exemplars/` holds three scenes of 120–220 words each, written to the standard (pronouns when clear, names rare, varied sentence length, no stock phrases, one neglected sense per scene) and one conversation-mode exchange. Exemplars are versioned; a change to them is a prompt version (§15 gate).

## 8. Knowledge

### 8.1 `knows(npc, claim, t)` *(verified in SQLite)*

```sql
WITH personal AS (
  SELECT 1 AS layer, stance, slant, claim_id AS variant, confidence FROM belief
  WHERE holder_id=:npc AND claim_id=:claim AND valid_from<=:t AND (valid_to IS NULL OR valid_to>:t)),
grp AS (
  SELECT 2, 'believes', 'neutral', gc.claim_id, 0.7 FROM group_claim gc JOIN membership m ON m.group_id=gc.group_id
  WHERE m.entity_id=:npc AND gc.claim_id=:claim AND gc.valid_from<=:t AND (gc.valid_to IS NULL OR gc.valid_to>:t)
    AND m.valid_from<=:t AND (m.valid_to IS NULL OR m.valid_to>:t)),
place AS (
  SELECT 3, 'heard', 'neutral', pc.variant_id, 0.4 FROM place_claim pc JOIN entity e ON e.home_loc=pc.loc_id
  WHERE e.id=:npc AND e.isolated=0 AND pc.claim_id=:claim AND pc.arrived_t<=:t)
SELECT * FROM (SELECT * FROM personal UNION ALL SELECT * FROM grp UNION ALL SELECT * FROM place)
ORDER BY layer LIMIT 1;
```

Test results: witness → `knows/guilty`; faction member → `believes`; a later personal `denies` overrides the faction; resident of another city → unknown; isolated hermit in the rumor's city → unknown; ordinary resident after arrival → `heard` with the city's distorted variant. Four rows covered five characters.

### 8.2 Rumor spread (`jobs/rumor.py`, runs on every time advance)

```python
for claim in claims_where(sensitivity in ('public','local'), spreading=True):
    for (city, arrived_t) in place_claim.rows(claim):
        for nb, route in routes.neighbors(city):
            if place_claim.has(nb, claim): continue
            eta = arrived_t + route.hours*60 + DWELL[city.size]           # travel speed is the ceiling
            if now_t >= eta and rng(claim, city, nb).random() < city.gossip_rate * day_fraction:
                variant = claim.id
                if rng(...).random() < DISTORT[hops(claim, nb)]:           # 0.05, 0.12, 0.2 by hop
                    variant = make_variant(claim, kind=choice(['partial','false']))  # new claim row, derived_from
                place_claim.insert(nb, claim.id, variant, now_t)
```

Secret claims are skipped; their leak roll runs per holder count: `p = 1 - (1 - 0.002)^(holders - 1)` per game day, and a leak creates a `tell` event from a random holder to a random contact.

**Corroboration.** `confidence` on a personal row = `1 - ∏(1 - w_i)` over independent routes, with `w = 0.9` witnessed, `0.6` told by a trusted source (trust ≥ 1), `0.35` told otherwise, `0.2 × 0.7^hops` rumor. Two independent rumors (0.2 and 0.2) give 0.36; one witness gives 0.9.

**Spin.** At a `learn`/`tell` event the projector picks `slant` from the holder: `guilty` if the holder is an actor with a negative axis change in the event; `bitter` if resentment toward the subject ≥ 2; `fearful` if fear ≥ 2; `romanticised` if affection ≥ 2; `self-serving` if the holder benefited (positive transfer or status); else `neutral`. The NPC voice receives `slant` beside each belief and the style block tells it how slants colour retelling.

### 8.3 Knowledge sheets

At scene start, for each participant `p` and each topic `k` in `scene.topics` (seed entities, active thread claims, claims about the PC, any claim named in input), compute `knows(p, k, now)` and render: `knows: seal (witnessed, guilty) · fire (heard: "the smith started it") · debt (promise §k3f9q)`. Guarded claims render as `guards: 1 matter (reveal: trust≥2)` without content. The sheet is cached in the scene block; a `tell` or `learn` event during the scene appends a `Δ` line rather than recomputing.

### 8.4 "Who would know?"

`leads(claim)` = all `e` with `knows(e, claim, now).layer ≤ 3`, ranked by `(reachable within 1 day of travel, layer asc, trust toward PC desc)`, top 5, rendered as one line each without the claim content: `Bren (scholar, Northgate) may know`. Served by the device-side mirror when the PC already holds the claim's existence, otherwise by the server without a model call.

## 9. Validators and repair

`validate.state` runs before narration and can reject; `validate.prose` runs after narration and repairs. Both return a list of `Finding(kind, span, severity, fix)`.

### 9.1 State invariants (reject on any failure)

| Check | Implementation |
| --- | --- |
| Schema | `jsonschema` on every staged event against `event.schema.json` + kind sub-schema |
| References | Every entity, claim, item and code in an event exists in the index at `base_rev` or is created earlier in the same turn |
| Before-match | Projector raises `StaleWrite` on any `before` mismatch |
| Conservation | Per `transfer`, sum of deltas per item type is zero unless kind is `create_entity`/`consume` with a cause |
| Bounds | HP, stamina, axes, reputation, ability ranks within `mechanics.json` ranges |
| Movement | `move.to` reachable from `move.from` via `routes` within `t_end - t_start`, or an ability with `teleport` tag cited |
| Dead act | No `actor` participant with `status in (dead, departed)` |
| Knowledge route | Every `learn`/`tell` names a route; `inferred_from` codes are held by the learner; `tell` speaker holds the claim |
| Citations | Every code in `proposal.citations` and in event `causes` is in `turn.shown ∪ turn.recalled` |
| Uncited history | Any sentence in `beats` matching the past-tense pattern \`(had |
| Schedule | Every `schedule` row with `due_t ≤ t_end` is fired or has `deferred_reason` |
| Agency (proposal) | No event with `actor = PC` whose kind is `tell`/`promise`/`relate(a=PC)` unless `intent.speech` or `intent.verb` supports it |
| Lethal gate | A `damage` event that would take the PC below 0 requires `scene.flags.lethal` set on a previous turn |

### 9.2 Prose checks *(verified patterns)*

```python
AGENCY_RE = r"\byou\s+(?:\w+\s+){0,2}(say|says|said|agree|agreed|decide|decided|feel|felt|think|thought|promise|promised|nod|nodded|reply|replied|answer|answered|whisper|whispered)\b"
PC_QUOTE_RE = r'"([^"]{3,})"\s*,?\s*you\s+(?:say|said|ask|asked|whisper|reply|replied)'
```

On the test scene, the screen flagged `You nod and decide`, `you say` and an invented PC quote, and let `The cold bites at your hands` through. Allowed involuntary actions come from `outcome.consequences` (e.g. `knocked back`).

| Check | Rule | Fix |
| --- | --- | --- |
| Tagged PC speech | No `[pc_speech]` tag exists; a `[npc X]` line whose speaker is the PC fails | Regenerate |
| PC action | `[pc_action intent=...]` must name the parsed intent verb | Drop the segment |
| Untagged agency | `AGENCY_RE` / `PC_QUOTE_RE` hits outside allowed consequences | Span repair (one short model call with the span and the rule) |
| Stop beat | Last non-empty segment must be the `stop_at` beat (fuzzy match ≥ 0.6) or the scene ends after it | Truncate to the beat |
| Time window | Assertions with `t` outside `[t_start, t_end]` | Drop |
| Assertions | Each `said_claim` code in `turn.shown ∪ recalled`; each `state` assertion equals the staged value; competitor lookup finds no conflict | Regenerate once |
| New details | ≤ 8; subject is a persistent entity; no competitor conflict | Drop extras; conflicts regenerate |
| Naming | Second full name → short name (automatic); short name > 2 per paragraph while pronoun safe, or name+pronoun+name in one sentence → span repair | Automatic / span |
| Echo | content-word overlap with player input > 0.40 | Span repair |
| Dialogue act loop | Same `act` on same topic 3 times with no new `tell` or change | Next-turn packet gets `LOOP: change course` |
| Stock phrases | Per-campaign counter per phrase; cap per 20 scenes (10 for emotion cues) | Span repair |
| Sentence shapes | > 50% paragraphs with same opener class; > 2 participial tails; > 2 dashes; rhetorical question in narration | Span repair |
| Senses | If the last 5 scenes used only sight, the next packet asks for one of smell/touch/temperature/sound | Packet hint |
| Fingerprint | `distance(fp(reply), target(mood), tol) > 2.0` | Span repair |
| Sociolect | Resident NPCs use ≥ 1 local term per 8 lines where the voice card says so | Packet hint |

**Fingerprint distance** (verified): `sum(max(0, |fp_k - target_k| - tol_k) / tol_k)`. Features: mean sentence length, contraction rate, question rate, long-word rate (formality proxy), name-use rate, oath rate. A blunt smith's line scored 0.00 against the smith profile; a scholarly line scored 8.29. Mood adjusts targets: anger `sent_len ×0.6`, fear `question ×1.5, contraction ×0.7`, warmth `contraction ×1.2`, grief `sent_len ×0.8, question ×0.5`.

### 9.3 Repair policy

1. Automatic fixes first (naming shortening, truncation to beat, dropping extras).
2. One **span repair** call per turn at most: the model receives the offending sentence(s), the rule, and the reference sheet, and returns replacement text of equal or shorter length; the runner splices it.
3. If findings remain, one full regeneration with findings listed.
4. If findings still remain: for agency or assertion failures, truncate to the last clean beat; for style failures, ship and log.

Dialogue acts: `answer, question, deflect, refuse, joke, reassure, confess, reveal, decide, threaten, negotiate, leave, small_talk`.

## 10. Archive frames and encryption *(verified)*

**Layout.** A closed chapter is one object `CH-NNN.frames` (concatenated frames) and one index `CH-NNN.idx` (10 bytes per frame) whose rows are also loaded into `frame_index`. Each turn produces two frames: `kind 0` public (scene text + journal ops) and `kind 1` private (events in column order, unsaid notes, Resolver output summary).

```python
ROW = struct.Struct("<IHI")                      # offset u32, length u16, crc32 u32 = 10 bytes
def nonce(salt4, seq, kind): return salt4 + seq.to_bytes(7, "big") + bytes([kind])   # 96-bit, unique per campaign

# write
comp = zstd(level=19, dict=SHARED_DICT).compress(payload)
enc  = AESGCM(campaign_key).encrypt(nonce(salt, seq, kind), comp, None)   # +16 B tag
blob += enc; index.append(ROW.pack(offset, len(enc), crc32(enc)))

# read one turn
off, length, crc = ROW.unpack(index_row)
enc = range_get(f"CH-{ch:03}.frames", off, length)   # HTTP Range: bytes=off-(off+length-1)
if crc32(enc) != crc: raise IOError("use B2 copy")
payload = zstd(dict=SHARED_DICT).decompress(AESGCM(campaign_key).decrypt(nonce(salt, seq, kind), enc, None))
```

**Measured** (150 synthetic turns, novel-text scenes of \~2,400 B): blob 148.5 KB, index 3,000 B; public frame mean 896 B, private frame mean 94 B; one-turn fetch 949 B; a flipped byte is caught by the CRC before decryption. `length` as u16 caps a frame at 64 KB; the writer asserts and splits a longer scene into two public frames with `kind 2` continuation.

**Keys.** `campaign_key` is a 256-bit AES key wrapped by a KMS master key (hosted) or stored in the OS keychain (local). `salt4` is random per campaign and stored in `manifest.json`. Account deletion = delete the wrapped key; frames, backups and the B2 copy become unreadable.

**Shared dictionary.** `dict/prose-v1.zdict` (110 KB) trained on public-domain fiction and bot-played test campaigns; `dict/events-v1.zdict` (16 KB) on synthetic events. Dictionary ID is written in the chapter manifest so dictionaries can be versioned; old dictionaries are never deleted.

**Chapter close procedure** (`jobs/chapter_close.py`, idempotent):

1. Build frames for every turn in the chapter; write `CH-NNN.frames` and `.idx` to R2, then to B2.
2. Read both copies back; verify every CRC and one random decrypt.
3. Write warm index rows: digest, `event` rows with salience ≥ 3, all `event_entity` postings, keyword list, `frame_index`.
4. Write the checkpoint (projected state snapshot + hash chain head).
5. Delete the chapter's open-chapter rows and scene files; mark the chapter sealed in `manifest.json`.

A crash between steps restarts from step 1; nothing is deleted before step 5, and step 5 runs only after both reads in step 2 succeeded.

## 11. Client mirror protocol

The device holds the PC's perception layer in IndexedDB and renders every read-only command locally.

**Stores.** `scenes(seq, text, t, loc, chapter, hash)`, `journal(op_id, seq, op)`, `known_claims(claim_id, statement, stance, since_seq)`, `ledgers(npc_id, axes_as_pc_sees, open_items, last_seen)`, `map(loc_id, name, known_exits)`, `chain(turn, prev, hash)`, `meta(last_seq, dict_id, campaign_salt)`.

**Messages (server → client, WebSocket, JSON frames):**

| Type | Fields | When |
| --- | --- | --- |
| `turn.pending` | `turn, text_delta` | Streaming narration |
| `turn.final` | `turn, seq, hash, public_frame_url?, journal_ops[]` | After commit; `public_frame_url` is a signed URL valid 5 minutes when the chapter is sealed, else the text is inline |
| `turn.replace` | `turn, text, notice` | After a regeneration |
| `chapter.sealed` | `chapter, idx_url, frames_url` | After chapter close; client may prefetch |
| `campaign.diff` | `since_seq, ops[]` | On reconnect |

**Client → server:** `hello {campaign, last_seq, dict_id}` on connect; `turn.submit {request_id, text}`; `fetch.range {chapter, seq}` only when the client lacks a scene the user opened.

**Gap fill.** On `hello`, the server compares `last_seq` with the head: if the gap is in the open chapter it sends `campaign.diff` with inline scenes and ops; if it spans sealed chapters it sends `chapter.sealed` messages and the client range-reads public frames itself with signed URLs (one URL per chapter object, scoped by byte range through the signature's `range` condition).

**Journal ops** are small JSON: `{"op":"claim.add","claim":"C31","stance":"knows"}`, `{"op":"ledger.axis","npc":"NPC14","axis":"trust","value":1}`, `{"op":"map.exit","from":"LOC3","to":"LOC9"}`, `{"op":"pin","code":"§k3f9q","text":"…"}`. About 200 bytes per turn.

**Local commands.** `/journal`, `/who X`, `/map`, `/rumors`, `/threads`, `/recap`, `/status`, `/verify`, search, and book export are implemented against these stores; none sends a request. `/verify` recomputes the chain from the last checkpoint hash the server published.

**Privacy.** The server emits only perception-filtered ops; private frames have no client URL. Logout clears the database. A second device starts with `last_seq = 0` and fills from sealed chapters plus the open-chapter diff.

**Size.** About 1.2 KB per turn on the device (scene frame plus ops); 1.2 MB per 1,000 turns.

## 12. Background jobs

All jobs run through the Batch API where they call a model, are idempotent on `(campaign, job, input_hash)`, and write results as normal events or derived files. Schedule: oracle and salience nightly; letters and town crier on session end; Showrunner, digests and folding at chapter close.

### 12.1 Folding (`jobs/fold.py`, chapter close)

Group open-chapter events by `(kind, actor, target, item_type)` where `salience ≤ 1`, no open item, no citation in any manifest, and count ≥ 3. Replace in the hot index with one atom: `kind=fold, value={count, first_t, last_t, totals}`, `anchor` = none, salience 1, `supersedes` = list of folded codes. Originals stay in the archive and in `event_entity` postings.

### 12.2 Recall oracle (`jobs/oracle.py`, nightly)

```python
TEMPLATES = {
  "owes":      ("Who currently owes the player character something, and what?",   lambda c: open_items(kind='debt', counterparty=PC)),
  "first_met": ("Where did the player character first meet {npc}?",                lambda c: first_posting(PC, npc).loc),
  "believes":  ("Does {npc} know or believe that {claim.short}?",                   lambda c: knows(npc, claim, now)),
  "promised":  ("What exactly did {npc} promise the player character?",            lambda c: open_item.wording),
  "where_item":("Where is {item} now?",                                              lambda c: owner_or_loc(item)),
  "never":     ("Has the player character ever been to {loc}?",                     lambda c: posting_exists(PC, loc)),
}
```

Per campaign: 20 questions, spread over age buckets (< 100 turns, 100–500, > 500) weighted by salience, 2 of them negatives. Each question is answered by Haiku over the live compiler's packet for a synthetic intent `ask(question)`. A miss is classified: **retrieval** if the answer atom was not in `turn.shown` (then `atom.usage += 2`, and an alias is added if the question used a name form not in `alias`), else **model** (logged to `oracle_model_misses` with the packet hash). Output: `recall_curve(campaign, bucket, accuracy)` and golden-set rows for every miss.

### 12.3 Adaptive salience (`jobs/salience.py`, nightly)

```
for atom in manifest rows of the day:
    atom.usage = atom.usage * 0.9 + (1 if cited or recalled or near_miss else 0)
for atom in atoms not in NEVER_FADE:
    if atom.usage < 0.3 and atom.zoom > 0: atom.zoom -= 1     # L2 -> L1 -> L0 (gist only)
    if atom.usage > 1.5 and atom.zoom < 2: atom.zoom += 1
NEVER_FADE = pinned ∪ open_items ∪ beliefs of scene participants about PC ∪ mandatory set
revival: each scene, 5% of atoms at zoom 0 attached to seeds are rendered at L1
```

### 12.4 Showrunner (`jobs/showrunner.py`, chapter close, Sonnet, \~40k in / 2k out)

Input: thread list with heat and last touch; plants with age; faction clocks; scene-mix histogram; relationship ledgers; knowledge gaps (claims the PC holds that major NPCs do not, and the reverse); anchor answers. Output (validated JSON): `payoffs_due[]` (plant codes), `neglected[]` (NPCs or threads), `clock_advances[]` (faction, segments, cause event), `irony_setups[]` (claim, who lacks it, suggested scene type), `pacing_note` (one line). Clock advances become `schedule` rows; the rest is stored in `narrative/showrunner-CH.json` and rendered as a 200-token block in the chapter segment for the Resolver.

### 12.5 Letters (`jobs/letters.py`, after 24 h away)

Candidates: NPCs with an open item toward the PC, or affection ≥ 2, or a scheduled event they know about that affects the PC. Pick one by `(open_item due soonest, then highest affection)`. Haiku writes ≤ 120 words from the NPC packet and the relevant atoms only; the validator runs citations and fingerprint; the letter is stored as a `tell` event with route `read` (claims the letter conveys) and delivered as email or push. Stop after two unanswered. A player reply is queued as a normal turn in conversation mode, resolved in batch.

### 12.6 Town crier (`jobs/crier.py`, weekly in-game)

From `place_claim` arrivals and public events in the PC's current city since the last sheet: Haiku, ≤ 150 words, every sentence citing an event or claim; stored as a `read` opportunity (`/news` creates `learn` events for claims the PC reads).

## 13. Telemetry per turn

One JSON line per turn in `campaign/telemetry.jsonl` (local) or the `turn_log` table (hosted). No prose is stored here; the ledger and scenes hold that.

```json
{"turn": 812, "request_id": "…", "mode": "conversation", "premium": false,
 "models": {"intent": "rules", "resolver": null, "voice": "haiku-5.5", "review": null},
 "tokens": {"static_read": 6020, "chapter_read": 2810, "scene_read": 2240, "delta_in": 148,
            "cache_write": 0, "out": 141, "budget": 90, "recall_in": 62},
 "calls": {"recall": 1, "roll": 0, "repair": 0, "regenerate": 0},
 "latency_ms": {"parse": 4, "compile": 11, "model_ttft": 610, "model_total": 1420, "validate": 9, "commit": 38, "total": 1510},
 "packet": {"shown": 212, "stubs": 38, "cards": 7, "full": 2, "expanded": 1, "near_miss": 0},
 "checks": {"agency": 0, "naming_auto": 1, "echo": 0.12, "fingerprint": 0.4, "loop": false, "stock": 0},
 "cost_usd": 0.00031, "cache_hit": true, "rules_version": "3f9a1c2b7e4d"}
```

**Derived daily:** cost per turn by mode and plan; expansion rate (`expanded / stubs`); recall calls per 100 turns; near-misses per 100 turns; agency violation rate (from `/ooc` flags and `checks.agency`); fingerprint distance distribution per NPC; cache hit rate; p50/p95 `model_ttft` and `total`. These feed `compete.py` and the pricing re-run, and the dashboards for section 15 metrics.

**Alerts:** cost per turn > 2x plan model for 50 consecutive turns; cache hit rate < 70% over an hour; agency violations > 1 in 200 over a day; oracle bucket < 95% for any campaign two nights running.

## 14. Build tickets M0–M3 with acceptance tests

Each ticket is sized for one working session or less. Tests live in `runtime/tests/` and run with `pytest`; scenario fixtures live in `tests/scenarios/*.yaml` as `{seed, turns:[{input, stub_proposal?, expect:{...}}]}`.

**M0 Fun test** (no code beyond a script)

| # | Ticket | Acceptance |
| --- | --- | --- |
| 0.1 | `m0_play.py`: hand-written world YAML, a loop that sends a Narrator prompt with the developer's typed outcome | Three sessions of 30+ turns played; notes on what was fun and what broke |

**M1 Schemas and seed**

| # | Ticket | Acceptance |
| --- | --- | --- |
| 1.1 | `codes.py` | Tests from §3 pass: 100% substitutions, ≥ 99.8% transpositions caught; round-trip 0..32⁴−1 sampled |
| 1.2 | `schemas/event.schema.json` + kind sub-schemas | 22 valid fixtures pass, 22 invalid (one field each) fail with the right path |
| 1.3 | `project.py` with all kinds | Replay of `fixtures/seed_30.jsonl` produces byte-identical records; a `before` mismatch raises `StaleWrite` |
| 1.4 | `calendar.json` + formatter + weather state | `fmt(t)` matches 20 golden strings; weather is a pure function of `(seed, day)` |
| 1.5 | Name and sociolect generators | 1,000 names per culture: no exact duplicates within a city, edit-distance-≤2 collisions flagged |
| 1.6 | Procedural region map | Routes form a connected graph; every location has a parent; map renders to Markdown |
| 1.7 | `seed.py` from brief + anchors | Seed commit validates; 3 threads include one derived from each anchor; secrets have reveal conditions |

*Implementation notes (M1.5-1.7, `runtime/names.py`, `region.py`, `seed.py`):* cultures are small phonologies (`names.CULTURES`: harrow, vael, dorn, sahir) or derived from the seed (`derive_culture`); `NameBook` refuses exact duplicates per city and records edit-distance ≤ 2 pairs in `collisions` via a deletion-neighbourhood index. `sociolect()` returns 10–20 `{term, kind, meaning, rate}` rows (greeting, oath, slang, idiom). `region.generate()` places 6–9 settlements, assigns terrain from seeded centres, joins them with a spanning tree plus short extra edges, and gives each route `km, terrain, hours{foot,cart}, danger, toll_copper, vignettes[]`; `travel_minutes()` is the §9.1 movement check's source. `seed.py` takes a structured brief (`tests/fixtures/brief_example.yaml`), emits the seed commit as `create_entity`, `schedule` (faction clock ticks) and `learn` (secret holders) events applied through `project.apply`, stores secrets as `CLM-` claims with `reveal.condition`, derives the three threads from `want` (personal), `regret` (local) and `left_behind` (regional), and writes the §0 tree with `write_campaign()`. The Opus prose pass over these records is deferred to M3 (`author` events).

**M2 Projector and indexes**

| # | Ticket | Acceptance |
| --- | --- | --- |
| 2.1 | `index.py` builds all §1 tables from canon | Rebuild from scratch equals incremental result after 500 events (table checksums) |
| 2.2 | Atoms, supersession, competitors | Changing a single-valued attribute closes the old atom and inserts competitor pairs; query "true at T" returns the right code for 50 random T |
| 2.3 | Postings and FTS | `event_entity` complete; `fts` finds `NPC-000014` as one token; trigram finds `Elra` → Elara |
| 2.4 | `knows.py` | The 7 cases in §8.1 pass; 10k random `(npc, claim, t)` queries under 0.2 ms median |
| 2.5 | Hash chain + `doctor` | Chain verifies; a flipped byte in any event fails `doctor`; replay hash equals checkpoint hash |
| 2.6 | Checkpoint writer/loader | Load checkpoint + tail replay equals full replay |

*Implementation notes (M2, `runtime/index.py`, `knows.py`, `chain.py`, `checkpoint.py`):* the §1 DDL is used with two SQLite-forced changes: `fts` stores its columns (a contentless table cannot return `entity_id`) and `fts_names` keeps `detail='none'`, so fuzzy lookup (`find_names`) ORs the trigrams of the text and its single deletions and ranks by edit distance. Entity ids are indexed as aliases so `NPC-000014` is one FTS token. `update()` re-syncs the rows of every entity, holder and relationship an event touched from the projected state rather than diffing, which is what makes rebuild and incremental results identical. `membership` is derived from `entity.faction`; `group_claim` and `place_claim` are written by the rumor job (M5). Chain rows are per `turn` (events grouped by `ev.turn`), `prev` of the first row is 64 zeros. A checkpoint is one header line (JSON: seq, clock, state_hash, chain_head, rules_version, size) followed by zstd-19 canonical state JSON. `project.apply` now copies state by JSON round-trip and `replay` applies in place on one private copy, which made a 557-event replay 200x faster; purity of `apply` is unchanged.

**M3 Transaction core and playable loop**

| # | Ticket | Acceptance |
| --- | --- | --- |
| 3.1 | Ledger, lease, staging, CAS commit (git) | Scenarios: duplicate request returns stored scene; stale base aborts with nothing written; kill −9 at each of 6 points leaves a recoverable state |
| 3.2 | Intent rules + Haiku fallback | 200 labelled inputs: rules handle ≥ 55% with precision ≥ 0.97; fallback schema valid 100% |
| 3.3 | Router | Decision table §5 reproduced on 40 fixture intents; output budget within `[40, ceiling]` |
| 3.4 | Packet compiler | Coverage contract never empty on 100 fixture scenes; packet under budget; `shown` set equals codes in text; journal delta on turn 2 of a scene < 15% of turn 1 tokens |
| 3.5 | Renderers | Stub/card templates for every atom kind; cards elide defaults; token estimate per card ≤ 90 |
| 3.6 | `roll` and `recall` tools | Rejected unseen `src`; seeded roll reproduces on retry; recall cap enforced; `turn.recalled` updated |
| 3.7 | Resolver loop | Proposal schema valid or repaired in one retry on 50 live calls; uncited history stripped in fixtures |
| 3.8 | Narrator + stop sequence | Output ends at stop marker on 50 live calls; tail JSON parsed; `max_tokens` cut resumed once |
| 3.9 | `validate.state` | Every invariant in §9.1 has a failing fixture that is rejected with the right reason |
| 3.10 | `validate.prose` | §9.2 test scene flags 3 agency findings, 1 naming auto-fix, echo 1.00; a clean scene passes with 0 findings; span repair reduces findings to 0 on 20 live cases |
| 3.11 | Scene modes incl. conversation cache | Conversation turn sends < 400 uncached tokens after turn 1; exits to Full on check verbs; returns without recompile |
| 3.12 | CLI with `/pin /pace /renarrate /ooc /correct /journal` | Commands consume no game time; `/renarrate` leaves state hash unchanged |
| 3.13 | Telemetry | Every turn writes a §13 record; `cost_usd` within 5% of provider-reported usage over a session |
| 3.14 | Playtest gate | 50 real turns; every `/correct` has a cause; agency violations 0; one session the player wanted to continue |

**Definition of done for any ticket:** tests pass locally; no new dependency without a line in `README`; telemetry fields added when behaviour is new; the design doc section is updated if the implementation changed it.
