"""FastAPI application. Every route except /health requires the API key (HTTP Basic password or X-API-Key)."""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select, text

from . import MODEL_VERSION, pipeline
from .config import get_settings
from .contracts import INSUFFICIENT, MARKETS, MARKET_BY_KEY, dashboard_columns
from .db import (Availability, Competition, Fixture, Match, Prediction, PredictionRun, SystemStatus, Team,
                 get_session, init_engine, utcnow)
from .engine import validation as V
from .fixtures_service import local_today, sync_manual
from .security import require_key
from .teams import resolve_team

app = FastAPI(title="FootballIQ API", version=MODEL_VERSION)


@app.on_event("startup")
def _startup():
    cfg = get_settings()
    init_engine(cfg.database_url)
    if cfg.run_scheduler:      # free hosting has no separate worker process: run the scheduler inside the web process
        from apscheduler.schedulers.background import BackgroundScheduler
        from . import jobs
        from .scheduler import _guard
        sch = BackgroundScheduler(timezone=cfg.timezone)
        sch.add_job(lambda: _guard(jobs.fetch_daily_fixtures), "cron", hour="5,9,13,17", minute=0, max_instances=1, id="fixtures")
        sch.add_job(lambda: _guard(jobs.reprocess_today), "cron", minute=30, max_instances=1, id="reprocess")
        sch.add_job(lambda: _guard(jobs.settle), "cron", hour="*/3", minute=10, max_instances=1, id="settle")
        sch.add_job(lambda: _guard(jobs.ingest_results_free), "cron", hour="*/2", minute=45, max_instances=1, id="results")
        from datetime import datetime, timedelta
        soon = datetime.now() + timedelta(seconds=90)    # free hosts restart/sleep: catch up right after every start
        sch.add_job(lambda: _guard(jobs.fetch_daily_fixtures), "date", run_date=soon, id="catchup_fixtures")
        sch.add_job(lambda: _guard(jobs.ingest_results_free), "date", run_date=soon + timedelta(seconds=60), id="catchup_results")
        sch.add_job(lambda: _guard(jobs.settle), "date", run_date=soon + timedelta(seconds=120), id="catchup_settle")
        sch.start()


def _tz():
    return ZoneInfo(get_settings().timezone)


def _iso(dt):
    return None if dt is None else (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).astimezone(_tz()).isoformat(timespec="seconds")


def db():
    s = get_session()
    try:
        yield s
    finally:
        s.close()


auth = [Depends(require_key)]


@app.get("/health")
def health():
    try:
        s = get_session(); s.execute(text("select 1")); s.close(); return {"status": "ok", "db": "ok", "version": MODEL_VERSION}
    except Exception as e:
        raise HTTPException(503, f"db error: {type(e).__name__}")


def _cfg():
    c = get_settings()
    return {"base_seed": c.base_seed, "lookback_days": c.lookback_days, "half_life_days": c.half_life_days,
            "prior_sd": c.prior_sd, "min_matches": c.min_matches, "stale_hours": c.stale_hours,
            "use_availability_adjustment": c.use_availability_adjustment, "availability_cap": c.availability_cap,
            "calibration_min_n": c.calibration_min_n, "holdout_start": c.holdout_start or "not set",
            "api_football_key_configured": bool(c.api_football_key)}


@app.get("/status", dependencies=auth)
def status(s=Depends(db)):
    st = {r.key: {"value": r.value, "ts": _iso(r.ts)} for r in s.scalars(select(SystemStatus))}
    try:
        s.execute(text("select 1")); dbs = "OK"
    except Exception as e:
        dbs = f"ERROR {type(e).__name__}"
    newest_match = s.scalar(select(func.max(Match.retrieved_at)))
    newest_av = s.scalar(select(func.max(Availability.retrieved_at)))
    last_run = s.scalar(select(func.max(PredictionRun.created_at)))
    return {"server_time": _iso(utcnow()), "database_status": dbs, "model_version": MODEL_VERSION,
            "api_connection": (st.get("api_status") or {}).get("value", "NEVER RUN"),
            "last_fixture_fetch": (st.get("last_fixture_fetch") or {}).get("ts"),
            "last_historical_update": _iso(newest_match), "last_availability_update": _iso(newest_av),
            "last_prediction_run": _iso(last_run), "last_settlement": (st.get("last_settlement") or {}).get("ts"),
            "history_load": (st.get("bootstrap") or {}).get("value", "NOT STARTED"),
            "matches_stored": s.scalar(select(func.count(Match.id))),
            "competitions_loaded": s.scalar(select(func.count(Competition.id))),
            "timezone": get_settings().timezone, "n_sims": get_settings().n_sims,
            **{f"cfg_{k}": v for k, v in _cfg().items()}}


