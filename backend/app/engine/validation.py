"""Scoring utilities: Brier, log loss, calibration bins, Brier skill score vs a reference forecast,
Wilson intervals, and the multiple-testing bar (Bonferroni) used when many model variants are tried."""
import math

import numpy as np
from scipy.stats import norm

EPS = 1e-12


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def log_loss(p, y):
    p = np.clip(np.asarray(p, float), EPS, 1 - EPS); y = np.asarray(y, float)
    return float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))


def brier_skill(p, y, ref):
    """1 - Brier(model)/Brier(reference). Reference = base-rate (or market-implied) forecast. >0 beats reference."""
    b0 = brier(ref, y)
    return float(1 - brier(p, y) / b0) if b0 > 0 else float("nan")


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    ph = k / n
    d = 1 + z * z / n
    c = ph + z * z / (2 * n)
    m = z * math.sqrt(ph * (1 - ph) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def calibration_bins(p, y, n_bins=10):
    p, y = np.asarray(p, float), np.asarray(y, float)
    edges = np.linspace(0, 1, n_bins + 1)
    rows = []
    for i in range(n_bins):
        hi_incl = i == n_bins - 1
        m = (p >= edges[i]) & ((p <= edges[i + 1]) if hi_incl else (p < edges[i + 1]))
        n = int(m.sum())
        if n == 0:
            continue
        k = int(y[m].sum()); lo, hi = wilson(k, n)
        rows.append({"bin": f"{edges[i]:.1f}-{edges[i+1]:.1f}", "n": n, "mean_forecast": float(p[m].mean()),
                     "observed": k / n, "ci_low": lo, "ci_high": hi})
    return rows


def calibration_error(rows):
    tot = sum(r["n"] for r in rows)
    return float(sum(r["n"] * abs(r["mean_forecast"] - r["observed"]) for r in rows) / tot) if tot else float("nan")


def bonferroni_threshold(alpha, n_tests):
    return alpha / max(1, n_tests)


def t_stat_diff(brier_a_terms, brier_b_terms):
    """Paired t statistic for per-forecast squared-error differences (model A vs B)."""
    d = np.asarray(brier_a_terms, float) - np.asarray(brier_b_terms, float)
    if len(d) < 3 or d.std(ddof=1) == 0:
        return float("nan")
    return float(d.mean() / (d.std(ddof=1) / math.sqrt(len(d))))


def p_from_t(t):
    return float(2 * (1 - norm.cdf(abs(t))))


def summarize(p, y, ref=None):
    p, y = np.asarray(p, float), np.asarray(y, float)
    rows = calibration_bins(p, y)
    out = {"n": int(len(p)), "brier": brier(p, y), "log_loss": log_loss(p, y),
           "calibration_error": calibration_error(rows), "base_rate": float(y.mean())}
    if ref is None:
        ref = np.full_like(p, y.mean())
    out["brier_skill_vs_ref"] = brier_skill(p, y, ref)
    return out
