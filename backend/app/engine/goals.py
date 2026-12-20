"""Dixon-Coles goal model with time-decay weights and Gaussian (ridge) shrinkage on team strengths.

log(lam_home) = c + h + a_home - d_away
log(lam_away) = c + a_away - d_home
Prior a_i, d_i ~ N(0, prior_sd^2)  (shrinkage toward the league average; equivalent to a ridge penalty).
The inverse Hessian gives parameter covariance, used to propagate parameter uncertainty into forecasts.
"""
from dataclasses import dataclass, field

import numpy as np
from scipy.optimize import minimize, minimize_scalar
from scipy.special import gammaln

MAX_GOALS = 10


@dataclass
class DCFit:
    team_ids: list
    index: dict
    theta: np.ndarray          # [a(n), d(n), c, h]
    cov: np.ndarray            # parameter covariance (inverse Hessian)
    rho: float
    n_matches: int
    n_eff: float
    team_n: dict               # matches per team in fit
    league_goals_pm: float     # mean goals per match (unweighted)
    prior_sd: float
    half_life_days: float

    def design(self, home_id, away_id):
        n = len(self.team_ids)
        xh, xa = np.zeros(2 * n + 2), np.zeros(2 * n + 2)
        i, j = self.index[home_id], self.index[away_id]
        xh[i] = 1; xh[n + j] = -1; xh[2 * n] = 1; xh[2 * n + 1] = 1
        xa[j] = 1; xa[n + i] = -1; xa[2 * n] = 1
        return xh, xa

    def loglam(self, home_id, away_id):
        """Mean and 2x2 covariance of (log lam_home, log lam_away)."""
        xh, xa = self.design(home_id, away_id)
        mean = np.array([xh @ self.theta, xa @ self.theta])
        X = np.vstack([xh, xa])
        return mean, X @ self.cov @ X.T


def fit_dixon_coles(matches, as_of, half_life_days=240.0, prior_sd=0.35) -> DCFit:
    """matches: iterable of (datetime, home_id, away_id, hg, ag). Only matches strictly before as_of are used."""
    rows = [m for m in matches if m[0] < as_of and m[3] is not None and m[4] is not None]
    if len(rows) < 10:
        raise ValueError("too few matches to fit")
    teams = sorted({m[1] for m in rows} | {m[2] for m in rows})
    idx = {t: k for k, t in enumerate(teams)}
    n = len(teams)
    hi = np.array([idx[m[1]] for m in rows]); ai = np.array([idx[m[2]] for m in rows])
    hg = np.array([m[3] for m in rows], float); ag = np.array([m[4] for m in rows], float)
    age = np.array([(as_of - m[0]).total_seconds() / 86400.0 for m in rows])
    w = 0.5 ** (age / half_life_days)
    ridge = 1.0 / (2.0 * prior_sd ** 2)
    P = 2 * n + 2

    def unpack(th):
        return th[:n], th[n:2 * n], th[2 * n], th[2 * n + 1]

    def nll(th):
        a, d, c, h = unpack(th)
        eh = c + h + a[hi] - d[ai]
        ea = c + a[ai] - d[hi]
        lh, la = np.exp(eh), np.exp(ea)
        ll = np.sum(w * (hg * eh - lh)) + np.sum(w * (ag * ea - la))
        pen = ridge * (np.sum(a ** 2) + np.sum(d ** 2))
        ga = np.zeros(n); gd = np.zeros(n)
        rh, ra = w * (hg - lh), w * (ag - la)
        np.add.at(ga, hi, rh); np.add.at(gd, ai, -rh)
        np.add.at(ga, ai, ra); np.add.at(gd, hi, -ra)
        gc = rh.sum() + ra.sum(); gh = rh.sum()
        grad = -np.concatenate([ga, gd, [gc, gh]])
        grad[:n] += 2 * ridge * a; grad[n:2 * n] += 2 * ridge * d
        return -ll + pen, grad

    th0 = np.zeros(P); th0[2 * n] = np.log(max((hg.sum() + ag.sum()) / (2 * len(rows)), 0.2))
    res = minimize(nll, th0, jac=True, method="L-BFGS-B")
    th = res.x
    a, d, c, h = unpack(th)
    # Hessian of penalised NLL
    X = np.zeros((2 * len(rows), P))
    r = np.arange(len(rows))
    X[r, hi] = 1; X[r, n + ai] = -1; X[r, 2 * n] = 1; X[r, 2 * n + 1] = 1
    X[len(rows) + r, ai] = 1; X[len(rows) + r, n + hi] = -1; X[len(rows) + r, 2 * n] = 1
    lam = np.concatenate([np.exp(c + h + a[hi] - d[ai]), np.exp(c + a[ai] - d[hi])])
    W = np.concatenate([w, w]) * lam
    H = X.T @ (X * W[:, None])
    H[np.arange(2 * n), np.arange(2 * n)] += 2 * ridge
    H += 1e-8 * np.eye(P)
    cov = np.linalg.inv(H)
    # rho via 1-D profile likelihood on low-scoring cells
    lh_, la_ = np.exp(c + h + a[hi] - d[ai]), np.exp(c + a[ai] - d[hi])

    def neg_rho(rho):
        t = np.ones(len(rows))
        m00 = (hg == 0) & (ag == 0); m01 = (hg == 0) & (ag == 1)
        m10 = (hg == 1) & (ag == 0); m11 = (hg == 1) & (ag == 1)
        t[m00] = 1 - lh_[m00] * la_[m00] * rho
        t[m01] = 1 + lh_[m01] * rho
        t[m10] = 1 + la_[m10] * rho
        t[m11] = 1 - rho
        if np.any(t <= 0):
            return 1e9
        return -np.sum(w * np.log(t))

    rho = float(minimize_scalar(neg_rho, bounds=(-0.3, 0.3), method="bounded").x)
    team_n = {t: int(((hi == idx[t]) | (ai == idx[t])).sum()) for t in teams}
    return DCFit(teams, idx, th, cov, rho, len(rows), float(w.sum()), team_n,
                 float((hg.sum() + ag.sum()) / len(rows)), prior_sd, half_life_days)


