import base64
import hashlib
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["API_KEY_SHA256"] = hashlib.sha256(b"test-key").hexdigest()
os.environ["APP_TIMEZONE"] = "Africa/Lagos"
os.environ["N_SIMS"] = "20000"

from app import db as dbm  # noqa: E402
from app.ingest import load_football_data_csv  # noqa: E402
from tests.synth import make_csv  # noqa: E402


@pytest.fixture()
def session():
    dbm.init_engine("sqlite:///:memory:")
    s = dbm.get_session()
    csv_text, _, _ = make_csv(seed=3)
    load_football_data_csv(s, csv_text, "Test League", "Testland")
    from app.db import Competition
    c = s.query(Competition).first(); c.aliases = ["TL", "Test Premier"]; s.commit()
    yield s
    s.close()


@pytest.fixture()
def auth():
    tok = base64.b64encode(b"excel:test-key").decode()
    return {"Authorization": f"Basic {tok}"}
