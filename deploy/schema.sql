-- FootballIQ PostgreSQL schema (generated). Apply with: psql $DATABASE_URL -f schema.sql

CREATE TABLE api_request_log (
	id SERIAL NOT NULL, 
	ts TIMESTAMP WITH TIME ZONE NOT NULL, 
	provider VARCHAR(40) NOT NULL, 
	endpoint VARCHAR(200) NOT NULL, 
	ok BOOLEAN NOT NULL, 
	http_status INTEGER, 
	error TEXT, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_api_request_log_ts ON api_request_log (ts);

CREATE TABLE audit_log (
	id SERIAL NOT NULL, 
	ts TIMESTAMP WITH TIME ZONE NOT NULL, 
	event VARCHAR(60) NOT NULL, 
	detail JSON, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_audit_log_ts ON audit_log (ts);

CREATE TABLE backtest_results (
	id SERIAL NOT NULL, 
	model_version VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	scope VARCHAR(80) NOT NULL, 
	metrics JSON NOT NULL, 
	PRIMARY KEY (id)
);


CREATE TABLE calibration_records (
	id SERIAL NOT NULL, 
	market VARCHAR(24) NOT NULL, 
	model_version VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	n INTEGER NOT NULL, 
	x_knots JSON NOT NULL, 
	y_knots JSON NOT NULL, 
	brier_before FLOAT NOT NULL, 
	brier_after FLOAT NOT NULL, 
	approved BOOLEAN NOT NULL, 
	PRIMARY KEY (id)
);

CREATE INDEX ix_calibration_records_market ON calibration_records (market);

CREATE TABLE competitions (
	id SERIAL NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	country VARCHAR(80), 
	provider_ids JSON, 
	is_cup BOOLEAN NOT NULL, 
	aliases JSON, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);


CREATE TABLE model_versions (
	version VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	parameters JSON, 
	notes TEXT, 
	n_variants_tested INTEGER NOT NULL, 
	holdout_evaluated_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (version)
);


CREATE TABLE referees (
	id SERIAL NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name)
);


CREATE TABLE system_status (
	key VARCHAR(60) NOT NULL, 
	value TEXT, 
	ts TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (key)
);


CREATE TABLE teams (
	id SERIAL NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	country VARCHAR(80), 
	provider_ids JSON, 
	PRIMARY KEY (id)
);


CREATE TABLE fixtures (
	id SERIAL NOT NULL, 
	source VARCHAR(8) NOT NULL, 
	provider_fixture_id VARCHAR(60), 
	client_id VARCHAR(80), 
	row_hash VARCHAR(64), 
	match_date DATE NOT NULL, 
	kickoff_utc TIMESTAMP WITH TIME ZONE, 
	competition_id INTEGER, 
	competition_name VARCHAR(120) NOT NULL, 
	home_team_id INTEGER, 
	away_team_id INTEGER, 
	home_raw VARCHAR(120) NOT NULL, 
	away_raw VARCHAR(120) NOT NULL, 
	referee_name VARCHAR(120), 
	status VARCHAR(12) NOT NULL, 
	state VARCHAR(24) NOT NULL, 
	message TEXT, 
	duplicate_of INTEGER, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_fixture_provider UNIQUE (source, provider_fixture_id), 
	FOREIGN KEY(competition_id) REFERENCES competitions (id), 
	FOREIGN KEY(home_team_id) REFERENCES teams (id), 
	FOREIGN KEY(away_team_id) REFERENCES teams (id)
);

CREATE INDEX ix_fixture_identity ON fixtures (match_date, home_team_id, away_team_id);
CREATE INDEX ix_fixtures_row_hash ON fixtures (row_hash);
CREATE INDEX ix_fixtures_state ON fixtures (state);
CREATE INDEX ix_fixtures_match_date ON fixtures (match_date);
CREATE INDEX ix_fixtures_client_id ON fixtures (client_id);

CREATE TABLE matches (
	id SERIAL NOT NULL, 
	source VARCHAR(40) NOT NULL, 
	source_match_id VARCHAR(60), 
	competition_id INTEGER NOT NULL, 
	season VARCHAR(20), 
	date TIMESTAMP WITH TIME ZONE NOT NULL, 
	home_team_id INTEGER NOT NULL, 
	away_team_id INTEGER NOT NULL, 
	status VARCHAR(12) NOT NULL, 
	is_friendly BOOLEAN NOT NULL, 
	hg INTEGER, 
	ag INTEGER, 
	hg_ht INTEGER, 
	ag_ht INTEGER, 
	xg_h FLOAT, 
	xg_a FLOAT, 
	shots_h INTEGER, 
	shots_a INTEGER, 
	sot_h INTEGER, 
	sot_a INTEGER, 
	poss_h FLOAT, 
	corners_h INTEGER, 
	corners_a INTEGER, 
	yellow_h INTEGER, 
	yellow_a INTEGER, 
	red_h INTEGER, 
	red_a INTEGER, 
	referee_id INTEGER, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (source, source_match_id), 
	CONSTRAINT uq_match_identity UNIQUE (competition_id, date, home_team_id, away_team_id), 
	FOREIGN KEY(competition_id) REFERENCES competitions (id), 
	FOREIGN KEY(home_team_id) REFERENCES teams (id), 
	FOREIGN KEY(away_team_id) REFERENCES teams (id), 
	FOREIGN KEY(referee_id) REFERENCES referees (id)
);

CREATE INDEX ix_matches_home_team_id ON matches (home_team_id);
CREATE INDEX ix_matches_date ON matches (date);
CREATE INDEX ix_matches_away_team_id ON matches (away_team_id);
CREATE INDEX ix_matches_competition_id ON matches (competition_id);

CREATE TABLE players (
	id SERIAL NOT NULL, 
	team_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	position VARCHAR(12), 
	minutes FLOAT, 
	starts INTEGER, 
	goals FLOAT, 
	assists FLOAT, 
	xg FLOAT, 
	xa FLOAT, 
	source VARCHAR(40), 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id)
);

