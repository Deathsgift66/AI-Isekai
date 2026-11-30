# 27 Scalability

Phase 27 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `scale.py`, `store.py` (checkpoint table, `state_at`), `checkpoint.py` (`encode`, `decode`), `memory.py` (tail catch-up from a checkpoint), `turn.py` (open, conflict refresh, periodic checkpoints, `populate`) · Rules: `rules/scale.json` · Tests: `test_p27_scalability.py` (4)

## 1. Executive assessment

A persistent world has to scale in two directions.

**History.** A campaign of thousands of turns must open, recover and be audited quickly. Before this phase, opening a campaign replayed every event; so did index catch-up and recovery from a commit conflict. Phase 25 made each event's cost flat, but the number of events still grew without bound.

**World.** A world that is only populated in its first city feels hollow the moment the player travels. Seeds placed people only in the starting city, so every other settlement was empty. This blocked supply errands (phase 24), rumors with witnesses and trade.

Both are now handled.

## 2. Ideal player experience

A year-long campaign opens as fast as a new one. Riding to a village for the first time, the player finds its people: a gate warden, a stallholder, a smith, someone drawing water. They are the same people on every replay of that campaign, and they keep their own routines and stock from then on.

## 3. Failure modes and controls

| Failure | Control |
| --- | --- |
| Open time grows with history | Compressed checkpoints every 400 events in the campaign database (newest 3 kept); open = newest valid checkpoint + tail replay |
| A past state (a return visit's recap) replays from genesis | Besides the newest 3, a ladder of at most `checkpoint_ladder` (8) older checkpoints made under the current rules is kept, the oldest of each of 8 equal bands of history; `state_at` of any past seq replays at most about 2/8 of history, reading only the events it needs (R7-P, PER-01) |
| A bad checkpoint corrupts state | Used only if its rules version matches, its chain head equals the stored chain row for its turn, and its body hashes to the header; otherwise the next one, otherwise a full replay |
| Index catch-up replays everything | Tail catch-up starts from `state_at(indexed_seq)`; a full rebuild only when the index is empty, ahead, stale, stamped with another derivation (`index.IX_VERSION`) or bound to another timeline (meta `anchor`, the chain hash of the turn holding the indexed seq) (R7-P, PER-03/05). A rebuild walks an indexed atom chain, so it is linear in history (PER-06) |
| Empty settlements | `scale.populate` creates one person per site (by the site's trade) plus a few extras on the PC's first arrival, as `create_entity` events |
| Non-deterministic population | Pure function of seed, settlement and existing ids; names from the campaign culture; tested to match on a fresh campaign |
| Populating twice | `peopled` checks for anyone whose home is in the settlement |

## 4. Decisions

1. **Checkpoints live in the campaign database**, not in side files, so they are written and pruned in the same transactional store and back up together. They are an optimisation only: correctness never depends on them, and a failed checkpoint never fails a turn.
2. **Lazy population at first visit**, not at seed time. Seeding the whole region up front would multiply the seed size and simulation work for places the player may never see. Populating on arrival keeps cost proportional to play.
3. **Populated people are "extra" tier**, with no secrets. Secrets and major roles come from authored threads; minor people should not carry invented secrets that nothing pays off.

## 9. Integration

Phases 16 and 19 (routines, trade) run for the new people; phase 24 supply errands now have sources in other towns; phase 22 talk reaches people who can hear it; phase 25 flat apply cost; phase 28 recovery uses `state_at`.

## 10-14. Measurements

On a 1,143-event campaign file, opening takes 28 ms from a checkpoint and 70 ms by full replay; the gap grows linearly with history. A checkpoint of a 0.5 MB state compresses to roughly a tenth at zstd level 6.

## 15. Testing

- Checkpoints are written and pruned, and reopening matches a full replay and keeps playing.
- A corrupt body and a stale rules version both fall back to full replay with identical records.
- `state_at` works for a past sequence number.
- A settlement is peopled on first arrival, once, deterministically, with one role per site, and replays identically.

## 16-20. Risks, acceptance, status

Atoms and event summaries still grow in state (append-only history), so checkpoints grow too. Archiving closed atoms into frames (the spec's M3 archive) is the next step past about 50,000 events. Live acceptance: opening a 10,000-event campaign in under 300 ms, and p95 index catch-up after a crash in under 1 s. Implemented and tested offline. Adopt.
