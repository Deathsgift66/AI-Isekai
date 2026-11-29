"""Progression: the player's character grows by doing (docs/systems/23_progression.md).

No experience points and no levels. Each skill the referee checks (phase 3) carries practice points on the PC,
earned only by real attempts: more from failure than success, more from hard tries than easy ones, nothing from
easy work once familiar, and at most once an hour per skill so repetition is not a grind. Practice ranks
(untried, familiar, practiced, skilled, expert) add a small, audited modifier to later rolls; the roll event
names the skill atom it came from. People who know a craft can teach its basics (phase 14 decision), which is
quicker than practice but stops at "practiced": mastery only comes from use. A rank gained is told to the player
in one plain line. Wider growth (friends, places known, standing, means) is read from canon by `summary`.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PG = json.loads((ROOT / "rules" / "progression.json").read_text())
SKILLS = json.loads((ROOT / "rules" / "referee.json").read_text())["skills"]


def points(pc: dict, skill: str) -> int:
    return pc.get("skills", {}).get(skill, 0)


def rank(pts: int) -> int:
    return max(i for i, t in enumerate(PG["thresholds"]) if pts >= t)


def rank_of(pc: dict, skill: str) -> int:
    return rank(points(pc, skill))


def name(skill: str) -> str:
    return PG["skill_names"].get(skill, skill)


def mod(state: dict, pc_id: str, skill: str) -> tuple[int, str | None]:
    """Roll modifier from practice and the code of the skill atom that justifies it."""
    from .project import _open_atom
    m = PG["rank_mod"][rank_of(state["entities"][pc_id], skill)]
    if not m:
        return 0, None
    atom = _open_atom(state, pc_id, f"skills.{skill}")
    return (m, atom["code"]) if atom else (0, None)


def rested(pc: dict, skill: str, now: int, cooldown: float = 1.0) -> bool:
    """Rested since the last gain; `cooldown` scales the wait (a quick-study people, phase 47)."""
    last = pc.get("practiced_at", {}).get(skill)
    return last is None or now - last >= int(PG["cooldown_minutes"] * cooldown)


def practised_today(pc: dict, skill: str, now: int) -> int:
    """How many practice gains the skill has had on this game day (the daily cap, G15)."""
    day, n = (pc.get("practice_today") or {}).get(skill) or (None, 0)
    return n if day == now // 1440 else 0


def practice_gain(pc: dict, skill: str, band: str | None, difficulty: str, now: int, stakes: bool = True, cooldown: float = 1.0) -> int:
    """Practice from a roll. The catch-all skill (`other`, "knack") grows only from an attempt that had stakes: one that
    left canon exactly as it was (a roll with no effect) teaches nothing. Named skills keep growing from use."""
    if skill == "other" and not stakes:
        return 0
    if skill not in SKILLS or band is None or not rested(pc, skill, now, cooldown) or practised_today(pc, skill, now) >= PG["daily_practice_cap"]:
        return 0
    r = rank_of(pc, skill)
    if difficulty == "easy" and r >= PG["easy_teaches_below_rank"]:
        return 0
    gain = PG["gain_by_band"][band] + (PG["gain_hard_bonus"] if difficulty in ("hard", "extreme") else 0)
    if pc.get("origin_kind"):                   # Genesis G1: origin, class and affinity bonuses; absent before Genesis
        from .origins import bonus
        gain += bonus(pc, skill)
    return min(PG["max_delta"], gain)


def event(pc: dict, skill: str, delta: int, source: str, now: int, teacher: str | None = None, minutes: int = 0) -> dict:
    from . import mechanics as M
    before = pc.get("skills", {}).get(skill)
    after = (before or 0) + delta
    payload = {"entity": pc["id"], "skill": skill, "delta": delta, "source": source, "rank": rank(after)}
    if teacher:
        payload["teacher"] = teacher
    parts = [(pc["id"], "actor")] + ([(teacher, "target")] if teacher else [])
    return M.ev("progress", payload, minutes=minutes, participants=parts, visibility="private", salience=1 if rank(after) == rank(before or 0) else 2,
                changes=[(pc["id"], f"skills.{skill}", "inc", before, after),
                         (pc["id"], f"practiced_at.{skill}", "set", pc.get("practiced_at", {}).get(skill), now)]
                + ([(pc["id"], f"practice_today.{skill}", "set", (pc.get("practice_today") or {}).get(skill),
                     [now // 1440, practised_today(pc, skill, now) + 1])] if source == "practice" else []),
                summary=f"PC grows in {name(skill)}")


def teaches(npc: dict) -> str | None:
    return PG["teach"]["role_skills"].get((npc.get("role") or "").lower())


def rank_ups(before: dict, after: dict) -> list[str]:
    out = []
    for s in SKILLS:
        a, b = rank_of(before, s), rank_of(after, s)
        if b > a:
            nm = name(s)
            plural = nm in ("light fingers",)             # a skill named in the plural: "light fingers have grown", "hard work has grown"
            out.append(f"Your {nm} {'have' if plural else 'has'} grown: {PG['rank_names'][b]}.")
    return out


def summary(state: dict, region: dict, pc_id: str) -> list[str]:
    """What the PC has become, read from canon."""
    from . import consequence as CQ
    from . import relationships as REL
    pc = state["entities"][pc_id]
    out = []
    grown = sorted(((rank_of(pc, s), s) for s in SKILLS if points(pc, s)), reverse=True)
    out += [f"{name(s).capitalize()}: {PG['rank_names'][r]}" for r, s in grown] or ["No skill has grown yet; it grows by doing."]
    close = [e["name"] for e in state["entities"].values() if e.get("type") == "npc"
             and REL.stage(state, e["id"], pc_id) in ("friend", "close friend")]
    out.append(f"People who count you a friend: {', '.join(sorted(close)) if close else 'none yet'}")
    out.append(f"Places you know: {len(state.get('location_visit', {}))}")
    out.append(f"Coin: {pc.get('inventory', {}).get('copper', 0)} copper")
    from .conditions import describe
    out += describe(pc, state["clock"])
    talk = CQ.talk_here(state, region, pc_id, pc["loc"], 2)
    if talk:
        out.append("Said of you here: " + "; ".join(talk))
    return out


# ---------- Genesis G1: disciplines and abilities on top of the skills (additive; the skills above are unchanged) ----------
# The 12 skills are disciplines 1:1 and keep growing through `progress` exactly as before. Disciplines that are not
# skills (the elements) grow through `ability.practice` on the same thresholds, per-gain maximum, practice clock and
# daily cap; abilities are learned by rank (practice unlocks them), by instruction (`ability.grant`, from someone who
# holds them, prerequisites never waived), by class or by affinity (`origin` events). See runtime/disciplines.py.

def discipline_gain(pc: dict, d: str, band: str | None, difficulty: str, now: int) -> int:
    """Practice points a real attempt in a non-skill discipline earns: the skills' rule, applied to `disciplines.<d>`;
    0 until the discipline is open (its first points come from instruction or an affinity)."""
    from . import disciplines as DSC
    if DSC.is_skill(d):
        return practice_gain(pc, d, band, difficulty, now)
    if d not in DSC.DISCIPLINES or band is None or not DSC.points(pc, d) or not rested(pc, d, now) \
            or practised_today(pc, d, now) >= PG["daily_practice_cap"]:
        return 0
    if difficulty == "easy" and DSC.rank(pc, d) >= PG["easy_teaches_below_rank"]:
        return 0
    gain = PG["gain_by_band"][band] + (PG["gain_hard_bonus"] if difficulty in ("hard", "extreme") else 0)
    if pc.get("origin_kind"):
        from .origins import bonus
        gain += bonus(pc, d)
    return min(PG["max_delta"], gain)


def discipline_event(pc: dict, d: str, delta: int, source: str, now: int, teacher: str | None = None) -> dict:
    """The `ability.practice` event for a non-skill discipline (`source` practice or taught)."""
    from . import disciplines as DSC
    from . import mechanics as M
    before = (pc.get("disciplines") or {}).get(d)
    after = (before or 0) + delta
    payload = {"step": "practice", "entity": pc["id"], "discipline": d, "delta": delta, "source": source,
               "rank": DSC.rank_from(after)}
    if teacher:
        payload["teacher"] = teacher
    changes = [(pc["id"], f"disciplines.{d}", "inc", before, after),
               (pc["id"], f"practiced_at.{d}", "set", (pc.get("practiced_at") or {}).get(d), now)]
    if source == "practice":
        changes.append((pc["id"], f"practice_today.{d}", "set", (pc.get("practice_today") or {}).get(d),
                        [now // 1440, practised_today(pc, d, now) + 1]))
    return M.ev("ability", payload, participants=[(pc["id"], "actor")] + ([(teacher, "target")] if teacher else []),
                visibility="private", salience=1 if DSC.rank_from(after) == DSC.rank_from(before or 0) else 2,
                changes=changes, summary=f"PC grows in {d}")


def teach_discipline(pc: dict, teacher: dict, d: str, now: int) -> dict | None:
    """Instruction in a non-skill discipline: opens it when the prerequisites are met and, like the skills' teaching,
    stops at 'practiced'. None when the teacher does not hold it or the PC may not be taught it."""
    from . import disciplines as DSC
    T = PG["teach"]
    holds = (teacher.get("affinity") or {}).get("element") == d or DSC.rank(teacher, d) >= T["teacher_rank"] \
        or teaches(teacher) == d
    if DSC.is_skill(d) or not holds or DSC.rank(pc, d) >= T["below_rank"]:
        return None
    if not DSC.points(pc, d) and not DSC.can_open(pc, d, "taught"):
        return None
    return discipline_event(pc, d, T["gain"], "taught", now, teacher=teacher["id"])


def teach_ability(pc: dict, teacher: dict, ability: str, now: int) -> dict | None:
    """Instruction in an ability: the PC meets every prerequisite and the teacher holds it (or teaches its discipline by
    trade). Recorded with source `taught`. None otherwise: prerequisites are never waived."""
    from . import disciplines as DSC
    from . import mechanics as M
    if ability not in DSC.ABILITIES or DSC.may_learn_ability(pc, ability, "taught"):
        return None
    if DSC.source(teacher, ability) is None and teaches(teacher) != DSC.ABILITIES[ability]["discipline"]:
        return None
    return M.ev("ability", {"step": "grant", "entity": pc["id"], "ability": ability, "source": "taught", "teacher": teacher["id"]},
                participants=[(pc["id"], "actor"), (teacher["id"], "target")], visibility="private", salience=2,
                changes=[(pc["id"], f"abilities.{ability}", "set", None, {"source": "taught", "since": now, "by": teacher["id"]})],
                summary=f"PC learns {ability}")


def abilities(pc: dict) -> dict:
    """Every ability the PC holds, with its explicit source (rank, taught, class, affinity)."""
    from . import disciplines as DSC
    return DSC.known(pc)