CREATE INDEX ix_players_team_id ON players (team_id);

CREATE TABLE team_aliases (
	id SERIAL NOT NULL, 
	alias_norm VARCHAR(160) NOT NULL, 
	team_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (alias_norm, team_id), 
	FOREIGN KEY(team_id) REFERENCES teams (id)
);

CREATE INDEX ix_team_aliases_alias_norm ON team_aliases (alias_norm);

CREATE TABLE availability (
	id SERIAL NOT NULL, 
	team_id INTEGER NOT NULL, 
	player_id INTEGER, 
	player_name VARCHAR(120) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	verified BOOLEAN NOT NULL, 
	expected_return DATE, 
	source VARCHAR(60) NOT NULL, 
	retrieved_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(team_id) REFERENCES teams (id), 
	FOREIGN KEY(player_id) REFERENCES players (id)
);

CREATE INDEX ix_availability_team_id ON availability (team_id);

CREATE TABLE prediction_runs (
	id SERIAL NOT NULL, 
	fixture_id INTEGER NOT NULL, 
	model_version VARCHAR(40) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	seed INTEGER NOT NULL, 
	n_sims INTEGER NOT NULL, 
	data_quality VARCHAR(16) NOT NULL, 
	confidence FLOAT, 
	status VARCHAR(24) NOT NULL, 
	inputs JSON, 
	diagnostics JSON, 
	PRIMARY KEY (id), 
	FOREIGN KEY(fixture_id) REFERENCES fixtures (id)
);

CREATE INDEX ix_prediction_runs_fixture_id ON prediction_runs (fixture_id);
CREATE INDEX ix_prediction_runs_created_at ON prediction_runs (created_at);

CREATE TABLE predictions (
	id SERIAL NOT NULL, 
	run_id INTEGER NOT NULL, 
	fixture_id INTEGER NOT NULL, 
	category VARCHAR(24) NOT NULL, 
	market VARCHAR(24) NOT NULL, 
	kind VARCHAR(8) NOT NULL, 
	value FLOAT, 
	raw_value FLOAT, 
	ci_low FLOAT, 
	ci_high FLOAT, 
	sim_se FLOAT, 
	suppressed BOOLEAN NOT NULL, 
	actual FLOAT, 
	settled_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES prediction_runs (id), 
	FOREIGN KEY(fixture_id) REFERENCES fixtures (id)
);

CREATE INDEX ix_predictions_fixture_id ON predictions (fixture_id);
CREATE INDEX ix_predictions_market ON predictions (market);
CREATE INDEX ix_predictions_run_id ON predictions (run_id);
CREATE INDEX ix_predictions_category ON predictions (category);

-- Forecast register is append-only: probabilities, CIs and run inputs can never be rewritten.
CREATE OR REPLACE FUNCTION predictions_immutable() RETURNS trigger AS $$
BEGIN
  IF NEW.value IS DISTINCT FROM OLD.value OR NEW.raw_value IS DISTINCT FROM OLD.raw_value
     OR NEW.ci_low IS DISTINCT FROM OLD.ci_low OR NEW.ci_high IS DISTINCT FROM OLD.ci_high
     OR NEW.market <> OLD.market OR NEW.run_id <> OLD.run_id THEN
    RAISE EXCEPTION 'forecast records are immutable; only settlement columns may change';
  END IF;
  RETURN NEW;
END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_predictions_immutable ON predictions;
CREATE TRIGGER trg_predictions_immutable BEFORE UPDATE ON predictions
  FOR EACH ROW EXECUTE FUNCTION predictions_immutable();
CREATE OR REPLACE FUNCTION no_delete() RETURNS trigger AS $$
BEGIN RAISE EXCEPTION 'deleting from % is not permitted', TG_TABLE_NAME; END; $$ LANGUAGE plpgsql;
DROP TRIGGER IF EXISTS trg_predictions_nodelete ON predictions;
CREATE TRIGGER trg_predictions_nodelete BEFORE DELETE ON predictions FOR EACH ROW EXECUTE FUNCTION no_delete();
DROP TRIGGER IF EXISTS trg_runs_nodelete ON prediction_runs;
CREATE TRIGGER trg_runs_nodelete BEFORE DELETE ON prediction_runs FOR EACH ROW EXECUTE FUNCTION no_delete();

