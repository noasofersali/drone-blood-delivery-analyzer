"""Drone Blood Delivery Analyzer: Flask routes only.

Each route reads the form or the uploaded files, calls functions from logic/, and passes the results
to a template. No calculations here (README section 9, rules 1–2).
"""
import json
import math
import numbers
import os
import re
import secrets
import time
from datetime import date as Date
from pathlib import Path
from uuid import uuid4

import numpy as np
from flask import Flask, Response, jsonify, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from logic import drop_model, export, flight, hemolysis, plots, route, storage, weather
from logic.constants import COOLING_DEFAULTS, DRONE_DEFAULTS, DROP_DEFAULTS, FLIGHT_DEFAULTS

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")
EXAMPLE_FLIGHTS = ["F01", "F02", "F03"]
DEFAULT_START = "31.2520, 34.7915"   # any two points: change them by clicking on the map
DEFAULT_DROP = "31.3480, 34.8700"

app = Flask(__name__)
app.config.update(
    UPLOAD_FOLDER=BASE_DIR / "uploads",
    WEATHER_LOG_FOLDER=BASE_DIR / "weather_log",
    EXAMPLE_FOLDER=BASE_DIR / "example_data",
    LITERATURE_FILE=BASE_DIR / "data" / "literature_storage_curve.csv",
    WEATHER_FETCH=weather.download,     # the tests replace this, so they never use the internet
    MAX_CONTENT_LENGTH=50 * 1024 * 1024,
)
# The session cookie remembers which files are in use, so every tab can use them without a new upload.
# Set SECRET_KEY to keep the files across server restarts; otherwise a new key is made at every start.
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
WEATHER_CACHE = {}   # (lat, lon, date) → downloaded day, so changing the hour doesn't download again


# ---------------------------------------------------------------------------
# How numbers are shown on the page
# ---------------------------------------------------------------------------
def _is_missing(value):
    return value is None or (isinstance(value, float) and not math.isfinite(value))


@app.template_filter("num")
def format_number(value, digits=3):
    """Whole numbers without decimals, other numbers rounded, missing values as a dash."""
    if _is_missing(value):
        return "—"
    if not isinstance(value, numbers.Number):
        return value
    if float(value).is_integer() and digits <= 3:
        return f"{int(value)}"
    return f"{value:.{digits}f}"


@app.template_filter("fixed")
def format_fixed(value, digits=1):
    return "—" if _is_missing(value) or not isinstance(value, numbers.Number) else f"{value:,.{digits}f}"


@app.template_filter("pval")
def format_p_value(value):
    if _is_missing(value):
        return "—"
    return "< 0.001" if value < 0.001 else f"{value:.3f}"


@app.context_processor
def page_globals():
    return {"tabs": [("hemolysis_page", "1 · Hemolysis"), ("storage_page", "2 · Storage & transport"),
                     ("flight_page", "3 · Flight analysis"), ("drop", "4 · Drop simulator"),
                     ("weather_page", "5 · Weather & route")]}


# ---------------------------------------------------------------------------
# Uploads and form values
# ---------------------------------------------------------------------------
def save_upload(field, label):
    """Save one uploaded CSV to uploads/ and return (upload id, path). Raises ValueError with a clear message."""
    uploaded = request.files.get(field)
    if uploaded is None or not uploaded.filename:
        raise ValueError(f"Please choose the {label} (CSV file) or use the example files.")
    if Path(uploaded.filename).suffix.lower() not in (".csv", ".txt"):
        raise ValueError(f"The {label} must be a .csv file (got '{uploaded.filename}').")
    folder = Path(app.config["UPLOAD_FOLDER"])
    folder.mkdir(parents=True, exist_ok=True)
    upload_id = uuid4().hex
    path = folder / f"{upload_id}_{secure_filename(uploaded.filename)}"
    uploaded.save(path)
    return upload_id, path


def find_upload(upload_id):
    if not isinstance(upload_id, str) or not UPLOAD_ID_PATTERN.fullmatch(upload_id):
        return None
    matches = [p for p in Path(app.config["UPLOAD_FOLDER"]).glob(f"{upload_id}_*") if p.is_file()]
    return matches[0] if len(matches) == 1 else None


