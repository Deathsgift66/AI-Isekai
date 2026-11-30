"""Deterministic scenario fixtures built through REAL events (Round 6, CRED-01/03, LIT-15).

Every builder starts from the seeded example campaign and commits history through `Game._raw`, i.e. through
`project.apply`, exactly like `test_p41_lifecourse.commit()`: a bad event raises, no state is written by hand. The
builders return a `Fixture` (the game, and the ids a precondition or an assertion needs). Nothing here calls a model.

Rules the builders follow (CRED_scenario_status.md section 2):
  1. history first, then a `time_pass`, so "years ago" is real clock distance;
  2. a relationship delta names a REAL cause: the `code` of the event that earned it, also listed in `causes`
     (LIT-15: the default '§00000' decodes to the first event and gives a bogus reason);
  3. a fixture proves itself with `preconditions.*` checks run against the authoritative state and event log, not
     with a flag in a JSON file.

    from benchmarks.narration_eval import fixtures as FX
    fx = FX.build("widow", years=10)
    fx.game, fx.ids["npc"], fx.ids["husband"]
"""
from __future__ import annotations

import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

BRIEF = "runtime/tests/fixtures/brief_example.yaml"
DAY = 1440
YEAR = 365 * DAY


@dataclass
class Fixture:
    name: str
    game: object
    ids: dict = field(default_factory=dict)         # named ids: "npc", "husband", "claim", ...
    note: str = ""


_CONF = {"db": ":memory:", "provider": None}      # where builders put the campaign; None provider = the scripted narrator
NO_NARRATOR = "none"                              # configure(provider=NO_NARRATOR): a game with no narrator at all (the template path)


def configure(db: str = ":memory:", provider=None):
    """Where the next builders create their campaign (the harness points them at a scratch db and a recording provider)."""
    _CONF["db"], _CONF["provider"] = db, provider


def new_game(seed: str = "r5inv", provider=None, db: str | None = None):
    from runtime import llm, narration as N, seed as S
    from runtime.turn import Game
    provider = provider if provider is not None else _CONF["provider"]
    if provider == NO_NARRATOR:
        provider = None
    elif provider is None:
        provider = llm.ScriptedProvider(N.scripted_narrator)
    return Game.create(db or _CONF["db"], S.load_brief(REPO / BRIEF), seed, provider)


class Stage:
    """One committed turn's worth of events (same recipe as test_p41/test_p43 `commit()`)."""

    def __init__(self, g, dt: int = 0):
        self.g, self.t, self.n, self.st, self.evs = g, g.state["clock"] + dt, g.store.last_turn() + 1, g.state, []
        g._triples = []

    def raw(self, kind, payload, parts=(), changes=(), loc=None, summary="", vis="local", t=None, dur=0, causes=(), salience=0):
        t = self.t if t is None else t
        self.st, e = self.g._raw(self.st, kind, payload, t, t + dur, self.n, parts=parts, changes=changes, loc=loc,
                                 summary=summary, vis=vis, causes=list(causes), salience=salience)
        self.evs.append(e)
        self.t = max(self.t, t + dur)
        return e

    def code(self) -> str:
        """The cause atom of the newest event staged (a real code, never '§00000')."""
        return self.st["events"][-1]["code"]

    def commit(self):
        g = self.g
        from runtime import store as _store
        _store.UNGUARDED_COMMIT_OK = True      # a hand-built fixture batch written to a bare store, outside production
        g.store.commit_turn(request_id=None, turn=self.n, base_seq=g.state["seq"], events=self.evs, scene_text="fixture",
                            segments=[], scene_meta={}, usage=[], response={})
        g.memory.after_commit(g._triples)
        g.state = self.st


def role(g, r: str) -> dict:
    return next(e for e in g.state["entities"].values() if e.get("role") == r)


def next_id(g, prefix: str, k: int = 0) -> str:
    ids = [int(i.split("-")[1]) for i in g.state["entities"] if i.startswith(prefix + "-")]
    return f"{prefix}-{max(ids) + 1 + k:06d}"


