"""MCP server: play AI-Isekai inside Claude Desktop, ChatGPT or any MCP client, narrated by that client's own model, free.

    python3 -m runtime.mcp_server            # stdio; campaigns are kept in ~/.ai-isekai (or $AI_ISEKAI_HOME)

The game runs offline (no API key, no cost): code decides every outcome and the chat model only writes the prose from the
packet each tool returns (runtime/relay.py). Plain JSON-RPC 2.0 over stdio, one message per line; no SDK needed.
See docs/PLAY_WITH_YOUR_AI.md.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import secrets
import sqlite3
import sys
from pathlib import Path

from . import character as CHAR, difficulty as DIFF, legal as LEGAL, presentation as PRES, relay as RL, safety as SAFE, \
    scenecraft as SC, worlds as WORLDS
from . import storage as STO
from .store import CompatibilityError
from .turn import Game

PROTOCOL = "2025-06-18"
HOME = Path(os.environ.get("AI_ISEKAI_HOME") or Path.home() / ".ai-isekai")

_STR = {"type": "string"}
TOOLS = [
    {"name": "new_game",
     "description": "Start a new AI-Isekai story. FIRST show the player the terms notice (call with accept_terms false to get it) "
                    "and ask them to confirm they accept the Terms and Privacy Policy and are 18 or older; only then call with "
                    "both true. Ask the player what kind of story they want (a world preset, or their own tone and setting) "
                    "and who they are (name, pronouns, people, background) before starting; every field is optional. Returns the opening scene to narrate.",
     "inputSchema": {"type": "object", "properties": {
         "accept_terms": {"type": "boolean", "description": "the player said they accept the Terms and Privacy Policy"},
         "age_confirmed": {"type": "boolean", "description": "the player confirmed they are 18 or older"},
         "campaign": {**_STR, "description": "a short name for this save (letters, digits, - and _)"},
         "name": _STR, "pronoun": {**_STR, "description": "he, she or they"},
         "people": {**_STR, "description": "the character's people, e.g. human, elf, dwarf"},
         "background": {**_STR, "description": "how they came to this world, in the player's words"},
         "description": {**_STR, "description": "anything else about them, in the player's words"},
         "want": {**_STR, "description": "what the character wants here"},
         "left_behind": {**_STR, "description": "who or what they left behind on Earth"},
         "regret": {**_STR, "description": "a regret they carry"},
         "difficulty": {**_STR, "description": "easy, moderate or realism"},
         "world": {**_STR, "description": "the kind of story: " + "; ".join(f"{k} ({v['summary']})" for k, v in WORLDS.PRESETS.items())},
         "title": {**_STR, "description": "a title for the story"},
         "tone": {**_STR, "description": "the tone the player wants, in their words"},
         "genre": _STR,
         "culture": {**_STR, "description": "harrow, vael, dorn, sahir, or any name to invent a culture from"},
         "world_rules": {**_STR, "description": "facts about this world the player wants, one per line"},
         "themes_in": {**_STR, "description": "themes the player wants, separated by ;"},
         "lines": {**_STR, "description": "subjects never to show, separated by ; (added to the built-in limits)"},
         "veils": {**_STR, "description": "subjects to fade out from, separated by ;"},
         "humans_only": {"type": "boolean"},
         "confirmations": {"type": "boolean", "description": "false: no \"are you sure?\" questions (risky actions go ahead); "
                                                             "the player can change it later with /confirm on or /confirm none"},
         "seed": {**_STR, "description": "world seed; omit for a new random world"}},
         "required": ["accept_terms", "age_confirmed"]}},
    {"name": "act",
     "description": "The player's action or words, exactly as they typed them (also game commands such as /codex, /who, /place, "
                    "/terms, /source). Returns a packet: narrate it as the server instructions say.",
     "inputSchema": {"type": "object", "properties": {"text": _STR, "campaign": _STR}, "required": ["text"]}},
    {"name": "resume_game",
     "description": "Reopen a saved story and get a recap of where things stand. accept_terms is needed only if the server "
                    "says the documents changed.",
     "inputSchema": {"type": "object", "properties": {"campaign": _STR, "accept_terms": {"type": "boolean"}},
                     "required": ["campaign"]}},
    {"name": "list_games", "description": "The saved stories.", "inputSchema": {"type": "object", "properties": {}}},
]


class Server:
    def __init__(self, home: Path = HOME, storage: str | None = None, remote=None):
        """`storage` (or $AI_ISEKAI_STORAGE): keep stories online (runtime/storage.py); else files under `home`."""
        self.home = Path(home)
        self.storage = storage
        self.remote = remote                              # a backend object, for tests; else made from `storage`
        self.syncs: dict[str, STO.Synced] = {}
        self.games: dict[str, tuple[Game, RL.Session]] = {}
        self.current: str | None = None

    # ---------- campaigns ----------

    def _path(self, name: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name or ""):
            raise ValueError("campaign names use letters, digits, - and _ only (at most 64)")
        return self.home / f"{name}.db"

    def _game(self, name: str | None) -> tuple[Game, RL.Session]:
        name = name or self.current
        if not name:
            raise ValueError("no story is open: call new_game or resume_game first")
        if name not in self.games:
            self.resume_game({"campaign": name})
        self.current = name
        return self.games[name]

    def new_game(self, a: dict) -> str:
        notice = "\n".join(LEGAL.notice())
        if a.get("accept_terms") is not True or a.get("age_confirmed") is not True:
            return ("Nothing was created. Show the player this notice, then ask whether they accept the Terms of Service and "
                    "Privacy Policy and confirm they are 18 or older. Call new_game again with accept_terms and age_confirmed "
                    "true only if they say yes.\n\n" + notice)
        name = a.get("campaign") or f"story-{secrets.token_hex(3)}"
        path = self._path(name)
        if self.storage:
            sync = self._sync(name)
            sync.fresh()
            path = sync.path
        elif path.exists():
            raise ValueError(f"a story named {name} already exists: use resume_game, or pick another name")
        self.home.mkdir(parents=True, exist_ok=True)
        brief = WORLDS.build(a.get("world"), **{k: a.get(k) for k in (*WORLDS.SETTING_KEYS, *WORLDS.CHARACTER_KEYS, *WORLDS.ANCHOR_KEYS)})
        brief["peoples"] = "human" if a.get("humans_only") else "mixed"
        pro = brief["protagonist"]
        level = DIFF.parse(brief["difficulty"]) if brief.get("difficulty") else DIFF.DF["default_new_game"]
        if not level:
            raise ValueError(f"difficulty must be one of {', '.join(DIFF.LEVELS)}")
        brief["difficulty"] = level
        brief.update(accept_terms=True, age_confirmed=True)
        out = []
        consent = LEGAL.gate(lambda _p: "", lambda s: None, brief, argparse.Namespace(accept_terms=False, offline=False, interactive=False))
        if consent is None:                               # unreachable with both flags true; never create without a record
            return "Nothing was created: acceptance could not be recorded."
        if CHAR.wants_creation(pro):
            sheet, notes = CHAR.interpret(pro)
            out += [f"Note: {n}" for n in notes] + [CHAR.card(sheet)]
        provider = RL.CaptureProvider()
        g = Game.create(str(path), brief, a.get("seed") or secrets.token_hex(4), provider)
        LEGAL.record(g, consent)
        if a.get("confirmations") is False:
            g.play("/confirm none")
        note = self._save(name, g)
        if note.lstrip().startswith("SAVE ERROR"):       # another device saved this name first: never play on from the rejected copy
            return f"Story '{name}' was not started online.{note}"
        sess = RL.Session(provider)
        self.games[name], self.current = (g, sess), name
        out += [SAFE.opening_notice(), PRES.opening_card(g)]
        return (f"Story '{name}' started (saved at {path}). Show the player the notice and opening below; narrate the opening "
                "card as the first scene, keeping its facts.\n\n" + "\n\n".join(out) + note)

    def resume_game(self, a: dict) -> str:
        name = a["campaign"]
        path = self._path(name)
        if self.storage:
            sync = self._sync(name)
            if not sync.pull():
                raise ValueError(f"no story named {name}; list_games shows the saved ones")
            path = sync.path
        elif not path.exists():
            raise ValueError(f"no story named {name}; list_games shows the saved ones")
        provider = RL.CaptureProvider()
        g = Game.open(str(path), provider)
        lines: list[str] = list(f"Notice: {n}" for n in g.store.notices)
        ok = LEGAL.on_open(g, lambda _p: "", lines.append,
                           argparse.Namespace(accept_terms=a.get("accept_terms") is True, offline=False, interactive=False))
        if not ok:
            return "\n".join(lines) + ("\n\nThe story was not opened. Show the player this, and call resume_game again with "
                                       "accept_terms true only if they accept.")
        sess = RL.Session(provider)
        self.games[name], self.current = (g, sess), name
        recap = SC.previously(g)
        first = g.store.recent_scenes(1)[0]
        lines += recap + ["", PRES.scene_text(g.store, first)]
        return f"Story '{name}' reopened. Recap and the last scene, to show the player:\n\n" + "\n".join(lines)

    def act(self, a: dict) -> str:
        g, sess = self._game(a.get("campaign"))
        text = a.get("text")
        text = (text if isinstance(text, str) else "").strip()
        if not text:
            raise ValueError("text is empty: pass the player's words")
        if (page := LEGAL.command(text)) is not None:
            return "Game page; show it as it is:\n\n" + page
        sess.mark()
        r = g.play(text)
        return sess.packet(r.text, r.kind) + self._save(self.current, g)

    def _sync(self, name: str) -> STO.Synced:
        if name not in self.syncs:
            self.syncs[name] = STO.Synced(self.storage, name, self.home / "cache", remote=self.remote)
        return self.syncs[name]

    def _save(self, name: str, g: Game) -> str:
        """Push an online story; a note for the chat model when it could not be saved online."""
        if not self.storage:
            return ""
        try:
            self._sync(name).push(g.store.db)
            return ""
        except STO.StorageConflict as e:
            self.games.pop(name, None)                   # never play on from a copy that lost the race
            return f"\n\nSAVE ERROR: {e}. Tell the player; call resume_game to continue from the newest save."
        except STO.StorageError as e:
            return f"\n\n(Saving online failed: {e}. The turn is kept on this computer and uploads at the next save.)"

    def list_games(self, _a: dict) -> str:
        if self.storage:
            names = (self.remote or STO.backend(self.storage)).list()
        else:
            names = sorted(p.stem for p in self.home.glob("*.db")) if self.home.exists() else []
        return "Saved stories: " + (", ".join(names) if names else "none yet")

    # ---------- JSON-RPC ----------

    def handle(self, msg: dict) -> dict | None:
        if not isinstance(msg, dict):                     # a batch or a bare value: not supported, answered, never a crash
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request: one JSON object per line"}}
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if not isinstance(params, dict):
            params = {}
        if mid is None:                                   # a notification: no reply
            return None
        if method == "initialize":
            res = {"protocolVersion": params.get("protocolVersion") or PROTOCOL, "capabilities": {"tools": {}},
                   "serverInfo": {"name": "ai-isekai", "version": "0.1.0"}, "instructions": RL.GUIDE}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": TOOLS}
        elif method == "tools/call":
            args = params.get("arguments") or {}
            res = self.call(params.get("name"), args if isinstance(args, dict) else {})
        else:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"unknown method {method}"}}
        return {"jsonrpc": "2.0", "id": mid, "result": res}

    def call(self, name: str, args: dict) -> dict:
        fn = {"new_game": self.new_game, "act": self.act, "resume_game": self.resume_game, "list_games": self.list_games}.get(name)
        if fn is None:
            return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
        noise = io.StringIO()
        try:
            with contextlib.redirect_stdout(noise):     # stdout carries JSON-RPC only: engine prints go nowhere
                text = fn(args)
            return {"content": [{"type": "text", "text": text}]}
        except (ValueError, KeyError, FileExistsError, CompatibilityError, sqlite3.Error, STO.StorageError) as e:
            return {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True}


def claude_config_path() -> Path:
    """Where Claude Desktop keeps its config on this computer."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming") / "Claude" / "claude_desktop_config.json"
    return Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "Claude" / "claude_desktop_config.json"


