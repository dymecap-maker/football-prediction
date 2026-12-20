let
    Out = fnApi("predictions", {"fixture_id", "home", "away", "category", "market", "kind", "value", "ci_low", "ci_high", "sim_se", "model_version", "timestamp"}, {"Fixture ID", "Home", "Away", "Category", "Market", "Kind", "Value", "90% Low", "90% High", "Sim SE", "Model Version", "Timestamp"})
in
    Out
