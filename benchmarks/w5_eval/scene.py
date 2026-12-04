"""The shared random scene for the what/when/where/why/how evals: a seeded world from who_eval.random_run, read out in
the plain dict each generator takes (written before any generator, so no generator shapes it)."""
from __future__ import annotations

import random


def build(k: int):
    """(game, scene) for scene number k. Every change to the world goes through the engine except the PC's eval kit."""
    from benchmarks.who_eval import random_run as WR
    from runtime import discretion as D, psychology as PSY, reading as RD
    g, cast = WR.random_scene(k)
    rng = random.Random(f"w5-scene-{k}")
    hours = rng.choice([0, 0, 2, 5, 9, 13])                 # the hour of day varies: a real wait, played through the engine
    if hours:
        g.play(f"I wait {hours} hours.")
    start = g.state["entities"][g.pc]["loc"]
    w = g.world()
    others = [p for p in (w.places() or []) if p["id"] != start]
    prev = None
    if others and rng.random() < 0.5:                       # a real earlier place: walk there and back through the engine
        cand = rng.choice(others)
        g.play(f"I go to {cand['name']}.")
        if g.state["entities"][g.pc]["loc"] == cand["id"]:
            g.play(f"I go to {g.state['entities'][start]['name']}.")
            if g.state["entities"][g.pc]["loc"] == start:
                prev = {"id": cand["id"], "name": cand["name"]}
    E = g.state["entities"]
    pc = E[g.pc]
    for good in rng.sample(["bread", "ale", "torch", "rope", "candle", "herb", "meat"], rng.randint(2, 4)):
        pc.setdefault("inventory", {})[good] = rng.randint(1, 3)      # an eval-only kit: goods the engine knows
    w = g.world()
    known = set(g.state.get("names_known", {}).get(g.pc, ()))
    sc = RD.scene_candidates(w, g.scope(w))
    sells = PSY.ECON.get("role_sells", {})

    def carries(e):
        return sorted({E.get(i, {}).get("name", i) for i, n in (e.get("inventory") or {}).items()
                       if n and i not in ("copper", "silver", "gold")})
    here = w.here()
    present = [{"id": e["id"], "role": e.get("role"), "name": e["name"] if e["id"] in known else None, "pronoun": e.get("pronoun", "they"),
                "carries": carries(e), "sells": sells.get(e.get("role"), [])}
               for e in w.present() if D.adult(g.state, e["id"], w.seed, w.now) is True]
    here_ids = {p["id"] for p in present}
    absent = [{"id": e["id"], "role": e.get("role"), "name": e["name"] if e["id"] in known else None, "where_id": e.get("loc"),
               "where": E.get(e.get("loc"), {}).get("name")}
              for e in sorted(E.values(), key=lambda x: x["id"]) if e.get("type") == "npc" and e["id"] not in here_ids
              and e.get("status", "alive") == "alive" and e.get("loc") != here.get("id") and D.adult(g.state, e["id"], w.seed, w.now) is True][:4]
    places = [{"id": p["id"], "name": p["label"], "kind": E.get(p["id"], {}).get("kind"), "adjacent": True}
              for p in sc["places"] if p["id"] != here.get("id")]
    names = " ".join(p["name"].lower() for p in places) + " " + (here.get("name") or "").lower()
    minute = g.state.get("clock", 0) % 1440
    part = "morning" if 360 <= minute < 720 else "afternoon" if 720 <= minute < 1080 else "evening" if 1080 <= minute < 1320 else "night"
    roles = {(e.get("role") or "").lower() for e in E.values() if e.get("type") == "npc"}
    scene = {"pc": {"id": g.pc, "carries": carries(pc), "coin": (pc.get("inventory") or {}).get("copper", 0)},
             "present": present, "absent": absent,
             "here": {"id": here.get("id"), "name": here.get("name"), "kind": here.get("kind"), "parent_id": here.get("parent")},
             "places": places, "previous_place": prev,
             "nonexistent_places": [x for x in ["the docks", "the lighthouse", "the arena", "the windmill", "the library"] if x[4:] not in names],
             "things_here": sc["things_here"],
             "not_carried": [x for x in ["sword", "bow", "lantern", "crowbar", "shovel"] if x not in carries(pc)],
             "time": {"minute_of_day": minute, "part": part, "day": g.state.get("clock", 0) // 1440},
             "nonexistent_roles": [r for r in ["drover", "baker", "fisherman", "miller", "jester", "tanner"] if r not in roles]}
    return g, scene


if __name__ == "__main__":
    import json
    print(json.dumps(build(1)[1], indent=1)[:3000])