def install_claude(path: Path | None = None, storage: str | None = None) -> str:
    """Add this server to Claude Desktop's config (kept: every other server and setting; a backup of the old file)."""
    path = Path(path or claude_config_path())
    cfg = {}
    if path.exists():
        try:
            cfg = json.loads(path.read_text() or "{}")
        except ValueError as e:
            raise SystemExit(f"error: {path} is not valid JSON ({e}); fix or remove it first") from e
        path.with_name(path.name + ".bak").write_text(path.read_text())
    entry = {"command": sys.executable, "args": [str(Path(__file__).resolve().parents[1] / "isekai_mcp.py")]}
    if storage:
        entry["env"] = {"AI_ISEKAI_STORAGE": storage}
    cfg.setdefault("mcpServers", {})["ai-isekai"] = entry
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2) + "\n")
    return (f"Added AI-Isekai to Claude Desktop ({path}). Restart Claude Desktop, then say: Let's play AI-Isekai.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="AI-Isekai MCP server (stdio).")
    ap.add_argument("--install-claude", action="store_true", help="add this server to Claude Desktop's config and exit")
    ap.add_argument("--home", default=str(HOME), help="folder for saved stories")
    ap.add_argument("--storage", default=os.environ.get("AI_ISEKAI_STORAGE"),
                    help="keep stories online: postgres://..., libsql://..., s3://bucket/prefix")
    a = ap.parse_args(argv)
    if a.install_claude:
        print(install_claude(storage=a.storage))
        return 0
    srv = Server(Path(a.home), a.storage)
    out = sys.stdout
    for line in sys.stdin:
        if not line.strip():
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                reply = srv.handle(msg)
            except Exception as e:                        # noqa: BLE001 - one bad request must not end the session
                reply = {"jsonrpc": "2.0", "id": msg.get("id") if isinstance(msg, dict) else None,
                         "error": {"code": -32603, "message": f"internal error: {type(e).__name__}"}}
        if reply is not None:
            out.write(json.dumps(reply) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
