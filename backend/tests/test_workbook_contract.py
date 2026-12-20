"""Every key a Power Query asks for must exist in the API payload (or the column would silently be null in Excel)."""
import os, sys
from fastapi.testclient import TestClient
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "excel"))
import build_workbook as bw
from app.fixtures_service import local_today

# keys that are legitimately absent when the table is empty are checked only when rows exist
def test_query_columns_match_api(session, auth):
    from app.main import app
    app.router.on_startup.clear(); c = TestClient(app)
    today = local_today().isoformat()
    c.post("/fixtures/manual/sync", headers=auth, json={"client_id": "w", "rows": [
        {"row": 1, "match_date": today, "competition": "Test League", "home": "Alpha FC", "away": "Bravo United", "kickoff": "15:00"}]})
    missing = {}
    for q, (ep, cols) in bw.SPEC.items():
        if q in ("qDailyFixtures", "qValidation", "qCalibration", "qMultiTest") and ep != "validation/multiple-testing":
            pass
        data = c.get("/" + ep, headers=auth)
        assert data.status_code == 200, (q, ep, data.status_code)
        rows = data.json()
        if not rows: continue
        miss = [k for k, _ in cols if k not in rows[0]]
        if miss: missing[q] = miss
    assert not missing, missing
