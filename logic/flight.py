"""Tab 3: flight analysis from enDAQ sensor logs.

Pressure (≈10 Hz, whole recording) gives height and vertical speed; acceleration (1,000–10,000 Hz,
a cut-out window) gives the parachute-opening and impact events. Velocity is integrated only inside
the short event windows, because integrating over a long time builds up drift.
"""
import math

import numpy as np
import pandas as pd
from scipy import integrate, signal

from .constants import BARO_EXP, BARO_SCALE, FLIGHT_DEFAULTS, G

OPENING_MIN_G = 5.0
SHOCK_LEVELS = (2, 5, 10, 20)


# ---------------------------------------------------------------------------
# Reading the files
# ---------------------------------------------------------------------------
def read_sensor_csv(path, names):
    """Read an enDAQ CSV export with or without a header row.

    The first row is a header if its first value is not a number. Returns a table with the given
    column names (time first), sorted by time.
    """
    first = pd.read_csv(path, header=None, nrows=1, encoding="utf-8-sig")
    has_header = pd.to_numeric(first.iloc[0, 0:1], errors="coerce").isna().all()
    df = pd.read_csv(path, header=0 if has_header else None, encoding="utf-8-sig")
    if df.shape[1] < len(names):
        raise ValueError(f"{getattr(path, 'name', path)}: expected {len(names)} columns "
                         f"({', '.join(names)}), found {df.shape[1]}.")
    df = df.iloc[:, :len(names)]
    df.columns = names
    df = df.apply(pd.to_numeric, errors="coerce").dropna()
    if len(df) < 10:
        raise ValueError(f"{getattr(path, 'name', path)}: too few numeric rows.")
    return df.sort_values("time").reset_index(drop=True)


def read_accel(path):
    return read_sensor_csv(path, ["time", "x", "y", "z"])


def read_pressure(path):
    df = read_sensor_csv(path, ["time", "pressure"])
    if not df["pressure"].between(30000, 120000).all():
        raise ValueError("Pressure values must be in Pa (between 30,000 and 120,000).")
    return df


# ---------------------------------------------------------------------------
# Pressure → height and vertical speed
# ---------------------------------------------------------------------------
def altitude(pressure, p0):
    """h = 44330.8 · (1 − (P / P₀)^0.190263), height above the point where the pressure is P₀."""
    return BARO_SCALE * (1 - (np.asarray(pressure, dtype=float) / p0) ** BARO_EXP)


def ground_pressure(df, window_s):
    """Median pressure in the last `window_s` seconds (after landing)."""
    last = df[df["time"] >= df["time"].iloc[-1] - window_s]
    return float(last["pressure"].median())


def vertical_speed(t, h, window_s):
    """Slope of a straight line fitted to h(t) in a sliding window; positive = descending."""
    t = np.asarray(t, dtype=float)
    h = np.asarray(h, dtype=float)
    half = window_s / 2
    out = np.full(len(t), np.nan)
    left = np.searchsorted(t, t - half, side="left")
    right = np.searchsorted(t, t + half, side="right")
    ct, ch, ctt, cth = (np.concatenate([[0], np.cumsum(a)]) for a in (t, h, t * t, t * h))
    n = right - left
    st, sh, stt, sth = (c[right] - c[left] for c in (ct, ch, ctt, cth))
    denominator = n * stt - st * st
    ok = (n >= 3) & (denominator > 0)
    out[ok] = -(n[ok] * sth[ok] - st[ok] * sh[ok]) / denominator[ok]
    return out


def height_and_speed(pressure_df, settings):
    p = pressure_df["pressure"].rolling(5, center=True, min_periods=1).median()   # removes single spikes
    p0 = ground_pressure(pressure_df.assign(pressure=p), settings["p0_window_s"])
    h = altitude(p, p0)
    v = vertical_speed(pressure_df["time"], h, settings["speed_window_s"])
    return p0, h, v


# ---------------------------------------------------------------------------
# Acceleration events
# ---------------------------------------------------------------------------
def lowpass(values, fs, cutoff_hz):
    """4th-order Butterworth, zero phase."""
    b, a = signal.butter(4, cutoff_hz / (fs / 2), btype="low")
    return signal.filtfilt(b, a, values, axis=0)


def find_events(t, magnitude, threshold, merge_s, pad_s):
    """Windows where |a| is above the threshold; crossings closer than merge_s are one event."""
    above = np.flatnonzero(magnitude > threshold)
    if above.size == 0:
        return []
    groups = np.split(above, np.flatnonzero(np.diff(t[above]) > merge_s) + 1)
    return [(t[g[0]] - pad_s, t[g[-1]] + pad_s) for g in groups]


