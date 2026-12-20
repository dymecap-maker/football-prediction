"""API-Football (api-sports.io v3) client. Coded to the public v3 documentation; NOT exercised against the live
service in the build sandbox. Key comes from APIFOOTBALL_KEY only. All calls are retried with backoff and every
request is logged to api_request_log."""
import time
from datetime import datetime, timezone

import httpx

from ..config import get_settings
from ..db import ApiRequestLog

BASE = "https://v3.football.api-sports.io"
FINISHED = {"FT", "AET", "PEN"}


class ProviderError(RuntimeError):
    pass


class ApiFootball:
    def __init__(self, session, key: str | None = None, min_interval=0.25):
        self.session, self.key = session, key or get_settings().api_football_key
        self.min_interval, self._last = min_interval, 0.0
        if not self.key:
            raise ProviderError("APIFOOTBALL_KEY is not configured")

    def _get(self, path, params, retries=4):
        last = None
        for attempt in range(retries):
            wait = self.min_interval - (time.time() - self._last)
            if wait > 0:
                time.sleep(wait)
            try:
                r = httpx.get(BASE + path, params=params, headers={"x-apisports-key": self.key}, timeout=30)
                self._last = time.time()
                ok = r.status_code == 200 and not (r.json().get("errors") if r.headers.get("content-type", "").startswith("application/json") else None)
                self.session.add(ApiRequestLog(provider="api-football", endpoint=f"{path}?{params}"[:200], ok=ok,
                                               http_status=r.status_code, error=None if ok else r.text[:300]))
                self.session.commit()
                if r.status_code == 429 or r.status_code >= 500:
                    last = f"HTTP {r.status_code}"; time.sleep(2 ** attempt); continue
                if not ok:
                    raise ProviderError(f"{path}: {r.text[:200]}")
                return r.json()["response"]
            except httpx.HTTPError as e:
                last = str(e); time.sleep(2 ** attempt)
        raise ProviderError(f"{path} failed after retries: {last}")

    def fixtures_on(self, day_iso: str, tz: str):
        return self._get("/fixtures", {"date": day_iso, "timezone": tz})

    def last_matches(self, team_provider_id: int, n=10):
        return self._get("/fixtures", {"team": team_provider_id, "last": n})

    def h2h(self, a: int, b: int, last=15):
        return self._get("/fixtures/headtohead", {"h2h": f"{a}-{b}", "last": last})

    def statistics(self, fixture_id: int):
        return self._get("/fixtures/statistics", {"fixture": fixture_id})

    def injuries(self, fixture_id: int):
        return self._get("/injuries", {"fixture": fixture_id})


def parse_fixture(item) -> dict:
    fx, teams, lg, goals, score = item["fixture"], item["teams"], item["league"], item.get("goals", {}), item.get("score", {})
    return {
        "provider_fixture_id": fx["id"], "status": fx["status"]["short"],
        "kickoff_utc": datetime.fromisoformat(fx["date"]).astimezone(timezone.utc), "referee": fx.get("referee"),
        "competition_provider_id": lg["id"], "competition_name": lg["name"],
        "home_provider_id": teams["home"]["id"], "home_name": teams["home"]["name"],
        "away_provider_id": teams["away"]["id"], "away_name": teams["away"]["name"],
        "hg": goals.get("home"), "ag": goals.get("away"),
        "hg_ht": (score.get("halftime") or {}).get("home"), "ag_ht": (score.get("halftime") or {}).get("away"),
    }


def parse_statistics(stats_response) -> dict:
    """-> {team_provider_id: {yellow, red, shots, sot, corners, xg, poss}} (missing values stay None)."""
    out = {}
    for blk in stats_response:
        d = {s["type"]: s["value"] for s in blk.get("statistics", [])}
        def num(k):
            v = d.get(k)
            if v is None: return None
            try: return float(str(v).rstrip("%"))
            except ValueError: return None
        out[blk["team"]["id"]] = {"yellow": num("Yellow Cards"), "red": num("Red Cards"), "shots": num("Total Shots"),
                                  "sot": num("Shots on Goal"), "corners": num("Corner Kicks"),
                                  "xg": num("expected_goals"), "poss": num("Ball Possession")}
    return out
