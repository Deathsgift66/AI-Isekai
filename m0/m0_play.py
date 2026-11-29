"""M0 fun test (Implementation Spec ticket 0.1).

You play and referee: type what Ren attempts, then the outcome you decide as referee.
The Narrator writes the scene. Nothing here touches canon; it exists to find out what is fun.

    export ANTHROPIC_API_KEY=...
    python3 m0/m0_play.py [--world m0/world.yaml] [--model MODEL] [--dry-run]

At the prompt: an empty outcome lets the Narrator pick a plausible result.
Commands: /note <text> (saved to the session notes), /quit.
Sessions are written to m0/sessions/<timestamp>.jsonl (gitignored).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
END = "<|end_scene|>"
HISTORY_TURNS = 8

NARRATOR = """You write what the player character perceives, in second person, present tense, and stop at the next real decision for the player. You may not write the player's speech, decisions, opinions or feelings; sensations are allowed. Write what the referee's outcome says happened and nothing that contradicts it; do not resolve things the outcome leaves open. NPCs act from their wants and knowledge below; they may refuse, lie, bargain or leave, and they reveal secrets only when the story has earned it. Full name once per scene, then pronouns when clear. Vary sentence length; avoid stock phrases. Aim for 120-220 words. End your output with the token <|end_scene|>."""


def load_world(path: Path) -> dict:
    return yaml.safe_load(path.read_text())


def system_blocks(world: dict) -> list[dict]:
    text = NARRATOR + "\n\n# World (referee's sheet; never quote it directly)\n" + yaml.safe_dump(world, sort_keys=False, allow_unicode=True)
    return [{"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}]


def turn_message(action: str, outcome: str) -> str:
    outcome = outcome or "(referee leaves it to you: choose the plausible result, small and fair)"
    return f"Player attempts: {action}\nReferee's outcome: {outcome}\nWrite the scene."


def build_messages(history: list[dict], action: str, outcome: str) -> list[dict]:
    msgs = []
    for h in history[-HISTORY_TURNS:]:
        msgs.append({"role": "user", "content": turn_message(h["action"], h["outcome"])})
        msgs.append({"role": "assistant", "content": h["prose"]})
    msgs.append({"role": "user", "content": turn_message(action, outcome)})
    return msgs


def narrate(client, model: str, world: dict, history: list[dict], action: str, outcome: str):
    resp = client.messages.create(model=model, max_tokens=600, system=system_blocks(world),
                                  messages=build_messages(history, action, outcome), stop_sequences=[END])
    prose = "".join(b.text for b in resp.content if b.type == "text").replace(END, "").strip()
    return prose, resp.usage.model_dump() if hasattr(resp.usage, "model_dump") else dict(resp.usage)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--world", type=Path, default=HERE / "world.yaml")
    ap.add_argument("--model", default=os.environ.get("ISEKAI_MODEL", "claude-sonnet-5-5"))
    ap.add_argument("--dry-run", action="store_true", help="print the request instead of calling the API")
    args = ap.parse_args(argv)

    world = load_world(args.world)
    client = None
    if not args.dry_run:
        import anthropic
        client = anthropic.Anthropic()
    sessions = HERE / "sessions"
    sessions.mkdir(exist_ok=True)
    log_path = sessions / f"{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.jsonl"
    history: list[dict] = []
    print(f"{world.get('title', 'Isekai')} — {world['start']['time']}. /quit to stop, /note to jot.\n")

    with log_path.open("a") as log:
        while True:
            try:
                action = input("\nyou> ").strip()
                if not action:
                    continue
                if action == "/quit":
                    break
                if action.startswith("/note"):
                    log.write(json.dumps({"note": action[5:].strip(), "turn": len(history)}) + "\n")
                    continue
                outcome = input("referee> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if args.dry_run:
                print(json.dumps({"system": system_blocks(world)[0]["text"][:200] + "...",
                                  "messages": build_messages(history, action, outcome)}, indent=1))
                prose, usage = f"[dry run: {action}]", {}
            else:
                try:
                    prose, usage = narrate(client, args.model, world, history, action, outcome)
                except Exception as e:  # keep the session alive; the turn is not recorded
                    print(f"[narrator call failed: {e}]", file=sys.stderr)
                    continue
                print("\n" + prose)
            turn = {"turn": len(history), "action": action, "outcome": outcome, "prose": prose, "usage": usage}
            history.append(turn)
            log.write(json.dumps(turn, ensure_ascii=False) + "\n")
            log.flush()
    print(f"\n{len(history)} turns saved to {log_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
