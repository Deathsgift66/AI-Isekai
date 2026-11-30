"""The chronicle: the player character's own story, day by day (docs/systems/33_chronicle.md).

Every line is an event the PC perceived (the phase 7 observation index), rendered from their point of view, and
cites the event it came from. Nothing is summarised by a model and nothing the PC did not witness or learn appears:
an off-screen loss shows up on the day they were told, not the day it happened. Reading it is free.
"""
from __future__ import annotations

import json
from pathlib import Path

from .codex import day, masker, parse_details, pc_birth_turn

CH = json.loads((Path(__file__).resolve().parents[1] / "rules" / "chronicle.json").read_text())


def entries(game, first_day: int | None = None, last_day: int | None = None) -> list[dict]:
    """[{day, seq, id, text, t}] oldest first, for the PC only."""
    from .recall import render_text
    st, pc, store = game.state, game.pc, game.store
    kinds = CH["kinds"] + ["utterance"]
    qs = ",".join("?" * len(kinds))
    rows = game.memory.db.execute(
        f"SELECT e.seq, e.t_start, e.kind, e.summary, e.salience FROM observation o JOIN event e ON e.seq = o.seq "
        f"WHERE o.entity_id=? AND e.kind IN ({qs}) ORDER BY e.seq", (pc, *kinds)).fetchall()
    # details established in the PC's scenes (author events carry no place, so they are not in the observation index)
    live, largs = store.live_clause()                    # a superseded turn's details were never established (/review)
    rows += [(s_, t, "author", "", 0) for s_, t in store.db.execute(
        "SELECT seq, json_extract(body, '$.t_start') FROM event WHERE json_extract(body, '$.kind')='author' "
        "AND json_extract(body, '$.payload.section')='details' AND turn > ?" + live, (pc_birth_turn(game), *largs))]
    rows.sort()
    w = game.world()
    mask = masker(st, game.met, pc)
    seen_places, out = set(), []
    from .world import own_deeds
    own = own_deeds(st, pc)
    for seq, t, kind, summary, sal in rows:
        d = day(t)
        if (first_day and d < first_day) or (last_day and d > last_day) or (sal or 0) < CH["min_salience"].get(kind, 0):
            continue
        ev = json.loads(store.db.execute("SELECT body FROM event WHERE seq=?", (seq,)).fetchone()[0])
        p = ev.get("payload", {})
        text = None
        if kind == "move":
            if p.get("entity") != pc or p.get("to") in seen_places:
                continue
            seen_places.add(p["to"])
            text = f"You came to {st['entities'].get(p['to'], {}).get('name', 'somewhere new')}."
        elif kind in ("learn", "tell"):
            if (kind == "learn" and p.get("entity") != pc) or (kind == "tell" and p.get("listener") != pc):
                continue
            c = st.get("claims", {}).get(p.get("claim_id"), {})
            if not c or p.get("claim_id") in own:
                continue                                     # talk about the PC's own deeds is in /standing (causal S2 fix: also
                                                             # the event claim of a deed of theirs, and who-did-it accounts)
            sp = st["entities"].get(p.get("speaker"), {})
            who = (sp.get("short") if p.get("speaker") in game.met else f"the {sp.get('role') or 'stranger'}") if kind == "tell" else None
            text = f"You learned{' from ' + who if who else ''}: {mask(c['statement'])}."
        elif kind == "create_entity":
            continue
        elif kind == "utterance":
            if not (p.get("introduce") and p.get("listener") == pc and p.get("speaker") != pc):
                continue
            text = f"You met {st['entities'].get(p['speaker'], {}).get('name', 'someone')}."
        elif kind == "author":
            e = st["entities"].get(p.get("entity"), {})
            if e.get("type") not in ("npc", "loc"):
                continue
            who = e.get("short") or e.get("name") if e.get("type") == "npc" and p["entity"] in game.met else e.get("name") if e.get("type") == "loc" else f"the {e.get('role') or 'stranger'}"
            pairs = parse_details(p) if p.get("patch") else []
            if pairs:
                k, v = pairs[0]
                text = f"Noted about {who}: {k}, {mask(v)}."
            elif p.get("retcon"):                            # a /correct rewrites the whole set of details
                text = f"Corrected what you knew of {who}."
            else:
                continue
        else:
            text = render_text(w, kind, summary, p, pc)
            text = text[:1].upper() + text[1:] + ("" if text.endswith(".") else ".")
        out.append({"day": d, "seq": seq, "id": ev["id"], "text": text, "t": t})
    return out


def render(game, arg: str = "") -> str:
    a = arg.strip().lower()
    now = day(game.state["clock"])
    if a.startswith("day"):
        try:
            n = int(a.split()[1])
        except (IndexError, ValueError):
            return "Use /chronicle day <number>."
        rows = entries(game, n, n)
    elif a == "all":
        rows = entries(game)
    else:
        rows = entries(game, max(1, now - CH["default_days"] + 1), now)
    if not rows:
        return "Nothing worth writing down yet."
    rows = rows[-CH["max_lines"]:]
    lines, cur = [], None
    for r in rows:
        if r["day"] != cur:
            cur = r["day"]
            lines.append(f"Day {cur}")
        lines.append(f"  {r['text']} [{r['id']}]")
    return "\n".join(lines)
