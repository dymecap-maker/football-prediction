"""Second-half share model.

Full-time team goals are simulated first; second-half goals for a team are then Binomial(goals, share), where
`share` is the probability that a goal falls in the second half. The share is modelled separately from the
first half: league 2H share and team-specific scoring / conceding 2H shares are estimated with Beta-style
shrinkage (prior strength k goals) and combined on the logit scale. Nothing assumes 1H and 2H are equal.

NOT modelled (no reliable per-match data in the configured providers): substitution patterns and fatigue.
They are therefore not claimed as inputs.
"""
import numpy as np


def _logit(p):
    p = np.clip(p, 1e-4, 1 - 1e-4)
    return np.log(p / (1 - p))


def _expit(x):
    return 1 / (1 + np.exp(-x))


def second_half_shares(team_rows, opp_rows, league_share, k=40.0):
    """team_rows / opp_rows: lists of dicts {for_2h, gf, against_2h, ga}.
    Returns (share_for_team, concentration) for the team scoring against the opponent.
    """
    s0 = float(league_share)
    f2 = sum(r["for_2h"] for r in team_rows); ft = sum(r["gf"] for r in team_rows)
    a2 = sum(r["against_2h"] for r in opp_rows); at = sum(r["ga"] for r in opp_rows)
    s_for = (f2 + k * s0) / (ft + k)       # team's own 2H scoring share, shrunk to league
    s_agn = (a2 + k * s0) / (at + k)       # opponent's 2H conceding share, shrunk to league
    z = _logit(s0) + (_logit(s_for) - _logit(s0)) + (_logit(s_agn) - _logit(s0))
    share = float(np.clip(_expit(z), 0.35, 0.70))
    conc = float(max(60.0, ft + at + 2 * k))   # Beta concentration reflecting evidence behind the share
    return share, conc


def draw_shares(rng, share, conc, n):
    a, b = share * conc, (1 - share) * conc
    return rng.beta(a, b, size=n)
