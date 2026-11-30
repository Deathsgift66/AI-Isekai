"""Command-line play.

    python3 -m runtime.play --new runtime/tests/fixtures/brief_example.yaml --seed demo --db /tmp/camp.db --offline
    python3 -m runtime.play --db /tmp/camp.db            # resume; uses the live model API unless --offline

`--offline` uses the scripted narrator (no API key, no cost). Without it, ANTHROPIC_API_KEY or an
`ant auth login` profile must be available.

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

from . import character as CHAR, difficulty as DIFF, legal as LEGAL, llm, narration as N, presentation as PRES, safety as SAFE, seed as S, texture as TEX
from . import character as CHAR, llm, narration as N, presentation as PRES, scenecraft as SC, seed as S, texture as TEX
from .store import CompatibilityError
from .turn import Game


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


def main(argv=None):
    ap = argparse.ArgumentParser(description="Play a campaign.")
    ap.add_argument("--db", required=True)
    ap.add_argument("--new", help="brief YAML/JSON to seed a new campaign")
    ap.add_argument("--seed", default="0")
    ap.add_argument("--offline", action="store_true")
    ap.add_argument("--create", action="store_true", help="ask who you are before the first scene, even with piped input")
    ap.add_argument("--no-create", action="store_true", help="skip the opening questions; the brief's protagonist is used")
    ap.add_argument("--humans-only", action="store_true", help="the townsfolk are all human (the brief's `peoples: human`)")
    ap.add_argument("--difficulty", help="easy, moderate or realism (rules/difficulty.json); overrides the brief's")
    ap.add_argument("--hard", action="store_true", help="the same as --difficulty realism")
    ap.add_argument("--accept-terms", action="store_true", help="I have read and accept the Terms of Service and Privacy Policy "
                    "(docs/legal/) and confirm I am 18 or older")
    args = ap.parse_args(argv)
    if os.path.isdir(args.db):
        print(f"error: {args.db} is a directory, not a campaign file.", file=sys.stderr)
        return 2
    if not args.new and not os.path.exists(args.db):      # a typo must not create a blank campaign file and its index
        print(f"error: {args.db} does not exist. Use --new BRIEF to start a campaign there.", file=sys.stderr)
        return 2
    provider = llm.ScriptedProvider(N.scripted_narrator) if args.offline else llm.AnthropicProvider()
    try:
        if args.new:
            brief = S.load_brief(args.new)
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
    if not args.offline:                                   # the borderline harm check (runtime/harm_check.py): offline, its failure label
        g.harm_checker = provider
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
    print(PRES.opening_card(g) if (first.get("meta") or {}).get("kind") == "seed" else PRES.scene_text(g.store, first))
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
        body = r.text[len(shown[0]):].lstrip() if shown and r.text.startswith(shown[0]) else r.text
        print("\n" + body)
        if not args.offline and g.config.get("texture_packs", True):
            try:                                       # colour for the town, made after the scene is shown (phase 40)
                TEX.prepare(g)
            except Exception:                          # noqa: BLE001 - optional colour must never end the session
                pass


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
