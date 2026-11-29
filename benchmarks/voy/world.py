"""Briefs, a driver and a seed finder for the VOY family. Own protagonists, genres and seeds; nothing from runtime/tests.

`Run` drives the real engine offline (the scripted provider) and keeps its own log of what the player typed per turn, which
the oracles compare against the event log. The engine is exercised through `Game.play` only.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

from runtime import llm, narration as N, security, turn

NOW = lambda: "2027-03-09T12:00:00Z"  # noqa: E731

BRIEFS = {
    "tidal": {
        "title": "Salt and Tallow", "tone": "dry, wry, rural noir", "genre": "debt drama on a tidal flat",
        "protagonist": {"name": "Marek", "pronoun": "he", "background": "A surveyor's clerk who missed the last coach."},
        "anchors": {"left_behind": "a brother, Jonas", "regret": "I sold the family clock", "want": "to be paid what I am owed"},
        "culture": "harrow", "inventory": {"copper": 60, "rope": 2, "torch": 1},
    },
    "mine": {
        "title": "Slate Under Snow", "tone": "plain, clipped, wintry", "genre": "company town under a slate quarry",
        "protagonist": {"name": "Ysolde", "pronoun": "she", "background": "A ledger-keeper sent to audit a quarry nobody will explain."},
        "anchors": {"left_behind": "a mentor, Professor Brandt", "regret": "I signed the first false audit", "want": "to find who is skimming the pay"},
        "culture": "dorn", "inventory": {"copper": 120, "silver": 3, "rope": 1, "torch": 2},
    },
    "rich": {
        "title": "The Long Ledger", "tone": "patient, bookish, slightly comic", "genre": "a clerk's slow campaign through a river town",
        "protagonist": {"name": "Odalys", "pronoun": "she", "background": "A notary's daughter with a purse far too heavy for her coat."},
        "anchors": {"left_behind": "a notary's office, Vance & Daughter", "regret": "I never read the last page of the will", "want": "to see every ledger in town"},
        "culture": "sahir", "inventory": {"copper": 4000, "silver": 5, "rope": 4, "torch": 3, "bread": 2},
    },
}


class Clock:
    """A wall clock that moves to the next calendar month every `per_month` plays, so a campaign longer than one month's
    turn allowance (rules/pricing.json) can be played offline, as a real subscriber would play it across months."""

    def __init__(self, per_month: int = 900):
        self.n, self.per = 0, per_month

    def __call__(self) -> str:
        k = self.n // self.per
        return f"{2027 + k // 12}-{k % 12 + 1:02d}-09T12:00:00Z"


def unlimit_rate() -> None:
    """For scripts outside pytest (conftest does this for tests): play faster than the per-minute guard allows."""
    security.SR["turns_per_minute"] = 10 ** 9


class Run:
    """One offline campaign. `narrator` is an object with `.respond(req)` and a `context` attribute (see narrators.py), or None
    for the engine's own scripted narrator."""

    def __init__(self, path, seed: str, brief: str = "tidal", narrator=None, now=NOW):
        self.narrator = narrator
        self.now = now
        self.path = str(path)
        fn = narrator.respond if narrator is not None else N.scripted_narrator
        self.g = turn.Game.create(self.path, BRIEFS[brief], seed, llm.ScriptedProvider(fn), now_fn=now)
        self.log: list[dict] = []            # {"turn", "text", "kind", "request_id"} per play call that committed a turn
        if narrator is not None:
            narrator.bind(self)

    @property
    def pc(self) -> str:
        return self.g.pc

    def say(self, text: str, request_id: str | None = None):
        if self.narrator is not None:
            self.narrator.context = {"player_text": text, "pc": self.g.pc}
        r = self.g.play(text, request_id)
        if isinstance(self.now, Clock):
            self.now.n += 1
        # not the result itself: nothing reads it, and a 10,000-turn soak kept every one alive (most of the memory it
        # measured beyond the campaign's own state, 2026-11-26)
        self.log.append({"turn": r.turn if r.kind == "turn" else None, "text": text, "kind": r.kind, "request_id": request_id})
        return r

    def present(self) -> list[tuple[str, str]]:
        """(id, role) of the living people in the PC's room, read from the canon state."""
        st = self.g.state
        here = st["entities"][self.g.pc]["loc"]
        return sorted((e["id"], e.get("role", "")) for e in st["entities"].values()
                      if e.get("type") == "npc" and e.get("loc") == here and e.get("status", "alive") == "alive")

    def role_here(self, role: str) -> str | None:
        return next((i for i, r in self.present() if r == role), None)

    def places(self) -> list[str]:
        st = self.g.state
        return sorted(e["name"] for e in st["entities"].values() if e.get("type") == "loc")

    def pc_inventory(self) -> dict:
        return dict(self.g.state["entities"][self.g.pc].get("inventory", {}))


def reopen(run: Run) -> None:
    """Close and reopen the campaign from disk (a full replay); the narrator and the log carry on."""
    fn = run.narrator.respond if run.narrator is not None else N.scripted_narrator
    run.g = turn.Game.open(run.path, llm.ScriptedProvider(fn), run.now)


def adaptive_talk(run: Run, lines, n: int) -> list:
    """`n` spoken lines (talk, lies, questions) addressed to whoever is in the room; an empty room costs a waiting turn.
    Returns the Line objects played, in order. A pure function of (lines seed, world)."""
    from .phrasing import Line
    out = []
    for _ in range(n):
        here = run.present()
        ln = Line("wait for an hour", "idle") if not here else lines.any_talk(lines.rng.choice(here)[1])
        run.say(ln.text)
        out.append(ln)
    return out


def replay(run: Run, played: list) -> None:
    for ln in played:
        run.say(ln.text)


def find_offer_seed(prefix: str, brief: str = "tidal", ask: str = 'ask the innkeeper "could you rent me a room for the night?"',
                    want: str = "decide:rent", limit: int = 80, skip: int = 0) -> str:
    """The first seed `prefix-i` whose innkeeper answers the room request with terms (an offer stands). Worlds differ by
    seed in who is inclined to rent; a test that needs a standing offer searches instead of hard-coding a seed. `skip` takes
    the (skip+1)-th match so a family of tests can use different worlds."""
    seen = 0
    for i in range(limit):
        seed = f"{prefix}-{i}"
        with tempfile.TemporaryDirectory() as d:
            run = Run(Path(d) / "c.db", seed, brief)
            if run.role_here("innkeeper") is None:
                continue
            run.say(ask)
            from . import oracle
            if any(o.get("offer_kind") == want for o in oracle.offers_shown(oracle.scenes(run.path).get(1))):
                if seen == skip:
                    return seed
                seen += 1
    raise AssertionError(f"no seed under {prefix!r} gives a standing {want} offer in {limit} tries")
