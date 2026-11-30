"""Weakness composition through providers (Genesis G1; world_genesis_v1.2 §5.4, §8.2).

A provider PROPOSES a weakness: it may only pick primitive ids and enum values the catalogue supplies, set numbers inside
the declared bounds, and write the presentation text. Code allocates the id, computes the burden, fixes the class context,
and validates (`weakness.validate`). A failing proposal is regenerated once with the findings, then the deterministic
procedural composer is the fallback. Nothing a provider returns reaches canon unvalidated.

* `ProceduralComposer(seed)`: offline and test provider; a pure function of (seed, scope) through
  `random.Random(f"{seed}:weakness:{scope}")`; it always returns a valid composition.
* `ModelComposer(call=None)`: builds the request (catalogue, bounds, class context, findings) and parses the reply. With no
  configured call it raises `ProviderUnavailable` (the default until paid use is authorised). It makes no network call
  itself: `call` is a test stand-in now and an approved client later.

Kept apart from weakness.py on purpose: that module is replay code (hashed into rules_version); composers are not, so
improving a composer never invalidates a checkpoint.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from typing import Protocol

from . import disciplines as DSC
from . import weakness as WK


class ProviderUnavailable(RuntimeError):
    pass


@dataclass
class ComposeRequest:
    seed: str
    pc_id: str
    scope: str                       # what the weakness is composed for: a class id, or "character"
    class_id: str | None = None
    core: list = field(default_factory=list)
    history: list = field(default_factory=list)   # fingerprints of earlier weaknesses on the account (novelty)
    findings: list = field(default_factory=list)  # the validator's findings on the previous attempt

    def to_dict(self) -> dict:
        return {"scope": self.scope, "class_id": self.class_id, "core": list(self.core), "findings": list(self.findings),
                "catalogue": catalogue()}


class WeaknessComposer(Protocol):
    name: str

    def compose(self, req: ComposeRequest) -> dict: ...


def catalogue() -> dict:
    """What a provider may choose from: primitive ids, parameter bounds, beats and cap bounds."""
    def spec(s):
        return {"type": s[0], "bounds": list(s[1:])} if s[0] == "int" else {"type": s[0], "values": list(s[1]) if s[0] == "enum" else None}
    return {"triggers": {k: {p: spec(s) for p, s in v.items()} for k, v in WK.TRIGGERS.items()},
            "effects": {k: {"params": {p: spec(s) for p, s in v[0].items()}, "scope": v[1]} for k, v in WK.EFFECTS.items()},
            "mitigations": {k: {p: spec(s) for p, s in v.items()} for k, v in WK.MITIGATIONS.items()},
            "beats": list(WK.BEATS), "cap": {k: list(v) for k, v in WK.CAP.items()}, "disciplines": sorted(DSC.DISCIPLINES)}


def weakness_id(req: ComposeRequest) -> str:
    """Code allocates the id: a digest of who and what it is for, never a provider's choice."""
    return "WK-" + hashlib.sha256(f"{req.seed}:weakness:{req.pc_id}:{req.scope}".encode()).hexdigest()[:8]


def finish(req: ComposeRequest, proposal: dict) -> dict:
    """A provider's proposal made into a record: code fills the id, the class context and the burden. Only the fields a
    provider may set are read from the proposal; anything else in it is ignored."""
    rec = {"id": weakness_id(req), "applies_to": "class" if req.class_id else "character", "class_id": req.class_id,
           "core": list(req.core), "trigger": proposal.get("trigger"), "effects": proposal.get("effects"),
           "beats": proposal.get("beats", []), "mitigation": proposal.get("mitigation"), "cap": proposal.get("cap"),
           "burden": 0, "presentation": proposal.get("presentation")}
    try:
        rec["effects"] = [dict(e, scope=WK.EFFECTS[e["id"]][1]) for e in rec["effects"]]
        rec["burden"] = WK.burden(rec)
    except (KeyError, TypeError, AttributeError):
        pass                                           # left for validate to report
    return rec


# ---------- the deterministic offline composer ----------

def _pick(rng: random.Random, spec: tuple, pool: list):
    if spec[0] == "int":
        return rng.randint(spec[1], spec[2])
    if spec[0] == "enum":
        return rng.choice(spec[1])
    return rng.choice(pool)


