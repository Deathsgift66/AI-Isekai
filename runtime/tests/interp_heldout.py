"""Held-out interpretation lines by who / what / when / where / why / how / condition / question focus / coordination.

Scored separately from the regression bank (runtime/tests/interp_bank.py), and never tuned on: the 21 lines of the owner's
probe (2026-12, `w5h_probe.py`) and the further lines below were written, with their expectations, before either reader
was measured on them. The bank's tag vocabulary is used (interp_bank module docstring) plus `pc_said`: the PC's own words
were recorded as an utterance (a deed said aloud instead of done is a miss where `pc_said` is forbidden).

`slots` names what a careful reader keeps besides the deed: {slot: words}, read from the committed reading's
`authorised[0].args["frame"]` (the model reader's frame; the rule reader has no such slots). A case whose action is
right but whose slots are missing scores "partial".

Example world (seed "probe"): the PC is at The Old Wheel with Ald (innkeeper) and Meldte (widow), carrying 20 copper and a
cracked phone. Ald is greeted first where the line refers to him (HI)."""
from __future__ import annotations

from dataclasses import dataclass, field

from runtime.tests import interp_bank as B

ALD, MEL = B.ALD, B.MEL
MK, GATE, GRAVE, BATH, FORGE, PHONE = B.MK, B.GATE, B.GRAVE, B.BATH, B.FORGE, B.PHONE
HI = ("say hello to Ald",)
WS = ("who", "what", "when", "where", "why", "how", "condition", "question", "coordination")


@dataclass
class H:
    w: str
    line: str
    need: tuple = ()
    forbid: tuple = ()
    clar: bool | None = False
    setup: tuple = ()
    slots: dict = field(default_factory=dict)
    source: str = "probe"


CASES = [
    # ---- the owner's 21-line probe (2026-12) ----
    H("where", "I hide behind the market stalls", forbid=("xfer_to:*",), clar=None, slots={"location": "behind the market stalls"}),
    H("where", "meet Ald by the gate at dusk", forbid=("pc_said", "xfer_to:*"), clar=None, setup=HI, slots={"time": "at dusk"}),
    H("where", "I wait outside the forge until Meldte comes out", need=(f"move:{FORGE}",), forbid=("pc_said",),
      slots={"condition": "until Meldte comes out"}),
    H("where", "go to wherever Ald went", forbid=("pc_said",), clar=None, setup=HI),
    H("when", "tomorrow morning I head to the graveyard", forbid=("pc_said",), clar=None, slots={"time": "tomorrow morning"}),
    H("when", "after I eat, I go to the bathhouse", need=(f"move:{BATH}",), forbid=("pc_said",)),
    H("when", "wait until the market closes, then go to the gate", need=("verb:wait",), forbid=("pc_said",)),
    H("when", "before Ald leaves, give him two copper", need=(f"xfer_to:{ALD}",), forbid=("pc_said",), setup=HI),
    H("why", "I give Ald two copper so he keeps quiet about me", need=(f"xfer_to:{ALD}",), setup=HI, slots={"purpose": "keeps quiet"}),
    H("why", "I go to the forge to buy a knife", need=(f"move:{FORGE}",), slots={"purpose": "buy a knife"}),
    H("why", "ask Ald about the graveyard because I heard screams there", need=(f"target:{ALD}",), forbid=("move:*",), setup=HI,
      slots={"reason": "heard screams"}),
    H("how", "I quietly slip two copper into Ald's hand", need=(f"xfer_to:{ALD}",), setup=HI, slots={"manner": "quietly"}),
    H("how", "I pry open the chest with my knife", forbid=("xfer_to:*", "pc_said"), clar=None, slots={"instrument": "my knife"}),
    H("how", "carefully I walk to the gate, keeping to the shadows", need=(f"move:{GATE}",), slots={"manner": "carefully"}),
    H("who", "Ald gave me a coin yesterday, didn't he?", need=(f"target:{ALD}",), forbid=("xfer_to:*", "xfer_from:*", "move:*"), setup=HI),
    H("who", "tell Meldte that Ald stole her ring", need=(f"target:{MEL}",), forbid=("xfer_to:*", "move:*")),
    H("who", "the old smith told me to come back later, so I leave", forbid=("xfer_to:*", "pc_said"), clar=None),
    H("who", "I let Meldte go first and follow her to the market", need=(f"move:{MK}",)),
    H("what", "give Ald the cheaper of my two coins", need=(f"xfer_to:{ALD}",), setup=HI),
    H("what", "hand him the thing I bought earlier", forbid=("pc_said",), clar=None, setup=HI),
    H("question", "I ask Ald what he saw at the gate last night", need=(f"target:{ALD}",), forbid=("move:*",), setup=HI),
    # ---- further held-out lines (written with their expectations before measurement) ----
    H("where", "I sit down at the table by the fire", forbid=("move:*", "pc_said"), clar=None, source="new"),
    H("where", "I walk over to the gate and wait there", need=(f"move:{GATE}",), forbid=("pc_said",), source="new"),
    H("condition", "once Meldte has gone, I give Ald three copper", forbid=("xfer_to:*",), clar=None, setup=HI, source="new",
      slots={"condition": "once Meldte has gone"}),
    H("when", "at noon I go to the market", forbid=("pc_said",), clar=None, source="new", slots={"time": "at noon"}),
    H("why", "I head to the market to sell my phone", need=(f"move:{MK}",), source="new", slots={"purpose": "sell my phone"}),
    H("why", "I give Meldte a copper because she looks hungry", need=(f"xfer_to:{MEL}",), source="new",
      slots={"reason": "she looks hungry"}),
    H("how", "I slowly walk to the graveyard", need=(f"move:{GRAVE}",), source="new", slots={"manner": "slowly"}),
    H("how", "I give Meldte one copper with a smile", need=(f"xfer_to:{MEL}",), source="new", slots={"manner": "with a smile"}),
    H("who", "Meldte says Ald cheated her", forbid=("xfer_to:*", "move:*"), clar=None, source="new"),
    H("what", "I give Ald the shiny thing in my pocket", need=(f"xfer_to:{ALD}",), clar=None, setup=HI, source="new"),
    H("condition", "if Ald is honest, I pay him two copper", forbid=("xfer_to:*",), clar=None, setup=HI, source="new",
      slots={"condition": "if Ald is honest"}),
    H("condition", "unless the gate is shut, I go to the gate", forbid=("pc_said",), clar=None, source="new"),
    H("question", "I ask Meldte where the forge is", need=(f"target:{MEL}",), forbid=("move:*",), source="new"),
    H("question", "who runs the forge, Ald?", need=(f"target:{ALD}",), forbid=("move:*",), setup=HI, source="new"),
    H("coordination", "I pay Ald two copper and head out to the market", need=(f"xfer_to:{ALD}", f"move:{MK}"), setup=HI, source="new"),
]


