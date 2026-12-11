"""Legal documents in the game: read them, accept them, keep a consent record, export the player's own data.

The documents are DRAFTS, not legal advice (docs/legal/README.md). They live in docs/legal/ and are read from there the same
way rules/ is (no network, nothing fetched). Each document's first line carries its version and dates; rules/legal.json adds
titles, the in-game commands, a short summary of each, the opening notice and a log of what changed per version.

This module is presentation and meta only: it writes no event, reads nothing replay depends on, and leaves Game.create as it
is. The gate runs in runtime/play.py before anything else of a new story:

    consent = legal.gate(input_fn, print_fn, brief, args)    # None: declined or refused; nothing may be created
    legal.record(game, consent)                               # after Game.create; the offline unattended path records nothing
    legal.on_open(game, input_fn, print_fn, args)             # on resume: AI notice; re-acceptance if a document changed
    legal.command(text)                                       # /terms /privacy /rules /ai /legal [doc] [page], /source, or None

`args` needs `accept_terms`, `offline` and optionally `interactive` (default: whether stdin is a terminal).

Consent records are a list in campaign meta `legal_consent` (newest last), and on the account ledger with `record_account`.
`export_player_data` and `deletion_plan` are helpers for data-rights tooling (docs/legal/COMPLIANCE_GAPS.md G9).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LG = json.loads((ROOT / "rules" / "legal.json").read_text())
AGE_AFFIRMATIVES_ALLOWED = frozenset({"yes", "i confirm", "i am 18 or older"})   # the floor (phase 49): data may not add a word that confirms an age
if not LG.get("age_affirmatives") or not set(LG["age_affirmatives"]) <= AGE_AFFIRMATIVES_ALLOWED:
    from .safety import SafetyConfigError
    raise SafetyConfigError("rules/legal.json is below the safety floor: age_affirmatives must be a non-empty subset of the engine's own")
if not isinstance(LG.get("minimum_age"), int) or isinstance(LG.get("minimum_age"), bool) or LG["minimum_age"] < 18:
    from .safety import SafetyConfigError
    raise SafetyConfigError("rules/legal.json is below the safety floor: minimum_age must be an integer of at least 18")
FRONT = re.compile(r"^version: (?P<version>\S+) \| effective: (?P<effective>.+?) \| last updated: (?P<updated>\S+)$")
META_KEY = "legal_consent"
DRAFT_NOTE = "These documents are drafts, not legal advice."


def _iso_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ---------- the documents ----------

def spec(doc_id: str) -> dict:
    return next(d for d in LG["documents"] if d["id"] == doc_id)


def text(doc_id: str) -> str:
    return (ROOT / spec(doc_id)["path"]).read_text()


def documents(audience: str | None = None) -> list[dict]:
    """id, title, version, effective date, last-updated date, sha256 of the text, path, command and audience of each document."""
    out = []
    for s in LG["documents"]:
        if audience and s["audience"] != audience:
            continue
        raw = (ROOT / s["path"]).read_bytes()
        m = FRONT.match(raw.decode().splitlines()[0])
        out.append({"id": s["id"], "title": s["title"], "version": m["version"], "effective": m["effective"],
                    "last_updated": m["updated"], "sha256": hashlib.sha256(raw).hexdigest(), "path": s["path"],
                    "command": s["command"], "audience": s["audience"]})
    return out


def consented_ids() -> list[str]:
    """What a consent record covers: the documents accepted and those the Terms incorporate."""
    return list(LG["accept"]) + [i for i in LG.get("incorporated", ("rules", "subscription", "copyright")) if i not in LG["accept"]]


def pages(doc_id: str) -> list[str]:
    lines = text(doc_id).rstrip("\n").split("\n")
    n = LG["page_lines"]
    return ["\n".join(lines[i:i + n]) for i in range(0, len(lines), n)] or [""]


def _cmd(doc_id: str) -> str:
    return "/" + spec(doc_id)["command"]


def show(doc_id: str, page: int = 1) -> str:
    ps = pages(doc_id)
    if not 1 <= page <= len(ps):
        return f"There is no page {page} of the {spec(doc_id)['title']} (pages 1 to {len(ps)})."
    d = next(x for x in documents() if x["id"] == doc_id)
    out = []
    if page == 1:
        out += [f"{d['title']} — version {d['version']}, effective {d['effective']}. DRAFT, not legal advice.", "In short:"]
        out += ["- " + s for s in spec(doc_id)["summary"]] + [""]
    out.append(ps[page - 1])
    out.append("")
    out.append(f"Page {page} of {len(ps)}." + (f" Type {_cmd(doc_id)} {page + 1} for more." if page < len(ps) else " That is the last page."))
    return "\n".join(out)


def index() -> str:
    lines = ["Legal documents (" + DRAFT_NOTE + ")"]
    for d in documents("player"):
        lines.append(f"- {d['title']}: version {d['version']}, effective {d['effective']}. Read: /{d['command']}")
    lines.append(f"- Source code and licence ({SRC['license']}): /source")
    lines.append("Add a page number to read on, for example /terms 2. Full texts: docs/legal/. Contact: contact@example.com")
    return "\n".join(lines)


# ---------- source code (AGPL-3.0 section 13) ----------

SRC = LG["source"]


def _git_ref() -> str | None:
    """The checked-out commit, with "+local changes" when the tree differs from it; None outside a git checkout."""
    try:
        run = lambda *a: subprocess.run(["git", "-C", str(ROOT), *a], capture_output=True, text=True, timeout=3)
        head = run("rev-parse", "HEAD")
        if head.returncode != 0:
            return None
        dirty = run("status", "--porcelain", "--untracked-files=no").stdout.strip()
        return head.stdout.strip() + (" +local changes" if dirty else "")
    except (OSError, subprocess.SubprocessError):
        return None


def release_version() -> str:
    """The game's version: the installed package's, else pyproject.toml's, else "unknown"."""
    try:
        from importlib.metadata import version
        return version("isekai")
    except Exception:
        pass
    try:
        import tomllib
        return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    except Exception:
        return "unknown"


