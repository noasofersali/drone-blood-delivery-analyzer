"""Tab 4: drop simulator.

Equation of motion (vertical, downward positive):  m · dv/dt = m · g − ½ · ρ · C_d·A(t) · v²
solved with scipy.integrate.solve_ivp from release (v = 0) until the box has fallen the drop height.
The parachute opens t_open seconds after release and its C_d·A grows linearly over t_fill seconds.
The impact is one half-sine pulse over the stopping distance s.
"""
import math

import numpy as np
from scipy import integrate, optimize

from .constants import CALIBRATED_RANGE_FACTOR, DROP_DEFAULTS, G

GRID_STEP = 0.005   # s, resolution of the returned time series
MAX_TIME = 600.0    # s, safety stop


def settings(**changes):
    """Default settings with some values changed. Unknown names are an error."""
    unknown = set(changes) - set(DROP_DEFAULTS)
    if unknown:
        raise ValueError(f"Unknown setting(s): {', '.join(sorted(unknown))}")
    p = {**DROP_DEFAULTS, **{k: float(v) for k, v in changes.items() if v is not None}}
    for name in ("height", "mass", "box_cd", "box_area", "rho", "stop_distance"):
        if p[name] <= 0:
            raise ValueError(f"{name} must be greater than 0.")
    for name in ("diameter", "t_open", "t_fill", "parachute_cd"):
        if p[name] < 0:
            raise ValueError(f"{name} cannot be negative.")
    p["t_fill"] = max(p["t_fill"], 1e-3)
    return p


def box_cda(p):
    return p["box_cd"] * p["box_area"]


def parachute_cda(p):
    return p["parachute_cd"] * math.pi * p["diameter"] ** 2 / 4 if p["diameter"] > 0 else 0.0


def terminal_velocity(mass, cda, rho):
    """v_t = √(2 · m · g / (ρ · C_d·A))"""
    return math.sqrt(2 * mass * G / (rho * cda))


def impact(v, stop_distance):
    """Half-sine impact over the stopping distance s.

    mean deceleration = v² / (2 s), pulse duration Δt = 2 s / v, peak = (π / 2) · mean = π v² / (4 s).
    """
    if v <= 0:
        return {"a_mean": 0.0, "a_peak": 0.0, "g_peak": 0.0, "duration": math.nan}
    a_mean = v * v / (2 * stop_distance)
    a_peak = math.pi / 2 * a_mean
    return {"a_mean": a_mean, "a_peak": a_peak, "g_peak": a_peak / G, "duration": 2 * stop_distance / v}


# ---------------------------------------------------------------------------
# Integration
# ---------------------------------------------------------------------------
def _cda_at(t, p):
    fill = 0.0
    if p["diameter"] > 0:
        fill = min(max((t - p["t_open"]) / p["t_fill"], 0.0), 1.0)
    return box_cda(p) + fill * parachute_cda(p)


def fall_profile(p, distance):
    """Speed and fallen distance from release until `distance` metres have been fallen.

    Integrated in pieces (before opening, while filling, after) so the solver never steps over the
    moment the parachute opens. Returns arrays t, v, x on a regular grid, plus the exact end point.
    """
    breaks = [0.0]
    if p["diameter"] > 0:
        breaks += [p["t_open"], p["t_open"] + p["t_fill"]]
    breaks.append(MAX_TIME)

    def rhs(t, y):
        v = y[0]
        return [G - 0.5 * p["rho"] * _cda_at(t, p) * v * abs(v) / p["mass"], v]

    def landed(t, y):
        return y[1] - distance
    landed.terminal = True
    landed.direction = 1

    ts, vs, xs = [], [], []
    state = [0.0, 0.0]
    t_end = None
    for start, stop in zip(breaks[:-1], breaks[1:]):
        if stop <= start:
            continue
        max_step = min(0.05, (stop - start) / 20) if stop - start < 5 else 0.05
        sol = integrate.solve_ivp(rhs, (start, stop), state, events=landed, dense_output=True,
                                  max_step=max_step, rtol=1e-8, atol=1e-9)
        end = sol.t_events[0][0] if sol.t_events[0].size else sol.t[-1]
        grid = np.arange(start, end, GRID_STEP)
        grid = np.append(grid, end)
        values = sol.sol(grid)
        ts.append(grid); vs.append(values[0]); xs.append(values[1])
        state = list(sol.sol(end))
        if sol.t_events[0].size:
            t_end = end
            break
    t, v, x = np.concatenate(ts), np.concatenate(vs), np.concatenate(xs)
    keep = np.concatenate([[True], np.diff(t) > 1e-12])   # drop repeated break points
    return {"t": t[keep], "v": v[keep], "x": x[keep], "t_end": t_end}


def _deceleration_g(t, v, p):
    """Net deceleration in g (positive while the box is slowing down)."""
    cda = np.array([_cda_at(ti, p) for ti in t])
    return (0.5 * p["rho"] * cda * v ** 2 / p["mass"] - G) / G


