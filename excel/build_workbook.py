"""Builds FootballIQ.xlsx (12 sheets, no VBA) and the Power Query M scripts.
    python build_workbook.py            -> ../dist/FootballIQ.xlsx, powerquery/*.pq, powerquery/ALL_QUERIES.txt

Power Query queries load into fixed anchor cells that the formulas, charts and conditional formats below point at.
openpyxl cannot embed Power Query connections, so the queries are delivered as .pq files to import once
(see docs/EXCEL_SETUP.md). Nothing in this workbook is a prediction: every number comes from the backend."""
import os
import sys
import uuid

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference, ScatterChart, Series
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table, TableStyleInfo

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))
from app.contracts import MARKETS, dashboard_columns  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
NAVY, GREY = "1F2A44", "6B7280"
GREEN_F, GREEN_T = "C6EFCE", "006100"
RED_F, RED_T = "FFC7CE", "9C0006"
AMB_F, AMB_T = "FFD966", "7F6000"

# ---------------------------------------------------------------- query specs: name -> (endpoint, columns)
SPEC = {
    "qDailyFixtures": ("fixtures/today", [("fixture_id", "Fixture ID"), ("match_date", "Match Date"), ("kickoff", "Kickoff"), ("competition", "Competition"),
                                          ("home", "Home Team"), ("away", "Away Team"), ("source", "Source"), ("status", "Provider Status"),
                                          ("state", "Processing State"), ("message", "Message"), ("retrieved_at", "Retrieved At")]),
    "qDashboard": ("dashboard", dashboard_columns()),
    "qRawData": ("raw-data", [("date", "Date"), ("competition", "Competition"), ("home", "Home"), ("away", "Away"), ("hg", "FT Home"), ("ag", "FT Away"),
                              ("hg_ht", "HT Home"), ("ag_ht", "HT Away"), ("xg_h", "xG Home"), ("xg_a", "xG Away"), ("yellow_h", "Yellow Home"),
                              ("yellow_a", "Yellow Away"), ("red_h", "Red Home"), ("red_a", "Red Away"), ("source", "Source"), ("retrieved_at", "Retrieved At")]),
    "qDataQuality": ("data-quality", [("fixture_id", "Fixture ID"), ("match", "Match"), ("source", "Source"), ("state", "State"), ("data_quality", "Data Quality"),
                                      ("flags", "Flags"), ("last_n_home", "Last-N Home"), ("last_n_away", "Last-N Away"), ("message", "Message")]),
    "qTeamAnalysis": ("team-analysis", [("fixture_id", "Fixture ID"), ("side", "Side"), ("team", "Team"), ("last_n", "Matches (last 10)"), ("sample_flag", "Sample Flag"),
                                        ("avg_scored", "Avg Scored"), ("avg_conceded", "Avg Conceded"), ("avg_2h_scored", "Avg 2H Scored"), ("avg_xg", "Avg xG"),
                                        ("avg_xga", "Avg xGA"), ("avg_bookings", "Avg Bookings"), ("clean_sheet_rate", "Clean Sheet Rate"), ("btts_rate", "BTTS Rate"),
                                        ("scoring_rate", "Scoring Rate"), ("venue_matches", "Venue Matches"), ("venue_avg_scored", "Venue Avg Scored"),
                                        ("venue_avg_conceded", "Venue Avg Conceded"), ("form_last5_pts", "Last-5 Points")]),
    "qLastTen": ("last-ten", [("fixture_id", "Fixture ID"), ("team", "Team"), ("date", "Date"), ("opponent", "Opponent"), ("venue", "H/A"), ("gf", "GF"), ("ga", "GA"),
                              ("ht_for", "HT For"), ("ht_against", "HT Against"), ("for_2h", "2H For"), ("xg", "xG"), ("xga", "xGA"), ("shots", "Shots"), ("sot", "SoT"),
                              ("corners", "Corners"), ("yellow", "Yellow"), ("red", "Red"), ("clean_sheet", "Clean Sheet"), ("btts", "BTTS")]),
    "qHeadToHead": ("head-to-head", [("fixture_id", "Fixture ID"), ("home", "Home"), ("away", "Away"), ("meetings", "Meetings"), ("avg_total_goals", "Avg Total Goals"),
                                     ("btts_rate", "BTTS Rate"), ("zero_zero_rate", "0-0 Rate"), ("second_half_scoring_rate", "2H Scoring Rate"),
                                     ("avg_bookings_total", "Avg Bookings (both teams)"), ("home_team_win_rate_at_home", "Home Team Win Rate (at home)"),
                                     ("last_result", "Last Result"), ("most_recent", "Most Recent"), ("relevance", "Statistical Relevance"), ("note", "Note")]),
    "qAvailability": ("availability", [("fixture_id", "Fixture ID"), ("team", "Team"), ("player", "Player"), ("status", "Status"), ("verified", "Verification"),
                                       ("expected_return", "Expected Return"), ("source", "Source"), ("last_update", "Last Update")]),
    "qModelEngine": ("model-engine", [("fixture_id", "Fixture ID"), ("home", "Home"), ("away", "Away"), ("model_version", "Model Version"), ("seed", "Seed"),
                                      ("n_sims", "Simulations"), ("lambda_home", "λ Home"), ("lambda_away", "λ Away"), ("rho", "Dixon-Coles ρ"), ("fit_matches", "Fit Matches"),
                                      ("fit_n_eff", "Effective N"), ("prior_sd", "Prior SD"), ("half_life_days", "Half-life (d)"), ("h2h_n", "H2H Meetings"),
                                      ("h2h_multiplier", "H2H Multiplier"), ("bookings_mu_home", "Bookings μ Home"), ("bookings_mu_away", "Bookings μ Away"),
                                      ("bookings_alpha", "NB α"), ("sd_log_lambda", "SD log λ"), ("consistency_ok", "Consistency OK"),
                                      ("max_z_mc_vs_analytic", "Max |z| MC vs analytic"), ("flags", "Flags"), ("assumptions", "Statistical Assumptions")]),
    "qScorelines": ("scorelines", [("fixture_id", "Fixture ID"), ("match", "Match"), ("home_goals", "Home Goals"), ("away_goals", "Away Goals"), ("probability", "Probability")]),
    "qPredictions": ("predictions", [("fixture_id", "Fixture ID"), ("home", "Home"), ("away", "Away"), ("category", "Category"), ("market", "Market"), ("kind", "Kind"),
                                     ("value", "Value"), ("ci_low", "90% Low"), ("ci_high", "90% High"), ("sim_se", "Sim SE"), ("model_version", "Model Version"), ("timestamp", "Timestamp")]),
    "qValidation": ("validation", [("scope", "Scope"), ("group", "Group"), ("n", "Sample Size"), ("brier", "Brier"), ("log_loss", "Log Loss"), ("calibration_error", "Calibration Error"),
                                   ("base_rate", "Base Rate"), ("brier_skill_vs_ref", "Brier Skill vs Base Rate")]),
    "qCalibration": ("validation/calibration", [("bin", "Bin"), ("n", "n"), ("mean_forecast", "Mean Forecast"), ("observed", "Observed Frequency"), ("ci_low", "CI Low"), ("ci_high", "CI High")]),
    "qMultiTest": ("validation/multiple-testing", [("variants_tested", "Variants Tested"), ("bonferroni_p_threshold_at_0_05", "Bonferroni p Threshold"), ("note", "Note")]),
    "qRegister": ("register", [("prediction_id", "Prediction ID"), ("fixture_id", "Fixture ID"), ("match_date", "Match Date"), ("competition", "Competition"), ("home", "Home"),
                               ("away", "Away"), ("source", "Source"), ("category", "Category"), ("market", "Market"), ("forecast_probability", "Forecast Probability"),
                               ("raw_probability", "Raw Model Probability"), ("timestamp", "Forecast Timestamp"), ("actual", "Actual (1/0)"), ("model_version", "Model Version"),
                               ("data_quality", "Data Quality"), ("run_id", "Run ID"), ("brier_term", "Brier Term")]),
    "qReferees": ("referees", [("referee", "Referee"), ("matches", "Matches"), ("avg_bookings_per_match", "Avg Bookings / Match"), ("avg_yellow", "Avg Yellow"),
                               ("avg_red", "Avg Red"), ("league_avg_bookings", "League Avg"), ("ratio_to_league_raw", "Ratio to League (raw)"), ("note", "Note")]),
    "qCompetitions": ("competitions", [("competition", "Competition"), ("country", "Country")]),
    "qTeams": ("teams", [("team", "Team"), ("country", "Country")]),
}

