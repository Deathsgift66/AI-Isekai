"""Security and integrity (docs/systems/30_security_and_integrity.md).

The game's integrity rests on one rule set in phase 0: code owns truth, models own prose, and events are the
only source of change. This module holds the remaining edges:
* player input cannot impersonate the protocol (segment tags, the stop marker, prompt delimiters) or flood it;
* secrets never reach logs or incidents;
* a campaign cannot be driven faster than a person plays;
* stored history is tamper-evident with a keyed MAC over the hash-chain head (when the server has a key);
* backups can be encrypted (AES-256-GCM, bound to the campaign) and are verified before they are trusted; a restore must
  name the campaign (and account) it restores, and refuses a backup of another;
* campaign files, side files, temp files and backups are created owner-only (0600);
* campaign paths are derived only from validated ids.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import unicodedata
from pathlib import Path

SR = json.loads((Path(__file__).resolve().parents[1] / "rules" / "security.json").read_text())
_TAG_RE = re.compile(r"\[\s*(?:" + "|".join(SR["protocol_tags"]) + r")\b", re.I)
_SECRET_RE = re.compile(r"(sk-ant-[A-Za-z0-9_-]{8,}|sk-[A-Za-z0-9]{20,}|(?i:bearer)\s+[A-Za-z0-9._-]{16,})")
ID_RE = re.compile(SR["id_pattern"])
_INVISIBLE = {"ㅤ", "ᅟ", "ᅠ", "ﾠ", "͏", "⠀", "឴", "឵", *(chr(c) for c in range(0xFE00, 0xFE10)), *(chr(c) for c in range(0xE0100, 0xE01F0))}             # Hangul fillers, the combining grapheme joiner, braille blank, variation selectors: they render as nothing


def _strip_invisible(t: str) -> str:
    """Remove every format, control, separator and private-use character (Unicode Cf, Cc, Zl, Zp, Co) and
    invisible fillers, so nothing hidden can sit inside a tag or delimiter."""
    return "".join(c for c in t if c == " " or (unicodedata.category(c) not in ("Cf", "Cc", "Zl", "Zp", "Co")
                                                 and c not in _INVISIBLE))


def clean_input(text: str) -> tuple[str, list[str]]:
    """Player text made safe to embed: normalised, invisible characters removed, protocol tags neutralised,
    angle brackets replaced (so no delimiter of any shape can be closed or opened), length capped.
    Returns (text, what was changed)."""
    flags = []
    raw = text or ""
    safe = raw.encode("utf-8", "ignore").decode("utf-8")   # a lone surrogate cannot be stored or hashed: dropped at intake
    if safe != raw:
        raw = safe
        flags.append("control")
    if len(raw) > SR["raw_input_factor"] * SR["max_input_chars"]:     # bound the work before normalising (NFKC can expand 18x)
        raw = raw[: SR["raw_input_factor"] * SR["max_input_chars"]]
        flags.append("truncated")
    t = unicodedata.normalize("NFKC", raw).replace("\t", " ").replace("\r", " ").replace("\n", " ")
    t2 = _strip_invisible(t)
    if t2 != t:
        flags.append("control")
    t3 = _TAG_RE.sub(lambda m: "(" + m.group(0)[1:], t2).replace("<", "‹").replace(">", "›")
    if t3 != t2:
        flags.append("protocol")
    t4 = re.sub(r"\s{2,}", " ", t3).strip()
    if len(t4) > SR["max_input_chars"]:
        t4 = t4[: SR["max_input_chars"]].rstrip()
        if "truncated" not in flags:
            flags.append("truncated")
    return t4, flags


def clean_field(text, cap: int) -> str:
    """Brief and config text bound for a system prompt: cleaned like player input, then capped."""
    return clean_input(str(text if text is not None else ""))[0][:cap].rstrip()


def clean_items(items, n: int | None = None, cap: int | None = None) -> list[str]:
    caps = SR["brief_caps"]
    out = []
    for x in items if isinstance(items, (list, tuple)) else []:
        t = clean_field(x, cap or caps["item"])
        if t and t not in out:
            out.append(t)
    return out[: caps["items"] if n is None else max(0, n)]


def clean_rules(rules, n: int | None = None) -> list[str]:
    """World rules bound for the referee's LAW lines: cleaned, each capped, at most a fixed number."""
    caps = SR["brief_caps"]
    return clean_items(rules, caps["world_rules"] if n is None else n, caps["world_rule"])


def redact(text: str) -> str:
    return _SECRET_RE.sub("[redacted]", text or "")


def rate_ok(store, now_s: float, extra: int = 0) -> bool:
    """Per-campaign request rate. One process writes a campaign at a time (CAS commit), so the count is
    advisory against bursts; account-wide limits belong to the hosting layer. `extra=1` asks before a new request
    row exists, so a refused flood leaves nothing behind."""
    n = store.db.execute("SELECT count(*) FROM request WHERE started_at > ?", (now_s - 60,)).fetchone()[0]
    return n + extra <= SR["turns_per_minute"]          # extra: a request about to be registered


def chain_key() -> bytes | None:
    k = os.environ.get(SR["chain_key_env"])
    return k.encode() if k else None


