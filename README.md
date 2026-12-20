# FootballIQ: Excel front-end + FastAPI/PostgreSQL forecasting backend

Start with `docs/STATUS.md` (what is and is not verified), then `docs/DEPLOYMENT.md`, then `docs/EXCEL_SETUP.md`.

    backend/    FastAPI app, statistical engine, scheduler, tests   (cd backend && python -m pytest)
    excel/      build_workbook.py + powerquery/*.pq                 (python build_workbook.py -> dist/FootballIQ.xlsx)
    deploy/     Dockerfile, compose, Caddy TLS, schema.sql, backup.sh, .env.example
    docs/       STATUS, METHODOLOGY, EXCEL_SETUP, DEPLOYMENT, OPERATIONS_AND_TESTING

Probabilities are model estimates, never guarantees. The tests use synthetic data only; no real-league accuracy has been measured.