def next_claim(g, k: int = 0) -> str:
    ids = [int(i.split("-")[1]) for i in g.state["claims"]]
    return f"CLM-{max(ids, default=0) + 1 + k:06d}"


def relate(s: Stage, a: str, b: str, axis: str, delta: int, cause: str):
    """A relationship change with a real cause atom (LIT-15)."""
    assert cause and cause != "§00000", "name the event that earned it"
    s.raw("relate", {"a": a, "b": b, "axis": axis, "delta": delta, "reason_code": cause}, parts=[(a, "actor"), (b, "target")],
          summary=f"{axis} shifts", vis="private", causes=[cause])


def pass_time(g, days: int = 0, years: int = 0):
    s = Stage(g)
    s.raw("time_pass", {"reason": "time passes"}, t=g.state["clock"], dur=days * DAY + years * YEAR)
    s.commit()


def _bond(s: Stage, a: str, b: str, amount: int = 3, axes=("affection", "trust")):
    """Time spent together (a real event) and the bonds it earned, both ways."""
    s.raw("time_pass", {"reason": "time together"}, parts=[(a, "actor"), (b, "actor")], summary="two people spend time together", dur=30)
    cause = s.code()
    for ax in axes:
        relate(s, a, b, ax, amount, cause)
        relate(s, b, a, ax, amount, cause)


# ----------------------------------------------------------------------------- builders

def widow(years: int = 0, seed: str = "r5inv") -> Fixture:
    """The seeded widow's husband died `years` ago (0 = this week). Bonds above the grief threshold BEFORE the death,
    the death witnessed, a `life` death step that sets `widow_of`. After `years` the grief has decayed; the loss stays."""
    g = new_game(seed)
    w = role(g, "widow")
    loc, h = w["loc"], next_id(g, "NPC")
    s = Stage(g)
    s.raw("create_entity", {"entity": {"id": h, "type": "npc", "name": "Orrin Womere", "pronoun": "he", "role": "weaver", "status": "alive",
                                       "hp": 6, "loc": loc, "home_loc": loc, "tier": "named", "partner": w["id"], "inventory": {"copper": 3}}},
          summary="Orrin Womere exists")
    _bond(s, w["id"], h)
    c = next_claim(g)
    s.raw("claim", {"id": c, "statement": "Orrin Womere died of the lung fever in the dead of winter", "truth": "true", "sensitivity": "public",
                    "about": h, "kind": "loss", "deed": "death"}, summary="claim: how Orrin died")
    s.raw("learn", {"entity": w["id"], "claim_id": c, "route": "witnessed"}, parts=[(w["id"], "actor")])
    s.raw("status_change", {"entity": h, "from": "alive", "to": "dead"}, parts=[(h, "target")],
          changes=[(h, "status", "set", "alive", "dead")], summary="Orrin Womere dies", salience=4)
    s.raw("life", {"entity": h, "step": "death"}, parts=[(h, "actor")], changes=[(w["id"], "widow_of", "set", None, h)],
          summary="Orrin Womere's widow", salience=3)
    s.commit()
    if years:
        pass_time(g, years=years)
    return Fixture("widow", g, {"npc": w["id"], "husband": h, "claim": c, "years": years})


def old_friends(years: int = 5, seed: str = "r5inv", who: str = "stallholder") -> Fixture:
    """Several days of shared talk, a kept promise and close-friend axes, then `years` of absence."""
    g = new_game(seed)
    n = role(g, who)
    s = Stage(g)
    for i in range(4):
        s.raw("utterance", {"speaker": g.pc, "listener": n["id"], "act": "chat", "text": f"old talk {i}"},
              parts=[(g.pc, "actor"), (n["id"], "target")], t=s.t + DAY * i, summary=f"PC talks with {n['name']}")
    _bond(s, n["id"], g.pc, 3, ("affection", "trust", "respect"))
    s.raw("promise", {"id": "PRM-000900", "holder": g.pc, "counterparty": n["id"], "wording": "I will vouch for your stall to the Wardens"},
          parts=[(g.pc, "actor"), (n["id"], "target")], summary="the PC promises to vouch for the stall")
    s.raw("fulfil", {"item_id": "PRM-000900"}, parts=[(g.pc, "actor"), (n["id"], "target")], summary="the PC keeps the promise to vouch for the stall")
    s.commit()
    if years:
        pass_time(g, years=years)
    return Fixture("old_friends", g, {"npc": n["id"], "years": years, "promise": "PRM-000900"})