def split_pulses(t, magnitude, threshold, gap_s):
    """Runs of |a| above the threshold inside one event; dips shorter than gap_s do not split a run.
    Returns (start, end, peak_g, peak_time) for each pulse."""
    above = np.flatnonzero(magnitude > threshold)
    if above.size == 0:
        return []
    runs = np.split(above, np.flatnonzero(np.diff(t[above]) > gap_s) + 1)
    pulses = []
    for run in runs:
        k = run[np.argmax(magnitude[run])]
        pulses.append((float(t[run[0]]), float(t[run[-1]]), float(magnitude[k]), float(t[k])))
    return pulses


def event_metrics(accel, window, mass, settings):
    """Peaks, duration, velocity change, force and impulse of one event.

    The event is also split into pulses. The primary pulse is the one with the highest peak; Δv is given
    both for the whole window ("dv_whole") and up to the end of the primary pulse ("primary"), so a
    rebound merged into the window does not add to the impact's Δv.
    """
    t_all = accel["time"].to_numpy()
    xyz_all = accel[["x", "y", "z"]].to_numpy()
    quiet = (t_all >= window[0] - settings["quiet_s"]) & (t_all < window[0])
    offset = xyz_all[quiet].mean(axis=0) if quiet.sum() >= 5 else np.zeros(3)
    inside = (t_all >= window[0]) & (t_all <= window[1])
    t = t_all[inside]
    a_g = xyz_all[inside] - offset
    magnitude = np.linalg.norm(a_g, axis=1)
    a_ms2 = a_g * G
    v_axes = integrate.cumulative_trapezoid(a_ms2, t, axis=0, initial=0)
    dv = v_axes[-1]
    peak_index = int(np.argmax(magnitude))
    dt = np.diff(t, prepend=t[0])

    pulses = split_pulses(t, magnitude, settings["threshold_g"], settings["pulse_gap_s"])
    main = max(range(len(pulses)), key=lambda i: pulses[i][2]) if pulses else None
    primary_end = float(t[-1])
    if main is not None:
        primary_end = pulses[main][1] + settings["pad_s"]
        if main + 1 < len(pulses):   # stop halfway to the next pulse at the latest
            primary_end = min(primary_end, (pulses[main][1] + pulses[main + 1][0]) / 2)
    k_end = max(int(np.searchsorted(t, primary_end, side="right")) - 1, 0)
    dv_primary = v_axes[k_end]
    others = [{"start": a, "end": b, "peak_g": g, "peak_time": tp, "delay": tp - t[peak_index]}
              for i, (a, b, g, tp) in enumerate(pulses) if i != main]
    return {
        "start": float(t[0]), "end": float(t[-1]),
        "peak_time": float(t[peak_index]),
        "peak_g": float(magnitude[peak_index]),
        "peak_axes_g": [float(np.abs(a_g[:, i]).max()) for i in range(3)],
        "duration": float(dt[magnitude > settings["threshold_g"]].sum()),
        "dv_axes": [float(x) for x in dv],
        "dv": float(np.linalg.norm(dv)),
        "dv_whole": float(np.linalg.norm(dv)),
        "peak_force": float(mass * magnitude[peak_index] * G),
        "impulse": float(mass * np.linalg.norm(dv)),
        "n_pulses": len(pulses),
        "other_pulses": others,
        "primary": {"start": float(t[0]), "end": float(t[k_end]),
                    "dv_axes": [float(x) for x in dv_primary], "dv": float(np.linalg.norm(dv_primary)),
                    "impulse": float(mass * np.linalg.norm(dv_primary))},
        "series": {"t": t, "a_g": a_g, "v": v_axes, "v_mag": np.linalg.norm(v_axes, axis=1),
                   "force": mass * magnitude * G},
    }


def isolate_primary(event, later_events, rebound_window_s):
    """The impact as its primary pulse only: Δv and impulse up to the end of the main pulse.

    Rebounds are the other pulses after the peak inside the window, plus separate events that start within
    rebound_window_s of the peak. They are listed (time after the peak, peak g) but not added to Δv.
    """
    out = dict(event)
    primary = event["primary"]
    out["dv_axes"], out["dv"], out["impulse"] = primary["dv_axes"], primary["dv"], primary["impulse"]
    rebounds = [{**p, "merged": True} for p in event["other_pulses"] if p["peak_time"] > event["peak_time"]]
    for e in later_events:
        delay = e["peak_time"] - event["peak_time"]
        if 0 < delay <= rebound_window_s:
            rebounds.append({"start": e["start"], "end": e["end"], "peak_g": e["peak_g"],
                             "peak_time": e["peak_time"], "delay": delay, "merged": False})
    out["rebounds"] = sorted(rebounds, key=lambda r: r["peak_time"])
    out["rebound_dv_share"] = ((event["dv_whole"] - primary["dv"]) / primary["dv"]) if primary["dv"] > 0 else 0.0
    return out


