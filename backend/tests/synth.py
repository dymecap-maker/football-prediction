"""SYNTHETIC data generator - TEST ONLY. Output is random and must never be used as football history.
It produces a football-data.co.uk-style CSV so the real ingestion path is exercised."""
import csv
import io
from datetime import date, timedelta

import numpy as np

TEAMS = ["Alpha FC", "Bravo United", "Charlie Town", "Delta City", "Echo Rovers", "Foxtrot Athletic", "Golf Wanderers",
         "Hotel Albion", "India Park", "Juliet County", "Kilo Borough", "Lima Rangers"]


def make_csv(seed=0, rounds=76, start=date(2024, 8, 1), rho_zero=True, with_cards=True):
    rng = np.random.default_rng(seed); n = len(TEAMS)
    att, de = rng.normal(0, .3, n), rng.normal(0, .3, n)
    buf = io.StringIO(); w = csv.writer(buf)
    w.writerow(["Div", "Date", "HomeTeam", "AwayTeam", "FTHG", "FTAG", "HTHG", "HTAG", "Referee", "HS", "AS", "HST", "AST", "HC", "AC", "HY", "AY", "HR", "AR"])
    truth = []
    for r in range(rounds):
        order = list(rng.permutation(n))
        d = start + timedelta(days=4 * r)
        for k in range(0, n, 2):
            h, a = order[k], order[k + 1]
            if r % 2: h, a = a, h
            lh, la = np.exp(.2 + .25 + att[h] - de[a]), np.exp(.2 + att[a] - de[h])
            hg, ag = rng.poisson(lh), rng.poisson(la)
            h1 = rng.binomial(hg, .45); a1 = rng.binomial(ag, .45)
            hy, ay = rng.poisson(1.9), rng.poisson(2.2)
            hr, ar = int(rng.random() < .04), int(rng.random() < .05)
            w.writerow(["T1", d.strftime("%d/%m/%Y"), TEAMS[h], TEAMS[a], hg, ag, h1, a1, f"Ref {r % 5}", 12, 10, 4, 3, 5, 4,
                        hy if with_cards else "", ay if with_cards else "", hr if with_cards else "", ar if with_cards else ""])
            truth.append((d, h, a, lh, la))
    return buf.getvalue(), truth, (att, de)
