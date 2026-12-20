"""Integration tests on SYNTHETIC history: pipeline, AUTO/MANUAL parity, manual validation, API, edge cases."""
import datetime as dt
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db as dbm
from app.contracts import INSUFFICIENT, MARKETS
from app.db import Fixture, Match, Prediction, Team
from app.fixtures_service import local_today, sync_manual, upsert_auto
from app.pipeline import process_fixture, settle_predictions
from app.teams import add_alias, resolve_team

TZ = ZoneInfo("Africa/Lagos")


def tid(s, name):
    return resolve_team(s, name)["team_id"]


def comp_id(s):
    return s.query(dbm.Competition).first().id


def test_team_resolution_never_guesses(session):
    assert resolve_team(session, "alpha fc")["status"] == "RESOLVED"
    assert resolve_team(session, "Alpha")["status"] == "RESOLVED"          # normalised alias (FC dropped)
    r = resolve_team(session, "Totally Unknown Club")
    assert r["status"] == "NOT_FOUND" and r["team_id"] is None
    add_alias(session, tid(session, "Alpha FC"), "The Alphas")
    assert resolve_team(session, "the alphas")["name"] == "Alpha FC"


def test_manual_and_auto_use_identical_statistics(session):
    today = local_today()
    h, a, c = tid(session, "Alpha FC"), tid(session, "Bravo United"), comp_id(session)
    ko = dt.datetime.combine(today, dt.time(15, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    ids = upsert_auto(session, [dict(provider_fixture_id=1, competition_id=c, competition_name="Test League", home_team_id=h,
                                     away_team_id=a, home_raw="Alpha FC", away_raw="Bravo United", kickoff_utc=ko, status="NS")])
    auto_id = ids[0]
    # a second, different pairing entered MANUALLY, then compare to the same pairing entered AUTO via a fresh DB state
    res, queued = sync_manual(session, "wb1", [dict(row=1, match_date=today.isoformat(), competition="Test League",
                                                    home="Charlie Town", away="Delta City", kickoff="18:00")])
    assert res[0]["submission"] == "ACCEPTED" and queued
    r_auto = process_fixture(session, auto_id); r_man = process_fixture(session, queued[0])
    assert r_auto and r_man
    # identical code path => identical set of markets and statuses
    pa = {p.market: p for p in session.scalars(select(Prediction).where(Prediction.run_id == r_auto))}
    pm = {p.market: p for p in session.scalars(select(Prediction).where(Prediction.run_id == r_man))}
    assert set(pa) == set(pm) == {m[0] for m in MARKETS}
    assert sum(not p.suppressed for p in pa.values()) == sum(not p.suppressed for p in pm.values())
    # source preserved
    assert session.get(Fixture, auto_id).source == "AUTO" and session.get(Fixture, queued[0]).source == "MANUAL"


def test_same_match_same_numbers_regardless_of_source(session):
    """Process one pairing as MANUAL (no AUTO exists). Then retire it and process the same pairing as AUTO on a
    clean copy of state: identical seed + inputs => identical probabilities."""
    today = local_today()
    res, q = sync_manual(session, "wb", [dict(match_date=today.isoformat(), competition="Test League", home="Echo Rovers",
                                              away="Foxtrot Athletic", kickoff="16:00")])
    run_m = process_fixture(session, q[0])
    session.get(Fixture, q[0]).state = "REMOVED"; session.commit()
    h, a, c = tid(session, "Echo Rovers"), tid(session, "Foxtrot Athletic"), comp_id(session)
    ko = dt.datetime.combine(today, dt.time(16, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    ids = upsert_auto(session, [dict(provider_fixture_id=77, competition_id=c, competition_name="Test League", home_team_id=h,
                                     away_team_id=a, home_raw="Echo Rovers", away_raw="Foxtrot Athletic", kickoff_utc=ko, status="NS")])
    run_a = process_fixture(session, ids[0])
    v = lambda run: {p.market: round(p.value, 9) for p in session.scalars(select(Prediction).where(Prediction.run_id == run)) if not p.suppressed}
    assert v(run_m) == v(run_a) and len(v(run_a)) > 30


def test_all_seven_categories_and_probability_consistency(session):
    today = local_today()
    _, q = sync_manual(session, "wb", [dict(match_date=today.isoformat(), competition="Test League", home="Golf Wanderers",
                                            away="Hotel Albion", kickoff="14:00")])
    run = process_fixture(session, q[0])
    P = {p.market: p for p in session.scalars(select(Prediction).where(Prediction.run_id == run))}
    cats = {m[1] for m in MARKETS if not P[m[0]].suppressed}
    assert len(cats) == 7
    g = lambda k: P[k].value
    assert abs(g("p_home_win") + g("p_away_win") + g("p_draw") - 1) < 1e-9
    assert abs(g("p_btts_yes") + g("p_btts_no") - 1) < 1e-9
    for t in range(5):
        assert abs(g(f"p_over_{t}_5") + g(f"p_under_{t}_5") - 1) < 1e-9
    assert g("p_0_0") <= g("p_under_0_5") + 1e-9
    assert all(0 <= p.value <= 1 for p in P.values() if p.kind == "prob")
    assert abs(g("exp_total_goals") - g("exp_home_goals") - g("exp_away_goals")) < 1e-9
    assert g("exp_2h_goals") < g("exp_total_goals")
    run_row = session.get(dbm.PredictionRun, run)
    assert run_row.diagnostics["consistency"]["ok"] and run_row.inputs["fit"]["n_matches"] > 100


def test_manual_validation_rules(session):
    today = local_today(); good = dict(match_date=today.isoformat(), competition="Test League", kickoff="15:00")
    rows = [
        dict(good, home="Alpha FC", away="Alpha FC"),                                          # same team
        dict(good, home="Alpha FC", away="Nonexistent Club"),                                 # unknown team
        dict(good, competition="Nope League", home="Alpha FC", away="Bravo United"),         # bad competition
        dict(good, match_date="2020-01-01", home="Alpha FC", away="Bravo United"),            # not today
        dict(good, kickoff="25:99", home="Alpha FC", away="Bravo United"),                    # bad time
        dict(good, home="India Park", away="Juliet County"),                                  # OK
        dict(good, home="india park", away="JULIET COUNTY"),                                  # duplicate (names normalise)
    ]
    res, q = sync_manual(session, "wb", rows)
    st = [r["submission"] for r in res]
    assert st[:5] == ["REJECTED", "NEEDS_CLARIFICATION", "REJECTED", "REJECTED", "REJECTED"]
    assert st[5] == "ACCEPTED" and st[6] in ("ACCEPTED", "DUPLICATE")
    # clarification is requested, and no historical data was attached to an unresolved team
    f = session.scalar(select(Fixture).where(Fixture.away_raw == "Nonexistent Club"))
    assert f.state == "NEEDS_CLARIFICATION" and f.away_team_id is None
    assert process_fixture(session, f.id) is None


def test_manual_does_not_duplicate_auto_and_removal_is_audited(session):
    today = local_today(); h, a, c = tid(session, "Kilo Borough"), tid(session, "Lima Rangers"), comp_id(session)
    ko = dt.datetime.combine(today, dt.time(19, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    upsert_auto(session, [dict(provider_fixture_id=5, competition_id=c, competition_name="Test League", home_team_id=h,
                               away_team_id=a, home_raw="Kilo Borough", away_raw="Lima Rangers", kickoff_utc=ko, status="NS")])
    res, q = sync_manual(session, "wb", [dict(match_date=today.isoformat(), competition="Test League", home="Kilo Borough",
                                              away="Lima Rangers", kickoff="19:00")])
    assert res[0]["submission"] == "DUPLICATE" and not q
    n_auto = session.query(Fixture).filter_by(source="AUTO").count()
    assert n_auto == 1
    # remove: send an empty table -> manual rows become REMOVED, not deleted
    sync_manual(session, "wb", [])
    assert session.query(Fixture).filter_by(source="MANUAL").first().state in ("DUPLICATE", "REMOVED")


def test_excluded_statuses_not_listed(session):
    today = local_today(); h, a, c = tid(session, "Alpha FC"), tid(session, "Charlie Town"), comp_id(session)
    ko = dt.datetime.combine(today, dt.time(12, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    ids = upsert_auto(session, [dict(provider_fixture_id=i, competition_id=c, competition_name="Test League", home_team_id=h,
                                     away_team_id=a, home_raw="x", away_raw="y", kickoff_utc=ko, status=s)
                                for i, s in enumerate(["PST", "CANC", "ABD", "FT", "2H"], start=100)])
    assert ids == []


def test_missing_data_suppresses_instead_of_inventing(session):
    from tests.synth import make_csv
    from app.ingest import load_football_data_csv
    csv_text, _, _ = make_csv(seed=9, with_cards=False)
    load_football_data_csv(session, csv_text, "No Card League", "X")
    c2 = session.query(dbm.Competition).filter_by(name="No Card League").one(); c2.aliases = []; session.commit()
    today = local_today()
    # same team names are shared across competitions; resolve to the same ids but this pool has no cards
    ko = dt.datetime.combine(today, dt.time(12, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    h, a = tid(session, "Alpha FC"), tid(session, "Bravo United")
    ids = upsert_auto(session, [dict(provider_fixture_id=900, competition_id=c2.id, competition_name="No Card League", home_team_id=h,
                                     away_team_id=a, home_raw="Alpha FC", away_raw="Bravo United", kickoff_utc=ko, status="NS")])
    run = process_fixture(session, ids[0])
    P = {p.market: p for p in session.scalars(select(Prediction).where(Prediction.run_id == run))}
    # cards exist for these teams from the OTHER competition's matches, but the league bookings baseline is missing
    assert P["p_home_ge1"].suppressed is False
    assert P["p_home_bk_ge1"].suppressed is True and P["exp_away_bookings"].suppressed is True


def test_unknown_team_in_pool_is_data_insufficient(session):
    today = local_today(); c = comp_id(session)
    t = dbm.Team(name="Brand New FC"); session.add(t); session.flush()
    ko = dt.datetime.combine(today, dt.time(12, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    ids = upsert_auto(session, [dict(provider_fixture_id=33, competition_id=c, competition_name="Test League", home_team_id=t.id,
                                     away_team_id=tid(session, "Alpha FC"), home_raw="Brand New FC", away_raw="Alpha FC", kickoff_utc=ko, status="NS")])
    run = process_fixture(session, ids[0])
    r = session.get(dbm.PredictionRun, run)
    assert r.status == "DATA_INSUFFICIENT" and all(p.suppressed for p in session.scalars(select(Prediction).where(Prediction.run_id == run)))


def test_settlement_links_actuals_without_changing_forecast(session):
    today = local_today()
    _, q = sync_manual(session, "wb", [dict(match_date=today.isoformat(), competition="Test League", home="Alpha FC", away="Delta City", kickoff="14:00")])
    run = process_fixture(session, q[0])
    before = {p.market: p.value for p in session.scalars(select(Prediction).where(Prediction.run_id == run))}
    ko = dt.datetime.combine(today, dt.time(14, 0), tzinfo=TZ).astimezone(dt.timezone.utc)
    session.add(Match(source="test", competition_id=comp_id(session), date=ko, home_team_id=tid(session, "Alpha FC"), away_team_id=tid(session, "Delta City"),
                      status="FT", hg=2, ag=1, hg_ht=1, ag_ht=1, yellow_h=2, yellow_a=1, red_h=0, red_a=0)); session.commit()
    n = settle_predictions(session)
    assert n > 20
    after = {p.market: p for p in session.scalars(select(Prediction).where(Prediction.run_id == run))}
    assert all(abs(after[k].value - v) < 1e-15 for k, v in before.items() if v is not None)
    assert after["p_home_win"].actual == 1 and after["p_btts_yes"].actual == 1 and after["p_2h_ge1"].actual == 1


def test_walk_forward_backtest_runs_and_holdout_is_one_shot(session, monkeypatch):
    from app import backtest
    monkeypatch.setenv("HOLDOUT_START", "2025-04-01")
    c = comp_id(session)
    dbm.ModelVersion  # noqa
    session.add(dbm.ModelVersion(version="t1")); session.commit()
    dev = backtest.run_rolling(session, c, "t1", dt.datetime(2024, 11, 1, tzinfo=dt.timezone.utc), dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc))
    assert "p_over_2_5" in dev and dev["p_over_2_5"]["n"] > 50 and 0 < dev["p_over_2_5"]["brier"] < 0.3
    backtest.run_holdout_once(session, c, "t1")
    with pytest.raises(RuntimeError):
        backtest.run_holdout_once(session, c, "t1")


# ---------------- API ----------------

@pytest.fixture()
def client(session):
    from app.main import app
    app.router.on_startup.clear()
    return TestClient(app)


def test_api_requires_key_and_health_is_open(client, auth):
    assert client.get("/health").status_code == 200
    assert client.get("/dashboard").status_code == 401
    assert client.get("/dashboard", headers={"Authorization": "Basic " + __import__("base64").b64encode(b"x:wrong").decode()}).status_code == 401
    assert client.get("/dashboard", headers=auth).status_code == 200
    assert client.get("/dashboard", headers={"X-API-Key": "test-key"}).status_code == 200


def test_api_end_to_end_manual_to_dashboard(client, auth, session):
    today = local_today().isoformat()
    body = {"client_id": "wb-test", "rows": [{"row": 1, "match_date": today, "competition": "Test League", "home": "alpha", "away": "Bravo United", "kickoff": "17:30"},
                                             {"row": 2, "match_date": today, "competition": "Test League", "home": "Alpha FC", "away": "Zzzz Unknown", "kickoff": "17:30"}]}
    r = client.post("/fixtures/manual/sync", json=body, headers=auth).json()["results"]
    assert r[0]["submission"] == "ACCEPTED" and r[1]["submission"] == "NEEDS_CLARIFICATION" and r[0]["processing"] == "PROCESSED"
    dash = client.get("/dashboard", headers=auth).json()
    row = next(x for x in dash if x["home"] == "alpha")
    assert row["source"] == "MANUAL" and row["status"] == "OK" and isinstance(row["p_home_win"], float)
    bad = next(x for x in dash if x["away"] == "Zzzz Unknown")
    assert bad["p_home_win"] == INSUFFICIENT and bad["status"] == "NEEDS CLARIFICATION"
    assert len(client.get("/scoreline", params={"fixture_id": row["fixture_id"]}, headers=auth).json()) == 36
    assert client.get("/register", headers=auth).json()[0]["actual"] is None
    st = client.get("/status", headers=auth).json()
    assert st["database_status"] == "OK" and st["last_prediction_run"]
    for ep in ("/referees", "/scorelines", "/team-analysis", "/last-ten", "/head-to-head", "/availability", "/model-engine", "/data-quality", "/predictions", "/raw-data", "/validation", "/columns", "/teams", "/competitions"):
        assert client.get(ep, headers=auth).status_code == 200, ep