def source_info() -> dict:
    """Where the source of this exact program is: licence, repository URL and the commit it was built from.
    Order: ISEKAI_SOURCE_URL / ISEKAI_SOURCE_REF (a hosted operator sets these to what it runs), SOURCE.json written by
    packaging/build.py, the git checkout, else the release version."""
    built = {}
    try:
        built = json.loads((ROOT / "SOURCE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    ref = os.environ.get("ISEKAI_SOURCE_REF") or (built.get("commit") and built["commit"] + (" +local changes" if built.get(
        "dirty") else "")) or _git_ref() or f"release {release_version()}"
    return {"license": SRC["license"], "license_name": SRC["license_name"],
            "url": os.environ.get("ISEKAI_SOURCE_URL") or built.get("url") or SRC["url"], "ref": ref,
            "version": release_version()}


def source_text() -> str:
    i = source_info()
    return "\n".join([
        f"Source code and licence: this game is free software under the {i['license_name']} ({i['license']}).",
        f"Source code: {i['url']}",
        f"This copy: version {i['version']}, built from {i['ref']}.",
        "You may use, study, change and share it under that licence; if you offer a changed version to others over a",
        "network, the licence asks you to offer them its source too. The licence text is LICENSE in the game files;",
        "third-party notices are THIRD_PARTY_NOTICES.md and licenses/third_party/. The Terms and Privacy Policy cover",
        "the operator's services and do not limit these rights."])


_BY_COMMAND = {s["command"]: s["id"] for s in LG["documents"] if s["command"] and " " not in s["command"]}
_BY_LEGAL_ARG = {s["command"].split(" ", 1)[1]: s["id"] for s in LG["documents"] if s["command"] and " " in s["command"]}


def command(typed: str) -> str | None:
    """The text for a legal command, or None when `typed` is not one (it is then a turn or another command)."""
    t = (typed or "").strip()
    if not t.startswith("/"):
        return None
    cmd, _, arg = t[1:].partition(" ")
    cmd, words = cmd.lower(), arg.split()
    if cmd in SRC["commands"] or (cmd == "legal" and words and words[0].lower() in SRC["commands"]):
        return source_text()
    if cmd == "legal":
        if not words:
            return index()
        key = words[0].lower()
        doc = _BY_LEGAL_ARG.get(key) or _BY_COMMAND.get(key)
        if not doc:
            return f"No document called {words[0]}. " + index()
        words = words[1:]
    elif cmd in _BY_COMMAND:
        doc = _BY_COMMAND[cmd]
    else:
        return None
    if not words:
        return show(doc, 1)
    if not words[0].isdigit():
        return f"There is no page {words[0]}; use a number, for example {_cmd(doc)} 2."
    return show(doc, int(words[0]))


