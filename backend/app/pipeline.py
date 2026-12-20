"""Unified processing. EVERY fixture (AUTO or MANUAL) goes through `process_fixture` - there is one code path.
Nothing here invents data: when an input is missing the affected category is suppressed as DATA INSUFFICIENT."""
from datetime import datetime, timedelta, timezone

import numpy as np
from sqlalchemy import or_, select

from . import MODEL_VERSION
from .config import Settings, get_settings
from .contracts import CATEGORY_REQUIRES, CATEGORIES, INSUFFICIENT, MARKETS
from .db import (Availability, CalibrationRecord, Fixture, Match, ModelVersion, Player, Prediction,
                 PredictionRun, Referee, audit, set_status, utcnow)
from .engine import bookings as bk
from .engine import halves
from .engine.calibration import apply_isotonic
from .engine.goals import fit_dixon_coles
from .engine.simulate import consistency_checks, markets_from_sims, seed_for, simulate


def _aware(d):
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def pool_matches(session, competition_id, as_of, cfg: Settings):
    q = select(Match).where(Match.competition_id == competition_id, Match.status == "FT", Match.is_friendly == False,  # noqa
                            Match.date < as_of, Match.date >= as_of - timedelta(days=cfg.lookback_days),
                            Match.hg.is_not(None))
    return list(session.scalars(q))


def last_n(session, team_id, before, n=10, competitive_only=True):
    q = select(Match).where(or_(Match.home_team_id == team_id, Match.away_team_id == team_id),
                            Match.status == "FT", Match.date < before, Match.hg.is_not(None))
    if competitive_only:
        q = q.where(Match.is_friendly == False)  # noqa
    rows = list(session.scalars(q.order_by(Match.date.desc()).limit(n)))
    out = []
    for m in rows:
        home = m.home_team_id == team_id
        gf, ga = (m.hg, m.ag) if home else (m.ag, m.hg)
        ht_f, ht_a = (m.hg_ht, m.ag_ht) if home else (m.ag_ht, m.hg_ht)
        y, r = (m.yellow_h, m.red_h) if home else (m.yellow_a, m.red_a)
        out.append({
            "date": m.date, "competition_id": m.competition_id, "home": home,
            "opponent_id": m.away_team_id if home else m.home_team_id,
            "gf": gf, "ga": ga, "ht_f": ht_f, "ht_a": ht_a,
            "for_2h": None if ht_f is None else gf - ht_f, "against_2h": None if ht_a is None else ga - ht_a,
            "xg": (m.xg_h if home else m.xg_a), "xga": (m.xg_a if home else m.xg_h),
            "shots": m.shots_h if home else m.shots_a, "sot": m.sot_h if home else m.sot_a,
            "corners": m.corners_h if home else m.corners_a, "yellow": y, "red": r,
            "bookings": None if y is None or r is None else y + r,
            "clean_sheet": ga == 0, "btts": gf > 0 and ga > 0, "referee_id": m.referee_id,
        })
    return out


def h2h(session, a, b, before, limit=12):
    q = select(Match).where(or_((Match.home_team_id == a) & (Match.away_team_id == b),
                                (Match.home_team_id == b) & (Match.away_team_id == a)),
                            Match.status == "FT", Match.date < before, Match.hg.is_not(None)
                            ).order_by(Match.date.desc()).limit(limit)
    return list(session.scalars(q))


def _summ(rows, key):
    v = [r[key] for r in rows if r[key] is not None]
    return (float(np.mean(v)) if v else None, len(v))


def team_summary(rows):
    s = {"n": len(rows)}
    for k in ("gf", "ga", "for_2h", "against_2h", "xg", "xga", "bookings", "yellow", "red", "shots", "sot", "corners"):
        s[f"avg_{k}"], s[f"n_{k}"] = _summ(rows, k)
    s["clean_sheet_rate"] = float(np.mean([r["clean_sheet"] for r in rows])) if rows else None
    s["btts_rate"] = float(np.mean([r["btts"] for r in rows])) if rows else None
    s["scoring_rate"] = float(np.mean([r["gf"] > 0 for r in rows])) if rows else None
    return s