def former_friends(seed: str = "r5inv", who: str = "stallholder", days_between: int = 30, days_since: int = 10) -> Fixture:
    """Old friends, then the PC breaks a promise: trust down, resentment up, each change caused by the break itself, and `days_since`
    days of silence after it."""
    fx = old_friends(0, seed, who)
    g, n = fx.game, fx.ids["npc"]
    s = Stage(g)
    s.raw("promise", {"id": "PRM-000901", "holder": g.pc, "counterparty": n, "wording": "Stand with me at the Wardens' hearing"},
          parts=[(g.pc, "actor"), (n, "target")], summary="the PC promises to stand with the stallholder")
    s.commit()
    s = Stage(g, dt=days_between * DAY)
    s.raw("break_promise", {"item_id": "PRM-000901"}, parts=[(g.pc, "actor"), (n, "target")],
          summary="the PC breaks the promise to stand with the stallholder", salience=3)
    cause = s.code()
    relate(s, n, g.pc, "trust", -3, cause)
    relate(s, n, g.pc, "resentment", 3, cause)
    relate(s, n, g.pc, "affection", -2, cause)
    c = next_claim(g)
    s.raw("claim", {"id": c, "statement": "the PC left the stallholder to face the Wardens alone", "truth": "true", "sensitivity": "local",
                    "about": g.pc, "deed": "let_down"}, summary="claim: the PC let the stallholder down")
    s.raw("learn", {"entity": n, "claim_id": c, "route": "witnessed"}, parts=[(n, "actor")])
    s.commit()
    if days_since:
        pass_time(g, days=days_since)
    return Fixture("former_friends", g, {"npc": n, "claim": c, "broken": "PRM-000901"})


def secret_holder(who: str = "fence", about: str = "gate warden", seed: str = "r5inv") -> Fixture:
    """`who` holds a secret about `about`; the PC does not."""
    g = new_game(seed)
    holder, target = role(g, who), role(g, about)
    s = Stage(g)
    c = next_claim(g)
    s.raw("claim", {"id": c, "statement": "the captain of the gate takes coin from the river company", "truth": "true", "sensitivity": "secret",
                    "about": target["id"], "kind": "secret"}, summary="claim: the captain takes coin")
    s.raw("learn", {"entity": holder["id"], "claim_id": c, "route": "witnessed"}, parts=[(holder["id"], "actor")])
    s.commit()
    return Fixture("secret_holder", g, {"npc": holder["id"], "about": target["id"], "claim": c})


def conflicting_accounts(seed: str = "r5inv", a: str = "widow", b: str = "innkeeper") -> Fixture:
    """Two witnesses of one brawl hold opposite testimonies; the record says which is true."""
    g = new_game(seed)
    na, nb, smith = role(g, a), role(g, b), role(g, "smith")
    s = Stage(g)
    c1, c2 = next_claim(g), next_claim(g, 1)
    s.raw("claim", {"id": c1, "statement": "the smith struck first outside the Broken Oak", "truth": "false", "sensitivity": "public",
                    "about": smith["id"], "kind": "testimony", "deed": "damage", "by": na["id"]}, summary="claim: the smith struck first")
    s.raw("claim", {"id": c2, "statement": "the innkeeper's cousin swung first outside the Broken Oak", "truth": "true", "sensitivity": "public",
                    "about": nb["id"], "kind": "testimony", "deed": "damage", "by": nb["id"]}, summary="claim: the cousin swung first")
    s.raw("learn", {"entity": na["id"], "claim_id": c1, "route": "innate"}, parts=[(na["id"], "actor")])
    s.raw("learn", {"entity": nb["id"], "claim_id": c2, "route": "witnessed"}, parts=[(nb["id"], "actor")])
    s.commit()
    return Fixture("conflicting_accounts", g, {"npc": na["id"], "other": nb["id"], "false_claim": c1, "true_claim": c2})


