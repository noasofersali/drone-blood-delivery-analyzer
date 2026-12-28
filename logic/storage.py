"""Tab 2: storage and transport effect.

Expected hemolysis from storage age alone (literature curve), excess hemolysis for every measurement,
statistics per group and day, and the link to the measured flight stress.
"""
import math
import warnings
from difflib import SequenceMatcher

import numpy as np
import pandas as pd
from scipy import optimize, stats

from .constants import HEMOLYSIS_LIMIT_EU, HEMOLYSIS_LIMIT_FDA

MIN_FLIGHTS_FOR_CORRELATION = 5
UNIT_KEYS = {
    "id": ["id", "unit", "bag", "sample", "יחידה", "מזהה"],
    "age": ["storage_age_days", "age", "storage", "days stored", "גיל"],
    "flight": ["flight_id", "flight", "טיסה"],
}


# ---------------------------------------------------------------------------
# Literature curve
# ---------------------------------------------------------------------------
def load_literature(path):
    """Read data/literature_storage_curve.csv: source, day, hemolysis_mean, hemolysis_low, hemolysis_high."""
    df = pd.read_csv(path)
    df.columns = df.columns.str.strip().str.lower()
    missing = {"source", "day", "hemolysis_mean"} - set(df.columns)
    if missing:
        raise ValueError(f"The literature file is missing the columns: {', '.join(sorted(missing))}.")
    for column in ("day", "hemolysis_mean", "hemolysis_low", "hemolysis_high"):
        if column in df:
            df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.dropna(subset=["day", "hemolysis_mean"])
    if len(df) < 3:
        raise ValueError("The literature file needs at least 3 points.")
    return df.sort_values(["source", "day"]).reset_index(drop=True)


def saturating_curve(day, a, b, tau):
    """H(d) = a + b · (1 − e^(−d / τ))"""
    return a + b * (1 - np.exp(-np.asarray(day, dtype=float) / tau))


def fit_curve(days, values):
    """Fit the saturating curve. Returns a, b, tau and R²."""
    days = np.asarray(days, dtype=float)
    values = np.asarray(values, dtype=float)
    guess = [values.min(), max(values.max() - values.min(), 1e-3), max(days.max() / 2, 1.0)]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        params, _ = optimize.curve_fit(
            saturating_curve, days, values, p0=guess,
            bounds=([-np.inf, 0, 0.1], [np.inf, np.inf, 1000]), maxfev=20000,
        )
    predicted = saturating_curve(days, *params)
    ss_res = float(np.sum((values - predicted) ** 2))
    ss_tot = float(np.sum((values - values.mean()) ** 2))
    a, b, tau = (float(p) for p in params)
    return {"a": a, "b": b, "tau": tau, "r2": 1 - ss_res / ss_tot if ss_tot > 0 else 1.0}


def default_source(literature):
    """The literature series with the most points."""
    return literature.groupby("source").size().idxmax()


def expected_curve(literature, method="fit", source=None):
    """Return (function day → expected hemolysis %, description dict).

    The curve is built from one literature series (by default the one with the most points), because
    series from different labs can differ a lot; the spread between series is shown as a band.
    method "fit": the saturating curve H(d) = a + b·(1 − e^(−d/τ)) fitted to that series.
    method "interp": straight lines between its points.
    """
    source = source or default_source(literature)
    rows = literature[literature["source"] == source]
    if rows.empty:
        raise ValueError(f"No literature series called '{source}'.")
    days, values = rows["day"].to_numpy(float), rows["hemolysis_mean"].to_numpy(float)
    if method == "interp":
        return (lambda d: np.interp(np.asarray(d, float), days, values)), {"method": "interp", "source": source}
    if method != "fit":
        raise ValueError("Curve method must be 'fit' or 'interp'.")
    if len(rows) < 3:
        raise ValueError(f"Series '{source}' has fewer than 3 points; use interpolation or another series.")
    params = fit_curve(days, values)
    return (lambda d: saturating_curve(d, params["a"], params["b"], params["tau"])), {"method": "fit", "source": source, **params}