# ---------------------------------------------------------------------------
# Flight phases
# ---------------------------------------------------------------------------
def detect_phases(t, h, v, opening_time=None, impact_time=None):
    """Times of release, parachute opening, steady descent, impact and landing (README 3.3).

    Speeds from pressure; the opening and impact times come from the acceleration events when the
    acceleration file covers them.
    """
    t = np.asarray(t, float)
    falling = np.flatnonzero(v > 5)
    if falling.size == 0:
        raise ValueError("No fall found in the pressure data (vertical speed never above 5 m/s).")
    first_fast = falling[0]
    # Early in the fall drag is small, so v ≈ g · (t − release). The sliding fit smooths the first
    # half-window, so use the moment v passes 8 m/s (about 0.8 s into the fall) and go back 8 / g.
    passes = np.flatnonzero((t >= t[first_fast]) & (v > 8))
    if passes.size and passes[0] > 0:
        i = passes[0]
        crossing = t[i - 1] + (8 - v[i - 1]) * (t[i] - t[i - 1]) / (v[i] - v[i - 1])
        release = crossing - 8 / G
    else:
        slow_before = np.flatnonzero(v[:first_fast] < 1)
        release = t[slow_before[-1]] if slow_before.size else t[first_fast]
    on_ground = np.flatnonzero((t > t[first_fast]) & (h < 1.0) & (np.abs(v) < 1.0))
    landing_guess = t[on_ground[0]] if on_ground.size else t[-1]
    if impact_time is None:
        impact_time = landing_guess
    if opening_time is None:
        during = (t >= release) & (t <= impact_time)
        opening_time = t[during][np.nanargmax(v[during])]
    # steady descent: speed varies less than 1 m/s (SD) over 2 s
    steady = opening_time
    step = np.median(np.diff(t))
    width = max(int(round(2 / step)), 3)
    sd = pd.Series(v).rolling(width, center=True).std().to_numpy()
    candidates = np.flatnonzero((t > opening_time) & (t < impact_time) & (sd < 1.0))
    if candidates.size:
        steady = t[candidates[0]]
    return {"release": float(release), "opening": float(opening_time), "steady": float(steady),
            "impact": float(impact_time), "end": float(t[-1]), "start": float(t[0])}


def phase_list(times):
    return [
        {"name": "Hover", "start": times["start"], "end": times["release"]},
        {"name": "Free fall", "start": times["release"], "end": times["opening"]},
        {"name": "Parachute opening", "start": times["opening"], "end": times["steady"]},
        {"name": "Parachute descent", "start": times["steady"], "end": times["impact"]},
        {"name": "On the ground", "start": times["impact"], "end": times["end"]},
    ]


def _mean_between(t, values, start, end):
    inside = (t >= start) & (t <= end)
    return float(np.nanmean(values[inside])) if inside.any() else math.nan