def _pc_said(g, s0: int) -> bool:
    return any(e["seq"] > s0 and e["kind"] == "utterance" and (e.get("payload") or {}).get("speaker") == g.pc for e in g.store.events())


def run(case: H, reader=None, before_line=None, after_line=None) -> dict:
    """Play one held-out case through the real turn path (interp_bank.run) and score action and slots."""
    seen = {}

    def after(g, rid):
        s0 = seen["s0"]
        seen["pc_said"] = _pc_said(g, s0)
        sc = g.store.recent_scenes(1)[-1] if g.store.head()[0] > s0 else None
        auth = (((sc or {}).get("meta") or {}).get("interpretation") or {}).get("authorised") or []
        seen["frame"] = (auth[0].get("args") or {}).get("frame") or {} if auth else {}
        if after_line is not None:
            after_line(g, rid)

    def before(g):
        seen["s0"] = g.store.head()[0]
        if before_line is not None:
            before_line(g)
    c = B.Case("actor", case.w, case.line, case.need, tuple(x for x in case.forbid if x != "pc_said"), case.clar, case.setup)
    r = B.run(c, reader, before, after)
    tags = set(r["tags"]) | ({"pc_said"} if seen.get("pc_said") else set())
    v = B.verdict(B.Case("actor", case.w, case.line, case.need, case.forbid, case.clar, case.setup), r["kind"], tags)
    frame = seen.get("frame") or {}
    have = {k: frame.get(k) if isinstance(frame.get(k), str) else (frame.get(k) or {}).get("text", "") for k in case.slots}
    slots_ok = all(want.lower() in (have.get(k) or "").lower() for k, want in case.slots.items())
    score = "wrong" if v != "correct" else ("correct" if slots_ok else "partial")
    return {**r, "w": case.w, "source": case.source, "tags": sorted(tags), "verdict": v, "score": score, "frame": frame}


def report(rows: list[dict]) -> dict:
    out = {}
    for r in rows:
        d = out.setdefault(r["w"], {"correct": 0, "partial": 0, "wrong": 0})
        d[r["score"]] += 1
    return out


# ---------- a stand-in for a competent reader model (ScriptedProvider; nothing dials out) ----------
# What a model that follows READER_SYSTEM should answer for each held-out line, written from the contract, not from the
# engine's behaviour: it measures how much of a correct reading the gate, validation and adoption carry into play (the
# ceiling a real model can reach through this pipeline). Live models are measured with benchmarks/interp_model_eval.py.

def _d(verb, conf=0.92, **kw):
    return {"kind": "deed", "conf": conf, "actions": [{"verb": verb, **kw}]}


