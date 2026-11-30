"""Seeded play generator for the R7-F2 property and longitudinal tests (stdlib random, fixed seeds, no new dependency).

`inputs(seed, n, talk_only)` returns `n` player lines drawn from templates with `random.Random(f"{seed}:r7f2")`, so a run is a pure
function of (seed, n). `talk_only` keeps to greetings, statements, questions, thanks and insults: lines that authorise nothing but speech.
"""
from __future__ import annotations

import random

from runtime import llm, narration as N, turn
from runtime.tests.test_p01_narration import BRIEF, NOW

ROLES = ["innkeeper", "stallholder", "smith", "gate warden", "widow", "sexton", "porter", "fence", "ferryman"]
PLACES = ["The Broken Oak", "Dackseaham Market", "Arn's Forge", "South Gate", "Dackseaham Graveyard", "Dackseaham Docks", "Dackseaham Alley"]
GREET = ["hello", "good morning", "good evening", "well met", "I am new here", "how are you?", "thank you", "that is kind", "I am sorry"]
ASK = ["what is the news?", "any rumours?", "how is business?", "what do you make?", "where is the market?", "do you remember me?",
       "who runs this place?", "what is the weather like?", "tell me about the town", "are you sure?"]
TALK = ["I want to tell you about my day", "I think the weather is turning", "you are very slow", "you are a fool", "I slept badly"]
OTHER = ["look around", "wait for an hour", "wait until evening", "wait until morning", "rest for a day", "give 1 copper to the {r}"]


def game(seed: str = "r7f2", path: str = ":memory:", provider=None):
    return turn.Game.create(path, BRIEF, seed, provider or llm.ScriptedProvider(N.scripted_narrator), now_fn=NOW)


def inputs(seed: str, n: int, talk_only: bool = False) -> list[str]:
    rng = random.Random(f"{seed}:r7f2")
    out = []
    for _ in range(n):
        r = rng.choice(ROLES)
        k = rng.random()
        if talk_only:
            out.append(rng.choice([f'say "{rng.choice(GREET)}" to the {r}', f'ask the {r} "{rng.choice(ASK)}"', f'say "{rng.choice(TALK)}" to the {r}',
                                   f"ask the {r} about the weather"]))
        elif k < 0.22:
            out.append(f"go to {rng.choice(PLACES)}")
        elif k < 0.55:
            out.append(f'say "{rng.choice(GREET)}" to the {r}')
        elif k < 0.75:
            out.append(f'ask the {r} "{rng.choice(ASK)}"')
        elif k < 0.82:
            out.append(f'say "{rng.choice(TALK)}" to the {r}')
        else:
            out.append(rng.choice(OTHER).format(r=r))
    return out


def present_roles(g) -> list[str]:
    st = g.state
    here = st["entities"][g.pc]["loc"]
    return sorted({e["role"] for e in st["entities"].values()
                   if e.get("type") == "npc" and e.get("loc") == here and e.get("status", "alive") == "alive" and e.get("role")})


def adaptive(g, seed: str, n: int, talk_only: bool = False, after=None, every: int = 0) -> list[str]:
    """Play `n` lines chosen from the world as it is (who is here), as a pure function of (seed, world): talk and trade with whoever is
    present, walk when the room is empty or now and then, let time pass. Returns the lines played."""
    rng = random.Random(f"{seed}:r7f2-adaptive")
    played = []
    for i in range(1, n + 1):
        here = present_roles(g)
        k = rng.random()
        if not here or (k < 0.12 and not talk_only):
            line = f"go to {rng.choice(PLACES)}"
        else:
            r = rng.choice(here)
            if talk_only:
                line = rng.choice([f'say "{rng.choice(GREET)}" to the {r}', f'ask the {r} "{rng.choice(ASK)}"', f'say "{rng.choice(TALK)}" to the {r}',
                                   f"ask the {r} about the weather"])
            elif k < 0.40:
                line = f'say "{rng.choice(GREET)}" to the {r}'
            elif k < 0.62:
                line = f'ask the {r} "{rng.choice(ASK)}"'
            elif k < 0.70:
                line = f'say "{rng.choice(TALK)}" to the {r}'
            elif k < 0.80:
                line = f"give 1 copper to the {r}"
            elif k < 0.84:
                line = f"buy bread"
            else:
                line = rng.choice(["look around", "wait for an hour", "wait until evening", "wait until morning", "rest for a day"])
        played.append(line)
        g.play(line)
        if after and every and i % every == 0:
            after(g, i)
    return played


def play(g, lines: list[str], after=None, every: int = 0):
    """Play `lines`; call `after(g, i)` after every `every`-th line (checkpoints). Returns the number of committed turns."""
    done = 0
    for i, line in enumerate(lines, 1):
        r = g.play(line)
        done += r.kind == "turn"
        if after and every and i % every == 0:
            after(g, i)
    return done
