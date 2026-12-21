"""Seeded Monte Carlo. Parameter uncertainty is integrated: every simulation draws (log lam_h, log lam_a)
from the fitted bivariate normal, samples a Dixon-Coles scoreline, splits goals into halves with a
per-simulation second-half share, and draws bookings from a Negative Binomial. All seven categories are read
from the SAME simulated matches, so categories are mutually consistent by construction."""
import hashlib

import numpy as np
from scipy.special import gammaln

from .bookings import sample_bookings
from .halves import draw_shares
from .goals import MAX_GOALS, markets_from_matrix, scoreline_matrix

G = MAX_GOALS + 1


def seed_for(home_id, away_id, match_date, model_version, base_seed):
    """Identity-based seed: depends on the match and model, never on fixture source or row id."""
    h = hashlib.sha256(f"{home_id}|{away_id}|{match_date}|{model_version}|{base_seed}".encode()).digest()
    return int.from_bytes(h[:4], "big") & 0x7FFFFFFF  # fits a signed 32-bit DB integer


def _sample_scorelines(lam_h, lam_a, rho, rng, mean_matrix_acc):
    g = np.arange(G)
    ph = np.exp(g[None, :] * np.log(lam_h)[:, None] - lam_h[:, None] - gammaln(g + 1)[None, :])
    pa = np.exp(g[None, :] * np.log(lam_a)[:, None] - lam_a[:, None] - gammaln(g + 1)[None, :])
    M = ph[:, :, None] * pa[:, None, :]
    lo = np.maximum(-1 / lam_h, -1 / lam_a) + 1e-6
    hi = np.minimum(1.0, 1 / (lam_h * lam_a)) - 1e-6
    r = np.clip(rho, lo, hi)
    M[:, 0, 0] *= 1 - lam_h * lam_a * r
    M[:, 0, 1] *= 1 + lam_h * r
    M[:, 1, 0] *= 1 + lam_a * r
    M[:, 1, 1] *= 1 - r
    flat = np.clip(M.reshape(len(lam_h), -1), 0, None)
    flat /= flat.sum(1, keepdims=True)
    mean_matrix_acc += flat.sum(0).reshape(G, G)
    cum = flat.cumsum(1)
    u = rng.random(len(lam_h))[:, None]
    idx = np.minimum((cum < u).sum(1), G * G - 1)
    return idx // G, idx % G


def simulate(*, loglam_mean, loglam_cov, rho, extra_log_sd=0.0, share_home=None, share_away=None,
             bookings=None, n_sims=50000, seed=1, chunk=10000):
    """share_*: (mean, concentration) or None. bookings: dict(mu_home, mu_away, alpha) or None."""
    rng = np.random.default_rng(seed)
    cov = np.array(loglam_cov, float) + (extra_log_sd ** 2) * np.eye(2)
    L = np.linalg.cholesky(cov + 1e-12 * np.eye(2))
    out = {k: [] for k in ("hg", "ag", "h2", "a2", "bh", "ba")}
    acc = np.zeros((G, G))
    done = 0
    while done < n_sims:
        m = min(chunk, n_sims - done)
        z = rng.standard_normal((m, 2)) @ L.T
        lam = np.exp(np.asarray(loglam_mean)[None, :] + z)
        hg, ag = _sample_scorelines(lam[:, 0], lam[:, 1], rho, rng, acc)
        out["hg"].append(hg); out["ag"].append(ag)
        if share_home is not None:
            sh = draw_shares(rng, *share_home, m); sa = draw_shares(rng, *share_away, m)
            out["h2"].append(rng.binomial(hg, sh)); out["a2"].append(rng.binomial(ag, sa))
        if bookings is not None:
            a = bookings["alpha"]
            # small lognormal uncertainty on the mean (factor estimation error)
            ju = np.exp(rng.normal(0, bookings.get("mean_log_sd", 0.08), (m, 2)) - 0.5 * bookings.get("mean_log_sd", 0.08) ** 2)
            out["bh"].append(sample_bookings(rng, bookings["mu_home"] * ju[:, 0], a, m))
            out["ba"].append(sample_bookings(rng, bookings["mu_away"] * ju[:, 1], a, m))
        done += m
    sims = {k: np.concatenate(v) for k, v in out.items() if v}
    sims["mixture_matrix"] = acc / n_sims
    return sims


