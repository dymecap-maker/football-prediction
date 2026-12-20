"""Fixture intake for both sources. AUTO and MANUAL fixtures are stored in the same table with a permanent
`source` and are processed by the same `pipeline.process_fixture`."""
import hashlib
from datetime import date, datetime, time, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select

from .config import get_settings
from .db import Fixture, audit
from .teams import norm, resolve_competition, resolve_team

EXCLUDED_STATUSES = {"PST", "CANC", "ABD", "AWD", "WO", "FT", "AET", "PEN", "SUSP", "INT"}  # not pre-match
LIVE_OR_DONE = {"1H", "HT", "2H", "ET", "BT", "P", "LIVE", "FT", "AET", "PEN"}


def local_today():
    return datetime.now(ZoneInfo(get_settings().timezone)).date()


def _parse_date(v):
    if isinstance(v, date):
        return v
    return datetime.strptime(str(v)[:10], "%Y-%m-%d").date()


def _parse_time(v):
    if v in (None, ""):
        return None
    if isinstance(v, time):
        return v
    s = str(v).strip()
    for f in ("%H:%M", "%H:%M:%S", "%I:%M %p"):
        try:
            return datetime.strptime(s, f).time()
        except ValueError:
            pass
    raise ValueError(f"bad kickoff time '{v}' (use HH:MM)")


def _kickoff_utc(d: date, t: time | None):
    if t is None:
        return None
    return datetime.combine(d, t, tzinfo=ZoneInfo(get_settings().timezone)).astimezone(timezone.utc)


def row_hash(client_id, d, comp, home, away):
    return hashlib.sha256(f"{client_id}|{d}|{norm(comp)}|{norm(home)}|{norm(away)}".encode()).hexdigest()


def sync_manual(session, client_id: str, rows: list[dict]):
    """Idempotent sync of the workbook's MANUAL MATCH INPUT table. Rows absent from a later sync are marked
    REMOVED (never deleted - the audit trail is kept). Returns per-row status for display in Excel."""
    results, seen, to_process = [], set(), []
    today = local_today()
    for i, r in enumerate(rows):
        raw_home, raw_away, raw_comp = (r.get("home") or "").strip(), (r.get("away") or "").strip(), (r.get("competition") or "").strip()
        if not (raw_home or raw_away or raw_comp or r.get("match_date")):
            continue  # blank row
        res = {"row": r.get("row", i + 1), "submission": "REJECTED", "processing": "NOT_QUEUED", "message": "",
               "home_resolved": None, "away_resolved": None, "fixture_id": None}
        try:
            d = _parse_date(r.get("match_date"))
        except Exception:
            res["message"] = "Invalid match date (use YYYY-MM-DD)"; results.append(res); continue
        if d != today:
            res["message"] = f"Date must be today ({today}) in {get_settings().timezone}"; results.append(res); continue
        try:
            t = _parse_time(r.get("kickoff"))
        except ValueError as e:
            res["message"] = str(e); results.append(res); continue
        if not (raw_home and raw_away):
            res["message"] = "Home and away team are required"; results.append(res); continue
        if norm(raw_home) == norm(raw_away):
            res["message"] = "Home and away team are identical"; results.append(res); continue
        comp = resolve_competition(session, raw_comp)
        if comp is None:
            res["message"] = f"Unknown competition '{raw_comp}'. Choose from the dropdown."; results.append(res); continue
        h, a = resolve_team(session, raw_home), resolve_team(session, raw_away)
        rh = row_hash(client_id, d, comp.name, raw_home, raw_away)
        seen.add(rh)
        fx = session.scalar(select(Fixture).where(Fixture.row_hash == rh, Fixture.source == "MANUAL"))
        if fx is None:
            fx = Fixture(source="MANUAL", client_id=client_id, row_hash=rh, match_date=d, kickoff_utc=_kickoff_utc(d, t),
                         competition_id=comp.id, competition_name=comp.name, home_raw=raw_home, away_raw=raw_away,
                         provider_fixture_id=(str(r["fixture_id"]).strip() or None) if r.get("fixture_id") else None)
            session.add(fx)
        elif fx.state == "REMOVED":
            fx.state = "ACCEPTED"
        fx.competition_id, fx.competition_name, fx.kickoff_utc = comp.id, comp.name, _kickoff_utc(d, t)
        if h["status"] != "RESOLVED" or a["status"] != "RESOLVED":
            fx.state = "NEEDS_CLARIFICATION"
            bits = []
            for nm, rr in ((raw_home, h), (raw_away, a)):
                if rr["status"] != "RESOLVED":
                    c = ", ".join(rr["candidates"]) or "no close match"
                    bits.append(f"'{nm}' not identified ({rr['status']}): {c}")
            fx.message = "; ".join(bits)
            fx.home_team_id = h.get("team_id"); fx.away_team_id = a.get("team_id")
            res.update(submission="NEEDS_CLARIFICATION", message=fx.message, fixture_id=None)
            session.flush(); res["fixture_id"] = fx.id; results.append(res); continue
        fx.home_team_id, fx.away_team_id = h["team_id"], a["team_id"]
        res["home_resolved"], res["away_resolved"] = h["name"], a["name"]
        dup = session.scalar(select(Fixture).where(Fixture.match_date == d, Fixture.home_team_id == h["team_id"],
                                                   Fixture.away_team_id == a["team_id"], Fixture.id != (fx.id or -1),
                                                   Fixture.state.notin_(("REMOVED", "DUPLICATE", "INVALID",
                                                                         "NEEDS_CLARIFICATION"))))
        session.flush()
        if dup is not None and dup.id != fx.id:
            fx.state, fx.duplicate_of = "DUPLICATE", dup.id
            fx.message = f"Already present as fixture {dup.id} ({dup.source})"
            res.update(submission="DUPLICATE", message=fx.message, fixture_id=fx.id, processing=dup.state)
            results.append(res); continue
        fx.message = None
        if fx.state in ("NEEDS_CLARIFICATION", "DUPLICATE", "INVALID", "ACCEPTED", "ERROR"):
            fx.state = "ACCEPTED"
            to_process.append(fx.id)
        res.update(submission="ACCEPTED", processing=fx.state, fixture_id=fx.id, message="Queued" if fx.state == "ACCEPTED" else "")
        results.append(res)
    # rows removed from the sheet
    for fx in session.scalars(select(Fixture).where(Fixture.source == "MANUAL", Fixture.client_id == client_id,
                                                    Fixture.match_date == today,
                                                    Fixture.state.notin_(("REMOVED",)))):
        if fx.row_hash not in seen:
            fx.state, fx.message = "REMOVED", "Removed from workbook"
    audit(session, "manual_sync", {"client": client_id, "rows": len(rows), "queued": len(to_process)})
    session.commit()
    for r in results:   # refresh processing state
        if r["fixture_id"]:
            r["processing"] = session.get(Fixture, r["fixture_id"]).state
    return results, to_process


