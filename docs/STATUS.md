# Status matrix: what is built, tested, and NOT yet verified

The specification says a component must not be called operational because code exists. This table is the honest state.

Legend: **TESTED** = automated test passes in the build sandbox (synthetic data). **CODED** = written to the provider's public docs but never run against the live service. **NOT DONE** = not implemented.

| Area | State | Evidence / caveat |
|---|---|---|
| Dixon-Coles goal model, time decay, shrinkage, parameter covariance | TESTED | `tests/test_engine.py`; recovers synthetic strengths (corr > 0.9) |
| Second-half model (share model, Beta-mixed binomial) | TESTED | 2H ≤ FT goals enforced; settled against real definitions. Substitutions and fatigue are **not modelled** (no per-match data in the configured providers) |
| Bookings model (Negative Binomial, team x opponent x referee) | TESTED | Definitions documented; opponent factor is a heuristic, not a fitted regression |
| Seeded Monte Carlo (>= 10,000; default 50,000), parameter uncertainty integrated | TESTED | Reproducible; MC vs analytic mixture matrix within 5 SE |
| Consistency checks (1X2 sums to 1, over/under complements, 0-0 <= under 0.5, BTTS) | TESTED | Stored per run in `diagnostics` |
| Calibration (isotonic, approval gate) | TESTED on synthetic | Applies only with >= `CALIB_MIN_N` settled forecasts **and** out-of-sample Brier gain. With no settled history it is correctly inactive |
| Walk-forward backtest + one-shot holdout lock + Bonferroni bar | TESTED on synthetic | **No real-league backtest results exist.** You must load real history and run it (see MAINTENANCE) |
| Unified AUTO/MANUAL processing | TESTED | Same function; same match gives identical probabilities regardless of source |
| Team identification (never guesses; asks for clarification) | TESTED | Ambiguous/unknown -> NEEDS_CLARIFICATION, no history attached |
| Duplicate detection, edit, removal (REMOVED, never deleted) | TESTED | |
| Forecast register append-only; settlement does not alter forecasts | TESTED (SQLite) / CODED (PostgreSQL triggers in schema.sql) | PostgreSQL triggers not executed here |
| FastAPI + key auth (Basic password or X-API-Key, SHA-256 hash compare) | TESTED | Verified over real HTTP with uvicorn |
| Excel workbook: 12 sheets, table, validation, conditional formatting, charts | BUILT, **not opened in Excel 365** | Structure inspected with openpyxl; renders in LibreOffice. Visual check in Excel 365 is yours to do |
| Power Query scripts (M) | CODED, **never executed in Excel** | Every requested column is checked against live API output (`test_workbook_contract.py`), but M syntax has not been run by Power Query |
| Excel Table/Query anchors | CODED | Import steps in EXCEL_SETUP.md; formulas and charts reference fixed anchor cells |
| API-Football client | CODED | Not exercised: no key and no network access in the sandbox |
| football-data.co.uk CSV ingestion | TESTED on synthetic CSV in the same format | Not run against a real download |
| Scheduler (APScheduler process) | CODED | Not run against live providers |
| Docker, Caddy TLS, backup script | CODED | Not built or run in the sandbox |
| Injury/suspension ingestion | **NOT DONE** | The `availability` table and model hook exist and are tested, but nothing populates it from API-Football yet (`injuries()` client method exists). Until populated every fixture is flagged NO_AVAILABILITY |
| xG ingestion | **NOT DONE** | Columns and flags exist; football-data.co.uk has no xG. Fixtures show NO_XG. xG is not used by the goal model today |
| Player stats (minutes, xG/xA) for impact weights | **NOT DONE** | Needed for availability weighting |
| Model ensemble (§6.7: Elo, logistic, gradient boosting) | **NOT DONE (deliberate)** | Spec says to ensemble only where out-of-sample evidence supports it. There is none yet, so a single Dixon-Coles model is used |
| League position, rest days, travel, weather, managerial change | **NOT DONE** | Spec: "where reliable information exists" |
| Power Automate scheduled refresh | Documented only | Needs your Microsoft 365 tenant |
| Deployed backend / live end-to-end test | **NOT DONE** | Per §16 this system must **not** be called operational until deployed, keyed and tested live |

## Honest limitations of the probabilities
* No real-world accuracy figure exists yet. Accuracy claims need weeks of settled forecasts and a real backtest.
* "Model Confidence" is a heuristic reliability score (sample size, parameter uncertainty, data completeness, freshness). It is **not** an event probability and is shown separately.
* Colour bands (>95% / =95% / <95%) describe the probability only. A >95% probability is not a guaranteed outcome. Very few football markets will ever exceed 95%: expect mostly red. That is correct behaviour, not a bug.
* Bayesian element: ridge (Gaussian-prior) estimation of team strengths with a Laplace/inverse-Hessian posterior covariance that is propagated through the simulation, plus Gamma-Poisson and Beta shrinkage elsewhere. It is not a full MCMC hierarchical model.

## Added for the zero-cost deployment (all verified OFFLINE only)
| Area | State |
|---|---|
| History loader for 16 European leagues + MLS (football-data.co.uk) | TESTED with fake downloads. **Real file layouts/URLs not verified** (sandbox cannot reach the site). MLS parsed as results-only |
| football-data.org free fixture feed with spelling-alias learning | TESTED with a faked feed. Not run live. Unmatched teams are logged (`/admin/unmatched`) and fixed with `/admin/alias`; they are never guessed |
| In-process scheduler + catch-up on restart; keep-awake ping | Scheduler start TESTED locally; keep-awake workflow and Render blueprint NOT run |
| Admin endpoints (bootstrap, run job, alias, unmatched) | TESTED |