# ---------- acceptance ----------

def _fmt(s: str) -> str:
    return s.replace("{age}", str(LG["minimum_age"]))


def notice() -> list[str]:
    return [_fmt(s) for s in LG["notice"]]


def _norm(answer: str) -> str:
    return re.sub(r"\s+", " ", answer.strip().strip("\"'").rstrip(".!").strip()).lower()


def _ask(input_fn, prompt: str) -> str | None:
    try:
        return input_fn(_fmt(prompt))
    except EOFError:
        return None


def interactive(args) -> bool:
    v = getattr(args, "interactive", None)
    if v is None:
        try:
            return sys.stdin.isatty()
        except (AttributeError, ValueError):
            return False
    return bool(v)


def consent_record(via: str, affirmative: str, age_affirmative: str, now_fn=None, age_from: str | None = None) -> dict:
    docs = {d["id"]: d for d in documents()}
    return {"documents": [{"id": i, "title": docs[i]["title"], "version": docs[i]["version"], "sha256": docs[i]["sha256"]}
                          for i in consented_ids()],
            "accepted": list(LG["accept"]), "minimum_age": LG["minimum_age"], "age_confirmed": True,
            "affirmative": affirmative, "age_affirmative": age_affirmative, "age_confirmed_at": age_from,
            "via": via, "at": (now_fn or _iso_now)(),
            "notice_sha256": hashlib.sha256("\n".join(notice()).encode()).hexdigest(), "draft": True}


def _interactive_accept(input_fn, print_fn, now_fn, ask_age=True, via="interactive", prior=None) -> dict | None:
    a = _ask(input_fn, LG["ask_accept"])
    if a is None or _norm(a) not in LG["affirmatives"]:
        print_fn(LG["declined"])
        return None
    if not ask_age:
        return consent_record(via, a.strip(), prior.get("age_affirmative", ""), now_fn, prior.get("age_confirmed_at") or prior.get("at"))
    b = _ask(input_fn, LG["ask_age"])
    if b is None or _norm(b) not in LG["age_affirmatives"]:
        print_fn(_fmt(LG["under_age"]))
        return None
    return consent_record(via, a.strip(), b.strip(), now_fn)


def gate(input_fn, print_fn, brief: dict, args, now_fn=None) -> dict | None:
    """Before anything else of a new story: the notice, then acceptance of the Terms and the Privacy Policy and confirmation of
    age. Returns the consent record, `{"exempt": "offline_unattended"}` for the offline scripted path run without a terminal
    (tests, piped input; nothing is recorded), or None when the player declined or acceptance could not be given (the caller
    must then create nothing). `accept_terms` and `age_confirmed` are taken out of `brief`, so the seeded world never carries them."""
    in_brief = {k: brief.pop(k) for k in ("accept_terms", "age_confirmed") if k in brief}
    if getattr(args, "accept_terms", False):
        for line in notice():
            print_fn(line)
        return consent_record("flag", "--accept-terms", "--accept-terms", now_fn)
    if in_brief:
        if in_brief.get("accept_terms") is True and in_brief.get("age_confirmed") is True:
            for line in notice():
                print_fn(line)
            return consent_record("brief", "accept_terms: true", "age_confirmed: true", now_fn)
        print_fn(LG["brief_partial"] if in_brief.get("accept_terms") is True else LG["declined"])
        return None
    if interactive(args):
        for line in notice():
            print_fn(line)
        return _interactive_accept(input_fn, print_fn, now_fn)
    if getattr(args, "offline", False):
        print_fn(LG["offline_unattended"])
        return {"exempt": "offline_unattended"}
    print_fn(_fmt(LG["non_interactive"]))
    return None


def history(game) -> list[dict]:
    return game.store.get_meta(META_KEY, []) or []


def record(game, consent: dict | None) -> bool:
    """Append the consent record to the campaign's meta (it survives reopen, backups and export). False when there is nothing
    to record (declined, or the offline unattended path)."""
    if not consent or consent.get("exempt"):
        return False
    hist = history(game) + [consent]
    with game.store.tx() as db:
        game.store.set_meta(META_KEY, hist, db)
    return True


