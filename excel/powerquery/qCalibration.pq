let
    Out = fnApi("validation/calibration", {"bin", "n", "mean_forecast", "observed", "ci_low", "ci_high"}, {"Bin", "n", "Mean Forecast", "Observed Frequency", "CI Low", "CI High"})
in
    Out
