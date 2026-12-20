let
    Out = fnApi("register", {"prediction_id", "fixture_id", "match_date", "competition", "home", "away", "source", "category", "market", "forecast_probability", "raw_probability", "timestamp", "actual", "model_version", "data_quality", "run_id", "brier_term"}, {"Prediction ID", "Fixture ID", "Match Date", "Competition", "Home", "Away", "Source", "Category", "Market", "Forecast Probability", "Raw Model Probability", "Forecast Timestamp", "Actual (1/0)", "Model Version", "Data Quality", "Run ID", "Brier Term"})
in
    Out
