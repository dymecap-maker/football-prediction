"""Generate PostgreSQL DDL from the SQLAlchemy models plus the append-only guard on forecasts.
    PYTHONPATH=. python scripts/gen_schema.py > ../deploy/schema.sql"""
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateIndex, CreateTable

from app.db import Base

print("-- FootballIQ PostgreSQL schema (generated). Apply with: psql $DATABASE_URL -f schema.sql\n")
for t in Base.metadata.sorted_tables:
    print(str(CreateTable(t).compile(dialect=postgresql.dialect())).strip() + ";\n")
    for ix in t.indexes:
        print(str(CreateIndex(ix).compile(dialect=postgresql.dialect())).strip() + ";")
    print()
print("""-- Forecast register is append-only: probabilities, CIs and run inputs can never be rewritten.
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
""")
