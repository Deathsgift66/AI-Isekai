"""Metrics of a settlement's off-screen life, for owner decision D2 (absent_town_catchup_v1 section 5.2).

D2 asks that an absence of N years lives N years: births, deaths, marriages, economics and deadlines all progress. The
acceptance test compares a candidate catch-up kernel against the reference, today's daily kernel
(`offscreen.advance_daily`, called uncapped), on the same seeded towns over 1, 5 and 20 years, metric by metric:

* counts over the span: deaths, births, weddings, newcomers, successions, illness onsets, graduations, stalls opened;
* the town at the end: alive, children, partnered share of living adults, mean age, improvements per trader, faction
  treasury, offices held, laws in force;
* distributions: age at death, ages of the living, trader coin at the end.

Counts and end values are compared by Welch's z on the means across seeds, with abs(z) < 3.3 (two-sided alpha about
0.001) and abs(mean difference) <= max(10% of the reference mean, 0.25 of the reference sd); distributions by the
two-sample Kolmogorov-Smirnov D against its critical value at alpha 0.001. A rate is reported with its Wilson 95%
interval.

Everything here reads the event log and canon only (the oracle never asks the kernel what it did), and nothing here
is replayed: this module is outside project.REPLAY_CODE."""
from __future__ import annotations

import math
import statistics

from . import calendar as cal

COUNTS = ("deaths", "births", "weddings", "newcomers", "successions", "onsets", "graduations", "stalls")
LEVELS = ("alive", "children", "partnered_share", "mean_age", "improvements_per_trader", "treasury", "offices", "laws")
SHAPES = ("age_at_death", "ages", "trader_coin")
KS_C = {0.05: 1.358, 0.01: 1.628, 0.001: 1.949}          # c(alpha) for the two-sample KS critical value


def folk_of(state: dict, town: str) -> set:
    """Everyone the town's off-screen life simulates or has simulated: the living and the dead whose home is there."""
    from .consistency import home_town
    return {k for k, e in state["entities"].items() if e.get("type") == "npc" and home_town(state, k) == town}


def town_metrics(events: list[dict], state: dict, town: str, seed, day: int | None = None) -> dict:
    """The section 5.2 metrics of `town` over `events` (a catch-up's events, in order) and the state after them."""
    from . import factions as FAC
    from .lifecourse import age
    from .offscreen import _sells
    ents = state["entities"]
    folk = folk_of(state, town)
    day = cal.day(state["clock"]) if day is None else day
    life = lambda step: [e for e in events if e["kind"] == "life" and e["payload"].get("step") == step  # noqa: E731
                         and e["payload"].get("entity") in folk]
    died = {e["payload"]["entity"]: e for e in events if e["kind"] == "status_change" and e["payload"].get("to") == "dead"
            and e["payload"]["entity"] in folk}
    agenda = lambda kind, step: sum(1 for e in events if e["kind"] == "agenda" and e["payload"].get("agenda") == kind  # noqa: E731
                                    and e["payload"].get("step") == step and e["payload"].get("entity") in folk)
    alive = sorted(k for k in folk if ents[k].get("status", "alive") == "alive")
    adults = [k for k in alive if ents[k].get("role") != "child"]
    partnered = [k for k in adults if ents[k].get("partner") and ents.get(ents[k]["partner"], {}).get("status", "alive") == "alive"]
    traders = [k for k in alive if _sells(ents[k].get("role"))]
    ages = [age(ents[k], seed, day) for k in alive]
    factions = [k for k, e in ents.items() if e.get("type") == "faction" and _home(state, e) == town]
    t = ents.get(town, {})
    return {
        "deaths": len(died),
        "births": len(life("birth")),
        "weddings": agenda("court", "complete"),
        "newcomers": sum(1 for e in events if e["kind"] == "create_entity" and e["payload"]["entity"].get("type") == "npc"
                         and e["payload"]["entity"].get("arrived_day") is not None and e["payload"]["entity"]["id"] in folk),
        "successions": sum(1 for e in events if e["kind"] == "succession"),
        "onsets": len(life("onset")),
        "graduations": len(life("graduated")) + len(life("took_trade")),
        "stalls": agenda("open_stall", "complete"),
        "alive": len(alive),
        "children": sum(1 for k in alive if ents[k].get("role") == "child"),
        "partnered_share": len(partnered) / len(adults) if adults else 0.0,
        "mean_age": statistics.fmean(ages) if ages else 0.0,
        "improvements_per_trader": statistics.fmean(len(ents[k].get("improvements") or []) for k in traders) if traders else 0.0,
        "treasury": sum(FAC.defaults(ents[f] | {"_town": town}, seed)["treasury"] for f in factions),   # canon, else its seeded start
        "offices": len(t.get("offices") or {}),
        "laws": len(t.get("laws") or []),
        "age_at_death": [age(ents[k], seed, cal.day(e["t_start"])) for k, e in sorted(died.items())],
        "ages": ages,
        "trader_coin": [(ents[k].get("inventory") or {}).get("copper", 0) for k in traders],
    }