PROB_LABELS_DASH = {lbl for k, lbl in dashboard_columns() if k in {m[0] for m in MARKETS if m[3] == "prob" and not m[4]}}

S = {n: n for n in ["EXECUTIVE DASHBOARD", "DAILY FIXTURES", "MANUAL MATCH INPUT", "RAW DATA", "TEAM ANALYSIS", "HEAD-TO-HEAD ANALYSIS",
                    "PLAYER AVAILABILITY", "MODEL ENGINE", "PREDICTION OUTPUT", "MODEL VALIDATION", "SETTINGS & DATA SOURCES", "HISTORICAL FORECAST REGISTER"]}
Q = lambda n: f"'{n}'"

# sheet -> list of (query, anchor_col_index, header_row)
LAYOUT = {
    "EXECUTIVE DASHBOARD": [("qDashboard", 1, 32)],
    "DAILY FIXTURES": [("qDailyFixtures", 1, 6)],
    "RAW DATA": [("qRawData", 1, 6), ("qDataQuality", 19, 6), ("qReferees", 30, 6)],
    "TEAM ANALYSIS": [("qTeamAnalysis", 1, 6), ("qLastTen", 21, 6)],
    "HEAD-TO-HEAD ANALYSIS": [("qHeadToHead", 1, 6)],
    "PLAYER AVAILABILITY": [("qAvailability", 1, 6)],
    "MODEL ENGINE": [("qModelEngine", 1, 6), ("qScorelines", 26, 6)],
    "PREDICTION OUTPUT": [("qPredictions", 1, 6)],
    "MODEL VALIDATION": [("qValidation", 1, 6), ("qCalibration", 11, 6), ("qMultiTest", 19, 6)],
    "HISTORICAL FORECAST REGISTER": [("qRegister", 1, 6)],
    "SETTINGS & DATA SOURCES": [("qCompetitions", 12, 6), ("qTeams", 15, 6)],
}

hdr_font = Font(bold=True, color="FFFFFF"); hdr_fill = PatternFill("solid", fgColor=NAVY)
thin = Side(style="thin", color="D1D5DB")


