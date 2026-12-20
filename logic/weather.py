"""Tab 5: weather from Open-Meteo, the weather log and the go / no-go rules.

This is the only module that uses the internet (download()). Every other function works on the
downloaded data, so the tests use saved responses.
"""
import csv
import json
import math
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import date as Date, datetime, timedelta
from pathlib import Path

from . import route
from .constants import DRONE_DEFAULTS, WIND_POWER_LAW_ALPHA

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_DAYS_AHEAD = 16
FORECAST_DAYS_BACK = 60
LOG_COLUMNS = ["fetched_at", "source", "flight_id", "point", "lat", "lon", "time", "temperature_c",
               "wind_speed_ms", "wind_dir_deg", "gust_ms", "precip_mm", "pressure_pa", "wind_height_m"]


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def choose_source(day, today=None):
    """Forecast service (wind at 120 m) from ~60 days back to 16 days ahead; archive (100 m) before that."""
    today = today or Date.today()
    ahead = (day - today).days
    if ahead > FORECAST_DAYS_AHEAD - 1:
        raise ValueError(f"The forecast only goes {FORECAST_DAYS_AHEAD} days ahead.")
    if ahead < -FORECAST_DAYS_BACK:
        return "archive", 100
    return "forecast", 120


def build_url(lat, lon, day, source, height):
    """lat and lon are numbers, or lists of numbers to ask for several points in one request."""
    lats = lat if isinstance(lat, (list, tuple)) else [lat]
    lons = lon if isinstance(lon, (list, tuple)) else [lon]
    hourly = ["temperature_2m", "wind_speed_10m", "wind_direction_10m",
              f"wind_speed_{height}m", f"wind_direction_{height}m",
              "wind_gusts_10m", "precipitation", "surface_pressure"]
    params = {"latitude": ",".join(f"{v:.4f}" for v in lats), "longitude": ",".join(f"{v:.4f}" for v in lons),
              "hourly": ",".join(hourly),
              "wind_speed_unit": "ms", "timezone": "auto",
              "start_date": day.isoformat(), "end_date": day.isoformat()}
    base = ARCHIVE_URL if source == "archive" else FORECAST_URL
    return f"{base}?{urllib.parse.urlencode(params, safe=',')}"


