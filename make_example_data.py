"""Create every example file with KNOWN true values (made-up data, fixed random seed).

    python make_example_data.py

Writes to example_data/:
  hemolysis_example.csv, units_example.csv         Tab 1 and Tab 2
  F01_accel.csv, F01_pressure.csv … F03_*          Tab 3 (F01 has a header row, the others don't)
  weather_start.json, weather_drop.json           Tab 5 when offline
  weather_log_example.csv                         weather at the example flights
  truth.json                                      the true values, for the tests
and to tests/fixtures/: weather_calm.json, weather_gusty.json
"""
import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from logic import drop_model, weather
from logic.constants import BARO_EXP, BARO_SCALE

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "example_data"
FIXTURES = ROOT / "tests" / "fixtures"
SEED = 20261220
ACCEL_HZ = 1000
PRESSURE_HZ = 10
RELEASE_AT = 120.0          # s on the logger clock
HOVER_BEFORE = 20.0         # s of pressure data before release
GROUND_AFTER = 25.0         # s of pressure data after landing
ACCEL_BEFORE, ACCEL_AFTER = 3.0, 3.0

FLIGHTS = {   # made-up drops
    "F01": {"height": 150.0, "diameter": 1.30, "t_open": 6.0, "stop_distance": 0.030, "t_fill": 0.12},
    "F02": {"height": 200.0, "diameter": 1.20, "t_open": 7.0, "stop_distance": 0.025, "t_fill": 0.10},
    "F03": {"height": 250.0, "diameter": 1.40, "t_open": 7.5, "stop_distance": 0.035, "t_fill": 0.15},
}
OPEN_DIR = np.array([-0.45, -0.68, 0.58])
IMPACT_DIR = np.array([-0.62, -0.60, 0.50])
REBOUNDS = [(0.09, 0.02, 0.08), (0.20, 0.02, 0.035)]   # (delay s, duration s, size relative to the main peak)
# F03 also bounces once soon after the impact, closer than the 50 ms merge gap, so it falls inside the
# impact window: the analysis must keep it out of the impact's Δv.
CLOSE_REBOUND = {"F03": (0.035, 0.015, 0.15)}


def pressure_at(height, p0):
    """Inverse of the barometric formula."""
    return p0 * (1 - np.asarray(height) / BARO_SCALE) ** (1 / BARO_EXP)


def half_sine(t, start, duration):
    inside = (t >= start) & (t <= start + duration)
    out = np.zeros_like(t)
    out[inside] = np.sin(np.pi * (t[inside] - start) / duration)
    return out


def make_flight(flight_id, setup, rng):
    p = drop_model.settings(mass=3.0, **setup)
    sim = drop_model.simulate(p)
    landing = RELEASE_AT + sim["t_fall"]

    # --- pressure, 10 Hz, whole recording
    p0 = 99000 + rng.uniform(-300, 300)
    t_p = np.arange(RELEASE_AT - HOVER_BEFORE, landing + GROUND_AFTER, 1 / PRESSURE_HZ)
    h = np.where(t_p < RELEASE_AT, p["height"],
                 np.interp(t_p - RELEASE_AT, sim["t"], sim["height"], right=0.0))
    pressure = pressure_at(h, p0) + rng.normal(0, 5, t_p.size)
    pressure[np.argmin(np.abs(t_p - landing))] += 300        # spike at impact
    pd.DataFrame({"time": t_p, "pressure": pressure}).to_csv(
        OUT / f"{flight_id}_pressure.csv", header=False, index=False, float_format="%.2f")

    # --- acceleration, 1,000 Hz, window around the drop (sensor reads ~0 g at rest)
    t_a = np.arange(RELEASE_AT - ACCEL_BEFORE, landing + ACCEL_AFTER, 1 / ACCEL_HZ)
    a = rng.normal(0, 0.15, (t_a.size, 3))
    rel = t_a - RELEASE_AT
    opening = np.interp(rel, sim["t"], sim["decel_g"], left=0, right=0)
    opening[(rel < p["t_open"]) | (rel > p["t_open"] + 3)] = 0
    a += np.outer(np.clip(opening, 0, None), OPEN_DIR / np.linalg.norm(OPEN_DIR))
    a[:, 2] += np.where((rel > p["t_open"] + 1) & (t_a < landing), 0.3 * np.sin(2 * np.pi * 1.5 * t_a), 0)
    shape = half_sine(t_a, landing, sim["impact_duration"])
    for delay, duration, size in REBOUNDS + ([CLOSE_REBOUND[flight_id]] if flight_id in CLOSE_REBOUND else []):
        shape += size * half_sine(t_a, landing + delay, duration)
    a += np.outer(shape * sim["impact_g"], IMPACT_DIR / np.linalg.norm(IMPACT_DIR))
    df = pd.DataFrame({"time": t_a, "x": a[:, 0], "y": a[:, 1], "z": a[:, 2]})
    with_header = flight_id == "F01"
    if with_header:
        df.columns = ["Time (s)", "X (g)", "Y (g)", "Z (g)"]
    df.to_csv(OUT / f"{flight_id}_accel.csv", header=with_header, index=False, float_format="%.4f")

    return {
        "drop_height": p["height"], "release": RELEASE_AT, "opening": RELEASE_AT + p["t_open"],
        "impact": landing, "descent_speed": sim["v_terminal_parachute"], "impact_speed": sim["v_impact"],
        "impact_g": sim["impact_g"], "impact_duration": sim["impact_duration"],
        "opening_g": sim["open_peak_g"], "p0": p0, "settings": setup,
        "close_rebound": CLOSE_REBOUND.get(flight_id),
    }


