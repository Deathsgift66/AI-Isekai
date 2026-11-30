"""Inter-rater agreement and interval statistics for the blind human evaluation (Audit 27). Stdlib only.

    python3 benchmarks/narration_eval/rubrics/agreement.py ratings.jsonl [--metric ordinal] [--json out.json]
    python3 benchmarks/narration_eval/rubrics/agreement.py --discrimination 41 60     # 41 correct of 60 guesses

ratings.jsonl: one JSON object per line: {"item": "B0001", "rater": "r1", "dimension": "dialogue", "score": 4}.
Missing ratings are fine (an item need not be rated by everybody); an item needs at least two ratings to count.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

METRICS = ("nominal", "ordinal", "interval")

# How to read alpha (Krippendorff's own guidance): >= 0.800 reliable; 0.667-0.800 tentative; below 0.667 do not use
# the dimension for conclusions until the rubric is revised and the raters recalibrated.
ALPHA_RELIABLE, ALPHA_TENTATIVE = 0.800, 0.667


def krippendorff_alpha(units: list[list[float]], metric: str = "ordinal") -> float | None:
    """units: for each rated item, the list of scores it received (any number of raters). Returns alpha, or None when
    it is undefined (no pairable values, or every value identical so there is no expected disagreement)."""
    if metric not in METRICS:
        raise ValueError(f"metric must be one of {METRICS}")
    units = [list(u) for u in units if len(u) >= 2]
    values = sorted({v for u in units for v in u})
    idx = {v: i for i, v in enumerate(values)}
    k = len(values)
    if k < 2:
        return None if not units else None
    o = [[0.0] * k for _ in range(k)]
    for u in units:
        m = len(u)
        for i in range(m):
            for j in range(m):
                if i != j:
                    o[idx[u[i]]][idx[u[j]]] += 1.0 / (m - 1)
    n_c = [sum(row) for row in o]
    n = sum(n_c)
    if n <= 1:
        return None

    def delta2(a: int, b: int) -> float:
        if a == b:
            return 0.0
        if metric == "nominal":
            return 1.0
        if metric == "interval":
            return (values[a] - values[b]) ** 2
        lo, hi = min(a, b), max(a, b)
        return (sum(n_c[lo:hi + 1]) - (n_c[lo] + n_c[hi]) / 2) ** 2

    d_o = sum(o[c][d] * delta2(c, d) for c in range(k) for d in range(k))
    d_e = sum(n_c[c] * n_c[d] * delta2(c, d) for c in range(k) for d in range(k)) / (n - 1)
    if d_e == 0:
        return None
    return 1.0 - d_o / d_e


def alpha_bootstrap_ci(units: list[list[float]], metric: str = "ordinal", reps: int = 1000, seed: int = 0,
                       level: float = 0.95) -> tuple[float, float] | None:
    """Percentile bootstrap over items (deterministic for a given seed)."""
    units = [u for u in units if len(u) >= 2]
    if len(units) < 4:
        return None
    rng = random.Random(f"alpha:{seed}")
    out = []
    for _ in range(reps):
        a = krippendorff_alpha([units[rng.randrange(len(units))] for _ in units], metric)
        if a is not None:
            out.append(a)
    if len(out) < reps // 2:
        return None
    out.sort()
    lo = out[int((1 - level) / 2 * (len(out) - 1))]
    hi = out[int((1 + level) / 2 * (len(out) - 1))]
    return round(lo, 3), round(hi, 3)


def wilson(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson score interval for a proportion (use for 'share of samples rated 4 or 5', discrimination accuracy, ...)."""
    if n <= 0:
        return (0.0, 1.0)
    p = successes / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return max(0.0, centre - half), min(1.0, centre + half)


def binom_two_sided(successes: int, n: int, p0: float = 0.5) -> float:
    """Exact two-sided binomial test p-value (sum of outcomes no more likely than the observed one)."""
    pmf = [math.comb(n, i) * p0 ** i * (1 - p0) ** (n - i) for i in range(n + 1)]
    return min(1.0, sum(x for x in pmf if x <= pmf[successes] * (1 + 1e-9)))


def required_n_for_proportion(half_width: float, p: float = 0.5, z: float = 1.96) -> int:
    """Planning size: samples needed so a Wilson/normal interval around p has about this half-width."""
    return math.ceil(z * z * p * (1 - p) / (half_width ** 2))


def load_ratings(path: str | Path) -> list[dict]:
    return [json.loads(x) for x in Path(path).read_text().splitlines() if x.strip()]


def analyse_ratings(ratings: list[dict], metric: str = "ordinal", seed: int = 0) -> dict:
    by_dim: dict[str, dict[str, dict[str, float]]] = defaultdict(lambda: defaultdict(dict))
    for r in ratings:
        by_dim[r["dimension"]][r["item"]][r["rater"]] = r["score"]
    out = {"metric": metric, "dimensions": {}}
    for dim, items in sorted(by_dim.items()):
        units = [list(v.values()) for v in items.values()]
        a = krippendorff_alpha(units, metric)
        spread = [(item, max(v.values()) - min(v.values())) for item, v in sorted(items.items()) if len(v) >= 2]
        scores = [s for v in items.values() for s in v.values()]
        hi = sum(1 for s in scores if s >= 4)
        lo_, hi_ = wilson(hi, len(scores))
        out["dimensions"][dim] = {
            "items": len(items), "ratings": len(scores),
            "alpha": None if a is None else round(a, 3),
            "alpha_ci95": alpha_bootstrap_ci(units, metric, seed=seed),
            "reading": "undefined" if a is None else ("reliable" if a >= ALPHA_RELIABLE else "tentative" if a >= ALPHA_TENTATIVE else "NOT reliable: recalibrate"),
            "mean_score": round(sum(scores) / len(scores), 3) if scores else None,
            "share_rated_4_or_5": round(hi / len(scores), 3) if scores else None,
            "share_4_or_5_wilson95": (round(lo_, 3), round(hi_, 3)),
            "persistent_disagreement_items": [i for i, s in spread if s >= 2][:20],
        }
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("ratings", nargs="?")
    ap.add_argument("--metric", choices=METRICS, default="ordinal")
    ap.add_argument("--json")
    ap.add_argument("--discrimination", nargs=2, type=int, metavar=("CORRECT", "TOTAL"),
                    help="AI-vs-human guess accuracy against chance (0.5) with Wilson interval and exact test")
    a = ap.parse_args(argv)
    if a.discrimination:
        c, n = a.discrimination
        lo, hi = wilson(c, n)
        print(json.dumps({"accuracy": round(c / n, 3), "wilson95": [round(lo, 3), round(hi, 3)],
                          "p_vs_chance": round(binom_two_sided(c, n), 4)}, indent=2))
        return 0
    if not a.ratings:
        ap.error("ratings file required")
    rep = analyse_ratings(load_ratings(a.ratings), a.metric)
    text = json.dumps(rep, indent=2)
    if a.json:
        Path(a.json).write_text(text + "\n")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
