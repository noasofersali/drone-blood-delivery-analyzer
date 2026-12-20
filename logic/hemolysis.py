"""Tab 1: hemolysis analysis, moved here unchanged from the day06 app.

Column detection (long and wide files, Hebrew names), one-way ANOVA per day, Levene and Tukey,
and the data for the interactive plot with excluded points. long_table() is new: it gives the
clean table that Tab 2 needs.
"""
import math
import warnings
from difflib import SequenceMatcher

import pandas as pd
from scipy import stats

ALPHA = 0.05
KEYS = {
    "value": ["hemolysis", "haemolysis", "hemolisis", "hemo", "המוליזה"],
    "id": ["id", "subject", "sample", "patient", "bag", "donor", "unit", "נבדק"],
    "group": ["group", "grp", "treatment", "arm", "condition", "קבוצה"],
    "time": ["time", "day", "days", "hour", "hrs", "week", "visit", "זמן", "יום"],
}
NAN = float("nan")


def analyze_csv(path, alpha=ALPHA, excluded_points=None):
    """Analyze a hemolysis CSV.

    excluded_points: (unit ID, day) pairs, e.g. [("118", 2)]. Each pair is one measurement to leave out
    of the statistics; the unit's other days stay in. Excluded points still appear in the plot data,
    marked as excluded. Returns the tables, the detected columns and the data for the interactive plot.
    """
    if not 0 < alpha < 1:
        raise ValueError("Alpha must be greater than 0 and less than 1.")

    df, columns = load_data(path)
    excluded_points = {(str(unit), float(day)) for unit, day in (excluded_points or [])}
    return run_analysis(df, columns, alpha, excluded_points)


# ---------------------------------------------------------------------------
# Reading the CSV and detecting the columns
# ---------------------------------------------------------------------------
def load_data(path):
    """Read the CSV, detect the ID/group/time/value columns and return a clean table."""
    df = pd.read_csv(path, sep=None, engine="python", encoding="utf-8-sig")
    df = df.dropna(how="all", axis=1)
    df.columns = df.columns.astype(str).str.strip()
    if df.empty or len(df.columns) < 3:
        raise ValueError("The CSV must contain data and columns for ID, group, time, and hemolysis.")

    def score(column, role):
        return max(
            1.0 if key in column.lower() else
            SequenceMatcher(None, column.lower(), key).ratio()
            for key in KEYS[role]
        )

    numeric = df.apply(
        lambda series: pd.to_numeric(
            series.astype(str).str.strip("% ").str.replace(",", "."), errors="coerce"
        )
    )
    numeric_columns = [column for column in df if numeric[column].notna().mean() > 0.8]
    hemolysis_columns = [column for column in numeric_columns if score(column, "value") > 0.75]

    try:
        if len(hemolysis_columns) > 1:
            remaining = [column for column in df if column not in hemolysis_columns]
            subject_id = max(remaining, key=lambda column: score(column, "id") + df[column].nunique() / len(df))
            group_candidates = [column for column in remaining if column != subject_id]
            group = max(group_candidates, key=lambda column: score(column, "group"))
            df = df.melt([subject_id, group], hemolysis_columns, "Time", "Hemolysis %")
            time, value = "Time", "Hemolysis %"
        else:
            value = max(numeric_columns, key=lambda column: 3 * score(column, "value") + df[column].nunique() / len(df))
            remaining = [column for column in df if column != value]
            subject_id = max(
                remaining,
                key=lambda column: 2 * score(column, "id") + df[column].nunique() / len(df)
                - (df[column].nunique() == len(df)),
            )
            remaining = [
                column for column in remaining
                if column != subject_id and 2 <= df[column].nunique() <= 12
            ]
            fixed = {
                column: (df.groupby(subject_id)[column].nunique() == 1).mean()
                for column in remaining
            }
            group = max(remaining, key=lambda column: score(column, "group") + 2 * fixed[column])
            time = max(
                [column for column in remaining if column != group],
                key=lambda column: score(column, "time") + 2 * (1 - fixed[column]),
            )
    except ValueError as exc:
        raise ValueError(
            "Could not identify ID, group, time, and hemolysis columns. "
            "Check that the CSV contains the expected data."
        ) from exc

    df[value] = pd.to_numeric(df[value].astype(str).str.strip("% ").str.replace(",", "."), errors="coerce")
    df[group] = df[group].astype(str)
    df[subject_id] = df[subject_id].astype(str)
    df = df.dropna(subset=[value])
    df["Day"] = df[time].astype(str).str.extract(r"(\d+\.?\d*)")[0].astype(float)
    df = df.dropna(subset=["Day"])
    if df[group].nunique() < 2 or df.empty:
        raise ValueError("The CSV must contain at least two groups and valid time/day values.")

    columns = {"ID": subject_id, "Group": group, "Time": time, "Hemolysis": value}
    return df, columns


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------
def run_analysis(df, columns, alpha, excluded_points):
    """One-way ANOVA between groups for each day, leaving out the excluded (unit, day) points."""
    subject_id, group, value = columns["ID"], columns["Group"], columns["Hemolysis"]
    df = df.copy()
    df["_excluded"] = [(unit, day) in excluded_points for unit, day in zip(df[subject_id], df["Day"])]
    included = df[~df["_excluded"]]
    groups = sorted(df[group].unique())
    days = sorted(df["Day"].unique())

    group_rows = []
    anova_rows = []
    for day in days:
        samples = [
            included[(included["Day"] == day) & (included[group] == group_name)][value]
            for group_name in groups
        ]
        for group_name, sample in zip(groups, samples):
            group_rows.append({
                "Day": day,
                "Group": group_name,
                "N": len(sample),
                "Mean": sample.mean() if len(sample) else NAN,
                "SD": sample.std() if len(sample) > 1 else NAN,
                "Shapiro p": _safe(lambda: stats.shapiro(sample).pvalue) if len(sample) >= 3 else NAN,
            })
        anova_rows.append(_anova_for_day(day, groups, samples, alpha))

    return {
        "group_table": pd.DataFrame(group_rows),
        "anova_table": pd.DataFrame(anova_rows),
        "detected_columns": columns,
        # Only points that really exist in the data, sorted by day and then unit.
        "excluded_points": sorted(
            {(unit, day) for unit, day in zip(df.loc[df["_excluded"], subject_id], df.loc[df["_excluded"], "Day"])},
            key=lambda point: (point[1], point[0]),
        ),
        "plot_data": _plot_data(df, columns, groups, days),
    }