# ---------------------------------------------------------------------------
# The whole analysis
# ---------------------------------------------------------------------------
def analyze_flight(accel_path, pressure_path, mass=None, manual=None, **changes):
    """Everything Tab 3 shows for one flight.

    manual: phase boundaries set by hand, e.g. {"release": 120.0, "impact": 137.7}; they replace the
    automatic times (which are kept in "auto_times" so the page can show both).
    """
    s = {**FLIGHT_DEFAULTS, **{k: v for k, v in changes.items() if v is not None}}
    mass = s["mass"] if mass is None else float(mass)
    if mass <= 0:
        raise ValueError("Payload mass must be greater than 0.")
    pressure = read_pressure(pressure_path)
    accel = read_accel(accel_path)

    p0, h, v = height_and_speed(pressure, s)
    t_p = pressure["time"].to_numpy()

    fs = 1 / np.median(np.diff(accel["time"]))
    if s["cutoff_hz"]:
        if not 0 < s["cutoff_hz"] < fs / 2:
            raise ValueError(f"The filter cut-off must be between 0 and {fs / 2:.0f} Hz.")
        accel[["x", "y", "z"]] = lowpass(accel[["x", "y", "z"]].to_numpy(), fs, s["cutoff_hz"])
    magnitude = np.linalg.norm(accel[["x", "y", "z"]].to_numpy(), axis=1)
    t_a = accel["time"].to_numpy()

    windows = find_events(t_a, magnitude, s["threshold_g"], s["merge_s"], s["pad_s"])
    events = [event_metrics(accel, w, mass, s) for w in windows]
    opening = next((e for e in events if e["peak_g"] >= OPENING_MIN_G), None)
    later = [e for e in events if opening is None or e["start"] > opening["end"]]
    impact = max(later, key=lambda e: e["peak_g"]) if later else None
    if impact is opening:
        impact = None
    if impact is not None:
        impact = isolate_primary(impact, [e for e in events if e["start"] > impact["end"]],
                                 s["rebound_window_s"])

    times = detect_phases(t_p, h, v,
                          opening["peak_time"] if opening else None,
                          impact["start"] if impact else None)
    auto_times = dict(times)
    for name, value in (manual or {}).items():
        if name not in times or name in ("start", "end"):
            raise ValueError(f"Unknown phase boundary: {name}.")
        if value is not None:
            times[name] = float(value)
    order = [times[k] for k in ("start", "release", "opening", "steady", "impact", "end")]
    if any(b < a for a, b in zip(order, order[1:])):
        raise ValueError("Phase boundaries must be in order: release ≤ opening ≤ steady descent ≤ impact.")
    descent_speed = _mean_between(t_p, v, times["steady"], times["impact"] - 0.5)
    drop_height = float(np.median(h[(t_p >= times["release"] - 3) & (t_p < times["release"])])) \
        if ((t_p >= times["release"] - 3) & (t_p < times["release"])).any() else float(h.max())

    crosscheck = None
    if impact is not None and descent_speed > 0:
        difference = abs(impact["dv"] - descent_speed) / descent_speed
        crosscheck = {"dv": impact["dv"], "descent_speed": descent_speed, "difference": difference,
                      "ok": difference <= s["crosscheck_limit"]}

    shocks = {level: sum(e["peak_g"] > level for e in events) for level in SHOCK_LEVELS}
    dt_a = np.diff(t_a, prepend=t_a[0])
    rms = {}
    for phase in phase_list(times):
        inside = (t_a >= phase["start"]) & (t_a <= phase["end"])
        rms[phase["name"]] = float(np.sqrt(np.mean(magnitude[inside] ** 2))) if inside.sum() > 10 else math.nan

    return {
        "settings": s, "mass": mass, "sample_rate": float(fs),
        "p0": p0, "drop_height": drop_height,
        "times": times, "auto_times": auto_times, "phases": phase_list(times),
        "free_fall_speed": float(np.nanmax(v[(t_p >= times["release"]) & (t_p <= times["opening"] + 0.3)])),
        "descent_speed": descent_speed,
        "fall_time": times["impact"] - times["release"],
        "events": events, "opening": opening, "impact": impact,
        "crosscheck": crosscheck,
        "shocks": shocks, "time_above_2g": float(dt_a[magnitude > 2].sum()), "rms": rms,
        "pressure_series": {"t": t_p, "h": h, "v": v},
        "accel_series": _display_series(t_a, accel[["x", "y", "z"]].to_numpy(), magnitude, events),
    }


def _display_series(t, xyz, magnitude, events, coarse_step=0.01):
    """Downsample the whole window for display, but keep every sample inside the events."""
    keep = np.zeros(len(t), bool)
    keep[::max(1, int(round(coarse_step / np.median(np.diff(t)))))] = True
    for e in events:
        keep |= (t >= e["start"]) & (t <= e["end"])
    return {"t": t[keep], "x": xyz[keep, 0], "y": xyz[keep, 1], "z": xyz[keep, 2], "mag": magnitude[keep]}


def summary_row(flight_id, result):
    """One row of the all-flights table."""
    opening, impact, cc = result["opening"], result["impact"], result["crosscheck"]
    return {
        "flight": flight_id,
        "drop_height": result["drop_height"],
        "descent_speed": result["descent_speed"],
        "opening_g": opening["peak_g"] if opening else math.nan,
        "impact_g": impact["peak_g"] if impact else math.nan,
        "impact_dv": impact["dv"] if impact else math.nan,
        "impulse": impact["impulse"] if impact else math.nan,
        "shocks_10g": result["shocks"][10],
        "rebounds": len(impact["rebounds"]) if impact else 0,
        "difference": cc["difference"] if cc else math.nan,
        "check_ok": cc["ok"] if cc else None,
    }
