"""football-data.org v4 (free key: 12 competitions, 10 calls/min). Fixtures only; no cards/injuries on the free tier.
Coded to the public docs; not exercised live from the build sandbox."""
import time
from datetime import datetime, timezone

import httpx

from ..config import get_settings
from ..db import ApiRequestLog
from .api_football import ProviderError

BASE = "https://api.football-data.org/v4"
STATUS = {"SCHEDULED": "NS", "TIMED": "NS", "POSTPONED": "PST", "CANCELLED": "CANC", "SUSPENDED": "SUSP",
          "IN_PLAY": "LIVE", "PAUSED": "HT", "FINISHED": "FT", "AWARDED": "AWD"}


def fetch_matches(session, date_from: str, date_to: str, key: str | None = None, retries=3):
    key = key or get_settings().fdo_key
    if not key:
        raise ProviderError("FOOTBALL_DATA_ORG_KEY is not configured")
    last = None
    for a in range(retries):
        try:
            r = httpx.get(f"{BASE}/matches", params={"dateFrom": date_from, "dateTo": date_to}, headers={"X-Auth-Token": key}, timeout=30)
            ok = r.status_code == 200
            session.add(ApiRequestLog(provider="football-data.org", endpoint=f"/matches {date_from}..{date_to}", ok=ok, http_status=r.status_code,
                                      error=None if ok else r.text[:300])); session.commit()
            if r.status_code == 429 or r.status_code >= 500:
                last = f"HTTP {r.status_code}"; time.sleep(8 * (a + 1)); continue
            if not ok:
                raise ProviderError(f"matches: HTTP {r.status_code} {r.text[:200]}")
            return [parse(m) for m in r.json().get("matches", [])]
        except httpx.HTTPError as e:
            last = str(e); time.sleep(2 ** a)
    raise ProviderError(f"matches failed after retries: {last}")


def parse(m):
    refs = m.get("referees") or []
    sc = m.get("score") or {}
    ft, ht = sc.get("fullTime") or {}, sc.get("halfTime") or {}
    return {"provider_fixture_id": m["id"], "status": STATUS.get(m["status"], "UNK"),
            "kickoff_utc": datetime.fromisoformat(m["utcDate"].replace("Z", "+00:00")).astimezone(timezone.utc),
            "referee": refs[0]["name"] if refs else None, "competition_code": m["competition"]["code"],
            "competition_name": m["competition"]["name"],
            "score": {"hg": ft.get("home"), "ag": ft.get("away"), "hg_ht": ht.get("home"), "ag_ht": ht.get("away"),
                      "duration": sc.get("duration")},
            "home_names": [n for n in (m["homeTeam"].get("name"), m["homeTeam"].get("shortName")) if n],
            "away_names": [n for n in (m["awayTeam"].get("name"), m["awayTeam"].get("shortName")) if n]}