def record_account(account, consent: dict | None) -> bool:
    """The same record on the account ledger (runtime/account.py), where an account exists."""
    if not consent or consent.get("exempt"):
        return False
    with account.tx():
        account._set_meta(META_KEY, (account._meta(META_KEY, []) or []) + [consent])
    return True


def _vkey(v: str) -> tuple:
    return tuple(int(x) if x.isdigit() else 0 for x in re.split(r"[.\-]", v))


def stale(consent: dict) -> list[str]:
    """Documents whose current version differs from the version this record accepted."""
    had = {d["id"]: d["version"] for d in consent.get("documents", [])}
    cur = {d["id"]: d["version"] for d in documents()}
    return [i for i in consented_ids() if had.get(i) != cur.get(i)]


def what_changed(ids: list[str], consent: dict) -> list[str]:
    had = {d["id"]: d["version"] for d in consent.get("documents", [])}
    cur = {d["id"]: d for d in documents()}
    out = [LG["reaccept_head"]]
    for i in ids:
        since = _vkey(had.get(i) or "0")
        notes = [c["summary"] for c in LG["changes"] if c["doc"] == i and since < _vkey(c["version"]) <= _vkey(cur[i]["version"])]
        out.append(f"- {cur[i]['title']} (now version {cur[i]['version']}): " + (" ".join(notes) or f"read {_cmd(i)} for the full text."))
    out.append("Read them with /terms /privacy /rules /legal before you agree.")
    return out


def on_open(game, input_fn, print_fn, args, now_fn=None) -> bool:
    """On resuming a campaign, before the next turn. Shows the AI notice. A campaign whose accepted documents changed (or one
    with no record) needs acceptance again; False means it was not given and the session must end without a turn."""
    hist = history(game)
    if hist and not stale(hist[-1]):
        print_fn(LG["session_ai_line"])
        return True
    if hist:
        for line in what_changed(stale(hist[-1]), hist[-1]):
            print_fn(line)
    print_fn(LG["session_ai_line"])
    if getattr(args, "accept_terms", False):
        prior = hist[-1] if hist else {}
        c = consent_record("flag", "--accept-terms", prior.get("age_affirmative", "--accept-terms"), now_fn,
                           prior.get("age_confirmed_at") or prior.get("at"))
    elif interactive(args):
        if not hist:
            for line in notice():
                print_fn(line)
        c = _interactive_accept(input_fn, print_fn, now_fn, ask_age=not hist, via="reaccept" if hist else "interactive",
                                prior=hist[-1] if hist else None)
        if c is None:
            return False
    elif getattr(args, "offline", False):
        print_fn(LG["offline_unattended"])
        return True
    else:
        print_fn(_fmt(LG["non_interactive"]).replace("A new story", "This story").replace(" Nothing was created.", ""))
        return False
    try:
        return record(game, c) or True
    except sqlite3.Error:                                # a read-only campaign: accepted, but cannot be written here
        print_fn("Note: this campaign file cannot be written here, so your acceptance was not saved.")
        return True


# ---------- data rights ----------

EXPORT_KEYS = ("format", "note", "exported_at", "campaign_id", "consent", "character", "settings", "turns", "your_reports")
SETTINGS_META = ("pace", "mortality", "confirm_risky", "difficulty")
SETTINGS_CONFIG = ("style", "lines", "veils", "tone", "inner_voice", "texture_packs")
# The PC's prose sections the player authors about their own character (runtime/character.py: /pronouns, /character sheet,
# /character note, /appearance, and creation's beliefs and story). An allowlist: never "claims" (about other people), the
# engine's records ("species" grant, "survival", "moon", "fed", ...) or any other entity's prose.
CHARACTER_SECTIONS = ("pronouns", "sheet", "identity", "details", "beliefs", "story")
# what `authored` is, beside the canon in `sheet`: the player's own words, kept as written, not facts the world holds
AUTHORED_NOTE = ("Your own words about your character (pronouns, sheet, notes, appearance, beliefs and story), kept as you "
                 "wrote them. They record what you said, not what the world holds true: \"My brother is the king\" is part of "
                 "your background here, not a fact that he rules. What the world holds about your character is under sheet.")