def literature_band(literature, days):
    """Lowest and highest literature series at each day (each series interpolated), for the shaded band."""
    series = []
    for _, rows in literature.groupby("source"):
        if len(rows) >= 2:
            series.append(np.interp(days, rows["day"], rows["hemolysis_mean"]))
    if not series:
        return None
    stacked = np.vstack(series)
    return stacked.min(axis=0), stacked.max(axis=0)


# ---------------------------------------------------------------------------
# Units table
# ---------------------------------------------------------------------------
def _score(column, role):
    return max(1.0 if key in column.lower() else SequenceMatcher(None, column.lower(), key).ratio()
               for key in UNIT_KEYS[role])


def load_units(path):
    """Read the units table (ID, storage age in days, flight ID). Column names are detected."""
    df = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig", dtype=str)
    df.columns = df.columns.astype(str).str.strip()
    if len(df.columns) < 2 or df.empty:
        raise ValueError("The units table needs at least the columns ID and storage age.")
    age = max(df.columns, key=lambda c: _score(c, "age"))
    unit_id = max((c for c in df.columns if c != age), key=lambda c: _score(c, "id"))
    others = [c for c in df.columns if c not in (age, unit_id)]
    flight = max(others, key=lambda c: _score(c, "flight")) if others else None
    out = pd.DataFrame({
        "ID": df[unit_id].astype(str).str.strip(),
        "storage_age_days": pd.to_numeric(df[age].str.replace(",", "."), errors="coerce"),
        "flight_id": (df[flight].fillna("").astype(str).str.strip() if flight else ""),
    })
    if out["storage_age_days"].isna().all():
        raise ValueError(f"Could not read storage ages from the column '{age}'.")
    if (out["storage_age_days"] < 0).any():
        raise ValueError("Storage age cannot be negative.")
    return out.dropna(subset=["storage_age_days"]).reset_index(drop=True)


# ---------------------------------------------------------------------------
# Excess hemolysis
# ---------------------------------------------------------------------------
def excess_table(measurements, units, expected):
    """One row per measurement: storage age on that day, expected, observed and excess hemolysis.

    measurements: ID, group, day, hemolysis (from hemolysis.long_table).
    A unit with storage age d0 on study day 0, measured on study day t, has age d0 + t.
    """
    merged = measurements.merge(units, on="ID", how="left")
    missing = sorted(merged.loc[merged["storage_age_days"].isna(), "ID"].unique())
    merged = merged.dropna(subset=["storage_age_days"]).copy()
    if merged.empty:
        raise ValueError("None of the units in the hemolysis file are in the units table.")
    merged["age_on_day"] = merged["storage_age_days"] + merged["day"]
    merged["expected"] = expected(merged["age_on_day"])
    merged["excess"] = merged["hemolysis"] - merged["expected"]
    merged["flight_id"] = merged["flight_id"].fillna("")
    return merged.reset_index(drop=True), missing


def one_sample_t(values):
    """Mean, SEM, t and p of a one-sample t-test against 0 (NaN when there are too few values)."""
    values = np.asarray(values, dtype=float)
    n = len(values)
    mean = float(values.mean()) if n else math.nan
    if n < 2:
        return {"n": n, "mean": mean, "sem": math.nan, "t": math.nan, "p": math.nan}
    sem = float(values.std(ddof=1) / math.sqrt(n))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        result = stats.ttest_1samp(values, 0.0)
    return {"n": n, "mean": mean, "sem": sem, "t": float(result.statistic), "p": float(result.pvalue)}


def group_summary(table, control_group=None):
    """Mean excess ± SEM per group and day with a t-test against 0, and the difference from the control
    group's mean on the same day."""
    rows = []
    control_mean = {}
    if control_group is not None:
        control = table[table["group"] == control_group]
        control_mean = control.groupby("day")["excess"].mean().to_dict()
    for (group, day), rows_gd in table.groupby(["group", "day"]):
        test = one_sample_t(rows_gd["excess"])
        rows.append({
            "group": group, "day": float(day), **test,
            "vs_control": (test["mean"] - control_mean[day]) if day in control_mean else math.nan,
            "above_eu": int((rows_gd["hemolysis"] > HEMOLYSIS_LIMIT_EU).sum()),
            "above_fda": int((rows_gd["hemolysis"] > HEMOLYSIS_LIMIT_FDA).sum()),
        })
    return pd.DataFrame(rows)


