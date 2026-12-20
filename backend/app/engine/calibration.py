"""Isotonic probability calibration (pool-adjacent-violators), applied only when it is *approved*:
enough settled forecasts AND out-of-sample Brier improvement. Otherwise probabilities pass through unchanged.
Calibration never targets a colour threshold; it is fitted to outcomes only."""
import numpy as np


def fit_isotonic(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    order = np.argsort(p)
    p, y = p[order], y[order]
    vals, wts, xs = list(y), [1.0] * len(y), list(p)
    i = 0
    blocks = [[v, w, x, x] for v, w, x in zip(vals, wts, xs)]  # value, weight, xmin, xmax
    out = []
    for b in blocks:
        out.append(b)
        while len(out) > 1 and out[-2][0] > out[-1][0]:
            b2, b1 = out.pop(), out.pop()
            w = b1[1] + b2[1]
            out.append([(b1[0] * b1[1] + b2[0] * b2[1]) / w, w, b1[2], b2[3]])
    xk, yk = [], []
    for v, w, lo, hi in out:
        xk += [(lo + hi) / 2]; yk += [v]
    return np.array(xk), np.clip(np.array(yk), 0.0, 1.0)


def apply_isotonic(x_knots, y_knots, p):
    if len(x_knots) == 0:
        return p
    return float(np.interp(p, x_knots, y_knots))


def brier(p, y):
    p, y = np.asarray(p, float), np.asarray(y, float)
    return float(np.mean((p - y) ** 2))


def fit_and_assess(p, y, min_n=300, holdout_frac=0.3, seed=0):
    """Fit on a chronological-first portion, assess on the later portion. Approve only if Brier improves
    out of sample by a margin and n >= min_n. Returns (knots_x, knots_y, report)."""
    p, y = np.asarray(p, float), np.asarray(y, float)
    n = len(p)
    rep = {"n": n, "approved": False}
    if n < min_n:
        rep["reason"] = f"n={n} < {min_n}"
        return np.array([]), np.array([]), rep
    cut = int(n * (1 - holdout_frac))
    xk, yk = fit_isotonic(p[:cut], y[:cut])
    before = brier(p[cut:], y[cut:])
    after = brier(np.interp(p[cut:], xk, yk), y[cut:])
    rep.update(brier_before=before, brier_after=after)
    if after < before - 1e-4:
        xk, yk = fit_isotonic(p, y)  # refit on all data once validated
        rep["approved"] = True
        return xk, yk, rep
    rep["reason"] = "no out-of-sample improvement"
    return np.array([]), np.array([]), rep