def make_hemolysis(rng, truth):
    """3 groups × 8 units × 3 days; storage curve + known excess + a little more for harder impacts."""
    a, b, tau = 0.09, 0.33, 24.0
    excess = {"control": [0.0, 0.0, 0.0], "drone": [0.02, 0.05, 0.08], "drone + parachute": [0.03, 0.10, 0.15]}
    flights = list(FLIGHTS)
    hemo_rows, unit_rows = [], []
    unit = 501
    for group, extra in excess.items():
        for k in range(8):
            age = int(rng.integers(5, 36))
            flight = "" if group == "control" else flights[k % 3]
            push = 0.0 if not flight else 0.001 * (truth[flight]["impact_g"] - 60)
            for day in (0, 1, 2):
                value = a + b * (1 - math.exp(-(age + day) / tau)) + extra[day] + push * day + rng.normal(0, 0.02)
                hemo_rows.append({"ID": unit, "group": group, "day": day, "hemolysis": round(value, 3)})
            unit_rows.append({"ID": unit, "storage_age_days": age, "flight_id": flight})
            unit += 1
    pd.DataFrame(hemo_rows).to_csv(OUT / "hemolysis_example.csv", index=False)
    pd.DataFrame(unit_rows).to_csv(OUT / "units_example.csv", index=False)
    return {"curve": {"a": a, "b": b, "tau": tau}, "excess": excess}


def make_weather():
    day = date(2026, 12, 22)
    for point in ("start", "drop"):
        (OUT / f"weather_{point}.json").write_text(json.dumps(weather.example_response(point, day), indent=1))
    gusty = weather.example_response("drop", day)
    calm = weather.example_response("drop", day)
    h = calm["hourly"]
    for key in ("wind_speed_10m", "wind_speed_120m"):
        h[key] = [round(v * 0.4, 1) for v in h[key]]
    h["wind_gusts_10m"] = [round(v * 0.4, 1) for v in h["wind_gusts_10m"]]
    h["precipitation"] = [0.0] * 24
    FIXTURES.mkdir(parents=True, exist_ok=True)
    (FIXTURES / "weather_calm.json").write_text(json.dumps(calm, indent=1))
    (FIXTURES / "weather_gusty.json").write_text(json.dumps(gusty, indent=1))
    log = [
        ["2026-11-20 08:12", "archive", "F01", "drop", "31.0000", "34.9000", "2026-11-03 09:00", 13.2, 3.1, 300, 5.0, 0.0, 99080, 100],
        ["2026-11-20 08:12", "archive", "F02", "drop", "31.0000", "34.9000", "2026-11-03 11:00", 15.8, 4.6, 310, 7.2, 0.0, 99010, 100],
        ["2026-11-20 08:13", "archive", "F03", "drop", "31.0000", "34.9000", "2026-11-17 10:00", 12.4, 2.4, 285, 4.1, 0.0, 99160, 100],
    ]
    pd.DataFrame(log, columns=weather.LOG_COLUMNS).to_csv(OUT / "weather_log_example.csv", index=False)


def main():
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(SEED)
    truth = {fid: make_flight(fid, setup, rng) for fid, setup in FLIGHTS.items()}
    truth["hemolysis"] = make_hemolysis(rng, truth)
    make_weather()
    (OUT / "truth.json").write_text(json.dumps(truth, indent=1))
    print(f"Example files written to {OUT}")


if __name__ == "__main__":
    main()
