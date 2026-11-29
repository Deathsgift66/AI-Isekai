"""Signature weaknesses: a hard-coded catalogue of composable mechanical primitives (Genesis G1; world_genesis_v1.2 §5.4
and owner rulings 3 and 4 of its appendix).

A weakness is ONE trigger (a situation or a frequency), one or two mechanical effects (a penalty, a side effect or a
constraint, each with a fixed scope), zero to three involuntary beats, at most one mitigation, a mandatory frequency cap
and a severity budget (`burden`). The primitive ids and their parameter bounds are code, here; this module is in
project.REPLAY_CODE so the projector's checks are hashed. The balance tunables (rates, weights, the burden band, the
class-safety ceilings) are rules/weakness.json, which the projector never reads.

Two layers of checks:
* `check_bounds` is the hard, replayed rule: shape, ids, parameter bounds, scope, cap, presentation sizes. The projector
  refuses any weakness record that fails it.
* `validate` is the composition validator every provider's output must pass before it can be disclosed: the hard rules,
  plus mechanically meaningful (non-zero expected impact, burden inside the band), bounded (burden, fires per 100 turns),
  never class- or character-breaking (the success-rate drop on 2d6, exactly), varied (the cap, beat rotation, presentation
  variants) and structurally novel against the account's earlier weaknesses.

Effects are physical and involuntary only: no primitive writes PC speech, feelings, thoughts or decisions, costs hp,
kills, compels, or touches another entity's canon (§5.4.3 rule 4). There is no primitive for them, so none can be named.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from . import disciplines as DSC

ROOT = Path(__file__).resolve().parents[1]
_REF = json.loads((ROOT / "rules" / "referee.json").read_text())
SUCCESS_AT = _REF["bands"]["partial"]                 # a 2d6 total at or above this is not a failure

SITUATION_TAGS = ("rain", "night", "crowd", "sacred_site", "water_near", "fire_near", "meal", "market", "animals_near",
                  "nobles_present")
TIME_MARKERS = ("dawn", "dusk", "full_moon", "holy_day", "month_start")
BANDS = ("crit_success", "crit_failure")
SENSES = ("sight", "sound", "smell")
QUIRKS = ("glowing", "hiccups", "static", "frost_breath", "petal_trail", "echo_voice")
AUDIENCES = ("animals", "clergy", "children", "nobles", "merchants", "guards")
MERCHANTS = ("food", "cloth", "metal", "herbs", "any")
MISFIRE_RESULTS = ("sparks", "wrong_colour", "sound", "push")
BEATS = ("sneeze", "glow", "chime", "echoing_voice", "hair_colour_shift", "petals")
ITEM_TAGS = ("charm", "gloves", "hat", "bell", "salt")

# A parameter spec: ("int", lo, hi) | ("enum", values) | ("discipline",) | ("discipline?",) (may be absent).
TRIGGERS = {
    "on_skill": {"skill": ("discipline",), "chance_pm": ("int", 100, 1000)},
    "on_situation": {"tag": ("enum", SITUATION_TAGS), "chance_pm": ("int", 100, 1000)},
    "on_time": {"marker": ("enum", TIME_MARKERS), "chance_pm": ("int", 250, 1000)},
    "on_band": {"band": ("enum", BANDS), "skill": ("discipline?",), "chance_pm": ("int", 100, 1000)},
}
EFFECTS = {
    "roll_penalty": ({"target": ("discipline",), "value": ("int", -2, -1)}, "roll"),
    "tell": ({"sense": ("enum", SENSES), "minutes": ("int", 1, 60)}, "scene"),
    "quirk_condition": ({"condition": ("enum", QUIRKS), "minutes": ("int", 10, 240)}, "body"),
    "time_cost": ({"minutes": ("int", 5, 30)}, "time"),
    "price_shift": ({"merchants": ("enum", MERCHANTS), "pct": ("int", 5, 20)}, "economy"),
    "social_shift": ({"audience": ("enum", AUDIENCES), "weight": ("int", -1, -1)}, "social"),
    "misfire": ({"target": ("discipline",), "chance_pm": ("int", 1, 200), "result": ("enum", MISFIRE_RESULTS)}, "roll"),
}
ROLL_EFFECTS = ("roll_penalty", "misfire")
PLANNED = ("strain_cost", "gear_wear", "on_ability", "on_manoeuvre")    # wait for combat stages 2 and 4 (spec §5.4)
MITIGATIONS = {"rank": {"discipline": ("discipline",), "rank": ("int", 1, 4)},
               "item": {"tag": ("enum", ITEM_TAGS)},
               "situation": {"tag": ("enum", SITUATION_TAGS)}}
CAP = {"max_per_day": (1, 6), "min_gap_minutes": (60, 1440)}
RECORD_KEYS = {"id", "applies_to", "class_id", "core", "trigger", "effects", "beats", "mitigation", "cap", "burden",
               "presentation"}
BURDEN_HARD_MAX = 100_00                            # centi-units; the tunable band is far inside it
NAME_MAX, LINE_MAX = 60, 200


def _param_ok(spec: tuple, v) -> bool:
    if spec[0] == "int":
        return isinstance(v, int) and not isinstance(v, bool) and spec[1] <= v <= spec[2]
    if spec[0] == "enum":
        return v in spec[1]
    if spec[0] in ("discipline", "discipline?"):
        return isinstance(v, str) and v in DSC.DISCIPLINES
    return False


def _params(obj: dict, specs: dict, where: str) -> list:
    f = []
    allowed = set(specs) | {"id"}
    if set(obj) - allowed:
        f.append(f"{where}:extra_keys:{sorted(set(obj) - allowed)}")
    for k, spec in specs.items():
        if k not in obj:
            if spec[0] != "discipline?":
                f.append(f"{where}:missing:{k}")
        elif not _param_ok(spec, obj[k]):
            f.append(f"{where}:bound:{k}={obj[k]!r}")
    return f


def check_bounds(rec: dict) -> list:
    """The hard rules (replayed by the projector). Empty list: the record is well-formed and inside every bound."""
    if not isinstance(rec, dict) or set(rec) != RECORD_KEYS:
        return [f"record_keys:{sorted(set(rec) ^ RECORD_KEYS) if isinstance(rec, dict) else type(rec).__name__}"]
    f = []
    if not isinstance(rec["id"], str) or not rec["id"].startswith("WK-") or len(rec["id"]) != 11:
        f.append("id")
    if rec["applies_to"] not in ("class", "character"):
        f.append("applies_to")
    if (rec["applies_to"] == "class") != isinstance(rec["class_id"], str):
        f.append("class_id")
    core = rec["core"]
    if not isinstance(core, list) or any(d not in DSC.DISCIPLINES for d in core) or (rec["applies_to"] == "character" and core):
        f.append("core")
        core = []
    t = rec["trigger"]
    if not isinstance(t, dict) or t.get("id") not in TRIGGERS:
        f.append(f"trigger:{t.get('id') if isinstance(t, dict) else t!r}")
    else:
        f += _params(t, TRIGGERS[t["id"]], "trigger")
    effs = rec["effects"]
    if not isinstance(effs, list) or not 1 <= len(effs) <= 2:
        f.append("effects:count")                     # a weakness of beats alone is refused: it must be mechanical
        effs = effs if isinstance(effs, list) else []
    ids = [e.get("id") for e in effs if isinstance(e, dict)]
    if len(set(ids)) != len(ids) or len(ids) != len(effs):
        f.append("effects:duplicate")
    if sum(i in ROLL_EFFECTS for i in ids) > 1:
        f.append("effects:roll_stacking")             # at most one weakness term per roll
    for e in effs:
        if not isinstance(e, dict) or e.get("id") not in EFFECTS:
            f.append(f"effect:{e.get('id') if isinstance(e, dict) else e!r}")
            continue
        specs, scope = EFFECTS[e["id"]]
        f += _params({k: v for k, v in e.items() if k != "scope"}, specs, f"effect:{e['id']}")
        if e.get("scope") != scope:
            f.append(f"effect:{e['id']}:scope")
        if e["id"] == "roll_penalty" and e.get("target") in core and e.get("value") != -1:
            f.append("effect:roll_penalty:core_value")    # on a class-core discipline only -1
    beats = rec["beats"]
    if not isinstance(beats, list) or len(beats) > 3 or len(set(beats)) != len(beats) or any(b not in BEATS for b in beats):
        f.append("beats")
    m = rec["mitigation"]
    if m is not None:
        if not isinstance(m, dict) or m.get("by") not in MITIGATIONS:
            f.append("mitigation")
        else:
            f += _params({k: v for k, v in m.items() if k != "by"}, MITIGATIONS[m["by"]], "mitigation")
    cap = rec["cap"]
    if not isinstance(cap, dict) or set(cap) != set(CAP) or any(not _param_ok(("int",) + CAP[k], cap[k]) for k in CAP):
        f.append("cap")
    if not isinstance(rec["burden"], int) or isinstance(rec["burden"], bool) or not 0 < rec["burden"] <= BURDEN_HARD_MAX:
        f.append("burden")
    p = rec["presentation"]
    if not isinstance(p, dict) or set(p) != {"name", "reveal", "variants"}:
        f.append("presentation")
    else:
        if not isinstance(p["name"], str) or not 1 <= len(p["name"]) <= NAME_MAX:
            f.append("presentation:name")
        if not isinstance(p["reveal"], str) or not 1 <= len(p["reveal"]) <= LINE_MAX:
            f.append("presentation:reveal")
        v = p["variants"]
        if not isinstance(v, list) or not 3 <= len(v) <= 6 or any(not isinstance(x, str) or not 1 <= len(x) <= LINE_MAX for x in v) \
                or len(set(v)) != len(v):
            f.append("presentation:variants")
    return f


# ---------- what it does, in mechanical terms (the disclosure; owner ruling 4) ----------

def _pct(pm: int) -> str:
    return f"{pm / 10:g}%"


def _name(d: str) -> str:
    return d.replace("_", " ")


def mechanics_text(rec: dict) -> str:
    """The weakness in plain mechanical terms, written by code from the record (never by a model). The projector checks a
    disclosure carries exactly this text, so a material disadvantage can never be hidden behind misleading wording."""
    t = rec["trigger"]
    when = {"on_skill": lambda: f"each time you roll {_name(t['skill'])}",
            "on_situation": lambda: f"each scene with {_name(t['tag'])}",
            "on_time": lambda: f"at each {_name(t['marker'])}",
            "on_band": lambda: f"each {_name(t['band'])} roll" + (f" in {_name(t['skill'])}" if t.get("skill") else "")}[t["id"]]()
    parts = []
    for e in rec["effects"]:
        parts.append({"roll_penalty": lambda: f"{e.get('value')} to {_name(e.get('target', ''))} rolls",
                      "tell": lambda: f"you can be {'seen' if e.get('sense') == 'sight' else 'heard' if e.get('sense') == 'sound' else 'smelled'} "
                                      f"across the place for {e.get('minutes')} minutes (stealth -2)",
                      "quirk_condition": lambda: f"{_name(e.get('condition', ''))} for {e.get('minutes')} minutes (no harm)",
                      "time_cost": lambda: f"{e.get('minutes')} minutes lost",
                      "price_shift": lambda: f"{_name(e.get('merchants', ''))} merchants charge you {e.get('pct')}% more",
                      "social_shift": lambda: f"{_name(e.get('audience', ''))} take a worse first impression of you",
                      "misfire": lambda: f"a {_pct(e.get('chance_pm', 0))} chance a {_name(e.get('target', ''))} attempt misfires "
                                         f"({_name(e.get('result', ''))})"}[e["id"]]())
    m = rec["mitigation"]
    mit = ""
    if m:
        mit = {"rank": lambda: f" Halved once your {_name(m['discipline'])} reaches rank {m['rank']}.",
               "item": lambda: f" Halved while you carry a {_name(m['tag'])}.",
               "situation": lambda: f" Halved during {_name(m['tag'])}."}[m["by"]]()
    cap = rec["cap"]
    return (f"{_pct(t['chance_pm'])} chance {when}: " + "; ".join(parts) + "." + mit
            + f" At most {cap['max_per_day']} times a day, at least {cap['min_gap_minutes']} minutes apart."
            + " Permanent; it never blocks a skill or an ability.")


def fingerprint(rec: dict) -> tuple:
    """Structure, not prose (§5.4.3 rule 8): trigger id and its enum, effect ids and their enums, chances bucketed."""
    t = rec["trigger"]
    tkey = t.get("skill") or t.get("tag") or t.get("marker") or t.get("band")
    effs = tuple(sorted((e["id"], e.get("target") or e.get("sense") or e.get("condition") or e.get("audience")
                         or e.get("merchants") or "", e.get("value", 0)) for e in rec["effects"]))
    return (t["id"], tkey, t["chance_pm"] // 250, effs)


# ---------- the composition validator (tunables; not replayed) ----------

WT = json.loads((ROOT / "rules" / "weakness.json").read_text())


def _p_ge(k: int) -> float:
    return sum(1 for a in range(1, 7) for b in range(1, 7) if a + b >= k) / 36


def roll_drop(value: int) -> float:
    """The largest drop, in percentage points, a `value` (negative) modifier makes in the chance a 2d6 roll is not a
    failure, over every base modifier a roll can carry (-6..+6). Exact, from the band table."""
    return 100 * max(_p_ge(SUCCESS_AT - m) - _p_ge(SUCCESS_AT - m - value) for m in range(-6, 7))


def _trigger_rate(t: dict) -> float:
    """Expected fraction of turns on which the trigger condition holds (before its chance)."""
    if t["id"] == "on_skill":
        return WT["skill_roll_rate"].get(t["skill"], WT["skill_roll_rate"]["default"])
    if t["id"] == "on_situation":
        return WT["situation_rate"][t["tag"]]
    if t["id"] == "on_time":
        return WT["marker_rate"][t["marker"]]
    base = WT["skill_roll_rate"].get(t["skill"], WT["skill_roll_rate"]["default"]) if t.get("skill") else WT["roll_rate"]
    return base * WT["band_share"][t["band"]]


def fires_per_100(rec: dict) -> float:
    return 100 * _trigger_rate(rec["trigger"]) * rec["trigger"]["chance_pm"] / 1000


def _weight(e: dict) -> float:
    w = WT["effect_weights"]
    return {"roll_penalty": lambda: w["roll_penalty_per_point"] * abs(e["value"]),
            "tell": lambda: w["tell"] + w["tell_per_30_minutes"] * e["minutes"] / 30,
            "quirk_condition": lambda: w["quirk_condition"] + w["quirk_per_120_minutes"] * e["minutes"] / 120,
            "time_cost": lambda: w["time_cost_per_10_minutes"] * e["minutes"] / 10,
            "price_shift": lambda: w["price_shift_per_5_pct"] * e["pct"] / 5,
            "social_shift": lambda: w["social_shift"],
            "misfire": lambda: w["misfire"] * e["chance_pm"] / 200}[e["id"]]()


def burden(rec: dict) -> int:
    """The severity budget used, in centi-units: expected fires per 100 turns times the summed effect weights."""
    return int(round(100 * fires_per_100(rec) * sum(_weight(e) for e in rec["effects"])))


def drops(rec: dict) -> dict:
    """Per discipline: (average, conditional) drop in percentage points of the not-a-failure chance. Conditional is
    while the trigger condition holds; average is over the reference play mix. Penalties apply to the triggering roll
    (on_skill) or to rolls made while the situation or time marker holds."""
    t, out = rec["trigger"], {}
    for e in rec["effects"]:
        if e["id"] not in ROLL_EFFECTS:
            continue
        if t["id"] == "on_skill" and t["skill"] != e["target"]:
            continue                                   # refused by `validate` (a penalty on a roll that did not trigger)
        hit = t["chance_pm"] / 1000
        if e["id"] == "roll_penalty":
            cond = hit * roll_drop(e["value"])
        else:
            cond = hit * e["chance_pm"] / 1000 * 100 * _p_ge(SUCCESS_AT - 6)
        avg = cond if t["id"] == "on_skill" else cond * _trigger_rate(t)
        a, c = out.get(e["target"], (0.0, 0.0))
        out[e["target"]] = (a + avg, c + cond)
    return out


def validate(rec: dict, core: list | None = None, history: list | None = None) -> list:
    """Every rule a composed weakness must pass before disclosure (owner rulings 3, 4; §5.4.3). `core`: the bound class's
    core disciplines ([] for a classless character). `history`: fingerprints of earlier weaknesses on the account."""
    f = check_bounds(rec)
    if f:
        return f
    core = list(core or [])
    if sorted(rec["core"]) != sorted(core):
        f.append("core_mismatch")
    t = rec["trigger"]
    for e in rec["effects"]:
        if e["id"] in ROLL_EFFECTS and t["id"] == "on_band":
            f.append(f"{e['id']}:band_trigger")        # a roll term needs a roll it applies to
        if e["id"] in ROLL_EFFECTS and t["id"] == "on_skill" and t["skill"] != e["target"]:
            f.append(f"{e['id']}:untriggered_target")
    fires = fires_per_100(rec)
    if fires <= 0:
        f.append("not_meaningful:never_fires")
    if fires > WT["fires_per_100_turns_max"]:
        f.append(f"too_frequent:{fires:.1f}")         # the same joke cannot fire every turn
    b = burden(rec)
    lo, hi = WT["burden_band"]
    if rec["burden"] != b:
        f.append(f"burden_stated:{rec['burden']}!={b}")
    if b < 100 * lo:
        f.append(f"not_meaningful:burden {b / 100:.2f}")
    if b > 100 * hi:
        f.append(f"unbounded:burden {b / 100:.2f}")
    for d, (avg, cond) in drops(rec).items():
        if d in core and avg > WT["core_drop_max_pp"]:
            f.append(f"class_breaking:{d} {avg:.1f}pp")
        if cond > WT["any_drop_max_pp"]:
            f.append(f"character_breaking:{d} {cond:.1f}pp")
    m = rec["mitigation"]
    if m and m["by"] == "rank" and not any(e.get("target") == m["discipline"] for e in rec["effects"]) \
            and t.get("skill") != m["discipline"]:
        f.append("mitigation:unrelated")
    if history and fingerprint(rec) in {tuple(x) if isinstance(x, list) else x for x in history}:
        f.append("not_novel")
    from . import prose as PR
    from . import security as SEC
    p = rec["presentation"]
    for line in [p["name"], p["reveal"], *p["variants"]]:      # prose is data: no protocol tags, no canon ids, no codes
        clean, flags = SEC.clean_input(line)
        if flags or clean != line or PR.ID_RE.search(line) or "§" in line:
            f.append("presentation:screen")
            break
    return f


# ---------- firing: deterministic, capped, rotating (consistent over time and varied) ----------

def draw_pm(seed: str, wid: str, key) -> int:
    """A per-mille draw keyed by the weakness and the event it would attach to: a retried turn reproduces it."""
    return DSC.draw_index(f"{seed}:weakness:{wid}:{key}", 1000)


def matches(rec: dict, ctx: dict) -> bool:
    t = rec["trigger"]
    if t["id"] == "on_skill":
        return ctx.get("skill") == t["skill"]
    if t["id"] == "on_situation":
        return t["tag"] in (ctx.get("tags") or ())
    if t["id"] == "on_time":
        return t["marker"] in (ctx.get("markers") or ())
    return ctx.get("band") == t["band"] and (not t.get("skill") or ctx.get("skill") == t["skill"])


def mitigated(rec: dict, pc: dict, ctx: dict) -> bool:
    m = rec["mitigation"]
    if not m:
        return False
    if m["by"] == "rank":
        return DSC.rank(pc, m["discipline"]) >= m["rank"]
    if m["by"] == "item":
        return m["tag"] in (ctx.get("items") or ())
    return m["tag"] in (ctx.get("tags") or ())


def cap_allows(rec: dict, log: dict | None, t: int) -> bool:
    if not log:
        return True
    cap = rec["cap"]
    if t - log["last_t"] < cap["min_gap_minutes"]:
        return False
    return not (log["day"] == t // 1440 and log["n"] >= cap["max_per_day"])


def next_beat(rec: dict, log: dict | None) -> int | None:
    """The next beat in rotation: never the same one twice running while there are two or more."""
    n = len(rec["beats"])
    if not n:
        return None
    last = (log or {}).get("beat")
    return 0 if last is None else (last + 1) % n


def next_variant(rec: dict, log: dict | None) -> int:
    last = (log or {}).get("variant")
    return 0 if last is None else (last + 1) % len(rec["presentation"]["variants"])


def should_fire(rec: dict, pc: dict, ctx: dict, seed: str, key, t: int) -> bool:
    """Does the weakness fire now: the trigger matches, the frequency cap allows it, and the keyed draw is under the
    chance (halved by a met mitigation)."""
    if not matches(rec, ctx) or not cap_allows(rec, pc.get("weakness_log"), t):
        return False
    chance = rec["trigger"]["chance_pm"] // (2 if mitigated(rec, pc, ctx) else 1)
    return draw_pm(seed, rec["id"], key) < chance


def log_after(rec: dict, log: dict | None, t: int) -> dict:
    day = t // 1440
    n = (log["n"] if log and log["day"] == day else 0) + 1
    return {"day": day, "n": n, "last_t": t, "beat": next_beat(rec, log), "variant": next_variant(rec, log)}