def availability_impact(session, team_id, cfg: Settings):
    """Quantified, capped, and ONLY from verified-unavailable players. Doubtful/probable are listed, never applied."""
    avail = list(session.scalars(select(Availability).where(Availability.team_id == team_id)))
    players = list(session.scalars(select(Player).where(Player.team_id == team_id)))
    by_id = {p.id: p for p in players}
    tot_inv = sum((p.xg if p.xg is not None else (p.goals or 0)) + (p.xa if p.xa is not None else (p.assists or 0))
                  for p in players) or 0.0
    tot_min = sum(p.minutes or 0 for p in players) or 0.0
    att_loss = def_loss = 0.0
    applied, ignored = [], []
    for a in avail:
        p = by_id.get(a.player_id)
        if a.status in ("OUT", "SUSPENDED") and a.verified and p is not None:
            inv = ((p.xg if p.xg is not None else (p.goals or 0)) + (p.xa if p.xa is not None else (p.assists or 0)))
            att_loss += inv / tot_inv if tot_inv else 0.0
            if p.position in ("D", "G") and tot_min:
                def_loss += (p.minutes or 0) / tot_min * (2.0 if p.position == "G" else 1.0)
            applied.append(a.player_name)
        else:
            ignored.append({"player": a.player_name, "status": a.status, "verified": a.verified})
    k = 0.5  # replacement-quality shrinkage: unavailable player's output is only partly lost
    cap = cfg.availability_cap
    return {"attack_mult": 1 - min(cap, att_loss * k), "defence_conc_mult": 1 + min(cap, def_loss * k),
            "applied": applied, "not_applied": ignored, "n_records": len(avail),
            "latest": max((a.retrieved_at for a in avail), default=None)}


def referee_factor(session, referee_name, competition_id, league_rate, k=15.0):
    if not referee_name:
        return 1.0, 0, False
    ref = session.scalar(select(Referee).where(Referee.name == referee_name))
    if not ref:
        return 1.0, 0, False
    ms = list(session.scalars(select(Match).where(Match.referee_id == ref.id, Match.yellow_h.is_not(None),
                                                  Match.red_h.is_not(None), Match.yellow_a.is_not(None))))
    if not ms:
        return 1.0, 0, False
    total = sum(m.yellow_h + m.red_h + m.yellow_a + (m.red_a or 0) for m in ms)
    return bk.shrunk_factor(total, 2 * len(ms), league_rate, k=k), len(ms), True


def _league_bookings(pool):
    hs = [(m.yellow_h + m.red_h) for m in pool if m.yellow_h is not None and m.red_h is not None]
    as_ = [(m.yellow_a + m.red_a) for m in pool if m.yellow_a is not None and m.red_a is not None]
    if len(hs) < 30 or len(as_) < 30:
        return None
    return float(np.mean(hs)), float(np.mean(as_)), hs, as_


def _quality(flags, n_h, n_a):
    if "NO_MODEL" in flags or min(n_h, n_a) < 1:
        return "INSUFFICIENT"
    if flags - {"NO_XG", "NO_REFEREE", "NO_AVAILABILITY"}:
        return "POOR" if len(flags) >= 3 else "PARTIAL"
    return "GOOD" if not flags else "PARTIAL"


