"""One-time (and repeatable) loader: creates competitions and loads free football-data.co.uk history.
Idempotent: matches already stored are skipped. Network access goes through `fetch` so it can be tested offline."""
import httpx

from .db import Competition, audit, set_status, utcnow
from .ingest import get_or_create_competition, load_football_data_csv

BASE = "https://www.football-data.co.uk"
# (file code, name, country, football-data.org code or None, aliases)
LEAGUES = [
    ("E0", "Premier League", "England", "PL", ["English Premier League", "EPL"]),
    ("E1", "Championship", "England", "ELC", ["EFL Championship"]),
    ("SC0", "Scottish Premiership", "Scotland", None, []),
    ("D1", "Bundesliga", "Germany", "BL1", []),
    ("D2", "2. Bundesliga", "Germany", None, []),
    ("I1", "Serie A", "Italy", "SA", []),
    ("I2", "Serie B", "Italy", None, []),
    ("SP1", "La Liga", "Spain", "PD", ["Primera Division", "LaLiga"]),
    ("SP2", "La Liga 2", "Spain", None, ["Segunda Division"]),
    ("F1", "Ligue 1", "France", "FL1", []),
    ("F2", "Ligue 2", "France", None, []),
    ("N1", "Eredivisie", "Netherlands", "DED", []),
    ("B1", "Belgian Pro League", "Belgium", None, ["Jupiler Pro League"]),
    ("P1", "Primeira Liga", "Portugal", "PPL", ["Liga Portugal"]),
    ("T1", "Super Lig", "Turkey", None, ["Turkish Super Lig"]),
    ("G1", "Greek Super League", "Greece", None, []),
]
MLS = ("USA", "MLS", "USA", None, ["Major League Soccer"])
SEASONS = ["2425", "2526", "2627"]


def default_fetch(url: str) -> str | None:
    r = httpx.get(url, timeout=60, follow_redirects=True)
    return r.text if r.status_code == 200 and len(r.text) > 200 else None


def run(session, fetch=default_fetch, seasons=SEASONS):
    report = {}
    set_status(session, "bootstrap", "RUNNING " + utcnow().isoformat()); session.commit()
    for code, name, country, fdo, aliases in LEAGUES:
        comp = get_or_create_competition(session, name, country, {"football_data_org": fdo} if fdo else None, aliases)
        if not comp.aliases: comp.aliases = aliases
        if fdo: comp.provider_ids = {"football_data_org": fdo}
        session.commit()
        got = 0
        for se in seasons:
            try:
                txt = fetch(f"{BASE}/mmz4281/{se}/{code}.csv")
            except Exception as e:
                report[f"{name} {se}"] = f"download error: {type(e).__name__}"; continue
            if txt:
                try:
                    got += load_football_data_csv(session, txt, name, country, se)["new"]
                except Exception as e:      # one bad file must not stop the rest of the load
                    session.rollback()
                    report[f"{name} {se}"] = f"load error: {type(e).__name__}: {str(e)[:120]}"
            else:
                report[f"{name} {se}"] = "not available"
        report[name] = f"{got} new matches"
    code, name, country, fdo, aliases = MLS
    comp = get_or_create_competition(session, name, country, None, aliases)
    comp.aliases = aliases; session.commit()
    try:
        txt = fetch(f"{BASE}/new/USA.csv")
        report[name] = f"{load_football_data_csv(session, txt, name, country)['new']} new matches (results only)" if txt else "not available"
    except Exception as e:
        session.rollback()
        report[name] = f"error: {type(e).__name__}: {str(e)[:120]}"
    from .aliases import apply_aliases
    report["aliases_added"] = apply_aliases(session)
    audit(session, "bootstrap", report)
    set_status(session, "bootstrap", "DONE " + utcnow().isoformat()); session.commit()
    return report
