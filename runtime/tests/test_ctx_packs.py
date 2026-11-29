"""The context-pack harness (owner direction 2026-11-22): for each kind of player input, a fact planted in canon through real
play must reach what the narrator is sent, and what the narrator must not know must not. The request is captured at the
provider (llm.ScriptedProvider), so this tests the words actually sent, not an intermediate structure. Findings it made are
fixed in the code and named on each test."""
import json

import pytest

from runtime import cost as COST, llm, narration as N, security as SEC, turn
from runtime.tests.test_p01_narration import BRIEF, NOW


@pytest.fixture(autouse=True)
def _no_limits(monkeypatch):
    monkeypatch.setattr(SEC, "rate_ok", lambda *a, **k: True)
    monkeypatch.setattr(COST, "admit", lambda *a, **k: None)
    monkeypatch.setattr(turn, "CONFIRM_RISKY_DEFAULT", False)


class Rec:
    """A game whose narrator requests are kept per turn (the provider sees exactly what a live model would)."""

    def __init__(self, seed="ctx"):
        self.reqs = []
        self.g = turn.Game.create(":memory:", BRIEF, seed, llm.ScriptedProvider(self._script), now_fn=NOW)

    def _script(self, req):
        self.reqs.append(req)
        return N.scripted_narrator(req)

    def play(self, line):
        self.reqs.clear()
        r = self.g.play(line)
        return r

    def sent(self, purpose="narration") -> str:
        """Everything the narrator was sent this turn: system blocks and messages, as one text."""
        out = []
        for q in self.reqs:
            if q.purpose == purpose:
                out += [getattr(b, "text", str(b)) for b in q.system] + [m["content"] for m in q.messages]
        return "\n".join(out)

    def contract(self) -> dict:
        u = next(m["content"] for q in reversed(self.reqs) if q.purpose == "narration" for m in q.messages)
        return json.loads(u[u.index("<contract>") + 10:u.index("</contract>")])


# ---------- finding 1: a time-skip bridge told earlier deeds as having happened during the skip ----------

@pytest.mark.parametrize("follow", ['"Good morning."', "talk to the drover"])
def test_a_skip_bridge_tells_only_what_happened_while_time_passed(follow):
    """Found by the harness: after 'give 2 copper' then 'wait 3 days', the next scene opened 'While time passed: You give 2
    copper to the stallholder' - the gift came before the wait. The skip bridge chose events by whole days."""
    r = Rec()
    r.play("go to the market")
    r.play("give 2 copper to the stallholder")
    r.play("wait 3 days")
    r.play(follow)
    sent = r.sent()
    assert "While time passed" in sent or "The days passed quietly" in sent       # control: the skip bridge was built
    assert "While time passed: You give 2 copper" not in sent, sent[-1500:]


# ---------- packs that hold today (each a fact planted through play, read back from the request) ----------

def test_arrival_names_who_is_present():
    r = Rec()
    r.play("go to the market")
    here = r.g.world().present()
    beats = " ".join(b["fact"] for b in r.contract()["beats"])
    assert here and all(f"the {p['role']}" in beats for p in here), beats


def test_a_gift_reaches_the_narrator_with_its_amount_and_recipient():
    r = Rec()
    r.play("go to the market")
    r.play("give 2 copper to the stallholder")
    beats = " ".join(b["fact"] for b in r.contract()["beats"])
    assert "2 copper" in beats and "stallholder" in beats


def test_days_later_the_recipient_remembers_the_gift_when_spoken_to():
    r = Rec()
    r.play("go to the market")
    r.play("give 2 copper to the stallholder")
    r.play("wait 3 days")
    r.play('"Do you remember what I gave you?"')
    plans = [b.get("speech", {}) for b in r.contract()["beats"]]
    assert any("2 copper" in " ".join(p.get("remembers") or []) or "2 copper" in p.get("say", "") for p in plans), plans


SESSION = ["look around", "go to the market", "talk to the stallholder", '"What news?"', "give 1 copper to the stallholder",
           "wait an hour", "go to the inn", "talk to the innkeeper", '"Who comes in here?"', "wait 2 days", "look around"]


def test_no_secret_and_no_unmet_name_is_ever_sent_to_the_narrator():
    """The firewall, swept over a varied session: a secret claim reaches the request only if the PC holds it, and a person's
    name only once the PC has met them."""
    r = Rec("ctx-sweep")
    g = r.g
    for line in SESSION:
        r.play(line)
        sent = r.sent()
        for cid, c in g.state["claims"].items():
            if c.get("sensitivity") == "secret" and not g.world().holds(g.pc, cid):
                assert c["statement"][:40] not in sent, (line, c["statement"])
        for e in g.state["entities"].values():
            if e.get("type") == "npc" and e["id"] not in g.met:
                assert e["name"] not in sent, (line, e["name"])


# ---------- the Pertinence Ledger, step 1: every request carries its own audit (runtime/pertinence.py) ----------

LONG = SESSION + ["go to the market", "I fight the stallholder", "look around", "I search the stalls", "wait 3 days",
                  '"Good morning."', "go to the inn", '"Do you have a room?"']


def test_every_narration_request_is_audited_and_nothing_leaks():
    r = Rec("ctx-ledger")
    audits = []
    for line in LONG:
        r.play(line)
        for q in r.reqs:
            if q.purpose == "narration":
                a = q.metadata.get("pertinence")
                assert a is not None, line                      # audited, every time
                audits.append((line, a))
                assert a["leaks"] == [], (line, a)
    assert audits, "control: the session reached the narrator"
    missing = [(line, a["missing"]) for line, a in audits if a["missing"]]
    assert missing == [], missing


def test_a_hurt_pc_acting_with_their_body_has_the_hurt_in_view():
    """The must side is exercised, not vacuous: a wound is required on a physical act, and it reaches the narrator."""
    r = Rec("ctx-w")
    r.play("go to the market")
    g = r.g
    g.state["entities"][g.pc]["hp"] = max(1, (g.state["entities"][g.pc].get("hp") or 10) - 4)
    r.play("I climb onto the stall roof")
    audits = [q.metadata["pertinence"] for q in r.reqs if q.purpose == "narration"]
    assert audits and audits[-1]["must"] >= 1 and audits[-1]["missing"] == [], audits
