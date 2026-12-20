# Deployment, security, backup, recovery

## Deploy (single VPS, Docker)
1. Create a Linux VPS (2 vCPU / 4 GB is enough), point a DNS name at it, open ports 80/443 only.
2. `git clone` this repo to `/srv/footballiq`. Copy `deploy/.env.example` to `deploy/.env` and fill in: a strong `DB_PASSWORD`; `API_KEY_SHA256` (generate a random key, hash it with the command in the file, keep the *key* only in your password manager and Excel's credential prompt); `APIFOOTBALL_KEY` (only on the server).
3. Edit `deploy/Caddyfile` (your domain). `cd deploy && docker compose up -d --build`. `schema.sql` initialises PostgreSQL on first start (includes append-only triggers on forecast tables).
4. Check `https://your-domain/health` (open) and `/status` with the key.
5. **Load history before first use** (otherwise every fixture is DATA INSUFFICIENT): download football-data.co.uk CSVs for each configured league and season, then
   `docker compose exec api python -c "from app.db import *;from app.config import *;from app.ingest import *;init_engine(get_settings().database_url);s=get_session();print(load_football_data_csv(s,open('E0.csv').read(),'Premier League','England','2425'))"`.
   Create each `Competition` with `provider_ids={"api_football": <league id>}` so fixture fetching can map it; add team aliases (`app.teams.add_alias`) for provider spellings.
6. Version control: tag releases; `model_versions` records every model/parameter version; changing the model means bumping `MODEL_VERSION` in `app/__init__.py`.

## Security
Key is never in Excel cells or source; the server stores only its SHA-256. All endpoints but `/health` need it; use TLS only (Caddy). Rotate: generate a new key, update `API_KEY_SHA256`, restart, re-enter the password in Excel. Provider keys live in `.env` on the server (mode 600), not in the repo (`.env` is git-ignored).

## Backups and recovery
`deploy/backup.sh` (cron `0 2 * * *`) writes compressed `pg_dump` files, 30-day retention; copy them off-host. Restore: `gunzip -c fiq-DATE.sql.gz | docker compose exec -T db psql -U footballiq footballiq` on an empty database. After restoring, run `settle` and `reprocess_today` jobs. Forecast tables are append-only, so a restore never needs forecast "repair".

## Monitoring
`/health` for uptime monitors (UptimeRobot etc.). `/status` exposes DB status, API status, last fetch/prediction/settlement times. Failed provider calls are rows in `api_request_log`; processing failures set fixture state ERROR with an `audit_log` row.

## Costs (check current prices; I could not verify live pricing from the sandbox)
* Hosting: a small VPS, typically in the low tens of USD/month; managed PostgreSQL costs more.
* API-Football (API-Sports): free tier is very limited; a paid plan is needed for several leagues daily. Choose the plan from its current request limits and competition coverage.
* football-data.co.uk CSVs: free (check licence for commercial use).
* Sportmonks: optional, only if you need xG/lineups; avoid paying for both.
* Domain: ~10-20 USD/year. Microsoft 365 licence (Excel 365, optionally Power Automate premium for cloud refresh).
* Understat, FBref, Transfermarkt: not integrated (terms restrict automated access).
