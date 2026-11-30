# 30 Security and Integrity

Phase 30 · Status: **Implemented, Tested, Integrated (offline)** · Modules: `security.py`, `turn.py` (input cleaning, rate limit, redacted incidents), `store.py` (head MAC, encrypted verified backup), `narration.py` (refusal) · Rules: `rules/security.json` · Tests: `test_p30_security.py` (12)

## 1. Executive assessment

Integrity here means the world's history is true, complete and only changed by the game's rules. The architecture already guarantees most of it:
- Events are the only source of change, and a pure projector checks every one.
- Model output never writes canon: it is parsed into a fixed segment protocol, screened for agency, knowledge and continuity, and anything that would become canon (speech, details) is validated again.
- The referee's truth is firewalled from narration.
- Every committed turn extends a hash chain that `verify` recomputes.

The remaining edges were:
- Player text could carry the protocol's own tags and delimiters into the prompt.
- Error text could carry secrets into logs.
- Nothing limited how fast a campaign could be driven.
- The hash chain proved consistency but not authenticity: anyone with database access could rewrite history and recompute a valid chain.
- Backups were plain files.
- A hosting layer had no safe mapping from account to campaign file.
- A model refusal was treated as text to repair.

## 2. Threat model and controls

| Threat | Control |
| --- | --- |
| Prompt injection through player text | Model output cannot write canon, whatever the input. Input is also NFKC-normalised; all Unicode format, control, separator and private-use characters and invisible fillers are removed; `[narrate`/`[speech`/... become `(narrate`...; every `<` and `>` becomes ‹ ›, so no delimiter of any shape can be opened or closed; the text is capped at 500 characters; injection attempts are counted for operators |
| Model speaking for absent people or the PC | Speaker ids must be planned and present; PC speech is runner-only and screened (phases 1, 2, 21) |
| Secret leakage (spoilers) | Knowledge firewall and secret screen (phase 12); claims never full-text indexed (phase 8) |
| Credentials in logs | `redact` masks API keys and bearer tokens in incidents and provider-error findings |
| Automated abuse / cost attacks | 20 requests per minute per campaign; plan allowances and token caps refuse before spend (phase 29); breaker during outages (phase 28) |
| History tampering | With `ISEKAI_CHAIN_KEY` set, each commit stores `HMAC-SHA256(key, campaign_id|head_seq|turn|head_hash)` (prefixed `acct:<account_id>|` once the campaign is bound to an account, 2026-11-22); `verify`/`/health` report an unsigned or forged head even when the forger recomputed a consistent chain. Rollback to an older signed copy is caught by `verify(anchor)` against the `head_anchor()` the host keeps outside the database. `require_chain_key` makes a missing key a verification failure in hosted mode |
| Campaign identity (2026-11-22) | The campaign id, and the account id once `Account.attach` binds the campaign (`store.bind_account`, meta `account_id`), are inside the head MAC, so a signed file relabelled as another tenant's fails its signature; `verify(campaign_id=, account_id=)` names a signed file copied to a path whose expected identity differs; a campaign bound to one account cannot be attached to another (ValueError). `Store.restore(src, dest, key, campaign_id, account_id)` refuses (writes nothing) when the image's campaign id differs from `campaign_id`, or its bound account from `account_id`, encrypted or not. Binding an existing signed campaign re-signs its head only when the old signature checks out under the configured key; with no key it stays unbound. Campaigns with no account keep the original MAC form and verify unchanged |
| File permissions (2026-11-22) | Campaign `.db`, its `.index`, the account ledger, their SQLite WAL/SHM side files, every `.part` temp file, backups and restores are created owner-only (0600) through `os.open(..., 0o600)` (`security.ensure_private`, `open_private`), whatever the umask. An existing file's mode is never changed or relied on, so older campaigns open as before |
| Unbounded memory from player text (2026-11-22) | The verb memo (`assertion._verb`, 65,536 words) and the topic regex cache (`presentation.topic_pattern`, 4,096 topic lists) are bounded LRU caches; results are unchanged |
| Stolen backups | `backup(dest, key)` encrypts in memory with AES-256-GCM (32-byte key enforced, random 96-bit nonce, associated data bound to the campaign id), so no plaintext copy touches disk; the encrypted bytes are decrypted and verified in memory before `dest` is written atomically |
| Cross-tenant access | `safe_campaign_path(root, account, campaign)` accepts only lowercase `[a-z0-9_-]{1,64}` ids (full match, so no trailing newline and no case collisions) and refuses paths outside the root |
| Model refusal | Treated as blocking; goes straight to the template without paying for a retry |
| Duplicate or replayed requests | Request ledger with payload hash and CAS commit (phase 1) |

## 3. Decisions

1. **Neutralise, don't reject.** A player who types brackets or angle brackets still gets a turn; their text simply cannot act as protocol.
2. **The MAC covers the head, not every row.** The chain already binds every event and scene to the head; signing the head binds the whole history to the key at the cost of one HMAC per commit. Signing every row would add nothing.
3. **Encryption at rest belongs to the host.** Live databases rely on the host's encrypted volumes (full-database encryption needs SQLCipher, an owner decision). Backups, which leave the host, are encrypted here.
4. **Keys come from the environment**, never from rules or the database, and are never logged.

## 4. Operations notes

Set `ISEKAI_CHAIN_KEY` on every server before the first commit, because older heads report "head is not signed". Rotating the key means re-signing the current head of each campaign after a successful `verify`. Store backup keys separately from backups.

## 15. Testing

An independent security review of this phase found seven issues; six are fixed with tests (delimiter shapes and invisible characters, plaintext backup temp files, MAC binding and rollback, id matching, key length and campaign binding, redaction coverage). Rate-limit atomicity is documented: one writer per campaign, with account-wide limits in the hosting layer.


- Protocol tags, delimiters, control and bidi characters are neutralised, and length is capped.
- An injected `[speech ...]` and stop marker never reach the prompt or canon.
- Secrets are redacted from incidents.
- The rate limit refuses a burst.
- A rewritten scene with a recomputed, self-consistent chain passes without the key and fails with it.
- An encrypted backup round-trips, and a wrong key fails.
- Campaign paths cannot escape the root.
- `test_security_hardening_2026_11_22.py`: a backup cannot be restored as another campaign or into another account; the
  account is inside the head MAC and a copied file fails its expected identity; a bound campaign cannot be attached to
  another account; old unbound campaigns still verify; campaign, index, WAL/SHM, `.part`, backup, restore and ledger files
  are 0600; the two player-text caches are bounded with unchanged results (and the phase 49 account lock and keyed incident
  chain, below).
- A refusal goes to the template with no retry.

## 16-20. Risks, acceptance, status

Lexical neutralisation cannot catch semantic injection ("ignore your instructions"). That is handled by architecture, not filtering: the model cannot change canon, and its prose is screened. Account authentication and payment security belong to the hosting layer. Acceptance: a red-team pass of 200 injection attempts with zero canon changes not caused by the player's own legitimate action, and zero protocol breaks. Implemented and tested offline. Adopt.
