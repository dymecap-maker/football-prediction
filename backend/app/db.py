"""Relational schema (SQLAlchemy 2.0). Works on PostgreSQL (production) and SQLite (tests).
Canonical PostgreSQL DDL is generated from these models by scripts/gen_schema.py."""
from datetime import datetime, timezone

from sqlalchemy import (JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text,
                        UniqueConstraint, create_engine)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow():
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Competition(Base):
    __tablename__ = "competitions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    country: Mapped[str | None] = mapped_column(String(80))
    provider_ids: Mapped[dict | None] = mapped_column(JSON)  # {"api_football": 39, "football_data": "E0"}
    is_cup: Mapped[bool] = mapped_column(Boolean, default=False)
    aliases: Mapped[list | None] = mapped_column(JSON)


class Team(Base):
    __tablename__ = "teams"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    country: Mapped[str | None] = mapped_column(String(80))
    provider_ids: Mapped[dict | None] = mapped_column(JSON)


class TeamAlias(Base):
    __tablename__ = "team_aliases"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    alias_norm: Mapped[str] = mapped_column(String(160), index=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"))
    __table_args__ = (UniqueConstraint("alias_norm", "team_id"),)


class Referee(Base):
    __tablename__ = "referees"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)


class Match(Base):
    """Completed (and historical) matches used for modelling. One row per real match."""
    __tablename__ = "matches"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(40))
    source_match_id: Mapped[str | None] = mapped_column(String(60))
    competition_id: Mapped[int] = mapped_column(ForeignKey("competitions.id"), index=True)
    season: Mapped[str | None] = mapped_column(String(20))
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    home_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    away_team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    status: Mapped[str] = mapped_column(String(12), default="FT")
    is_friendly: Mapped[bool] = mapped_column(Boolean, default=False)
    hg: Mapped[int | None] = mapped_column(Integer)
    ag: Mapped[int | None] = mapped_column(Integer)
    hg_ht: Mapped[int | None] = mapped_column(Integer)
    ag_ht: Mapped[int | None] = mapped_column(Integer)
    xg_h: Mapped[float | None] = mapped_column(Float)
    xg_a: Mapped[float | None] = mapped_column(Float)
    shots_h: Mapped[int | None] = mapped_column(Integer)
    shots_a: Mapped[int | None] = mapped_column(Integer)
    sot_h: Mapped[int | None] = mapped_column(Integer)
    sot_a: Mapped[int | None] = mapped_column(Integer)
    poss_h: Mapped[float | None] = mapped_column(Float)
    corners_h: Mapped[int | None] = mapped_column(Integer)
    corners_a: Mapped[int | None] = mapped_column(Integer)
    yellow_h: Mapped[int | None] = mapped_column(Integer)
    yellow_a: Mapped[int | None] = mapped_column(Integer)
    red_h: Mapped[int | None] = mapped_column(Integer)
    red_a: Mapped[int | None] = mapped_column(Integer)
    referee_id: Mapped[int | None] = mapped_column(ForeignKey("referees.id"))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (UniqueConstraint("source", "source_match_id"),
                      UniqueConstraint("competition_id", "date", "home_team_id", "away_team_id", name="uq_match_identity"))


class Player(Base):
    __tablename__ = "players"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    position: Mapped[str | None] = mapped_column(String(12))  # G/D/M/F
    minutes: Mapped[float | None] = mapped_column(Float)
    starts: Mapped[int | None] = mapped_column(Integer)
    goals: Mapped[float | None] = mapped_column(Float)
    assists: Mapped[float | None] = mapped_column(Float)
    xg: Mapped[float | None] = mapped_column(Float)
    xa: Mapped[float | None] = mapped_column(Float)
    source: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Availability(Base):
    __tablename__ = "availability"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    team_id: Mapped[int] = mapped_column(ForeignKey("teams.id"), index=True)
    player_id: Mapped[int | None] = mapped_column(ForeignKey("players.id"))
    player_name: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(16))  # OUT / SUSPENDED / DOUBTFUL / PROBABLE
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # confirmed by provider/official source
    expected_return: Mapped[Date | None] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(60))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Fixture(Base):
    """Unified fixture identity. `source` is permanent (AUTO | MANUAL)."""
    __tablename__ = "fixtures"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(8))
    provider_fixture_id: Mapped[str | None] = mapped_column(String(60))
    client_id: Mapped[str | None] = mapped_column(String(80), index=True)   # workbook id (MANUAL)
    row_hash: Mapped[str | None] = mapped_column(String(64), index=True)    # identity of a manual row
    match_date: Mapped[Date] = mapped_column(Date, index=True)               # local calendar date
    kickoff_utc: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    competition_id: Mapped[int | None] = mapped_column(ForeignKey("competitions.id"))
    competition_name: Mapped[str] = mapped_column(String(120))
    home_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    away_team_id: Mapped[int | None] = mapped_column(ForeignKey("teams.id"))
    home_raw: Mapped[str] = mapped_column(String(120))
    away_raw: Mapped[str] = mapped_column(String(120))
    referee_name: Mapped[str | None] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(12), default="NS")            # provider status
    # ACCEPTED, NEEDS_CLARIFICATION, DUPLICATE, INVALID, REMOVED, PROCESSING, PROCESSED, DATA_INSUFFICIENT, ERROR
    state: Mapped[str] = mapped_column(String(24), default="ACCEPTED", index=True)
    message: Mapped[str | None] = mapped_column(Text)
    duplicate_of: Mapped[int | None] = mapped_column(Integer)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    __table_args__ = (Index("ix_fixture_identity", "match_date", "home_team_id", "away_team_id"),
                      UniqueConstraint("source", "provider_fixture_id", name="uq_fixture_provider"))