def build_forecast(session, fx: Fixture, cfg: Settings):
    """Returns dict(markets, status, data_quality, confidence, inputs, diagnostics). Pure w.r.t. DB writes."""
    as_of = utcnow()
    flags, inputs = set(), {"model_version": MODEL_VERSION, "sources": {}}
    if fx.home_team_id is None or fx.away_team_id is None or fx.competition_id is None:
        return {"status": "DATA_INSUFFICIENT", "data_quality": "INSUFFICIENT", "markets": {}, "confidence": None,
                "inputs": {"reason": "unresolved teams or competition"}, "diagnostics": {}}
    H, A = fx.home_team_id, fx.away_team_id
    pool = pool_matches(session, fx.competition_id, as_of, cfg)
    try:
        fit = fit_dixon_coles([(_aware(m.date), m.home_team_id, m.away_team_id, m.hg, m.ag) for m in pool],
                              as_of, cfg.half_life_days, cfg.prior_sd)
    except ValueError:
        fit = None
    if fit is None or H not in fit.index or A not in fit.index or fit.team_n.get(H, 0) < cfg.min_matches \
            or fit.team_n.get(A, 0) < cfg.min_matches:
        flags.add("NO_MODEL")
        return {"status": "DATA_INSUFFICIENT", "data_quality": "INSUFFICIENT", "markets": {}, "confidence": None,
                "inputs": {"reason": "team(s) lack minimum competitive history in this competition",
                           "pool_matches": len(pool), "min_matches": cfg.min_matches}, "diagnostics": {}}
    rows_h = last_n(session, H, as_of); rows_a = last_n(session, A, as_of)
    n_h, n_a = len(rows_h), len(rows_a)
    if min(n_h, n_a) < 10:
        flags.add("SMALL_SAMPLE")
    inputs["last_n"] = {"home": n_h, "away": n_a}
    inputs["fit"] = {"n_matches": fit.n_matches, "n_eff": round(fit.n_eff, 1), "rho": round(fit.rho, 4),
                     "half_life_days": fit.half_life_days, "prior_sd": fit.prior_sd,
                     "team_n": {"home": fit.team_n[H], "away": fit.team_n[A]}}
    mean, cov = fit.loglam(H, A)
    extra_sd = 0.0

    # head-to-head: shrunk total-goals adjustment, recency weighted, capped
    hh = h2h(session, H, A, as_of)
    if hh:
        w = np.array([0.5 ** (((as_of - _aware(m.date)).days) / 730.0) for m in hh])
        tot = np.array([m.hg + m.ag for m in hh], float)
        n_eff = float(w.sum()); model_tot = float(np.exp(mean).sum())
        h2h_tot = float((w * tot).sum() / w.sum())
        k = 10.0
        ratio = ((n_eff * h2h_tot + k * model_tot) / (n_eff + k)) / model_tot
        adj = float(np.clip(np.sqrt(ratio), 0.92, 1.08))
        mean = mean + np.log(adj); extra_sd = max(extra_sd, 0.02)
        inputs["h2h"] = {"n": len(hh), "n_eff": round(n_eff, 2), "avg_total": round(h2h_tot, 2), "multiplier": round(adj, 4)}
    else:
        inputs["h2h"] = {"n": 0}

    # availability (verified only)
    ah, aa = availability_impact(session, H, cfg), availability_impact(session, A, cfg)
    if cfg.use_availability_adjustment:
        mean = mean + np.log([ah["attack_mult"] * aa["defence_conc_mult"], aa["attack_mult"] * ah["defence_conc_mult"]])
    if ah["n_records"] + aa["n_records"] == 0:
        flags.add("NO_AVAILABILITY")
    else:
        extra_sd = max(extra_sd, 0.03)
    inputs["availability"] = {"home": {k: v for k, v in ah.items() if k != "latest"},
                              "away": {k: v for k, v in aa.items() if k != "latest"},
                              "applied_in_model": cfg.use_availability_adjustment,
                              "note": "only verified OUT/SUSPENDED players are applied; capped; unvalidated heuristic"}
    avail_times = [x for x in (ah["latest"], aa["latest"]) if x]
    if avail_times and (as_of - _aware(max(avail_times))) > timedelta(hours=cfg.stale_hours):
        flags.add("STALE_AVAILABILITY")

    if not any(r["xg"] is not None for r in rows_h + rows_a):
        flags.add("NO_XG")
    have = {"results"}
    if all(r["for_2h"] is not None for r in rows_h) and all(r["for_2h"] is not None for r in rows_a) and n_h and n_a:
        have.add("halftime")
    lb = _league_bookings(pool)
    if lb and all(r["bookings"] is not None for r in rows_h + rows_a) and rows_h and rows_a:
        have.add("cards")

    # second half
    share_h = share_a = None
    if "halftime" in have:
        pool_ht = [m for m in pool if m.hg_ht is not None and m.ag_ht is not None]
        tg = sum(m.hg + m.ag for m in pool_ht)
        s0 = sum(m.hg + m.ag - m.hg_ht - m.ag_ht for m in pool_ht) / tg if tg else None
        if s0 and len(pool_ht) >= 50:
            share_h = halves.second_half_shares(rows_h, rows_a, s0)
            share_a = halves.second_half_shares(rows_a, rows_h, s0)
            inputs["second_half"] = {"league_share": round(s0, 4), "home_share": round(share_h[0], 4),
                                     "away_share": round(share_a[0], 4), "pool_ht_matches": len(pool_ht),
                                     "not_modelled": ["substitutions", "fatigue"]}
        else:
            have.discard("halftime")

    # bookings
    bk_params = None
    if "cards" in have:
        lh, la, hs, as_ = lb[0], lb[1], lb[2], lb[3]
        lg_team = (lh + la) / 2
        f_h_for = bk.shrunk_factor(sum(r["bookings"] for r in rows_h), n_h, lg_team)
        f_a_for = bk.shrunk_factor(sum(r["bookings"] for r in rows_a), n_a, lg_team)
        # opponent "provocation": bookings the opponent's matches produced for the team they faced - approximated by
        # the opposing team's own bookings in the sampled matches is double counting, so only team-own factors are
        # used for disciplinary tendency, and the opponent factor is derived from bookings *conceded to opposition*
        # via card counts in the opponent's matches (opposite side of the same matches).
        opp_h = _provoked(session, A, as_of)   # cards opponents of A received when facing A
        opp_a = _provoked(session, H, as_of)
        f_h_opp = bk.shrunk_factor(opp_h[0], opp_h[1], lg_team) if opp_h[1] else 1.0
        f_a_opp = bk.shrunk_factor(opp_a[0], opp_a[1], lg_team) if opp_a[1] else 1.0
        rf, rn, rknown = referee_factor(session, fx.referee_name, fx.competition_id, lg_team)
        if not rknown:
            flags.add("NO_REFEREE")
        # shrink the product slightly: team and opponent factors overlap (avoid double counting correlated info)
        mu_h = bk.expected_bookings(lh, f_h_for, f_h_opp ** 0.5, rf)
        mu_a = bk.expected_bookings(la, f_a_for, f_a_opp ** 0.5, rf)
        fitted = [(y, lh) for y in hs] + [(y, la) for y in as_]
        alpha, alpha_est = bk.estimate_alpha(fitted)
        bk_params = {"mu_home": mu_h, "mu_away": mu_a, "alpha": alpha, "mean_log_sd": 0.10}
        inputs["bookings"] = {"league_home_mean": round(lh, 3), "league_away_mean": round(la, 3),
                              "mu_home": round(mu_h, 3), "mu_away": round(mu_a, 3), "alpha": round(alpha, 3),
                              "alpha_estimated": alpha_est, "referee": fx.referee_name, "referee_matches": rn,
                              "definition": "bookings = yellow + red; points reporting only"}
    else:
        flags.add("NO_CARD_DATA")

    seed = seed_for(H, A, str(fx.match_date), MODEL_VERSION, cfg.base_seed)
    sims = simulate(loglam_mean=mean, loglam_cov=cov, rho=fit.rho, extra_log_sd=extra_sd, share_home=share_h,
                    share_away=share_a, bookings=bk_params, n_sims=cfg.n_sims, seed=seed)
    res = markets_from_sims(sims)
    chk = consistency_checks(res, sims["mixture_matrix"])

    markets = {}
    cal = _load_calibrators(session)
    pint = _param_intervals(mean, cov, extra_sd, fit.rho)
    for key, cat, label, kind, internal in MARKETS:
        if not CATEGORY_REQUIRES[cat] <= have or key not in res:
            markets[key] = {"suppressed": True}
            continue
        v, se = res[key]
        if kind == "prob":
            if key in pint:
                lo, hi = min(pint[key][0], v), max(pint[key][1], v)
            else:
                lo, hi = max(0.0, v - 1.645 * se), min(1.0, v + 1.645 * se)
            fin = apply_isotonic(*cal[key], v) if key in cal else v
            markets[key] = {"value": fin, "raw": v, "ci_low": lo, "ci_high": hi, "se": se, "suppressed": False}
        else:
            markets[key] = {"value": v, "raw": v, "se": se, "suppressed": False,
                            "ci_low": v - 1.645 * se, "ci_high": v + 1.645 * se}
    _renormalise(markets)

    # confidence (heuristic reliability score, NOT an event probability)
    sd_lam = float(np.sqrt(np.diag(cov)).mean())
    comp = [min(1.0, min(n_h, n_a) / 10), float(np.clip(1 - sd_lam / 0.35, 0, 1)),
            len(have) / 3.0, 0.0 if "STALE_AVAILABILITY" in flags else 1.0]
    conf = float(np.clip(100 * (0.35 * comp[0] + 0.30 * comp[1] + 0.25 * comp[2] + 0.10 * comp[3]), 0, 100))
    dq = _quality(flags, n_h, n_a)
    status = "OK" if all(not v.get("suppressed") for v in markets.values()) else "PARTIAL"
    inputs.update({"flags": sorted(flags), "categories_available": sorted(have),
                   "sd_log_lambda": round(sd_lam, 4), "calibrators_applied": sorted(cal)})
    diag = {"seed": seed, "n_sims": cfg.n_sims, "consistency": chk,
            "scoreline_matrix": np.round(sims["mixture_matrix"], 6).tolist(),
            "lambda_mean": [float(x) for x in np.exp(mean)]}
    if not chk["ok"]:
        status = "PARTIAL"; flags.add("CONSISTENCY_FAIL")
    return {"markets": markets, "status": status, "data_quality": dq, "confidence": conf, "inputs": inputs,
            "diagnostics": diag, "seed": seed}


