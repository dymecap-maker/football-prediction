import datetime as dt

import numpy as np

from app.engine import bookings as bk
from app.engine.calibration import apply_isotonic, fit_and_assess
from app.engine.goals import fit_dixon_coles, markets_from_matrix, scoreline_matrix
from app.engine.settle import settle_market
from app.engine.simulate import consistency_checks, markets_from_sims, seed_for, simulate
from app.engine import validation as V


def test_scoreline_matrix_normalised_and_consistent():
    M = scoreline_matrix(1.4, 1.1, -0.05)
    assert abs(M.sum() - 1) < 1e-12
    m = markets_from_matrix(M)
    assert abs(m["p_home_win"] + m["p_away_win"] + m["p_draw"] - 1) < 1e-12
    assert abs(m["p_btts_yes"] + m["p_btts_no"] - 1) < 1e-12
    assert abs(m["p_over_2_5"] + m["p_under_2_5"] - 1) < 1e-12
    assert m["p_0_0"] == M[0, 0] <= m["p_under_0_5"] + 1e-12


def test_simulation_reproducible_and_consistent():
    kw = dict(loglam_mean=np.log([1.5, 1.1]), loglam_cov=np.diag([0.03, 0.03]), rho=-0.05,
              share_home=(0.55, 120), share_away=(0.55, 120),
              bookings=dict(mu_home=2.0, mu_away=2.3, alpha=0.12), n_sims=20000, seed=11)
    a, b = simulate(**kw), simulate(**kw)
    assert (a["hg"] == b["hg"]).all() and (a["bh"] == b["bh"]).all()
    res = markets_from_sims(a)
    chk = consistency_checks(res, a["mixture_matrix"])
    assert chk["ok"], chk
    # second-half goals can never exceed full-time goals
    assert ((a["h2"] <= a["hg"]) & (a["a2"] <= a["ag"])).all()


def test_seed_is_source_independent():
    assert seed_for(1, 2, "2026-12-19", "v", 5) == seed_for(1, 2, "2026-12-19", "v", 5)
    assert seed_for(1, 2, "2026-12-19", "v", 5) != seed_for(2, 1, "2026-12-19", "v", 5)


def test_fit_recovers_strengths_on_synthetic():
    from tests.synth import make_csv, TEAMS
    from app.ingest import load_football_data_csv  # noqa
    rng = np.random.default_rng(2); n = 10
    att, de = rng.normal(0, .3, n), rng.normal(0, .3, n)
    t0 = dt.datetime(2025, 1, 1, tzinfo=dt.timezone.utc); ms = []
    for r in range(250):
        perm = rng.permutation(n)
        for k in range(0, n, 2):
            h, a = perm[k], perm[k + 1]
            ms.append((t0 + dt.timedelta(days=r), h, a, rng.poisson(np.exp(.45 + att[h] - de[a])), rng.poisson(np.exp(.2 + att[a] - de[h]))))
    f = fit_dixon_coles(ms, t0 + dt.timedelta(days=300), half_life_days=1e6)
    est = np.array([f.theta[f.index[i]] - f.theta[n + f.index[i]] for i in range(n)])
    tru = att - de
    assert np.corrcoef(est, tru)[0, 1] > 0.9
    assert abs(f.rho) < 0.12


def test_shrinkage_pulls_small_samples_to_league():
    assert abs(bk.shrunk_factor(30, 3, 2.0) - 1) < abs(30 / 3 / 2.0 - 1)   # 10/match raw -> pulled toward 1


def test_calibration_requires_enough_data():
    x, y, rep = fit_and_assess(np.random.rand(50), np.random.rand(50) > .5, min_n=300)
    assert not rep["approved"] and len(x) == 0
    assert apply_isotonic(x, y, 0.42) == 0.42


def test_calibration_fixes_overconfidence_out_of_sample():
    rng = np.random.default_rng(0); p = rng.uniform(0.02, 0.98, 6000)
    true = 0.5 + 0.5 * (p - 0.5)            # forecaster is overconfident
    y = (rng.random(6000) < true).astype(float)
    x, yk, rep = fit_and_assess(p, y, min_n=300)
    assert rep["approved"] and rep["brier_after"] < rep["brier_before"]


def test_validation_metrics_match_worked_examples():
    # worked examples from the reference guide: 0.80/YES -> 0.04 & 0.223; 0.50 -> 0.25 & 0.693; 0.99/NO -> 0.98 & 4.605
    assert abs(V.brier([0.8], [1]) - 0.04) < 1e-9 and abs(V.log_loss([0.8], [1]) - 0.2231) < 1e-3
    assert abs(V.brier([0.5], [0]) - 0.25) < 1e-9 and abs(V.log_loss([0.5], [0]) - 0.6931) < 1e-3
    assert abs(V.brier([0.99], [0]) - 0.9801) < 1e-9 and abs(V.log_loss([0.99], [0]) - 4.605) < 1e-2
    assert V.bonferroni_threshold(0.05, 100) == 0.0005


def test_settlement_definitions():
    m = dict(hg=2, ag=0, hg_ht=1, ag_ht=0, yellow_h=2, yellow_a=3, red_h=0, red_a=1)
    assert settle_market("p_home_win", m) == 1 and settle_market("p_btts_yes", m) == 0
    assert settle_market("p_2h_ge1", m) == 1 and settle_market("p_2h_ge2", m) == 0
    assert settle_market("p_away_bk_ge4", m) == 1 and settle_market("p_home_bk_eq2", m) == 1
    assert settle_market("p_over_1_5", m) == 1 and settle_market("p_under_1_5", m) == 0
    assert settle_market("p_2h_ge1", dict(hg=1, ag=0)) is None      # unknowable -> not settled
