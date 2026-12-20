let
    Out = fnApi("raw-data", {"date", "competition", "home", "away", "hg", "ag", "hg_ht", "ag_ht", "xg_h", "xg_a", "yellow_h", "yellow_a", "red_h", "red_a", "source", "retrieved_at"}, {"Date", "Competition", "Home", "Away", "FT Home", "FT Away", "HT Home", "HT Away", "xG Home", "xG Away", "Yellow Home", "Yellow Away", "Red Home", "Red Away", "Source", "Retrieved At"})
in
    Out