def guess_control(groups):
    """The group whose name looks like a control group, if any."""
    for group in groups:
        if any(word in group.lower() for word in ("control", "ctrl", "ביקורת")):
            return group
    return None


def spearman_test(x, y, exact_up_to=8):
    """Spearman ρ and two-sided p. With few points the usual p-value (t approximation) is wrong, so up to
    exact_up_to points the p-value comes from every possible pairing (an exact permutation test)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    n = len(x)
    if n < 3 or np.unique(x).size < 2 or np.unique(y).size < 2:
        return math.nan, math.nan, ""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        rho = float(stats.spearmanr(x, y).statistic)
        if n <= exact_up_to:
            test = stats.permutation_test((x, y), lambda a, b: stats.spearmanr(a, b).statistic,
                                          permutation_type="pairings", n_resamples=np.inf,
                                          alternative="two-sided")
            return rho, float(test.pvalue), "exact permutation"
        return rho, float(stats.spearmanr(x, y).pvalue), "t approximation"


def flight_link(table, flight_values, day=None):
    """Excess hemolysis vs. the impact peak g of the flight.

    flight_values: {flight_id: {"impact_g": ..., "impact_dv": ...}}. Uses the last study day by default.
    Units that flew together share one impact, so they are not independent: the units of each flight are
    averaged first and the Spearman test uses one point per flight (n = number of flights).
    Returns the unit points (for display), the per-flight means, ρ and p, and a warning when there are
    too few flights.
    """
    flown = table[table["flight_id"].isin(flight_values)].copy()
    if flown.empty:
        return {"points": [], "flights": [], "rho": math.nan, "p": math.nan, "n_flights": 0, "n_units": 0,
                "p_method": "", "warning": "No unit in the units table belongs to an analysed flight."}
    day = flown["day"].max() if day is None else day
    flown = flown[flown["day"] == day]
    flown["impact_g"] = flown["flight_id"].map(lambda f: flight_values[f]["impact_g"])
    flown["impact_dv"] = flown["flight_id"].map(lambda f: flight_values[f].get("impact_dv", math.nan))
    per_flight = (flown.groupby("flight_id")
                  .agg(impact_g=("impact_g", "first"), impact_dv=("impact_dv", "first"),
                       mean_excess=("excess", "mean"), sd=("excess", "std"), n_units=("excess", "size"))
                  .reset_index().sort_values("impact_g"))
    per_flight["sem"] = per_flight["sd"] / np.sqrt(per_flight["n_units"])
    n_flights = len(per_flight)
    rho, p, method = spearman_test(per_flight["impact_g"], per_flight["mean_excess"])
    warning = (f"Only {n_flights} flights — interpret with care." if n_flights < MIN_FLIGHTS_FOR_CORRELATION else "")
    return {"points": flown[["ID", "group", "flight_id", "impact_g", "impact_dv", "excess"]].to_dict("records"),
            "flights": per_flight.drop(columns="sd").to_dict("records"),
            "rho": rho, "p": p, "p_method": method, "n_flights": int(n_flights), "n_units": int(len(flown)),
            "day": float(day), "warning": warning}


def analyze_storage(measurements, units, literature, method="fit", flight_values=None, source=None):
    """Everything Tab 2 shows."""
    expected, curve_info = expected_curve(literature, method, source)
    table, missing = excess_table(measurements, units, expected)
    control = guess_control(sorted(table["group"].unique()))
    return {
        "curve": curve_info,
        "expected": expected,
        "table": table,
        "summary": group_summary(table, control),
        "control_group": control,
        "missing_units": missing,
        "link": flight_link(table, flight_values or {}),
    }
