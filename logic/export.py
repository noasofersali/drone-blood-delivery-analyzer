"""Result tables as plain DataFrames for the "Download CSV" buttons: clear column names with units."""
import math

import pandas as pd

from . import weather


def excess_table(table):
    """Tab 2: one row per unit and study day."""
    columns = {"ID": "unit", "group": "group", "flight_id": "flight", "day": "study_day",
               "storage_age_days": "storage_age_at_day0_days", "age_on_day": "storage_age_days",
               "hemolysis": "hemolysis_pct", "expected": "expected_pct", "excess": "excess_pct"}
    out = table[list(columns)].rename(columns=columns)
    return out.sort_values(["group", "unit", "study_day"]).reset_index(drop=True)


def group_table(summary, control_group=None):
    """Tab 2: mean excess per group and day, t-test against 0."""
    columns = {"group": "group", "day": "study_day", "n": "n_units", "mean": "mean_excess_pct",
               "sem": "sem_pct", "t": "t", "p": "p", "vs_control": "difference_from_control_pct",
               "above_eu": "units_above_0.8pct", "above_fda": "units_above_1pct"}
    out = summary[list(columns)].rename(columns=columns)
    out.insert(1, "is_control", out["group"] == control_group)
    return out


def flight_link_table(link):
    """Tab 2: the per-flight means used for the Spearman correlation."""
    rows = [{"flight": f["flight_id"], "impact_peak_g": f["impact_g"], "impact_dv_ms": f["impact_dv"],
             "n_units": f["n_units"], "mean_excess_pct": f["mean_excess"], "sem_pct": f["sem"]}
            for f in link.get("flights", [])]
    return pd.DataFrame(rows, columns=["flight", "impact_peak_g", "impact_dv_ms", "n_units",
                                       "mean_excess_pct", "sem_pct"])


FLIGHT_COLUMNS = {"flight": "flight", "drop_height": "drop_height_m", "descent_speed": "descent_speed_ms",
                  "opening_g": "opening_peak_g", "impact_g": "impact_peak_g", "impact_dv": "impact_dv_ms",
                  "impulse": "impact_impulse_Ns", "shocks_10g": "shocks_above_10g", "rebounds": "rebounds",
                  "difference": "sensor_difference_fraction", "check_ok": "sensor_check_ok", "mass": "mass_kg"}
WEATHER_COLUMNS = {"time": "weather_time", "wind_speed_ms": "wind_ms", "wind_dir_deg": "wind_from_deg",
                   "gust_ms": "gusts_ms", "temperature_c": "air_temperature_c"}


def flights_table(rows):
    """Tab 3: every analysed flight, with the logged weather at the drop when there is one."""
    out = []
    for row in rows:
        record = {new: row.get(old) for old, new in FLIGHT_COLUMNS.items()}
        w = row.get("weather") or {}
        record.update({new: w.get(old) for old, new in WEATHER_COLUMNS.items()})
        out.append(record)
    return pd.DataFrame(out, columns=list(FLIGHT_COLUMNS.values()) + list(WEATHER_COLUMNS.values()))


HOUR_COLUMNS = {"wind": "wind_ms", "wind_dir": "wind_from_deg", "gust": "gusts_10m_ms", "rain": "rain_mmh",
                "temperature": "air_temperature_c", "pressure": "pressure_pa"}


def weather_table(start_hours, drop_hours, **plan_args):
    """Tab 5: the whole day, hour by hour, at both points, with the GO / NO-GO result of each hour."""
    rows = []
    for s, d in zip(start_hours, drop_hours):
        plan = weather.evaluate_hour(s, d, **plan_args)
        rows.append({
            "hour": s["hour"], "go": plan["go"], "failed_rules": " ".join(plan["failed"]),
            "flight_min": plan["flight_min"] if math.isfinite(plan["flight_min"]) else None,
            "ground_speed_ms": plan["ground_speed"], "headwind_ms": plan["headwind"],
            "crosswind_ms": plan["crosswind"], "drift_m": plan["drift"]["distance"],
            **{f"start_{name}": s[k] for k, name in HOUR_COLUMNS.items()},
            **{f"drop_{name}": d[k] for k, name in HOUR_COLUMNS.items()},
        })
    return pd.DataFrame(rows)