def _home(state: dict, faction: dict) -> str | None:
    from .consistency import settlement_of
    return settlement_of(state, faction.get("home_loc"))


# ----------------------------------------------------------------------------- statistics

def welch_z(a: list[float], b: list[float]) -> float:
    """Welch's statistic for a difference of means (b minus a), 0 when both samples are constant and equal."""
    if len(a) < 2 or len(b) < 2:
        raise ValueError("Welch's z needs at least two values per sample")
    va, vb = statistics.variance(a), statistics.variance(b)
    se = math.sqrt(va / len(a) + vb / len(b))
    diff = statistics.fmean(b) - statistics.fmean(a)
    if se == 0:
        return 0.0 if diff == 0 else math.copysign(math.inf, diff)
    return diff / se


def ks_d(a: list[float], b: list[float]) -> float:
    """The two-sample Kolmogorov-Smirnov statistic: the largest gap between the two empirical distribution functions."""
    if not a or not b:
        return 0.0 if not a and not b else 1.0
    xs = sorted(set(a) | set(b))
    sa, sb = sorted(a), sorted(b)
    import bisect
    return max(abs(bisect.bisect_right(sa, x) / len(sa) - bisect.bisect_right(sb, x) / len(sb)) for x in xs)


def ks_critical(n: int, m: int, alpha: float = 0.001) -> float:
    return KS_C[alpha] * math.sqrt((n + m) / (n * m))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """The Wilson score interval for a rate k/n (95% by default)."""
    if n == 0:
        return (0.0, 1.0)
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, mid - half), min(1.0, mid + half))


def consistent(ref: list[dict], cand: list[dict], z_max: float = 3.3, alpha: float = 0.001) -> dict:
    """Per metric: {"ok", "stat", "limit", "ref_mean", "cand_mean"} under the section 5.2 tolerances. `ref` and `cand` are
    lists of town_metrics() results, one per seed."""
    out = {}
    for m in COUNTS + LEVELS:
        a, b = [float(r[m]) for r in ref], [float(c[m]) for c in cand]
        z = welch_z(a, b)
        ma, sa = statistics.fmean(a), statistics.pstdev(a)
        close = abs(statistics.fmean(b) - ma) <= max(0.10 * abs(ma), 0.25 * sa)
        out[m] = {"ok": abs(z) < z_max and close, "stat": z, "limit": z_max, "ref_mean": ma, "cand_mean": statistics.fmean(b)}
    for m in SHAPES:
        a, b = [x for r in ref for x in r[m]], [x for c in cand for x in c[m]]
        if len(a) < 2 or len(b) < 2:                   # too few values to compare a shape (their count is judged above)
            out[m] = {"ok": True, "stat": None, "limit": None, "ref_mean": None, "cand_mean": None}
            continue
        d = ks_d(a, b)
        lim = ks_critical(len(a), len(b), alpha)
        out[m] = {"ok": d < lim, "stat": d, "limit": lim,
                  "ref_mean": statistics.fmean(a) if a else 0.0, "cand_mean": statistics.fmean(b) if b else 0.0}
    return out


# ----------------------------------------------------------------------------- the reference arm

def reference(state: dict, region: dict, town: str, days: int, seed, pc: str | None = None, culture: str = "harrow",
              turn: int = 0, recorded_at: str = "") -> tuple[dict, list[dict]]:
    """Today's daily kernel over `days`, uncapped, applied as one batch: (state after, events). The reference arm of the
    D2 consistency test; it does not move the town's `sim_day` (the caller's sync does)."""
    from . import offscreen as OFF
    d0 = cal.day(state["clock"]) if state["entities"].get(town, {}).get("sim_day") is None else state["entities"][town]["sim_day"]
    props, _ = OFF.advance_daily(state, region, town, d0, d0 + days, seed, pc=pc, culture=culture)
    st, evs, _ = OFF.apply_batch(state, props, turn, recorded_at)
    return st, evs
