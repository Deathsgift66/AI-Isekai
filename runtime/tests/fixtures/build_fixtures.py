"""Regenerate seed_30.jsonl and events/{valid,invalid}.json.

    python3 -m runtime.tests.fixtures.build_fixtures

The seed is built by applying each event as it is written, so codes cited in payloads
(reason_code, src_code, target_code, ...) are real atoms. Commit the output; tests read
the files, not this script.
"""
import copy
import json
from pathlib import Path

from runtime import project

HERE = Path(__file__).parent
RV = "0123456789ab"  # fixed rules_version for fixtures; replay does not enforce it
REC = "2026-11-01T12:00:00Z"


def build_seed():
    state = project.empty_state()
    events = []
    clock = [480]  # day 0, 08:00

    def ev(kind, payload=None, changes=(), participants=(), dur=5, loc="LOC-000001", vis="local", summary="", salience=1):
        seq = len(events)
        e = {"id": f"EVT-{seq:06d}", "seq": seq, "turn": seq // 3, "t_start": clock[0], "t_end": clock[0] + dur,
             "kind": kind, "location_id": loc, "participants": [{"id": i, "role": r} for i, r in participants],
             "changes": [dict(zip(("entity", "path", "op", "before", "after"), c)) for c in changes],
             "salience": salience, "visibility": vis, "summary": summary or kind, "rules_version": RV, "recorded_at": REC}
        if payload is not None:
            e["payload"] = payload
        nonlocal_state[0] = project.apply(nonlocal_state[0], e)
        events.append(e)
        clock[0] += dur
        return e

    nonlocal_state = [state]

    def code_of(subject, attr):
        return project._open_atom(nonlocal_state[0], subject, attr)["code"]

    def event_code(seq):
        return nonlocal_state[0]["events"][seq]["code"]

    ev("create_entity", {"entity": {"id": "LOC-000001", "type": "loc", "name": "The Lantern Inn", "status": "active"}}, dur=0, summary="the inn exists")
    ev("create_entity", {"entity": {"id": "LOC-000002", "type": "loc", "name": "Mara's Forge", "status": "active"}}, dur=0)
    ev("create_entity", {"entity": {"id": "PC-000001", "type": "pc", "name": "Ren", "loc": "LOC-000001", "hp": 10, "hp_max": 10,
                                    "status": "alive", "inventory": {"copper": 20}}}, dur=0)
    ev("create_entity", {"entity": {"id": "NPC-000001", "type": "npc", "name": "Mara Vell", "loc": "LOC-000002", "hp": 8,
                                    "status": "alive", "inventory": {"bread": 2}, "psychology": {"slant": "suspicious"}}}, dur=0)
    ev("create_entity", {"entity": {"id": "NPC-000002", "type": "npc", "name": "Tobin", "loc": "LOC-000001", "hp": 6,
                                    "status": "alive", "inventory": {}}}, dur=0)
    ev("create_entity", {"entity": {"id": "THR-000001", "type": "thread", "name": "The missing seal", "stage": "open"}}, dur=0)
    ev("learn", {"entity": "NPC-000001", "claim_id": "CLM-000001", "route": "witnessed"},
       participants=[("NPC-000001", "actor")], summary="Mara saw the seal taken")
    ev("move", {"entity": "PC-000001", "from": "LOC-000001", "to": "LOC-000002", "mode": "walk"},
       changes=[("PC-000001", "loc", "set", "LOC-000001", "LOC-000002")], participants=[("PC-000001", "actor")], dur=15, loc="LOC-000002",
       summary="Ren walks to the forge")
    ev("tell", {"speaker": "NPC-000001", "listener": "PC-000001", "claim_id": "CLM-000001", "stance_asserted": "true",
                "verbatim": "I saw the seal go out under a priest's cloak."},
       participants=[("NPC-000001", "actor"), ("PC-000001", "target")], loc="LOC-000002", summary="Mara tells Ren about the seal")
    ev("relate", {"a": "NPC-000001", "b": "PC-000001", "axis": "trust", "delta": 1, "reason_code": event_code(8)},
       participants=[("NPC-000001", "actor"), ("PC-000001", "target")], dur=0, loc="LOC-000002")
    ev("transfer", {"itype": "copper", "qty": 8, "from": "PC-000001", "to": "NPC-000001"},
       changes=[("PC-000001", "inventory.copper", "inc", 20, 12), ("NPC-000001", "inventory.copper", "inc", None, 8)],
       participants=[("PC-000001", "actor"), ("NPC-000001", "target")], dur=1, loc="LOC-000002", summary="Ren pays eight copper")
    ev("promise", {"id": "OI-000001", "holder": "PC-000001", "counterparty": "NPC-000001",
                   "wording": "I will bring the seal back before the bells.", "due_t": 480 + 1440},
       participants=[("PC-000001", "actor"), ("NPC-000001", "target")], dur=1, loc="LOC-000002")
    ev("roll", {"check": "athletics", "difficulty": "standard", "mods": [{"src_code": code_of("PC-000001", "hp"), "value": 1}],
                "dice": [7, 4], "band": "partial", "seed": "a3f09c11d2e4b5f6"},
       participants=[("PC-000001", "actor")], dur=0, loc="LOC-000002", vis="private")
    ev("damage", {"entity": "PC-000001", "amount": 3, "source": "slipped on the forge steps"},
       changes=[("PC-000001", "hp", "inc", 10, 7)], participants=[("PC-000001", "target")], dur=1, loc="LOC-000002")
    ev("complication", {"id": "OI-000002", "schedule_id": "SCH-000001", "due_t": clock[0] + 120,
                        "trigger": "Ren returns to the inn", "sketch": "Tobin has heard about the fall and tells the whole room",
                        "source_roll_code": event_code(12)}, dur=0, loc="LOC-000002", vis="secret")
    ev("consume", {"entity": "NPC-000001", "itype": "bread", "qty": 1},
       changes=[("NPC-000001", "inventory.bread", "inc", 2, 1)], participants=[("NPC-000001", "actor")], dur=10, loc="LOC-000002")
    ev("heal", {"entity": "PC-000001", "amount": 2, "source": "Mara's salve"},
       changes=[("PC-000001", "hp", "inc", 7, 9)], participants=[("NPC-000001", "actor"), ("PC-000001", "target")], dur=10, loc="LOC-000002")
    ev("author", {"entity": "LOC-000002", "section": "description", "text": "Soot on every beam; the quench barrel smells of iron."},
       dur=0, loc="LOC-000002")
    ev("relate", {"a": "NPC-000001", "b": "PC-000001", "axis": "respect", "delta": -2, "reason_code": event_code(13)},
       participants=[("NPC-000001", "actor")], dur=0, loc="LOC-000002")
    ev("relate", {"a": "NPC-000001", "b": "PC-000001", "axis": "respect", "delta": 3, "reason_code": event_code(16)},
       participants=[("NPC-000001", "actor")], dur=0, loc="LOC-000002", summary="capped by recovery rule")
    ev("thread_update", {"thread": "THR-000001", "stage": "lead", "note": "a priest's cloak"},
       changes=[("THR-000001", "stage", "set", "open", "lead")], dur=0, loc="LOC-000002")
    ev("schedule", {"id": "SCH-000002", "due_t": 480 + 1440, "effects": [{"open_item": "OI-000001", "check": "due"}],
                    "interruptible": False, "visibility": "private"}, dur=0, loc="LOC-000002", vis="private")
    ev("move", {"entity": "PC-000001", "from": "LOC-000002", "to": "LOC-000001", "mode": "walk"},
       changes=[("PC-000001", "loc", "set", "LOC-000002", "LOC-000001")], participants=[("PC-000001", "actor")], dur=15)
    ev("cancel_schedule", {"id": "SCH-000001", "reason": "Tobin is asleep"}, dur=0, vis="secret")
    ev("develop", {"entity": "PC-000001", "section": "ability_climbing", "text": "Learned to trust the third rung, not the second."},
       dur=0, vis="private")
    ev("correction", {"target_code": code_of("NPC-000002", "hp"), "field": "value", "from": 6, "to": 7,
                      "reason": "Tobin was established with 7 hp in the brief"}, dur=0, vis="private")
    ev("status_change", {"entity": "NPC-000002", "from": "alive", "to": "departed"},
       changes=[("NPC-000002", "status", "set", "alive", "departed")], participants=[("NPC-000002", "actor")], dur=5)
    ev("fulfil", {"item_id": "OI-000001", "note": "seal returned"}, participants=[("PC-000001", "actor")], dur=0)
    ev("break_promise", {"item_id": "OI-000002", "note": "complication lapsed"}, dur=0, vis="secret")
    ev("time_pass", {"reason": "sleep"}, participants=[("PC-000001", "actor")], dur=480, vis="private")
    return events, nonlocal_state[0]