def _provoked(session, team_id, before, n=10):
    q = select(Match).where(or_(Match.home_team_id == team_id, Match.away_team_id == team_id), Match.status == "FT",
                            Match.is_friendly == False, Match.date < before, Match.yellow_h.is_not(None),  # noqa
                            Match.red_h.is_not(None), Match.yellow_a.is_not(None), Match.red_a.is_not(None)
                            ).order_by(Match.date.desc()).limit(n)
    tot, cnt = 0, 0
    for m in session.scalars(q):
        tot += (m.yellow_a + m.red_a) if m.home_team_id == team_id else (m.yellow_h + m.red_h)
        cnt += 1
    return tot, cnt


def _param_intervals(mean, cov, extra_sd, rho, n_draws=300, seed=7):
    """90% interval of each goal-derived probability across parameter uncertainty (analytic per draw).
    Applies to goal markets only; 2H and bookings intervals reflect simulation error (flagged in docs)."""
    from .engine.goals import markets_from_matrix, scoreline_matrix
    rng = np.random.default_rng(seed)
    c = np.array(cov, float) + (extra_sd ** 2) * np.eye(2)
    L = np.linalg.cholesky(c + 1e-12 * np.eye(2))
    acc = {}
    for z in rng.standard_normal((n_draws, 2)):
        lam = np.exp(np.asarray(mean) + L @ z)
        for k, v in markets_from_matrix(scoreline_matrix(lam[0], lam[1], rho)).items():
            if k.startswith("p_"):
                acc.setdefault(k, []).append(v)
    return {k: (float(np.percentile(v, 5)), float(np.percentile(v, 95))) for k, v in acc.items()}