def upsert_auto(session, items: list[dict]):
    """items: dicts from a provider, already normalised: provider_fixture_id, competition_id, home_team_id,
    away_team_id, kickoff_utc(datetime), status, referee. Returns ids of NEW fixtures to process."""
    tz = ZoneInfo(get_settings().timezone)
    new_ids = []
    for it in items:
        if it["status"] in EXCLUDED_STATUSES or it["status"] in LIVE_OR_DONE:
            continue
        d = it["kickoff_utc"].astimezone(tz).date()
        fx = session.scalar(select(Fixture).where(Fixture.source == "AUTO",
                                                  Fixture.provider_fixture_id == str(it["provider_fixture_id"])))
        if fx is None:
            existing = session.scalar(select(Fixture).where(Fixture.match_date == d, Fixture.home_team_id == it["home_team_id"],
                                                            Fixture.away_team_id == it["away_team_id"],
                                                            Fixture.state.notin_(("REMOVED", "DUPLICATE"))))
            if existing is not None and existing.source == "MANUAL":
                # AUTO is authoritative: the manual duplicate is retired, the AUTO row is created
                existing.state, existing.message = "DUPLICATE", "Superseded by automated fixture"
            elif existing is not None:
                continue
            fx = Fixture(source="AUTO", provider_fixture_id=str(it["provider_fixture_id"]), match_date=d,
                         kickoff_utc=it["kickoff_utc"], competition_id=it["competition_id"],
                         competition_name=it["competition_name"], home_team_id=it["home_team_id"],
                         away_team_id=it["away_team_id"], home_raw=it["home_raw"], away_raw=it["away_raw"],
                         referee_name=it.get("referee"), status=it["status"], state="ACCEPTED")
            session.add(fx); session.flush(); new_ids.append(fx.id)
        else:
            fx.status, fx.kickoff_utc, fx.referee_name = it["status"], it["kickoff_utc"], it.get("referee") or fx.referee_name
    session.commit()
    return new_ids