def title(ws, text, sub, anchors_note=None, width=14):
    ws["A1"] = text; ws["A1"].font = Font(size=16, bold=True, color=NAVY)
    ws["A2"] = sub; ws["A2"].font = Font(italic=True, color=GREY)
    ws.sheet_view.showGridLines = False
    if anchors_note:
        ws["A4"] = anchors_note; ws["A4"].font = Font(size=9, color=GREY)


def anchors_note(sheet):
    parts = [f"{q} -> {L(c)}{r}" for q, c, r in LAYOUT.get(sheet, [])]
    return "Power Query load targets (Load To > Existing worksheet): " + "; ".join(parts) + ". Nothing on this sheet is typed or hard-coded."


def cf_probability_columns(ws, first_row, last_row, cols):
    for c in cols:
        rng = f"{L(c)}{first_row}:{L(c)}{last_row}"
        ref = f"{L(c)}{first_row}"
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f"AND(ISNUMBER({ref}),{ref}>0.95)"], fill=PatternFill("solid", bgColor=GREEN_F), font=Font(color=GREEN_T, bold=True)))
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f"AND(ISNUMBER({ref}),ROUND({ref},10)=0.95)"], fill=PatternFill("solid", bgColor=AMB_F), font=Font(color=AMB_T, bold=True)))
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f"AND(ISNUMBER({ref}),{ref}<0.95)"], fill=PatternFill("solid", bgColor=RED_F), font=Font(color=RED_T)))
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{ref}="DATA INSUFFICIENT"'], fill=PatternFill("solid", bgColor="E5E7EB"), font=Font(color=GREY, italic=True)))
        for r in range(first_row, last_row + 1, 50):  # number format applied in blocks (cheap)
            pass
        for r in range(first_row, min(last_row, first_row + 400) + 1):
            ws.cell(r, c).number_format = "0.00%"


def quality_cf(ws, col, first_row, last_row):
    rng = f"{L(col)}{first_row}:{L(col)}{last_row}"; ref = f"{L(col)}{first_row}"
    for text, fill, fnt in (("GOOD", "BDD7EE", "1F4E79"), ("PARTIAL", "E4DFEC", "5B3F86"), ("POOR", "D9D9D9", "404040"),
                            ("INSUFFICIENT", "BFBFBF", "262626"), ("PENDING", "EDEDED", "7F7F7F")):
        ws.conditional_formatting.add(rng, FormulaRule(formula=[f'{ref}="{text}"'], fill=PatternFill("solid", bgColor=fill), font=Font(color=fnt, bold=True)))


def legend(ws, row, col=1):
    ws.cell(row, col, "Probability colour code (probability only - never a guarantee):").font = Font(bold=True)
    for i, (txt, f, t) in enumerate((("GREEN: probability > 95%", GREEN_F, GREEN_T), ("AMBER: probability = 95%", AMB_F, AMB_T), ("RED: probability < 95%", RED_F, RED_T))):
        c = ws.cell(row, col + 1 + i * 2, txt); c.fill = PatternFill("solid", fgColor=f); c.font = Font(color=t, bold=True)
    ws.cell(row + 1, col, "Data-quality indicator is separate: GOOD (blue) / PARTIAL (violet) / POOR, INSUFFICIENT, PENDING (grey). 'DATA INSUFFICIENT' means the forecast was suppressed, not guessed.").font = Font(size=9, color=GREY)