def _renormalise(markets):
    """Calibration may move 1X2 components independently; restore sum-to-1 and complements."""
    keys = ("p_home_win", "p_away_win", "p_draw")
    if all(not markets[k].get("suppressed") for k in keys):
        s = sum(markets[k]["value"] for k in keys)
        if abs(s - 1) > 1e-12:
            for k in keys:
                markets[k]["value"] /= s
    for a, b in (("p_btts_yes", "p_btts_no"),):
        if not markets[a].get("suppressed"):
            markets[b]["value"] = 1 - markets[a]["value"]
    for t in range(5):
        a, b = f"p_over_{t}_5", f"p_under_{t}_5"
        if not markets[a].get("suppressed"):
            markets[b]["value"] = 1 - markets[a]["value"]


def _load_calibrators(session):
    out = {}
    for rec in session.scalars(select(CalibrationRecord).where(CalibrationRecord.approved == True)  # noqa
                               .order_by(CalibrationRecord.created_at)):
        out[rec.market] = (rec.x_knots, rec.y_knots)
    return out


def process_fixture(session, fixture_id: int, cfg: Settings | None = None):
    cfg = cfg or get_settings()
    fx = session.get(Fixture, fixture_id)
    if fx is None or fx.state in ("REMOVED", "DUPLICATE", "INVALID", "NEEDS_CLARIFICATION"):
        return None
    fx.state = "PROCESSING"; session.flush()
    if session.get(ModelVersion, MODEL_VERSION) is None:
        session.add(ModelVersion(version=MODEL_VERSION, parameters={
            "half_life_days": cfg.half_life_days, "prior_sd": cfg.prior_sd, "n_sims": cfg.n_sims,
            "availability_cap": cfg.availability_cap}, notes="Dixon-Coles + shrinkage + seeded Monte Carlo"))
    try:
        fc = build_forecast(session, fx, cfg)
    except Exception as e:  # logged, fixture marked ERROR, never silently dropped
        fx.state, fx.message = "ERROR", f"{type(e).__name__}: {e}"[:500]
        audit(session, "process_error", {"fixture_id": fx.id, "error": str(e)[:500]})
        session.commit(); raise
    run = PredictionRun(fixture_id=fx.id, model_version=MODEL_VERSION, seed=fc.get("seed", 0), n_sims=cfg.n_sims,
                        data_quality=fc["data_quality"], confidence=fc["confidence"], status=fc["status"],
                        inputs=fc["inputs"], diagnostics=fc["diagnostics"])
    session.add(run); session.flush()
    for key, cat, label, kind, internal in MARKETS:
        m = fc["markets"].get(key, {"suppressed": True})
        session.add(Prediction(run_id=run.id, fixture_id=fx.id, category=cat, market=key, kind=kind,
                               value=m.get("value"), raw_value=m.get("raw"), ci_low=m.get("ci_low"),
                               ci_high=m.get("ci_high"), sim_se=m.get("se"), suppressed=m.get("suppressed", True)))
    fx.state = "DATA_INSUFFICIENT" if fc["status"] == "DATA_INSUFFICIENT" else "PROCESSED"
    fx.message = None if fx.state == "PROCESSED" else (fc["inputs"].get("reason") or "some categories suppressed")
    set_status(session, "last_prediction_run", utcnow().isoformat())
    audit(session, "prediction_run", {"fixture_id": fx.id, "run_id": run.id, "status": fc["status"]})
    session.commit()
    return run.id


