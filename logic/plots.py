"""Chart data for every tab, as plain JSON-ready dictionaries.

No colours or styling here: each trace names a colour role ("group-1", "accent", "danger", …) and
static/js/charts.js takes the real colours from the CSS theme. Reference lines are legend entries,
never text written on the plot.

Chart format:
  {"id": "...", "traces": [{"x": [...], "y": [...], "name": "...", "color": "accent", "mode": "lines",
                             "dash": "dot", "faded": True, "axis": "y2", "text": [...], "hover": "..."}],
   "layout": {"x": "x title", "y": "y title", "y2": "...", "ylog": True, "bands": [...], "equal": True}}
"""
import math

import numpy as np
import pandas as pd

from .constants import HEMOLYSIS_LIMIT_EU, HEMOLYSIS_LIMIT_FDA

LOG_TICKS = [1, 10, 100, 1000, 10000]


def clean(value):
    """numpy → lists/floats, NaN/inf → None, so the result can be sent as JSON."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if isinstance(value, (np.ndarray, pd.Series, pd.Index)):
        return [clean(v) for v in np.asarray(value).tolist()]
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        return None if not math.isfinite(float(value)) else float(value)
    return value


def _thin(*arrays, max_points=4000):
    """Every n-th point so a chart never gets too heavy."""
    n = len(arrays[0])
    step = max(1, n // max_points)
    return [np.asarray(a)[::step] for a in arrays]


def hline(y, x0, x1, name, color, dash="dash"):
    return {"x": [x0, x1], "y": [y, y], "name": name, "color": color, "mode": "lines", "dash": dash, "width": 1.5,
            "hover": "skip"}


# ---------------------------------------------------------------------------
# Tab 2
# ---------------------------------------------------------------------------
def storage_charts(result, literature, band):
    days = np.linspace(0, max(49, float(result["table"]["age_on_day"].max()) + 2), 200)
    expected = result["expected"](days)
    groups = sorted(result["table"]["group"].unique())
    last_day = result["table"]["day"].max()

    curve = []
    if band is not None:
        low, high = band
        curve.append({"x": days, "y": high, "y_low": low, "name": "Literature range", "color": "muted", "band": True})
    curve.append({"x": days, "y": expected, "name": f"Expected ({result['curve']['source']})", "color": "muted", "width": 2.5})
    symbols = ["diamond", "square-open", "triangle-up", "circle-open"]
    for i, (source, rows) in enumerate(literature.groupby("source")):
        curve.append({"x": rows["day"], "y": rows["hemolysis_mean"], "name": source, "color": "muted",
                      "mode": "markers", "symbol": symbols[i % len(symbols)]})
    curve.append(hline(HEMOLYSIS_LIMIT_EU, 0, days[-1], "EU limit 0.8 %", "danger"))
    curve.append(hline(HEMOLYSIS_LIMIT_FDA, 0, days[-1], "FDA limit 1 %", "danger", "dot"))
    for i, group in enumerate(groups):
        rows = result["table"][(result["table"]["group"] == group) & (result["table"]["day"] == last_day)]
        curve.append({"x": rows["age_on_day"], "y": rows["hemolysis"], "name": group, "color": f"group-{i + 1}",
                      "mode": "markers", "size": 9, "text": [f"Unit {u}" for u in rows["ID"]],
                      "hover": "%{text}<br>age %{x:.0f} d: %{y:.3f} %"})
    top = max(1.1, float(result["table"]["hemolysis"].max()) * 1.1)

    boxes = []
    for i, group in enumerate(groups):
        rows = result["table"][result["table"]["group"] == group]
        boxes.append({"type": "box", "x": [f"Day {d:g}" for d in rows["day"]], "y": rows["excess"], "name": group,
                      "color": f"group-{i + 1}", "text": [f"Unit {u}" for u in rows["ID"]]})
    labels = [f"Day {d:g}" for d in sorted(result["table"]["day"].unique())]
    boxes.append(hline(0, labels[0], labels[-1], "Expected from storage alone", "muted", "solid"))

    link = result["link"]
    scatter = []
    for i, group in enumerate(groups):
        points = [p for p in link["points"] if p["group"] == group]
        if points:
            scatter.append({"x": [p["impact_g"] for p in points], "y": [p["excess"] for p in points],
                            "name": f"{group} (units)", "color": f"group-{i + 1}", "mode": "markers", "size": 7,
                            "faded": True, "text": [f"Unit {p['ID']} · {p['flight_id']}" for p in points],
                            "hover": "%{text}<br>%{x:.1f} g · excess %{y:.3f} %"})
    if link.get("flights"):
        flights = link["flights"]
        scatter.append({"x": [f["impact_g"] for f in flights], "y": [f["mean_excess"] for f in flights],
                        "error": [f["sem"] if f["sem"] == f["sem"] else 0 for f in flights],
                        "name": "Flight mean ± SEM (used for ρ)", "color": "text", "mode": "markers+lines",
                        "size": 11, "symbol": "diamond", "width": 1, "dash": "dot",
                        "text": [f"{f['flight_id']} · {f['n_units']} units" for f in flights],
                        "hover": "%{text}<br>%{x:.1f} g · mean excess %{y:.3f} %"})
    return [
        {"id": "storage-curve", "traces": curve,
         "layout": {"x": "Storage age (days)", "y": "Hemolysis (%)", "yrange": [0, top]}},
        {"id": "storage-excess", "traces": boxes,
         "layout": {"x": "", "y": "Excess hemolysis (%)", "boxmode": "group"}},
        {"id": "storage-link", "traces": scatter,
         "layout": {"x": "Impact peak of the unit's flight (g)", "y": f"Excess hemolysis, day {link.get('day', 0):g} (%)"}},
    ]


# ---------------------------------------------------------------------------
# Tab 3
# ---------------------------------------------------------------------------
PHASE_COLORS = {"Hover": "muted", "Free fall": "danger", "Parachute opening": "warn",
                "Parachute descent": "accent", "On the ground": "ok"}


def flight_charts(result):
    p = result["pressure_series"]
    t, h, v = _thin(p["t"], p["h"], p["v"])
    bands = [{"x0": ph["start"], "x1": ph["end"], "color": PHASE_COLORS[ph["name"]], "label": ph["name"]}
             for ph in result["phases"]]
    charts = [{"id": "flight-height", "traces": [
        {"x": t, "y": h, "name": "Height (m)", "color": "accent"},
        {"x": t, "y": v, "name": "Vertical speed (m/s)", "color": "group-2", "axis": "y2"}],
        "layout": {"x": "Time (s)", "y": "Height (m)", "y2": "Vertical speed (m/s, down +)", "bands": bands}}]

    a = result["accel_series"]
    events = [e for e in (result["opening"], result["impact"]) if e]
    whole = [{"x": a["t"], "y": a["mag"], "name": "|a|", "color": "text", "width": 1}]
    for axis, color in (("x", "group-1"), ("y", "group-2"), ("z", "group-3")):
        whole.append({"x": a["t"], "y": a[axis], "name": axis, "color": color, "width": 1, "hidden": True})
    if events:
        whole.append({"x": [e["peak_time"] for e in events], "y": [e["peak_g"] for e in events],
                      "name": "Events", "color": "danger", "mode": "markers+text", "size": 8,
                      "text": [f"{label} {e['peak_g']:.1f} g" for label, e in
                               zip(["Opening", "Impact"] if result["opening"] else ["Impact"], events)],
                      "textposition": "middle left"})
    charts.append({"id": "flight-accel", "traces": whole,
                   "layout": {"x": "Time (s)", "y": "Acceleration (g)"}})

    for key, label in (("impact", "impact"), ("opening", "opening")):
        e = result[key]
        if not e:
            continue
        s = e["series"]
        ms = (s["t"] - e["start"]) * 1000
        bands = None
        if label == "impact":   # the part used for Δv, and rebounds merged into the window
            bands = [{"x0": 0.0, "x1": (e["primary"]["end"] - e["start"]) * 1000, "color": "accent",
                      "label": "primary pulse"}]
            bands += [{"x0": (r["start"] - e["start"]) * 1000, "x1": (r["end"] - e["start"]) * 1000,
                       "color": "warn", "label": "rebound"} for r in e["rebounds"] if r["merged"]]
        charts.append({"id": f"flight-{label}-accel", "traces": [
            {"x": ms, "y": s["a_g"][:, i], "name": n, "color": f"group-{i + 1}", "width": 1.2}
            for i, n in enumerate("xyz")],
            "layout": {"x": f"Time from {label} window start (ms)", "y": "Acceleration (g)", "bands": bands}})
        vel = [{"x": ms, "y": s["v"][:, i], "name": n, "color": f"group-{i + 1}", "width": 1.5} for i, n in enumerate("xyz")]
        vel.append({"x": ms, "y": s["v_mag"], "name": "|Δv|", "color": "text", "width": 2.5})
        if label == "impact" and result["descent_speed"] == result["descent_speed"]:
            vel.append(hline(result["descent_speed"], float(ms[0]), float(ms[-1]), "from pressure", "danger", "dot"))
        charts.append({"id": f"flight-{label}-velocity", "traces": vel,
                       "layout": {"x": f"Time from {label} window start (ms)", "y": "Velocity change (m/s)",
                                  "bands": bands}})
        charts.append({"id": f"flight-{label}-force", "traces": [
            {"x": ms, "y": s["force"], "name": "|F|", "color": "group-2", "fill": True}],
            "layout": {"x": f"Time from {label} window start (ms)", "y": f"Force (N), m = {result['mass']:g} kg",
                       "legend": False}})
    return charts


# ---------------------------------------------------------------------------
# Tab 4
# ---------------------------------------------------------------------------
def _split_open(x, sweep, name, color, calibrated_speed):
    """Solid where the parachute opened in time, faded dotted where the box landed first (joined)."""
    opened = np.asarray(sweep["opened"], bool)
    g = np.asarray(sweep["impact_g"], float)
    ok = np.where(opened, g, np.nan)
    previous = np.concatenate([[True], opened[:-1]])
    bad = np.where(~opened | ~previous, g, np.nan)
    outside = [(not o) or (calibrated_speed and v > 2 * calibrated_speed) for o, v in zip(opened, sweep["v_impact"])]
    text = [f"{'Parachute open' if o else 'Landed before the parachute opened'}<br>impact {v:.1f} m/s"
            + (" · <b>outside calibrated range</b>" if out else "")
            for o, v, out in zip(opened, sweep["v_impact"], outside)]
    hover = "%{x:.0f}: %{y:.0f} g<br>%{text}"
    return [{"x": x, "y": ok, "name": name, "color": color, "width": 2.5, "group": name, "text": text, "hover": hover},
            {"x": x, "y": bad, "name": name, "color": color, "width": 1.5, "dash": "dot", "faded": True,
             "group": name, "legend": False, "text": text, "hover": hover}]


def log_axis(title):
    return {"y": title, "ylog": True, "ytickvals": LOG_TICKS}


def drop_charts(sim, by_height, by_height_chute, no_chute, by_mass, by_delay, measured=None, calibrated_speed=None):
    t, v, h = _thin(sim["t"], sim["v"], sim["height"])
    fall = [{"x": t, "y": v, "name": "Speed (m/s)", "color": "group-2", "width": 2.5},
            {"x": t, "y": h, "name": "Height (m)", "color": "accent", "axis": "y2", "width": 2.5}]
    if measured is not None:
        fall.append({"x": measured["t"], "y": measured["v"], "name": "Speed, measured flight", "color": "muted", "dash": "dot"})
    charts = [{"id": "drop-fall", "traces": fall,
               "layout": {"x": "Time after release (s)", "y": "Speed (m/s)", "y2": "Height (m)"}}]

    traces = []
    for i, (mass, sweep) in enumerate(by_height):
        traces += _split_open(sweep["height"], sweep, f"{mass:g} kg", f"group-{i + 1}", calibrated_speed)
    charts.append({"id": "drop-height-mass", "traces": traces,
                   "layout": {"x": "Drop height (m)", **log_axis("Impact peak (g, log scale)")}})

    traces = _split_open(by_height_chute["height"], by_height_chute, "With parachute", "group-3", calibrated_speed)
    traces.append({"x": no_chute["height"], "y": no_chute["impact_g"], "name": "No parachute", "color": "group-2",
                   "dash": "dot", "faded": True, "hover": "%{x:.0f} m: %{y:.0f} g<br>outside calibrated range"})
    charts.append({"id": "drop-height-chute", "traces": traces,
                   "layout": {"x": "Drop height (m)", **log_axis("Impact peak (g, log scale)")}})

    traces = []
    for i, line in enumerate(by_mass):
        traces += _split_open(line["mass"], {"opened": line["opened"], "impact_g": line["impact_g"],
                                             "v_impact": [0] * len(line["mass"])},
                              f"D = {line['diameter']:g} m", f"group-{i + 1}", None)
    charts.append({"id": "drop-mass", "traces": traces,
                   "layout": {"x": "Payload mass (kg)", **log_axis("Impact peak (g, log scale)")}})

    charts.append({"id": "drop-delay", "traces": [
        {"x": by_delay["delay"], "y": by_delay["open_peak_g"], "name": "Opening peak", "color": "group-4", "width": 2.5,
         "mode": "lines+markers"}],
        "layout": {"x": "Parachute opening delay (s)", "y": "Opening peak (g)", "legend": False}})
    return charts


# ---------------------------------------------------------------------------
# Tab 5
# ---------------------------------------------------------------------------
def weather_charts(start_hours, drop_hours, chosen, plan, cooling_curve, settings):
    hours = [h["hour"] for h in start_hours]
    wind = [max(a["wind"], b["wind"]) for a, b in zip(start_hours, drop_hours)]
    gust = [max(a["gust"], b["gust"]) for a, b in zip(start_hours, drop_hours)]
    top = max(16, math.ceil(max(wind + gust)) + 2)
    charts = [{"id": "weather-wind", "traces": [
        {"x": hours, "y": wind, "name": "Wind", "color": "accent", "width": 2.5},
        {"x": hours, "y": gust, "name": "Gusts", "color": "group-2", "width": 2.5},
        hline(settings["max_wind"], 0, 23, "Wind limit", "accent"),
        hline(settings["max_gust"], 0, 23, "Gust limit", "group-2"),
        {"x": [chosen, chosen], "y": [0, top], "name": "Take-off", "color": "muted", "mode": "lines", "hover": "skip"}],
        "layout": {"x": "Hour", "y": "Speed (m/s)", "yrange": [-0.8, top], "xrange": [-0.5, 23.5], "xdtick": 3}}]

    minutes, temps, t_limit, limit = cooling_curve
    end = minutes[-1]
    temp = [{"x": [0, end, end, 0, 0], "y": [1, 1, 10, 10, 1], "name": "Allowed 1–10 °C", "color": "ok",
             "band_shape": True, "hover": "skip"},
            {"x": minutes, "y": temps, "name": "Blood temperature", "color": "group-3", "width": 2.5}]
    if math.isfinite(plan["flight_min"]):
        temp.append({"x": [plan["flight_min"]] * 2, "y": [0, 14], "name": f"Arrival ({plan['flight_min']:.0f} min)",
                     "color": "accent", "mode": "lines", "dash": "dash", "hover": "skip"})
    if math.isfinite(t_limit):
        temp.append({"x": [t_limit] * 2, "y": [0, 14], "name": f"Leaves range ({t_limit:.0f} min)",
                     "color": "danger", "mode": "lines", "dash": "dot", "hover": "skip"})
    charts.append({"id": "weather-cooling", "traces": temp,
                   "layout": {"x": "Minutes after take-off", "y": "Blood temperature (°C)", "yrange": [-0.7, 14]}})

    d = plan["drift"]
    angles = np.radians(np.arange(0, 361, 5))
    radius = max(d["distance"], 1)
    lim = math.ceil(radius * 1.25 / 100) * 100
    charts.append({"id": "weather-drift", "traces": [
        {"x": radius * np.sin(angles), "y": radius * np.cos(angles), "name": "Any direction", "color": "muted",
         "dash": "dash", "width": 1, "hover": "skip"},
        {"x": [0, d["east"]], "y": [0, d["north"]], "name": f"Wind from {drop_hours[chosen]['wind_dir']:.0f}°",
         "color": "group-2", "width": 2, "hover": "skip"},
        {"x": [0], "y": [0], "name": "Drop point", "color": "accent", "mode": "markers", "size": 12},
        {"x": [d["east"]], "y": [d["north"]], "name": "Expected landing", "color": "group-2", "mode": "markers",
         "size": 12, "symbol": "x"}],
        "layout": {"x": "East (m)", "y": "North (m)", "xrange": [-lim, lim], "yrange": [-lim, lim], "equal": True}})
    return charts