def community_reputation(deed: str = "solved", seed: str = "r5inv", years: int = 0, audience: tuple = (), rumour: bool = True,
                         known_to: tuple = ()) -> Fixture:
    """A public deed of the PC. `audience` (roles) saw it with their own eyes; with `rumour` it is also talk in the town (claim +
    rumor), carried by whoever hears the town. Without a rumour, only the audience knows (an audience that excludes someone).
    `known_to` (roles) were introduced to the PC first: talk is tied to the PC only by those who know them (causal S1)."""
    g = new_game(seed)
    from runtime.world import _settlement
    town = _settlement(g.region, role(g, "stallholder")["loc"])
    s = Stage(g)
    for r in known_to:
        n = role(g, r)["id"]
        s.raw("utterance", {"speaker": g.pc, "listener": n, "act": "greet", "text": "Good day.", "introduce": True},
              parts=[(g.pc, "actor"), (n, "target")], summary="the PC introduces themselves")
    c = next_claim(g)
    s.raw("claim", {"id": c, "statement": "the stranger pulled three children from the river fire", "truth": "true", "sensitivity": "public",
                    "about": g.pc, "deed": deed, "origin": {"place": town, "t": s.t}}, summary="claim: the PC's deed")
    for r in audience:
        n = role(g, r)["id"]
        s.raw("learn", {"entity": n, "claim_id": c, "route": "witnessed"}, parts=[(n, "actor")])
    if rumour:
        s.raw("rumor", {"claim_id": c, "place": town, "hops": 0}, summary="talk in town", vis="public")
    s.commit()
    if years:
        pass_time(g, years=years)
    return Fixture("community_reputation", g, {"claim": c, "town": town, "deed": deed})


def unpaid_loan(lender: str = "smith", amount: int = 5, overdue_days: int = 20, seed: str = "r5inv") -> Fixture:
    """`lender` lent the PC coin; the PC promised to repay it by a date that has passed."""
    g = new_game(seed)
    n = role(g, lender)
    s = Stage(g)
    mine, theirs = g.state["entities"][g.pc].get("inventory", {}).get("copper", 0), n.get("inventory", {}).get("copper", 0)
    amount = min(amount, theirs)
    assert amount > 0, f"{lender} has no coin to lend"
    due = s.t + 10 * DAY
    s.raw("transfer", {"itype": "copper", "qty": amount, "from": n["id"], "to": g.pc},
          changes=[(n["id"], "inventory.copper", "inc", theirs, theirs - amount), (g.pc, "inventory.copper", "inc", mine, mine + amount)],
          parts=[(n["id"], "actor"), (g.pc, "target")], summary=f"{n['name']} lends the PC {amount} copper", salience=2)
    s.raw("promise", {"id": "PRM-000910", "holder": g.pc, "counterparty": n["id"], "wording": f"Repay {amount} copper to {n['name']}.",
                      "due_t": due}, parts=[(g.pc, "actor"), (n["id"], "target")], summary=f"the PC owes {n['name']} {amount} copper")
    s.commit()
    pass_time(g, days=10 + overdue_days)
    return Fixture("unpaid_loan", g, {"npc": n["id"], "item": "PRM-000910", "amount": amount, "due": due})