def example(name):
    return Path(app.config["EXAMPLE_FOLDER"]) / name


# ---------------------------------------------------------------------------
# Files shared between tabs: the last file of each kind is remembered in the session cookie
# ---------------------------------------------------------------------------
EXAMPLE_FILES = {"hemolysis": "hemolysis_example.csv", "units": "units_example.csv"}


def remember_file(kind, upload_id, name, tab):
    files = session.get("files", {})
    files[kind] = {"id": upload_id, "name": name, "tab": tab}
    session["files"] = files


def current_file(kind):
    """The file of this kind used last in any tab, with its path; None if there is none (or it is gone)."""
    record = session.get("files", {}).get(kind)
    if not record:
        return None
    path = example(EXAMPLE_FILES[kind]) if record["id"] == "example" else find_upload(record["id"])
    return {**record, "path": path} if path else None


def file_for(kind, field, label, tab):
    """A file chosen now in `field`, otherwise the one used last in any tab. Returns (path, name)."""
    uploaded = request.files.get(field)
    if uploaded is not None and uploaded.filename:
        upload_id, path = save_upload(field, label)
        remember_file(kind, upload_id, uploaded.filename, tab)
        return path, uploaded.filename
    record = current_file(kind)
    if record:
        return record["path"], record["name"]
    raise ValueError(f"Please choose the {label} (CSV file) or use the example files.")


def use_examples(*kinds, tab):
    for kind in kinds:
        remember_file(kind, "example", f"{EXAMPLE_FILES[kind]} (example)", tab)