def _anova_for_day(day, groups, samples, alpha):
    df_between = len(groups) - 1
    df_within = sum(map(len, samples)) - len(groups)
    row = {"Day": day, "F": NAN, "df between": df_between, "df within": df_within,
           "p": NAN, "Levene p": NAN}

    # ANOVA needs every group present and more measurements than groups.
    if any(len(sample) == 0 for sample in samples) or df_within <= 0:
        row["Decision"] = "Not available - a group has no measurements left on this day"
        return row

    f_statistic, p_value = stats.f_oneway(*samples)
    row["F"], row["p"] = f_statistic, p_value
    row["Levene p"] = _safe(lambda: stats.levene(*samples).pvalue)

    verdict = "NOT significant - no difference between groups"
    if p_value < alpha:
        verdict = "SIGNIFICANT difference between groups"
        tukey_p = _safe(lambda: stats.tukey_hsd(*samples).pvalue, default=None)
        if tukey_p is not None:
            pairs = [
                f"{groups[i]} vs {groups[j]}"
                for i in range(len(groups))
                for j in range(i + 1, len(groups))
                if tukey_p[i, j] < alpha
            ]
            if pairs:
                verdict += f" (Tukey: {', '.join(pairs)})"
    row["Decision"] = verdict
    return row


def _safe(calculation, default=NAN):
    """Run a scipy test; return `default` if it can't be computed for this data (e.g. too few values)."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            return calculation()
    except (ValueError, ZeroDivisionError, FloatingPointError):
        return default


# ---------------------------------------------------------------------------
# Data for the interactive plot (no colors or styling here: that's in the website's CSS)
# ---------------------------------------------------------------------------
def _plot_data(df, columns, groups, days):
    """df must have the "_excluded" column added by run_analysis."""
    subject_id, group, value = columns["ID"], columns["Group"], columns["Hemolysis"]

    def number(x):
        return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)

    units = []
    for (group_name, unit), rows in df.sort_values("Day").groupby([group, subject_id], sort=False):
        units.append({
            "id": unit,
            "group": group_name,
            "x": [float(day) for day in rows["Day"]],
            "y": [float(measurement) for measurement in rows[value]],
            "excluded": [bool(flag) for flag in rows["_excluded"]],  # one flag per point
        })

    included = df[~df["_excluded"]]
    means = []
    for group_name in groups:
        summary = included[included[group] == group_name].groupby("Day")[value].agg(["mean", "sem", "count"])
        means.append({
            "group": group_name,
            "x": [float(day) for day in summary.index],
            "mean": [number(m) for m in summary["mean"]],
            "sem": [number(s) for s in summary["sem"]],
            "n": [int(n) for n in summary["count"]],
        })

    group_info = []
    for group_name in groups:
        group_df = df[df[group] == group_name]
        group_info.append({
            "name": group_name,
            "n_units": int(group_df[subject_id].nunique()),
            "n_excluded_points": int(group_df["_excluded"].sum()),
        })

    return {
        "days": [float(day) for day in days],
        "groups": group_info,
        "units": units,
        "means": means,
        "value_label": "Hemolysis %",
    }


# ---------------------------------------------------------------------------
# For Tab 2: one row per measurement with fixed column names
# ---------------------------------------------------------------------------
def long_table(path):
    """Return the measurements as a table with the columns ID, group, day, hemolysis."""
    df, columns = load_data(path)
    return pd.DataFrame({
        "ID": df[columns["ID"]].astype(str).str.strip(),
        "group": df[columns["Group"]].astype(str),
        "day": df["Day"].astype(float),
        "hemolysis": df[columns["Hemolysis"]].astype(float),
    }).reset_index(drop=True)