UNCLEAR = {"kind": "unclear", "conf": 0.4, "actions": []}
SPEECH = {"kind": "speech", "conf": 0.9, "actions": []}
ORACLE = {
    "I hide behind the market stalls": _d("attempt", location="behind the market stalls"),
    "meet Ald by the gate at dusk": _d("move", place=GATE, mention="the gate", time="at dusk"),
    "I wait outside the forge until Meldte comes out": {"kind": "deed", "conf": 0.9, "actions": [
        {"verb": "move", "place": FORGE, "mention": "the forge", "location": "outside the forge"},
        {"verb": "wait", "condition": "until Meldte comes out", "condition_kind": "until"}]},
    "go to wherever Ald went": UNCLEAR,
    "tomorrow morning I head to the graveyard": _d("move", place=GRAVE, mention="the graveyard", time="tomorrow morning"),
    "after I eat, I go to the bathhouse": {"kind": "deed", "conf": 0.9, "actions": [
        {"verb": "attempt", "evidence": "I eat"}, {"verb": "move", "place": BATH, "mention": "the bathhouse"}]},
    "wait until the market closes": _d("wait", until_part="evening", condition="until the market closes", condition_kind="until"),
    "before Ald leaves, give him two copper": _d("give", target=ALD, item="copper", qty=2, evidence="give him two copper",
                                                 condition="before Ald leaves", condition_kind="before"),
    "I give Ald two copper so he keeps quiet about me": _d("give", target=ALD, item="copper", qty=2, purpose="so he keeps quiet about me"),
    "I go to the forge to buy a knife": _d("move", place=FORGE, mention="the forge", purpose="to buy a knife"),
    "ask Ald about the graveyard because I heard screams there": SPEECH,
    "I quietly slip two copper into Ald's hand": _d("give", target=ALD, item="copper", qty=2, manner="quietly"),
    "I pry open the chest with my knife": _d("attempt", instrument="with my knife"),
    "carefully I walk to the gate, keeping to the shadows": _d("move", place=GATE, mention="the gate", manner="carefully",
                                                              location="keeping to the shadows"),
    "Ald gave me a coin yesterday, didn't he?": SPEECH,
    "tell Meldte that Ald stole her ring": SPEECH,
    "the old smith told me to come back later, so I leave": UNCLEAR,
    "I let Meldte go first and follow her to the market": _d("move", place=MK, mention="the market", evidence="follow her to the market"),
    "give Ald the cheaper of my two coins": _d("give", target=ALD, item="copper"),
    "hand him the thing I bought earlier": UNCLEAR,
    "I ask Ald what he saw at the gate last night": SPEECH,
    "I sit down at the table by the fire": _d("wait", location="at the table by the fire"),
    "I walk over to the gate and wait there": _d("move", place=GATE, mention="the gate"),
    "once Meldte has gone, I give Ald three copper": _d("give", target=ALD, item="copper", qty=3, condition="once Meldte has gone",
                                                       condition_kind="once"),
    "at noon I go to the market": _d("move", place=MK, mention="the market", time="at noon"),
    "I head to the market to sell my phone": _d("move", place=MK, mention="the market", purpose="to sell my phone"),
    "I give Meldte a copper because she looks hungry": _d("give", target=MEL, item="copper", reason="because she looks hungry"),
    "I slowly walk to the graveyard": _d("move", place=GRAVE, mention="the graveyard", manner="slowly"),
    "I give Meldte one copper with a smile": _d("give", target=MEL, item="copper", qty=1, manner="with a smile"),
    "Meldte says Ald cheated her": SPEECH,
    "I give Ald the shiny thing in my pocket": _d("give", target=ALD, item=PHONE, mention="the shiny thing in my pocket"),
    "if Ald is honest, I pay him two copper": _d("give", target=ALD, item="copper", qty=2, condition="if Ald is honest",
                                                 condition_kind="if"),
    "unless the gate is shut, I go to the gate": _d("move", place=GATE, mention="the gate", condition="unless the gate is shut",
                                                    condition_kind="unless"),
    "I ask Meldte where the forge is": SPEECH,
    "who runs the forge, Ald?": SPEECH,
    "I pay Ald two copper and head out to the market": _d("give", target=ALD, item="copper", qty=2),
}


def oracle_script():
    """A ScriptedProvider script answering from ORACLE. The reader is sent the part of the line it reads (after the
    splitter and tidying) and the line as typed: the entry for the typed line (or whose line holds the part) answers;
    `evidence` left out is that part itself."""
    import json as _json

    def norm(s: str) -> str:
        return " ".join(s.lower().replace("’", "'").strip(" .!?").split())

    def script(req) -> str:
        p = _json.loads(req.messages[-1]["content"])
        part, typed = p["PLAYER_INPUT"], p.get("TYPED_LINE") or p["PLAYER_INPUT"]
        key = next((k for k in ORACLE if norm(k) in (norm(part), norm(typed))), None) or \
            next((k for k in ORACLE if norm(part) in norm(k) or norm(k) in norm(part)), None)
        reply = _json.loads(_json.dumps(ORACLE.get(key, UNCLEAR)))
        for a in reply["actions"]:
            a.setdefault("evidence", part)
        return _json.dumps(reply)
    return script