def csv_download(table, filename):
    return Response(table.to_csv(index=False, float_format="%.6g"), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


def number(name, default, low=None, high=None, label=None, source=None):
    """A number from the form (or the query string); the default when empty. Raises ValueError when invalid."""
    raw = (source or request.values).get(name, "")
    if str(raw).strip() == "":
        return default
    try:
        value = float(str(raw).replace(",", "."))
    except ValueError:
        raise ValueError(f"{label or name} must be a number (got '{raw}').")
    if not math.isfinite(value) or (low is not None and value < low) or (high is not None and value > high):
        raise ValueError(f"{label or name} must be between {low:g} and {high:g}.")
    return value


def charts_json(charts):
    return plots.clean(charts)


# ---------------------------------------------------------------------------
# Flights analysed in Tab 3, kept for Tab 2 (link to hemolysis) and Tab 4 (calibration)
# ---------------------------------------------------------------------------
def flights_file():
    return Path(app.config["UPLOAD_FOLDER"]) / "flights.json"


def stored_flights():
    path = flights_file()
    flights = json.loads(path.read_text()) if path.exists() else {}
    for flight_id in EXAMPLE_FLIGHTS:          # the example flights are always available
        if flight_id not in flights:
            flights[flight_id] = flight_record(flight_id, analyze_example_flight(flight_id))
    return flights


def remember_flight(flight_id, record):
    path = flights_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    flights = json.loads(path.read_text()) if path.exists() else {}
    flights[flight_id] = record
    path.write_text(json.dumps(plots.clean(flights), indent=1))


def flight_record(flight_id, result):
    """What other tabs need from a flight analysis."""
    row = flight.summary_row(flight_id, result)
    p = result["pressure_series"]
    keep = (p["t"] >= result["times"]["release"]) & (p["t"] <= result["times"]["impact"] + 0.5)
    return plots.clean({**row, "mass": result["mass"],
                        "speed_curve": {"t": p["t"][keep] - result["times"]["release"], "v": p["v"][keep]}})


_EXAMPLE_RESULTS = {}


def analyze_example_flight(flight_id, **settings):
    key = (flight_id, json.dumps(settings, sort_keys=True, default=str))
    if key not in _EXAMPLE_RESULTS:
        _EXAMPLE_RESULTS[key] = flight.analyze_flight(example(f"{flight_id}_accel.csv"),
                                                      example(f"{flight_id}_pressure.csv"), **settings)
    return _EXAMPLE_RESULTS[key]


def weather_log_rows():
    """The user's weather log plus the example log (weather at the example flights)."""
    folder = Path(app.config["WEATHER_LOG_FOLDER"])
    return weather.read_log(folder / "weather_log.csv") + weather.read_log(example("weather_log_example.csv"))


# ---------------------------------------------------------------------------
# Tab 1: Hemolysis (day06)
# ---------------------------------------------------------------------------
def hemolysis_sections(analysis, alpha, baseline=None, notes=None):
    notes = notes or {}
    group_table, anova_table = analysis["group_table"], analysis["anova_table"]
    baseline_p = {}
    if baseline is not None:
        days = {day for _, day in analysis["excluded_points"]}
        baseline_p = {row["Day"]: row["p"] for row in baseline["anova_table"].to_dict("records") if row["Day"] in days}
    return {
        "alpha": alpha,
        "group_columns": list(group_table.columns), "group_rows": group_table.to_dict("records"),
        "anova_columns": list(anova_table.columns), "anova_rows": anova_table.to_dict("records"),
        "baseline_p": baseline_p,
        "excluded_points": [{"unit": u, "day": d, "note": notes.get((u, d), "")} for u, d in analysis["excluded_points"]],
    }


MAX_NOTE_LENGTH = 300


def valid_points(points):
    def valid(point):
        if not isinstance(point, list) or len(point) not in (2, 3):
            return False
        unit, day, *rest = point
        note = rest[0] if rest else ""
        return (isinstance(unit, str) and isinstance(day, (int, float)) and not isinstance(day, bool)
                and (note is None or (isinstance(note, str) and len(note) <= MAX_NOTE_LENGTH)))
    return isinstance(points, list) and all(valid(p) for p in points)


@app.route("/")
def index():
    return redirect(url_for("hemolysis_page"))


@app.route("/hemolysis", methods=["GET", "POST"])
def hemolysis_page():
    error = results = None
    alpha_value = request.form.get("alpha", session.get("alpha", str(hemolysis.ALPHA)))
    try:
        if request.method == "POST":
            alpha = number("alpha", hemolysis.ALPHA, 1e-6, 0.999999, "Significance level (α)")
            session["alpha"] = alpha_value
            if request.form.get("example"):
                use_examples("hemolysis", tab="Tab 1")
            else:
                file_for("hemolysis", "file", "hemolysis file", "Tab 1")
        else:
            alpha = number("alpha", hemolysis.ALPHA, 1e-6, 0.999999, "Significance level (α)",
                           source={"alpha": alpha_value})
        current = current_file("hemolysis")
        if current:   # a file chosen here or in another tab: show its results straight away
            analysis = hemolysis.analyze_csv(current["path"], alpha=alpha)
            results = {**hemolysis_sections(analysis, alpha), "upload_id": current["id"], "file_name": current["name"],
                       "detected_columns": analysis["detected_columns"], "plot_data": analysis["plot_data"]}
    except ValueError as exc:
        error = str(exc)
    except (OSError, UnicodeDecodeError) as exc:
        error = f"Could not read or process that CSV file: {exc}"
    return render_template("hemolysis.html", error=error, results=results, alpha_value=alpha_value,
                           current=current_file("hemolysis"))


@app.post("/hemolysis/recalculate")
def hemolysis_recalculate():
    """Rerun the analysis without the points the user clicked on (same as day06)."""
    payload = request.get_json(silent=True) or {}
    upload_id = payload.get("upload_id")
    path = example("hemolysis_example.csv") if upload_id == "example" else find_upload(upload_id)
    if path is None:
        return jsonify(error="The uploaded CSV could not be found. Please upload it again."), 404
    excluded = payload.get("excluded_points", [])
    if not valid_points(excluded):
        return jsonify(error=f"excluded_points must be a list of [unit ID, day] or [unit ID, day, note] "
                             f"(notes up to {MAX_NOTE_LENGTH} characters)."), 400
    alpha = payload.get("alpha", hemolysis.ALPHA)
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        return jsonify(error="Alpha must be a number between 0 and 1."), 400
    notes = {(p[0], float(p[1])): (p[2] or "").strip() for p in excluded if len(p) == 3}
    try:
        analysis = hemolysis.analyze_csv(path, alpha=alpha, excluded_points=[p[:2] for p in excluded])
        baseline = hemolysis.analyze_csv(path, alpha=alpha) if analysis["excluded_points"] else None
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        return jsonify(error=str(exc)), 400
    sections = hemolysis_sections(analysis, alpha, baseline, notes)
    return jsonify({
        "summary_html": render_template("_hemo_summary.html", results=sections),
        "excluded_html": render_template("_hemo_excluded.html", results=sections),
        "tables_html": render_template("_hemo_tables.html", results=sections),
        "plot_data": analysis["plot_data"],
    })


# ---------------------------------------------------------------------------
# Tab 2: Storage and transport effect
# ---------------------------------------------------------------------------
def storage_files():
    """The hemolysis file and units table in use (the example units go with the example hemolysis file)."""
    hemo, units = current_file("hemolysis"), current_file("units")
    if hemo and not units and hemo["id"] == "example":
        units = {"id": "example", "name": "units_example.csv (example)", "path": example("units_example.csv")}
    return hemo, units


def run_storage(form, literature):
    hemo, units = storage_files()
    if not hemo or not units:
        return None
    flights = stored_flights()
    result = storage.analyze_storage(
        hemolysis.long_table(hemo["path"]), storage.load_units(units["path"]), literature,
        method=form["method"], source=form["source"] or None,
        flight_values={fid: {"impact_g": f["impact_g"], "impact_dv": f["impact_dv"]}
                       for fid, f in flights.items() if f.get("impact_g") is not None})
    return result, f"{hemo['name']} + {units['name']}"


@app.route("/storage", methods=["GET", "POST"])
def storage_page():
    error = results = None
    saved = session.get("storage_form", {})
    form = {"method": request.values.get("method", saved.get("method", "fit")),
            "source": request.values.get("source", saved.get("source", ""))}
    try:
        literature = storage.load_literature(app.config["LITERATURE_FILE"])
    except (OSError, ValueError) as exc:
        return render_template("storage.html", error=f"Literature file: {exc}", results=None, form=form,
                               sources=[], files=storage_files())
    sources = sorted(literature["source"].unique())
    try:
        if request.method == "POST":
            session["storage_form"] = form
            if request.form.get("example"):
                use_examples("hemolysis", "units", tab="Tab 2")
            else:
                file_for("hemolysis", "hemolysis", "hemolysis file", "Tab 2")
                file_for("units", "units", "units table", "Tab 2")
        ran = run_storage(form, literature)
        if ran:
            result, names = ran
            band = literature_band_for(result, literature)
            charts = plots.storage_charts(result, literature, band)
            results = {"names": names, "curve": result["curve"], "summary": result["summary"].to_dict("records"),
                       "control": result["control_group"], "missing": result["missing_units"],
                       "link": result["link"], "charts": charts_json(charts),
                       "table": result["table"].sort_values(["group", "ID", "day"]).to_dict("records")}
    except ValueError as exc:
        error = str(exc)
    except (OSError, UnicodeDecodeError, KeyError) as exc:
        error = f"Could not read or process the files: {exc}"
    return render_template("storage.html", error=error, results=results, form=form, sources=sources,
                           files=storage_files())


@app.get("/storage/<table>.csv")
def storage_csv(table):
    if table not in ("units", "groups", "flights"):
        return not_found(None)
    try:
        literature = storage.load_literature(app.config["LITERATURE_FILE"])
        form = {"method": "fit", "source": "", **session.get("storage_form", {})}
        ran = run_storage(form, literature)
    except (OSError, UnicodeDecodeError, KeyError, ValueError) as exc:
        return render_template("error.html", message=f"Could not make the table: {exc}"), 400
    if not ran:
        return render_template("error.html", message="Analyse the files in Tab 2 first."), 400
    result = ran[0]
    if table == "units":
        return csv_download(export.excess_table(result["table"]), "excess_hemolysis_per_unit.csv")
    if table == "groups":
        return csv_download(export.group_table(result["summary"], result["control_group"]), "excess_by_group_and_day.csv")
    return csv_download(export.flight_link_table(result["link"]), "excess_per_flight.csv")


def literature_band_for(result, literature):
    days = np.linspace(0, max(49, float(result["table"]["age_on_day"].max()) + 2), 200)
    return storage.literature_band(literature, days)


# ---------------------------------------------------------------------------
# Tab 3: Flight analysis
# ---------------------------------------------------------------------------
FLIGHT_FIELDS = [("mass", "Payload mass (kg)", 0.01, 100), ("threshold_g", "Event threshold (g)", 0.5, 50),
                 ("speed_window_s", "Speed fit window (s)", 0.2, 10), ("p0_window_s", "Ground pressure window (s)", 1, 120),
                 ("cutoff_hz", "Low-pass filter cut-off (Hz, empty = off)", 1, 5000)]
PHASE_FIELDS = [("release", "Release"), ("opening", "Parachute opening"), ("steady", "Steady descent"),
                ("impact", "Impact")]


FLIGHT_FORM_KEYS = ("flight_id", "example_flight", "phase_note", "drop_point", "drop_date", "drop_hour",
                    "upload_ids", "upload_names", "source")


@app.route("/flight", methods=["GET", "POST"])
def flight_page():
    error = results = None
    keys = [key for key, *_ in FLIGHT_FIELDS] + [f"phase_{k}" for k, _ in PHASE_FIELDS] + list(FLIGHT_FORM_KEYS)
    if request.method == "POST":
        form = {key: request.values.get(key, "") for key in keys}
    else:   # the flight analysed last, in this or an earlier visit to the tab
        form = {key: "" for key in keys} | session.get("flight_form", {})
    form["example_flight"] = form["example_flight"] or "F02"
    if request.method == "POST" or form["source"]:
        try:
            settings = {key: number(key, None, low, high, label, source=form) for key, label, low, high in FLIGHT_FIELDS}
            manual = {k: number(f"phase_{k}", None, 0, 1e6, f"{label} time", source=form) for k, label in PHASE_FIELDS}
            manual = {k: v for k, v in manual.items() if v is not None}
            if form["source"] == "example":
                flight_id = form["example_flight"]
                if flight_id not in EXAMPLE_FLIGHTS:
                    raise ValueError("Unknown example flight.")
                result = analyze_example_flight(flight_id, manual=manual, **settings)
            else:
                accel_path, pressure_path = uploaded_flight_files(form)
                flight_id = form["flight_id"].strip() or "uploaded"
                result = flight.analyze_flight(accel_path, pressure_path, manual=manual, **settings)
                form["flight_id"] = flight_id
            weather_note = ""
            if request.method == "POST":
                remember_flight(flight_id, flight_record(flight_id, result))
                weather_note = fetch_flight_weather(flight_id, form)
                session["flight_form"] = {k: v for k, v in form.items() if not k.startswith("drop_")}
            results = flight_results(flight_id, result, manual, weather_note)
        except ValueError as exc:
            error = str(exc)
        except (OSError, UnicodeDecodeError, KeyError) as exc:
            error = f"Could not read or process the sensor files: {exc}"
    return render_template("flight.html", error=error, results=results, form=form, fields=FLIGHT_FIELDS,
                           phase_fields=PHASE_FIELDS, defaults=FLIGHT_DEFAULTS, examples=EXAMPLE_FLIGHTS)


@app.get("/flight/flights.csv")
def flights_csv():
    log = weather_log_rows()
    rows = [{**record, "weather": weather.weather_at(log, fid)} for fid, record in stored_flights().items()]
    return csv_download(export.flights_table(rows), "analysed_flights.csv")


def uploaded_flight_files(form):
    """New uploads, or the files uploaded before (their ids are kept in the form and the session)."""
    if request.files.get("accel") and request.files["accel"].filename:
        accel_id, accel_path = save_upload("accel", "acceleration file")
        pressure_id, pressure_path = save_upload("pressure", "pressure file")
        form["upload_ids"] = f"{accel_id},{pressure_id}"
        form["upload_names"] = f"{request.files['accel'].filename} + {request.files['pressure'].filename}"
        return accel_path, pressure_path
    ids = form["upload_ids"].split(",") if form["upload_ids"] else []
    paths = [find_upload(i) for i in ids]
    if len(paths) != 2 or None in paths:
        raise ValueError("Please choose the acceleration file and the pressure file, or use an example flight.")
    return paths


def fetch_flight_weather(flight_id, form):
    """Archive weather for an uploaded flight's drop point and hour (README 3.8), saved to the weather log."""
    if not form["drop_point"].strip():
        return ""
    lat, lon = route.parse_point(form["drop_point"])
    day = weather.parse_day(form["drop_date"])
    hour = int(number("drop_hour", 12, 0, 23, "Drop hour"))
    got = weather.get_day(lat, lon, day, "drop", fetch=app.config["WEATHER_FETCH"])
    if not got["live"]:
        return got["message"]
    got["hours"] = [h for h in got["hours"] if h["hour"] == hour]
    weather.save_log(app.config["WEATHER_LOG_FOLDER"], got, "drop", lat, lon, flight_id)
    return f"Weather for {flight_id} saved to the weather log ({got['source']}, {day} {hour:02d}:00)."


def flight_results(flight_id, result, manual, weather_note):
    log = weather_log_rows()
    table = []
    for fid, record in stored_flights().items():
        w = weather.weather_at(log, fid)
        table.append({**record, "weather": w})
    phases_moved = [{"name": label, "auto": result["auto_times"][k], "manual": result["times"][k]}
                    for k, label in PHASE_FIELDS if k in manual]
    return {"flight_id": flight_id, "r": result, "charts": charts_json(plots.flight_charts(result)),
            "table": table, "phases_moved": phases_moved, "weather_note": weather_note,
            "events": [("Parachute opening", result["opening"]), ("Impact", result["impact"])]}


# ---------------------------------------------------------------------------
# Tab 4: Drop simulator
# ---------------------------------------------------------------------------
DROP_FIELDS = [("height", "Drop height (m)", 1, 2000), ("mass", "Payload mass (kg)", 0.1, 50),
               ("diameter", "Parachute diameter (m, 0 = none)", 0, 10), ("t_open", "Opening delay (s)", 0, 60),
               ("t_fill", "Fill time (s)", 0.001, 5), ("stop_distance", "Stopping distance (m)", 0.001, 1),
               ("parachute_cd", "Parachute C_d", 0.1, 3), ("box_cd", "Box C_d", 0.1, 3),
               ("box_area", "Box area (m²)", 0.001, 2), ("rho", "Air density ρ (kg/m³)", 0.5, 1.5)]


@app.route("/drop", methods=["GET", "POST"])
def drop():
    error = results = None
    flights = {}
    try:
        flights = stored_flights()
    except (OSError, ValueError):
        pass
    calibrate_id = request.values.get("calibrate_from", "")
    try:
        p = drop_model.settings(**{k: number(k, None, low, high, label) for k, label, low, high in DROP_FIELDS})
        notes, measured, calibrated_speed = [], None, None
        if calibrate_id:
            if calibrate_id not in flights:
                raise ValueError(f"No analysed flight called '{calibrate_id}'.")
            f = flights[calibrate_id]
            p, notes = drop_model.calibrate({**p, "mass": f["mass"], "height": f["drop_height"]},
                                            f["descent_speed"], f["impact_g"], f["opening_g"])
            measured = f
            calibrated_speed = f["descent_speed"]
        elif request.values.get("measured_from") in flights:   # keep showing the measured flight after calibration
            measured = flights[request.values["measured_from"]]
            calibrated_speed = measured["descent_speed"]
        results = drop_results(p, measured, calibrated_speed, notes)
    except ValueError as exc:
        error = str(exc)
        p = DROP_DEFAULTS
    if request.headers.get("X-Partial"):
        if error:
            return jsonify(error=error), 400
        return jsonify(html=render_template("_drop_results.html", results=results), charts=results["charts"])
    form = {k: request.values.get(k, "") for k, *_ in DROP_FIELDS}
    if results and calibrate_id:   # show the calibrated values in the form
        form = {k: f"{p[k]:.4g}" for k, *_ in DROP_FIELDS}
    return render_template("drop.html", error=error, results=results, form=form, fields=DROP_FIELDS,
                           defaults=DROP_DEFAULTS, flights=flights, calibrate_id=calibrate_id,
                           measured_from=(results["measured"] or {}).get("flight", "") if results else "")


def drop_results(p, measured=None, calibrated_speed=None, notes=()):
    sim = drop_model.simulate(p, calibrated_speed)
    heights = np.arange(10, 410, 10)
    masses = [1.0, 2.0, 3.0, 5.0]
    by_height = [(m, drop_model.impact_vs_height({**p, "mass": m}, heights)) for m in masses]
    chute = drop_model.impact_vs_height(p, heights)
    no_chute = drop_model.impact_vs_height({**p, "diameter": 0.0}, heights)
    by_mass = drop_model.impact_vs_mass(p, np.arange(0.5, 8.01, 0.5), [0.9, 1.2, 1.5, 1.8])
    by_delay = drop_model.opening_vs_delay(p, np.arange(1, 13.01, 0.5))
    charts = plots.drop_charts(sim, by_height, chute, no_chute, by_mass, by_delay,
                               measured["speed_curve"] if measured else None, calibrated_speed)
    return {"sim": sim, "p": p, "measured": measured, "notes": list(notes), "calibrated_speed": calibrated_speed,
            "charts": charts_json(charts)}


# ---------------------------------------------------------------------------
# Tab 5: Weather and route
# ---------------------------------------------------------------------------
WEATHER_FIELDS = [("airspeed", "Airspeed (m/s)", 1, 60), ("max_wind", "Max wind (m/s)", 0, 40),
                  ("max_gust", "Max gusts (m/s)", 0, 50), ("max_rain", "Max rain (mm/h)", 0, 50),
                  ("min_temp", "Min air temperature (°C)", -50, 60), ("max_temp", "Max air temperature (°C)", -50, 60),
                  ("endurance", "Endurance (min)", 1, 300), ("reserve", "Usable part of the battery (0–1)", 0.1, 1)]
PLAN_FIELDS = [("drop_height", "Drop height (m)", 10, 2000, 200.0), ("descent_speed", "Descent speed (m/s)", 0.5, 30, 3.8),
               ("t_start", "Blood temperature at take-off (°C)", -5, 20, COOLING_DEFAULTS["t_start"]),
               ("k", "Box time constant k (min)", 1, 1000, COOLING_DEFAULTS["k"])]


def weather_form():
    return {"start": request.values.get("start", DEFAULT_START), "drop": request.values.get("drop", DEFAULT_DROP),
            "date": request.values.get("date", ""), "hour": request.values.get("hour", "10"),
            **{k: request.values.get(k, "") for k, *_ in WEATHER_FIELDS},
            **{k: request.values.get(k, "") for k, *_ in PLAN_FIELDS}}


OFFLINE_RETRY_S = 120


def weather_days(start, drop_point, day):
    """Both points in one download; example data (no internet) is tried again after 2 minutes."""
    key = (round(start[0], 4), round(start[1], 4), round(drop_point[0], 4), round(drop_point[1], 4), day.isoformat())
    cached = WEATHER_CACHE.get(key)
    if cached and (cached[0]["live"] or time.time() - cached[0]["cached_at"] < OFFLINE_RETRY_S):
        return cached
    got = weather.get_days([start, drop_point], day, ["start", "drop"], fetch=app.config["WEATHER_FETCH"])
    for point, (lat, lon), result in zip(("start", "drop"), (start, drop_point), got):
        result["cached_at"] = time.time()
        if result["live"]:   # every download is saved (README 5.8)
            weather.save_log(app.config["WEATHER_LOG_FOLDER"], result, point, lat, lon)
    WEATHER_CACHE[key] = got
    return got


def weather_results(form):
    start, drop_point = route.parse_point(form["start"]), route.parse_point(form["drop"])
    day = weather.parse_day(form["date"])
    form["date"] = day.isoformat()
    hour = int(number("hour", 10, 0, 23, "Take-off hour"))
    settings = {k: number(k, DRONE_DEFAULTS[k], low, high, label) for k, label, low, high in WEATHER_FIELDS}
    plan_in = {k: number(k, default, low, high, label) for k, label, low, high, default in PLAN_FIELDS}
    s_day, d_day = weather_days(start, drop_point, day)
    args = {"start": start, "drop": drop_point, "settings": settings,
            "drop_height": plan_in["drop_height"], "descent_speed": plan_in["descent_speed"]}
    plan = weather.evaluate_hour(s_day["hours"][hour], d_day["hours"][hour], **args)
    next_go = None if plan["go"] else weather.next_go_hour(s_day["hours"], d_day["hours"], hour, **args)
    t_limit, limit = route.cooling_limit(plan["t_air"], plan_in["t_start"], plan_in["k"])
    end = max(60.0, (plan["flight_min"] if math.isfinite(plan["flight_min"]) else 0) * 1.5,
              (t_limit if math.isfinite(t_limit) else 0) * 1.2)
    minutes = np.linspace(0, end, 121)
    temps = [route.box_temperature(m, plan["t_air"], plan_in["t_start"], plan_in["k"]) for m in minutes]
    arrival = (route.box_temperature(plan["flight_min"], plan["t_air"], plan_in["t_start"], plan_in["k"])
               if math.isfinite(plan["flight_min"]) else math.nan)
    charts = plots.weather_charts(s_day["hours"], d_day["hours"], hour, plan, (minutes, temps, t_limit, limit),
                                  {**settings, "flight_height": s_day["height"]})
    landing_lat = drop_point[0] + plan["drift"]["north"] / 111_195
    landing_lon = drop_point[1] + plan["drift"]["east"] / (111_195 * math.cos(math.radians(drop_point[0])))
    rows = [{"hour": a["hour"], "s": a, "d": b} for a, b in zip(s_day["hours"], d_day["hours"])]
    return {
        "plan": plan, "hour": hour, "day": day, "next_go": next_go, "settings": settings, "plan_in": plan_in,
        "start_day": s_day, "drop_day": d_day, "rows": rows,
        "cooling": {"t_limit": t_limit, "limit": limit, "arrival": arrival},
        "charts": charts_json(charts),
        "map": {"start": start, "drop": drop_point, "landing": [landing_lat, landing_lon]},
        "log": weather.read_log(Path(app.config["WEATHER_LOG_FOLDER"]) / "weather_log.csv")[-48:][::-1],
    }


@app.route("/weather", methods=["GET", "POST"])
def weather_page():
    form = weather_form()
    error = results = None
    try:
        results = weather_results(form)
    except ValueError as exc:
        error = str(exc)
    if request.headers.get("X-Partial"):
        if error:
            return jsonify(error=error), 400
        return jsonify(html=render_template("_weather_results.html", results=results, form=form),
                       charts=results["charts"], map=results["map"])
    return render_template("weather.html", error=error, results=results, form=form, fields=WEATHER_FIELDS,
                           plan_fields=PLAN_FIELDS, defaults=DRONE_DEFAULTS)


@app.get("/weather/hours.csv")
def weather_csv():
    """The whole day hour by hour, with the GO / NO-GO result of every hour (same settings as the page)."""
    form = weather_form()
    try:
        r = weather_results(form)
    except ValueError as exc:
        return render_template("error.html", message=str(exc)), 400
    args = {"start": route.parse_point(form["start"]), "drop": route.parse_point(form["drop"]),
            "settings": r["settings"], "drop_height": r["plan_in"]["drop_height"],
            "descent_speed": r["plan_in"]["descent_speed"]}
    table = export.weather_table(r["start_day"]["hours"], r["drop_day"]["hours"], **args)
    return csv_download(table, f"weather_{r['day'].isoformat()}.csv")


@app.errorhandler(413)
def too_large(_):
    return render_template("error.html", message="The file is too large (limit 50 MB)."), 413


@app.errorhandler(404)
def not_found(_):
    return render_template("error.html", message="Page not found."), 404


if __name__ == "__main__":
    app.run(debug=False)
