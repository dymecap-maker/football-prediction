"""Central configuration. Every secret comes from the environment, never from code or Excel."""
import os
from dataclasses import dataclass, field


def _f(name, default):
    return type(default)(os.environ.get(name, default))


def _norm_url(u):
    """Hosted Postgres providers hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the driver name."""
    for pre in ("postgres://", "postgresql://"):
        if u.startswith(pre):
            return "postgresql+psycopg2://" + u[len(pre):]
    return u


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: _norm_url(os.environ.get("DATABASE_URL", "sqlite:///./footballiq.db")))
    fdo_key: str = field(default_factory=lambda: os.environ.get("FOOTBALL_DATA_ORG_KEY", ""))
    run_scheduler: bool = field(default_factory=lambda: os.environ.get("RUN_SCHEDULER", "0") == "1")
    # API access: Excel Power Query sends this as the HTTP Basic *password* (stored in Excel's credential
    # store, not in any cell or query text). Only a SHA-256 hash is kept server side.
    api_key_sha256: str = field(default_factory=lambda: os.environ.get("API_KEY_SHA256", ""))
    api_football_key: str = field(default_factory=lambda: os.environ.get("APIFOOTBALL_KEY", ""))
    timezone: str = field(default_factory=lambda: os.environ.get("APP_TIMEZONE", "Africa/Lagos"))
    n_sims: int = field(default_factory=lambda: int(os.environ.get("N_SIMS", "50000")))
    base_seed: int = field(default_factory=lambda: int(os.environ.get("BASE_SEED", "20260101")))
    lookback_days: int = field(default_factory=lambda: int(os.environ.get("LOOKBACK_DAYS", "1100")))
    half_life_days: float = field(default_factory=lambda: float(os.environ.get("HALF_LIFE_DAYS", "240")))
    prior_sd: float = field(default_factory=lambda: float(os.environ.get("PRIOR_SD", "0.35")))
    min_matches: int = field(default_factory=lambda: int(os.environ.get("MIN_MATCHES", "5")))
    stale_hours: int = field(default_factory=lambda: int(os.environ.get("STALE_HOURS", "36")))
    use_availability_adjustment: bool = field(default_factory=lambda: os.environ.get("USE_AVAIL_ADJ", "1") == "1")
    availability_cap: float = field(default_factory=lambda: float(os.environ.get("AVAIL_CAP", "0.08")))
    calibration_min_n: int = field(default_factory=lambda: int(os.environ.get("CALIB_MIN_N", "300")))
    holdout_start: str = field(default_factory=lambda: os.environ.get("HOLDOUT_START", ""))  # ISO date, "" = none set


def get_settings() -> Settings:
    return Settings()
