"""Deterministic synthetic event streams for index, chain and checkpoint tests.

`campaign(seed)` seeds a world with `runtime.seed` and `extend(res, n, seed)` appends `n` random
but valid events (moves along routes, transfers, tells, relates, promises, damage, time passing,
corrections) by applying each through `project.apply`, so every stream replays.
"""
import random

from runtime import calendar as cal, project, region as R, seed as S
from runtime.tests.test_seed import BRIEF, REC


def campaign(seed="stream"):
    return S.seed_campaign(BRIEF, seed, recorded_at=REC)


def extend(res, n, seed="stream"):
    rng = random.Random(f"{seed}:stream")
    state = res["state"]
    events = list(res["events"])
    reg = res["region"]
    ents = state["entities"]
    pc = res["pc_id"]
    npcs = [e["id"] for e in ents.values() if e["type"] == "npc"]
    sites = [e["id"] for e in ents.values() if e["type"] == "loc" and e.get("kind") not in R.SETTLEMENT_KINDS]
    claims = [c["id"] for c in res["claims"]]
    clock = [state["clock"]]
    oi = [len(state["open_items"]) + 1]

    def ev(kind, payload, changes=(), participants=(), dur=5, vis="local", summary=""):
        seq = len(events)
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": seq // 2, "t_start": clock[0], "t_end": clock[0] + dur, "kind": kind,
             "location_id": ents[pc]["loc"], "participants": [{"id": i, "role": r} for i, r in participants],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
             "salience": rng.randint(0, 4), "visibility": vis, "summary": summary or kind, "rules_version": res["rules_version"],
             "recorded_at": REC, "payload": payload}
        if e["salience"] >= 3:
            e["anchor"] = rng.choice(["burnt honey", "a cracked bell", "rain on slate", "wet straw"])
        new = project._apply_inplace(state_box[0], e)
        state_box[0] = new
        events.append(e)
        clock[0] += dur
        return e

    state_box = [project._copy(state)]
    while len(events) < len(res["events"]) + n:
        s = state_box[0]
        ents = s["entities"]
        kind = rng.choice(["move", "transfer", "tell", "relate", "promise", "damage", "heal", "time_pass", "learn", "correction", "consume"])
        if kind == "move":
            who = rng.choice([pc] + npcs)
            to = rng.choice([x for x in sites if x != ents[who]["loc"]])
            ev("move", {"entity": who, "from": ents[who]["loc"], "to": to, "mode": "walk"},
               changes=[(who, "loc", "set", ents[who]["loc"], to)], participants=[(who, "actor")], dur=15)
        elif kind == "transfer":
            a, b = rng.sample([pc] + npcs, 2)
            have = ents[a].get("inventory", {}).get("copper", 0)
            if have < 1:
                continue
            qty = rng.randint(1, have)
            bh = ents[b].get("inventory", {}).get("copper")
            ev("transfer", {"itype": "copper", "qty": qty, "from": a, "to": b},
               changes=[(a, "inventory.copper", "inc", have, have - qty), (b, "inventory.copper", "inc", bh, (bh or 0) + qty)],
               participants=[(a, "actor"), (b, "target")], dur=1)
        elif kind == "tell":
            holders = [(b["holder_id"], b["claim_id"]) for b in s["beliefs"] if b["valid_to"] is None and b["holder_id"] != pc]
            if not holders:
                continue
            spk, cid = rng.choice(holders)
            lst = rng.choice([x for x in [pc] + npcs if x != spk])
            ev("tell", {"speaker": spk, "listener": lst, "claim_id": cid, "stance_asserted": rng.choice(["true", "false", "unsure"])},
               participants=[(spk, "actor"), (lst, "target")])
        elif kind == "relate":
            a, b = rng.sample([pc] + npcs, 2)
            ev("relate", {"a": a, "b": b, "axis": rng.choice(["affection", "trust", "respect", "fear", "resentment"]),
                          "delta": rng.choice([-2, -1, 1, 1, 2]), "reason_code": s["events"][-1]["code"]},
               participants=[(a, "actor"), (b, "target")], dur=0)
        elif kind == "promise":
            a, b = rng.sample([pc] + npcs, 2)
            ev("promise", {"id": f"OI-{oi[0]:06d}", "holder": a, "counterparty": b, "wording": f"I will bring it by {cal.fmt_stub(clock[0] + 1440)}.",
                           "due_t": clock[0] + 1440}, participants=[(a, "actor"), (b, "target")], dur=1)
            oi[0] += 1
        elif kind == "damage":
            who = rng.choice([pc] + npcs)
            hp = ents[who]["hp"]
            if hp <= 1:
                continue
            ev("damage", {"entity": who, "amount": 1, "source": "a bad step"}, changes=[(who, "hp", "inc", hp, hp - 1)],
               participants=[(who, "target")], dur=1)
        elif kind == "heal":
            who = rng.choice([pc] + npcs)
            hp, mx = ents[who]["hp"], ents[who].get("hp_max", 10)
            if hp >= mx:
                continue
            ev("heal", {"entity": who, "amount": 1}, changes=[(who, "hp", "inc", hp, hp + 1)], participants=[(who, "target")], dur=30)
        elif kind == "time_pass":
            ev("time_pass", {"reason": "the afternoon passes"}, dur=120, summary="the afternoon passes")
        elif kind == "learn":
            who = rng.choice(npcs)
            cid = rng.choice(claims)
            ev("learn", {"entity": who, "claim_id": cid, "route": rng.choice(["witnessed", "read", "rumor"])},
               participants=[(who, "actor")], vis="private")
        elif kind == "consume":
            who = rng.choice([pc] + npcs)
            have = ents[who].get("inventory", {}).get("copper", 0)
            if have < 1:
                continue
            ev("consume", {"entity": who, "itype": "copper", "qty": 1}, changes=[(who, "inventory.copper", "inc", have, have - 1)],
               participants=[(who, "actor")], dur=2)
        elif kind == "correction":
            facts = [a for a in s["atoms"] if a["kind"] == "fact" and a["attr"] == "hp" and a["valid_to"] is None and a["rec_to"] is None
                     and not project._corrected(s, a["code"])]
            if not facts:
                continue
            a = rng.choice(facts)
            cur = int(a["value"])
            if cur <= 1:
                continue
            ev("correction", {"target_code": a["code"], "field": "value", "from": cur, "to": cur - 1, "reason": "misread"},
               participants=[(a["subject"], "target")], dur=0, vis="private")
    return events, state_box[0]
