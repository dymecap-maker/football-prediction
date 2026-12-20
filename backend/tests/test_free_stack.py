"""Zero-cost stack: bootstrap loader, MLS 'new' CSV layout, football-data.org fixture feed, alias learning, admin API.
All network is faked; real downloads/API calls are NOT exercised here."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import bootstrap, db as dbm, ingest, jobs
from app.db import Competition, Fixture, Match
from app.fixtures_service import local_today
from tests.synth import TEAMS, make_csv


def _mls_csv(n=60):
    import csv, io, random
    random.seed(1); buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Country", "League", "Season", "Date", "Time", "Home", "Away", "HG", "AG", "Res"])
    d0 = dt.date(2026, 3, 1)
    for i in range(n):
        h, a = random.sample(TEAMS, 2)
        w.writerow(["USA", "MLS", "2026", (d0 + dt.timedelta(days=i)).strftime("%d/%m/%Y"), "20:00", h + " SC", a + " SC", random.randint(0, 3), random.randint(0, 3), "H"])
    return buf.getvalue()


@pytest.fixture()
def empty():
    dbm.init_engine("sqlite:///:memory:")
    s = dbm.get_session(); yield s; s.close()


def test_bootstrap_loads_leagues_and_mls_and_is_idempotent(empty):
    csv_text = make_csv(seed=1, rounds=30)[0]
    def fetch(url):
        if url.endswith("/E0.csv") and "2526" in url: return csv_text
        if url.endswith("/new/USA.csv"): return _mls_csv()
        return None
    rep = bootstrap.run(empty, fetch)
    assert rep["Premier League"].startswith("90 new") or "new matches" in rep["Premier League"]
    n1 = empty.query(Match).count()
    assert n1 > 100
    mls = empty.query(Competition).filter_by(name="MLS").one()
    mls_m = empty.query(Match).filter_by(competition_id=mls.id).all()
    assert len(mls_m) == 60 and all(m.hg_ht is None and m.yellow_h is None for m in mls_m)   # results only: nothing invented
    bootstrap.run(empty, fetch)
    assert empty.query(Match).count() == n1                                                  # idempotent
    assert empty.query(Competition).filter_by(name="Premier League").one().provider_ids == {"football_data_org": "PL"}


def test_free_fixture_feed_learns_aliases_and_skips_unmatched(empty, monkeypatch):
    csv_text = make_csv(seed=2)[0]
    bootstrap.run(empty, lambda u: csv_text if u.endswith("/E0.csv") and "2526" in u else None)
    today = local_today(); ko = dt.datetime.combine(today, dt.time(16, 0), tzinfo=ZoneInfo("Africa/Lagos")).astimezone(dt.timezone.utc)
    base = dict(status="NS", kickoff_utc=ko, referee="Ref 1", competition_code="PL", competition_name="Premier League")
    feed = [dict(base, provider_fixture_id=1, home_names=["Alpha Football Club", "Alpha FC"], away_names=["Bravo United FC", "Bravo United"]),
            dict(base, provider_fixture_id=2, home_names=["Mystery Town"], away_names=["Charlie Town"]),
            dict(base, provider_fixture_id=3, home_names=["Delta City"], away_names=["Echo Rovers"], competition_code="XX")]
    from app.providers import football_data_org as fdo
    monkeypatch.setattr(fdo, "fetch_matches", lambda *a, **k: feed)
    from app import config
    monkeypatch.setenv("FOOTBALL_DATA_ORG_KEY", "x"); monkeypatch.setenv("APIFOOTBALL_KEY", "")
    out = jobs.fetch_daily_fixtures()
    assert out["new"] == 1 and out["skipped_unmatched"] == 2           # 1 unmatched team, 1 non-configured competition
    fx = empty.query(Fixture).filter_by(source="AUTO").one()
    assert fx.state == "PROCESSED" and fx.referee_name == "Ref 1"
    assert empty.query(dbm.AuditLog).filter_by(event="fixture_skipped_unmatched_team").count() == 1


def test_admin_alias_then_unmatched_resolves(empty, auth):
    from app.main import app
    app.router.on_startup.clear(); c = TestClient(app)
    bootstrap.run(empty, lambda u: make_csv(seed=4)[0] if u.endswith("/E0.csv") and "2526" in u else None)
    assert c.get("/admin/unmatched").status_code == 401
    r = c.post("/admin/alias", headers=auth, json={"team": "Alpha FC", "alias": "Alpha Football Club 1901"})
    assert r.status_code == 200
    assert c.post("/admin/alias", headers=auth, json={"team": "Nobody At All", "alias": "x"}).status_code == 422
    assert c.post("/admin/run/nope", headers=auth).status_code == 404


def test_database_url_normalisation():
    from app.config import _norm_url
    assert _norm_url("postgres://u:p@h/db?sslmode=require") == "postgresql+psycopg2://u:p@h/db?sslmode=require"
    assert _norm_url("postgresql://u:p@h/db") == "postgresql+psycopg2://u:p@h/db"
    assert _norm_url("sqlite:///x.db") == "sqlite:///x.db"