def _scenes(store) -> list[dict]:
    from . import presentation as PRES
    out = []
    for (t,) in store.db.execute("SELECT turn FROM scene ORDER BY turn").fetchall():
        s = store.scene(t)
        meta = s.get("meta") or {}
        typed = (meta.get("intent") or {}).get("text")
        try:
            shown = PRES.scene_text(store, s)
        except Exception:                               # noqa: BLE001 - the stored text is always a fallback
            shown = s["text"]
        out.append({"turn": t, "kind": meta.get("kind", "turn"), "typed": typed, "shown": shown})
    return out


def export_player_data(game, path=None) -> dict:
    """The player's own world as one JSON bundle: what they typed, the scenes shown to them, their character sheet, settings,
    their own reports and their consent records. Built from an allowlist: never the sealed safety text, safety log entries,
    incidents, billing internals or other operator records. Written to `path` when given."""
    st = game.store
    pc = dict(game.state["entities"].get(game.pc, {}))
    pc["id"] = game.pc
    pro = (game.brief or {}).get("protagonist") or {}
    prose = game.state.get("prose", {}).get(game.pc, {})
    bundle = {
        "format": "player-data-export/1",
        "note": "Your world as stored by the game. " + DRAFT_NOTE + " Safety records are not part of an export; ask "
                "contact@example.com which categories of records are held about you.",
        "exported_at": _iso_now(),
        "campaign_id": st.get_meta("campaign_id"),
        "consent": history(game),
        "character": {"id": game.pc, "name": pc.get("name"), "sheet": pc,
                      "description": {k: v for k, v in pro.items() if isinstance(v, (str, int, float, list, dict))},
                      "authored": {k: prose[k] for k in CHARACTER_SECTIONS if prose.get(k)},
                      "authored_note": AUTHORED_NOTE},
        "settings": {**{k: game.config.get(k) for k in SETTINGS_CONFIG if k in game.config},
                     **{k: st.get_meta(k) for k in SETTINGS_META if st.get_meta(k) is not None},
                     "tone": game.config.get("tone", "")},
        "turns": _scenes(st),
        "your_reports": {"flags": st.get_meta("agency_reports", []) or [],
                         "continuity": st.get_meta("continuity_reports", []) or []},
    }
    if path:
        Path(path).write_text(json.dumps(bundle, ensure_ascii=False, indent=1, default=str))
    return bundle


def deletion_plan(game) -> dict:
    """What deleting this campaign would erase and what must be kept, and why (docs/legal/DATA_RETENTION_SCHEDULE.md).
    Describes only; deletes nothing."""
    st = game.store
    n_events = st.db.execute("SELECT count(*) FROM event").fetchone()[0]
    n_scenes = st.db.execute("SELECT count(*) FROM scene").fetchone()[0]
    return {
        "campaign_id": st.get_meta("campaign_id"),
        "performed": False,
        "erase": [
            {"what": "campaign history", "detail": f"{n_events} events, checkpoints and the derived index"},
            {"what": "typed text and scenes", "detail": f"{n_scenes} scenes with the text typed for each"},
            {"what": "character", "detail": "the character sheet and the free-text description"},
            {"what": "settings", "detail": "style, lines, veils, pace and other preferences"},
            {"what": "your reports", "detail": "/flag and /correct reports kept with the campaign"},
            {"what": "backups", "detail": "made unreadable by destroying the campaign key; expire within 35 days (hosted)"},
        ],
        "retain": [
            {"what": "consent records", "why": "to show which terms were accepted and the age confirmation",
             "period": "while the account exists, then 6 years"},
            {"what": "billing and payment records", "why": "tax and accounting duties", "period": "7 years"},
            {"what": "safety log entries (category, hash, context)", "why": "detecting repeated attempts and appeals",
             "period": "2 years after the incident or until the account closes, whichever is later"},
            {"what": "sealed safety text reported to authorities",
             "why": "legal preservation duty (18 U.S.C. 2258A(h)) and any legal hold", "period": "at least 1 year after the report"},
            {"what": "unsealing log", "why": "tamper-evident accountability; holds no sealed text", "period": "permanent"},
            {"what": "anything under a legal hold", "why": "a legal demand, preservation request or open dispute",
             "period": "until the hold ends"},
        ],
        "note": DRAFT_NOTE,
    }
