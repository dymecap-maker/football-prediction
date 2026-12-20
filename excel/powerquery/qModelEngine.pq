let
    Out = fnApi("model-engine", {"fixture_id", "home", "away", "model_version", "seed", "n_sims", "lambda_home", "lambda_away", "rho", "fit_matches", "fit_n_eff", "prior_sd", "half_life_days", "h2h_n", "h2h_multiplier", "bookings_mu_home", "bookings_mu_away", "bookings_alpha", "sd_log_lambda", "consistency_ok", "max_z_mc_vs_analytic", "flags", "assumptions"}, {"Fixture ID", "Home", "Away", "Model Version", "Seed", "Simulations", "λ Home", "λ Away", "Dixon-Coles ρ", "Fit Matches", "Effective N", "Prior SD", "Half-life (d)", "H2H Meetings", "H2H Multiplier", "Bookings μ Home", "Bookings μ Away", "NB α", "SD log λ", "Consistency OK", "Max |z| MC vs analytic", "Flags", "Statistical Assumptions"})
in
    Out