def simulate(p, calibrated_speed=None):
    """Fall, parachute opening and impact for one set of settings."""
    profile = fall_profile(p, p["height"])
    if profile["t_end"] is None:
        raise ValueError("The box did not reach the ground in the simulated time.")
    t, v, x = profile["t"], profile["v"], profile["x"]
    t_fall, v_imp = float(t[-1]), float(v[-1])
    opened = p["diameter"] > 0 and t_fall >= p["t_open"] + p["t_fill"]
    decel = _deceleration_g(t, v, p)
    open_peak = math.nan
    v_open = math.nan
    if p["diameter"] > 0 and t_fall > p["t_open"]:
        after = t >= p["t_open"]
        open_peak = float(decel[after].max())
        v_open = float(np.interp(p["t_open"], t, v))
    hit = impact(v_imp, p["stop_distance"])
    out = {
        "t": t, "v": v, "height": p["height"] - x, "decel_g": decel,
        "t_fall": t_fall, "v_impact": v_imp, "v_open": v_open, "open_peak_g": open_peak,
        "impact_g": hit["g_peak"], "impact_duration": hit["duration"], "impact_force": p["mass"] * hit["a_peak"],
        "opened": bool(opened),
        "v_terminal_box": terminal_velocity(p["mass"], box_cda(p), p["rho"]),
        "v_terminal_parachute": (terminal_velocity(p["mass"], box_cda(p) + parachute_cda(p), p["rho"])
                                 if p["diameter"] > 0 else math.nan),
    }
    out.update(check(out, calibrated_speed))
    return out


def check(result, calibrated_speed=None):
    """When the model should not be trusted (README 4.5)."""
    outside = (calibrated_speed is not None
               and result["v_impact"] > CALIBRATED_RANGE_FACTOR * calibrated_speed)
    if not result["opened"]:
        status, message = "failed", "Parachute not open in time"
    elif outside:
        status, message = "outside", "Outside the calibrated range — estimate only"
    else:
        status, message = "ok", "Within the calibrated range" if calibrated_speed else "Parachute open"
    return {"status": status, "status_message": message, "outside_range": bool(outside)}


# ---------------------------------------------------------------------------
# What-if graphs
# ---------------------------------------------------------------------------
def impact_vs_height(p, heights):
    """Impact speed and peak g for many drop heights, from one simulation.

    The motion depends only on the time since release (ρ is constant), so a box dropped from height h
    hits the ground when it has fallen h metres: one fall to the largest height gives all the others.
    """
    heights = np.asarray(heights, dtype=float)
    profile = fall_profile(p, heights.max())
    t_at = np.interp(heights, profile["x"], profile["t"])
    v_at = np.interp(heights, profile["x"], profile["v"])
    opened = (t_at >= p["t_open"] + p["t_fill"]) if p["diameter"] > 0 else np.zeros_like(heights, bool)
    g = np.array([impact(v, p["stop_distance"])["g_peak"] for v in v_at])
    return {"height": heights, "t_fall": t_at, "v_impact": v_at, "impact_g": g, "opened": opened}


def impact_vs_mass(p, masses, diameters):
    """Impact peak g vs. mass, one line per parachute diameter."""
    lines = []
    for d in diameters:
        values = [simulate({**p, "mass": float(m), "diameter": float(d)}) for m in masses]
        lines.append({"diameter": float(d), "mass": list(map(float, masses)),
                      "impact_g": [r["impact_g"] for r in values], "opened": [r["opened"] for r in values]})
    return lines


def opening_vs_delay(p, delays):
    """Parachute opening peak g vs. opening delay (NaN when the box lands first)."""
    peaks = []
    for delay in delays:
        r = simulate({**p, "t_open": float(delay)})
        peaks.append(r["open_peak_g"] if r["opened"] else math.nan)
    return {"delay": list(map(float, delays)), "open_peak_g": peaks}


# ---------------------------------------------------------------------------
# Calibration from a measured flight (README 4.4)
# ---------------------------------------------------------------------------
def calibrate(p, descent_speed, impact_g=None, opening_g=None):
    """Set the parachute size, stopping distance and fill time from measured values."""
    if descent_speed <= 0:
        raise ValueError("The measured descent speed must be greater than 0.")
    total_cda = 2 * p["mass"] * G / (p["rho"] * descent_speed ** 2)
    para_cda = total_cda - box_cda(p)
    if para_cda <= 0:
        raise ValueError("The measured descent speed is faster than the box falls without a parachute.")
    new = {**p, "diameter": math.sqrt(4 * para_cda / (math.pi * p["parachute_cd"]))}
    notes = [f"Parachute C_d·A = {para_cda:.2f} m² gives a descent speed of {descent_speed:.2f} m/s."]
    if impact_g:
        new["stop_distance"] = math.pi * descent_speed ** 2 / (4 * impact_g * G)
        notes.append(f"Stopping distance {new['stop_distance'] * 100:.2f} cm gives {impact_g:.1f} g at impact.")
    if opening_g:
        def peak(t_fill):
            r = simulate({**new, "t_fill": t_fill})
            return (r["open_peak_g"] if r["opened"] else 0.0) - opening_g
        low, high = 0.01, 3.0
        if peak(low) < 0:
            new["t_fill"] = low
            notes.append("The measured opening peak is higher than the model can give; fill time set to 0.01 s.")
        elif peak(high) > 0:
            new["t_fill"] = high
            notes.append("The measured opening peak is lower than the model gives; fill time set to 3 s.")
        else:
            new["t_fill"] = optimize.brentq(peak, low, high, xtol=1e-4)
            notes.append(f"Fill time {new['t_fill']:.3f} s gives an opening peak of {opening_g:.1f} g.")
    return new, notes
