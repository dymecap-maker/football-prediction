"""Walk-forward (rolling-window) backtest and one-shot holdout evaluation for goal-derived markets.
Uses the analytic plug-in distribution (same Dixon-Coles fit) for speed; bookings/2H backtests follow once
cards/half-time history is loaded (same loop, different predictor).

Holdout rule: matches on/after HOLDOUT_START are excluded from every development backtest and may be scored
exactly once per model version (recorded in model_versions.holdout_evaluated_at)."""
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import select

from .config import get_settings
from .db import BacktestResult, Match, ModelVersion, audit, utcnow
from .engine import validation as V
from .engine.goals import fit_dixon_coles, markets_from_matrix, scoreline_matrix
from .engine.settle import settle_market
from .contracts import MARKET_BY_KEY

GOAL_KEYS = [k for k in MARKET_BY_KEY if k.startswith("p_") and not k.startswith(("p_2h", "p_home_bk", "p_away_bk")) and k != "p_draw"]


def _aw(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def walk_forward(matches, start, end, step_days=14, min_train=200, half_life=240.0, prior_sd=0.35):
    """matches: list of Match-like objects (date, home_team_id, away_team_id, hg, ag, ...). Returns
    {market: (p array, y array)} and the baseline (training base-rate) forecasts."""
    ms = sorted(matches, key=lambda m: _aw(m.date))
    p_out = {k: [] for k in GOAL_KEYS}; y_out = {k: [] for k in GOAL_KEYS}; ref = {k: [] for k in GOAL_KEYS}
    t = start
    while t < end:
        t2 = min(t + timedelta(days=step_days), end)
        train = [(_aw(m.date), m.home_team_id, m.away_team_id, m.hg, m.ag) for m in ms if _aw(m.date) < t]
        test = [m for m in ms if t <= _aw(m.date) < t2]
        if len(train) >= min_train and test:
            fit = fit_dixon_coles(train, t, half_life, prior_sd)
            base = {k: np.mean([float(settle_market(k, {"hg": x[3], "ag": x[4]})) for x in train]) for k in GOAL_KEYS}
            for m in test:
                if m.home_team_id not in fit.index or m.away_team_id not in fit.index:
                    continue   # unseen team: no forecast (never invented)
                mean, _ = fit.loglam(m.home_team_id, m.away_team_id)
                pm = markets_from_matrix(scoreline_matrix(*np.exp(mean), fit.rho))
                res = {"hg": m.hg, "ag": m.ag}
                for k in GOAL_KEYS:
                    p_out[k].append(pm[k]); y_out[k].append(settle_market(k, res)); ref[k].append(base[k])
        t = t2
    return {k: (np.array(p_out[k]), np.array(y_out[k], float), np.array(ref[k])) for k in GOAL_KEYS if p_out[k]}


def summarise(result):
    return {k: V.summarize(p, y, r) for k, (p, y, r) in result.items()}


def run_rolling(session, competition_id, model_version, start, end, **kw):
    cfg = get_settings()
    q = select(Match).where(Match.competition_id == competition_id, Match.status == "FT", Match.is_friendly == False, Match.hg.is_not(None))  # noqa
    ms = list(session.scalars(q))
    if cfg.holdout_start:
        hs = datetime.fromisoformat(cfg.holdout_start).replace(tzinfo=timezone.utc)
        ms = [m for m in ms if _aw(m.date) < hs]; end = min(end, hs)
    res = walk_forward(ms, start, end, **kw)
    summ = summarise(res)
    session.add(BacktestResult(model_version=model_version, kind="rolling", scope=f"competition:{competition_id}", metrics=summ))
    audit(session, "backtest_rolling", {"competition": competition_id, "markets": len(summ)})
    session.commit()
    return summ


def run_holdout_once(session, competition_id, model_version, **kw):
    cfg = get_settings()
    if not cfg.holdout_start:
        raise RuntimeError("HOLDOUT_START not configured")
    mv = session.get(ModelVersion, model_version)
    if mv is None:
        raise RuntimeError("unknown model version")
    if mv.holdout_evaluated_at is not None:
        raise RuntimeError(f"holdout already evaluated for {model_version} at {mv.holdout_evaluated_at}; "
                           "create a new model version (and count it in n_variants_tested) instead of re-using the holdout")
    hs = datetime.fromisoformat(cfg.holdout_start).replace(tzinfo=timezone.utc)
    q = select(Match).where(Match.competition_id == competition_id, Match.status == "FT", Match.is_friendly == False, Match.hg.is_not(None))  # noqa
    ms = list(session.scalars(q))
    res = walk_forward(ms, hs, max(_aw(m.date) for m in ms) + timedelta(days=1), **kw)
    summ = summarise(res)
    mv.holdout_evaluated_at = utcnow()
    session.add(BacktestResult(model_version=model_version, kind="holdout", scope=f"competition:{competition_id}", metrics=summ))
    audit(session, "holdout_evaluated", {"model_version": model_version, "competition": competition_id})
    session.commit()
    return summ
