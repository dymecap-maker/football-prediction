"""Settlement definitions. These are the SAME event definitions the simulator uses."""


def bookings_of(y, r):
    return None if y is None or r is None else y + r


def settle_market(key, m):
    """m: dict with hg, ag, hg_ht, ag_ht, yellow_h, yellow_a, red_h, red_a. Returns 1/0/number or None if unknowable."""
    hg, ag = m.get("hg"), m.get("ag")
    if key.startswith("exp_"):
        return _settle_expect(key, m)
    if hg is None or ag is None:
        return None
    tot = hg + ag
    simple = {
        "p_home_win": hg > ag, "p_away_win": hg < ag, "p_draw": hg == ag, "p_0_0": hg == 0 and ag == 0,
        "p_btts_yes": hg > 0 and ag > 0, "p_btts_no": not (hg > 0 and ag > 0),
    }
    if key in simple:
        return float(simple[key])
    if key.startswith("p_home_ge"): return float(hg >= int(key[-1]))
    if key.startswith("p_away_ge") and "bk" not in key: return float(ag >= int(key[-1]))
    if key.startswith("p_over_"): return float(tot > int(key.split("_")[2]))
    if key.startswith("p_under_"): return float(tot <= int(key.split("_")[2]))
    if key.startswith("p_2h_ge"):
        if m.get("hg_ht") is None or m.get("ag_ht") is None: return None
        return float(tot - m["hg_ht"] - m["ag_ht"] >= int(key[-1]))
    if "_bk_" in key:
        side = "h" if key.startswith("p_home") else "a"
        b = bookings_of(m.get(f"yellow_{side}"), m.get(f"red_{side}"))
        if b is None: return None
        t = key.split("_bk_")[1]
        return float(b >= int(t[2:]) if t.startswith("ge") else b == int(t[2:]))
    return None


def _settle_expect(key, m):
    hg, ag = m.get("hg"), m.get("ag")
    if key == "exp_home_goals": return None if hg is None else float(hg)
    if key == "exp_away_goals": return None if ag is None else float(ag)
    if key == "exp_total_goals": return None if hg is None or ag is None else float(hg + ag)
    if key == "exp_2h_goals":
        if None in (hg, ag, m.get("hg_ht"), m.get("ag_ht")): return None
        return float(hg + ag - m["hg_ht"] - m["ag_ht"])
    if key in ("exp_home_bookings", "exp_away_bookings"):
        s = "h" if "home" in key else "a"
        b = bookings_of(m.get(f"yellow_{s}"), m.get(f"red_{s}"))
        return None if b is None else float(b)
    return None
