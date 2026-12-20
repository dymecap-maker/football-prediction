# User manual, maintenance, testing record

## API (all but /health need the key)
`/health` `/status` `/competitions` `/teams` `/teams/resolve?name=` `/fixtures/today` `POST /fixtures/manual/sync` `/fixtures/manual/status?client_id=` `/dashboard` `/predictions` `/scoreline?fixture_id=` `/scorelines` `/model-engine` `/team-analysis` `/last-ten` `/head-to-head` `/availability` `/referees` `/raw-data` `/data-quality` `/register` `/validation` `/validation/calibration` `/validation/multiple-testing` `/columns`. Interactive docs are served at `/docs` (needs the key via a browser extension, or disable for production).

## Maintenance
* Weekly: load new football-data CSVs; check `/status` ages; review `/validation` once ≥ 300 settled forecasts exist.
* New team spelling from a provider: `add_alias(session, team_id, "spelling")`.
* Backtest: `backtest.run_rolling(session, competition_id, MODEL_VERSION, start, end)`; set `HOLDOUT_START` **before** tuning anything, and score it once with `run_holdout_once`.
* Calibration: fit with `engine.calibration.fit_and_assess` on settled (forecast, actual) pairs and insert a `CalibrationRecord(approved=True)` only if the report says `approved`.
* Any parameter change = new model version, increment `n_variants_tested`.

## Test record (run: `cd backend && python -m pytest`) - 23 tests, all passing, SYNTHETIC data only
| Spec § | Test | Result |
|---|---|---|
| 13.1 | Pipeline end to end: teams → history → h2h → availability → model → MC → 7 categories → consistency → register → settlement | pass (`test_all_seven_categories…`, `test_settlement…`) |
| 13.2 | Manual fixture: validate → identify → same engine → same dashboard → register; manual and auto give identical probabilities for the same match | pass |
| 13.3 | Incorrect/ambiguous names, duplicates, missing cards, new team with no history, unseen competition, postponed/cancelled/abandoned/completed/live statuses, incomplete samples | pass |
| 13.3 | Timezone: "today" and kickoff computed in `APP_TIMEZONE` (Africa/Lagos) | pass (date validation) |
| 13.3 | API failure / DB failure / backend interruption / Power Query failure / Excel connection | **not tested**: retries and logging coded; failure injection against live services not done |
| 13.3 | Missing xG, missing referee, missing availability | flagged and handled; availability/xG ingestion itself not built |
| 7 | Validation metrics against hand-worked Brier/log-loss examples; Bonferroni; calibration gate | pass |
| 8 | Colour rules | formulas inspected; **visual check in Excel 365 pending** |
| Security | 401 without/with wrong key; Basic and X-API-Key accepted; verified over real HTTP | pass |

Defects found and fixed during build: half-share model read wrong keys (KeyError); doubled braces in three M scripts; availability placeholder row missing keys (would null three columns); "Last Excel refresh" cell pointed at header; referee endpoint missing against spec §2.3.
