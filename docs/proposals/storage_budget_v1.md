# SPEC_storage: campaign storage at 30k, 120k and 190k turns

Status: investigation and design only. No tracked file was changed. Code at `4df03e8` (Round 7 integrated).
Directive: "Investigate the projected 0.7-1.0 GB per campaign at 120k-190k turns before accepting it as a storage budget."

**Labels.**
- **M** = measured on a real campaign file.
- **E** = estimated (the method is stated).

All M figures come from the offline longcamp mix, where a scripted narrator writes about 13 words a scene. Live prose
is longer and less repetitive, and the E rows add it explicitly.

**Scripts** (all in `scratchpad/r7s/`):
- `compose.py`: per-table pages, per-column bytes, meta per key, events per kind, zstd ratios;
- `reduce.py`: applies the reductions cumulatively to a `VACUUM INTO` copy and measures the file after `VACUUM`,
  asserting a byte-exact round trip for every compressed row.

**Campaigns:**
- `run/lc30k.db`: a fresh 30,000-turn longcamp on the current code, built for this spec in about 36 min under
  `nice -n 19`. All six regular gate probes passed.
- `w7/lc/w7_30k.db`: the W7 audit's run (pre-R7-P), used as a cross-check.

---

## 1. Summary

1. **Composition at 30k turns** (current code; M):
   - the file is 175.2 MB (5.84 KB per turn), plus a 38.4 MB index file (1.28 KB per turn);
   - **`scene` is 61% of the file** (106.9 MB), and its `meta` column alone is 71.2 MB raw (2.37 KB per turn);
   - authoritative history (event bodies, scene text and the chain) is 25.8 + 2.1 + 4.3 MB, **about 18%**;
   - prose is stored three times: `scene.text`, `segments` and `request.response`.
2. **What is safe to shrink.** Most of the file is presentation and diagnostic data (scene meta, request responses)
   or derived data (checkpoints, and the index, which is already a separate file outside backups). None of these
   reductions touches the chain-hashed bytes, replay or verification.
3. **Savings at 30k** (M, cumulative, on a copy):

   | Step | Size | Per turn |
   |---|---|---|
   | baseline after `VACUUM` | 172.7 MB | 5.62 KB |
   | old meta slimmed (C1) | 85.6 MB | |
   | old responses compacted (C2) | 79.9 MB | |
   | segments by reference | 78.3 MB | |
   | zstd with per-column dictionaries | **41.7 MB** | **1.36 KB (-76%)** |
   | backup image without derived checkpoints | **26.3 MB** | 0.86 KB (-85%) |
   | zstd-19 of that whole image | **7.1 MB** | |

4. **Projection after the reductions** (E, from M rates):
   - **at 120k turns:** about 0.10-0.15 GB of campaign data, plus about 0.04 GB of checkpoints and a 0.15 GB derived
     index, against about 0.85-0.98 GB on disk today;
   - **at 190k turns:** about 0.16-0.23 GB, plus about 0.06 GB of checkpoints and a 0.24 GB index, against about
     1.35-1.55 GB today.

   The 0.7-1.0 GB projection is **not acceptable as a budget**. Achievable at 120k: about 0.34 GB hot (0.19 GB
   without the index), about 0.15 GB per backup, and about 0.04-0.05 GB in cold storage.
5. **The new largest item is the derived index file** (1.28 KB per turn). It is never backed up. For idle campaigns
   it should not be kept at all: it is rebuilt linearly on open (5 s at 30k; about 33 s at 190k, E from PER).

---

## 2. Composition (M)

### 2.1 Per table at 30,000 turns (`run/compose_lc30k.json`; W7 run for comparison)

