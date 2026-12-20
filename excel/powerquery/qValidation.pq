let
    Out = fnApi("validation", {"scope", "group", "n", "brier", "log_loss", "calibration_error", "base_rate", "brier_skill_vs_ref"}, {"Scope", "Group", "Sample Size", "Brier", "Log Loss", "Calibration Error", "Base Rate", "Brier Skill vs Base Rate"})
in
    Out