def build():
    wb = Workbook(); wb.remove(wb.active)
    sheets = {n: wb.create_sheet(n) for n in S}
    subs = {
        "EXECUTIVE DASHBOARD": "All eligible current-day fixtures (AUTO and MANUAL) with the seven permitted prediction categories. Use the table filters for competition, fixture, source and data quality.",
        "DAILY FIXTURES": "Automatically retrieved fixtures for the current day (configured time zone). Postponed, cancelled, abandoned and completed matches are excluded by the backend.",
        "MANUAL MATCH INPUT": "Enter fixtures that automated providers do not carry. Submission happens on Refresh All; the status block shows the backend's response per row.",
        "RAW DATA": "Imported historical results/statistics with source and retrieval timestamps; data-quality status per fixture.",
        "TEAM ANALYSIS": "Last-ten competitive matches, home/away splits, xG, goals, disciplinary indicators. Reduced samples are flagged, never padded.",
        "HEAD-TO-HEAD ANALYSIS": "Historical meetings. Recency-weighted and capped inside the model so old meetings cannot dominate.",
        "PLAYER AVAILABILITY": "Injuries/suspensions/doubts with verification status. Only CONFIRMED out/suspended players are applied in the model; the rest are listed, not assumed.",
        "MODEL ENGINE": "Backend model parameters and diagnostics per fixture, plus the scoreline probability grid (0-5 goals).",
        "PREDICTION OUTPUT": "Final probabilities and expected values for all fixtures and categories, with 90% intervals, simulation error and model version.",
        "MODEL VALIDATION": "Brier, log loss, calibration and skill vs base rate on settled forecasts. Empty until forecasts have been settled - nothing is back-filled.",
        "SETTINGS & DATA SOURCES": "Connection settings, effective backend parameters, data-source register, dropdown lists. NO CREDENTIALS are stored in this workbook.",
        "HISTORICAL FORECAST REGISTER": "Permanent record of every forecast (never overwritten on recalibration) with actual outcomes once settled.",
    }
    for n, ws in sheets.items():
        title(ws, n.title() if n != "SETTINGS & DATA SOURCES" else "Settings & Data Sources", subs[n], anchors_note(n) if n not in ("MANUAL MATCH INPUT",) else None)
        ws.sheet_properties.tabColor = NAVY if n in ("EXECUTIVE DASHBOARD", "PREDICTION OUTPUT") else "8FA3C7"

    # ------------------------------------------------------------ SETTINGS (named cells, status block, docs)
    st = sheets["SETTINGS & DATA SOURCES"]
    st["A4"] = None
    st["A5"] = "Connection (workbook-local)"; st["A5"].font = Font(bold=True, size=12)
    rows = [("Backend base URL (reference; the literal URL lives in the pBaseUrl query)", "https://YOUR-BACKEND-HOST", "BaseUrl"),
            ("Workbook client ID (identifies this workbook's manual fixtures)", "wb-" + uuid.uuid4().hex[:12], "ClientId"),
            ("Time zone used by the backend (display)", "Africa/Lagos", "BackendTimeZone")]
    for i, (lbl, val, name) in enumerate(rows):
        r = 6 + i
        st.cell(r, 1, lbl); c = st.cell(r, 2, val); c.fill = PatternFill("solid", fgColor="FFF2CC"); c.border = Border(left=thin, right=thin, top=thin, bottom=thin)
        wb.defined_names[name] = DefinedName(name, attr_text=f"{Q('SETTINGS & DATA SOURCES')}!$B${r}")
    st["A10"] = "Yellow cells are the only inputs on this sheet. Credentials: Data > Get Data > Data source settings > the backend host > Edit Permissions > Basic (user: any text, password: API key). Never type a key into a cell."
    st["A10"].font = Font(size=9, color="9C0006", bold=True)
    st["A12"] = "Backend status & effective parameters (qStatus)"; st["A12"].font = Font(bold=True, size=12)
    st["A13"] = "Load qStatus to H13 (Key | Value) and qExcelRefresh to H4 (one cell)."; st["A13"].font = Font(size=9, color=GREY)
    st["G13"] = "Key"; st["H13"] = "Value"
    for c in ("G13", "H13"): st[c].font = hdr_font; st[c].fill = hdr_fill
    st["G11"] = "Last successful Excel refresh:"; st["G11"].font = Font(bold=True)
    st["H11"] = "=IFERROR(INDEX($H$5:$H$5,1),\"never\")"
    st.column_dimensions["A"].width = 70; st.column_dimensions["B"].width = 34
    st.column_dimensions["G"].width = 30; st.column_dimensions["H"].width = 34
    st["A16"] = "Parameter (change in the backend environment, then redeploy)"; st["B16"] = "Environment variable"; st["A16"].font = st["B16"].font = Font(bold=True)
    docs = [("Simulations per fixture (>= 10,000)", "N_SIMS"), ("Base random seed (controls reproducibility)", "BASE_SEED"), ("Historical look-back (days)", "LOOKBACK_DAYS"),
            ("Time-decay half-life (days)", "HALF_LIFE_DAYS"), ("Shrinkage prior SD on team strengths", "PRIOR_SD"), ("Minimum matches per team", "MIN_MATCHES"),
            ("Stale-data threshold (hours)", "STALE_HOURS"), ("Availability adjustment on/off, cap", "USE_AVAIL_ADJ, AVAIL_CAP"),
            ("Calibration minimum settled sample", "CALIB_MIN_N"), ("Holdout start date (never used in development)", "HOLDOUT_START"),
            ("Time zone", "APP_TIMEZONE"), ("Database", "DATABASE_URL"), ("Hash of the API key (SHA-256)", "API_KEY_SHA256"), ("API-Football key", "APIFOOTBALL_KEY (secret manager)")]
    for i, (a, b) in enumerate(docs):
        st.cell(17 + i, 1, a); st.cell(17 + i, 2, b)
    st["A33"] = "Data-source register"; st["A33"].font = Font(bold=True, size=12)
    reg = [("Provider", "Role", "Licence / cost note"),
           ("football-data.co.uk (CSV)", "Historical results, HT scores, cards, shots, referee (bulk, free)", "Free for personal use; check terms for commercial use. No xG."),
           ("API-Football / API-Sports", "Daily fixtures, recent matches, statistics, injuries (paid tiers)", "Subscription; plan limits decide request volume and competition coverage."),
           ("Sportmonks", "Alternative/secondary fixtures, xG, lineups (paid)", "Not integrated by default - avoid paying for both unless coverage requires it."),
           ("Understat", "xG for top leagues", "No official API; scraping may violate terms. NOT integrated."),
           ("FBref", "Advanced statistics", "Terms restrict automated scraping. NOT integrated."),
           ("Transfermarkt", "Squad/injury context", "Terms restrict automated access. NOT integrated.")]
    for i, row in enumerate(reg):
        for j, v in enumerate(row):
            c = st.cell(34 + i, 1 + j, v)
            if i == 0: c.font = hdr_font; c.fill = hdr_fill
    legend(st, 43)
    st.column_dimensions["C"].width = 60

    # ------------------------------------------------------------ MANUAL MATCH INPUT
    mm = sheets["MANUAL MATCH INPUT"]
    mm["A4"] = "Enter today's fixtures below (yellow). Team and competition names are validated by the backend against its team database - unrecognised or ambiguous names are NOT guessed; you will get a clarification message."
    mm["A4"].font = Font(size=9, color="9C0006", bold=True)
    mm["A5"] = "Submit/refresh: Data > Refresh All. Edit a row to correct it; clear a row to remove that fixture. Results appear in the status block (qManualSync -> I6)."
    mm["A5"].font = Font(size=9, color=GREY)
    heads = ["#", "Match Date", "Competition", "Home Team", "Away Team", "Kickoff (HH:MM)", "Fixture ID (optional)", "Local Check"]
    for j, h in enumerate(heads):
        c = mm.cell(6, 1 + j, h); c.font = hdr_font; c.fill = hdr_fill
    N = 50
    for i in range(N):
        r = 7 + i
        mm.cell(r, 1, i + 1)
        for j in range(2, 8):
            mm.cell(r, j).fill = PatternFill("solid", fgColor="FFF2CC")
        mm.cell(r, 2).number_format = "yyyy-mm-dd"; mm.cell(r, 6).number_format = "hh:mm"
        mm.cell(r, 8, f'=IF(COUNTA(B{r}:F{r})=0,"",IF(COUNTA(B{r}:F{r})<5,"Incomplete",IF(D{r}=E{r},"Same team",IF(B{r}<>TODAY(),"Date must be today",'
                      f'IF(COUNTIFS($B$7:$B${6+N},B{r},$C$7:$C${6+N},C{r},$D$7:$D${6+N},D{r},$E$7:$E${6+N},E{r})>1,"Duplicate row","OK")))))')
    t = Table(displayName="tblManualInput", ref=f"A6:H{6+N}")
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    mm.add_table(t)
    dv_date = DataValidation(type="date", operator="equal", formula1="TODAY()", allow_blank=True, showErrorMessage=True,
                             errorTitle="Date", error="Only today's fixtures can be submitted.", errorStyle="warning")
    dv_time = DataValidation(type="time", operator="between", formula1="0", formula2="0.999988", allow_blank=True, showErrorMessage=True,
                             errorTitle="Kickoff", error="Enter a time as HH:MM (24h).")
    dv_comp = DataValidation(type="list", formula1='=INDIRECT("qCompetitions[Competition]")', allow_blank=True, showErrorMessage=True, errorStyle="warning",
                             errorTitle="Competition", error="Not in the competition list - the backend will reject unknown competitions.")
    dv_team = DataValidation(type="list", formula1='=INDIRECT("qTeams[Team]")', allow_blank=True, showErrorMessage=True, errorStyle="warning",
                             errorTitle="Team", error="Not in the team list. You may continue, but unidentified names will be returned for clarification.")
    for dv, rng in ((dv_date, f"B7:B{6+N}"), (dv_time, f"F7:F{6+N}"), (dv_comp, f"C7:C{6+N}"), (dv_team, f"D7:E{6+N}")):
        mm.add_data_validation(dv); dv.add(rng)
    mm["J5"] = "Backend response (qManualSync -> J6)"; mm["J5"].font = Font(bold=True)
    mm.conditional_formatting.add(f"A7:H{6+N}", FormulaRule(formula=['AND($H7<>"",$H7<>"OK")'], font=Font(color="9C0006", bold=True)))
    mm.conditional_formatting.add("J7:P200", FormulaRule(formula=['OR($K7="REJECTED",$K7="NEEDS_CLARIFICATION",$L7="ERROR")'], font=Font(color="9C0006", bold=True)))
    mm.conditional_formatting.add("J7:P200", FormulaRule(formula=['OR($K7="DUPLICATE",$L7="DATA_INSUFFICIENT")'], font=Font(color="7F6000", bold=True)))
    mm.conditional_formatting.add("J7:P200", FormulaRule(formula=['AND($K7="ACCEPTED",$L7="PROCESSED")'], font=Font(color="1F4E79", bold=True)))
    for col, w in zip("ABCDEFGH", (5, 13, 26, 26, 26, 14, 18, 18)):
        mm.column_dimensions[col].width = w
    for col, w in zip("JKLMNOP", (6, 20, 20, 24, 24, 50, 11)):
        mm.column_dimensions[col].width = w
    mm.freeze_panes = "A7"

    # ------------------------------------------------------------ generic sheets: widths, CF, notes
    for sheet, blocks in LAYOUT.items():
        ws = sheets[sheet]
        for q, c0, hr in blocks:
            cols = SPEC[q][1]
            for j, (_, lbl) in enumerate(cols):
                ws.column_dimensions[L(c0 + j)].width = max(ws.column_dimensions[L(c0 + j)].width or 0, min(max(len(lbl) + 3, 12), 34))
    # Prediction Output: probability CF depends on the Kind column
    po = sheets["PREDICTION OUTPUT"]
    po.conditional_formatting.add("G7:J3000", FormulaRule(formula=['AND($F7="prob",ISNUMBER(G7),G7>0.95)'], fill=PatternFill("solid", bgColor=GREEN_F), font=Font(color=GREEN_T, bold=True)))
    po.conditional_formatting.add("G7:J3000", FormulaRule(formula=['AND($F7="prob",ISNUMBER(G7),ROUND(G7,10)=0.95)'], fill=PatternFill("solid", bgColor=AMB_F), font=Font(color=AMB_T, bold=True)))
    po.conditional_formatting.add("G7:J3000", FormulaRule(formula=['AND($F7="prob",ISNUMBER(G7),G7<0.95)'], fill=PatternFill("solid", bgColor=RED_F), font=Font(color=RED_T)))
    po.conditional_formatting.add("G7:G3000", FormulaRule(formula=['G7="DATA INSUFFICIENT"'], fill=PatternFill("solid", bgColor="E5E7EB"), font=Font(color=GREY, italic=True)))
    po.conditional_formatting.add("I7:I3000", FormulaRule(formula=['FALSE'], font=Font(color="000000")))
    po["A5"] = "Colours apply to probability rows only (Kind = prob). Expected values (Kind = expect) are uncoloured. Interval/SE columns are plain numbers."
    po["A5"].font = Font(size=9, color=GREY); legend(po, 3, 6)
    po.column_dimensions["G"].width = 16
    # number formats for the value columns are applied by Excel from the data; set percent for prob rows through CF-free formats
    reg = sheets["HISTORICAL FORECAST REGISTER"]
    reg_cols = [j for j, (_, lbl) in enumerate(SPEC["qRegister"][1], start=1) if lbl in ("Forecast Probability", "Raw Model Probability")]
    cf_probability_columns(reg, 7, 3000, [reg_cols[0]])
    for r in range(7, 407):
        reg.cell(r, reg_cols[1]).number_format = "0.00%"
    legend(reg, 3, 6)
    # Dashboard
    d = sheets["EXECUTIVE DASHBOARD"]
    cols = SPEC["qDashboard"][1]; c0 = 1; hr = 32
    prob_cols = [c0 + j for j, (_, lbl) in enumerate(cols) if lbl in PROB_LABELS_DASH]
    cf_probability_columns(d, hr + 1, 1000, prob_cols)
    qual_col = c0 + [lbl for _, lbl in cols].index("Data Quality")
    quality_cf(d, qual_col, hr + 1, 1000)
    exp_cols = [c0 + j for j, (k, lbl) in enumerate(cols) if k.startswith("exp_")]
    for c in exp_cols:
        for r in range(hr + 1, hr + 201):
            d.cell(r, c).number_format = "0.00"
    # column grouping by category (collapsible)
    cat_of = {m[0]: m[1] for m in MARKETS}
    for j, (k, lbl) in enumerate(cols):
        if k in cat_of:
            d.column_dimensions[L(c0 + j)].outlineLevel = 1
    d.sheet_properties.outlinePr.summaryRight = False
    d.freeze_panes = "H1"
    # selector + summary block
    d["A4"] = "Selected fixture ID:"; d["A4"].font = Font(bold=True)
    d["B4"].fill = PatternFill("solid", fgColor="FFF2CC")
    dvs = DataValidation(type="list", formula1=f"=$A${hr+1}:$A${hr+200}", allow_blank=True)
    d.add_data_validation(dvs); dvs.add("B4")
    d["A5"] = "Last backend prediction run:"; d["B5"] = "=IFERROR(INDEX('SETTINGS & DATA SOURCES'!$H$14:$H$60,MATCH(\"last_prediction_run\",'SETTINGS & DATA SOURCES'!$G$14:$G$60,0)),\"not refreshed\")"
    d["A6"] = "Last Excel refresh:"; d["B6"] = "='SETTINGS & DATA SOURCES'!H11"
    d["A7"] = "Fixtures listed (AUTO / MANUAL):"
    d["B7"] = f'=COUNTIF($G${hr+1}:$G${hr+1000},"AUTO")&" / "&COUNTIF($G${hr+1}:$G${hr+1000},"MANUAL")'
    for r in (5, 6, 7): d.cell(r, 1).font = Font(bold=True)
    lab = [lbl for _, lbl in cols]
    def idx(label):  # lookup of selected fixture value
        col = L(c0 + lab.index(label))
        return f'=IFERROR(INDEX(${col}${hr+1}:${col}${hr+1000},MATCH($B$4,$A${hr+1}:$A${hr+1000},0)),NA())'
    d["D4"] = "Match:"; d["D4"].font = Font(bold=True)
    d["E4"] = f'=IFERROR(INDEX($E${hr+1}:$E${hr+1000},MATCH($B$4,$A${hr+1}:$A${hr+1000},0))&" v "&INDEX($F${hr+1}:$F${hr+1000},MATCH($B$4,$A${hr+1}:$A${hr+1000},0)),"select a fixture")'
    blocks = {
        "Over lines": [("Over 0.5", "Over 0.5"), ("Over 1.5", "Over 1.5"), ("Over 2.5", "Over 2.5"), ("Over 3.5", "Over 3.5"), ("Over 4.5", "Over 4.5")],
        "Result & goals markets": [("Home Win", "Home Win"), ("Away Win", "Away Win"), ("BTTS Yes", "BTTS Yes"), ("Barren Draw 0-0", "Barren Draw 0-0"), ("2H Goals ≥1", "2H Goals ≥1")],
        "Bookings (home vs away)": [("Bookings ≥1", None), ("Bookings =2", None), ("Bookings =3", None), ("Bookings ≥4", None)],
    }
    r0 = 9
    d.cell(r0, 1, "Selected fixture - chart data (formulas)").font = Font(bold=True)
    ref_rows = {}
    rr = r0 + 1
    for name, items in blocks.items():
        d.cell(rr, 1, name).font = Font(bold=True, color=NAVY); start = rr + 1
        if name.startswith("Bookings"):
            d.cell(rr, 2, "Home"); d.cell(rr, 3, "Away")
            for k, (lbl, _) in enumerate(items):
                d.cell(start + k, 1, lbl.replace("Bookings ", ""))
                d.cell(start + k, 2, idx("Home " + lbl)); d.cell(start + k, 3, idx("Away " + lbl))
                d.cell(start + k, 2).number_format = d.cell(start + k, 3).number_format = "0.0%"
        else:
            d.cell(rr, 2, "Probability")
            for k, (lbl, src) in enumerate(items):
                d.cell(start + k, 1, lbl); d.cell(start + k, 2, idx(src)); d.cell(start + k, 2).number_format = "0.0%"
        ref_rows[name] = (start, start + len(items) - 1); rr = start + len(items) + 1
    for name, (a, b), anchor, ttl in (("Over lines", ref_rows["Over lines"], "E9", "Total goals: over lines"),
                                      ("Result & goals markets", ref_rows["Result & goals markets"], "K9", "Result / BTTS / 0-0 / 2H"),
                                      ("Bookings (home vs away)", ref_rows["Bookings (home vs away)"], "Q9", "Team bookings")):
        ch = BarChart(); ch.type = "col"; ch.title = ttl; ch.height, ch.width = 7.5, 11
        ncols = 2 if name.startswith("Bookings") else 1
        for cc in range(2, 2 + ncols):
            ch.add_data(Reference(d, min_col=cc, min_row=a - 1, max_row=b), titles_from_data=True)
        ch.set_categories(Reference(d, min_col=1, min_row=a, max_row=b))
        ch.y_axis.scaling.min = 0; ch.y_axis.scaling.max = 1; ch.y_axis.number_format = "0%"
        ch.y_axis.delete = False; ch.x_axis.delete = False
        d.add_chart(ch, anchor)
    d["A31"] = "All fixtures (qDashboard) - probabilities coloured per the exact scheme; DATA INSUFFICIENT = suppressed. Table loads at A32."
    d["A31"].font = Font(size=9, color=GREY); legend(d, 2, 4); d["D2"].alignment = Alignment(wrap_text=False)
    for col, w in (("A", 24), ("B", 16), ("C", 14), ("D", 24), ("E", 26), ("F", 26), ("G", 9)):
        d.column_dimensions[col].width = w

    # ------------------------------------------------------------ Validation extras: reliability diagram
    mv = sheets["MODEL VALIDATION"]
    mv["K4"] = "Reliability diagram: points on the diagonal = calibrated. Over-confident forecasters sit below it on the right."
    mv["K4"].font = Font(size=9, color=GREY)
    mv["V6"] = "Perfect"; mv["W6"] = "Perfect"; mv["V7"], mv["W7"], mv["V8"], mv["W8"] = 0, 0, 1, 1
    sc = ScatterChart(); sc.title = "Calibration (all categories)"; sc.style = 13; sc.height, sc.width = 9, 12
    sc.x_axis.title = "Mean forecast"; sc.y_axis.title = "Observed frequency"
    sc.x_axis.scaling.min = sc.y_axis.scaling.min = 0; sc.x_axis.scaling.max = sc.y_axis.scaling.max = 1
    s1 = Series(Reference(mv, min_col=14, min_row=7, max_row=16), Reference(mv, min_col=13, min_row=7, max_row=16), title="Observed")
    s1.marker.symbol = "circle"; s1.graphicalProperties.line.noFill = True
    s2 = Series(Reference(mv, min_col=23, min_row=7, max_row=8), Reference(mv, min_col=22, min_row=7, max_row=8), title="Perfect")
    sc.series += [s1, s2]; sc.x_axis.delete = False; sc.y_axis.delete = False
    mv.add_chart(sc, "K22")
    mv["A4"] = anchors_note("MODEL VALIDATION")

    # data-quality CF on RAW DATA quality block + team analysis sample flag
    quality_cf(sheets["RAW DATA"], 19 + [l for _, l in SPEC["qDataQuality"][1]].index("Data Quality"), 7, 1000)
    sheets["TEAM ANALYSIS"].conditional_formatting.add("E7:E1000", FormulaRule(formula=['E7="REDUCED SAMPLE"'], font=Font(color="7F6000", bold=True)))
    sheets["PLAYER AVAILABILITY"].conditional_formatting.add("E7:E1000", FormulaRule(formula=['E7="UNVERIFIED"'], font=Font(color="7F6000", italic=True)))
    sheets["MODEL ENGINE"].conditional_formatting.add("T7:T1000", FormulaRule(formula=['T7=FALSE'], font=Font(color="9C0006", bold=True)))
    # scoreline heat map
    from openpyxl.formatting.rule import ColorScaleRule
    sheets["MODEL ENGINE"].conditional_formatting.add("AD7:AD3000", ColorScaleRule(start_type="min", start_color="FFFFFF", end_type="max", end_color="5B8DEF"))
    for ws in sheets.values():
        ws.sheet_view.zoomScale = 90
    out = os.path.join(HERE, "..", "dist"); os.makedirs(out, exist_ok=True)
    path = os.path.join(out, "FootballIQ.xlsx"); wb.save(path)
    return path


