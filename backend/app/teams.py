"""Team and competition identification. Never guesses: a name resolves only on an exact normalised alias match,
or a single very close fuzzy match with a clear margin over the runner-up. Anything else is returned as
AMBIGUOUS / NOT_FOUND with candidates so the user can be asked to clarify."""
import re
import unicodedata
from difflib import SequenceMatcher

from sqlalchemy import select

from .db import Competition, Team, TeamAlias

_STOP = {"fc", "cf", "afc", "sc", "ac", "as", "ud", "cd", "fk", "sk", "the", "club", "de", "calcio", "sv", "bsc", "1."}


def norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    toks = [t for t in s.split() if t not in _STOP]
    return " ".join(toks)


def add_team(session, name, country=None, provider_ids=None, aliases=()):
    t = Team(name=name, country=country, provider_ids=provider_ids)
    session.add(t); session.flush()
    for a in {name, *aliases}:
        session.add(TeamAlias(alias_norm=norm(a), team_id=t.id))
    return t


def add_alias(session, team_id, alias):
    n = norm(alias)
    exists = session.scalar(select(TeamAlias).where(TeamAlias.alias_norm == n, TeamAlias.team_id == team_id))
    if not exists:
        session.add(TeamAlias(alias_norm=n, team_id=team_id))


def resolve_team(session, raw: str, fuzzy_min=0.92, margin=0.06):
    """Returns dict(status, team_id, name, candidates). status in RESOLVED | AMBIGUOUS | NOT_FOUND."""
    n = norm(raw)
    if not n:
        return {"status": "NOT_FOUND", "team_id": None, "candidates": []}
    rows = session.execute(select(TeamAlias.alias_norm, TeamAlias.team_id)).all()
    exact = {tid for a, tid in rows if a == n}
    if len(exact) == 1:
        tid = next(iter(exact))
        return {"status": "RESOLVED", "team_id": tid, "name": session.get(Team, tid).name, "candidates": []}
    if len(exact) > 1:
        return {"status": "AMBIGUOUS", "team_id": None, "candidates": _names(session, exact)}
    scores = {}
    for a, tid in rows:
        s = SequenceMatcher(None, n, a).ratio()
        if s > scores.get(tid, 0):
            scores[tid] = s
    ranked = sorted(scores.items(), key=lambda kv: -kv[1])
    cands = [tid for tid, s in ranked[:3] if s >= 0.7]
    if ranked and ranked[0][1] >= fuzzy_min and (len(ranked) == 1 or ranked[0][1] - ranked[1][1] >= margin):
        tid = ranked[0][0]
        return {"status": "RESOLVED", "team_id": tid, "name": session.get(Team, tid).name, "candidates": [],
                "fuzzy": round(ranked[0][1], 3)}
    return {"status": "AMBIGUOUS" if cands else "NOT_FOUND", "team_id": None, "candidates": _names(session, cands)}


def _names(session, ids):
    return [session.get(Team, i).name for i in ids]


def resolve_competition(session, raw: str):
    n = norm(raw)
    if not n:
        return None
    for c in session.scalars(select(Competition)):
        if norm(c.name) == n or n in {norm(a) for a in (c.aliases or [])}:
            return c
    return None