def head_mac(campaign_id: str, head_hash: str, head_seq: int, turn: int, key: bytes, account_id: str | None = None) -> str:
    """Binds the chain head to this campaign, its event count and its turn count, and to its account when the campaign is
    bound to one (2026-11-22). A campaign with no account keeps the original form, so it verifies unchanged."""
    msg = f"{campaign_id}|{head_seq}|{turn}|{head_hash}"
    if account_id:
        msg = f"acct:{account_id}|{msg}"
    return hmac.new(key, msg.encode(), hashlib.sha256).hexdigest()


def checkpoint_mac(campaign_id: str, header: dict, key: bytes) -> str:
    """Binds a checkpoint's contents (its body hash) to this campaign, its seq, the chain head it claims to agree with
    and the rules that made it. Without it, anyone who can write the database could swap in an edited state."""
    f = [campaign_id, "ckpt", header.get("seq"), header.get("last_turn"), header.get("chain_head"), header.get("state_hash"),
         header.get("rules_version"), header.get("size")]
    return hmac.new(key, "|".join(str(x) for x in f).encode(), hashlib.sha256).hexdigest()


def checkpoint_trusted(campaign_id: str | None, header: dict, key: bytes | None) -> bool:
    """With no key configured every checkpoint is trusted (as before); with one, only a checkpoint signed by it."""
    if not key:
        return True
    mac = header.get("mac")
    return bool(mac and campaign_id) and hmac.compare_digest(str(mac), checkpoint_mac(campaign_id, header, key))


def safe_campaign_path(root: str, account: str, campaign: str) -> Path:
    """Where a campaign lives for a hosted account. Ids are lowercase `[a-z0-9_-]{1,64}` (full match), so no
    path can escape the root and no two ids collide on a case-insensitive filesystem."""
    if not ID_RE.fullmatch(account or "") or not ID_RE.fullmatch(campaign or ""):
        raise ValueError("invalid account or campaign id")
    base = Path(root).resolve()
    p = (base / account / f"{campaign}.db").resolve()
    if base not in p.parents:
        raise ValueError("path escapes the campaign root")
    return p


def _aead(key: bytes):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("backup key must be exactly 32 bytes (AES-256)")
    return AESGCM(key)


def encrypt_bytes(data: bytes, key: bytes, bind: str = "") -> bytes:
    """AES-256-GCM with a random 96-bit nonce; `bind` (the campaign id) is authenticated, so a backup of one
    campaign cannot be passed off as another's."""
    nonce = os.urandom(12)
    return b"ISEKAI-ENC1" + nonce + _aead(key).encrypt(nonce, data, b"isekai-backup:" + bind.encode())


def decrypt_bytes(raw: bytes, key: bytes, bind: str = "") -> bytes:
    if not raw.startswith(b"ISEKAI-ENC1"):
        raise ValueError("not an encrypted campaign backup")
    return _aead(key).decrypt(raw[11:23], raw[23:], b"isekai-backup:" + bind.encode())


PRIVATE_MODE = 0o600         # campaign files, their side files, temp files and backups: owner-only, whatever the umask


def open_private(path: str, mode: str = "wb"):
    """Open `path` for writing, created owner-only (0600). An existing file is truncated and narrowed to 0600 too, so a
    `.part` left by an earlier, world-readable release cannot carry its mode into the new bytes."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_CLOEXEC", 0), PRIVATE_MODE)
    try:
        os.fchmod(fd, PRIVATE_MODE)
    except (AttributeError, OSError):
        pass
    return os.fdopen(fd, mode)


def ensure_private(path: str) -> bool:
    """Create `path` empty and owner-only if it does not exist yet (an empty file is a valid empty SQLite database), so
    SQLite opens a file whose mode it then copies to its WAL, SHM and journal files. True when this call created it.
    An existing file is left as it is: opening an older campaign never depends on, or changes, its mode."""
    if not path or path == ":memory:" or str(path).startswith("file:"):
        return False
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_CLOEXEC", 0), PRIVATE_MODE)
    except FileExistsError:
        return False
    try:
        os.fchmod(fd, PRIVATE_MODE)
    except (AttributeError, OSError):
        pass
    os.close(fd)
    return True


def private_side_files(path: str) -> None:
    """Narrow SQLite's side files of a database this process created (`-wal`, `-shm`, `-journal`) to 0600. SQLite already
    copies the database's mode to them; this is the belt to that brace, never a failure."""
    for suffix in ("-wal", "-shm", "-journal"):
        p = f"{path}{suffix}"
        try:
            if os.path.exists(p) and os.stat(p).st_uid == os.getuid():
                os.chmod(p, PRIVATE_MODE)
        except OSError:
            pass


def write_atomic(dest: str, data: bytes) -> None:
    tmp = f"{dest}.part"
    with open_private(tmp) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dest)


def decrypt_file(src: str, dest: str, key: bytes, bind: str = "") -> None:
    """Restore: the plaintext is written only where the operator asks for it."""
    write_atomic(dest, decrypt_bytes(Path(src).read_bytes(), key, bind))