# ---------------------------------------------------------------- Power Query M
def m_list(xs):
    return "{" + ", ".join('"' + x.replace('"', '""') + '"' for x in xs) + "}"


FN_API = '''(path as text, keys as list, labels as list) as table =>
let
    Raw  = Json.Document(Web.Contents(pBaseUrl, [RelativePath = path, Headers = [Accept = "application/json"]])),
    Rows = if Value.Is(Raw, type list) then Raw else {},
    T    = if List.Count(Rows) = 0 then #table(keys, {}) else Table.FromRecords(Rows),
    Sel  = Table.SelectColumns(T, keys, MissingField.UseNull),
    Ren  = Table.RenameColumns(Sel, List.Zip({keys, labels}))
in
    Ren'''

P_BASE = '"https://YOUR-BACKEND-HOST" meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]'

Q_STATUS = '''let
    Raw = Json.Document(Web.Contents(pBaseUrl, [RelativePath = "status", Headers = [Accept = "application/json"]])),
    T   = Record.ToTable(Raw),
    Out = Table.TransformColumns(Table.RenameColumns(T, {"Name", "Key"}), {"Value", each Text.From(_), type text})
in
    Out'''

Q_EXCEL = '''let
    Out = #table(type table [#"Excel Refresh (UTC)" = text], {DateTimeZone.ToText(DateTimeZone.UtcNow(), "yyyy-MM-dd HH:mm:ss")})
in
    Out'''