@app.get("/competitions", dependencies=auth)
def competitions(s=Depends(db)):
    return [{"competition": c.name, "country": c.country} for c in s.scalars(select(Competition).order_by(Competition.name))]


@app.get("/teams", dependencies=auth)
def teams(s=Depends(db)):
    return [{"team_id": t.id, "team": t.name, "country": t.country} for t in s.scalars(select(Team).order_by(Team.name))]


@app.get("/teams/resolve", dependencies=auth)
def resolve(name: str, s=Depends(db)):
    return resolve_team(s, name)


def _fixture_row(f, comp_names=None):
    return {"fixture_id": f.id, "match_date": f.match_date.isoformat(), "kickoff": _iso(f.kickoff_utc),
            "competition": f.competition_name, "home": f.home_raw, "away": f.away_raw, "source": f.source,
            "status": f.status, "state": f.state, "message": f.message, "provider_fixture_id": f.provider_fixture_id,
            "retrieved_at": _iso(f.retrieved_at)}


@app.get("/fixtures/today", dependencies=auth)
def fixtures_today(d: date | None = None, s=Depends(db)):
    d = d or local_today()
    fs = s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.source == "AUTO").order_by(Fixture.kickoff_utc))
    return [_fixture_row(f) for f in fs]


class ManualRow(BaseModel):
    row: int | None = None
    match_date: str | None = None
    competition: str | None = None
    home: str | None = None
    away: str | None = None
    kickoff: str | None = None
    fixture_id: str | None = None


class ManualSync(BaseModel):
    client_id: str
    rows: list[ManualRow]


@app.get("/fixtures/manual/sync-get", dependencies=auth)
def manual_sync_get(client_id: str, payload: str = "[]", s=Depends(db)):
    """Same as POST /fixtures/manual/sync. Excel Power Query only allows POST when anonymous, so it sends the rows
    as a JSON text in the query string instead (over HTTPS, behind the key)."""
    import json
    try:
        rows = json.loads(payload)
        body = ManualSync(client_id=client_id, rows=[ManualRow(**r) for r in rows])
    except Exception as e:
        raise HTTPException(422, f"bad payload: {type(e).__name__}")
    return manual_sync(body, s)


@app.post("/fixtures/manual/sync", dependencies=auth)
def manual_sync(body: ManualSync, s=Depends(db)):
    """Processes accepted fixtures synchronously (same pipeline as AUTO) so the dashboard query that follows in
    the same Excel refresh already sees the forecasts."""
    results, to_process = sync_manual(s, body.client_id, [r.model_dump() for r in body.rows])
    for i in to_process:
        try:
            pipeline.process_fixture(s, i)
        except Exception:
            pass  # process_fixture already set state=ERROR and wrote an audit record
    for r in results:
        if r["fixture_id"]:
            f = s.get(Fixture, r["fixture_id"])
            s.refresh(f); r["processing"] = f.state
            if f.state in ("ERROR", "DATA_INSUFFICIENT") and f.message: r["message"] = f.message
    return {"results": results}


@app.get("/fixtures/manual/status", dependencies=auth)
def manual_status(client_id: str, s=Depends(db)):
    fs = s.scalars(select(Fixture).where(Fixture.source == "MANUAL", Fixture.client_id == client_id,
                                         Fixture.match_date == local_today()).order_by(Fixture.id))
    return [_fixture_row(f) for f in fs]


# ---------------- dashboard / predictions ----------------

def _latest_runs(s, fixture_ids):
    runs = {}
    for r in s.scalars(select(PredictionRun).where(PredictionRun.fixture_id.in_(fixture_ids)).order_by(PredictionRun.created_at)):
        runs[r.fixture_id] = r
    return runs