| Table (pages) | Current code | Per turn | W7 run (pre-R7-P) | Class |
|---|---|---|---|---|
| `scene` (text, segments, meta) | 106.9 MB | 3,563 B | 102.2 MB | text **authoritative** (hashed); segments presentation; meta presentation, diagnostic and audit |
| `event` (bodies) | 25.8 MB | 858 B | 25.0 MB | **authoritative** |
| `checkpoint` | 15.4 MB (8 kept: 3 newest + 5 ladder rungs) | 515 B | 9.4 MB (3 kept) | **derived** (rebuilt by replay); the newest one under old rules is needed for the compatibility bridge |
| `request` | 11.9 MB | 397 B | 12.5 MB | operational (idempotent retry); its `response` duplicates the scene |
| `chain_row` | 4.3 MB | 144 B | 4.3 MB | **authoritative verification** (recomputable from events and text, but it is the anchor that `head_mac` signs) |
| `perceiver` | 4.3 MB (147,953 rows) | 143 B | 3.5 MB | derived, pinned to the code version (bridged index rebuilds need it) |
| `usage` | 1.4 MB | 46 B | 1.2 MB | billing record |
| indexes (`event_utt`, `event_turn`, autoindexes, `request_started`) | 3.5 MB | 117 B | 3.4 MB | derived |
| **file** | **175.2 MB** | **5.84 KB** | 164.5 MB | |
| index file `<db>.index` | 38.4 MB | 1.28 KB | 37.8 MB | **derived** (rebuildable; not in backups) |

**Page waste.** Scene rows of about 2.4 KB fit one to a 4 KB page, so `scene` pages are about 40% larger than its
raw columns (106.9 MB of pages for about 80 MB of data). Rebuilding the W7 file with `page_size=16384` shrinks it from
160.8 to 138.8 MB (-14%) with no data change (M). Once rows are compressed this no longer matters.

### 2.2 Columns (raw bytes, current code, M)

