# Free deployment: plain-language steps (about 30 to 40 minutes, no coding)

You need an email address. Everything below is free to start. I could not verify the vendors' current free limits for the database provider, so check each signup page for any card requirement before entering one.

## What you will end up with
* Backend running on Render's free web service, kept awake by a free GitHub timer.
* Data stored in a free hosted PostgreSQL (Neon). Do NOT use Render's free database: it is deleted after 30 days.
* Fixtures from football-data.org's free key; history from football-data.co.uk (free).

## What this free version does NOT have (be aware)
* **Injuries/suspensions:** no free reliable source. Every fixture shows "no availability data"; the model runs without it.
* **xG:** none. The goal model does not use it today.
* **MLS:** history is results only. Second-half goals and bookings show DATA INSUFFICIENT for MLS. MLS fixtures are NOT fetched automatically (free key has no MLS): enter MLS games on the MANUAL MATCH INPUT sheet.
* **Fixture coverage:** automatic fixtures only for Premier League, Championship, Bundesliga, Serie A, La Liga, Ligue 1, Eredivisie and Primeira Liga (plus Champions League if added later). Scottish, Belgian, Turkish, Greek, 2nd divisions: history is loaded, but enter their games manually.
* **Speed:** free servers are slow. A refresh can take about a minute, and the very first request after a restart is slower.
* If Render restarts it, the backend catches up automatically within a few minutes.

## Steps
**A. Accounts (all free):** GitHub (github.com), Render (render.com, sign in with GitHub), Neon (neon.tech), football-data.org (register for a free API token, sent by email).

**B. Make your private key.** Tell me and I will generate a key and its hash for you in the chat. Keep the key private: it is what Excel uses as a password. You give Render only the hash.

**C. Database:** in Neon create a project, copy the *connection string* (starts with `postgresql://`).

**D. Code:** on GitHub create a new repository (public is fine: there are no secrets in the code), unzip `FootballIQ_platform.zip` on your computer, and drag the unzipped contents into the repository page ("Add file > Upload files"). Commit.

**E. Deploy:** in Render click New > Blueprint > choose your repository > Apply. When asked, paste: DATABASE_URL (Neon string), API_KEY_SHA256 (from step B), FOOTBALL_DATA_ORG_KEY (your token). Wait for "Live". Copy the web address (like https://footballiq-xxxx.onrender.com).

**F. Keep-awake:** in GitHub, repository Settings > Secrets and variables > Actions > Variables > New variable: name `APP_URL`, value = the Render address. Then Actions tab > enable workflows.

**G. Load the football history (once):** I will give you one link/command that triggers it; it runs in the background for several minutes. Progress shows on the status page.

**H. Excel:** follow `docs/EXCEL_SETUP.md`, using the Render address and your key.

## Monthly limits to know
Render gives 750 free hours a month; one always-on service uses about 720 to 744, so it just fits. If you add any second service you will run out.