def _wide(s, d: date):
    fs = list(s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID"))
                                              ).order_by(Fixture.kickoff_utc)))
    runs = _latest_runs(s, [f.id for f in fs]) if fs else {}
    preds = {}
    if runs:
        for p in s.scalars(select(Prediction).where(Prediction.run_id.in_([r.id for r in runs.values()]))):
            preds.setdefault(p.run_id, {})[p.market] = p
    out = []
    for f in fs:
        row = {k: v for k, v in _fixture_row(f).items() if k in ("fixture_id", "match_date", "kickoff", "competition", "home", "away", "source")}
        run = runs.get(f.id)
        row["status"] = f.state if run is None else (run.status if f.state == "PROCESSED" else f.state)
        if f.state == "NEEDS_CLARIFICATION":
            row["status"] = "NEEDS CLARIFICATION"
        for key, cat, label, kind, internal in MARKETS:
            if internal:
                continue
            p = preds.get(run.id, {}).get(key) if run else None
            row[key] = INSUFFICIENT if (p is None or p.suppressed or p.value is None) else p.value
        row["model_confidence"] = None if run is None or run.confidence is None else round(run.confidence, 1)
        row["confidence_label"] = None if run is None or run.confidence is None else ("HIGH" if run.confidence >= 75 else "MEDIUM" if run.confidence >= 50 else "LOW")
        row["data_quality"] = run.data_quality if run else "PENDING"
        row["refreshed_at"] = _iso(run.created_at) if run else None
        out.append(row)
    return out


@app.get("/dashboard", dependencies=auth)
def dashboard(d: date | None = None, s=Depends(db)):
    return _wide(s, d or local_today())


@app.get("/columns", dependencies=auth)
def columns():
    return [{"key": k, "label": l} for k, l in dashboard_columns()]


@app.get("/scoreline", dependencies=auth)
def scoreline(fixture_id: int, s=Depends(db)):
    run = _latest_runs(s, [fixture_id]).get(fixture_id)
    if not run or not run.diagnostics or "scoreline_matrix" not in run.diagnostics:
        raise HTTPException(404, "no scoreline distribution (DATA INSUFFICIENT or not yet processed)")
    M = np.array(run.diagnostics["scoreline_matrix"])
    return [{"fixture_id": fixture_id, "home_goals": i, "away_goals": j, "probability": float(M[i, j])}
            for i in range(6) for j in range(6)]


@app.get("/scorelines", dependencies=auth)
def scorelines(d: date | None = None, s=Depends(db)):
    d = d or local_today()
    fs = {f.id: f for f in s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state == "PROCESSED"))}
    out = []
    for fid, run in (_latest_runs(s, list(fs)).items() if fs else []):
        if not run.diagnostics or "scoreline_matrix" not in run.diagnostics: continue
        M = np.array(run.diagnostics["scoreline_matrix"])
        for i in range(6):
            for j in range(6):
                out.append({"fixture_id": fid, "match": f"{fs[fid].home_raw} v {fs[fid].away_raw}", "home_goals": i,
                            "away_goals": j, "probability": float(M[i, j])})
    return out


@app.get("/model-engine", dependencies=auth)
def model_engine(d: date | None = None, s=Depends(db)):
    d = d or local_today()
    fs = list(s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state.in_(("PROCESSED", "DATA_INSUFFICIENT", "ERROR")))))
    runs = _latest_runs(s, [f.id for f in fs]) if fs else {}
    rows = []
    for f in fs:
        r = runs.get(f.id)
        if not r: continue
        i, dg = r.inputs or {}, r.diagnostics or {}
        fit, hh, bkg = i.get("fit", {}), i.get("h2h", {}), i.get("bookings", {})
        rows.append({"fixture_id": f.id, "home": f.home_raw, "away": f.away_raw, "model_version": r.model_version,
                     "seed": r.seed, "n_sims": r.n_sims, "lambda_home": (dg.get("lambda_mean") or [None, None])[0],
                     "lambda_away": (dg.get("lambda_mean") or [None, None])[1], "rho": fit.get("rho"),
                     "fit_matches": fit.get("n_matches"), "fit_n_eff": fit.get("n_eff"), "prior_sd": fit.get("prior_sd"),
                     "half_life_days": fit.get("half_life_days"), "h2h_n": hh.get("n"), "h2h_multiplier": hh.get("multiplier"),
                     "bookings_mu_home": bkg.get("mu_home"), "bookings_mu_away": bkg.get("mu_away"),
                     "bookings_alpha": bkg.get("alpha"), "sd_log_lambda": i.get("sd_log_lambda"),
                     "flags": ", ".join(i.get("flags", [])), "consistency_ok": (dg.get("consistency") or {}).get("ok"),
                     "max_z_mc_vs_analytic": (dg.get("consistency") or {}).get("max_z_mc_vs_analytic"),
                     "assumptions": "Dixon-Coles; Gaussian shrinkage on team strengths; time-decay; seeded Monte Carlo"})
    return rows


