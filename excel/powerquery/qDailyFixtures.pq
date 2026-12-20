let
    Out = fnApi("fixtures/today", {"fixture_id", "match_date", "kickoff", "competition", "home", "away", "source", "status", "state", "message", "retrieved_at"}, {"Fixture ID", "Match Date", "Kickoff", "Competition", "Home Team", "Away Team", "Source", "Provider Status", "Processing State", "Message", "Retrieved At"})
in
    Out
