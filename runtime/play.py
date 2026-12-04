"""Command-line play.

    python3 -m runtime.play --new runtime/tests/fixtures/brief_example.yaml --seed demo --db /tmp/camp.db --offline
    python3 -m runtime.play --db /tmp/camp.db            # resume; uses the live model API unless --offline

`--offline` uses the scripted narrator (no API key, no cost). `--relay` plays offline too and prints, each turn, a packet to
paste into any chat model (Claude, ChatGPT, ...) so it narrates for free (runtime/relay.py; docs/PLAY_WITH_YOUR_AI.md). Without it, ANTHROPIC_API_KEY or an
`ant auth login` profile must be available.

Live narration: `--provider anthropic` (the default; ANTHROPIC_API_KEY), `openai` (OPENAI_API_KEY) or `compatible` (any
OpenAI-compatible server: `--base-url http://localhost:11434/v1 --model llama3.1` for a free local Ollama). `--model` picks the
model. `--storage URL` keeps the story online (PostgreSQL, Turso/libSQL, S3; runtime/storage.py) and `--db` is then its name.

A new campaign starts with "Who are you?" (phase 46: people, background, name, pronouns, age, look, a free skill for
humans, anything else) when stdin is a terminal or `--create` is given; `--no-create` or piped input skips it, and the
brief's `protagonist` block (which may carry the same fields) is used as it is.

The opening asks four things in order: name, how to play (easy, moderate, realism; rules/difficulty.json), people, and one
free description. `--difficulty <level>` (or `--hard` for realism) sets the level without asking; the brief may carry
`difficulty:` too. A campaign made with none recorded plays as before.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys

from . import character as CHAR, difficulty as DIFF, legal as LEGAL, interpret as IP, llm, narration as N, relay as RL, presentation as PRES, safety as SAFE, scenecraft as SC, texture as TEX
from . import storage as STO, worlds as WORLDS
from .store import CompatibilityError
from .turn import Game


RELAY_START = "\n===== Paste everything up to the END line into your chat AI once, before the first turn =====\n"
RELAY_TURN = "\n===== Paste into your chat AI =====\n"
RELAY_END = "\n===== END =====\n"


def create_brief(brief: dict, input_fn=None, print_fn=None) -> dict:
    """Ask who the PC is, show what was read (and what was clamped or left out, and why) and the summary card, and return
    the brief with the answers merged into its protagonist. No answer at all returns the brief unchanged."""
    input_fn, print_fn = input_fn or (lambda p: input(p)), print_fn or print
    pro = brief.get("protagonist") or {}
    answers = CHAR.ask(input_fn, print_fn, {"name": pro.get("name"), "pronoun": pro.get("pronoun")})
    if not answers:
        return brief
    level = answers.pop("difficulty", None)                # how to play is the campaign's, not the protagonist's
    merged = {**brief, **({"difficulty": level} if level else {}), "protagonist": CHAR.merge(pro, answers)}
    if CHAR.wants_creation(merged["protagonist"]):
        sheet, notes = CHAR.interpret(merged["protagonist"])
        for n in notes:
            print_fn("Note: " + n)
        print_fn("")
        print_fn(CHAR.card(sheet))
        print_fn("")
    return merged


def reader(provider, args):
    """The gated model reader (interpret.AssistedReader) for a live provider, asked only about lines the rule reader
    cannot settle, its proposals checked and recorded by code. Opt-in with --model-reader; None offline, with --relay,
    or when rules/interpret_model.json turns it off."""
    if args.offline or not getattr(args, "model_reader", False) or not IP.MR.get("enabled", True):
        return None
    return IP.AssistedReader(provider)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Play a campaign.")
    ap.add_argument("--db", required=True, help="the story's file, or its name with --storage")
    ap.add_argument("--storage", default=os.environ.get("AI_ISEKAI_STORAGE"),
                    help="keep the story online: postgres://..., libsql://..., s3://bucket/prefix (or $AI_ISEKAI_STORAGE)")
    ap.add_argument("--provider", default="anthropic", choices=sorted(llm.PROVIDERS), help="who narrates when not --offline")
    ap.add_argument("--model", help="the model to narrate with")
    ap.add_argument("--base-url", help="the server for --provider compatible (or openai through a proxy)")
    ap.add_argument("--no-confirm", action="store_true", help="no \"are you sure?\" questions: risky actions go ahead (same as /confirm none)")
    ap.add_argument("--ai-reader", action=argparse.BooleanOptionalAction, default=None,
                    help="the AI reads what you type and tells the game what you mean (default: on whenever an AI narrates; "
                         "--no-ai-reader reads by the game's own rules only)")
    ap.add_argument("--price-in", type=float, help="USD per million input tokens, for a paid model the price table lacks")
    ap.add_argument("--price-out", type=float, help="USD per million output tokens")
    ap.add_argument("--new", metavar="WORLD", help="start a new story: a world (" + ", ".join(WORLDS.PRESETS)
                    + ") or a brief YAML/JSON file")
    ap.add_argument("--seed", default="0")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--relay", action="store_true", help="offline, with a packet each turn to paste into your own chat AI")
    ap.add_argument("--create", action="store_true", help="ask who you are before the first scene, even with piped input")
    ap.add_argument("--no-create", action="store_true", help="skip the opening questions; the brief's protagonist is used")
    ap.add_argument("--humans-only", action="store_true", help="the townsfolk are all human (the brief's `peoples: human`)")
    ap.add_argument("--difficulty", help="easy, moderate or realism (rules/difficulty.json); overrides the brief's")
    ap.add_argument("--hard", action="store_true", help="the same as --difficulty realism")
    ap.add_argument("--accept-terms", action="store_true", help="I have read and accept the Terms of Service and Privacy Policy "
                    "(docs/legal/) and confirm I am 18 or older")
    ap.add_argument("--num-ctx", type=int, default=8192, help="--provider ollama: context size in tokens (its default can truncate the prompt)")
    ap.add_argument("--model-reader", action="store_true",
                    help="also let the model help the rule reader on the few lines it cannot settle (interpret.AssistedReader); "
                         "off by default: --ai-reader already reads hard lines, and both would pay twice")
    args = ap.parse_args(argv)
    sync = None
    if args.storage:                                       # the story lives online; play runs on its local working copy
        try:
            sync = STO.Synced(args.storage, args.db)
            if args.new:
                sync.fresh()
            elif not sync.pull():
                print(f"error: no story named {args.db} in {STO.describe(args.storage)}. Use --new BRIEF to start one.", file=sys.stderr)
                return 2
        except STO.StorageError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        args.db = str(sync.path)
    if os.path.isdir(args.db):
        print(f"error: {args.db} is a directory, not a campaign file.", file=sys.stderr)
        return 2
    if not args.new and not os.path.exists(args.db):      # a typo must not create a blank campaign file and its index
        print(f"error: {args.db} does not exist. Use --new BRIEF to start a campaign there.", file=sys.stderr)
        return 2
    if args.relay:
        args.offline = True
    try:
        provider = RL.CaptureProvider() if args.relay else llm.ScriptedProvider(N.scripted_narrator) if args.offline else \
            llm.make_provider(args.provider, args.model, args.base_url, args.price_in, args.price_out, args.num_ctx)
    except ValueError as e:                                # a bad provider choice, or a local server that is not on this machine
        print(f"error: {e}", file=sys.stderr)
        return 2
    try:
        if args.new:
            try:
                brief = WORLDS.build(args.new)            # a preset (mystery, adventure, cozy, intrigue, survival) or a brief file
            except ValueError as e:
                ap.error(str(e))
            if args.humans_only:                          # phase 47: townsfolk of many peoples unless asked otherwise
                brief["peoples"] = "human"
            else:
                brief.setdefault("peoples", "mixed")
            if (consent := LEGAL.gate(input, print, brief, args)) is None:   # legal: before anything else; declining creates nothing
                return 2
            if not args.no_create and (args.create or sys.stdin.isatty()):
                brief = create_brief(brief)
                brief = {"difficulty": DIFF.DF["default_new_game"], **brief}   # the opening was shown: its default applies
            level = "realism" if args.hard else DIFF.parse(args.difficulty) if args.difficulty else None
            if args.difficulty and not level:
                ap.error(f"--difficulty must be one of {', '.join(DIFF.LEVELS)}")
            if level:
                brief = {**brief, "difficulty": level}
            g = Game.create(args.db, brief, args.seed, provider)
            LEGAL.record(g, consent)
        else:
            g = Game.open(args.db, provider)
    except (FileExistsError, CompatibilityError, sqlite3.Error) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    def save():                                 # an online story is pushed after every turn and on exit
        if sync is None:
            return True
        try:
            sync.push(g.store.db)
            return True
        except STO.StorageConflict as e:
            print(f"\nerror: {e}. This copy was not uploaded; reopen the story to continue from the newest save.", file=sys.stderr)
            return False
        except STO.StorageError as e:
            print(f"\nNotice: could not save online ({e}). Your turns are kept on this device and upload at the next save.",
                  file=sys.stderr)
            return True
    if args.no_confirm:
        g.play("/confirm none")
    if args.new and not save():
        return 1
    if not args.offline:                                   # the borderline harm check (runtime/harm_check.py): offline, its failure label
        g.harm_checker = provider
    if not args.offline and not args.relay and args.ai_reader is not False:   # pipeline stage 2: the AI interpreter (runtime/reading.py)
        g.ai_interpreter = (provider, args.model or "claude-haiku-5-5")
    g.interpreter = reader(provider, args)                 # opt-in (--model-reader): None reads by the rules and the AI reader
    for note in g.store.notices:                           # what this open found that play cannot fix (rules edited, history changed)
        print(f"Notice: {note}")
    if not args.new and not LEGAL.on_open(g, input, print, args):   # legal: AI notice; re-acceptance after a document changed
        return 2
    first = g.store.recent_scenes(1)[0]
    if (first.get("meta") or {}).get("kind") == "seed": print(SAFE.opening_notice() + "\n")    # phase 49, once
    if not args.new:                                       # phase 50: a reopened campaign says where things stand first
        recap = SC.previously(g)
        for note in recap:
            print(note)
        if recap:
            print()
    relay = RL.Session(provider) if args.relay else None
    if relay:
        print(RELAY_START + RL.GUIDE + RELAY_END)
    print(PRES.opening_card(g) if (first.get("meta") or {}).get("kind") == "seed" else PRES.scene_text(g.store, first))
    ai_reader = not args.offline and args.ai_reader is not False
    last_scene = ""
    while True:
        try:
            text = input("\n> ")
        except EOFError:
            break
        if text.strip() in ("/quit", "/exit"):
            break
        if (page := LEGAL.command(text)) is not None:      # /terms /privacy /rules /ai /legal: shown here, never a turn
            print("\n" + page)
            continue
        shown = []

        def echo(action, speech):                     # the player's own action appears at once (phase 25)
            if action:
                print("\n" + action, flush=True)
                shown.append(action)
        r = g.play(text, on_echo=echo)
        if ai_reader and RL.rephrasable(r.kind, r.text):  # the game could not tell: the AI reads the line, not the player
            line = None
            try:
                resp = llm.call(provider, RL.rephrase_request(text, r.text, last_scene, "claude-haiku-5-5"))
                g.bill_side_call(resp, "rephrase")        # paid even when no line comes of it (ASK, unusable)
                line = RL.clean_rephrase(resp.text, text)
            except llm.ProviderError:
                pass
            if line:
                print(f"\n(read as: {line})", flush=True)
                shown.clear()
                r = g.play(line, on_echo=echo)
        body = r.text[len(shown[0]):].lstrip() if shown and r.text.startswith(shown[0]) else r.text
        last_scene = body if r.kind == "turn" else last_scene
        print("\n" + body)
        if not save():
            return 1
        if relay:
            print(RELAY_TURN + relay.packet(r.text, r.kind) + RELAY_END)
        if not args.offline and g.config.get("texture_packs", True):
            try:                                       # colour for the town, made after the scene is shown (phase 40)
                TEX.prepare(g)
            except Exception:                          # noqa: BLE001 - optional colour must never end the session
                pass
    return 0 if save() else 1                              # texture written after the last turn's save goes up too


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
