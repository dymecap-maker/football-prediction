"""Scheduled jobs. Run by scheduler.py (a separate process) - independent of Excel and of the web API."""
import logging
from datetime import datetime

from sqlalchemy import select

from .config import get_settings
from .db import Competition, Fixture, audit, get_session, set_status, utcnow
from .fixtures_service import local_today, upsert_auto
from .pipeline import process_fixture, settle_predictions
from .providers.api_football import ApiFootball, ProviderError, parse_fixture
from .teams import add_alias, add_team, resolve_team

log = logging.getLogger("jobs")


def _team_for(session, provider_id, name):
    r = resolve_team(session, name)
    if r["status"] == "RESOLVED":
        return r["team_id"]
    if r["status"] == "AMBIGUOUS":
        return None  # never guess; fixture is skipped and logged
    t = add_team(session, name, provider_ids={"api_football": provider_id})
    return t.id


def _resolve_any(s, names):
    """Try each provider spelling; if one resolves, remember the others as aliases (so later runs match exactly)."""
    hit = None
    for n in names:
        r = resolve_team(s, n)
        if r["status"] == "RESOLVED":
            hit = r["team_id"]; break
    if hit:
        for n in names:
            add_alias(s, hit, n)
    return hit


def fetch_daily_fixtures_free():
    from datetime import timedelta
    from zoneinfo import ZoneInfo
    from .providers import football_data_org as fdo
    cfg = get_settings(); s = get_session()
    try:
        today = local_today()
        comps = {(c.provider_ids or {}).get("football_data_org"): c for c in s.scalars(select(Competition))}
        items, skipped = [], 0
        for p in fdo.fetch_matches(s, (today - timedelta(days=1)).isoformat(), (today + timedelta(days=1)).isoformat()):
            if p["kickoff_utc"].astimezone(ZoneInfo(cfg.timezone)).date() != today:
                continue
            comp = comps.get(p["competition_code"])
            if comp is None:
                skipped += 1; continue
            h, a = _resolve_any(s, p["home_names"]), _resolve_any(s, p["away_names"])
            if h is None or a is None:
                skipped += 1
                audit(s, "fixture_skipped_unmatched_team", {"home": p["home_names"], "away": p["away_names"], "competition": comp.name})
                s.commit(); continue
            items.append({**p, "competition_id": comp.id, "competition_name": comp.name, "home_team_id": h, "away_team_id": a,
                          "home_raw": p["home_names"][-1], "away_raw": p["away_names"][-1]})
        new_ids = upsert_auto(s, items)
        set_status(s, "last_fixture_fetch", utcnow().isoformat()); set_status(s, "api_status", "OK (football-data.org)"); s.commit()
        for fid in new_ids:
            process_fixture(s, fid)
        return {"fetched": len(items), "new": len(new_ids), "skipped_unmatched": skipped}
    except ProviderError as e:
        set_status(s, "api_status", f"ERROR: {e}"[:300]); audit(s, "fetch_failed", {"error": str(e)[:300]}); s.commit(); raise
    finally:
        s.close()


def fetch_daily_fixtures():
    cfg = get_settings()
    if not cfg.api_football_key and cfg.fdo_key:
        return fetch_daily_fixtures_free()
    s = get_session()
    try:
        api = ApiFootball(s)
        day = local_today().isoformat()
        items = []
        skipped = 0
        for raw in api.fixtures_on(day, cfg.timezone):
            p = parse_fixture(raw)
            comp = s.scalar(select(Competition).where(Competition.provider_ids["api_football"].as_integer() == p["competition_provider_id"]))
            if comp is None:      # only configured competitions are eligible (no silent auto-creation of leagues)
                skipped += 1; continue
            h, a = _team_for(s, p["home_provider_id"], p["home_name"]), _team_for(s, p["away_provider_id"], p["away_name"])
            if h is None or a is None:
                skipped += 1; audit(s, "fixture_skipped_ambiguous_team", p | {"kickoff_utc": str(p["kickoff_utc"])}); continue
            items.append({**p, "competition_id": comp.id, "competition_name": comp.name, "home_team_id": h,
                          "away_team_id": a, "home_raw": p["home_name"], "away_raw": p["away_name"]})
        new_ids = upsert_auto(s, items)
        set_status(s, "last_fixture_fetch", utcnow().isoformat()); set_status(s, "api_status", "OK")
        s.commit()
        for fid in new_ids:
            process_fixture(s, fid)
        return {"fetched": len(items), "new": len(new_ids), "skipped": skipped}
    except ProviderError as e:
        set_status(s, "api_status", f"ERROR: {e}"[:300]); audit(s, "fetch_failed", {"error": str(e)[:300]}); s.commit()
        log.error("fixture fetch failed: %s", e); raise
    finally:
        s.close()


def reprocess_today():
    """Refresh forecasts for today's fixtures (picks up new availability / results data)."""
    s = get_session()
    try:
        ids = [f.id for f in s.scalars(select(Fixture).where(Fixture.match_date == local_today(),
                                                             Fixture.state.in_(("ACCEPTED", "PROCESSED", "DATA_INSUFFICIENT"))))]
        for i in ids:
            process_fixture(s, i)
        return len(ids)
    finally:
        s.close()


def settle():
    s = get_session()
    try:
        return settle_predictions(s)
    finally:
        s.close()


def ingest_results_free():
    """Store FINISHED scores from the free football-data.org feed (yesterday + today), then settle forecasts.
    Score + half-time only (no cards on the free tier): goal markets settle now; card markets settle when the
    football-data.co.uk file later supplies the cards (ingest fills them in)."""
    from datetime import datetime as _dt, timedelta, timezone as _tz
    from .db import Match
    from .providers import football_data_org as fdo
    s = get_session()
    try:
        today = local_today()
        comps = {(c.provider_ids or {}).get("football_data_org"): c for c in s.scalars(select(Competition))}
        added = skipped = 0
        for p in fdo.fetch_matches(s, (today - timedelta(days=2)).isoformat(), today.isoformat()):
            sc = p.get("score") or {}
            if p["status"] != "FT" or sc.get("hg") is None or sc.get("ag") is None or sc.get("duration") not in (None, "REGULAR"):
                continue
            comp = comps.get(p["competition_code"])
            h, a = _resolve_any(s, p["home_names"]), _resolve_any(s, p["away_names"])
            if comp is None or h is None or a is None:
                skipped += 1; continue
            k = p["kickoff_utc"]; d = _dt(k.year, k.month, k.day, tzinfo=_tz.utc)
            if s.scalar(select(Match.id).where(Match.competition_id == comp.id, Match.home_team_id == h, Match.away_team_id == a,
                                               Match.date >= d - timedelta(days=1), Match.date <= d + timedelta(days=1))):
                continue
            s.add(Match(source="football-data.org", competition_id=comp.id, season=None, date=d, home_team_id=h, away_team_id=a,
                        status="FT", is_friendly=False, hg=sc["hg"], ag=sc["ag"], hg_ht=sc.get("hg_ht"), ag_ht=sc.get("ag_ht")))
            added += 1
        s.commit()
        settled = settle_predictions(s)
        return {"results_added": added, "skipped": skipped, "forecast_rows_settled": settled}
    finally:
        s.close()