class PredictionRun(Base):
    """One immutable forecast run per fixture per model version/timestamp."""
    __tablename__ = "prediction_runs"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"), index=True)
    model_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    seed: Mapped[int] = mapped_column(Integer)
    n_sims: Mapped[int] = mapped_column(Integer)
    data_quality: Mapped[str] = mapped_column(String(16))
    confidence: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24))  # OK / PARTIAL / DATA_INSUFFICIENT
    inputs: Mapped[dict | None] = mapped_column(JSON)       # traceability: sources, sample sizes, flags, parameters
    diagnostics: Mapped[dict | None] = mapped_column(JSON)  # consistency checks, MC vs analytic, scoreline matrix


class Prediction(Base):
    """Append-only forecast register. probability/ci are never updated after insert; only the
    settlement columns (actual, settled_at) are filled when the match completes."""
    __tablename__ = "predictions"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("prediction_runs.id"), index=True)
    fixture_id: Mapped[int] = mapped_column(ForeignKey("fixtures.id"), index=True)
    category: Mapped[str] = mapped_column(String(24), index=True)
    market: Mapped[str] = mapped_column(String(24), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # prob | expect
    value: Mapped[float | None] = mapped_column(Float)         # final (calibrated if calibrator approved)
    raw_value: Mapped[float | None] = mapped_column(Float)     # uncalibrated model output
    ci_low: Mapped[float | None] = mapped_column(Float)
    ci_high: Mapped[float | None] = mapped_column(Float)
    sim_se: Mapped[float | None] = mapped_column(Float)
    suppressed: Mapped[bool] = mapped_column(Boolean, default=False)
    actual: Mapped[float | None] = mapped_column(Float)        # 1/0 for prob markets, number for expectations
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ModelVersion(Base):
    __tablename__ = "model_versions"
    version: Mapped[str] = mapped_column(String(40), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    parameters: Mapped[dict | None] = mapped_column(JSON)
    notes: Mapped[str | None] = mapped_column(Text)
    n_variants_tested: Mapped[int] = mapped_column(Integer, default=1)  # for multiple-testing correction
    holdout_evaluated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CalibrationRecord(Base):
    __tablename__ = "calibration_records"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    market: Mapped[str] = mapped_column(String(24), index=True)
    model_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    n: Mapped[int] = mapped_column(Integer)
    x_knots: Mapped[list] = mapped_column(JSON)
    y_knots: Mapped[list] = mapped_column(JSON)
    brier_before: Mapped[float] = mapped_column(Float)
    brier_after: Mapped[float] = mapped_column(Float)
    approved: Mapped[bool] = mapped_column(Boolean, default=False)


class BacktestResult(Base):
    __tablename__ = "backtest_results"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    model_version: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    kind: Mapped[str] = mapped_column(String(16))  # rolling | holdout
    scope: Mapped[str] = mapped_column(String(80))
    metrics: Mapped[dict] = mapped_column(JSON)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    event: Mapped[str] = mapped_column(String(60))
    detail: Mapped[dict | None] = mapped_column(JSON)


class SystemStatus(Base):
    __tablename__ = "system_status"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class ApiRequestLog(Base):
    __tablename__ = "api_request_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    provider: Mapped[str] = mapped_column(String(40))
    endpoint: Mapped[str] = mapped_column(String(200))
    ok: Mapped[bool] = mapped_column(Boolean)
    http_status: Mapped[int | None] = mapped_column(Integer)
    error: Mapped[str | None] = mapped_column(Text)


_engine = None
_Session = None


def init_engine(url: str):
    global _engine, _Session
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    if url.startswith("sqlite") and ":memory:" in url:
        from sqlalchemy.pool import StaticPool
        kw["poolclass"] = StaticPool
    _engine = create_engine(url, **kw)
    _Session = sessionmaker(_engine, expire_on_commit=False)
    Base.metadata.create_all(_engine)
    return _engine


def get_session():
    return _Session()


def set_status(session, key: str, value: str):
    row = session.get(SystemStatus, key)
    if row is None:
        session.add(SystemStatus(key=key, value=value, ts=utcnow()))
    else:
        row.value, row.ts = value, utcnow()


def audit(session, event: str, detail: dict | None = None):
    session.add(AuditLog(event=event, detail=detail))
