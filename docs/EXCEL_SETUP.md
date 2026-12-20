# Excel setup (once), daily use, refresh options

`dist/FootballIQ.xlsx` contains all 12 sheets, tables, validation, conditional formatting and charts. A file written outside Excel cannot embed Power Query connections, so the queries are supplied in `excel/powerquery/` and imported once (~15 minutes).

## One-time import (Excel 365 desktop)
1. Open `FootballIQ.xlsx`. On **SETTINGS & DATA SOURCES** type your backend URL into the yellow cell (reference only).
2. Data > Get Data > From Other Sources > Blank Query > Advanced Editor. For each file below, in this order, paste the file contents and name the query exactly as the file:
   `pBaseUrl` (set its value to your URL, no trailing slash), `fnApi`, `qStatus`, `qExcelRefresh`, `qCompetitions`, `qTeams`, `qReferees`, `qManualSync`, `qDailyFixtures`, `qDashboard`, `qRawData`, `qDataQuality`, `qTeamAnalysis`, `qLastTen`, `qHeadToHead`, `qAvailability`, `qModelEngine`, `qScorelines`, `qPredictions`, `qValidation`, `qCalibration`, `qMultiTest`, `qRegister`. (`ALL_QUERIES.txt` has them in order.)
3. When Excel asks for credentials for the backend host: choose **Basic**; user = anything (e.g. `excel`); password = your API key. They are kept in Excel's credential store, not in any cell. Privacy level: Organizational.
4. For `pBaseUrl` and `fnApi` choose "Connection only". For every other query: Close & Load To > **Only Create Connection** first, then right-click > Load To > *Existing worksheet* > the anchor cell listed in row 4 of the target sheet (e.g. qDashboard -> `EXECUTIVE DASHBOARD!A32`, qDailyFixtures -> `DAILY FIXTURES!A6`, qManualSync -> `MANUAL MATCH INPUT!J6`, qStatus -> `SETTINGS & DATA SOURCES!G13`, qExcelRefresh -> `H4`).
5. In each loaded query's properties: untick "Enable background refresh" for **qManualSync** so the manual sync always finishes before qDashboard (qDashboard also references it, forcing the order).
6. Data > Refresh All.

Chart, status and filter formulas already point at these anchors and will populate after the first refresh. Use each table's filter arrows on the dashboard to filter by competition, fixture, source (AUTO/MANUAL), data quality or prediction category (category column groups collapse with the outline buttons).

## Daily use
Open > Data > **Refresh All** > read EXECUTIVE DASHBOARD. To add a fixture the providers lack: type it on **MANUAL MATCH INPUT** (yellow cells; today's date only) > Refresh All > read the response block (J6): ACCEPTED / DUPLICATE / REJECTED / NEEDS_CLARIFICATION and the processing state. Correct a row and refresh to resubmit; clear it to remove the fixture (kept in the audit trail, marked REMOVED).

## Automatic refresh (spec §10), with limits
* **Excel desktop:** Query Properties > Refresh every N minutes, and/or Refresh on open. Works only while the file is open.
* **Backend scheduling** is independent of Excel (APScheduler process: fixtures 05/09/13/17h, reprocess hourly :30, settlement every 3h, in `APP_TIMEZONE`). The backend keeps predicting whether or not Excel is open; Excel only displays.
* **Scheduled refresh of a closed workbook** needs Microsoft 365 cloud services: store the file in OneDrive/SharePoint and use **Power Automate** (Excel Online "Run script" cannot refresh Power Query; the supported route is an Office Script or Power Automate Desktop flow on a machine running Excel). Excel for the web can refresh simple queries but not all connector/credential types, and cannot reliably use workbook-stored Basic credentials: test this in your tenant before relying on it. This part is documented, not built or tested.
* Backend and Excel are monitored separately: SETTINGS sheet shows backend status (`/status`) and the last successful Excel refresh.

## Verifying colours
GREEN > 95%, AMBER exactly 95%, RED < 95% (rounded to 10 d.p. for the equality test). Colour is driven only by the probability value. Data quality uses a separate blue/violet/grey scale.