@app.get("/predictions", dependencies=auth)
def predictions_long(d: date | None = None, s=Depends(db)):
    d = d or local_today()
    fs = {f.id: f for f in s.scalars(select(Fixture).where(Fixture.match_date == d))}
    runs = _latest_runs(s, list(fs)) if fs else {}
    out = []
    for p in s.scalars(select(Prediction).where(Prediction.run_id.in_([r.id for r in runs.values()]))) if runs else []:
        m = MARKET_BY_KEY[p.market]
        if m[4]: continue
        f = fs[p.fixture_id]
        out.append({"fixture_id": f.id, "home": f.home_raw, "away": f.away_raw, "category": m[1], "market": m[2],
                    "kind": p.kind, "value": INSUFFICIENT if p.suppressed else p.value,
                    "ci_low": p.ci_low, "ci_high": p.ci_high, "sim_se": p.sim_se,
                    "model_version": runs[f.id].model_version, "timestamp": _iso(runs[f.id].created_at)})
    return out


# ---------------- analysis tables ----------------

@app.get("/team-analysis", dependencies=auth)
def team_analysis(d: date | None = None, s=Depends(db)):
    d = d or local_today(); out = []
    for f in s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID")))):
        for side, tid, name in (("HOME", f.home_team_id, f.home_raw), ("AWAY", f.away_team_id, f.away_raw)):
            if tid is None: continue
            rows = pipeline.last_n(s, tid, utcnow())
            sm = pipeline.team_summary(rows)
            ven = pipeline.team_summary([r for r in rows if r["home"] == (side == "HOME")])
            out.append({"fixture_id": f.id, "side": side, "team": name, "last_n": sm["n"],
                        "avg_scored": sm["avg_gf"], "avg_conceded": sm["avg_ga"], "avg_2h_scored": sm["avg_for_2h"],
                        "avg_xg": sm["avg_xg"], "avg_xga": sm["avg_xga"], "avg_bookings": sm["avg_bookings"],
                        "clean_sheet_rate": sm["clean_sheet_rate"], "btts_rate": sm["btts_rate"],
                        "scoring_rate": sm["scoring_rate"], "venue_matches": ven["n"], "venue_avg_scored": ven["avg_gf"],
                        "venue_avg_conceded": ven["avg_ga"], "sample_flag": "REDUCED SAMPLE" if sm["n"] < 10 else "",
                        "form_last5_pts": sum(3 if r["gf"] > r["ga"] else 1 if r["gf"] == r["ga"] else 0 for r in rows[:5]) if rows else None})
    return out


@app.get("/last-ten", dependencies=auth)
def last_ten(d: date | None = None, s=Depends(db)):
    d = d or local_today(); out = []
    names = {t.id: t.name for t in s.scalars(select(Team))}
    for f in s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID")))):
        for tid, nm in ((f.home_team_id, f.home_raw), (f.away_team_id, f.away_raw)):
            if tid is None: continue
            for r in pipeline.last_n(s, tid, utcnow()):
                out.append({"fixture_id": f.id, "team": nm, "date": _iso(r["date"])[:10], "opponent": names.get(r["opponent_id"]),
                            "venue": "H" if r["home"] else "A", "gf": r["gf"], "ga": r["ga"], "ht_for": r["ht_f"], "ht_against": r["ht_a"],
                            "for_2h": r["for_2h"], "xg": r["xg"], "xga": r["xga"], "shots": r["shots"], "sot": r["sot"],
                            "corners": r["corners"], "yellow": r["yellow"], "red": r["red"], "clean_sheet": r["clean_sheet"], "btts": r["btts"]})
    return out