Q_MANUAL = '''let
    Src     = Excel.CurrentWorkbook(){[Name = "tblManualInput"]}[Content],
    ClientId = Excel.CurrentWorkbook(){[Name = "ClientId"]}[Content]{0}[Column1],
    fnTxt   = (v) => if v = null or v = "" then null
                     else if Value.Is(v, type time) then Time.ToText(v, "HH:mm")
                     else if Value.Is(v, type datetime) then (if DateTime.Time(v) = #time(0,0,0) then DateTime.ToText(v, "yyyy-MM-dd") else DateTime.ToText(v, "HH:mm"))
                     else if Value.Is(v, type date) then Date.ToText(v, "yyyy-MM-dd")
                     else Text.From(v),
    Live    = Table.SelectRows(Src, each [Home Team] <> null or [Away Team] <> null or [Competition] <> null or [Match Date] <> null),
    Recs    = List.Transform(Table.ToRecords(Live), each [row = _[#"#"], match_date = fnTxt(_[Match Date]), competition = fnTxt(_[Competition]),
                     home = fnTxt(_[Home Team]), away = fnTxt(_[Away Team]), kickoff = fnTxt(_[#"Kickoff (HH:MM)"]), fixture_id = fnTxt(_[#"Fixture ID (optional)"])]),
    Body    = Json.FromValue([client_id = ClientId, rows = Recs]),
    Resp    = Json.Document(Web.Contents(pBaseUrl, [RelativePath = "fixtures/manual/sync", Headers = [#"Content-Type" = "application/json"], Content = Body]))[results],
    T       = if List.Count(Resp) = 0 then #table({"row","submission","processing","home_resolved","away_resolved","message","fixture_id"}, {}) else Table.FromRecords(Resp),
    Sel     = Table.SelectColumns(T, {"row","submission","processing","home_resolved","away_resolved","message","fixture_id"}, MissingField.UseNull),
    Out     = Table.RenameColumns(Sel, {"row","#"},{"submission","Submission Status"},{"processing","Processing Status"},{"home_resolved","Home Identified As"},
                                        {"away_resolved","Away Identified As"},{"message","Message"},{"fixture_id","Fixture ID"})
in
    Out'''


