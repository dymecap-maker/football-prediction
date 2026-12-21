"""Historical data ingestion. football-data.co.uk CSV (free: results, HT, cards, shots, referee) is the bulk
historical source; API-Football supplies fixtures, recent matches, statistics (cards, xG where present) and
injuries. NOTHING here is verified against live providers in the build sandbox (network allow-list) - see
docs/STATUS.md."""
import csv
import io
from datetime import datetime, timezone

from sqlalchemy import select

from .db import Competition, Match, Referee, audit
from .teams import add_team, norm, resolve_team


def _int(v):
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


def get_or_create_competition(session, name, country=None, provider_ids=None, aliases=None):
    c = session.scalar(select(Competition).where(Competition.name == name))
    if c is None:
        c = Competition(name=name, country=country, provider_ids=provider_ids, aliases=aliases or [])
        session.add(c); session.flush()
    return c


def get_or_create_team(session, raw, country=None):
    cache = session.info.setdefault("team_cache", {})     # per-session: never leaks across databases/sessions
    key = norm(raw)
    if key in cache:
        return cache[key]
    tid = _resolve_or_create(session, raw, country)
    cache[key] = tid
    return tid


def _resolve_or_create(session, raw, country=None):
    """Bulk history comes from ONE consistently-spelled source, so only an exact normalised alias match is
    accepted; anything else is a new team. Fuzzy matching is reserved for names a person types by hand."""
    from sqlalchemy import select as _sel
    from .db import TeamAlias
    ids = {r for r in session.scalars(_sel(TeamAlias.team_id).where(TeamAlias.alias_norm == norm(raw)))}
    if len(ids) >= 1:
        return sorted(ids)[0]
    return add_team(session, raw.strip(), country=country).id


def _referee(session, name):
    if not name:
        return None
    r = session.scalar(select(Referee).where(Referee.name == name.strip()))
    if r is None:
        r = Referee(name=name.strip()); session.add(r); session.flush()
    return r.id


def load_football_data_csv(session, text: str, competition_name: str, country=None, season=None, min_date=None):
    """Parse a football-data.co.uk CSV export. Rows without a final score are skipped (never filled)."""
    comp = get_or_create_competition(session, competition_name, country)
    n_new = n_skip = 0
    # one query up front instead of one per CSV row (the per-row check was very slow on a remote free database)
    seen = {(m_d.date(), m_h, m_a) for m_d, m_h, m_a in session.execute(
        select(Match.date, Match.home_team_id, Match.away_team_id).where(Match.competition_id == comp.id))}
    fill = {(m_d.date(), m_h, m_a): m_id for m_id, m_d, m_h, m_a in session.execute(
        select(Match.id, Match.date, Match.home_team_id, Match.away_team_id).where(
            Match.competition_id == comp.id, Match.source == "football-data.org", Match.yellow_h.is_(None)))}
    for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))):
        if "HomeTeam" not in row and "Home" in row:      # football-data.co.uk "new" layout (MLS etc.): FT only
            row = {"Date": row.get("Date"), "HomeTeam": row.get("Home"), "AwayTeam": row.get("Away"),
                   "FTHG": row.get("HG"), "FTAG": row.get("AG")}
        hg, ag = _int(row.get("FTHG")), _int(row.get("FTAG"))
        ds = (row.get("Date") or "").strip()
        if hg is None or ag is None or not ds:
            n_skip += 1; continue
        for fmt in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                d = datetime.strptime(ds, fmt).replace(tzinfo=timezone.utc); break
            except ValueError:
                d = None
        if d is None or (min_date is not None and d < min_date):
            n_skip += 1; continue
        h = get_or_create_team(session, row["HomeTeam"], country); a = get_or_create_team(session, row["AwayTeam"], country)
        if (d.date(), h, a) in seen:
            fid = fill.pop((d.date(), h, a), None)       # result came first from the live feed: add the cards / HT / referee
            if fid is not None and _int(row.get("HY")) is not None:
                m = session.get(Match, fid)
                for col, key in (("hg_ht", "HTHG"), ("ag_ht", "HTAG"), ("shots_h", "HS"), ("shots_a", "AS"), ("sot_h", "HST"),
                                 ("sot_a", "AST"), ("corners_h", "HC"), ("corners_a", "AC"), ("yellow_h", "HY"), ("yellow_a", "AY"),
                                 ("red_h", "HR"), ("red_a", "AR")):
                    if getattr(m, col) is None: setattr(m, col, _int(row.get(key)))
                if m.referee_id is None: m.referee_id = _referee(session, row.get("Referee"))
            n_skip += 1; continue
        seen.add((d.date(), h, a))
        session.add(Match(source="football-data", competition_id=comp.id, season=season, date=d,
                          home_team_id=h, away_team_id=a, status="FT", is_friendly=False, hg=hg, ag=ag,
                          hg_ht=_int(row.get("HTHG")), ag_ht=_int(row.get("HTAG")),
                          shots_h=_int(row.get("HS")), shots_a=_int(row.get("AS")),
                          sot_h=_int(row.get("HST")), sot_a=_int(row.get("AST")),
                          corners_h=_int(row.get("HC")), corners_a=_int(row.get("AC")),
                          yellow_h=_int(row.get("HY")), yellow_a=_int(row.get("AY")),
                          red_h=_int(row.get("HR")), red_a=_int(row.get("AR")),
                          referee_id=_referee(session, row.get("Referee"))))
        n_new += 1
    audit(session, "ingest_football_data", {"competition": competition_name, "new": n_new, "skipped": n_skip})
    session.commit()
    return {"new": n_new, "skipped": n_skip}