@app.get("/head-to-head", dependencies=auth)
def head_to_head(d: date | None = None, s=Depends(db)):
    d = d or local_today(); out = []
    for f in s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.home_team_id.is_not(None), Fixture.away_team_id.is_not(None),
                                             Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID")))):
        ms = pipeline.h2h(s, f.home_team_id, f.away_team_id, utcnow())
        if not ms:
            out.append({"fixture_id": f.id, "home": f.home_raw, "away": f.away_raw, "meetings": 0, "note": "NO PRIOR MEETINGS IN DATABASE"}); continue
        tot = [m.hg + m.ag for m in ms]
        h2 = [(m.hg + m.ag - m.hg_ht - m.ag_ht) for m in ms if m.hg_ht is not None]
        bks = [(m.yellow_h + m.red_h + m.yellow_a + m.red_a) for m in ms if None not in (m.yellow_h, m.red_h, m.yellow_a, m.red_a)]
        out.append({"fixture_id": f.id, "home": f.home_raw, "away": f.away_raw, "meetings": len(ms), "avg_total_goals": float(np.mean(tot)),
                    "btts_rate": float(np.mean([m.hg > 0 and m.ag > 0 for m in ms])), "zero_zero_rate": float(np.mean([m.hg + m.ag == 0 for m in ms])),
                    "second_half_scoring_rate": float(np.mean([x > 0 for x in h2])) if h2 else None,
                    "avg_bookings_total": float(np.mean(bks)) if bks else None,
                    "home_team_win_rate_at_home": _rate([m for m in ms if m.home_team_id == f.home_team_id], lambda m: m.hg > m.ag),
                    "last_result": f"{ms[0].hg}-{ms[0].ag}", "most_recent": _iso(ms[0].date)[:10],
                    "relevance": "LOW (>5y or few meetings)" if len(ms) < 3 else "STANDARD", "note": "recency-weighted and capped inside model"})
    return out


def _rate(ms, f):
    return float(np.mean([f(m) for m in ms])) if ms else None


