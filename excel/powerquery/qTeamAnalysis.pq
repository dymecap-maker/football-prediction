let
    Out = fnApi("team-analysis", {"fixture_id", "side", "team", "last_n", "sample_flag", "avg_scored", "avg_conceded", "avg_2h_scored", "avg_xg", "avg_xga", "avg_bookings", "clean_sheet_rate", "btts_rate", "scoring_rate", "venue_matches", "venue_avg_scored", "venue_avg_conceded", "form_last5_pts"}, {"Fixture ID", "Side", "Team", "Matches (last 10)", "Sample Flag", "Avg Scored", "Avg Conceded", "Avg 2H Scored", "Avg xG", "Avg xGA", "Avg Bookings", "Clean Sheet Rate", "BTTS Rate", "Scoring Rate", "Venue Matches", "Venue Avg Scored", "Venue Avg Conceded", "Last-5 Points"})
in
    Out