def _ssl_context():
    """Use certifi's certificate list when it is installed (Python from python.org on macOS has none of its own)."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def download(url, timeout=6, attempts=2):
    """The one place the app goes to the internet. A connection that times out is tried once more."""
    request = urllib.request.Request(url, headers={"User-Agent": "drone-blood-delivery-analyzer (course project)"})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=timeout, context=_ssl_context()) as response:
                return json.load(response)
        except (TimeoutError, urllib.error.URLError) as exc:
            timed_out = isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError)
            if not timed_out or attempt == attempts - 1:
                raise


def parse_hourly(raw, height):
    """Open-Meteo response → one dict per hour in SI units (pressure in Pa)."""
    if raw.get("error"):
        raise ValueError(raw.get("reason", "Open-Meteo returned an error."))
    h = raw["hourly"]
    if all(v is None for v in h["temperature_2m"]):
        raise ValueError("No weather data for this date yet.")
    hours = []
    for i, time in enumerate(h["time"]):
        speed = h.get(f"wind_speed_{height}m", [None] * len(h["time"]))[i]
        direction = h.get(f"wind_direction_{height}m", [None] * len(h["time"]))[i]
        estimated = speed is None
        if estimated:   # no value at flight height: power law from 10 m
            speed = route.wind_at_height(h["wind_speed_10m"][i] or 0.0, height, WIND_POWER_LAW_ALPHA)
            direction = h["wind_direction_10m"][i] or 0.0
        hours.append({
            "time": time, "hour": int(time[11:13]),
            "temperature": h["temperature_2m"][i],
            "wind": float(speed), "wind_dir": float(direction), "estimated": estimated,
            "gust": h["wind_gusts_10m"][i] if h["wind_gusts_10m"][i] is not None else math.nan,
            "rain": h["precipitation"][i] or 0.0,
            "pressure": (h["surface_pressure"][i] or 0.0) * 100,
        })
    return hours


def example_response(point, day, height=120):
    """Made-up weather in Open-Meteo's format, used when there is no internet and in the tests.

    point "start" or "drop". Wind peaks in the late morning; gusts go above 12 m/s around 09–12.
    """
    drop = point == "drop"
    hours = range(24)
    wind = [(4 + 4.2 * math.exp(-(((h - 10) / 3.5) ** 2))) * (1.08 if drop else 1.0) for h in hours]
    return {
        "latitude": 0.0, "longitude": 0.0, "elevation": 250.0 if drop else 280.0, "example": True,
        "hourly": {
            "time": [f"{day.isoformat()}T{h:02d}:00" for h in hours],
            "temperature_2m": [round(9 + 8 * math.exp(-(((h - 13) / 5) ** 2)) + (0.8 if drop else 0), 1) for h in hours],
            "wind_speed_10m": [round(w / (height / 10) ** WIND_POWER_LAW_ALPHA, 1) for w in wind],
            "wind_direction_10m": [322 if drop else 318] * 24,
            f"wind_speed_{height}m": [round(w, 1) for w in wind],
            f"wind_direction_{height}m": [322 if drop else 318] * 24,
            "wind_gusts_10m": [round(1.45 * w + 1.5 * math.exp(-(((h - 11) / 2) ** 2)), 1) for h, w in zip(hours, wind)],
            "precipitation": [0.3 if (h in (16, 17) and not drop) else 0.0 for h in hours],
            "surface_pressure": [991.5 if drop else 989.0] * 24,
        },
    }


def get_days(points, day, names, today=None, fetch=download):
    """Weather for several points on one day, in ONE request (Open-Meteo accepts a list of coordinates).

    Live from Open-Meteo, or the example data with a message if it can't be reached. Returns one result
    per point. (Open-Meteo answers a request for several points with a list, one entry per point.)
    """
    source, height = choose_source(day, today)
    url = build_url([p[0] for p in points], [p[1] for p in points], day, source, height)
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M")
    try:
        raw = fetch(url)
        raws = raw if isinstance(raw, list) else [raw] * len(points)
        if len(raws) != len(points):
            raise ValueError("Open-Meteo returned a different number of points than asked for.")
        return [{"live": True, "source": source, "height": height, "hours": parse_hourly(r, height), "raw": r,
                 "url": url, "elevation": r.get("elevation"), "fetched_at": fetched_at, "message": ""} for r in raws]
    except (OSError, ValueError, KeyError, AttributeError) as exc:   # URLError is an OSError
        message = f"Could not get the weather from Open-Meteo ({exc}). Showing example data."
        results = []
        for name in names:
            r = example_response(name, day, height)
            results.append({"live": False, "source": "example", "height": height, "hours": parse_hourly(r, height),
                            "raw": r, "url": url, "elevation": r["elevation"], "fetched_at": fetched_at,
                            "message": message})
        return results


def get_day(lat, lon, day, point="drop", today=None, fetch=download):
    """Weather for one point and one day (see get_days)."""
    return get_days([(lat, lon)], day, [point], today, fetch)[0]


# ---------------------------------------------------------------------------
# Go / no-go
# ---------------------------------------------------------------------------
def evaluate_hour(start_hour, drop_hour, start, drop, settings=None, drop_height=200.0, descent_speed=4.0):
    """Route, wind effect, drift, air density and the go / no-go rules for one take-off hour.

    For the rules the stricter (higher) value of the two points is used; for the flight time the two
    winds are averaged as vectors.
    """
    s = {**DRONE_DEFAULTS, **(settings or {})}
    distance = route.haversine_km(start, drop)
    track = route.bearing_deg(start, drop)
    wind, wind_from = route.mean_wind([(start_hour["wind"], start_hour["wind_dir"]),
                                      (drop_hour["wind"], drop_hour["wind_dir"])])
    head, cross = route.wind_components(wind, wind_from, track)
    minutes, ground = route.flight_time_min(distance, s["airspeed"], head)
    w_max = max(start_hour["wind"], drop_hour["wind"])
    g_max = max(start_hour["gust"], drop_hour["gust"])
    rain = max(start_hour["rain"], drop_hour["rain"])
    t_low = min(start_hour["temperature"], drop_hour["temperature"])
    t_high = max(start_hour["temperature"], drop_hour["temperature"])
    limit_min = s["endurance"] * s["reserve"]
    rules = [
        _rule("wind", w_max <= s["max_wind"], f"Wind {w_max:.1f} m/s", "≤" if w_max <= s["max_wind"] else ">", f"{s['max_wind']:g} m/s"),
        _rule("gusts", g_max <= s["max_gust"], f"Gusts {g_max:.1f} m/s", "≤" if g_max <= s["max_gust"] else ">", f"{s['max_gust']:g} m/s"),
        _rule("rain", rain <= s["max_rain"], f"Rain {rain:g} mm/h", "≤" if rain <= s["max_rain"] else ">", f"{s['max_rain']:g} mm/h"),
        _rule("temperature", s["min_temp"] <= t_low and t_high <= s["max_temp"],
              f"Air {t_low:.1f}–{t_high:.1f} °C", "within" if s["min_temp"] <= t_low and t_high <= s["max_temp"] else "outside",
              f"{s['min_temp']:g} to {s['max_temp']:g} °C"),
        _rule("reach", minutes <= limit_min,
              "Flight " + ("impossible (headwind ≥ airspeed)" if math.isinf(minutes) else f"{minutes:.0f} min"),
              "≤" if minutes <= limit_min else ">", f"{limit_min:g} min ({s['reserve'] * 100:.0f} % of battery)"),
    ]
    d = route.drift(drop_height, descent_speed, drop_hour["wind"], drop_hour["wind_dir"])
    t_air = (start_hour["temperature"] + drop_hour["temperature"]) / 2
    return {
        "hour": drop_hour["hour"], "distance_km": distance, "bearing": track,
        "wind": wind, "wind_from": wind_from, "headwind": head, "crosswind": cross,
        "ground_speed": ground, "flight_min": minutes,
        "rules": rules, "go": all(r["ok"] for r in rules), "failed": [r["name"] for r in rules if not r["ok"]],
        "drift": d, "rho": route.air_density(drop_hour["pressure"], drop_hour["temperature"]), "t_air": t_air,
    }


def _rule(name, ok, value, sign, limit):
    return {"name": name, "ok": bool(ok), "text": f"{value} {sign} {limit}"}


def next_go_hour(start_hours, drop_hours, chosen_hour, **kwargs):
    """The first hour after chosen_hour (same day) when every rule passes, or None."""
    for s_hour, d_hour in zip(start_hours, drop_hours):
        if s_hour["hour"] > chosen_hour and evaluate_hour(s_hour, d_hour, **kwargs)["go"]:
            return s_hour["hour"]
    return None


# ---------------------------------------------------------------------------
# Weather log (README 3.5)
# ---------------------------------------------------------------------------
def log_rows(day_result, point, lat, lon, flight_id="plan"):
    return [{
        "fetched_at": day_result["fetched_at"], "source": day_result["source"], "flight_id": flight_id,
        "point": point, "lat": f"{lat:.4f}", "lon": f"{lon:.4f}", "time": h["time"].replace("T", " "),
        "temperature_c": h["temperature"], "wind_speed_ms": round(h["wind"], 2), "wind_dir_deg": round(h["wind_dir"]),
        "gust_ms": h["gust"], "precip_mm": h["rain"], "pressure_pa": round(h["pressure"]),
        "wind_height_m": day_result["height"],
    } for h in day_result["hours"]]


def save_log(folder, day_result, point, lat, lon, flight_id="plan"):
    """Append one row per hour to weather_log.csv and write the raw response as JSON."""
    folder = Path(folder)
    (folder / "raw").mkdir(parents=True, exist_ok=True)
    stamp = day_result["fetched_at"].replace(" ", "_").replace(":", "")
    raw_name = f"{stamp}_{flight_id}_{point}.json"
    (folder / "raw" / raw_name).write_text(json.dumps(day_result["raw"], indent=1))
    path = folder / "weather_log.csv"
    new_file = not path.exists()
    rows = log_rows(day_result, point, lat, lon, flight_id)
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=LOG_COLUMNS)
        if new_file:
            writer.writeheader()
        writer.writerows(rows)
    return path, folder / "raw" / raw_name, len(rows)


def read_log(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def weather_at(log, flight_id, point="drop"):
    """The logged row of a flight (the drop hour), or None."""
    rows = [r for r in log if r["flight_id"] == flight_id and r["point"] == point]
    return rows[0] if rows else None


def parse_day(text, today=None):
    try:
        return Date.fromisoformat(text) if text else (today or Date.today()) + timedelta(days=2)
    except ValueError:
        raise ValueError(f"Date must look like 2026-12-22 (got '{text}').")