@app.get("/availability", dependencies=auth)
def availability(d: date | None = None, s=Depends(db)):
    d = d or local_today(); out = []
    for f in s.scalars(select(Fixture).where(Fixture.match_date == d, Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID")))):
        for tid, nm in ((f.home_team_id, f.home_raw), (f.away_team_id, f.away_raw)):
            if tid is None: continue
            rows = list(s.scalars(select(Availability).where(Availability.team_id == tid)))
            if not rows:
                out.append({"fixture_id": f.id, "team": nm, "player": None, "status": "NO AVAILABILITY DATA", "verified": None, "expected_return": None, "source": None, "last_update": None}); continue
            for a in rows:
                out.append({"fixture_id": f.id, "team": nm, "player": a.player_name, "status": a.status,
                            "verified": "CONFIRMED" if a.verified else "UNVERIFIED", "expected_return": a.expected_return.isoformat() if a.expected_return else None,
                            "source": a.source, "last_update": _iso(a.retrieved_at)})
    return out


@app.get("/referees", dependencies=auth)
def referees(min_matches: int = 5, s=Depends(db)):
    """Referee booking tendencies from stored matches (bookings = yellow + red, both teams)."""
    from .db import Referee
    out = []
    ms_all = list(s.scalars(select(Match).where(Match.referee_id.is_not(None), Match.yellow_h.is_not(None), Match.yellow_a.is_not(None),
                                                Match.red_h.is_not(None), Match.red_a.is_not(None))))
    by = {}
    for m in ms_all:
        by.setdefault(m.referee_id, []).append(m)
    lg = np.mean([m.yellow_h + m.red_h + m.yellow_a + m.red_a for m in ms_all]) if ms_all else None
    for r in s.scalars(select(Referee).order_by(Referee.name)):
        ms = by.get(r.id, [])
        if len(ms) < min_matches: continue
        tot = [m.yellow_h + m.red_h + m.yellow_a + m.red_a for m in ms]
        out.append({"referee": r.name, "matches": len(ms), "avg_bookings_per_match": float(np.mean(tot)),
                    "avg_yellow": float(np.mean([m.yellow_h + m.yellow_a for m in ms])), "avg_red": float(np.mean([m.red_h + m.red_a for m in ms])),
                    "league_avg_bookings": float(lg), "ratio_to_league_raw": float(np.mean(tot) / lg) if lg else None,
                    "note": "raw ratio; the model uses a shrunk factor"})
    return out


@app.get("/raw-data", dependencies=auth)
def raw_data(limit: int = 500, s=Depends(db)):
    names = {t.id: t.name for t in s.scalars(select(Team))}
    cn = {c.id: c.name for c in s.scalars(select(Competition))}
    ms = s.scalars(select(Match).order_by(Match.date.desc()).limit(min(limit, 2000)))
    return [{"date": _iso(m.date)[:10], "competition": cn.get(m.competition_id), "home": names.get(m.home_team_id), "away": names.get(m.away_team_id),
             "hg": m.hg, "ag": m.ag, "hg_ht": m.hg_ht, "ag_ht": m.ag_ht, "xg_h": m.xg_h, "xg_a": m.xg_a, "yellow_h": m.yellow_h, "yellow_a": m.yellow_a,
             "red_h": m.red_h, "red_a": m.red_a, "source": m.source, "retrieved_at": _iso(m.retrieved_at)} for m in ms]


@app.get("/data-quality", dependencies=auth)
def data_quality(d: date | None = None, s=Depends(db)):
    d = d or local_today(); fs = list(s.scalars(select(Fixture).where(Fixture.match_date == d)))
    runs = _latest_runs(s, [f.id for f in fs]) if fs else {}
    out = []
    for f in fs:
        r = runs.get(f.id)
        out.append({"fixture_id": f.id, "match": f"{f.home_raw} v {f.away_raw}", "source": f.source, "state": f.state, "message": f.message,
                    "data_quality": r.data_quality if r else "PENDING", "flags": ", ".join((r.inputs or {}).get("flags", [])) if r else "",
                    "last_n_home": ((r.inputs or {}).get("last_n") or {}).get("home") if r else None,
                    "last_n_away": ((r.inputs or {}).get("last_n") or {}).get("away") if r else None})
    return out


# ---------------- register & validation ----------------

@app.get("/register", dependencies=auth)
def register(limit: int = 5000, s=Depends(db)):
    q = (select(Prediction, PredictionRun, Fixture).join(PredictionRun, Prediction.run_id == PredictionRun.id)
         .join(Fixture, Prediction.fixture_id == Fixture.id).where(Prediction.kind == "prob", Prediction.suppressed == False)  # noqa
         .order_by(Prediction.id.desc()).limit(limit))
    out = []
    for p, r, f in s.execute(q):
        m = MARKET_BY_KEY[p.market]
        if m[4]: continue
        out.append({"prediction_id": p.id, "fixture_id": f.id, "match_date": f.match_date.isoformat(), "competition": f.competition_name,
                    "home": f.home_raw, "away": f.away_raw, "source": f.source, "category": m[1], "market": m[2],
                    "forecast_probability": p.value, "raw_probability": p.raw_value, "timestamp": _iso(r.created_at),
                    "actual": p.actual, "model_version": r.model_version, "data_quality": r.data_quality, "run_id": r.id,
                    "brier_term": None if p.actual is None else (p.value - p.actual) ** 2})
    return out


def _settled(s):
    q = (select(Prediction, Fixture, PredictionRun).join(Fixture, Prediction.fixture_id == Fixture.id)
         .join(PredictionRun, Prediction.run_id == PredictionRun.id)
         .where(Prediction.kind == "prob", Prediction.actual.is_not(None), Prediction.suppressed == False))  # noqa
    return [(p, f, r) for p, f, r in s.execute(q) if not MARKET_BY_KEY[p.market][4]]


def _clean(o):
    """JSON cannot carry NaN/inf: a statistic that cannot be computed yet (too few settled forecasts) becomes null."""
    import math
    if isinstance(o, dict): return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [_clean(v) for v in o]
    if isinstance(o, np.generic): o = o.item()
    if isinstance(o, float) and not math.isfinite(o): return None
    return o


def _band(p):
    return f"{int(min(p, 0.9999) * 10) * 10}-{int(min(p, 0.9999) * 10) * 10 + 10}%"


def _metrics(rows):
    p = np.array([r[0].value for r in rows]); y = np.array([r[0].actual for r in rows])
    return V.summarize(p, y)


@app.get("/validation", dependencies=auth)
def validation(s=Depends(db)):
    rows = _settled(s); out = []
    def add(scope, key, grp):
        if grp:
            m = _metrics(grp); out.append({"scope": scope, "group": key, **m})
    add("OVERALL", "ALL", rows)
    for cat in sorted({MARKET_BY_KEY[r[0].market][1] for r in rows}):
        add("CATEGORY", cat, [r for r in rows if MARKET_BY_KEY[r[0].market][1] == cat])
    for comp in sorted({r[1].competition_name for r in rows}):
        add("COMPETITION", comp, [r for r in rows if r[1].competition_name == comp])
    for b in sorted({_band(r[0].value) for r in rows}):
        add("PROBABILITY BAND", b, [r for r in rows if _band(r[0].value) == b])
    for v in sorted({r[2].model_version for r in rows}):
        add("MODEL VERSION", v, [r for r in rows if r[2].model_version == v])
    return _clean(out)


@app.get("/validation/calibration", dependencies=auth)
def validation_calibration(category: str | None = None, s=Depends(db)):
    rows = _settled(s)
    if category:
        rows = [r for r in rows if MARKET_BY_KEY[r[0].market][1] == category]
    if not rows: return []
    return _clean(V.calibration_bins([r[0].value for r in rows], [r[0].actual for r in rows]))


@app.get("/validation/multiple-testing", dependencies=auth)
def multiple_testing(s=Depends(db)):
    from .db import ModelVersion
    n = sum(v.n_variants_tested for v in s.scalars(select(ModelVersion))) or 1
    return _clean([{"variants_tested": n, "bonferroni_p_threshold_at_0_05": V.bonferroni_threshold(0.05, n),
             "note": "A model change is only accepted as better when its out-of-sample p-value beats this bar."}])


# ---------------- admin (key required) ----------------
import threading  # noqa: E402


@app.api_route("/admin/bootstrap", methods=["GET", "POST"], dependencies=auth)
def admin_bootstrap():
    """Loads competitions + free history in a background thread; poll /status (key 'bootstrap')."""
    from . import bootstrap

    def work():
        ses = get_session()
        try:
            bootstrap.run(ses)
        except Exception as e:
            from .db import set_status
            set_status(ses, "bootstrap", f"ERROR {type(e).__name__}: {e}"[:300]); ses.commit()
        finally:
            ses.close()
    threading.Thread(target=work, daemon=True).start()
    return {"started": True}


@app.api_route("/admin/run/{job}", methods=["GET", "POST"], dependencies=auth)
def admin_run(job: str):
    from . import jobs
    fn = {"fixtures": jobs.fetch_daily_fixtures, "reprocess": jobs.reprocess_today, "settle": jobs.settle,
          "results": jobs.ingest_results_free}.get(job)
    if fn is None:
        raise HTTPException(404, "unknown job")
    try:
        return {"result": fn()}
    except Exception as e:
        raise HTTPException(502, f"{type(e).__name__}: {e}"[:300])


@app.get("/admin/unmatched", dependencies=auth)
def admin_unmatched(s=Depends(db)):
    from .db import AuditLog
    q = select(AuditLog).where(AuditLog.event == "fixture_skipped_unmatched_team").order_by(AuditLog.id.desc()).limit(50)
    return [{"ts": _iso(a.ts), **(a.detail or {})} for a in s.scalars(q)]


class AliasBody(BaseModel):
    team: str
    alias: str


@app.post("/admin/alias", dependencies=auth)
def admin_alias(body: AliasBody, s=Depends(db)):
    from .teams import add_alias
    r = resolve_team(s, body.team)
    if r["status"] != "RESOLVED":
        raise HTTPException(422, f"team '{body.team}' not uniquely identified: {r['candidates']}")
    add_alias(s, r["team_id"], body.alias); s.commit()
    return {"team": r["name"], "alias_added": body.alias}


# ---------------- point-and-click team matching page (browser, key required) ----------------
import html as _html  # noqa: E402
from difflib import SequenceMatcher as _SM  # noqa: E402
from urllib.parse import quote as _q  # noqa: E402

from fastapi.responses import HTMLResponse, RedirectResponse  # noqa: E402


def _similarity(names, cand_norm):
    from .teams import norm
    best = 0.0
    ct = set(cand_norm.split())
    for n in names:
        nn = norm(n)
        if not nn or not cand_norm:
            continue
        t = set(nn.split())
        score = _SM(None, nn, cand_norm).ratio()
        if t and ct and (t <= ct or ct <= t):
            score = max(score, 0.9)
        best = max(best, score)
    return best


def _candidates(s, names, comp_name, k=6):
    from .db import Team
    from .teams import norm
    cn = {c.id: c.name for c in s.scalars(select(Competition))}
    last = {}
    for m in s.execute(select(Match.home_team_id, Match.competition_id, func.max(Match.date)).group_by(Match.home_team_id, Match.competition_id)):
        if m[0] not in last or m[2] > last[m[0]][1]:
            last[m[0]] = (cn.get(m[1], "?"), m[2])
    scored = []
    for t in s.scalars(select(Team)):
        sc = _similarity(names, norm(t.name))
        if sc >= 0.55:
            scored.append((sc + (0.05 if last.get(t.id, ("",))[0] == comp_name else 0), t))
    scored.sort(key=lambda x: -x[0])
    return [(t.id, t.name, last.get(t.id, ("no matches",))[0]) for _, t in scored[:k]]


@app.get("/admin/fix", dependencies=auth, response_class=HTMLResponse)
def admin_fix(s=Depends(db)):
    from .db import AuditLog
    seen, blocks = set(), []
    q = select(AuditLog).where(AuditLog.event == "fixture_skipped_unmatched_team").order_by(AuditLog.id.desc()).limit(80)
    for a in s.scalars(q):
        d = a.detail or {}
        key = (tuple(d.get("home", [])), tuple(d.get("away", [])))
        if key in seen:
            continue
        seen.add(key)
        for side, names in (("home", d.get("home", [])), ("away", d.get("away", []))):
            if not names or any(resolve_team(s, n)["status"] == "RESOLVED" for n in names):
                continue
            opts = "".join(
                f'<a class="b" href="/admin/alias-go?team_id={tid}&names={_q("|".join(names))}">{_html.escape(nm)} <small>({_html.escape(c)})</small></a>'
                for tid, nm, c in _candidates(s, names, d.get("competition", "")))
            blocks.append(f'<div class="c"><b>{_html.escape(names[0])}</b> <small>({_html.escape(d.get("competition", ""))}, {side} team)</small><br>'
                          f'Which team in our history is this?<br>{opts or "<i>No similar team found.</i>"}'
                          f'<a class="n" href="/admin/team-new?name={_q(names[0])}&names={_q("|".join(names))}">None of these: it has no history</a></div>')
    body = "".join(blocks) or "<p><b>Nothing left to fix.</b></p>"
    return HTMLResponse(f"""<html><head><meta name=viewport content="width=device-width"><style>
body{{font-family:sans-serif;max-width:760px;margin:20px auto;padding:0 12px}} .c{{border:1px solid #ccc;border-radius:8px;padding:12px;margin:12px 0}}
.b{{display:inline-block;margin:6px 6px 0 0;padding:8px 12px;background:#1f2a44;color:#fff;border-radius:6px;text-decoration:none}}
.n{{display:block;margin-top:10px;color:#9c0006;font-size:14px}} small{{opacity:.7}}</style></head><body>
<h2>Match team names</h2><p>Click the team that is the same club. Only click when you are sure. Pick "None of these" for a club with no history (its forecast then shows DATA INSUFFICIENT).</p>
{body}<p><a href="/admin/run/fixtures">Re-run today's fixtures</a> &nbsp; <a href="/dashboard">Dashboard</a></p></body></html>""")


@app.get("/admin/alias-go", dependencies=auth)
def admin_alias_go(team_id: int, names: str, s=Depends(db)):
    from .db import Team
    from .teams import add_alias
    if s.get(Team, team_id) is None:
        raise HTTPException(404, "unknown team")
    for n in [x for x in names.split("|") if x.strip()]:
        add_alias(s, team_id, n)
    s.commit()
    return RedirectResponse("/admin/fix", status_code=303)


@app.get("/admin/team-new", dependencies=auth)
def admin_team_new(name: str, names: str, s=Depends(db)):
    from .teams import add_team
    r = resolve_team(s, name)
    if r["status"] != "RESOLVED":
        add_team(s, name, aliases=[x for x in names.split("|") if x.strip()]); s.commit()
    return RedirectResponse("/admin/fix", status_code=303)