def _p(mask):
    p = float(mask.mean())
    return p, float(np.sqrt(max(p * (1 - p), 1e-12) / len(mask)))


def markets_from_sims(sims):
    """Returns {key: (value, sim_se)}; keys absent when the underlying simulation is absent."""
    hg, ag = sims["hg"], sims["ag"]
    tot = hg + ag
    res = {}
    res["p_home_win"] = _p(hg > ag); res["p_away_win"] = _p(hg < ag); res["p_draw"] = _p(hg == ag)
    res["p_0_0"] = _p((hg == 0) & (ag == 0))
    res["p_btts_yes"] = _p((hg > 0) & (ag > 0)); res["p_btts_no"] = _p(~((hg > 0) & (ag > 0)))
    n = len(hg)
    for nm, arr in (("home", hg), ("away", ag)):
        res[f"exp_{nm}_goals"] = (float(arr.mean()), float(arr.std() / np.sqrt(n)))
        for k in (1, 2, 3):
            res[f"p_{nm}_ge{k}"] = _p(arr >= k)
    res["exp_total_goals"] = (float(tot.mean()), float(tot.std() / np.sqrt(n)))
    for t in range(5):
        res[f"p_over_{t}_5"] = _p(tot > t); res[f"p_under_{t}_5"] = _p(tot <= t)
    if "h2" in sims:
        t2 = sims["h2"] + sims["a2"]
        res["exp_2h_goals"] = (float(t2.mean()), float(t2.std() / np.sqrt(n)))
        for k in (1, 2, 3):
            res[f"p_2h_ge{k}"] = _p(t2 >= k)
    if "bh" in sims:
        for nm, arr in (("home", sims["bh"]), ("away", sims["ba"])):
            res[f"exp_{nm}_bookings"] = (float(arr.mean()), float(arr.std() / np.sqrt(n)))
            res[f"p_{nm}_bk_ge1"] = _p(arr >= 1); res[f"p_{nm}_bk_eq2"] = _p(arr == 2)
            res[f"p_{nm}_bk_eq3"] = _p(arr == 3); res[f"p_{nm}_bk_ge4"] = _p(arr >= 4)
    return res


def consistency_checks(res, mixture_matrix, tol_se=5.0):
    """Mathematical consistency + Monte Carlo vs analytic mixture matrix (parameter-integrated)."""
    issues = []
    s = res["p_home_win"][0] + res["p_away_win"][0] + res["p_draw"][0]
    if abs(s - 1) > 1e-9: issues.append(f"1X2 sums to {s}")
    for t in range(5):
        if abs(res[f"p_over_{t}_5"][0] + res[f"p_under_{t}_5"][0] - 1) > 1e-9: issues.append(f"over/under {t}.5")
    if abs(res["p_btts_yes"][0] + res["p_btts_no"][0] - 1) > 1e-9: issues.append("btts")
    if res["p_0_0"][0] > min(res["p_under_0_5"][0], 1 - res["p_btts_yes"][0]) + 1e-12: issues.append("0-0 inconsistent")
    for k in ("home", "away"):
        a, b, c = res[f"p_{k}_ge1"][0], res[f"p_{k}_ge2"][0], res[f"p_{k}_ge3"][0]
        if not (a >= b >= c): issues.append(f"{k} goal thresholds not monotone")
    if "p_2h_ge1" in res and not (res["p_2h_ge1"][0] >= res["p_2h_ge2"][0] >= res["p_2h_ge3"][0]):
        issues.append("2H thresholds not monotone")
    if "p_home_bk_ge1" in res:
        for k in ("home", "away"):
            tot = sum(res[f"p_{k}_bk_{s}"][0] for s in ("eq2", "eq3", "ge4")) + (1 - res[f"p_{k}_bk_ge1"][0]) \
                  + 0.0
            if tot > 1 + 1e-9: issues.append(f"{k} bookings bins exceed 1")
    an = markets_from_matrix(mixture_matrix)
    worst = 0.0
    for key, (v, se) in res.items():
        if key in an and se > 0:
            z = abs(v - an[key]) / se
            worst = max(worst, z)
            if z > tol_se: issues.append(f"MC vs analytic mismatch {key} z={z:.1f}")
    return {"ok": not issues, "issues": issues, "max_z_mc_vs_analytic": worst}
