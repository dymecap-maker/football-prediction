"""Known spellings used by football-data.org for clubs stored under football-data.co.uk names (big five leagues).
Best effort from public naming; a wrong or unused spelling is harmless (it simply never matches). Anything not
listed is reported at /admin/unmatched and fixed with /admin/alias. Never guessed."""
from sqlalchemy import select

from .db import TeamAlias
from .teams import add_alias, norm

ALIASES = {
    # Premier League
    "Bournemouth": ["AFC Bournemouth"], "Brighton": ["Brighton & Hove Albion FC"], "Leeds": ["Leeds United FC"],
    "Man City": ["Manchester City FC"], "Man United": ["Manchester United FC"], "Newcastle": ["Newcastle United FC"],
    "Nott'm Forest": ["Nottingham Forest FC"], "Tottenham": ["Tottenham Hotspur FC"], "West Ham": ["West Ham United FC"],
    "Wolves": ["Wolverhampton Wanderers FC"], "Sunderland": ["Sunderland AFC"],
    # La Liga
    "Ath Madrid": ["Club Atlético de Madrid", "Atletico Madrid"], "Ath Bilbao": ["Athletic Club"], "Betis": ["Real Betis Balompié"],
    "Sociedad": ["Real Sociedad de Fútbol"], "Celta": ["RC Celta de Vigo"], "Vallecano": ["Rayo Vallecano de Madrid"],
    "Espanol": ["RCD Espanyol de Barcelona"], "Alaves": ["Deportivo Alavés"], "Osasuna": ["CA Osasuna"], "Mallorca": ["RCD Mallorca"],
    "Barcelona": ["FC Barcelona"], "Real Madrid": ["Real Madrid CF"],
    # Serie A
    "Inter": ["FC Internazionale Milano"], "Milan": ["AC Milan"], "Napoli": ["SSC Napoli"], "Roma": ["AS Roma"], "Lazio": ["SS Lazio"],
    "Atalanta": ["Atalanta BC"], "Fiorentina": ["ACF Fiorentina"], "Bologna": ["Bologna FC 1909"], "Verona": ["Hellas Verona FC"],
    "Parma": ["Parma Calcio 1913"], "Como": ["Como 1907"], "Sassuolo": ["US Sassuolo Calcio"], "Lecce": ["US Lecce"],
    "Udinese": ["Udinese Calcio"], "Cagliari": ["Cagliari Calcio"], "Genoa": ["Genoa CFC"], "Pisa": ["AC Pisa 1909"],
    # Bundesliga
    "Bayern Munich": ["FC Bayern München"], "Dortmund": ["Borussia Dortmund"], "Leverkusen": ["Bayer 04 Leverkusen"],
    "Ein Frankfurt": ["Eintracht Frankfurt"], "Stuttgart": ["VfB Stuttgart"], "M'gladbach": ["Borussia Mönchengladbach"],
    "Wolfsburg": ["VfL Wolfsburg"], "Freiburg": ["SC Freiburg"], "Hoffenheim": ["TSG 1899 Hoffenheim"], "Mainz": ["1. FSV Mainz 05"],
    "Union Berlin": ["1. FC Union Berlin"], "Werder Bremen": ["SV Werder Bremen"], "Augsburg": ["FC Augsburg"],
    "Heidenheim": ["1. FC Heidenheim 1846"], "St Pauli": ["FC St. Pauli 1910"], "FC Koln": ["1. FC Köln"], "Hamburg": ["Hamburger SV"],
    # Ligue 1
    "Paris SG": ["Paris Saint-Germain FC"], "Marseille": ["Olympique de Marseille"], "Lyon": ["Olympique Lyonnais"],
    "Monaco": ["AS Monaco FC"], "Lille": ["Lille OSC"], "Nice": ["OGC Nice"], "Lens": ["Racing Club de Lens"],
    "Rennes": ["Stade Rennais FC 1901"], "Strasbourg": ["RC Strasbourg Alsace"], "Brest": ["Stade Brestois 29"],
    "Reims": ["Stade de Reims"], "Angers": ["Angers SCO"], "Auxerre": ["AJ Auxerre"],
}


def apply_aliases(session) -> int:
    added = 0
    for canon, alts in ALIASES.items():
        ids = {r for r in session.scalars(select(TeamAlias.team_id).where(TeamAlias.alias_norm == norm(canon)))}
        if len(ids) != 1:
            continue
        tid = next(iter(ids))
        for a in alts:
            if not session.scalar(select(TeamAlias.id).where(TeamAlias.alias_norm == norm(a), TeamAlias.team_id == tid)):
                add_alias(session, tid, a); added += 1
    session.commit()
    return added