# Invalid mutations: (kind to mutate, json path to change, new value or DELETE, expected error path)
DELETE = object()
MUTATIONS = [
    ("move", ["payload", "mode"], "fly", ["payload", "mode"]),
    ("transfer", ["payload", "qty"], 0, ["payload", "qty"]),
    ("consume", ["payload", "itype"], "Bread!", ["payload", "itype"]),
    ("damage", ["payload", "amount"], DELETE, ["payload"]),
    ("heal", ["payload", "amount"], -1, ["payload", "amount"]),
    ("learn", ["payload", "route"], "dreamed", ["payload", "route"]),
    ("tell", ["payload", "stance_asserted"], "maybe", ["payload", "stance_asserted"]),
    ("relate", ["payload", "axis"], "love", ["payload", "axis"]),
    ("promise", ["payload", "wording"], "", ["payload", "wording"]),
    ("fulfil", ["payload", "item_id"], "OI-1", ["payload", "item_id"]),
    ("break_promise", ["payload"], DELETE, []),
    ("create_entity", ["payload", "entity", "type"], "dragon", ["payload", "entity", "type"]),
    ("author", ["payload", "section"], "Has Spaces", ["payload", "section"]),
    ("develop", ["id"], "EVT-12", ["id"]),
    ("status_change", ["payload", "to"], "sleepy", ["payload", "to"]),
    ("thread_update", ["seq"], -1, ["seq"]),
    ("schedule", ["payload", "effects"], [], ["payload", "effects"]),
    ("cancel_schedule", ["visibility"], "everyone", ["visibility"]),
    ("roll", ["payload", "band"], "crit", ["payload", "band"]),
    ("time_pass", ["rules_version"], "xyz", ["rules_version"]),
    ("correction", ["payload", "target_code"], "§abcd", ["payload", "target_code"]),
    ("complication", ["kind"], "explosion", ["kind"]),
]