class ProceduralComposer:
    name = "procedural"

    def __init__(self, seed: str | None = None):
        self.seed = seed

    def _one(self, rng: random.Random, req: ComposeRequest) -> dict:
        pool = sorted(DSC.DISCIPLINES)
        tid = rng.choice(sorted(WK.TRIGGERS))
        trig = {"id": tid}
        for p, s in WK.TRIGGERS[tid].items():
            if s[0] == "discipline?":
                if rng.random() < 0.5:
                    trig[p] = rng.choice(pool)
            else:
                trig[p] = _pick(rng, s, pool)
        n = 1 if rng.random() < 0.6 else 2
        eids = rng.sample(sorted(WK.EFFECTS), n)
        effs = []
        for eid in eids:
            e = {"id": eid}
            for p, s in WK.EFFECTS[eid][0].items():
                e[p] = _pick(rng, s, pool)
            if eid in WK.ROLL_EFFECTS and tid == "on_skill":
                e["target"] = trig["skill"]            # a roll term rides on the roll that triggered it
            if eid == "roll_penalty" and e["target"] in req.core:
                e["value"] = -1
            effs.append(e)
        mit = None
        if rng.random() < 0.3:
            by = rng.choice(sorted(WK.MITIGATIONS))
            mit = {"by": by}
            for p, s in WK.MITIGATIONS[by].items():
                mit[p] = _pick(rng, s, pool)
            if by == "rank":
                mit["discipline"] = trig.get("skill") or next((e["target"] for e in effs if "target" in e), None) or rng.choice(pool)
        beats = rng.sample(WK.BEATS, rng.randint(0, 3))
        cap = {k: _pick(rng, ("int",) + v, pool) for k, v in WK.CAP.items()}
        return {"trigger": trig, "effects": effs, "beats": beats, "mitigation": mit, "cap": cap,
                "presentation": self._text(rng, trig, beats)}

    @staticmethod
    def _text(rng, trig, beats) -> dict:
        pr = WK.WT["presentation"]
        word = (trig.get("skill") or trig.get("tag") or trig.get("marker") or trig.get("band") or "").replace("_", " ").title()
        name = rng.choice(pr["names"][trig["id"]]).format(skill=word, tag=word, marker=word)[:WK.NAME_MAX]
        lines = [pr["variants"][b] for b in beats] + [x for x in pr["variants"]["plain"]]
        return {"name": name, "reveal": rng.choice(pr["reveal"]), "variants": lines[:6]}

    def compose(self, req: ComposeRequest) -> dict:
        rng = random.Random(f"{self.seed if self.seed is not None else req.seed}:weakness:{req.pc_id}:{req.scope}")
        for _ in range(WK.WT["procedural_attempts"]):
            prop = self._one(rng, req)
            if not WK.validate(finish(req, prop), req.core, req.history):
                return prop
        raise RuntimeError("procedural composer found no valid weakness")   # never seen; a test sweeps 1,000 seeds


# ---------- the model composer stub (no network) ----------

class ModelComposer:
    """Asks a model for the concept and the comedy: primitive choices, parameters and presentation text. `call` is a
    function request-dict -> reply-dict (or JSON text). None means unavailable: no network call is ever made here."""
    name = "model"

    def __init__(self, call=None):
        self.call = call

    def request(self, req: ComposeRequest) -> dict:
        return {"purpose": "genesis_weakness", "schema": "weakness_proposal_v1", **req.to_dict()}

    def compose(self, req: ComposeRequest) -> dict:
        if self.call is None:
            raise ProviderUnavailable("model composer not configured")
        out = self.call(self.request(req))
        if isinstance(out, str):
            out = json.loads(out)
        if not isinstance(out, dict):
            raise ValueError("model proposal is not an object")
        return out


def compose(req: ComposeRequest, provider: WeaknessComposer | None = None) -> tuple[dict, dict]:
    """(record, meta). The provider's proposal is validated; one regeneration with the findings; then the procedural
    fallback. meta says which provider produced the accepted record and every attempt's findings (for scene meta)."""
    provider = provider or ProceduralComposer()
    attempts = []
    for i in range(1 + WK.WT["regen_attempts"]):
        try:
            prop = provider.compose(req)
        except ProviderUnavailable as e:
            attempts.append({"provider": provider.name, "error": "unavailable", "detail": str(e)})
            break
        except (ValueError, TypeError, KeyError) as e:
            attempts.append({"provider": provider.name, "error": "malformed", "detail": str(e)[:200]})
            continue
        rec = finish(req, prop)
        findings = WK.validate(rec, req.core, req.history)
        attempts.append({"provider": provider.name, "findings": findings})
        if not findings:
            return rec, {"provider": provider.name, "fallback": False, "attempts": attempts}
        req = ComposeRequest(**{**req.__dict__, "findings": findings})
    if isinstance(provider, ProceduralComposer):
        raise RuntimeError(f"procedural composer failed: {attempts}")
    fb = ProceduralComposer()
    rec = finish(req, fb.compose(req))
    attempts.append({"provider": fb.name, "findings": WK.validate(rec, req.core, req.history)})
    return rec, {"provider": fb.name, "fallback": True, "attempts": attempts}