def scoreline_matrix(lam_h, lam_a, rho, max_goals=MAX_GOALS):
    g = np.arange(max_goals + 1)
    ph = np.exp(g * np.log(lam_h) - lam_h - gammaln(g + 1))
    pa = np.exp(g * np.log(lam_a) - lam_a - gammaln(g + 1))
    M = np.outer(ph, pa)
    rho = float(np.clip(rho, max(-1 / lam_h, -1 / lam_a) + 1e-6, min(1, 1 / (lam_h * lam_a)) - 1e-6))
    M[0, 0] *= 1 - lam_h * lam_a * rho
    M[0, 1] *= 1 + lam_h * rho
    M[1, 0] *= 1 + lam_a * rho
    M[1, 1] *= 1 - rho
    M = np.clip(M, 0, None)
    return M / M.sum()


def markets_from_matrix(M):
    """Analytic plug-in probabilities from a scoreline matrix (rows home goals, cols away goals)."""
    n = M.shape[0]
    hg, ag = np.indices(M.shape)
    tot = hg + ag
    out = {
        "p_home_win": float(M[hg > ag].sum()), "p_away_win": float(M[hg < ag].sum()),
        "p_draw": float(M[hg == ag].sum()), "p_0_0": float(M[0, 0]),
        "p_btts_yes": float(M[1:, 1:].sum()), "exp_home_goals": float((M.sum(1) * np.arange(n)).sum()),
        "exp_away_goals": float((M.sum(0) * np.arange(n)).sum()), "exp_total_goals": float((M * tot).sum()),
    }
    out["p_btts_no"] = 1 - out["p_btts_yes"]
    ph, pa = M.sum(1), M.sum(0)
    for k in (1, 2, 3):
        out[f"p_home_ge{k}"] = float(ph[k:].sum()); out[f"p_away_ge{k}"] = float(pa[k:].sum())
    for t in (0, 1, 2, 3, 4):
        o = float(M[tot > t].sum())
        out[f"p_over_{t}_5"] = o; out[f"p_under_{t}_5"] = 1 - o
    return out