| Column | Raw | Per turn | Notes |
|---|---|---|---|
| `scene.meta` | 71.2 MB | 2.37 KB | see 2.3 |
| `event.body` | 22.7 MB | 757 B | 20% is stamp boilerplate (`id`, `rules_version`, `semantics`, `recorded_at`), but it is inside the hashed canonical JSON |
| `request.response` | 7.2 MB | 239 B | the full `TurnResult`, including the scene text again |
| `scene.segments` | 6.8 MB | 228 B | **72% of scenes**: the joined segment texts equal `scene.text` byte for byte |
| `scene.text` | 2.1 MB | 70 B | offline prose; live prose is about 5-7x longer (E, from `word_target` 24-60 and the deliberate lane's 120-320 words) |

Events by kind, by bytes (M):

| Kind | Bytes | Count |
|---|---|---|
| `utterance` | 10.5 MB | 20,295 |
| `economy` | 3.4 MB | |
| `time_pass` | 2.9 MB | |
| `move` | 1.6 MB | |
| `progress` | 1.0 MB | |

### 2.3 `scene.meta` per key (M, current code, 30k scenes)

| Key | Total | Per turn | Read by the runtime after the scene? |
|---|---|---|---|
| `contract` | 20.8 MB | 693 B | recent scenes only |
| `interpretation` | 18.2 MB | 606 B | **never** (write-only audit trail) |
| `pace` | 4.8 MB | 161 B | **never** |
| `context` | 3.5 MB | 118 B | recent window |
| `fp` (variety fingerprints) | 3.3 MB | 111 B | recent window (`ngram_scene_window` 50) |
| `intent` | 3.2 MB | 106 B | recent window |
| `timings` | 2.7 MB | 91 B | `stats_window_turns` 50 |
| `authority` | 2.3 MB | 76 B | **never at runtime**; it is the D7 evidence and must be kept |
| `final_findings`, `findings` | 2.4 MB | 79 B | `final_findings` by `continuity.audit` (whole campaign) |
| `hooks` | small | 12 B | `codex._thread_hints` at any age, through `scene_hook` |
| everything else (`focus`, `scene_type`, `referee`, `model`, `path`, `lane`, `tension`, `word_target` and so on) | about 7 MB | about 230 B | recent windows, efficiency report (200 scenes) |

**Read windows.** Every runtime read of meta goes through `store.recent_scenes(n)`. The widest window is 200
(`efficiency.report_window_turns`); the others are opportunity `cooldown_scenes` 90, variety 50, speed 50, context 20,
and sense 5. The exceptions are the three whole-campaign readers: `hooks`, `final_findings` and `kind` (the
correction filter). **The owner's P2 retention of 256 full scenes therefore covers every reader.**

---

## 3. Classification

| Class | Data | Rule |
|---|---|---|
| Authoritative | `event.body` (canonical JSON), `scene.text`, `chain_row`, meta `head_hash`, `head_mac`, `campaign_id` | never deleted; only a **lossless** encoding is allowed, and verification hashes the decoded bytes |
| Audit evidence | `scene.meta.authority` (D7), `usage` (billing), meta `incidents` | kept; D7 puts a digest of `authority` into the chain |
| Derived, rebuildable | `checkpoint`, the index file, `scene_hook`, SQL indexes | not in backups; rebuilt on demand |
| Derived, pinned to a version | `perceiver` | kept with the campaign (needed to rebuild the index across a rules bridge) |
| Presentation and diagnostics | `scene.segments`, `scene.meta` except the keys above, `request.response`, `scene_revision` | full for the recent window; compacted (archived compressed) beyond it; P2: "authoritative history is never deleted", and diagnostics are compacted, not dropped |

---

## 4. Reductions (each lossless for the chain, replay and verification)

Savings are cumulative and measured on a copy of `lc30k.db` (`run/red_lc.json`). The "z only" column is the same
compression with no slimming or compaction (`run/red_lc_z.json`).

| # | Reduction | MB after (30k) | Saving | z only |
|---|---|---|---|---|
| 0 | baseline (`VACUUM INTO`) | 172.7 | | 172.7 |
| R1 | **C1: slim meta older than 256 scenes** to {`authority`, `hooks`, `final_findings`, `kind`, `lane`, `path`, `model`, `cost_usd`, `presentation_version`, `verb`, `words`, `scene_type`} | 85.6 | -87.1 (-50%) | |
| R2 | **C2: compact committed responses older than the retry window** to `{"turn": n}`; the row (id and payload hash) stays | 79.9 | -5.7 | |
| R3 | **segments by reference:** when the joined segments equal the text, store kind, speaker and beat with (offset, length) into `scene.text` (72% of scenes) | 78.3 | -1.6 | 168.7 |
| R4 | **zstd with a trained dictionary per column** (event body, meta, segments, text, response), row by row, level 6; drop the JSON-expression index `event_utt` | **41.7** | -36.6 | **45.1** |
| R5 | **backup image without checkpoints** (derived); the index file is never in the backup | **26.3** | -15.4 | 29.6 |
| R5b | zstd-19 of the whole backup image | **7.1** | | 10.6 |

Dictionary ratios per column (zstd-3, dictionary trained on the first 10% of rows, applied to the rest; M offline):

| Column | Ratio | Live estimate (E) |
|---|---|---|
| meta | 0.075 | 0.12-0.25 (meta quotes recent speech and plans, which are less repetitive live) |
| events | 0.151 | about 0.25 (utterances carry real speech) |
| responses | 0.176 | |
| segments | 0.211 | |
| text | 0.392 | 0.45-0.55 for model prose |

### R1 (C1), meta compaction: owner decision P2 ("full metadata for the newest 256 scenes; older compacted")

- **What stays.** Every key any runtime reader uses after the 200-scene window stays in the slim row (2.3).
- **Archive instead of dropping.** The full rows move into `meta_archive(block, first_turn, last_turn, zstd)` blocks
  of 1,000 scenes at zstd-19. Offline, 71.2 MB of meta becomes 1.46 MB (`zstd19_block1000`; M). The audit trail
  therefore survives, so the C1 saving is about 99% of meta rather than 100%. Estimated live: 2-4 MB at 30k.
- **When.** At checkpoint time (already off the hot path), compacting the scenes from 256 to 1,256 back.
- **Read path.** `store.scene(t)` and `continuity.audit` read the slim row, and the archive when a removed key is
  asked for.
- **Tests:**
  - every `recent_scenes(n)` caller's window is at most `keep_meta_scenes` (a static test over the rules keys);
  - `codex` thread hints and `continuity.audit` give the same results before and after compaction on a long
    campaign;
  - the `authority` rows are unchanged, and the D7 digest still verifies.

### R2 (C2), response compaction

- **What stays.** A committed request row keeps `request_id`, `payload_hash`, `state` and `turn`, so a late retry is
  still recognised.
- **A late retry.** The response is rebuilt from `scene` (text, segments) and the slim meta (kind, lane, path, cost,
  findings).
- **Retention.** The R4 C2 plan is 7 days. Committed rows older than 30 days may be deleted altogether; offline that is
  a further 5.3 MB at 30k (E: all offline rows share one wall-clock day, so this could not be measured).
- **Test:** a retry of a compacted request returns the same `TurnResult` text and kind, with no new turn.

### R3, segments by reference

- **Exact reconstruction.** The texts are rebuilt as `text[o:o+n]`, and a scene whose join differs keeps full
  segments.
- **Revisions.** `scene_revision` rows keep full segments: presentation reads the latest re-narration.
- **Test:** a round trip over every scene of a 30k campaign.

### R4, compression

**Format:**
- each compressed cell is `b"\x28\xb5\x2f\xfd"` (a zstd frame) with its dictionary id in the frame header;
- dictionaries go in a `zdict(id, column, dict)` table;
- uncompressed legacy rows stay readable (a text cell is JSON; a blob cell is zstd);
- the first dictionary per campaign is trained at turn about 2,000, or a shipped global dictionary is used, versioned.

**The chain.** `chain.turn_hash` and `Store.verify` hash the **decoded** canonical bytes; `reduce.py` asserted a
byte-exact round trip on all 44,305 events and 30,001 scenes. A backup restores the same chain.

**SQL readers of event JSON move to columns or to the derived index.** These scan `json_extract(body, ...)` today and
cannot read compressed cells. They are also O(history) full scans, so moving them is a speed fix too:
- `chronicle.py:28`
- `codex.py:149`, `codex.py:219`, `codex.py:278`, `codex.py:317`
- `inspection.py:114`
- the `event_utt` expression index (`store.utterances`)
- `store.recent_scenes`' `json_extract(meta,'$.kind')`

Either add plain columns (`kind`, `t_start`, `speaker`, `listener`, `scene.kind`), populated at commit, or use the
index's `event` and `event_entity` tables.

**Cost (E).** About 8 KB per turn compressed and decompressed at hundreds of MB/s is under 0.1 ms per turn. The
`recent_scenes` memo already caches parsed scenes.

**Not chosen:** page-level compression through a SQLite VFS extension (a new native dependency; it hides bytes from
`dbstat`), and stripping boilerplate from event bodies (a change to the chain format). The dictionary already removes
most of that boilerplate.

### R5, derived data out of backups; checkpoints at scale

- **The backup.** `Store.backup` copies the main DB, so it includes checkpoints. A backup without them (keeping only the
  newest checkpoint when the campaign is **bridged**, for the compatibility path) restores by replay: 2.7 s at 30k,
  about 17 s at 190k (PER; E). The index file is already excluded.
- **Checkpoints grow with state.** The head checkpoint is 2.88 MB at 30k (M), about 0.096 KB per turn of history.
  With 3 kept plus the 8-band ladder (R7-P), the set approaches about 6.5x the head size. Estimated: about 75 MB at
  120k and about 118 MB at 190k, **which makes it the biggest single item in the reduced file.**
- **Options:**
  - ladder rungs at zstd-9: -31% on the head body, 0.35 s to encode (M; zstd-19 gives -42% but takes 36 s, rejected);
  - `checkpoint_ladder` 4 instead of 8: about -27% of the set (E);
  - both: about -50% (E).

### R6, smaller items (E)

| Item | Change | Saving at 30k |
|---|---|---|
| `chain_row` | `hash` as `BLOB(32)` and `prev` derived from the previous row | about -3 MB; needs a chain-format version, so low priority |
| `request` | delete committed rows past 30 days | about -5 MB |
| `perceiver` | an interned entity id | about -2 MB; low priority |

### R7, deduplicating repeated prose

- **Exact duplicates.** Offline, only 3.5% of scene texts are distinct, but that is the scripted narrator. Live model
  prose rarely repeats exactly. The template (reflex) lane is about half of the scenes, and it does repeat.
- **What the dictionary already does.** Measured, the dictionary takes text to 0.39 and segments to 0.21 offline.
  Block archiving (R1) catches cross-row repetition in old data (text: 0.064 in blocks of 1,000).
- **Recommendation: no separate content-addressed prose table.** It would add a join to every scene read for a saving
  the dictionary already takes.
- **The real duplication was structural**, and R2 and R3 remove it: the same prose stored in the scene, the segments
  and the response.

---

## 5. Projected budget per campaign

**Method:**
- linear per-turn rates measured at 30k;
- checkpoints at 6.5 x (0.096 KB x turns) today, and about 0.5 of that with R5 options a and b;
- index at 1.28 KB per turn (M rate; it grew linearly in W7);
- live prose adds about 1.0 KB per turn raw (E: text, segments and response at the live word targets). After the
  reductions that is about +0.35 KB per turn (E).

**Game time** is about 6.2, 25 and 39 years at 30k, 120k and 190k turns under the longcamp mix.

| Per campaign | 30k | 120k | 190k | Label |
|---|---|---|---|---|
| **Today, offline:** file (5.24 KB per turn linear + checkpoints) | 175 MB | 0.70 GB | 1.11 GB | 30k M; 120k and 190k E |
| **Today, live:** file | 0.21 GB | 0.82 GB | 1.30 GB | E |
| Today, index file | 38 MB | 0.15 GB | 0.24 GB | 30k M; E |
| **Today, disk total, live** | **0.25 GB** | **0.98 GB** | **1.55 GB** | E |
| **After R1-R5, offline:** core (0.86 KB per turn) | 26 MB | 0.10 GB | 0.16 GB | 30k M; E |
| After, live: core (about 1.2 KB per turn) | 36 MB | 0.15 GB | 0.23 GB | E |
| After: checkpoints (zstd-9 rungs, ladder 4) | 8 MB | 0.04 GB | 0.06 GB | E |
| After: index file (unchanged, derived) | 38 MB | 0.15 GB | 0.24 GB | E |
| **After, disk total, live (hot campaign)** | **0.08 GB** | **0.34 GB** | **0.53 GB** | E |
| **After: backup image** (core, no checkpoints, no index), live | 36 MB | 0.15 GB | 0.23 GB | E |
| **After: cold tier** (zstd-19 of the backup image; index and checkpoints rebuilt on reopen) | 7.1 MB offline (M); about 12 MB live | about 0.04-0.05 GB | about 0.06-0.08 GB | E (whole-file ratio 0.27 offline; about 0.35 live) |

**With the index out of hot storage too** (rebuilt on open, linear): about 0.19 GB at 120k and about 0.29 GB at 190k
(E).

---

## 6. Cost per 1,000 campaigns (E)

Assumed list prices (labelled estimates; check current pricing):

| Tier | Example | Price |
|---|---|---|
| block SSD (hot) | AWS gp3 | $0.08 per GB-month |
| object storage (backups) | S3 Standard | $0.023 per GB-month |
| infrequent-access object storage (cold) | S3 Standard-IA | $0.0125 per GB-month |

Request, IO and egress costs are excluded. All campaigns are assumed to be at the stated length.

| Per 1,000 campaigns, per month | 30k | 120k | 190k |
|---|---|---|---|
| Today, all hot on SSD (live disk total) | $20 | $78 | $124 |
| Today, plus one full backup on S3 | +$5 | +$19 | +$30 |
| After, hot on SSD | $6.4 | $27 | $42 |
| After, plus one backup on S3 (core image) | +$0.8 | +$3.5 | +$5.3 |
| After, idle campaigns in the cold tier only | $0.15 | $0.6 | $0.9 |
| **Typical mix after: 10% hot, 90% cold, one backup each** | **about $2** | **about $7** | **about $10** |
| Typical mix today (all hot, one backup) | about $25 | about $97 | about $154 |

**Storage stops being a cost driver after the reductions.** At about $0.01 per campaign-month at 190k, it is small
next to model spend. Without them, a 190k-turn campaign costs about $0.15 per month just to keep online. The decisive
levers are R1 and R4 (the file shrinks about 4x) and the cold tier for idle campaigns (about 30x).

---

## 7. Implementation plan

| Stage | Content | Replay or chain impact | Gate |
|---|---|---|---|
| S1 | R5 (backups without checkpoints, keeping the newest under bridged rules); R2 (C2 compaction; retry rebuilt from the scene); request pruning | none | backup restores and verifies; retry test |
| S2 | R1 (C1 with the block archive) at checkpoint time; keys-kept list and window test | none (meta is not hashed) | 2.3 reader tests; D7 digest verifies |
| S3 | Move the `json_extract` readers (R4 list) to columns or the index; then R3 and R4 with legacy-row reads; `zdict` table; schema version in meta | the chain hashes decoded bytes; `verify` unchanged; old code cannot read compressed rows, so a `written_by` / `NewerCampaign` guard is needed | `reduce.py`-style byte-exact round trip on a 30k campaign; `Store.verify` and full replay equal; longcamp gate PASS |
| S4 | Checkpoint ladder rungs at zstd-9 and `checkpoint_ladder` 4 (tunable; `rules/scale.json` is not in `REPLAY_RULES`) | none | the R7-P `state_at` bound test still holds with 4 bands, or the bound is restated |
| S5 | The cold tier (operations): an idle campaign is reduced to a compressed backup image; reopen restores, rebuilds the index (linear, PER-06 fixed) and writes a checkpoint | none | reopen equals before (records, chain, index checksums) |

**Tests to add:** a storage budget probe in longcamp (bytes per turn per class, gated: the core under 1.5 KB per
turn offline); byte-exact compression round trip; C1 and C2 reader equivalence; a restore from a backup without
checkpoints.

---

## 8. Risks

| Risk | Mitigation |
|---|---|
| Compressed rows break ad-hoc SQL and tools (`json_extract`) | stage S3 moves every reader first; a test greps for `json_extract(body` / `json_extract(meta` outside the store |
| Dictionary drift: a later dictionary compresses worse | dictionaries are versioned by id; a retrain only affects new rows |
| An older binary opens a compressed campaign | the `NewerCampaign` write guard plus a `storage_version` meta key; read-only refusal with a clear message |
| C1 removes a key a future feature wants | the block archive keeps the full meta (compacted, not deleted); readers fall back to it |
| Offline ratios overstate the gains | the live estimates use worse ratios (section 4); confirm with live telemetry (docs/systems/INSTRUCTIONS.md: cost figures are estimates until playtest) |
| The checkpoint set grows with history | ladder and level options (R5); keep it out of backups |
| The index becomes the largest on-disk item | not backed up; dropped for cold campaigns; future work: compact the FTS and atom tables |

---

## 9. Side findings (out of scope, reported)

- **Schema drift in emitted events (M).**
  - `faction` events with step `dues` (70 by about 17k turns) are rejected by `chain.event_errors`, so `chain.doctor`
    reports schema problems on real campaigns.
  - Code also emits `faction` `lineage` and `life` `graduated` and `took_trade`, which `event.schema.json` does not
    allow.
  - `Store.verify` does not run the schema check, so play is unaffected.
- **Longcamp final row.** The extra "done" probe row is FAIL only because of `no_leak:surfaces_nonempty` on an empty
  final window. The ungated `recall:intro` check fails from 20k turns.