def generate_m():
    out = os.path.join(HERE, "powerquery"); os.makedirs(out, exist_ok=True)
    files = {"pBaseUrl": P_BASE, "fnApi": FN_API, "qStatus": Q_STATUS, "qExcelRefresh": Q_EXCEL, "qManualSync": Q_MANUAL}
    for q, (ep, cols) in SPEC.items():
        keys, labels = [k for k, _ in cols], [l for _, l in cols]
        call = f'fnApi("{ep}", {m_list(keys)}, {m_list(labels)})'
        if q == "qDashboard":   # run AFTER the manual sync so manual forecasts are included in the same refresh
            files[q] = f'let\n    SyncRows = Table.RowCount(qManualSync),\n    Out = if SyncRows >= 0 then {call} else null\nin\n    Out'
        else:
            files[q] = f'let\n    Out = {call}\nin\n    Out'
    for name, body in files.items():
        with open(os.path.join(out, f"{name}.pq"), "w", encoding="utf-8") as f:
            f.write(body + "\n")
    order = ["pBaseUrl", "fnApi", "qStatus", "qExcelRefresh", "qCompetitions", "qTeams", "qReferees", "qManualSync", "qDailyFixtures", "qDashboard", "qRawData", "qDataQuality",
             "qTeamAnalysis", "qLastTen", "qHeadToHead", "qAvailability", "qModelEngine", "qScorelines", "qPredictions", "qValidation", "qCalibration", "qMultiTest", "qRegister"]
    with open(os.path.join(out, "ALL_QUERIES.txt"), "w", encoding="utf-8") as f:
        for n in order:
            f.write(f"//==================== QUERY NAME: {n} ====================\n{files[n]}\n\n")


if __name__ == "__main__":
    print(build()); generate_m(); print("M scripts written")