def _set(obj, path, value):
    for p in path[:-1]:
        obj = obj[p]
    if value is DELETE:
        del obj[path[-1]]
    else:
        obj[path[-1]] = value


def build_stream():
    """stream_500.jsonl: the 500-event synthetic stream (learn/tell, relate, claim, correction ...) for the second replay
    guard in test_project.py; its records hash is golden/stream_500.records.sha256 (written by hand after review)."""
    from runtime.tests.fixtures import stream
    res = stream.campaign("s500")
    events, _ = stream.extend(res, 500, "s500")
    (HERE / "stream_500.jsonl").write_text("".join(project.canonical_json(e) + "\n" for e in events))


def main():
    events, _ = build_seed()
    assert len(events) == 30, len(events)
    (HERE / "seed_30.jsonl").write_text("".join(project.canonical_json(e) + "\n" for e in events))
    build_stream()
    first = {}
    for e in events:
        first.setdefault(e["kind"], e)
    assert len(first) == 22, sorted(first)
    valid = [first[k] for k in sorted(first)]
    (HERE / "events").mkdir(exist_ok=True)
    (HERE / "events" / "valid.json").write_text(json.dumps(valid, indent=1, ensure_ascii=False) + "\n")
    invalid = []
    for kind, path, value, expect in MUTATIONS:
        e = copy.deepcopy(first[kind])
        _set(e, path, value)
        invalid.append({"name": f"{kind}:{'/'.join(path)}", "expect_path": expect, "event": e})
    (HERE / "events" / "invalid.json").write_text(json.dumps(invalid, indent=1, ensure_ascii=False) + "\n")
    print("wrote", len(events), "seed events,", len(valid), "valid,", len(invalid), "invalid")


if __name__ == "__main__":
    main()