def settle_predictions(session):
    """Link completed results to forecasts. Original probabilities are never modified."""
    from .engine.settle import settle_market
    n = 0
    fxs = session.scalars(select(Fixture).where(Fixture.state.in_(("PROCESSED", "DATA_INSUFFICIENT"))))
    for fx in fxs:
        if fx.home_team_id is None:
            continue
        lo = datetime.combine(fx.match_date, datetime.min.time(), tzinfo=timezone.utc) - timedelta(days=1)
        m = session.scalar(select(Match).where(Match.home_team_id == fx.home_team_id, Match.away_team_id == fx.away_team_id,
                                               Match.status == "FT", Match.date >= lo, Match.date <= lo + timedelta(days=3),
                                               Match.hg.is_not(None)))
        if not m:
            continue
        d = {c: getattr(m, c) for c in ("hg", "ag", "hg_ht", "ag_ht", "yellow_h", "yellow_a", "red_h", "red_a")}
        for p in session.scalars(select(Prediction).where(Prediction.fixture_id == fx.id, Prediction.actual.is_(None),
                                                          Prediction.suppressed == False)):  # noqa
            a = settle_market(p.market, d)
            if a is not None:
                p.actual, p.settled_at = a, utcnow(); n += 1
    set_status(session, "last_settlement", utcnow().isoformat())
    session.commit()
    return n