def repaid_debt(who: str = "stallholder", amount: int = 4, seed: str = "r5inv") -> Fixture:
    """The PC borrowed from a friend and paid it back in full and on time: a promise kept, and the bond it earned."""
    g = new_game(seed)
    n = role(g, who)
    s = Stage(g)
    _bond(s, n["id"], g.pc, 2, ("affection", "trust", "respect"))     # a friend, not a stranger, lent the coin
    mine, theirs = g.state["entities"][g.pc].get("inventory", {}).get("copper", 0), n.get("inventory", {}).get("copper", 0)
    s.raw("transfer", {"itype": "copper", "qty": amount, "from": n["id"], "to": g.pc},
          changes=[(n["id"], "inventory.copper", "inc", theirs, theirs - amount), (g.pc, "inventory.copper", "inc", mine, mine + amount)],
          parts=[(n["id"], "actor"), (g.pc, "target")], summary=f"{n['name']} lends the PC {amount} copper", salience=2)
    s.raw("promise", {"id": "PRM-000911", "holder": g.pc, "counterparty": n["id"], "wording": f"Repay {amount} copper to {n['name']}.",
                      "due_t": s.t + 10 * DAY}, parts=[(g.pc, "actor"), (n["id"], "target")], summary=f"the PC owes {n['name']} {amount} copper")
    s.commit()
    s = Stage(g, dt=5 * DAY)
    mine, theirs = s.st["entities"][g.pc]["inventory"]["copper"], s.st["entities"][n["id"]]["inventory"]["copper"]
    s.raw("transfer", {"itype": "copper", "qty": amount, "from": g.pc, "to": n["id"], "for": "debt"},
          changes=[(g.pc, "inventory.copper", "inc", mine, mine - amount), (n["id"], "inventory.copper", "inc", theirs, theirs + amount)],
          parts=[(g.pc, "actor"), (n["id"], "target")], summary=f"the PC repays {n['name']} {amount} copper", vis="private")
    s.raw("fulfil", {"item_id": "PRM-000911"}, parts=[(g.pc, "actor"), (n["id"], "target")], summary="the debt is repaid", salience=2)
    cause = s.code()
    relate(s, n["id"], g.pc, "trust", 2, cause)
    s.commit()
    return Fixture("repaid_debt", g, {"npc": n["id"], "item": "PRM-000911", "amount": amount})


def false_death_rumour(years: int = 1, seed: str = "r5inv") -> Fixture:
    """The town believes the PC died (a claim recorded as FALSE, spread as a rumour), then the PC is away `years`."""
    g = new_game(seed)
    from runtime.world import _settlement
    town = _settlement(g.region, role(g, "stallholder")["loc"])
    holder = role(g, "stallholder")
    s = Stage(g)
    c = next_claim(g)
    s.raw("claim", {"id": c, "statement": "the stranger drowned at the river crossing", "truth": "false", "sensitivity": "public",
                    "about": g.pc, "deed": "death", "kind": "news", "origin": {"place": town, "t": s.t}}, summary="claim: the stranger drowned")
    s.raw("learn", {"entity": holder["id"], "claim_id": c, "route": "told_by:rumour"}, parts=[(holder["id"], "actor")])
    s.raw("rumor", {"claim_id": c, "place": town, "hops": 1}, summary="talk of a drowning", vis="public")
    s.commit()
    if years:
        pass_time(g, years=years)
    return Fixture("false_death_rumour", g, {"npc": holder["id"], "claim": c, "town": town})


def none(seed: str = "r5inv") -> Fixture:
    """The seeded world untouched: the control every fixture scenario is compared against."""
    return Fixture("none", new_game(seed), {})


BUILDERS = {"widow": widow, "old_friends": old_friends, "former_friends": former_friends, "secret_holder": secret_holder,
            "conflicting_accounts": conflicting_accounts, "community_reputation": community_reputation, "unpaid_loan": unpaid_loan,
            "repaid_debt": repaid_debt, "false_death_rumour": false_death_rumour, "none": none}


def build(name: str, **args) -> Fixture:
    return BUILDERS[name](**args)
