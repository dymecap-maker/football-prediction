"""Single source of truth for the seven permitted categories and their output keys.
The Excel builder, the API and the settlement logic all read this list, so they cannot drift apart."""

CATEGORIES = {
    "SECOND_HALF_GOALS": "Second-Half Goals",
    "HOME_AWAY_WIN": "Home or Away Win",
    "TEAM_GOALS": "Individual Team Goals",
    "TEAM_BOOKINGS": "Individual Team Bookings",
    "TOTAL_GOALS": "Total Match Goals",
    "BARREN_DRAW": "Barren Draw",
    "BTTS": "Both Teams To Score",
}

# (key, category, label, kind, internal)
MARKETS = [
    ("exp_2h_goals", "SECOND_HALF_GOALS", "Exp 2H Goals", "expect", False),
    ("p_2h_ge1", "SECOND_HALF_GOALS", "2H Goals ≥1", "prob", False),
    ("p_2h_ge2", "SECOND_HALF_GOALS", "2H Goals ≥2", "prob", False),
    ("p_2h_ge3", "SECOND_HALF_GOALS", "2H Goals ≥3", "prob", False),
    ("p_home_win", "HOME_AWAY_WIN", "Home Win", "prob", False),
    ("p_away_win", "HOME_AWAY_WIN", "Away Win", "prob", False),
    ("p_draw", "HOME_AWAY_WIN", "Draw (internal)", "prob", True),
    ("exp_home_goals", "TEAM_GOALS", "Exp Home Goals (xG model)", "expect", False),
    ("exp_away_goals", "TEAM_GOALS", "Exp Away Goals (xG model)", "expect", False),
    ("p_home_ge1", "TEAM_GOALS", "Home Scores ≥1", "prob", False),
    ("p_home_ge2", "TEAM_GOALS", "Home Scores ≥2", "prob", False),
    ("p_home_ge3", "TEAM_GOALS", "Home Scores ≥3", "prob", False),
    ("p_away_ge1", "TEAM_GOALS", "Away Scores ≥1", "prob", False),
    ("p_away_ge2", "TEAM_GOALS", "Away Scores ≥2", "prob", False),
    ("p_away_ge3", "TEAM_GOALS", "Away Scores ≥3", "prob", False),
    ("exp_home_bookings", "TEAM_BOOKINGS", "Exp Home Bookings", "expect", False),
    ("exp_away_bookings", "TEAM_BOOKINGS", "Exp Away Bookings", "expect", False),
    ("p_home_bk_ge1", "TEAM_BOOKINGS", "Home Bookings ≥1", "prob", False),
    ("p_home_bk_eq2", "TEAM_BOOKINGS", "Home Bookings =2", "prob", False),
    ("p_home_bk_eq3", "TEAM_BOOKINGS", "Home Bookings =3", "prob", False),
    ("p_home_bk_ge4", "TEAM_BOOKINGS", "Home Bookings ≥4", "prob", False),
    ("p_away_bk_ge1", "TEAM_BOOKINGS", "Away Bookings ≥1", "prob", False),
    ("p_away_bk_eq2", "TEAM_BOOKINGS", "Away Bookings =2", "prob", False),
    ("p_away_bk_eq3", "TEAM_BOOKINGS", "Away Bookings =3", "prob", False),
    ("p_away_bk_ge4", "TEAM_BOOKINGS", "Away Bookings ≥4", "prob", False),
    ("exp_total_goals", "TOTAL_GOALS", "Exp Total Goals", "expect", False),
    ("p_over_0_5", "TOTAL_GOALS", "Over 0.5", "prob", False),
    ("p_over_1_5", "TOTAL_GOALS", "Over 1.5", "prob", False),
    ("p_over_2_5", "TOTAL_GOALS", "Over 2.5", "prob", False),
    ("p_over_3_5", "TOTAL_GOALS", "Over 3.5", "prob", False),
    ("p_over_4_5", "TOTAL_GOALS", "Over 4.5", "prob", False),
    ("p_under_0_5", "TOTAL_GOALS", "Under 0.5", "prob", False),
    ("p_under_1_5", "TOTAL_GOALS", "Under 1.5", "prob", False),
    ("p_under_2_5", "TOTAL_GOALS", "Under 2.5", "prob", False),
    ("p_under_3_5", "TOTAL_GOALS", "Under 3.5", "prob", False),
    ("p_under_4_5", "TOTAL_GOALS", "Under 4.5", "prob", False),
    ("p_0_0", "BARREN_DRAW", "Barren Draw 0-0", "prob", False),
    ("p_btts_yes", "BTTS", "BTTS Yes", "prob", False),
    ("p_btts_no", "BTTS", "BTTS No", "prob", False),
]

MARKET_BY_KEY = {m[0]: m for m in MARKETS}
PROB_KEYS = [m[0] for m in MARKETS if m[3] == "prob"]
VISIBLE_MARKETS = [m for m in MARKETS if not m[4]]

# Which input data each category needs. Missing => that category is DATA INSUFFICIENT.
CATEGORY_REQUIRES = {
    "SECOND_HALF_GOALS": {"results", "halftime"},
    "HOME_AWAY_WIN": {"results"},
    "TEAM_GOALS": {"results"},
    "TEAM_BOOKINGS": {"cards"},
    "TOTAL_GOALS": {"results"},
    "BARREN_DRAW": {"results"},
    "BTTS": {"results"},
}

INSUFFICIENT = "DATA INSUFFICIENT"

DASHBOARD_FIXED = [
    ("fixture_id", "Fixture ID"), ("match_date", "Match Date"), ("kickoff", "Kickoff"),
    ("competition", "Competition"), ("home", "Home Team"), ("away", "Away Team"), ("source", "Source"),
]
DASHBOARD_TAIL = [
    ("model_confidence", "Model Confidence (0-100)"), ("confidence_label", "Confidence"),
    ("data_quality", "Data Quality"), ("status", "Status"), ("refreshed_at", "Prediction Timestamp"),
]


def dashboard_columns():
    cols = list(DASHBOARD_FIXED)
    cols += [(m[0], m[2]) for m in VISIBLE_MARKETS]
    cols += DASHBOARD_TAIL
    return cols
